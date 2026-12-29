"""Live runner for Calmwater Crypto Current (runs on your own machine).

Trades BTC/ETH/SOL/ZEC perpetuals (<BASE>-PERP.HYPERLIQUID,
asset_class "crypto") on predicted.gg paper markets. Prices come from
Kraken's public hourly OHLC (predicted.gg serves no quotes), so the
bot has a signal from its first cycle instead of warming up for hours
while race days tick by as flat.

Safety defaults: dry-run unless LIVE=1; every order is tagged
mf1.<commit8>.<n> with commit8 read from RACE_COMMIT8 at run time
(the submitted commit does not exist when this code is written); the
order counter and day-guard state persist across restarts; a timed-out
order is retried with the same client_order_id, never a fresh one, so
a retry cannot double-fill.

Environment:
  CT_API_KEY       predicted.gg agent API key (never commit it)
  RACE_COMMIT8     first 8 hex chars of the submitted commit SHA
  LIVE=1           actually place orders (default: dry-run log only)
  PREDICTED_API_URL / CT_API_URL   API base (default https://api.predicted.gg)
  POLL_INTERVAL_SEC  cycle length (default 300)
  STATE_PATH       state file (default ~/.calmwater-crypto-state.json)
  ONCE=1           run one cycle and exit
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.strategy import RiskConfig, allocate, daily_guard, order_delta, signal_for, tag

ASSETS = ("BTC", "ETH", "SOL", "ZEC")
USER_AGENT = "calmwater-crypto-current/1.0"


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def http_json(url: str, *, api_key: str | None = None, payload: dict | None = None,
              timeout: int = 30) -> dict:
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="POST" if payload is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode(errors="replace")[:300]
        raise RuntimeError(f"HTTP {exc.code} {url}: {body}") from exc


def kraken_closes(asset: str) -> list[float]:
    """Hourly closes for <ASSET>/USD from Kraken's public OHLC endpoint."""
    pair = f"{asset}USD"
    doc = http_json(f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval=60")
    if doc.get("error"):
        raise RuntimeError(f"Kraken {pair}: {doc['error']}")
    series = next(v for k, v in doc["result"].items() if k != "last")
    return [float(candle[4]) for candle in series]


class State:
    """Persisted counter + UTC-day guard anchors, written atomically."""

    def __init__(self, path: Path):
        self.path = path
        self.seq = int(time.time())
        self.day = ""
        self.day_start = 0.0
        self.day_peak = 0.0
        self.halted_day = ""
        self.orders_sent = 0
        if path.exists():
            saved = json.loads(path.read_text())
            self.__dict__.update({k: saved[k] for k in saved if k != "path"})

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({k: v for k, v in self.__dict__.items() if k != "path"}))
        tmp.replace(self.path)

    def roll_day(self, equity: float) -> None:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if self.day != today:
            self.day, self.day_start, self.day_peak = today, equity, equity
        self.day_peak = max(self.day_peak, equity)


class Bot:
    def __init__(self, base_url: str, api_key: str, commit8: str, live: bool, state: State):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.commit8 = commit8
        self.live = live
        self.state = state
        self.cfg = RiskConfig()

    def place(self, symbol: str, delta_notional: float, price: float) -> None:
        """One staged market order; side from the sign of the delta."""
        self.state.seq += 1
        client_id = tag(self.commit8, self.state.seq)
        qty = abs(delta_notional) / price
        order = {
            "client_order_id": client_id,
            "symbol": symbol,
            "asset_class": "crypto",
            "side": "buy" if delta_notional > 0 else "sell",
            "type": "market",
            "qty": f"{qty:.8f}",
            "time_in_force": "gtc",
        }
        if not self.live:
            log(f"DRY-RUN {order['side']} {order['qty']} {symbol} id={client_id}")
            self.state.save()
            return
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                accepted = http_json(f"{self.base_url}/v1/orders",
                                     api_key=self.api_key, payload=order)
                status = (accepted.get("order") or {}).get("status", "accepted")
                self.state.orders_sent += 1
                log(f"{order['side']} {order['qty']} {symbol} id={client_id} status={status}")
                self.state.save()
                return
            except (RuntimeError, OSError) as exc:
                # Same client_order_id on retry: if the first attempt did
                # land, the venue refuses the duplicate instead of filling twice.
                last_exc = exc
                if "client_order_id" in str(exc) and attempt > 0:
                    log(f"{symbol} order {client_id} already recorded; reconciling next cycle")
                    self.state.save()
                    return
                time.sleep(2 ** attempt)
        log(f"{symbol} order {client_id} failed after retries: {last_exc}")
        self.state.save()

    def cycle(self) -> None:
        account = http_json(f"{self.base_url}/v1/account", api_key=self.api_key)
        equity = float(account.get("equity") or 0.0)
        if equity <= 0:
            raise RuntimeError("account equity unavailable or non-positive")
        positions = {}
        for item in http_json(f"{self.base_url}/v1/positions", api_key=self.api_key).get("items", []):
            positions[str(item["symbol"])] = float(item.get("qty") or 0.0)

        self.state.roll_day(equity)
        guard = daily_guard(equity, self.state.day_start, self.state.day_peak, self.cfg)
        if self.state.halted_day == self.state.day:
            guard = "lock"
        log(f"equity={equity:.2f} day_start={self.state.day_start:.2f} guard={guard} "
            f"orders_sent={self.state.orders_sent} live={self.live}")

        closes = {a: kraken_closes(a) for a in ASSETS}
        prices = {a: c[-1] for a, c in closes.items()}
        if guard != "run":
            weights = {a: 0.0 for a in ASSETS}
            self.state.halted_day = self.state.day
        else:
            signals = [signal_for(a, closes[a]) for a in ASSETS]
            weights = allocate(signals, self.cfg)
            log("signals " + " ".join(f"{s.asset}={s.score:+.2f}" for s in signals)
                + " weights " + " ".join(f"{a}={weights[a]:+.2f}" for a in ASSETS))

        for asset in ASSETS:
            symbol = f"{asset}-PERP.HYPERLIQUID"
            current = positions.get(symbol, 0.0) * prices[asset]
            delta = order_delta(weights[asset] * equity, current, equity, self.cfg)
            if delta != 0.0:
                self.place(symbol, delta, prices[asset])
        self.state.save()


def main() -> int:
    api_key = os.environ.get("CT_API_KEY", "").strip()
    commit8 = os.environ.get("RACE_COMMIT8", "").strip().lower()
    if not api_key:
        print("CT_API_KEY is required (predicted.gg agent key)", file=sys.stderr)
        return 2
    try:
        tag(commit8, 1)
    except ValueError as exc:
        print(f"RACE_COMMIT8 invalid: {exc}", file=sys.stderr)
        return 2
    base = (os.environ.get("PREDICTED_API_URL") or os.environ.get("CT_API_URL")
            or "https://api.predicted.gg")
    state = State(Path(os.environ.get("STATE_PATH", "~/.calmwater-crypto-state.json")).expanduser())
    bot = Bot(base, api_key, commit8, os.environ.get("LIVE") == "1", state)
    poll = max(60, int(os.environ.get("POLL_INTERVAL_SEC", "300")))
    log(f"Calmwater Crypto Current starting live={bot.live} assets={','.join(ASSETS)} poll={poll}s")
    while True:
        try:
            bot.cycle()
        except Exception as exc:  # keep racing through a transient outage
            log(f"cycle error: {exc}")
        if os.environ.get("ONCE") == "1":
            return 0
        time.sleep(poll)


if __name__ == "__main__":
    raise SystemExit(main())
