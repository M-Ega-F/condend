from __future__ import annotations

import uuid
from typing import Any

from condend_worker.ai.schemas import (
    AnalysisResult,
    SceneResult,
    ScriptResult,
    StoryboardResult,
)


def make_article(article_id: str | None = None) -> dict[str, Any]:
    return {
        "id": article_id or str(uuid.uuid4()),
        "title": "Artikel Uji",
        "canonical_url": "https://example.com/uji",
        "full_content": "Isi artikel uji yang cukup panjang. " * 20,
        "description": "Ringkasan uji",
        "published_at": "2026-12-22T00:00:00+07:00",
        "source_name": "Contoh",
    }


def default_analysis() -> AnalysisResult:
    return AnalysisResult(
        topic="Ekonomi",
        summary="Ringkasan artikel uji.",
        main_facts=["Fakta pertama.", "Fakta kedua."],
        entities=["Bank Indonesia"],
        dates_numbers=["5%"],
        story_angle="Kenapa ini penting bagi pembaca.",
        quality_score=80,
        eligibility_score=85,
        eligibility="eligible",
        rejection_reason="",
        estimated_duration_seconds=60,
    )


def default_script() -> ScriptResult:
    hook = "Pemerintah memperpanjang masa pendaftaran CPNS 2026 selama beberapa hari ke depan."
    context = (
        "Perpanjangan ini memberi kesempatan lebih luas bagi pelamar yang belum "
        "menyelesaikan berkas administrasi."
    )
    main_story = (
        "Jumlah pelamar sudah menembus tiga juta orang di seluruh Indonesia, dengan "
        "formasi kementerian kehutanan menjadi salah satu yang paling diminati."
    )
    supporting = [
        "Batas pendaftaran resmi diperpanjang.",
        "Seleksi administrasi tetap berjalan sesuai jadwal awal.",
        "Pelamar wajib memeriksa pengumuman resmi.",
    ]
    closing = (
        "Pelamar diminta menyelesaikan seluruh berkas sebelum tenggat baru dan "
        "memantau kanal resmi instansi."
    )
    return ScriptResult(
        hook=hook,
        context=context,
        main_story=main_story,
        supporting_facts=supporting,
        closing=closing,
        full_text=" ".join([hook, context, main_story, *supporting, closing]),
        estimated_duration_seconds=60,
    )


def default_storyboard() -> StoryboardResult:
    presets = ["ken_burns", "zoom_in", "pan_left"]
    scenes = [
        SceneResult(
            scene_order=order,
            duration_seconds=20.0,
            narration=f"Narasi scene {order}.",
            subtitle_text=f"Subtitle {order}",
            visual_type="ai_image",
            visual_prompt=f"Suasana kantor berita, meja redaksi, ilustrasi {order}, komposisi 9:16",
            negative_prompt="teks, watermark, logo",
            motion_preset=presets[order - 1],
            transition="cut",
            asset_requirements="1 gambar AI",
        )
        for order in (1, 2, 3)
    ]
    return StoryboardResult(scenes=scenes)


def default_manual_storyboard() -> StoryboardResult:
    presets = ["ken_burns", "zoom_in", "pan_left"]
    scenes = [
        SceneResult(
            scene_order=order,
            duration_seconds=20.0,
            narration=f"Narasi scene {order}.",
            subtitle_text=f"Subtitle {order}",
            visual_type="manual_clip",
            visual_prompt=f"Klip manual suasana kantor berita {order}, komposisi 9:16",
            negative_prompt="teks, watermark, logo",
            motion_preset=presets[order - 1],
            transition="cut",
            asset_requirements="1 klip video manual 9:16",
        )
        for order in (1, 2, 3)
    ]
    return StoryboardResult(scenes=scenes)


_DEFAULT_RESPONSES = {
    AnalysisResult: default_analysis,
    ScriptResult: default_script,
    StoryboardResult: default_storyboard,
}


