"""One place for "today", so tests and the demo can move time."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

LAGOS = ZoneInfo("Africa/Lagos")
_today_override: date | None = None


def today() -> date:
    return _today_override or datetime.now(LAGOS).date()


def set_today(d: date | None) -> None:
    global _today_override
    _today_override = d


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)
