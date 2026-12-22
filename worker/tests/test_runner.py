from __future__ import annotations

import uuid
from typing import Any

from condend_worker.ai.gemini import StructuredGenerator
from condend_worker.ai.schemas import AnalysisResult
from condend_worker.config import Settings
from condend_worker.pipeline.manual_assets import ManualAssemblyError
from condend_worker.pipeline.media import MediaPipelineError, StageLeaseLostError
from condend_worker.runner import JobRunner
from tests.fakes import (
    FakeGenerator,
    FakeManualAssembly,
    FakeMediaPipeline,
    FakeStore,
    default_analysis,
    default_manual_storyboard,
    default_script,
)


def make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "worker_id": "worker-test",
        "worker_lease_seconds": 120,
        "worker_heartbeat_interval_seconds": 60,
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)  # type: ignore[arg-type]


def make_job(article_id: str) -> dict[str, Any]:
    return {
        "id": str(uuid.uuid4()),
        "article_id": article_id,
        "production_mode": "auto",
        "priority": 5,
    }


def make_runner(
    store: FakeStore,
    generator: StructuredGenerator | None = None,
    media_pipeline: FakeMediaPipeline | None = None,
    manual_assembly: FakeManualAssembly | None = None,
) -> JobRunner:
    return JobRunner(
        store,
        worker_id="worker-test",
        lease_seconds=60,
        heartbeat_interval_seconds=60,
        settings=make_settings(),
        generator=generator or FakeGenerator(),
        media_pipeline=media_pipeline,  # type: ignore[arg-type]
        manual_assembly=manual_assembly,  # type: ignore[arg-type]
    )


def test_process_runs_all_stages_and_waits_for_review() -> None:
    store = FakeStore()

    assert make_runner(store).process(make_job(store.article["id"])) is True  # type: ignore[index]

    assert [update[1] for update in store.job_updates] == [
        "analyzing",
        "script_generating",
        "storyboard_generating",
        "awaiting_review",
    ]
    assert store.job_updates[-1][0] == "awaiting_review"
    assert store.analysis is not None
    assert store.analysis["eligibility_status"] == "eligible"
    assert store.article_statuses == ["eligible"]
    assert len(store.scripts) == 1
    assert len(store.scenes) == 3
    assert store.failed_jobs == []


def test_rejected_analysis_fails_job_without_script() -> None:
    store = FakeStore()
    rejected = default_analysis().model_copy(
        update={
            "eligibility": "rejected",
            "eligibility_score": 20,
            "rejection_reason": "artikel tidak lengkap",
        }
    )

    result = make_runner(store, FakeGenerator([rejected])).process(
        make_job(store.article["id"])  # type: ignore[index]
    )

    assert result is True
    assert store.failed_jobs and store.failed_jobs[0][0] == "analyzing"
    assert "artikel tidak lengkap" in store.failed_jobs[0][1]
    assert store.scripts == []


def test_low_score_rejects_even_when_model_says_eligible() -> None:
    store = FakeStore()
    store.content_settings["min_score"] = 90

    make_runner(store).process(make_job(store.article["id"]))  # type: ignore[index]

    assert store.analysis is not None
    assert store.analysis["eligibility_status"] == "rejected"
    assert store.article_statuses == ["rejected"]
    assert store.failed_jobs


def test_existing_analysis_skips_gemini_analysis_call() -> None:
    store = FakeStore()
    store.analysis = {
        "eligibility_status": "eligible",
        "topic": "Ekonomi",
        "summary": "Ringkasan",
        "main_facts": ["fakta"],
        "story_angle": "sudut",
        "estimated_duration_seconds": 60,
    }
    generator = FakeGenerator()

    make_runner(store, generator).process(make_job(store.article["id"]))  # type: ignore[index]

    assert all(call["schema"] is not AnalysisResult for call in generator.calls)


def test_invalid_output_is_regenerated_once() -> None:
    store = FakeStore()
    invalid = default_analysis().model_copy(update={"eligibility_score": 150})
    generator = FakeGenerator([invalid])

    assert make_runner(store, generator).process(make_job(store.article["id"])) is True  # type: ignore[index]

    assert generator.calls[0]["schema"] is AnalysisResult
    assert "rejected" in str(generator.calls[1]["prompt"]).lower()
    assert store.analysis is not None
    assert store.analysis["eligibility_status"] == "eligible"


