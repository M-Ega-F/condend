from __future__ import annotations

import logging
import signal
import threading
import time
from collections.abc import Callable
from types import FrameType

from condend_worker.ai.gemini import StructuredGenerator
from condend_worker.config import Settings
from condend_worker.db import JobStore
from condend_worker.health import HealthServer
from condend_worker.ingest.runner import run_queued
from condend_worker.ingest.store import PostgresIngestionStore
from condend_worker.ops.render_trigger import trigger_render_job
from condend_worker.pipeline.retention import run_retention_cleanup
from condend_worker.reliability import production_pause_reason
from condend_worker.runner import JobRunner
from condend_worker.storage import build_storage
from condend_worker.store import PostgresJobStore, create_pool

logger = logging.getLogger(__name__)


class WorkerService:
    """Always-on loop: claim -> process -> repeat, with graceful shutdown."""

    def __init__(
        self,
        settings: Settings,
        store: JobStore,
        *,
        start_health_server: bool = True,
        ingestion_handler: Callable[[], bool] | None = None,
        generator: StructuredGenerator | None = None,
        maintenance_handler: Callable[[], None] | None = None,
    ) -> None:
        self._settings = settings
        self._store = store
        self._ingestion_handler = ingestion_handler
        self._maintenance_handler = maintenance_handler
        self._runner = JobRunner(
            store,
            worker_id=settings.worker_id,
            lease_seconds=settings.worker_lease_seconds,
            heartbeat_interval_seconds=settings.worker_heartbeat_interval_seconds,
            settings=settings,
            generator=generator,
        )
        self._stop = threading.Event()
        self._health: HealthServer | None = None
        if start_health_server:
            self._health = HealthServer(
                host=settings.worker_health_host,
                port=settings.port,
                worker_id=settings.worker_id,
                ready_check=self._ready,
            )

    def _ready(self) -> bool:
        return self._store.ping()

    def request_stop(self, signum: int | None = None, _frame: FrameType | None = None) -> None:
        if signum is not None:
            logger.info("shutdown signal received", extra={"signal": signal.Signals(signum).name})
        self._stop.set()

    def run(self, *, once: bool = False) -> int:
        if self._health is not None:
            self._health.start()
            logger.info("health server listening", extra={"port": self._health.port})
        processed = 0
        pause_reason: str | None = None
        try:
            while not self._stop.is_set():
                if self._maintenance_handler is not None:
                    try:
                        self._maintenance_handler()
                    except Exception:
                        logger.exception("maintenance handler failed; continuing")
                reason = production_pause_reason(self._store)
                if reason is not None:
                    if reason != pause_reason:
                        logger.warning("production paused", extra={"reason": reason})
                        pause_reason = reason
                    if once:
                        logger.info("production paused", extra={"reason": reason})
                        return 0
                    self._stop.wait(self._settings.worker_poll_interval_seconds)
                    continue
                pause_reason = None
                try:
                    job = self._store.claim_next_job(
                        self._settings.worker_id, self._settings.worker_lease_seconds
                    )
                except Exception:
                    logger.exception("failed to claim job; retrying after poll interval")
                    if once:
                        return 1
                    self._stop.wait(self._settings.worker_poll_interval_seconds)
                    continue

                if job is None:
                    if self._ingestion_handler is not None:
                        try:
                            if self._ingestion_handler():
                                continue
                        except Exception:
                            logger.exception("ingestion run failed; continuing")
                    if once:
                        logger.info("no claimable job found")
                        return 0
                    self._stop.wait(self._settings.worker_poll_interval_seconds)
                    continue

                job_id = str(job["id"])
                logger.info(
                    "claimed job",
                    extra={"job_id": job_id, "production_mode": job.get("production_mode")},
                )
                try:
                    if self._runner.process(job):
                        processed += 1
                except Exception:
                    # JobRunner already records the failure and backoff; keep the loop alive.
                    logger.exception("job processing failed", extra={"job_id": job_id})
                    if once:
                        return 1

                if once:
                    return 0
        finally:
            if self._health is not None:
                self._health.stop()
            logger.info("worker loop stopped", extra={"processed_jobs": processed})
        return 0


def serve(settings: Settings, *, once: bool = False) -> int:
    pool = create_pool(settings)
    ingestion_store = PostgresIngestionStore(pool)
    store = PostgresJobStore(pool)
    state: dict[str, object] = {"last_retention": 0.0, "last_dispatch_check": 0.0, "storage": None}

    def maintenance() -> None:
        now = time.monotonic()
        if settings.github_render_repository and settings.github_render_token:
            last_check = float(state["last_dispatch_check"] or 0.0)
            if not last_check or now - last_check >= 60:
                state["last_dispatch_check"] = now
                if production_pause_reason(store) is None:
                    for job_id in store.reserve_render_redispatches():
                        trigger_render_job(settings, condend_job_id=job_id)
        interval = settings.retention_check_interval_seconds
        if interval <= 0:
            return
        last = float(state["last_retention"] or 0.0)
        if last and now - last < interval:
            return
        state["last_retention"] = now
        if state["storage"] is None:
            state["storage"] = build_storage(settings)
        run_retention_cleanup(store, state["storage"])  # type: ignore[arg-type]

    service = WorkerService(
        settings,
        store,
        ingestion_handler=lambda: run_queued(settings, ingestion_store),
        maintenance_handler=maintenance,
    )
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, service.request_stop)
    try:
        return service.run(once=once)
    finally:
        pool.close()
