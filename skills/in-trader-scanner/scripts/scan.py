"""CLI scanner for NSE/BSE equities and F&O underlyings."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
from pathlib import Path

for _p in (Path(__file__).resolve().parents[3] / "shared", Path(__file__).resolve().parents[2] / "shared", Path.home() / ".india-trader" / "shared"):
    if _p.is_dir():
        sys.path.append(str(_p))
        break

from india_trader._cli_helper import print_json
from india_trader.brokers import get_broker_adapter
from india_trader.config import load_config
from india_trader.indicators import atr, intraday_vwap, opening_range, relative_volume, rsi
from india_trader.nse_client import NSEBlockedError, NSEClient

FETCH_ERRORS = (urllib.error.URLError, urllib.error.HTTPError, NSEBlockedError, json.JSONDecodeError, ValueError, RuntimeError, OSError)


def scan_symbol(adapter, symbol: str, exchange: str, interval: str, ban_set: set[str]) -> dict:
    candles = adapter.get_historical_candles(symbol, interval=interval, days=5, exchange=exchange)
    if len(candles) < 15:
        return {"symbol": symbol, "error": "insufficient candles"}

    closes = [c["close"] for c in candles]
    last_day = str(candles[-1]["timestamp"])[:10]
    today_bars = [c for c in candles if str(c["timestamp"]).startswith(last_day)] or candles[-20:]
    vwap_vals = intraday_vwap(today_bars)
    rsi_vals = rsi(closes, 14)
    atr_vals = atr(candles, 14)
    orb = opening_range(today_bars, 3)
    rvol = relative_volume(candles, 20)

    ltp = closes[-1]
    vwap_now = vwap_vals[-1] or ltp
    rsi_now = rsi_vals[-1]
    atr_now = atr_vals[-1]

    signals: list[str] = []
    if ltp > vwap_now:
        signals.append("ABOVE_VWAP")
    else:
        signals.append("BELOW_VWAP")
    if orb and ltp > orb["or_high"]:
        signals.append("ORB_BREAKOUT_LONG")
    elif orb and ltp < orb["or_low"]:
        signals.append("ORB_BREAKDOWN_SHORT")
    if rsi_now is not None:
        if rsi_now <= 32:
            signals.append("RSI_OVERSOLD")
        elif rsi_now >= 68:
            signals.append("RSI_MOMENTUM")
    if rvol is not None and rvol >= 1.5:
        signals.append("VOLUME_SURGE")

    return {
        "symbol": symbol,
        "exchange": exchange,
        "ltp": round(ltp, 2),
        "vwap": round(vwap_now, 2),
        "rsi_14": round(rsi_now, 2) if rsi_now is not None else None,
        "atr_14": round(atr_now, 2) if atr_now is not None else None,
        "rel_vol": rvol,
        "in_fno_ban": symbol.upper() in ban_set,
        "signals": signals,
        "score": len(signals) + (1 if (rvol or 0) >= 1.5 else 0),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Scan NSE/BSE stocks for intraday setups.")
    parser.add_argument("--index", default="NIFTY 50", help="NSE index universe (default: NIFTY 50)")
    parser.add_argument("--symbols", default="", help="Comma-separated symbols (overrides --index)")
    parser.add_argument("--exchange", default="NSE")
    parser.add_argument("--interval", default="5m")
    parser.add_argument("--limit", type=int, default=15)
    parser.add_argument("--broker", default=None)
    args = parser.parse_args()

    cfg = load_config()
    nse = NSEClient(cache_dir=cfg.get("cache_dir"))
    adapter = get_broker_adapter(cfg, broker_name=args.broker)
    warnings: list[str] = []

    ban_set: set[str] = set()
    try:
        ban_set = set(nse.get_fno_ban_list())
    except FETCH_ERRORS as exc:
        warnings.append(f"Could not fetch NSE F&O ban list: {exc}")

    if args.symbols:
        symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    else:
        try:
            rows = nse.get_index_constituents(args.index)
            symbols = [r["symbol"] for r in rows[: args.limit]]
        except FETCH_ERRORS as exc:
            print_json({"error": f"Could not fetch index {args.index}: {exc}", "tip": "Pass --symbols RELIANCE,TCS,HDFCBANK"})
            return

    results = []
    for sym in symbols:
        try:
            results.append(scan_symbol(adapter, sym, args.exchange, args.interval, ban_set))
        except FETCH_ERRORS as exc:
            results.append({"symbol": sym, "error": str(exc)})

    results.sort(key=lambda r: r.get("score", -1), reverse=True)
    print_json({
        "source": adapter.name,
        "interval": args.interval,
        "fno_ban_count": len(ban_set),
        "warnings": warnings,
        "results": results,
    })


if __name__ == "__main__":
    main()
