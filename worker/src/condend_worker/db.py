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

    # -- Phase 4 media pipeline / library -------------------------------
    def claim_next_render_job(
        self, worker_id: str, lease_seconds: int, job_id: str | None = None
    ) -> dict[str, Any] | None: ...

    def get_media_settings_row(self) -> dict[str, Any]: ...

    def get_media_asset(self, asset_id: str) -> dict[str, Any] | None: ...

    def get_job_assets(self, job_id: str) -> list[dict[str, Any]]: ...

    def insert_media_asset(
        self,
        *,
        job_id: str,
        scene_id: str | None,
        asset_type: str,
        source: str,
        storage_key: str,
        mime_type: str | None,
        size_bytes: int | None,
        width: int | None = None,
        height: int | None = None,
        duration_seconds: float | None = None,
        checksum: str | None = None,
        license_info: Mapping[str, Any] | None = None,
        provider: str | None = None,
        metadata: Mapping[str, Any] | None = None,
        status: str = "ready",
    ) -> dict[str, Any]: ...

    def update_scene_asset(
        self,
        scene_id: str,
        *,
        asset_id: str | None,
        generation_status: str,
        generation_error: str | None = None,
    ) -> None: ...

    def update_scene_manual(
        self, scene_id: str, *, status: str, error: str | None = None
    ) -> None: ...

    def update_media_asset_metadata(
        self,
        asset_id: str,
        *,
        metadata: Mapping[str, Any],
        duration_seconds: float | None = None,
        width: int | None = None,
        height: int | None = None,
    ) -> None: ...

    def update_scene_timeline(self, job_id: str, slots: list[Mapping[str, Any]]) -> None: ...

    def schedule_retry(
        self,
        job_id: str,
        worker_id: str,
        *,
        stage: str,
        error: str,
        retry_count: int,
        delay_seconds: int,
        max_retries: int,
    ) -> bool: ...

    def get_production_controls(self) -> dict[str, Any]: ...

    def count_completed_videos_today(self) -> int: ...

    def get_daily_usage(self, provider: str | None, usage_type: str) -> float: ...

    def record_provider_usage(
        self,
        *,
        provider: str,
        usage_type: str,
        units: float,
        unit_label: str,
        job_id: str | None = None,
        metadata: Mapping[str, Any] | None = None,
        estimated_cost_usd: float = 0,
    ) -> None: ...

    def upsert_generated_video(
        self,
        *,
        job_id: str,
        article_id: str,
        storage_key: str | None,
        thumbnail_key: str | None,
        subtitle_key: str | None,
        duration_seconds: float | None,
        width: int | None,
        height: int | None,
        fps: int | None,
        file_size_bytes: int | None,
        qc_status: str,
        qc_details: Mapping[str, Any] | None,
    ) -> dict[str, Any]: ...

    def list_videos_due_retention(self, retention_days: int) -> list[dict[str, Any]]: ...

    def mark_generated_video_deleted(self, video_id: str) -> None: ...
