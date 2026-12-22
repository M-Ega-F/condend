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

    # -- AI content pipeline (Phase 3) ----------------------------------
    def get_article(self, article_id: str) -> dict[str, Any] | None: ...

    def get_content_settings(self) -> dict[str, Any]: ...

    def get_analysis(self, article_id: str) -> dict[str, Any] | None: ...

    def save_analysis(
        self,
        article_id: str,
        *,
        result: Mapping[str, Any],
        model: str,
        prompt_version: str,
        eligibility_status: str,
        rejection_reason: str | None,
    ) -> dict[str, Any]: ...

    def set_article_status(self, article_id: str, status: str) -> None: ...

    def get_latest_script(self, article_id: str) -> dict[str, Any] | None: ...

    def insert_script(
        self,
        article_id: str,
        job_id: str,
        *,
        result: Mapping[str, Any],
        model: str,
        prompt_version: str,
        language: str,
        tone: str,
    ) -> dict[str, Any]: ...

    def approve_script(self, script_id: str, approver_id: str | None = None) -> None: ...

    def get_scenes(self, job_id: str) -> list[dict[str, Any]]: ...

    def replace_scenes(self, job_id: str, scenes: list[Mapping[str, Any]]) -> None: ...

    def delete_scenes(self, job_id: str) -> None: ...

    def set_job_status(
        self,
        job_id: str,
        worker_id: str,
        *,
        status: str,
        stage: str,
        progress: int,
        release_lease: bool = False,
    ) -> bool: ...

    def fail_job(self, job_id: str, worker_id: str, *, stage: str, error: str) -> bool: ...
