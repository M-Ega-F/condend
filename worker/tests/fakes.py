from __future__ import annotations

from typing import Any


class FakeStore:
    """In-memory JobStore double for unit tests."""

    def __init__(self, jobs: list[dict[str, Any]] | None = None) -> None:
        self.jobs = list(jobs or [])
        self.logs: list[dict[str, Any]] = []
        self.progress: list[tuple[str, str, int]] = []
        self.completed: list[tuple[str, str]] = []
        self.renewals: list[tuple[str, str]] = []
        self.claim_calls = 0
        self.fail_claim = False
        self.complete_result = True
        self.fail_progress = False

    def claim_next_job(self, worker_id: str, lease_seconds: int) -> dict[str, Any] | None:
        self.claim_calls += 1
        if self.fail_claim:
            raise RuntimeError("database unavailable")
        if not self.jobs:
            return None
        return self.jobs.pop(0)

    def renew_lease(self, job_id: str, worker_id: str, lease_seconds: int) -> bool:
        self.renewals.append((job_id, worker_id))
        return True

    def mark_progress(self, job_id: str, worker_id: str, stage: str, progress: int) -> bool:
        if self.fail_progress:
            raise RuntimeError("progress write failed")
        self.progress.append((job_id, stage, progress))
        return True

    def complete_job(self, job_id: str, worker_id: str, stage: str) -> bool:
        if not self.complete_result:
            return False
        self.completed.append((job_id, stage))
        return True

    def log_event(self, **kwargs: Any) -> None:
        self.logs.append(kwargs)

    def ping(self) -> bool:
        return True
