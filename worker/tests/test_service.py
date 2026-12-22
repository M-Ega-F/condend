from __future__ import annotations

import time
import uuid

from condend_worker.config import Settings
from condend_worker.service import WorkerService
from tests.fakes import FakeGenerator, FakeStore


def make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "worker_id": "worker-test",
        "worker_poll_interval_seconds": 0.1,
        "worker_lease_seconds": 30,
        "worker_heartbeat_interval_seconds": 10,
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)  # type: ignore[arg-type]


def make_job(article_id: str) -> dict[str, object]:
    return {
        "id": str(uuid.uuid4()),
        "article_id": article_id,
        "production_mode": "auto",
        "priority": 0,
    }


def test_once_processes_single_job_and_exits() -> None:
    store = FakeStore()
    assert store.article is not None
    article_id = store.article["id"]
    store.jobs = [make_job(article_id), make_job(article_id)]
    service = WorkerService(
        make_settings(), store, start_health_server=False, generator=FakeGenerator()
    )

    assert service.run(once=True) == 0
    assert store.job_updates[-1][0] == "awaiting_review"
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

def test_kill_switch_pauses_claiming() -> None:
    store = FakeStore()
    store.production_controls["kill_switch"] = True
    assert store.article is not None
    store.jobs = [make_job(store.article["id"])]
    service = WorkerService(make_settings(), store, start_health_server=False)

    assert service.run(once=True) == 0
    assert store.claim_calls == 0
    assert len(store.jobs) == 1


def test_daily_video_cap_pauses_claiming() -> None:
    store = FakeStore()
    store.completed_today = 10
    assert store.article is not None
    store.jobs = [make_job(store.article["id"])]
    service = WorkerService(make_settings(), store, start_health_server=False)

    assert service.run(once=True) == 0
    assert store.claim_calls == 0
    assert len(store.jobs) == 1