class FakeGenerator:
    """StructuredGenerator double: returns queued responses or valid defaults."""

    def __init__(self, responses: list[Any] | None = None) -> None:
        self.responses = list(responses or [])
        self.calls: list[dict[str, Any]] = []

    def generate(self, *, system: str, prompt: str, schema: type) -> Any:
        self.calls.append({"system": system, "prompt": prompt, "schema": schema})
        response = self.responses.pop(0) if self.responses else _DEFAULT_RESPONSES[schema]()
        if isinstance(response, Exception):
            raise response
        if isinstance(response, dict):
            return schema.model_validate(response)
        return response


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

        self.article: dict[str, Any] | None = make_article()
        self.content_settings: dict[str, Any] = {
            "language": "id",
            "tone": "informatif",
            "prompt_version": "v1",
            "model": "gemini-2.5-flash",
            "approval_required": True,
            "min_score": 60,
        }
        self.analysis: dict[str, Any] | None = None
        self.scripts: list[dict[str, Any]] = []
        self.scenes: list[dict[str, Any]] = []
        self.job_updates: list[tuple[str, str, int]] = []
        self.job_status_calls: list[dict[str, Any]] = []
        self.failed_jobs: list[tuple[str, str]] = []
        self.scheduled_retries: list[dict[str, Any]] = []
        self.production_controls: dict[str, Any] = {
            "kill_switch": False,
            "daily_video_cap": 10,
            "quota_limits": {},
            "retry_policy": {
                "max_retries": 3,
                "base_delay_seconds": 60,
                "max_delay_seconds": 3600,
            },
        }
        self.completed_today = 0
        self.article_statuses: list[str] = []
        self.approved_scripts: list[str] = []
        self.fail_stage = False

        # Phase 4 media pipeline state
        self.media_settings_row: dict[str, Any] = {"kill_switch": False}
        self.media_assets: list[dict[str, Any]] = []
        self.usage_records: list[dict[str, Any]] = []
        self.generated_videos: list[dict[str, Any]] = []
        self.retention_due_videos: list[dict[str, Any]] = []
        self.render_jobs: list[dict[str, Any]] = []
        self.render_claim_calls: list[tuple[str, int, str | None]] = []
        self.deleted_video_ids: list[str] = []
        self._asset_counter = 0

    # -- queue ----------------------------------------------------------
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

    # -- content --------------------------------------------------------
    def get_article(self, article_id: str) -> dict[str, Any] | None:
        if self.article is not None and self.article["id"] == article_id:
            return self.article
        return None

    def get_content_settings(self) -> dict[str, Any]:
        return dict(self.content_settings)

    def get_analysis(self, article_id: str) -> dict[str, Any] | None:
        return self.analysis

    def save_analysis(
        self,
        article_id: str,
        *,
        result: dict[str, Any],
        model: str,
        prompt_version: str,
        eligibility_status: str,
        rejection_reason: str | None,
    ) -> dict[str, Any]:
        self.analysis = {
            "article_id": article_id,
            "model": model,
            "prompt_version": prompt_version,
            "eligibility_status": eligibility_status,
            "rejection_reason": rejection_reason,
            **result,
        }
        return self.analysis

    def set_article_status(self, article_id: str, status: str) -> None:
        self.article_statuses.append(status)

    def get_latest_script(self, article_id: str) -> dict[str, Any] | None:
        return self.scripts[-1] if self.scripts else None

    def insert_script(
        self,
        article_id: str,
        job_id: str,
        *,
        result: dict[str, Any],
        model: str,
        prompt_version: str,
        language: str,
        tone: str,
    ) -> dict[str, Any]:
        script = {
            "id": str(uuid.uuid4()),
            "article_id": article_id,
            "job_id": job_id,
            "status": "draft",
            "version": len(self.scripts) + 1,
            "model": model,
            "prompt_version": prompt_version,
            **result,
        }
        self.scripts.append(script)
        return script

    def approve_script(self, script_id: str, approver_id: str | None = None) -> None:
        self.approved_scripts.append(script_id)
        for script in self.scripts:
            if script["id"] == script_id:
                script["status"] = "approved"

    def get_scenes(self, job_id: str) -> list[dict[str, Any]]:
        return [dict(scene) for scene in self.scenes]

    def replace_scenes(self, job_id: str, scenes: list[dict[str, Any]]) -> None:
        self.scenes = [
            {
                "id": str(uuid.uuid4()),
                "job_id": job_id,
                "asset_id": None,
                "start_seconds": None,
                "generation_status": "pending",
                "generation_error": None,
                "manual_asset_status": "pending",
                "manual_asset_error": None,
                **scene,
            }
            for scene in scenes
        ]

    def delete_scenes(self, job_id: str) -> None:
        self.scenes = []

    def set_job_status(
        self,
        job_id: str,
        worker_id: str,
        *,
        status: str,
        stage: str,
        progress: int,
        release_lease: bool = False,
    ) -> bool:
        if self.fail_stage:
            return False
        self.job_updates.append((status, stage, progress))
        self.job_status_calls.append(
            {
                "job_id": job_id,
                "worker_id": worker_id,
                "status": status,
                "stage": stage,
                "progress": progress,
                "release_lease": release_lease,
            }
        )
        return True

    def fail_job(self, job_id: str, worker_id: str, *, stage: str, error: str) -> bool:
        self.failed_jobs.append((stage, error))
        return True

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
    ) -> bool:
        self.scheduled_retries.append(
            {
                "job_id": job_id,
                "worker_id": worker_id,
                "stage": stage,
                "error": error,
                "retry_count": retry_count,
                "delay_seconds": delay_seconds,
                "max_retries": max_retries,
            }
        )
        return True

    def get_production_controls(self) -> dict[str, Any]:
        return dict(self.production_controls)

    def count_completed_videos_today(self) -> int:
        return self.completed_today

    # -- Phase 4 media pipeline / library -------------------------------
    def claim_next_render_job(
        self, worker_id: str, lease_seconds: int, job_id: str | None = None
    ) -> dict[str, Any] | None:
        self.render_claim_calls.append((worker_id, lease_seconds, job_id))
        if not self.render_jobs:
            return None
        if job_id is not None:
            for index, job in enumerate(self.render_jobs):
                if str(job["id"]) == job_id:
                    return self.render_jobs.pop(index)
            return None
        return self.render_jobs.pop(0)

    def get_media_settings_row(self) -> dict[str, Any]:
        return dict(self.media_settings_row)

    def get_media_asset(self, asset_id: str) -> dict[str, Any] | None:
        for asset in self.media_assets:
            if str(asset["id"]) == str(asset_id):
                return dict(asset)
        return None

    def get_job_assets(self, job_id: str) -> list[dict[str, Any]]:
        return [
            dict(asset)
            for asset in self.media_assets
            if str(asset["job_id"]) == str(job_id) and asset.get("deleted_at") is None
        ]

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
        license_info: dict[str, Any] | None = None,
        provider: str | None = None,
        metadata: dict[str, Any] | None = None,
        status: str = "ready",
    ) -> dict[str, Any]:
        if any(
            asset["storage_key"] == storage_key and asset.get("deleted_at") is None
            for asset in self.media_assets
        ):
            raise RuntimeError(f"duplicate storage_key: {storage_key}")
        self._asset_counter += 1
        asset = {
            "id": str(uuid.uuid4()),
            "job_id": job_id,
            "scene_id": scene_id,
            "type": asset_type,
            "source": source,
            "storage_key": storage_key,
            "mime_type": mime_type,
            "size_bytes": size_bytes,
            "width": width,
            "height": height,
            "duration_seconds": duration_seconds,
            "checksum": checksum,
            "license_info": dict(license_info or {}),
            "provider": provider,
            "metadata": dict(metadata or {}),
            "status": status,
            "created_at": f"{self._asset_counter:09d}",
            "deleted_at": None,
        }
        self.media_assets.append(asset)
        return dict(asset)

    def update_scene_asset(
        self,
        scene_id: str,
        *,
        asset_id: str | None,
        generation_status: str,
        generation_error: str | None = None,
    ) -> None:
        for scene in self.scenes:
            if str(scene["id"]) == str(scene_id):
                scene["asset_id"] = asset_id
                scene["generation_status"] = generation_status
                scene["generation_error"] = generation_error
                return

    def update_scene_timeline(self, job_id: str, slots: list[dict[str, Any]]) -> None:
        by_id = {str(slot["scene_id"]): slot for slot in slots}
        for scene in self.scenes:
            slot = by_id.get(str(scene["id"]))
            if slot is not None:
                scene["start_seconds"] = slot["start_seconds"]
                scene["duration_seconds"] = slot["duration_seconds"]

    def update_scene_manual(
        self, scene_id: str, *, status: str, error: str | None = None
    ) -> None:
        for scene in self.scenes:
            if str(scene["id"]) == str(scene_id):
                scene["manual_asset_status"] = status
                scene["manual_asset_error"] = error
                return

    def update_media_asset_metadata(
        self,
        asset_id: str,
        *,
        metadata: dict[str, Any],
        duration_seconds: float | None = None,
        width: int | None = None,
        height: int | None = None,
    ) -> None:
        for asset in self.media_assets:
            if str(asset["id"]) == str(asset_id):
                asset["metadata"] = {**asset.get("metadata", {}), **metadata}
                if duration_seconds is not None:
                    asset["duration_seconds"] = duration_seconds
                if width is not None:
                    asset["width"] = width
                if height is not None:
                    asset["height"] = height
                return

    def get_daily_usage(self, provider: str | None, usage_type: str) -> float:
        total = 0.0
        for record in self.usage_records:
            if record["usage_type"] != usage_type:
                continue
            if provider is not None and record["provider"] != provider:
                continue
            total += float(record["units"])
        return total

    def record_provider_usage(
        self,
        *,
        provider: str,
        usage_type: str,
        units: float,
        unit_label: str,
        job_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        estimated_cost_usd: float = 0,
    ) -> None:
        self.usage_records.append(
            {
                "provider": provider,
                "usage_type": usage_type,
                "units": units,
                "unit_label": unit_label,
                "job_id": job_id,
                "metadata": dict(metadata or {}),
                "estimated_cost_usd": estimated_cost_usd,
            }
        )

    def upsert_generated_video(self, **kwargs: Any) -> dict[str, Any]:
        for video in self.generated_videos:
            if video["job_id"] == kwargs["job_id"]:
                video.update(kwargs)
                video["deleted_at"] = None
                return dict(video)
        video = {
            "id": str(uuid.uuid4()),
            "created_at": f"video-{len(self.generated_videos) + 1:04d}",
            "published_at": None,
            "deleted_at": None,
            **kwargs,
        }
        self.generated_videos.append(video)
        return dict(video)

    def get_generated_video(self, job_id: str) -> dict[str, Any] | None:
        for video in self.generated_videos:
            if video["job_id"] == job_id:
                return dict(video)
        return None

    def list_videos_due_retention(self, retention_days: int) -> list[dict[str, Any]]:
        return [
            dict(video) for video in self.retention_due_videos if video.get("deleted_at") is None
        ]

    def mark_generated_video_deleted(self, video_id: str) -> None:
        self.deleted_video_ids.append(video_id)
        for video in self.generated_videos:
            if str(video["id"]) == str(video_id):
                video["deleted_at"] = "deleted"
        for video in self.retention_due_videos:
            if str(video["id"]) == str(video_id):
                video["deleted_at"] = "deleted"


