import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.strategy import (
    AssetSignal,
    RiskConfig,
    allocate,
    daily_guard,
    order_delta,
    signal_for,
    tag,
)


def rising(n=80, start=100.0, step=0.004):
    return [start * (1 + step) ** i for i in range(n)]


def falling(n=80, start=100.0, step=0.004):
    return [start * (1 - step) ** i for i in range(n)]


class SignalTests(unittest.TestCase):
    def test_uptrend_is_positive_and_bounded(self):
        s = signal_for("BTC", rising())
        self.assertGreater(s.score, 0.2)
        self.assertLessEqual(abs(s.score), 1.0)

    def test_downtrend_is_negative(self):
        self.assertLess(signal_for("ETH", falling()).score, -0.2)

    def test_flat_market_is_near_zero(self):
        self.assertLess(abs(signal_for("SOL", [50.0] * 80).score), 0.05)

    def test_short_history_is_neutral(self):
        self.assertEqual(signal_for("ZEC", [10.0, 11.0]).score, 0.0)

    def test_bad_prices_ignored(self):
        s = signal_for("BTC", rising() + [float("nan"), -1.0, 0.0])
        self.assertTrue(math.isfinite(s.score))


class AllocationTests(unittest.TestCase):
    def test_gross_and_per_asset_caps(self):
        cfg = RiskConfig()
        sigs = [AssetSignal(a, 1.0, 0.01) for a in ("BTC", "ETH", "SOL", "ZEC")]
        w = allocate(sigs, cfg)
        self.assertLessEqual(sum(abs(v) for v in w.values()), cfg.gross_cap + 1e-9)
        self.assertTrue(all(abs(v) <= cfg.per_asset_cap + 1e-9 for v in w.values()))

    def test_weak_signal_gets_no_weight(self):
        w = allocate([AssetSignal("BTC", 0.05, 0.01)], RiskConfig())
        self.assertEqual(w["BTC"], 0.0)

    def test_higher_vol_gets_less_weight(self):
        w = allocate(
            [AssetSignal("BTC", 0.8, 0.005), AssetSignal("ZEC", 0.8, 0.03)],
            RiskConfig(),
        )
        self.assertGreater(w["BTC"], w["ZEC"])


class GuardTests(unittest.TestCase):
    def test_daily_lock_and_stop(self):
        cfg = RiskConfig()
        self.assertEqual(daily_guard(104.0, 100.0, 103.0, cfg), "lock")
        self.assertEqual(daily_guard(98.0, 100.0, 100.0, cfg), "stop")
        self.assertEqual(daily_guard(100.5, 100.0, 100.5, cfg), "run")

    def test_trailing_brake(self):
        cfg = RiskConfig()
        self.assertEqual(daily_guard(101.0, 100.0, 104.0, cfg), "lock")


class OrderTests(unittest.TestCase):
    def test_tag_format(self):
        self.assertEqual(tag("abcdef12", 7), "mf1.abcdef12.7")
        with self.assertRaises(ValueError):
            tag("nope", 1)

    def test_order_step_capped_at_twenty_percent_equity(self):
        d = order_delta(target_notional=900.0, current_notional=0.0, equity=1000.0)
        self.assertEqual(d, 200.0)

    def test_small_delta_is_skipped_unless_flattening(self):
        self.assertEqual(order_delta(505.0, 500.0, 1000.0), 0.0)
        self.assertEqual(order_delta(0.0, 15.0, 1000.0), -15.0)


if __name__ == "__main__":
    unittest.main()
