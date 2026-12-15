"""Time Machine Monte Carlo intraday replay simulator for Indian sessions."""

from __future__ import annotations

import random
from typing import Any, Sequence

from .costs import Segment, estimate_round_trip_charges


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
    seed: int | None = 42,
) -> dict[str, Any]:
    """Bootstrap empirical bar-to-bar returns to estimate hit probabilities net of STT."""
    if len(candles) < 10:
        raise ValueError("Need at least 10 historical bars to calibrate Time Machine returns.")
    if bars_remaining <= 0:
        raise ValueError("bars_remaining must be positive.")

    returns: list[float] = []
    for i in range(1, len(candles)):
        prev_c = float(candles[i - 1]["close"])
        cur_c = float(candles[i]["close"])
        if prev_c > 0:
            returns.append((cur_c - prev_c) / prev_c)
    if not returns:
        raise ValueError("Unable to derive non-empty return series from candles.")

    rng = random.Random(seed)
    is_buy = side.upper() == "BUY"
    target_hits = 0
    stop_hits = 0
    eod_exits = 0
    net_pnls: list[float] = []

    for _ in range(simulations):
        px = entry_price
        outcome = "EOD"
        exit_px = entry_price
        for _bar in range(bars_remaining):
            px *= 1.0 + rng.choice(returns)
            if is_buy:
                if px >= target_price:
                    outcome = "TARGET"
                    exit_px = target_price
                    break
                if px <= stop_price:
                    outcome = "STOP"
                    exit_px = stop_price
                    break
            else:
                if px <= target_price:
                    outcome = "TARGET"
                    exit_px = target_price
                    break
                if px >= stop_price:
                    outcome = "STOP"
                    exit_px = stop_price
                    break
        else:
            exit_px = px

        if outcome == "TARGET":
            target_hits += 1
        elif outcome == "STOP":
            stop_hits += 1
        else:
            eod_exits += 1

        buy_px = entry_price if is_buy else exit_px
        sell_px = exit_px if is_buy else entry_price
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
        "side": side.upper(),
        "segment": segment,
        "qty": qty,
        "entry_price": entry_price,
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
