from __future__ import annotations

from condend_worker.reliability import RetryPolicy, production_pause_reason
from tests.fakes import FakeStore


def test_retry_policy_delay_escalates_and_caps() -> None:
    policy = RetryPolicy(max_retries=3, base_delay_seconds=60, max_delay_seconds=300)

    assert [policy.delay_for(attempt) for attempt in range(5)] == [60, 120, 240, 300, 300]


def test_retry_policy_reads_controls() -> None:
    policy = RetryPolicy.from_controls(
        {"retry_policy": {"max_retries": 5, "base_delay_seconds": 30, "max_delay_seconds": 900}}
    )

    assert policy == RetryPolicy(max_retries=5, base_delay_seconds=30, max_delay_seconds=900)


def test_retry_policy_falls_back_on_bad_values() -> None:
    policy = RetryPolicy.from_controls(
        {"retry_policy": {"max_retries": "x", "base_delay_seconds": 0, "max_delay_seconds": -5}}
    )

    assert policy.max_retries == 3
    assert policy.base_delay_seconds == 1
    assert policy.max_delay_seconds == 1


def test_production_allowed_by_default() -> None:
    assert production_pause_reason(FakeStore()) is None


def test_production_paused_by_kill_switch() -> None:
    store = FakeStore()
    store.production_controls["kill_switch"] = True

    assert production_pause_reason(store) == "Kill switch aktif"


def test_production_paused_by_daily_video_cap() -> None:
    store = FakeStore()
    store.completed_today = 10

    reason = production_pause_reason(store)

    assert reason is not None and "Batas video harian" in reason


def test_production_paused_by_provider_quota() -> None:
    store = FakeStore()
    store.production_controls["quota_limits"] = {"gemini": {"daily_request_limit": 2}}
    store.usage_records.append(
        {
            "provider": "gemini",
            "usage_type": "gemini_request",
            "units": 2,
            "unit_label": "request",
        }
    )

    reason = production_pause_reason(store)

    assert reason is not None and "Gemini" in reason
