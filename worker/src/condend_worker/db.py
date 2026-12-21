from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol


class JobStore(Protocol):
    """Persistence boundary for the worker loop; implemented by PostgresJobStore."""

    def claim_next_job(self, worker_id: str, lease_seconds: int) -> dict[str, Any] | None: ...

    def renew_lease(self, job_id: str, worker_id: str, lease_seconds: int) -> bool: ...

    def mark_progress(self, job_id: str, worker_id: str, stage: str, progress: int) -> bool: ...

    def complete_job(self, job_id: str, worker_id: str, stage: str) -> bool: ...

    def log_event(
        self,
        *,
        job_id: str | None,
        article_id: str | None,
        stage: str,
        level: str,
        message: str,
        details: Mapping[str, Any] | None = None,
        provider: str | None = None,
        duration_ms: int | None = None,
    ) -> None: ...

    def ping(self) -> bool: ...