def test_second_invalid_output_schedules_retry() -> None:
    store = FakeStore()
    invalid = default_analysis().model_copy(update={"eligibility_score": 150})

    result = make_runner(store, FakeGenerator([invalid, invalid])).process(
        make_job(store.article["id"])  # type: ignore[index]
    )

    assert result is True
    assert store.failed_jobs == []
    assert store.scheduled_retries
    retry = store.scheduled_retries[0]
    assert "ContentGenerationError" in retry["error"]
    assert retry["retry_count"] == 1
    assert retry["delay_seconds"] == 60


def test_auto_approval_when_review_is_disabled() -> None:
    store = FakeStore()
    store.content_settings["approval_required"] = False
    media = FakeMediaPipeline()

    assert make_runner(store, media_pipeline=media).process(make_job(store.article["id"])) is True  # type: ignore[index]

    assert store.approved_scripts == [store.scripts[0]["id"]]
    assert [update[1] for update in store.job_updates][-1] == "rendering"
    assert store.job_updates[-1] == ("rendering", "rendering", 88)
    assert store.job_status_calls[-1]["release_lease"] is True
    assert len(media.calls) == 1
    assert media.calls[0]["script_id"] == store.scripts[0]["id"]
    assert any("render" in str(log.get("message", "")).lower() for log in store.logs)


def test_approved_job_resumes_media_stages_without_content_generation() -> None:
    store = FakeStore()
    script = {
        "id": str(uuid.uuid4()),
        "article_id": store.article["id"],  # type: ignore[index]
        "status": "approved",
        "full_text": "Narasi lengkap.",
    }
    store.scripts = [script]
    media = FakeMediaPipeline()
    job = make_job(store.article["id"])  # type: ignore[index]
    job["status"] = "approved"

    assert make_runner(store, media_pipeline=media).process(job) is True

    assert [update[1] for update in store.job_updates] == ["rendering"]
    assert store.job_status_calls[0]["release_lease"] is True
    assert all(log["stage"] == "rendering" for log in store.logs)
    assert len(media.calls) == 1
    assert media.calls[0]["script_id"] == script["id"]


def test_media_pipeline_error_schedules_retry_with_stage() -> None:
    store = FakeStore()
    store.content_settings["approval_required"] = False
    media = FakeMediaPipeline(error=MediaPipelineError("audio_generating", "TTS rusak"))

    result = make_runner(store, media_pipeline=media).process(make_job(store.article["id"]))  # type: ignore[index]

    assert result is True
    assert store.failed_jobs == []
    retry = store.scheduled_retries[-1]
    assert retry["stage"] == "audio_generating"
    assert "TTS rusak" in retry["error"]
    assert retry["retry_count"] == 1
    assert store.logs[-1]["stage"] == "audio_generating"
    assert store.logs[-1]["level"] == "warning"


def test_media_stage_lease_lost_returns_false_without_failing_job() -> None:
    store = FakeStore()
    store.content_settings["approval_required"] = False
    media = FakeMediaPipeline(error=StageLeaseLostError("lease hilang"))

    assert make_runner(store, media_pipeline=media).process(make_job(store.article["id"])) is False  # type: ignore[index]

    assert store.failed_jobs == []
    assert store.job_updates[-1][0] == "approved"


def test_missing_gemini_key_fails_job() -> None:
    store = FakeStore()
    runner = JobRunner(
        store,
        worker_id="worker-test",
        lease_seconds=60,
        heartbeat_interval_seconds=60,
        settings=make_settings(),
    )

    assert runner.process(make_job(store.article["id"])) is False  # type: ignore[index]
    assert store.failed_jobs
    assert "GEMINI_API_KEY" in store.failed_jobs[0][1]


def test_lease_lost_before_stage_returns_false() -> None:
    store = FakeStore()
    store.fail_stage = True

    assert make_runner(store).process(make_job(store.article["id"])) is False  # type: ignore[index]
    assert store.failed_jobs == []


def test_manual_mode_after_auto_approval_waits_for_uploads() -> None:
    store = FakeStore()
    store.content_settings["approval_required"] = False
    media = FakeMediaPipeline()
    generator = FakeGenerator(
        responses=[default_analysis(), default_script(), default_manual_storyboard()]
    )
    job = make_job(store.article["id"])  # type: ignore[index]
    job["production_mode"] = "manual_clips"

    assert make_runner(store, generator=generator, media_pipeline=media).process(job) is True

    assert store.approved_scripts == [store.scripts[0]["id"]]
    assert store.job_updates[-1][0] == "awaiting_manual_assets"
    assert store.job_status_calls[-1]["release_lease"] is True
    assert media.calls == []


