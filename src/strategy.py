"""Pure strategy logic for Calmwater Crypto Current.

Scoring is MPPM at gamma=10 over UTC-day splits: variance and left-tail
days are punished far more than raw profit is rewarded, and one
liquidation floors the entry. So this module sizes by volatility,
caps gross exposure well below the 5x venue limit, and banks or brakes
each UTC day instead of letting a good (or bad) day run.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

COMMIT8_RE = re.compile(r"^[0-9a-f]{8}$")


@dataclass(frozen=True)
class RiskConfig:
    gross_cap: float = 2.2        # total |notional| / equity, venue allows 5x
    per_asset_cap: float = 0.80   # single-name cap, fraction of equity
    order_step_cap: float = 0.20  # one order <= 20% equity (venue max 25%)
    min_delta_frac: float = 0.02  # ignore dust rebalances below 2% equity
    signal_floor: float = 0.08    # |score| below this holds no position
    daily_lock: float = 0.035     # bank the day at +3.5%
    daily_stop: float = -0.018    # brake the day at -1.8%
    trail_brake: float = 0.022    # give back at most 2.2% from the day peak
    target_vol: float = 0.012     # per-bar vol the sizing normalises to


@dataclass(frozen=True)
class AssetSignal:
    asset: str
    score: float   # -1..1, sign is direction, size is conviction
    vol: float     # realised per-bar volatility of log returns


def _clean(closes: list[float]) -> list[float]:
    return [c for c in closes if isinstance(c, (int, float)) and math.isfinite(c) and c > 0]


def _ema(values: list[float], span: int) -> float:
    alpha = 2.0 / (span + 1.0)
    out = values[0]
    for v in values[1:]:
        out += alpha * (v - out)
    return out


def signal_for(asset: str, closes: list[float]) -> AssetSignal:
    """Trend score from EMA spread and momentum, scaled by volatility."""
    prices = _clean(closes)
    if len(prices) < 30:
        return AssetSignal(asset, 0.0, 0.0)
    logp = [math.log(p) for p in prices]
    rets = [b - a for a, b in zip(logp, logp[1:])]
    tail = rets[-48:]
    mean = sum(tail) / len(tail)
    vol = math.sqrt(sum((r - mean) ** 2 for r in tail) / len(tail)) or 1e-6

    ema_spread = (_ema(logp, 12) - _ema(logp, 48)) / max(vol, 1e-6)
    momentum = (logp[-1] - logp[-25]) / (vol * math.sqrt(24))
    # Both terms are already in vol units; tanh keeps conviction bounded
    # so a vertical move cannot demand a lottery-sized position.
    score = math.tanh(0.55 * ema_spread / 6.0 + 0.45 * momentum / 3.0)
    return AssetSignal(asset, max(-1.0, min(1.0, score)), vol)


def allocate(signals: list[AssetSignal], cfg: RiskConfig) -> dict[str, float]:
    """Vol-normalised target weights (fraction of equity, signed)."""
    raw: dict[str, float] = {}
    for s in signals:
        if abs(s.score) < cfg.signal_floor or s.vol <= 0:
            raw[s.asset] = 0.0
            continue
        vol_scale = min(1.6, cfg.target_vol / s.vol)
        raw[s.asset] = max(-cfg.per_asset_cap,
                           min(cfg.per_asset_cap, s.score * cfg.per_asset_cap * vol_scale))
    gross = sum(abs(v) for v in raw.values())
    if gross > cfg.gross_cap:
        raw = {k: v * cfg.gross_cap / gross for k, v in raw.items()}
    return raw


def daily_guard(equity: float, day_start: float, day_peak: float, cfg: RiskConfig) -> str:
    """'lock' banks a good day, 'stop' brakes a bad one, else 'run'."""
    if day_start <= 0 or equity <= 0:
        return "stop"
    day_ret = equity / day_start - 1.0
    if day_ret >= cfg.daily_lock:
        return "lock"
    if day_peak > 0 and equity / day_peak - 1.0 <= -cfg.trail_brake and day_ret > 0:
        return "lock"
    if day_ret <= cfg.daily_stop:
        return "stop"
    return "run"


def order_delta(target_notional: float, current_notional: float, equity: float,
                cfg: RiskConfig | None = None) -> float:
    """Next staged step toward target; 0.0 means do not trade.

    Staging in <=20%-of-equity steps both respects the venue's 25%
    single-order rule and builds the >=10 window fills from ordinary
    entries, trims and exits rather than wash trades.
    """
    cfg = cfg or RiskConfig()
    if equity <= 0:
        return 0.0
    delta = target_notional - current_notional
    if abs(delta) < cfg.min_delta_frac * equity and target_notional != 0.0:
        return 0.0
    cap = cfg.order_step_cap * equity
    return max(-cap, min(cap, delta))


def tag(commit8: str, n: int) -> str:
    """Repo-to-tape client_order_id: mf1.<commit8>.<n>."""
    if not COMMIT8_RE.match(commit8 or ""):
        raise ValueError("commit8 must be the first 8 hex chars of the submitted commit")
    if n < 1:
        raise ValueError("order counter starts at 1")
    return f"mf1.{commit8}.{n}"
