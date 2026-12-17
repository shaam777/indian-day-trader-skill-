"""Unit tests for india-day-trader-skill core logic, charges, clock, simulator, and safety gates."""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared"))

from india_trader.brokers import GrowwAdapter, ZerodhaAdapter
from india_trader.brokers.base import LiveOrderBlockedError, OrderRequest, enforce_live_confirmation
from india_trader.brokers.groww import generate_totp
from india_trader.brokers.paper import PaperLedger
from india_trader.brokers.yahoo_fallback import to_yahoo_symbol
from india_trader.config import DEFAULT_CONFIG
from india_trader.costs import estimate_round_trip_charges
from india_trader.indicators import atr, ema, intraday_vwap, opening_range, relative_volume, rsi
from india_trader.ist_clock import IST, get_market_status, is_trading_day
from india_trader.risk import evaluate_trade_risk, size_position
from india_trader.simulator import extract_intraday_returns, run_time_machine


def _sample_candles(n: int = 40, start_px: float = 100.0, multi_day: bool = False) -> list[dict]:
    candles = []
    px = start_px
    for i in range(n):
        step = 0.4 if i % 3 != 0 else -0.25
        day_num = 15 if (not multi_day or i < n // 2) else 16
        # Inject an overnight +5% gap on day switch when multi_day=True
        if multi_day and i == n // 2:
            px = px * 1.05
        o = px
        c = px + step
        h = max(o, c) + 0.3
        low_px = min(o, c) - 0.2
        candles.append({
            "timestamp": f"2026-12-{day_num:02d}T09:{15 + (i % 45):02d}:00+05:30",
            "open": round(o, 2),
            "high": round(h, 2),
            "low": round(low_px, 2),
            "close": round(c, 2),
            "volume": 10000 + (i * 250),
        })
        px = c
    return candles


class TestIndianCostsAndClock(unittest.TestCase):
    def test_april_2026_fno_stt_and_march_2026_nse_charges(self) -> None:
        # Nifty futures 1 lot (75 * 25000 = 18,75,000 sell value) -> 0.05% STT = ~938
        fut = estimate_round_trip_charges("FUT", qty=75, buy_price=24900.0, sell_price=25000.0)
        self.assertEqual(fut.stt, 938.0)
        self.assertAlmostEqual(fut.exchange_txn, round((1867500 + 1875000) * 0.0000183, 2), places=2)

        # Options sell STT 0.15%, exchange txn 0.03553%
        opt = estimate_round_trip_charges("OPT", qty=100, buy_price=200.0, sell_price=220.0)
        self.assertEqual(opt.stt, 33.0)
        self.assertAlmostEqual(opt.exchange_txn, round(42000 * 0.0003553, 2), places=2)

    def test_mis_round_trip_charges(self) -> None:
        res = estimate_round_trip_charges("EQ_MIS", qty=100, buy_price=500.0, sell_price=510.0)
        self.assertEqual(res.gross_pnl, 1000.0)
        self.assertGreater(res.stt, 0.0)
        self.assertGreater(res.total_charges, 30.0)
        self.assertAlmostEqual(res.net_pnl, 1000.0 - res.total_charges, places=2)

    def test_ist_market_sessions_and_2027_fixed_holidays(self) -> None:
        pre = get_market_status(datetime(2026, 12, 15, 9, 5, tzinfo=IST))
        self.assertEqual(pre["session"], "PRE_OPEN_ORDER_ENTRY")
        self.assertFalse(pre["can_place_new_mis"])
        self.assertTrue(pre["holiday_calendar_verified"])

        live = get_market_status(datetime(2026, 12, 15, 11, 0, tzinfo=IST))
        self.assertEqual(live["session"], "CONTINUOUS_TRADING")
        self.assertTrue(live["can_place_new_mis"])

        cutoff = get_market_status(datetime(2026, 12, 15, 15, 20, tzinfo=IST))
        self.assertEqual(cutoff["session"], "MIS_SQUARE_OFF_WINDOW")
        self.assertFalse(cutoff["can_place_new_mis"])

        holiday = get_market_status(datetime(2026, 12, 25, 11, 0, tzinfo=IST))
        self.assertFalse(holiday["is_trading_day"])
        self.assertEqual(holiday["reason"], "Christmas")

        # 26 Jan 2027 (Tuesday) must be closed as Republic Day even before 2027 NSE circular is cached
        open_2027, reason_2027, verified_2027 = is_trading_day(date(2027, 1, 26))
        self.assertFalse(open_2027)
        self.assertEqual(reason_2027, "Republic Day")
        self.assertFalse(verified_2027)

        status_2027_open = get_market_status(datetime(2027, 1, 27, 11, 0, tzinfo=IST))
        self.assertTrue(status_2027_open["is_trading_day"])
        self.assertFalse(status_2027_open["holiday_calendar_verified"])
        self.assertIsNotNone(status_2027_open["calendar_warning"])


class TestIndicatorsAndYahooMapping(unittest.TestCase):
    def test_indicators(self) -> None:
        candles = _sample_candles(30)
        closes = [c["close"] for c in candles]
        self.assertIsNotNone(ema(closes, 9)[-1])
        self.assertIsNotNone(rsi(closes, 14)[-1])
        self.assertIsNotNone(atr(candles, 14)[-1])
        self.assertEqual(len(intraday_vwap(candles)), 30)
        orb = opening_range(candles, 3)
        self.assertIsNotNone(orb)
        self.assertGreater(orb["or_high"], orb["or_low"])
        # Forming bar with 0 volume should fall back to last completed bar
        candles_with_forming = candles + [{"timestamp": "2026-12-15T10:00:00+05:30", "open": 105, "high": 105, "low": 105, "close": 105, "volume": 0}]
        rvol = relative_volume(candles_with_forming, 10)
        self.assertIsNotNone(rvol)
        self.assertGreater(rvol, 0.0)

    def test_yahoo_symbols(self) -> None:
        self.assertEqual(to_yahoo_symbol("RELIANCE", "NSE"), "RELIANCE.NS")
        self.assertEqual(to_yahoo_symbol("TCS", "BSE"), "TCS.BO")
        self.assertEqual(to_yahoo_symbol("NIFTY", "NSE"), "^NSEI")


class TestRiskAndBudget(unittest.TestCase):
    def test_lot_size_rounding_for_fno(self) -> None:
        sizing = size_position(
            capital_inr=100000,
            entry_price=200.0,
            stop_price=190.0,
            risk_pct=2.0,
            leverage=1.0,
            lot_size=75,
        )
        self.assertEqual(sizing["lots"], 2)
        self.assertEqual(sizing["qty"], 150)

    def test_risk_blocks_be_fno_ban_and_circuit(self) -> None:
        be_block = evaluate_trade_risk(
            DEFAULT_CONFIG,
            symbol="ABC",
            segment="EQ_MIS",
            product="MIS",
            side="BUY",
            qty=10,
            entry_price=100.0,
            stop_price=98.0,
            target_price=105.0,
            series="BE",
        )
        self.assertFalse(be_block["approved"])
        self.assertTrue(any("MIS blocked" in b for b in be_block["blocks"]))

        ban_block = evaluate_trade_risk(
            DEFAULT_CONFIG,
            symbol="SAIL",
            segment="FUT",
            product="NRML",
            side="BUY",
            qty=100,
            entry_price=120.0,
            stop_price=118.0,
            target_price=125.0,
            in_fno_ban=True,
            lot_size=100,
        )
        self.assertFalse(ban_block["approved"])
        self.assertTrue(any("F&O Ban List" in b for b in ban_block["blocks"]))

        circuit_block = evaluate_trade_risk(
            DEFAULT_CONFIG,
            symbol="XYZ",
            segment="EQ_MIS",
            product="MIS",
            side="BUY",
            qty=10,
            entry_price=99.5,
            stop_price=97.0,
            target_price=105.0,
            upper_circuit=100.0,
        )
        self.assertFalse(circuit_block["approved"])
        self.assertTrue(any("upper circuit" in b for b in circuit_block["blocks"]))


class TestPaperLedgerAndSafetyGate(unittest.TestCase):
    def test_paper_round_trip_and_safety_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "ledger.db"
            ledger = PaperLedger(db, initial_capital_inr=100000.0)
            buy = OrderRequest("SBIN", "NSE", "BUY", 50, "MARKET", "MIS", segment="EQ_MIS")
            sell = OrderRequest("SBIN", "NSE", "SELL", 50, "MARKET", "MIS", segment="EQ_MIS")
            ledger.execute_order(buy, fill_price=800.0)
            res = ledger.execute_order(sell, fill_price=820.0)
            self.assertEqual(res["realized_gross_pnl"], 1000.0)
            self.assertGreater(res["charges"], 0.0)
            self.assertLess(res["realized_net_pnl"], 1000.0)
            summary = ledger.get_summary()
            self.assertEqual(len(summary["open_positions"]), 0)
            self.assertGreater(summary["cash_balance_inr"], 100000.0)

        with self.assertRaises(LiveOrderBlockedError):
            enforce_live_confirmation({"paper": True, "require_explicit_yes": True}, "YES")
        with self.assertRaises(LiveOrderBlockedError):
            enforce_live_confirmation({"paper": False, "require_explicit_yes": True}, "yes")
        with self.assertRaises(LiveOrderBlockedError):
            enforce_live_confirmation(
                {"paper": False, "require_explicit_yes": True},
                "YES",
                require_tty=True,
                interactive_confirmed=False,
            )
        enforce_live_confirmation(
            {"paper": False, "require_explicit_yes": True},
            "YES",
            require_tty=True,
            interactive_confirmed=True,
        )

    def test_groww_and_zerodha_adapters(self) -> None:
        self.assertEqual(generate_totp("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", for_time=59), "287082")
        groww = GrowwAdapter(DEFAULT_CONFIG)
        self.assertEqual(groww._groww_segment("NSE"), ("NSE", "CASH"))
        self.assertEqual(groww._groww_segment("NFO"), ("NSE", "FNO"))
        with self.assertRaises(LiveOrderBlockedError):
            groww.place_order(OrderRequest("SBIN", "NSE", "BUY", 10, "MARKET", "MIS"), confirm_token="YES")

        kite = ZerodhaAdapter(DEFAULT_CONFIG)
        params = kite.build_order_params(
            OrderRequest("INFY", "NSE", "BUY", 5, "LIMIT", "MIS", price=1850.0)
        )
        self.assertEqual(params["tradingsymbol"], "INFY")
        self.assertEqual(params["product"], "MIS")
        self.assertEqual(params["price"], 1850.0)
        with self.assertRaises(LiveOrderBlockedError):
            kite.place_order(OrderRequest("INFY", "NSE", "BUY", 5, "MARKET", "MIS"), confirm_token="YES")


class TestTimeMachine(unittest.TestCase):
    def test_monte_carlo_skips_overnight_gaps_and_applies_slippage(self) -> None:
        candles = _sample_candles(50, multi_day=True)
        returns, skipped = extract_intraday_returns(candles)
        self.assertEqual(skipped, 1)
        self.assertTrue(all(abs(r) < 0.02 for r in returns))

        no_slip = run_time_machine(
            candles,
            entry_price=110.0,
            stop_price=108.0,
            target_price=114.0,
            side="BUY",
            qty=25,
            segment="EQ_MIS",
            bars_remaining=20,
            simulations=500,
            slippage_bps=0.0,
        )
        with_slip = run_time_machine(
            candles,
            entry_price=110.0,
            stop_price=108.0,
            target_price=114.0,
            side="BUY",
            qty=25,
            segment="EQ_MIS",
            bars_remaining=20,
            simulations=500,
            slippage_bps=5.0,
        )
        self.assertEqual(with_slip["overnight_gaps_skipped"], 1)
        self.assertLess(with_slip["expected_net_pnl_inr"], no_slip["expected_net_pnl_inr"])
        total_pct = with_slip["prob_target_pct"] + with_slip["prob_stop_pct"] + with_slip["prob_mis_cutoff_exit_pct"]
        self.assertAlmostEqual(total_pct, 100.0, places=1)


if __name__ == "__main__":
    unittest.main()
