from __future__ import annotations

from datetime import UTC, date, datetime

from condend_worker.ingest.wib import WIB, wib_day, wib_day_bounds


def test_wib_day_uses_jakarta_calendar_day() -> None:
    assert wib_day(datetime(2026, 12, 21, 16, 59, tzinfo=UTC)) == date(2026, 12, 21)
    assert wib_day(datetime(2026, 12, 21, 17, 0, tzinfo=UTC)) == date(2026, 12, 22)


def test_naive_timestamps_are_treated_as_utc() -> None:
    assert wib_day(datetime(2026, 12, 21, 17, 30)) == date(2026, 12, 22)


def test_day_bounds_are_utc_instants() -> None:
    start, end = wib_day_bounds(date(2026, 12, 22))

    assert start == datetime(2026, 12, 21, 17, 0, tzinfo=UTC)
    assert end == datetime(2026, 12, 22, 17, 0, tzinfo=UTC)
    assert start.astimezone(WIB).hour == 0
