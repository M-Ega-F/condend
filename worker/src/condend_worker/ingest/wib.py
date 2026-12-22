from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

WIB = ZoneInfo("Asia/Jakarta")


def ensure_aware(value: datetime) -> datetime:
    """Treat naive timestamps as UTC; everything else keeps its offset."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def to_wib(value: datetime) -> datetime:
    return ensure_aware(value).astimezone(WIB)


def now_wib() -> datetime:
    return datetime.now(tz=WIB)


def wib_day(value: datetime) -> date:
    return to_wib(value).date()


def wib_day_bounds(day: date) -> tuple[datetime, datetime]:
    """UTC instants for 00:00 and 24:00 WIB of the given calendar day."""
    start = datetime.combine(day, time.min, tzinfo=WIB)
    end = start + timedelta(days=1)
    return start.astimezone(UTC), end.astimezone(UTC)
