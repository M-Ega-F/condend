from __future__ import annotations

import logging
import threading
import time
from collections.abc import Mapping
from typing import Any

from condend_worker.db import JobStore

logger = logging.getLogger(__name__)

SMOKE_STAGE = "foundation_smoke"


class LeaseKeeper:
    """Renews the lease in the background so long stages keep their claim."""

    def __init__(
        self,
        store: JobStore,
        *,
        job_id: str,
        worker_id: str,
        lease_seconds: int,
        interval_seconds: float,
    ) -> None:
        self._store = store
        self._job_id = job_id
        self._worker_id = worker_id
        self._lease_seconds = lease_seconds
        self._interval_seconds = interval_seconds
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name=f"lease-{job_id[:8]}", daemon=True
        )

    def start(self) -> None:
        if self._interval_seconds > 0:
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop.wait(self._interval_seconds):
            try:
                renewed = self._store.renew_lease(
                    self._job_id, self._worker_id, self._lease_seconds
                )
            except Exception:
                logger.exception("lease renewal failed", extra={"job_id": self._job_id})
                continue
            if not renewed:
                logger.warning(
                    "lease renewal rejected; job is no longer owned by this worker",
                    extra={"job_id": self._job_id},
                )
                return


class JobRunner:
    """Executes a claimed job.

    Phase 1 intentionally ships a smoke handler only: it records progress and
    completes the job so claim/lease/logging can be verified end to end. The
    pipeline dispatcher replaces ``_execute`` from Phase 2 onward.
    """

    def __init__(
        self,
        store: JobStore,
        *,
        worker_id: str,
        lease_seconds: int,
        heartbeat_interval_seconds: float,
        smoke_delay_seconds: float = 0.0,
    ) -> None:
        self._store = store
        self._worker_id = worker_id
        self._lease_seconds = lease_seconds
        self._heartbeat_interval_seconds = heartbeat_interval_seconds
        self._smoke_delay_seconds = smoke_delay_seconds

    def process(self, job: Mapping[str, Any]) -> bool:
        job_id = str(job["id"])
        raw_article_id = job.get("article_id")
        article_id = str(raw_article_id) if raw_article_id else None
        extra = {"job_id": job_id, "article_id": article_id, "stage": SMOKE_STAGE}
        lease = LeaseKeeper(
            self._store,
            job_id=job_id,
            worker_id=self._worker_id,
            lease_seconds=self._lease_seconds,
            interval_seconds=self._heartbeat_interval_seconds,
        )

        self._store.log_event(
            job_id=job_id,
            article_id=article_id,
            stage=SMOKE_STAGE,
            level="info",
            message="Foundation smoke job claimed by worker",
            details={
                "worker_id": self._worker_id,
                "production_mode": job.get("production_mode"),
                "priority": job.get("priority"),
            },
        )
        lease.start()
        try:
            if not self._store.mark_progress(
                job_id=job_id, worker_id=self._worker_id, stage=SMOKE_STAGE, progress=50
            ):
                logger.warning("lease lost before progress update", extra=extra)
                self._store.log_event(
                    job_id=job_id,
                    article_id=article_id,
                    stage=SMOKE_STAGE,
                    level="warning",
                    message="Lease lost before smoke progress update",
                    details={"worker_id": self._worker_id},
                )
                return False

            if self._smoke_delay_seconds > 0:
                time.sleep(self._smoke_delay_seconds)

            if not self._store.complete_job(
                job_id=job_id, worker_id=self._worker_id, stage="completed"
            ):
                logger.warning("lease lost before completion", extra=extra)
                self._store.log_event(
                    job_id=job_id,
                    article_id=article_id,
                    stage=SMOKE_STAGE,
                    level="warning",
                    message="Lease lost before smoke completion",
                    details={"worker_id": self._worker_id},
                )
                return False

            self._store.log_event(
                job_id=job_id,
                article_id=article_id,
                stage="completed",
                level="info",
                message="Phase 1 smoke worker completed job",
                details={"worker_id": self._worker_id, "phase": 1},
            )
            logger.info("completed foundation smoke job", extra=extra)
            return True
        except Exception as exc:
            logger.exception("job processing failed", extra=extra)
            self._store.log_event(
                job_id=job_id,
                article_id=article_id,
                stage=SMOKE_STAGE,
                level="error",
                message="Job processing raised an error",
                details={
                    "worker_id": self._worker_id,
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                },
            )
            raise
        finally:
            lease.stop()
