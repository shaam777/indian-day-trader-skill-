"""Tests for NSEClient, broker HTTP adapters, and all 11 skill CLI scripts."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared"))

from india_trader.brokers import (
    AngelOneAdapter,
    DhanAdapter,
    FyersAdapter,
    GrowwAdapter,
    UpstoxAdapter,
    YahooFallbackAdapter,
    ZerodhaAdapter,
)
from india_trader.brokers.base import OrderRequest
from india_trader.config import DEFAULT_CONFIG
from india_trader.nse_client import NSEBlockedError, NSEClient


class _FakeHTTPResp:
    def __init__(self, body: str | bytes, status: int = 200, headers: dict | None = None) -> None:
        self._bytes = body.encode("utf-8") if isinstance(body, str) else body
        self.status = status
        self.headers = headers or {}

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self) -> _FakeHTTPResp:
        return self

    def __exit__(self, *args: object) -> None:
        return None


class TestNSEClient(unittest.TestCase):
    def test_csv_parsers_and_holiday_sync(self) -> None:
        equity_csv = (
            "SYMBOL,NAME OF COMPANY,SERIES,DATE OF LISTING,PAID UP VALUE,MARKET LOT,ISIN NUMBER,FACE VALUE\n"
            "JIOFIN,Jio Financial Services Limited,EQ,21-AUG-2023,10,1,INE758E01017,10\n"
            "PENNYBE,Penny Test Ltd,BE,01-JAN-2020,10,1,INE000000001,10\n"
        )
        nifty_csv = "Company Name,Industry,Symbol,Series,ISIN Code\nReliance Industries Ltd.,Oil,RELIANCE,EQ,INE002A01018\n"
        ban_csv = "Securities in Ban For Trade Date 15-DEC-2026:\n1,SAIL\n2,MANAPPURAM\n"
        lots_csv = "UNDERLYING,SYMBOL,DEC-26\nNIFTY,NIFTY,75\nJio Fin,JIOFIN,2350\n"
        bulk_csv = "Date,Symbol,Security Name,Client Name,Buy/Sell,Quantity Traded,Trade Price / Wght. Avg. Price,Remarks\n15-DEC-2026,SBIN,SBI,FUND A,BUY,100000,810.0,-\n"
        block_csv = "Date,Symbol,Security Name,Client Name,Buy/Sell,Quantity Traded,Trade Price / Wght. Avg. Price\n15-DEC-2026,TCS,TCS,FUND B,SELL,50000,4100.0\n"
        hol_json = json.dumps({"CM": [{"tradingDate": "26-Jan-2027", "description": "Republic Day"}]})

        with tempfile.TemporaryDirectory() as tmp:
            client = NSEClient(cache_dir=tmp)

            def fake_get_bytes(url: str, headers=None, warm_nse=True) -> bytes:
                if "EQUITY_L.csv" in url:
                    return equity_csv.encode("utf-8")
                if "ind_nifty50list.csv" in url:
                    return nifty_csv.encode("utf-8")
                if "fo_secban.csv" in url:
                    return ban_csv.encode("utf-8")
                if "fo_mktlots.csv" in url:
                    return lots_csv.encode("utf-8")
                if "bulk.csv" in url:
                    return bulk_csv.encode("utf-8")
                if "block.csv" in url:
                    return block_csv.encode("utf-8")
                if "holiday-master" in url:
                    return hol_json.encode("utf-8")
                raise AssertionError(f"Unexpected URL: {url}")

            with patch.object(client, "_get_bytes", side_effect=fake_get_bytes):
                self.assertEqual(client.get_company_name("JIOFIN"), "Jio Financial Services Limited")
                self.assertEqual(client.get_equity_series("PENNYBE"), "BE")
                self.assertEqual(client.get_index_constituents("NIFTY 50")[0]["symbol"], "RELIANCE")
                self.assertEqual(client.get_fno_ban_list(), ["MANAPPURAM", "SAIL"])
                self.assertEqual(client.get_fno_lot_sizes()["JIOFIN"], 2350)
                deals = client.get_bulk_block_deals()
                self.assertEqual(deals["BULK_DEALS_DATA"][0]["Symbol"], "SBIN")
                self.assertEqual(deals["BLOCK_DEALS_DATA"][0]["Symbol"], "TCS")
                holidays = client.sync_holidays()
                self.assertEqual(holidays[2027]["2027-01-26"], "Republic Day")

    def test_403_raises_nse_blocked_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = NSEClient(cache_dir=tmp)
            err = urllib.error.HTTPError("https://www.nseindia.com", 403, "Forbidden", {}, None)
            self.addCleanup(err.close)
            with patch.object(client.opener, "open", side_effect=err):
                with self.assertRaises(NSEBlockedError):
                    client.get_corporate_announcements("SBIN")


class TestBrokerHTTPAdapters(unittest.TestCase):
    def _cfg_with_tokens(self) -> dict:
        cfg = json.loads(json.dumps(DEFAULT_CONFIG))
        cfg["paper"] = False
        cfg["brokers"]["fyers"].update({"client_id": "FY1", "access_token": "TOK1"})
        cfg["brokers"]["groww"].update({"api_key": "GK1", "access_token": "GTOK1"})
        cfg["brokers"]["zerodha"].update({"api_key": "ZK1", "access_token": "ZTOK1"})
        cfg["brokers"]["angelone"].update({"api_key": "AK1", "jwt_token": "AJWT1"})
        cfg["brokers"]["upstox"].update({"api_key": "UK1", "access_token": "UTOK1"})
        cfg["brokers"]["dhan"].update({"client_id": "DC1", "access_token": "DTOK1"})
        return cfg

    def test_fyers_groww_angel_upstox_dhan_yahoo_http(self) -> None:
        cfg = self._cfg_with_tokens()

        with patch("india_trader.brokers.fyers.http_json") as m_fyers:
            m_fyers.return_value = {"d": [{"v": {"lp": 810.5}}]}
            self.assertEqual(FyersAdapter(cfg).get_quote("SBIN")["ltp"], 810.5)
            m_fyers.return_value = {"candles": [[1797328800, 800, 812, 798, 810, 1000]]}
            self.assertEqual(len(FyersAdapter(cfg).get_historical_candles("SBIN")), 1)

        with patch("india_trader.brokers.groww.http_json") as m_groww:
            m_groww.return_value = {"payload": {"last_price": 212.5, "upper_circuit_limit": 250.0}}
            q = GrowwAdapter(cfg).get_quote("JIOFIN")
            self.assertEqual(q["ltp"], 212.5)
            self.assertEqual(q["upper_circuit"], 250.0)
            m_groww.return_value = {"payload": {"candles": [[1797328800, 210, 213, 209, 212, 500]]}}
            self.assertEqual(len(GrowwAdapter(cfg).get_historical_candles("JIOFIN")), 1)

        with patch("india_trader.brokers.angelone.http_json") as m_angel:
            m_angel.return_value = {"data": {"fetched": [{"ltp": 1200.0}]}}
            self.assertEqual(AngelOneAdapter(cfg).get_quote("TCS", symbol_token="11536")["ltp"], 1200.0)

        with patch("india_trader.brokers.upstox.http_json") as m_upstox:
            m_upstox.return_value = {"data": {"NSE_EQ|1": {"last_price": 500.0}}}
            self.assertEqual(UpstoxAdapter(cfg).get_quote("SBIN", instrument_key="NSE_EQ|1")["ltp"], 500.0)

        with patch("india_trader.brokers.dhan.http_json") as m_dhan:
            m_dhan.return_value = {"data": {"NSE_EQ": {"3045": {"last_price": 812.0}}}}
            self.assertEqual(DhanAdapter(cfg).get_quote("SBIN", security_id="3045")["ltp"], 812.0)

        with patch("india_trader.brokers.yahoo_fallback.http_json") as m_yf:
            m_yf.return_value = {
                "chart": {
                    "result": [{
                        "timestamp": [1797328800],
                        "indicators": {"quote": [{"open": [800], "high": [812], "low": [799], "close": [811], "volume": [100]}]},
                    }]
                }
            }
            self.assertEqual(YahooFallbackAdapter(cfg).get_quote("SBIN")["ltp"], 811.0)

    def test_zerodha_http_quote_and_live_order(self) -> None:
        cfg = self._cfg_with_tokens()
        with patch("india_trader.brokers.zerodha.http_json", return_value={"data": {"NSE:INFY": {"last_price": 1850.0}}}):
            self.assertEqual(ZerodhaAdapter(cfg).get_quote("INFY")["ltp"], 1850.0)

        with patch("urllib.request.urlopen", return_value=_FakeHTTPResp('{"status":"success","data":{"order_id":"Z123"}}')):
            res = ZerodhaAdapter(cfg).place_order(
                OrderRequest("INFY", "NSE", "BUY", 1, "MARKET", "MIS"),
                confirm_token="YES",
            )
            self.assertEqual(res["data"]["order_id"], "Z123")


class TestAll11SkillCLIs(unittest.TestCase):
    def _run_cli(self, rel_script: str, args: list[str], env_extra: dict[str, str]) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.update(env_extra)
        return subprocess.run(
            [sys.executable, str(ROOT / "skills" / rel_script), *args],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )

    def test_offline_clis_and_integrated_broker_risk_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_data = {
                "paper": True,
                "capital_inr": 100000,
                "max_risk_per_trade_pct": 1.0,
                "min_risk_reward": 2.0,
                "ledger_path": str(Path(tmp) / "ledger.db"),
                "alerts_path": str(Path(tmp) / "alerts.json"),
                "cache_dir": str(Path(tmp) / "cache"),
            }
            cfg_path.write_text(json.dumps(cfg_data), encoding="utf-8")
            env = {"INDIA_TRADER_CONFIG": str(cfg_path)}

            # 1. alerts status & add/list
            r_status = self._run_cli("in-trader-alerts/scripts/alerts.py", ["status"], env)
            self.assertEqual(r_status.returncode, 0)
            self.assertIn("session", json.loads(r_status.stdout))

            r_add = self._run_cli("in-trader-alerts/scripts/alerts.py", ["add", "--symbol", "SBIN", "--direction", "ABOVE", "--price", "850"], env)
            self.assertEqual(r_add.returncode, 0)

            # 2. budget
            r_bud = self._run_cli("in-trader-budget/scripts/budget.py", ["--symbol", "SBIN", "--entry", "810", "--stop", "800"], env)
            self.assertEqual(r_bud.returncode, 0)
            self.assertGreater(json.loads(r_bud.stdout)["qty"], 0)

            # 3. exit_plan
            r_exit = self._run_cli("in-trader-exit/scripts/exit_plan.py", ["--symbol", "SBIN", "--side", "BUY", "--entry", "810", "--atr", "5", "--qty", "50"], env)
            self.assertEqual(r_exit.returncode, 0)
            self.assertEqual(json.loads(r_exit.stdout)["risk_reward"], 2.0)

            # 4. risk_check (--skip-nse)
            r_risk = self._run_cli(
                "in-trader-risk/scripts/risk_check.py",
                ["--symbol", "SBIN", "--qty", "50", "--entry", "810", "--stop", "800", "--target", "830", "--skip-nse"],
                env,
            )
            self.assertEqual(r_risk.returncode, 0)
            self.assertTrue(json.loads(r_risk.stdout)["approved"])

            # 5. broker order MUST reject missing stop/target and poor R:R
            r_bad1 = self._run_cli(
                "in-trader-broker/scripts/broker.py",
                ["order", "--symbol", "SBIN", "--side", "BUY", "--qty", "50", "--price", "810", "--skip-nse"],
                env,
            )
            self.assertNotEqual(r_bad1.returncode, 0)
            self.assertTrue(json.loads(r_bad1.stdout)["rejected_by_risk_gate"])

            r_bad2 = self._run_cli(
                "in-trader-broker/scripts/broker.py",
                ["order", "--symbol", "SBIN", "--side", "BUY", "--qty", "50", "--price", "810", "--stop", "800", "--target", "815", "--skip-nse"],
                env,
            )
            self.assertNotEqual(r_bad2.returncode, 0)
            self.assertTrue(json.loads(r_bad2.stdout)["rejected_by_risk_gate"])

            # 6. broker order accepts valid 2R trade, and --closing-order closes it
            r_ok = self._run_cli(
                "in-trader-broker/scripts/broker.py",
                ["order", "--symbol", "SBIN", "--side", "BUY", "--qty", "50", "--price", "810", "--stop", "800", "--target", "830", "--skip-nse"],
                env,
            )
            self.assertEqual(r_ok.returncode, 0)
            self.assertEqual(json.loads(r_ok.stdout)["status"], "COMPLETE")

            r_close = self._run_cli(
                "in-trader-broker/scripts/broker.py",
                ["order", "--symbol", "SBIN", "--side", "SELL", "--qty", "50", "--price", "830", "--closing-order", "--skip-nse"],
                env,
            )
            self.assertEqual(r_close.returncode, 0)
            self.assertGreater(json.loads(r_close.stdout)["realized_net_pnl"], 900.0)

    def test_in_process_cli_entrypoints_for_remaining_skills(self) -> None:
        # Exercise scan.py, news.py, entry.py, timemachine.py, analyst.py, smartmoney.py with mocked adapters/NSEClient
        sample_candles = [
            {"timestamp": f"2026-12-15T09:{15 + i:02d}:00+05:30", "open": 100 + i * 0.2, "high": 100.5 + i * 0.2, "low": 99.8 + i * 0.2, "close": 100.2 + i * 0.2, "volume": 5000}
            for i in range(30)
        ]

        class _MockAdapter:
            name = "mock_broker"

            def get_historical_candles(self, *args, **kwargs):
                return sample_candles

            def get_quote(self, symbol, exchange="NSE"):
                return {"symbol": symbol, "ltp": 106.0}

        class _MockNSE:
            def __init__(self, *args, **kwargs):
                pass

            def get_fno_ban_list(self):
                return []

            def get_index_constituents(self, idx):
                return [{"symbol": "SBIN"}]

            def get_company_name(self, sym):
                return "State Bank of India"

            def get_corporate_announcements(self, sym=None):
                return [{"symbol": "SBIN", "desc": "Board Meeting", "an_dt": "15-Dec-2026", "attchmntText": "Update"}]

            def get_financial_results(self, sym):
                return [{"period": "Q2"}]

            def get_shareholding_patterns(self, sym):
                return [{"promoter": "57%"}]

            def get_corporate_actions(self, sym=None):
                return [{"subject": "Dividend"}]

            def get_insider_trading_pit(self, sym=None):
                return [{"symbol": "SBIN"}]

            def get_bulk_block_deals(self):
                return {"BULK_DEALS_DATA": [{"Symbol": "SBIN"}], "BLOCK_DEALS_DATA": []}

            def get_fii_dii_activity(self):
                return [{"category": "FII/FPI", "netValue": "100"}]

        cases = [
            ("in-trader-scanner/scripts/scan.py", ["scan.py", "--symbols", "SBIN"]),
            ("in-trader-news/scripts/news.py", ["news.py", "--symbol", "SBIN"]),
            ("in-trader-entry/scripts/entry.py", ["entry.py", "--symbol", "SBIN"]),
            ("in-trader-timemachine/scripts/timemachine.py", ["timemachine.py", "--symbol", "SBIN", "--entry", "105", "--stop", "103", "--target", "109", "--sims", "100"]),
            ("in-trader-analyst/scripts/analyst.py", ["analyst.py", "--symbol", "SBIN"]),
            ("in-trader-smartmoney/scripts/smartmoney.py", ["smartmoney.py", "--symbol", "SBIN"]),
        ]

        import importlib.util

        for rel, argv in cases:
            spec = importlib.util.spec_from_file_location("cli_mod", ROOT / "skills" / rel)
            assert spec and spec.loader
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            buf = io.StringIO()
            patches = [patch.object(sys, "argv", argv), contextlib.redirect_stdout(buf)]
            if hasattr(mod, "get_broker_adapter"):
                patches.append(patch.object(mod, "get_broker_adapter", return_value=_MockAdapter()))
            if hasattr(mod, "NSEClient"):
                patches.append(patch.object(mod, "NSEClient", _MockNSE))
            if hasattr(mod, "fetch_google_news_india"):
                patches.append(patch.object(mod, "fetch_google_news_india", return_value=[]))
            if hasattr(mod, "fetch_yahoo_symbol_news"):
                patches.append(patch.object(mod, "fetch_yahoo_symbol_news", return_value=[]))
            if hasattr(mod, "fetch_rss_headlines"):
                patches.append(patch.object(mod, "fetch_rss_headlines", return_value=[]))

            with contextlib.ExitStack() as stack:
                for p in patches:
                    stack.enter_context(p)
                mod.main()
            parsed = json.loads(buf.getvalue())
            self.assertIsInstance(parsed, dict, msg=f"Failed JSON output for {rel}")


if __name__ == "__main__":
    unittest.main()
