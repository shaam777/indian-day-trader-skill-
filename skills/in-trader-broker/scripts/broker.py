"""CLI broker & paper-trading ledger interface with integrated risk & TTY gates."""

from __future__ import annotations

import argparse
import secrets
import sys
from pathlib import Path

for _p in (Path(__file__).resolve().parents[3] / "shared", Path(__file__).resolve().parents[2] / "shared", Path.home() / ".india-trader" / "shared"):
    if _p.is_dir():
        sys.path.append(str(_p))
        break

from india_trader._cli_helper import print_json
from india_trader.brokers import ADAPTERS, GrowwAdapter, PaperLedger, get_broker_adapter
from india_trader.brokers.base import LiveOrderBlockedError, OrderRequest, enforce_live_confirmation
from india_trader.config import load_config
from india_trader.risk import run_pre_trade_risk_check


def _prompt_human_live_challenge(order: OrderRequest, risk_verdict: dict) -> bool:
    """Require interactive TTY human challenge response for live broker execution."""
    if not sys.stdin.isatty():
        return False
    code = secrets.token_hex(3).upper()
    print_json({
        "LIVE_ORDER_TICKET": order.to_dict(),
        "RISK_CHECK": risk_verdict,
        "CHALLENGE_CODE": code,
    })
    reply = input(f"Type 'YES {code}' to submit LIVE order to broker: ").strip()
    return reply == f"YES {code}"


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

    p_ord = sub.add_parser("order", help="Submit a risk-checked paper order (default) or live order")
    p_ord.add_argument("--symbol", required=True)
    p_ord.add_argument("--exchange", default="NSE", choices=["NSE", "BSE", "NFO", "BFO"])
    p_ord.add_argument("--side", required=True, choices=["BUY", "SELL"])
    p_ord.add_argument("--qty", type=int, required=True)
    p_ord.add_argument("--order-type", default="MARKET", choices=["MARKET", "LIMIT", "SL", "SL-M"])
    p_ord.add_argument("--product", default="MIS", choices=["MIS", "CNC", "NRML"])
    p_ord.add_argument("--segment", default="EQ_MIS", choices=["EQ_MIS", "EQ_CNC", "FUT", "OPT"])
    p_ord.add_argument("--price", type=float, default=0.0, help="Fill/limit price (fetched via quote if 0 on paper MARKET)")
    p_ord.add_argument("--trigger-price", type=float, default=0.0)
    p_ord.add_argument("--stop", type=float, default=0.0, help="Stop-loss price for mandatory pre-trade risk check")
    p_ord.add_argument("--target", type=float, default=0.0, help="Target price for mandatory pre-trade risk check")
    p_ord.add_argument("--lot-size", type=int, default=1)
    p_ord.add_argument("--closing-order", action="store_true", help="Square off an existing open position (skips 2R entry gate)")
    p_ord.add_argument("--skip-nse", action="store_true", help="Skip live NSE metadata lookup during risk check")
    p_ord.add_argument("--live", action="store_true", help="Route to live broker instead of paper ledger")
    p_ord.add_argument("--confirm", default="", help="Must be exact 'YES' alongside interactive TTY challenge for live orders")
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
        print_json(GrowwAdapter(cfg).exchange_totp_token(totp_code=args.totp))
        return

    if args.cmd == "quote":
        adapter = get_broker_adapter(cfg, broker_name=args.broker)
        print_json(adapter.get_quote(args.symbol, exchange=args.exchange))
        return

    if args.cmd == "order":
        ledger = PaperLedger(cfg["ledger_path"], cfg["capital_inr"])
        summary = ledger.get_summary()

        fill_px = args.price
        broker_quote: dict | None = None
        if fill_px <= 0 or not args.skip_nse:
            try:
                q_adapter = get_broker_adapter(cfg, broker_name=args.broker)
                broker_quote = q_adapter.get_quote(args.symbol, exchange=args.exchange)
                if fill_px <= 0:
                    fill_px = float(broker_quote.get("ltp") or 0.0)
            except (RuntimeError, ValueError, OSError):
                broker_quote = None

        if fill_px <= 0:
            print_json({"error": "Could not determine price for order; pass --price explicitly."})
            sys.exit(2)

        req = OrderRequest(
            symbol=args.symbol.upper(),
            exchange=args.exchange.upper(),
            side=args.side.upper(),
            qty=args.qty,
            order_type=args.order_type.upper(),
            product=args.product.upper(),
            price=args.price or fill_px,
            trigger_price=args.trigger_price,
            segment=args.segment,
        )

        # Mandatory pre-trade risk check for opening orders
        risk_verdict: dict = {"approved": True, "closing_order": True}
        if not args.closing_order:
            if args.stop <= 0 or args.target <= 0:
                print_json({
                    "rejected_by_risk_gate": True,
                    "reason": "Opening orders require --stop and --target so evaluate_trade_risk can validate 2R, charges, and limits (pass --closing-order only when squaring off).",
                })
                sys.exit(2)
            risk_verdict = run_pre_trade_risk_check(
                cfg,
                symbol=req.symbol,
                segment=req.segment,  # type: ignore[arg-type]
                product=req.product,
                side=req.side,
                qty=req.qty,
                entry_price=fill_px,
                stop_price=args.stop,
                target_price=args.target,
                today_net_pnl_inr=float(summary["today"]["net_pnl"] or 0.0),
                open_positions_count=len(summary["open_positions"]),
                lot_size=args.lot_size,
                skip_nse=args.skip_nse,
                broker_quote=broker_quote,
            )
            if not risk_verdict["approved"]:
                print_json({"rejected_by_risk_gate": True, "risk_check": risk_verdict})
                sys.exit(2)

        if not args.live:
            result = ledger.execute_order(req, fill_price=fill_px)
            result["risk_check"] = risk_verdict
            print_json(result)
            return

        adapter = get_broker_adapter(cfg, broker_name=args.broker, fallback_to_yahoo=False)
        try:
            enforce_live_confirmation(cfg, args.confirm, require_tty=False)
            confirmed = _prompt_human_live_challenge(req, risk_verdict)
            enforce_live_confirmation(
                cfg,
                args.confirm,
                require_tty=True,
                interactive_confirmed=confirmed,
            )
            res = adapter.place_order(req, confirm_token=args.confirm)
            print_json({"live": True, "broker": adapter.name, "risk_check": risk_verdict, "response": res})
        except LiveOrderBlockedError as exc:
            print_json({"blocked": True, "reason": str(exc)})
            sys.exit(2)


if __name__ == "__main__":
    main()
