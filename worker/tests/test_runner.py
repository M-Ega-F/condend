from __future__ import annotations

import uuid
from typing import Any

from condend_worker.ai.gemini import StructuredGenerator
from condend_worker.ai.schemas import AnalysisResult
from condend_worker.config import Settings
from condend_worker.runner import JobRunner
from tests.fakes import FakeGenerator, FakeStore, default_analysis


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


def make_runner(store: FakeStore, generator: StructuredGenerator | None = None) -> JobRunner:
    return JobRunner(
        store,
        worker_id="worker-test",
        lease_seconds=60,
        heartbeat_interval_seconds=60,
        settings=make_settings(),
        generator=generator or FakeGenerator(),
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


def test_second_invalid_output_fails_job() -> None:
    store = FakeStore()
    invalid = default_analysis().model_copy(update={"eligibility_score": 150})

    result = make_runner(store, FakeGenerator([invalid, invalid])).process(
        make_job(store.article["id"])  # type: ignore[index]
    )

    assert result is False
    assert store.failed_jobs
    assert "ContentGenerationError" in store.failed_jobs[0][1]


def test_auto_approval_when_review_is_disabled() -> None:
    store = FakeStore()
    store.content_settings["approval_required"] = False

    assert make_runner(store).process(make_job(store.article["id"])) is True  # type: ignore[index]

    assert store.approved_scripts == [store.scripts[0]["id"]]
    assert store.job_updates[-1] == ("approved", "approved", 100)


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