def test_manual_assets_ready_dispatches_assembly_then_render() -> None:
    store = FakeStore()
    script = {
        "id": str(uuid.uuid4()),
        "article_id": store.article["id"],  # type: ignore[index]
        "status": "approved",
        "full_text": "Narasi lengkap.",
    }
    store.scripts = [script]
    assembly = FakeManualAssembly(result={"audio": {"cue_count": 3}, "clips": {"count": 3}})
    job = make_job(store.article["id"])  # type: ignore[index]
    job["production_mode"] = "manual_clips"
    job["status"] = "manual_assets_ready"

    assert make_runner(store, manual_assembly=assembly).process(job) is True

    assert len(assembly.calls) == 1
    assert assembly.calls[0]["job_id"] == job["id"]
    assert store.job_status_calls[-1]["status"] == "rendering"
    assert store.job_status_calls[-1]["release_lease"] is True


def test_manual_assembly_validation_failure_stops_before_render() -> None:
    store = FakeStore()
    store.scripts = [
        {
            "id": str(uuid.uuid4()),
            "article_id": store.article["id"],  # type: ignore[index]
            "status": "approved",
            "full_text": "Narasi lengkap.",
        }
    ]
    assembly = FakeManualAssembly(result=None)  # type: ignore[arg-type]
    job = make_job(store.article["id"])  # type: ignore[index]
    job["production_mode"] = "manual_clips"
    job["status"] = "manual_assets_ready"

    assert make_runner(store, manual_assembly=assembly).process(job) is True

    assert not any(update[0] == "rendering" for update in store.job_updates)
    assert store.failed_jobs == []


def test_manual_assembly_error_schedules_retry() -> None:
    store = FakeStore()
    store.scripts = [
        {
            "id": str(uuid.uuid4()),
            "article_id": store.article["id"],  # type: ignore[index]
            "status": "approved",
            "full_text": "Narasi lengkap.",
        }
    ]
    assembly = FakeManualAssembly(error=ManualAssemblyError("assembling", "klip rusak"))
    job = make_job(store.article["id"])  # type: ignore[index]
    job["production_mode"] = "manual_clips"
    job["status"] = "manual_assets_ready"

    assert make_runner(store, manual_assembly=assembly).process(job) is True

    assert store.failed_jobs == []
    retry = store.scheduled_retries[-1]
    assert retry["stage"] == "assembling"
    assert "klip rusak" in retry["error"]

def test_retry_exhausted_marks_job_failed() -> None:
    store = FakeStore()
    store.content_settings["approval_required"] = False
    media = FakeMediaPipeline(error=MediaPipelineError("audio_generating", "TTS rusak"))
    job = make_job(store.article["id"])  # type: ignore[index]
    job["retry_count"] = 3

    assert make_runner(store, media_pipeline=media).process(job) is False

    assert store.scheduled_retries == []
    assert store.failed_jobs
    assert "TTS rusak" in store.failed_jobs[0][1]


def test_retry_uses_exponential_backoff() -> None:
    store = FakeStore()
    store.content_settings["approval_required"] = False
    media = FakeMediaPipeline(error=MediaPipelineError("audio_generating", "TTS rusak"))
    job = make_job(store.article["id"])  # type: ignore[index]
    job["retry_count"] = 2

    make_runner(store, media_pipeline=media).process(job)

    assert store.scheduled_retries[-1]["retry_count"] == 3
    assert store.scheduled_retries[-1]["delay_seconds"] == 240


def test_retry_scheduled_job_resumes_from_saved_stage() -> None:
    store = FakeStore()
    script = {
        "id": str(uuid.uuid4()),
        "article_id": store.article["id"],  # type: ignore[index]
        "status": "approved",
        "full_text": "Narasi lengkap.",
    }
    store.scripts = [script]
    media = FakeMediaPipeline()
    job = make_job(store.article["id"])  # type: ignore[index]
    job["status"] = "retry_scheduled"
    job["current_stage"] = "asset_generating"

    assert make_runner(store, media_pipeline=media).process(job) is True

    assert media.calls and media.calls[0]["script_id"] == script["id"]
    assert not any(
        update[1] in ("analyzing", "script_generating", "storyboard_generating")
        for update in store.job_updates
    )
    assert store.job_status_calls[-1]["status"] == "rendering"


def test_kill_switch_pause_does_not_exhaust_retries() -> None:
    from condend_worker.pipeline.media import ProductionPausedError

    store = FakeStore()
    store.content_settings["approval_required"] = False
    media = FakeMediaPipeline(
        error=ProductionPausedError("asset_generating", "Kill switch aktif")
    )
    job = make_job(store.article["id"])  # type: ignore[index]
    job["retry_count"] = 2

    assert make_runner(store, media_pipeline=media).process(job) is True

    retry = store.scheduled_retries[-1]
    assert retry["retry_count"] == 2
    assert retry["delay_seconds"] == 3600
