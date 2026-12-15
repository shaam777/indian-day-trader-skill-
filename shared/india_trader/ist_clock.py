"""IST market clock, NSE/BSE session state, and multi-year holiday helpers."""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30), "IST")

# Fixed Indian national/gazetted NSE/BSE holidays applicable across every year.
FIXED_NATIONAL_HOLIDAYS: dict[tuple[int, int], str] = {
    (1, 26): "Republic Day",
    (5, 1): "Maharashtra Day",
    (8, 15): "Independence Day",
    (10, 2): "Mahatma Gandhi Jayanti",
    (12, 25): "Christmas",
}

# Verified full NSE/BSE equity market holidays by year.
HOLIDAYS_BY_YEAR: dict[int, dict[str, str]] = {
    2026: {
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
    },
}

# Backward-compatible alias
DEFAULT_HOLIDAYS_2026 = HOLIDAYS_BY_YEAR[2026]


def now_ist() -> datetime:
    """Return current timezone-aware datetime in IST."""
    return datetime.now(IST)


def to_ist(dt: datetime) -> datetime:
    """Convert any datetime (naive assumed IST) to IST."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


def load_cached_holidays(year: int, cache_dir: str | Path | None = None) -> dict[str, str]:
    """Load cached NSE holiday table for a given year if previously synced."""
    base = Path(cache_dir or "~/.india-trader/cache").expanduser()
    path = base / f"holidays_{year}.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def is_trading_day(
    day: date | None = None,
    holidays: dict[str, str] | None = None,
    cache_dir: str | Path | None = None,
) -> tuple[bool, str | None, bool]:
    """Check whether a date is an NSE/BSE trading day.

    Returns (is_open, holiday_reason, calendar_verified).
    """
    d = day or now_ist().date()
    if d.weekday() >= 5:
        return False, "Weekend", True

    iso = d.isoformat()
    if holidays is not None:
        if iso in holidays:
            return False, holidays[iso], True
        fixed = FIXED_NATIONAL_HOLIDAYS.get((d.month, d.day))
        if fixed:
            return False, fixed, True
        return True, None, True

    year_table = HOLIDAYS_BY_YEAR.get(d.year) or load_cached_holidays(d.year, cache_dir=cache_dir)
    if year_table:
        if iso in year_table:
            return False, year_table[iso], True
        fixed = FIXED_NATIONAL_HOLIDAYS.get((d.month, d.day))
        if fixed:
            return False, fixed, True
        return True, None, True

    fixed = FIXED_NATIONAL_HOLIDAYS.get((d.month, d.day))
    if fixed:
        return False, fixed, False
    return True, None, False


def get_market_status(
    dt: datetime | None = None,
    mis_cutoff: str = "15:15",
    holidays: dict[str, str] | None = None,
    cache_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Return structured NSE/BSE session state, calendar verification, and time remaining."""
    current = to_ist(dt) if dt else now_ist()
    open_day, holiday_reason, verified = is_trading_day(
        current.date(), holidays=holidays, cache_dir=cache_dir
    )
    cal_warning = (
        None
        if verified
        else f"Official NSE holiday calendar for {current.year} is not cached; only weekends and fixed national holidays are checked."
    )

    if not open_day:
        return {
            "ist_time": current.isoformat(),
            "is_trading_day": False,
            "holiday_calendar_verified": verified,
            "calendar_warning": cal_warning,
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
        "holiday_calendar_verified": verified,
        "calendar_warning": cal_warning,
        "session": session,
        "reason": None,
        "can_place_new_mis": session == "CONTINUOUS_TRADING",
        "minutes_to_close": max(0, int((close_dt - current).total_seconds() // 60)),
        "minutes_to_mis_cutoff": max(0, int((cutoff_dt - current).total_seconds() // 60)),
    }
