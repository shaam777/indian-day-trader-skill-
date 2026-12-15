"""CLI exit planner with ATR stops, R:R targets, circuit clamps, and Indian net-P&L."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

for _p in (Path(__file__).resolve().parents[3] / "shared", Path(__file__).resolve().parents[2] / "shared", Path.home() / ".india-trader" / "shared"):
    if _p.is_dir():
        sys.path.append(str(_p))
        break

from india_trader._cli_helper import print_json
from india_trader.config import load_config
from india_trader.costs import estimate_round_trip_charges


def main() -> None:
    parser = argparse.ArgumentParser(description="Plan stop-loss and target for Indian Cash/F&O trade.")
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--side", default="BUY", choices=["BUY", "SELL"])
    parser.add_argument("--entry", type=float, required=True)
    parser.add_argument("--atr", type=float, default=0.0)
    parser.add_argument("--atr-mult", type=float, default=1.5)
    parser.add_argument("--stop", type=float, default=0.0, help="Explicit stop override")
    parser.add_argument("--rr", type=float, default=2.0, help="Target Risk:Reward multiple")
    parser.add_argument("--segment", default="EQ_MIS", choices=["EQ_MIS", "EQ_CNC", "FUT", "OPT"])
    parser.add_argument("--qty", type=int, default=1)
    parser.add_argument("--upper-circuit", type=float, default=0.0)
    parser.add_argument("--lower-circuit", type=float, default=0.0)
    args = parser.parse_args()

    cfg = load_config()
    is_buy = args.side == "BUY"

    if args.stop > 0:
        stop_px = args.stop
    elif args.atr > 0:
        dist = args.atr * args.atr_mult
        stop_px = args.entry - dist if is_buy else args.entry + dist
    else:
        dist = args.entry * 0.01  # 1% fallback stop
        stop_px = args.entry - dist if is_buy else args.entry + dist

    risk_pts = abs(args.entry - stop_px)
    target_px = args.entry + risk_pts * args.rr if is_buy else args.entry - risk_pts * args.rr

    circuit_warning = None
    if is_buy and args.upper_circuit > 0 and target_px > args.upper_circuit:
        circuit_warning = f"Target {target_px:.2f} exceeds upper circuit {args.upper_circuit:.2f}; clamped."
        target_px = args.upper_circuit
    elif (not is_buy) and args.lower_circuit > 0 and target_px < args.lower_circuit:
        circuit_warning = f"Target {target_px:.2f} below lower circuit {args.lower_circuit:.2f}; clamped."
        target_px = args.lower_circuit

    buy_px = args.entry if is_buy else target_px
    sell_px = target_px if is_buy else args.entry
    target_cost = estimate_round_trip_charges(args.segment, args.qty, buy_px, sell_px)

    stop_buy = args.entry if is_buy else stop_px
    stop_sell = stop_px if is_buy else args.entry
    stop_cost = estimate_round_trip_charges(args.segment, args.qty, stop_buy, stop_sell)

    print_json({
        "symbol": args.symbol.upper(),
        "side": args.side,
        "segment": args.segment,
        "qty": args.qty,
        "entry": round(args.entry, 2),
        "stop": round(stop_px, 2),
        "target": round(target_px, 2),
        "risk_reward": round(abs(target_px - args.entry) / risk_pts, 2) if risk_pts > 0 else 0.0,
        "breakeven_points": target_cost.breakeven_points,
        "target_charges_inr": target_cost.total_charges,
        "net_target_pnl_inr": target_cost.net_pnl,
        "net_stop_loss_inr": stop_cost.net_pnl,
        "mis_square_off_cutoff_ist": cfg.get("mis_square_off_ist", "15:15"),
        "circuit_warning": circuit_warning,
    })


if __name__ == "__main__":
    main()
