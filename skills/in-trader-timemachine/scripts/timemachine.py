"""CLI Monte Carlo session replay for Indian equities & F&O."""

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
from india_trader.ist_clock import get_market_status
from india_trader.simulator import run_time_machine


def main() -> None:
    parser = argparse.ArgumentParser(description="10,000-run intraday Time Machine simulation for NSE/BSE.")
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--exchange", default="NSE")
    parser.add_argument("--side", default="BUY", choices=["BUY", "SELL"])
    parser.add_argument("--entry", type=float, required=True)
    parser.add_argument("--stop", type=float, required=True)
    parser.add_argument("--target", type=float, required=True)
    parser.add_argument("--qty", type=int, default=1)
    parser.add_argument("--segment", default="EQ_MIS", choices=["EQ_MIS", "EQ_CNC", "FUT", "OPT"])
    parser.add_argument("--interval", default="5m")
    parser.add_argument("--days", type=int, default=15)
    parser.add_argument("--sims", type=int, default=10000)
    parser.add_argument("--slippage-bps", type=float, default=2.0, help="Per-leg slippage in bps (default: 2.0)")
    parser.add_argument("--bars-remaining", type=int, default=0, help="Override remaining 5m bars before MIS cutoff")
    parser.add_argument("--broker", default=None)
    args = parser.parse_args()

    cfg = load_config()
    adapter = get_broker_adapter(cfg, broker_name=args.broker)
    candles = adapter.get_historical_candles(args.symbol, interval=args.interval, days=args.days, exchange=args.exchange)
    if len(candles) < 10:
        print_json({"error": "Insufficient historical bars for simulation", "count": len(candles)})
        return

    bars_rem = args.bars_remaining
    if bars_rem <= 0:
        mkt = get_market_status(mis_cutoff=cfg.get("mis_square_off_ist", "15:15"), cache_dir=cfg.get("cache_dir"))
        mins = mkt.get("minutes_to_mis_cutoff") or 180
        bars_rem = max(6, mins // 5)

    sim = run_time_machine(
        candles,
        entry_price=args.entry,
        stop_price=args.stop,
        target_price=args.target,
        side=args.side,
        qty=args.qty,
        segment=args.segment,
        bars_remaining=bars_rem,
        simulations=args.sims,
        slippage_bps=args.slippage_bps,
    )
    sim["symbol"] = args.symbol.upper()
    sim["source"] = adapter.name
    print_json(sim)


if __name__ == "__main__":
    main()
