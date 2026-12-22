"""Re-attempt scheduling rules: today .. today+3 (IST), never Sunday, three slots."""
from __future__ import annotations

from contextvars import ContextVar
from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
SLOTS = ("morning", "afternoon", "evening")
MAX_DAYS_AHEAD = 3


_today_override: ContextVar[date | None] = ContextVar("today_override", default=None)


def today_ist(now: datetime | None = None) -> date:
    if now is None and _today_override.get() is not None:
        return _today_override.get()  # evaluation runs pin "today" for reproducibility
    return (now or datetime.now(timezone.utc)).astimezone(IST).date()


def pin_today(d: date | None):
    return _today_override.set(d)


def allowed_dates(today: date | None = None) -> list[date]:
    t = today or today_ist()
    return [t + timedelta(days=i) for i in range(MAX_DAYS_AHEAD + 1) if (t + timedelta(days=i)).weekday() != 6]


def validate_reattempt(d: date, slot: str, today: date | None = None) -> str | None:
    """Returns an error code, or None when the date/slot is bookable."""
    t = today or today_ist()
    if slot not in SLOTS:
        return "BAD_SLOT"
    if d < t:
        return "PAST_DATE"
    if d > t + timedelta(days=MAX_DAYS_AHEAD):
        return "TOO_FAR"
    if d.weekday() == 6:
        return "SUNDAY"
    return None


def next_weekday(weekday: int, today: date) -> date:
    delta = (weekday - today.weekday()) % 7
    return today + timedelta(days=delta or 7)
