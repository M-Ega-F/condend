from __future__ import annotations

import time
import uuid

from condend_worker.config import Settings
from condend_worker.service import WorkerService
from tests.fakes import FakeStore


def make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "worker_id": "worker-test",
        "worker_poll_interval_seconds": 0.1,
        "worker_lease_seconds": 30,
        "worker_heartbeat_interval_seconds": 10,
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)  # type: ignore[arg-type]


def make_job() -> dict[str, object]:
    return {
        "id": str(uuid.uuid4()),
        "article_id": str(uuid.uuid4()),
        "production_mode": "auto",
        "priority": 0,
    }


def test_once_processes_single_job_and_exits() -> None:
    store = FakeStore([make_job(), make_job()])
    service = WorkerService(make_settings(), store, start_health_server=False)

    assert service.run(once=True) == 0
    assert len(store.completed) == 1
    assert len(store.jobs) == 1


def test_once_with_empty_queue_returns_zero() -> None:
    store = FakeStore()
    service = WorkerService(make_settings(), store, start_health_server=False)

    assert service.run(once=True) == 0
    assert store.claim_calls == 1
    assert store.completed == []


def test_once_returns_one_when_claim_fails() -> None:
    store = FakeStore()
    store.fail_claim = True
    service = WorkerService(make_settings(), store, start_health_server=False)

    assert service.run(once=True) == 1


def test_request_stop_ends_loop_cleanly() -> None:
    store = FakeStore()
    service = WorkerService(make_settings(), store, start_health_server=False)
    service.request_stop()

    started = time.monotonic()
    assert service.run() == 0
    assert time.monotonic() - started < 1.0
    assert store.claim_calls == 0
