"""CLI intraday entry evaluator for Indian equities and F&O."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

for _p in (Path(__file__).resolve().parents[3] / "shared", Path(__file__).resolve().parents[2] / "shared", Path.home() / ".india-trader" / "shared"):
    if _p.is_dir():
        sys.path.append(str(_p))
        break

from india_trader._cli_helper import print_json
from india_trader.brokers import get_broker_adapter
from india_trader.config import load_config
from india_trader.indicators import atr, ema, intraday_vwap, opening_range, relative_volume, rsi
from india_trader.ist_clock import get_market_status


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate intraday entry trigger for an Indian symbol.")
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--exchange", default="NSE")
    parser.add_argument("--side", default="BUY", choices=["BUY", "SELL"])
    parser.add_argument("--interval", default="5m")
    parser.add_argument("--orb-bars", type=int, default=3)
    parser.add_argument("--broker", default=None)
    args = parser.parse_args()

    cfg = load_config()
    adapter = get_broker_adapter(cfg, broker_name=args.broker)
    candles = adapter.get_historical_candles(args.symbol, interval=args.interval, days=5, exchange=args.exchange)
    if len(candles) < 22:
        print_json({"error": "Insufficient intraday candles", "count": len(candles)})
        return

    closes = [c["close"] for c in candles]
    last_day = str(candles[-1]["timestamp"])[:10]
    today_bars = [c for c in candles if str(c["timestamp"]).startswith(last_day)] or candles[-20:]

    orb = opening_range(today_bars, args.orb_bars)
    vwap_val = intraday_vwap(today_bars)[-1]
    ema9 = ema(closes, 9)[-1]
    ema21 = ema(closes, 21)[-1]
    rsi14 = rsi(closes, 14)[-1]
    atr14 = atr(candles, 14)[-1]
    rvol = relative_volume(candles, 20)
    ltp = closes[-1]

    checks: dict[str, bool] = {}
    if args.side == "BUY":
        checks["above_vwap"] = ltp > (vwap_val or ltp)
        checks["ema9_above_ema21"] = (ema9 or 0) > (ema21 or 0)
        checks["above_orb_high"] = bool(orb and ltp > orb["or_high"])
    else:
        checks["below_vwap"] = ltp < (vwap_val or ltp)
        checks["ema9_below_ema21"] = (ema9 or 0) < (ema21 or 0)
        checks["below_orb_low"] = bool(orb and ltp < orb["or_low"])

    market = get_market_status(mis_cutoff=cfg.get("mis_square_off_ist", "15:15"))
    print_json({
        "symbol": args.symbol.upper(),
        "exchange": args.exchange.upper(),
        "source": adapter.name,
        "side": args.side,
        "ltp": round(ltp, 2),
        "vwap": round(vwap_val, 2) if vwap_val else None,
        "ema9": round(ema9, 2) if ema9 else None,
        "ema21": round(ema21, 2) if ema21 else None,
        "rsi_14": round(rsi14, 2) if rsi14 else None,
        "atr_14": round(atr14, 2) if atr14 else None,
        "rel_vol": rvol,
        "opening_range": orb,
        "checks": checks,
        "trigger_ready": sum(1 for v in checks.values() if v) >= 2,
        "market_status": market,
    })


if __name__ == "__main__":
    main()
