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
        self.failed_jobs: list[tuple[str, str]] = []
        self.article_statuses: list[str] = []
        self.approved_scripts: list[str] = []
        self.fail_stage = False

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
        return list(self.scenes)

    def replace_scenes(self, job_id: str, scenes: list[dict[str, Any]]) -> None:
        self.scenes = [dict(scene, id=str(uuid.uuid4())) for scene in scenes]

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
        return True

    def fail_job(self, job_id: str, worker_id: str, *, stage: str, error: str) -> bool:
        self.failed_jobs.append((stage, error))
        return True
