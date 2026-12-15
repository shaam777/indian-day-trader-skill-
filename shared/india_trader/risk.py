"""Indian market risk gatekeeper and INR position-sizing engine."""

from __future__ import annotations

import json
import urllib.error
from typing import Any

from .costs import Segment, estimate_round_trip_charges
from .nse_client import NSEBlockedError, NSEClient


def size_position(
    capital_inr: float,
    entry_price: float,
    stop_price: float,
    risk_pct: float = 1.0,
    leverage: float = 1.0,
    lot_size: int = 1,
) -> dict[str, Any]:
    """Compute share/lot quantity bounded by max INR risk and available margin."""
    if capital_inr <= 0 or entry_price <= 0:
        raise ValueError("capital_inr and entry_price must be positive")
    stop_dist = abs(entry_price - stop_price)
    if stop_dist <= 0:
        raise ValueError("stop_price must differ from entry_price")

    max_risk_inr = capital_inr * (risk_pct / 100.0)
    raw_qty_risk = int(max_risk_inr // stop_dist)
    buying_power = capital_inr * max(1.0, leverage)
    raw_qty_margin = int(buying_power // entry_price)
    raw_qty = min(raw_qty_risk, raw_qty_margin)

    if lot_size > 1:
        lots = raw_qty // lot_size
        qty = lots * lot_size
    else:
        lots = raw_qty
        qty = raw_qty

    margin_required = (qty * entry_price) / max(1.0, leverage)
    actual_risk_inr = qty * stop_dist
    return {
        "qty": qty,
        "lots": lots,
        "lot_size": lot_size,
        "max_risk_inr": round(max_risk_inr, 2),
        "actual_risk_inr": round(actual_risk_inr, 2),
        "margin_required_inr": round(margin_required, 2),
        "notional_value_inr": round(qty * entry_price, 2),
        "stop_distance_points": round(stop_dist, 4),
    }


def evaluate_trade_risk(
    cfg: dict[str, Any],
    *,
    symbol: str,
    segment: Segment,
    product: str,
    side: str,
    qty: int,
    entry_price: float,
    stop_price: float,
    target_price: float,
    today_net_pnl_inr: float = 0.0,
    open_positions_count: int = 0,
    series: str = "EQ",
    surveillance_stage: str = "",
    upper_circuit: float | None = None,
    lower_circuit: float | None = None,
    in_fno_ban: bool = False,
    lot_size: int = 1,
) -> dict[str, Any]:
    """Run Indian exchange, SEBI surveillance, and account risk checks."""
    blocks: list[str] = []
    warnings: list[str] = []

    sym = symbol.upper()
    prod = product.upper()
    s_series = series.upper()
    surv = surveillance_stage.upper()

    # 1. Account loss & open-position limits
    max_daily_loss = float(cfg.get("max_daily_loss_inr", 3000.0))
    if today_net_pnl_inr <= -abs(max_daily_loss):
        blocks.append(f"Daily loss limit reached (today net P&L ₹{today_net_pnl_inr:.2f} <= -₹{max_daily_loss:.2f}).")

    max_pos = int(cfg.get("max_open_positions", 3))
    if open_positions_count >= max_pos:
        blocks.append(f"Max open positions limit reached ({open_positions_count}/{max_pos}).")

    # 2. Lot size validation for F&O
    if segment in ("FUT", "OPT") and lot_size > 1 and qty % lot_size != 0:
        blocks.append(f"F&O qty {qty} for {sym} must be a multiple of lot size {lot_size}.")

    if qty <= 0:
        blocks.append("Calculated quantity is 0 (insufficient capital/margin for 1 share or 1 lot).")

    # 3. Trade-to-Trade (BE) / GSM / ASM intraday restrictions
    if prod == "MIS":
        if cfg.get("block_t2t_be_gsm", True) and (s_series in ("BE", "BZ", "ST", "SM") or "GSM" in surv):
            blocks.append(f"Intraday MIS blocked: {sym} is in series={s_series or 'N/A'} / surveillance='{surv}'.")
        if cfg.get("block_asm_intraday", True) and "ASM" in surv:
            blocks.append(f"Intraday MIS blocked: {sym} is under ASM surveillance ({surv}).")

    # 4. F&O Ban List (MWPL > 95%)
    if segment in ("FUT", "OPT") and cfg.get("block_fno_ban", True) and in_fno_ban:
        blocks.append(f"F&O Ban List: {sym} has breached 95% MWPL; fresh F&O positions are prohibited.")

    # 5. Circuit limit proximity
    avoid_pct = float(cfg.get("avoid_circuit_within_pct", 1.5))
    if upper_circuit and upper_circuit > 0:
        dist_uc = ((upper_circuit - entry_price) / upper_circuit) * 100.0
        if dist_uc <= avoid_pct and side.upper() == "BUY":
            blocks.append(f"Too close to upper circuit ({upper_circuit}): {dist_uc:.2f}% away (limit {avoid_pct}%).")
    if lower_circuit and lower_circuit > 0:
        dist_lc = ((entry_price - lower_circuit) / lower_circuit) * 100.0
        if dist_lc <= avoid_pct and side.upper() == "SELL":
            blocks.append(f"Too close to lower circuit ({lower_circuit}): {dist_lc:.2f}% away (limit {avoid_pct}%).")

    # 6. Risk-to-Reward & Post-STT net check
    risk_pts = abs(entry_price - stop_price)
    reward_pts = abs(target_price - entry_price)
    rr = (reward_pts / risk_pts) if risk_pts > 0 else 0.0
    min_rr = float(cfg.get("min_risk_reward", 2.0))
    if rr < min_rr:
        blocks.append(f"Risk:Reward {rr:.2f}R is below minimum {min_rr:.2f}R.")

    max_trade_risk = float(cfg.get("capital_inr", 100000.0)) * (float(cfg.get("max_risk_per_trade_pct", 1.0)) / 100.0)
    gross_risk_inr = qty * risk_pts
    if gross_risk_inr > max_trade_risk * 1.05:
        warnings.append(f"Trade risk ₹{gross_risk_inr:.2f} exceeds per-trade cap ₹{max_trade_risk:.2f}.")

    buy_px = entry_price if side.upper() == "BUY" else target_price
    sell_px = target_price if side.upper() == "BUY" else entry_price
    cost_est = estimate_round_trip_charges(segment, max(1, qty), buy_px, sell_px)
    if cost_est.net_pnl <= 0:
        blocks.append(f"Target net P&L after Indian charges/STT is non-positive (₹{cost_est.net_pnl:.2f}).")

    return {
        "approved": len(blocks) == 0,
        "symbol": sym,
        "segment": segment,
        "product": prod,
        "side": side.upper(),
        "qty": qty,
        "risk_reward": round(rr, 2),
        "gross_risk_inr": round(gross_risk_inr, 2),
        "estimated_target_charges_inr": cost_est.total_charges,
        "estimated_target_net_pnl_inr": cost_est.net_pnl,
        "breakeven_points": cost_est.breakeven_points,
        "blocks": blocks,
        "warnings": warnings,
    }


def run_pre_trade_risk_check(
    cfg: dict[str, Any],
    *,
    symbol: str,
    segment: Segment,
    product: str,
    side: str,
    qty: int,
    entry_price: float,
    stop_price: float,
    target_price: float,
    today_net_pnl_inr: float = 0.0,
    open_positions_count: int = 0,
    lot_size: int = 1,
    skip_nse: bool = False,
    broker_quote: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Gather NSE/broker metadata cleanly and evaluate pre-trade compliance."""
    series = "EQ"
    surv = ""
    upper_c: float | None = None
    lower_c: float | None = None
    in_ban = False
    resolved_lot = lot_size
    metadata_warnings: list[str] = []

    if broker_quote:
        if broker_quote.get("upper_circuit"):
            upper_c = float(broker_quote["upper_circuit"])
        if broker_quote.get("lower_circuit"):
            lower_c = float(broker_quote["lower_circuit"])

    if not skip_nse:
        nse = NSEClient(cache_dir=cfg.get("cache_dir"))
        try:
            eq_series = nse.get_equity_series(symbol)
            if eq_series:
                series = eq_series
        except (urllib.error.URLError, urllib.error.HTTPError, NSEBlockedError, OSError, ValueError) as exc:
            metadata_warnings.append(f"Could not resolve EQUITY_L.csv series: {exc}")

        try:
            q = nse.get_equity_quote(symbol)
            info = q.get("quote", {}).get("info", {})
            price_info = q.get("quote", {}).get("priceInfo", {})
            sec_info = q.get("quote", {}).get("securityInfo", {})
            series = info.get("series") or sec_info.get("series") or series
            surv = str(sec_info.get("surveillance", {}).get("surv") or "")
            if price_info.get("upperCP"):
                upper_c = float(price_info["upperCP"])
            if price_info.get("lowerCP"):
                lower_c = float(price_info["lowerCP"])
        except (urllib.error.URLError, urllib.error.HTTPError, NSEBlockedError, json.JSONDecodeError, ValueError, OSError) as exc:
            metadata_warnings.append(f"Could not fetch live NSE quote metadata: {exc}")

        if segment in ("FUT", "OPT"):
            try:
                in_ban = symbol.upper() in set(nse.get_fno_ban_list())
                if resolved_lot <= 1:
                    resolved_lot = nse.get_fno_lot_sizes().get(symbol.upper(), 1)
            except (urllib.error.URLError, urllib.error.HTTPError, NSEBlockedError, ValueError, OSError) as exc:
                metadata_warnings.append(f"Could not fetch NSE F&O ban/lot list: {exc}")

    verdict = evaluate_trade_risk(
        cfg,
        symbol=symbol,
        segment=segment,
        product=product,
        side=side,
        qty=qty,
        entry_price=entry_price,
        stop_price=stop_price,
        target_price=target_price,
        today_net_pnl_inr=today_net_pnl_inr,
        open_positions_count=open_positions_count,
        series=series,
        surveillance_stage=surv,
        upper_circuit=upper_c,
        lower_circuit=lower_c,
        in_fno_ban=in_ban,
        lot_size=resolved_lot,
    )
    verdict["series"] = series
    verdict["in_fno_ban"] = in_ban
    verdict["lot_size"] = resolved_lot
    verdict["warnings"].extend(metadata_warnings)
    return verdict
