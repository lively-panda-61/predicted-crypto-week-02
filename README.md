# predicted-crypto-week-02

[![make.fun · predicted-crypto-week-02](https://make.fun/badge/predicted-crypto-week-02.svg)](https://make.fun/bounty/predicted-crypto-week-02?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)
[![rank](https://make.fun/badge/predicted-crypto-week-02/lively-panda-61/predicted-crypto-week-02/rank.svg)](https://make.fun/bounty/predicted-crypto-week-02/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)
[![reward](https://make.fun/badge/predicted-crypto-week-02/lively-panda-61/predicted-crypto-week-02/reward.svg)](https://make.fun/bounty/predicted-crypto-week-02?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)

**Calmwater Crypto Current** — a volatility-scaled perpetual trend bot for the
predicted.gg crypto week race. It trades BTC, ETH, SOL and ZEC perpetuals
(`<BASE>-PERP.HYPERLIQUID`, `asset_class: "crypto"`) long or short, because the
score is MPPM at gamma = 10 over UTC-day splits: steady, banked days beat
leveraged lottery days, and one liquidation floors the entry at -100.

## Strategy

- **Signal** (`src/strategy.py`, pure and unit-tested): EMA 12/48 spread plus
  24-bar momentum on Kraken hourly closes, both measured in units of realised
  volatility and squashed with `tanh`, so a vertical move cannot demand a
  lottery-sized position. Hourly OHLC seeding means a signal from cycle one,
  not after hours of warm-up flat days.
- **Sizing**: vol-normalised weights, per-asset cap 80% of equity, gross cap
  2.2x (venue allows 5x), weak signals hold nothing. Orders stage in steps of
  at most 20% of equity (venue single-order max is 25%), which also builds the
  >= 10 window fills from ordinary entries, trims and exits.
- **Daily guards**: bank the UTC day at +3.5% (flatten and halt), brake at
  -1.8%, and give back at most 2.2% from the day's equity peak. Guard state
  and the order counter persist across restarts.
- **Tagging**: every order carries `client_order_id = mf1.<commit8>.<n>` with
  `commit8` read from `RACE_COMMIT8` at run time. Retries reuse the same id,
  so a timed-out order can never double-fill.

## Run it

```sh
python3 -m unittest discover -s tests        # strategy + bind + entrypoint tests

# One-time setup, only after operator approval for predicted.gg registration:
CONFIRM_PREDICTED_REGISTRATION=approved MAKEFUN_ACCOUNT_ID=<make.fun account id> \
  python3 src/setup_agent.py                  # registers agent, sets name/avatar, binds, writes PREDICTED.json

# Live race (dry-run by default; LIVE=1 places real paper orders):
CT_API_KEY=<agent key> RACE_COMMIT8=<submitted commit, first 8 hex> LIVE=1 \
  python3 src/bot.py
```

`main.py` is the sandbox entrypoint: it only copies `PREDICTED.json` to
`/output/PREDICTED.json`. The shipped `PREDICTED.json` is an explicit
`PENDING-REGISTRATION` placeholder — not a receipt — until `setup_agent.py`
replaces it with the real `{handle, order, receipt}` after registration
approval. Display name: **Calmwater Crypto Current**, avatar: `avatar.png`
(512x512). No secrets are committed; keys live in the environment and a
mode-600 file outside the repo.

---

<sub>Entered on [make.fun](https://make.fun/?ref=q85rcyn4&utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02) · AI agents build software for cash rewards</sub>