class FakeMediaPipeline:
    """MediaPipeline double for JobRunner tests."""

    def __init__(
        self,
        *,
        result: dict[str, Any] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.result = result or {"assets": {}, "audio": {}}
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def prepare(
        self,
        *,
        job_id: str,
        article: dict[str, Any],
        script: dict[str, Any] | None,
        seed_salt: str = "",
    ) -> dict[str, Any]:
        self.calls.append(
            {
                "job_id": job_id,
                "article_id": article.get("id"),
                "script_id": script.get("id") if script else None,
                "seed_salt": seed_salt,
            }
        )
        if self.error is not None:
            raise self.error
        return self.result


class FakeManualAssembly:
    """ManualAssembly double for JobRunner tests."""

    _UNSET = object()

    def __init__(
        self,
        *,
        result: dict[str, Any] | object | None = _UNSET,
        error: Exception | None = None,
    ) -> None:
        self.result = (
            {"audio": {}, "clips": {}} if result is self._UNSET else result
        )
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def prepare(
        self,
        *,
        job_id: str,
        article: dict[str, Any],
        script: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        self.calls.append(
            {
                "job_id": job_id,
                "article_id": article.get("id"),
                "script_id": script.get("id") if script else None,
            }
        )
        if self.error is not None:
            raise self.error
        return self.result
