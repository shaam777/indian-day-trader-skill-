"""CLI broker & paper-trading ledger interface with explicit YES live guardrail."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

for _p in (Path(__file__).resolve().parents[3] / "shared", Path(__file__).resolve().parents[2] / "shared", Path.home() / ".india-trader" / "shared"):
    if _p.is_dir():
        sys.path.append(str(_p))
        break

from india_trader._cli_helper import print_json
from india_trader.brokers import ADAPTERS, GrowwAdapter, PaperLedger, get_broker_adapter
from india_trader.brokers.base import LiveOrderBlockedError, OrderRequest
from india_trader.config import load_config


def main() -> None:
    parser = argparse.ArgumentParser(description="Indian broker connector and paper ledger.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_auth = sub.add_parser("auth-status", help="Check broker credential and daily OAuth token status")
    p_auth.add_argument("--broker", default=None)

    p_groww = sub.add_parser("groww-token", help="Exchange GROWW_API_KEY + TOTP for daily GROWW_ACCESS_TOKEN")
    p_groww.add_argument("--totp", default="", help="6-digit TOTP code (optional if GROWW_TOTP_SECRET is set)")

    sub.add_parser("portfolio", help="Show paper-trading balance, open positions, and today's net P&L")

    p_quote = sub.add_parser("quote", help="Fetch latest quote via active broker or Yahoo fallback")
    p_quote.add_argument("--symbol", required=True)
    p_quote.add_argument("--exchange", default="NSE")
    p_quote.add_argument("--broker", default=None)

    p_ord = sub.add_parser("order", help="Submit a paper order (default) or live order (requires paper=false & --confirm YES)")
    p_ord.add_argument("--symbol", required=True)
    p_ord.add_argument("--exchange", default="NSE", choices=["NSE", "BSE", "NFO", "BFO"])
    p_ord.add_argument("--side", required=True, choices=["BUY", "SELL"])
    p_ord.add_argument("--qty", type=int, required=True)
    p_ord.add_argument("--order-type", default="MARKET", choices=["MARKET", "LIMIT", "SL", "SL-M"])
    p_ord.add_argument("--product", default="MIS", choices=["MIS", "CNC", "NRML"])
    p_ord.add_argument("--segment", default="EQ_MIS", choices=["EQ_MIS", "EQ_CNC", "FUT", "OPT"])
    p_ord.add_argument("--price", type=float, default=0.0, help="Fill/limit price (fetched via quote if 0 on paper MARKET)")
    p_ord.add_argument("--trigger-price", type=float, default=0.0)
    p_ord.add_argument("--live", action="store_true", help="Route to live broker instead of paper ledger")
    p_ord.add_argument("--confirm", default="", help="Must be exact 'YES' for live orders")
    p_ord.add_argument("--broker", default=None)

    args = parser.parse_args()
    cfg = load_config()

    if args.cmd == "auth-status":
        if args.broker:
            cls = ADAPTERS.get(args.broker.lower())
            if not cls:
                print_json({"error": f"Unknown broker '{args.broker}'", "supported": sorted(ADAPTERS)})
                return
            print_json(cls(cfg).auth_status())
        else:
            statuses = {name: cls(cfg).auth_status() for name, cls in ADAPTERS.items()}
            print_json({"paper_mode": cfg.get("paper", True), "configured_broker": cfg.get("broker"), "brokers": statuses})
        return

    if args.cmd == "portfolio":
        ledger = PaperLedger(cfg["ledger_path"], cfg["capital_inr"])
        print_json(ledger.get_summary())
        return

    if args.cmd == "groww-token":
        res = GrowwAdapter(cfg).exchange_totp_token(totp_code=args.totp)
        print_json(res)
        return

    if args.cmd == "quote":
        adapter = get_broker_adapter(cfg, broker_name=args.broker)
        print_json(adapter.get_quote(args.symbol, exchange=args.exchange))
        return

    if args.cmd == "order":
        req = OrderRequest(
            symbol=args.symbol.upper(),
            exchange=args.exchange.upper(),
            side=args.side.upper(),
            qty=args.qty,
            order_type=args.order_type.upper(),
            product=args.product.upper(),
            price=args.price,
            trigger_price=args.trigger_price,
            segment=args.segment,
        )
        if not args.live:
            fill_px = args.price
            if fill_px <= 0:
                adapter = get_broker_adapter(cfg, broker_name=args.broker)
                q = adapter.get_quote(args.symbol, exchange=args.exchange)
                fill_px = float(q.get("ltp") or 0.0)
            if fill_px <= 0:
                print_json({"error": "Could not determine quote LTP for paper fill; pass --price explicitly."})
                return
            ledger = PaperLedger(cfg["ledger_path"], cfg["capital_inr"])
            print_json(ledger.execute_order(req, fill_price=fill_px))
            return

        adapter = get_broker_adapter(cfg, broker_name=args.broker, fallback_to_yahoo=False)
        try:
            res = adapter.place_order(req, confirm_token=args.confirm)
            print_json({"live": True, "broker": adapter.name, "response": res})
        except LiveOrderBlockedError as exc:
            print_json({"blocked": True, "reason": str(exc)})


if __name__ == "__main__":
    main()
