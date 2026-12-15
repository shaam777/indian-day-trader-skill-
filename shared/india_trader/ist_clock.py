"""IST market clock, NSE/BSE session state, and holiday helpers."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30), "IST")

# Core 2026 NSE/BSE equity market weekday holidays (fallback if live fetch unavailable).
# Users can refresh dynamically from NSE holiday-master API via nse_client.
DEFAULT_HOLIDAYS_2026: dict[str, str] = {
    "2026-01-26": "Republic Day",
    "2026-03-03": "Holi",
    "2026-03-26": "Shri Ram Navami",
    "2026-03-31": "Shri Mahavir Jayanti",
    "2026-04-03": "Good Friday",
    "2026-04-14": "Dr. Baba Saheb Ambedkar Jayanti",
    "2026-05-01": "Maharashtra Day",
    "2026-05-28": "Bakri Id",
    "2026-06-26": "Muharram",
    "2026-09-14": "Ganesh Chaturthi",
    "2026-10-02": "Mahatma Gandhi Jayanti",
    "2026-10-20": "Dussehra",
    "2026-11-10": "Diwali-Balipratipada",
    "2026-11-24": "Prakash Gurpurb Sri Guru Nanak Dev Ji",
    "2026-12-25": "Christmas",
}


def now_ist() -> datetime:
    """Return current timezone-aware datetime in IST."""
    return datetime.now(IST)


def to_ist(dt: datetime) -> datetime:
    """Convert any datetime (naive assumed IST) to IST."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


def is_trading_day(
    day: date | None = None,
    holidays: dict[str, str] | None = None,
) -> tuple[bool, str | None]:
    """Check whether a date is an NSE/BSE trading day."""
    d = day or now_ist().date()
    if d.weekday() >= 5:
        return False, "Weekend"
    hol = holidays if holidays is not None else DEFAULT_HOLIDAYS_2026
    iso = d.isoformat()
    if iso in hol:
        return False, hol[iso]
    return True, None


def get_market_status(
    dt: datetime | None = None,
    mis_cutoff: str = "15:15",
    holidays: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Return structured NSE/BSE session state and time remaining."""
    current = to_ist(dt) if dt else now_ist()
    open_day, holiday_reason = is_trading_day(current.date(), holidays)
    if not open_day:
        return {
            "ist_time": current.isoformat(),
            "is_trading_day": False,
            "session": "CLOSED_HOLIDAY" if holiday_reason != "Weekend" else "CLOSED_WEEKEND",
            "reason": holiday_reason,
            "can_place_new_mis": False,
            "minutes_to_close": 0,
            "minutes_to_mis_cutoff": 0,
        }

    t = current.time()
    cutoff_h, cutoff_m = (int(x) for x in mis_cutoff.split(":"))
    cutoff_time = time(cutoff_h, cutoff_m)

    if t < time(9, 0):
        session = "PRE_MARKET_WAIT"
    elif time(9, 0) <= t < time(9, 8):
        session = "PRE_OPEN_ORDER_ENTRY"
    elif time(9, 8) <= t < time(9, 15):
        session = "PRE_OPEN_MATCHING"
    elif time(9, 15) <= t < cutoff_time:
        session = "CONTINUOUS_TRADING"
    elif cutoff_time <= t < time(15, 30):
        session = "MIS_SQUARE_OFF_WINDOW"
    elif time(15, 30) <= t < time(16, 0):
        session = "POST_CLOSE_SESSION"
    else:
        session = "MARKET_CLOSED"

    close_dt = current.replace(hour=15, minute=30, second=0, microsecond=0)
    cutoff_dt = current.replace(hour=cutoff_h, minute=cutoff_m, second=0, microsecond=0)

    return {
        "ist_time": current.isoformat(),
        "is_trading_day": True,
        "session": session,
        "reason": None,
        "can_place_new_mis": session == "CONTINUOUS_TRADING",
        "minutes_to_close": max(0, int((close_dt - current).total_seconds() // 60)),
        "minutes_to_mis_cutoff": max(0, int((cutoff_dt - current).total_seconds() // 60)),
    }
