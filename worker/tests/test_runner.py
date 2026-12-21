from __future__ import annotations

import time
import uuid

import pytest

from condend_worker.runner import SMOKE_STAGE, JobRunner, LeaseKeeper
from tests.fakes import FakeStore


def make_job() -> dict[str, object]:
    return {
        "id": str(uuid.uuid4()),
        "article_id": str(uuid.uuid4()),
        "production_mode": "auto",
        "priority": 5,
    }


def make_runner(store: FakeStore) -> JobRunner:
    return JobRunner(
        store,
        worker_id="worker-test",
        lease_seconds=60,
        heartbeat_interval_seconds=60,
    )


def test_process_marks_progress_completes_and_logs() -> None:
    store = FakeStore()
    job = make_job()

    assert make_runner(store).process(job) is True

    assert store.progress == [(job["id"], SMOKE_STAGE, 50)]
    assert store.completed == [(job["id"], "completed")]
    assert [log["stage"] for log in store.logs] == [SMOKE_STAGE, "completed"]
    assert all(log["job_id"] == job["id"] for log in store.logs)
    assert all(log["article_id"] == job["article_id"] for log in store.logs)
    assert store.logs[0]["details"]["worker_id"] == "worker-test"
    assert store.logs[0]["details"]["production_mode"] == "auto"


def test_process_returns_false_when_completion_lease_is_lost() -> None:
    store = FakeStore()
    store.complete_result = False
    job = make_job()

    assert make_runner(store).process(job) is False

    assert store.completed == []
    assert store.logs[-1]["level"] == "warning"
    assert "Lease lost" in store.logs[-1]["message"]


def test_process_records_error_and_reraises() -> None:
    store = FakeStore()
    store.fail_progress = True
    job = make_job()

    with pytest.raises(RuntimeError, match="progress write failed"):
        make_runner(store).process(job)

    assert store.logs[-1]["level"] == "error"
    assert store.logs[-1]["details"]["error_type"] == "RuntimeError"


def test_lease_keeper_renews_in_background_until_stopped() -> None:
    store = FakeStore()
    keeper = LeaseKeeper(
        store,
        job_id="job-1",
        worker_id="worker-test",
        lease_seconds=60,
        interval_seconds=0.01,
    )

    keeper.start()
    try:
        deadline = time.monotonic() + 2.0
        while not store.renewals and time.monotonic() < deadline:
            time.sleep(0.01)
        assert store.renewals
        assert store.renewals[0] == ("job-1", "worker-test")
    finally:
        keeper.stop()

    count_after_stop = len(store.renewals)
    time.sleep(0.05)
    assert len(store.renewals) == count_after_stop
