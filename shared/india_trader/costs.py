"""Indian equity & F&O statutory charges, brokerage, and net P&L calculator.

Updated for:
- NSE transaction charge revision effective March 1, 2026 (Futures: 0.00183%, Options: 0.03553% incl. IPFT).
- Union Budget F&O STT hike effective April 1, 2026 (Futures: 0.05% sell side, Options: 0.15% sell premium).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal

Segment = Literal["EQ_MIS", "EQ_CNC", "FUT", "OPT"]

# Standard NSE charges & statutory Indian tax rates (effective April 1, 2026).
RATE_TABLE: dict[Segment, dict[str, float]] = {
    "EQ_MIS": {
        "brokerage_pct": 0.0003,      # 0.03% or ₹20 per executed order, whichever lower
        "brokerage_cap": 20.0,
        "stt_sell_pct": 0.00025,      # 0.025% on sell side (unchanged)
        "stt_buy_pct": 0.0,
        "exchange_pct": 0.0000297,    # NSE CM txn charge 0.00297%
        "sebi_pct": 0.000001,         # ₹10 per crore = 0.0001%
        "stamp_buy_pct": 0.00003,     # 0.003% on buy side
    },
    "EQ_CNC": {
        "brokerage_pct": 0.0,         # Zero delivery brokerage at major discount brokers
        "brokerage_cap": 0.0,
        "stt_sell_pct": 0.001,        # 0.1% on sell (unchanged)
        "stt_buy_pct": 0.001,         # 0.1% on buy (unchanged)
        "exchange_pct": 0.0000297,    # NSE CM txn charge 0.00297%
        "sebi_pct": 0.000001,
        "stamp_buy_pct": 0.00015,     # 0.015% on buy side
    },
    "FUT": {
        "brokerage_pct": 0.0003,
        "brokerage_cap": 20.0,
        "stt_sell_pct": 0.0005,       # 0.05% on sell side (effective April 1, 2026; was 0.02%)
        "stt_buy_pct": 0.0,
        "exchange_pct": 0.0000183,    # NSE Futures txn charge 0.00183% (effective March 1, 2026)
        "sebi_pct": 0.000001,
        "stamp_buy_pct": 0.00002,     # 0.002% on buy side
    },
    "OPT": {
        "brokerage_pct": 0.0,         # Flat ₹20 per order
        "brokerage_cap": 20.0,
        "stt_sell_pct": 0.0015,       # 0.15% on sell premium (effective April 1, 2026; was 0.10%)
        "stt_buy_pct": 0.0,
        "exchange_pct": 0.0003553,    # NSE Options txn charge 0.03553% on premium (March 2026)
        "sebi_pct": 0.000001,
        "stamp_buy_pct": 0.00003,     # 0.003% on buy side
    },
}


@dataclass
class TradeCostBreakdown:
    segment: str
    qty: int
    buy_price: float
    sell_price: float
    buy_value: float
    sell_value: float
    turnover: float
    brokerage: float
    stt: float
    exchange_txn: float
    sebi_fee: float
    stamp_duty: float
    gst: float
    total_charges: float
    gross_pnl: float
    net_pnl: float
    breakeven_points: float

    def to_dict(self) -> dict[str, float | int | str]:
        return asdict(self)


def _calc_order_brokerage(value: float, pct: float, cap: float) -> float:
    if cap == 0.0 and pct == 0.0:
        return 0.0
    if pct == 0.0 and cap > 0.0:
        return cap
    return min(cap, value * pct) if cap > 0 else value * pct


def estimate_round_trip_charges(
    segment: Segment,
    qty: int,
    buy_price: float,
    sell_price: float,
    dp_charge: float = 0.0,
) -> TradeCostBreakdown:
    """Compute exact round-trip Indian transaction costs and net P&L."""
    if qty <= 0:
        raise ValueError("qty must be positive")
    rates = RATE_TABLE[segment]

    buy_val = buy_price * qty
    sell_val = sell_price * qty
    turnover = buy_val + sell_val

    buy_brok = _calc_order_brokerage(buy_val, rates["brokerage_pct"], rates["brokerage_cap"])
    sell_brok = _calc_order_brokerage(sell_val, rates["brokerage_pct"], rates["brokerage_cap"])
    brokerage = buy_brok + sell_brok

    stt = float(round(buy_val * rates["stt_buy_pct"] + sell_val * rates["stt_sell_pct"]))
    exchange_txn = turnover * rates["exchange_pct"]
    sebi_fee = turnover * rates["sebi_pct"]
    stamp_duty = float(round(buy_val * rates["stamp_buy_pct"]))
    gst = 0.18 * (brokerage + exchange_txn + sebi_fee)

    # DP charges (~₹15.93 incl. GST) apply only on CNC sell delivery
    extra_dp = dp_charge if segment == "EQ_CNC" else 0.0
    total_charges = round(brokerage + stt + exchange_txn + sebi_fee + stamp_duty + gst + extra_dp, 2)

    gross_pnl = round(sell_val - buy_val, 2)
    net_pnl = round(gross_pnl - total_charges, 2)
    breakeven_points = round(total_charges / qty, 4)

    return TradeCostBreakdown(
        segment=segment,
        qty=qty,
        buy_price=round(buy_price, 4),
        sell_price=round(sell_price, 4),
        buy_value=round(buy_val, 2),
        sell_value=round(sell_val, 2),
        turnover=round(turnover, 2),
        brokerage=round(brokerage, 2),
        stt=stt,
        exchange_txn=round(exchange_txn, 2),
        sebi_fee=round(sebi_fee, 4),
        stamp_duty=stamp_duty,
        gst=round(gst, 2),
        total_charges=total_charges,
        gross_pnl=gross_pnl,
        net_pnl=net_pnl,
        breakeven_points=breakeven_points,
    )
