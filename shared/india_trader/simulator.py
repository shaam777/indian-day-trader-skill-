"""Time Machine Monte Carlo intraday replay simulator for Indian sessions.

Avoids overnight gap leakage by filtering bar-to-bar returns strictly within
the same trading session date, and applies realistic round-trip slippage.
"""

from __future__ import annotations

import random
from typing import Any, Sequence

from .costs import Segment, estimate_round_trip_charges


def extract_intraday_returns(candles: Sequence[dict[str, Any]]) -> tuple[list[float], int]:
    """Compute same-day bar-to-bar returns and count skipped overnight boundaries."""
    returns: list[float] = []
    overnight_skipped = 0

    for i in range(1, len(candles)):
        prev_ts = str(candles[i - 1].get("timestamp", ""))
        cur_ts = str(candles[i].get("timestamp", ""))
        prev_day = prev_ts[:10] if len(prev_ts) >= 10 else ""
        cur_day = cur_ts[:10] if len(cur_ts) >= 10 else ""
        if prev_day and cur_day and prev_day != cur_day:
            overnight_skipped += 1
            continue
        prev_c = float(candles[i - 1]["close"])
        cur_c = float(candles[i]["close"])
        if prev_c > 0:
            returns.append((cur_c - prev_c) / prev_c)
    return returns, overnight_skipped


def run_time_machine(
    candles: Sequence[dict[str, Any]],
    *,
    entry_price: float,
    stop_price: float,
    target_price: float,
    side: str = "BUY",
    qty: int = 1,
    segment: Segment = "EQ_MIS",
    bars_remaining: int = 36,
    simulations: int = 10000,
    slippage_bps: float = 2.0,
    seed: int | None = 42,
) -> dict[str, Any]:
    """Bootstrap same-session intraday returns with slippage net of Indian STT & charges."""
    if len(candles) < 10:
        raise ValueError("Need at least 10 historical bars to calibrate Time Machine returns.")
    if bars_remaining <= 0:
        raise ValueError("bars_remaining must be positive.")
    if slippage_bps < 0:
        raise ValueError("slippage_bps must be non-negative.")

    returns, overnight_skipped = extract_intraday_returns(candles)
    if not returns:
        raise ValueError("Unable to derive same-day intraday return pairs from candles.")

    slip = slippage_bps / 10000.0
    rng = random.Random(seed)
    is_buy = side.upper() == "BUY"
    effective_entry = entry_price * (1.0 + slip) if is_buy else entry_price * (1.0 - slip)

    target_hits = 0
    stop_hits = 0
    eod_exits = 0
    net_pnls: list[float] = []

    for _ in range(simulations):
        px = entry_price
        outcome = "EOD"
        raw_exit = entry_price
        for _bar in range(bars_remaining):
            px *= 1.0 + rng.choice(returns)
            if is_buy:
                if px >= target_price:
                    outcome = "TARGET"
                    raw_exit = target_price
                    break
                if px <= stop_price:
                    outcome = "STOP"
                    raw_exit = stop_price
                    break
            else:
                if px <= target_price:
                    outcome = "TARGET"
                    raw_exit = target_price
                    break
                if px >= stop_price:
                    outcome = "STOP"
                    raw_exit = stop_price
                    break
        else:
            raw_exit = px

        if outcome == "TARGET":
            target_hits += 1
        elif outcome == "STOP":
            stop_hits += 1
        else:
            eod_exits += 1

        effective_exit = raw_exit * (1.0 - slip) if is_buy else raw_exit * (1.0 + slip)
        buy_px = effective_entry if is_buy else effective_exit
        sell_px = effective_exit if is_buy else effective_entry
        net_pnls.append(estimate_round_trip_charges(segment, max(1, qty), buy_px, sell_px).net_pnl)

    net_pnls.sort()
    n = float(simulations)
    p10 = net_pnls[int(0.10 * simulations)]
    p50 = net_pnls[int(0.50 * simulations)]
    p90 = net_pnls[int(0.90 * simulations)]
    ev = sum(net_pnls) / n

    return {
        "simulations": simulations,
        "bars_remaining": bars_remaining,
        "intraday_return_pairs": len(returns),
        "overnight_gaps_skipped": overnight_skipped,
        "slippage_bps_per_leg": slippage_bps,
        "side": side.upper(),
        "segment": segment,
        "qty": qty,
        "entry_price": entry_price,
        "effective_entry_price": round(effective_entry, 4),
        "stop_price": stop_price,
        "target_price": target_price,
        "prob_target_pct": round((target_hits / n) * 100.0, 2),
        "prob_stop_pct": round((stop_hits / n) * 100.0, 2),
        "prob_mis_cutoff_exit_pct": round((eod_exits / n) * 100.0, 2),
        "expected_net_pnl_inr": round(ev, 2),
        "p10_net_pnl_inr": round(p10, 2),
        "median_net_pnl_inr": round(p50, 2),
        "p90_net_pnl_inr": round(p90, 2),
        "positive_expectancy": ev > 0,
    }
