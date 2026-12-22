from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest

from condend_worker.config import Settings
from condend_worker.media.probe import probe_media
from condend_worker.media.qc import QCCheck, QCResult, is_faststart_mp4
from condend_worker.pipeline.media import MediaPipeline
from condend_worker.pipeline.render import RenderError, RenderProcessor, load_render_assets
from condend_worker.storage import LocalStorage
from tests.fakes import FakeStore, make_article
from tests.media_helpers import (
    StubImageProvider,
    StubTTSProvider,
    make_job_dict,
    requires_ffmpeg,
    small_media_row,
    small_media_settings,
)

ARTICLE_TEXT = (
    "Pemerintah memperpanjang pendaftaran CPNS 2026. "
    "Jumlah pelamar mencapai tiga juta orang. "
    "Pelamar membaca pengumuman resmi instansi."
)


def make_settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


def make_scenes() -> list[dict[str, Any]]:
    return [
        {
            "scene_order": 1,
            "narration": "Pemerintah memperpanjang pendaftaran CPNS 2026.",
            "subtitle_text": "Pemerintah memperpanjang pendaftaran CPNS 2026.",
            "visual_type": "ai_image",
            "visual_prompt": "Gedung pemerintahan",
            "negative_prompt": "teks, watermark",
            "motion_preset": "zoom_in",
            "transition": "fade",
            "duration_seconds": 20.0,
        },
        {
            "scene_order": 2,
            "narration": "Jumlah pelamar mencapai tiga juta orang.",
            "subtitle_text": "Jumlah pelamar mencapai tiga juta orang.",
            "visual_type": "ai_image",
            "visual_prompt": "Kantor layanan publik",
            "negative_prompt": "teks, watermark",
            "motion_preset": "pan_left",
            "transition": "slide",
            "duration_seconds": 20.0,
        },
        {
            "scene_order": 3,
            "narration": "Pelamar membaca pengumuman resmi instansi.",
            "subtitle_text": "Pelamar membaca pengumuman resmi instansi.",
            "visual_type": "ai_image",
            "visual_prompt": "Pelamar membaca pengumuman",
            "negative_prompt": "teks, watermark",
            "motion_preset": "ken_burns",
            "transition": "fade",
            "duration_seconds": 20.0,
        },
    ]


def prepare_media(
    tmp_path: Path,
) -> tuple[FakeStore, str, LocalStorage, dict[str, Any], dict[str, Any], dict[str, Any]]:
    article = make_article()
    article["full_content"] = ARTICLE_TEXT
    store = FakeStore()
    store.article = article
    store.media_settings_row = small_media_row()
    job_id = str(uuid.uuid4())
    store.replace_scenes(job_id, make_scenes())
    script = {
        "id": str(uuid.uuid4()),
        "article_id": article["id"],
        "status": "approved",
        "version": 1,
        "full_text": ARTICLE_TEXT,
    }
    store.scripts = [script]
    storage = LocalStorage(tmp_path / "media")
    pipeline = MediaPipeline(
        store,
        make_settings(),
        "worker-test",
        storage=storage,
        image_providers=[StubImageProvider(name="workers_ai")],
        tts_provider=StubTTSProvider(),
        sleep=lambda _: None,
    )
    result = pipeline.prepare(job_id=job_id, article=article, script=script)
    return store, job_id, storage, article, script, result


def test_load_render_assets_reports_missing_media(tmp_path: Path) -> None:
    store = FakeStore()
    job_id = str(uuid.uuid4())
    with pytest.raises(RenderError) as exc_info:
        load_render_assets(
            store,
            LocalStorage(tmp_path / "empty"),
            job_id=job_id,
            scenes=[],
            media_settings=small_media_settings(),
            workdir=tmp_path / "work",
        )
    message = str(exc_info.value)
    assert "Aset media belum lengkap" in message
    assert "voiceover" in message and "musik" in message
    assert "subtitle ASS" in message and "subtitle SRT" in message


def test_render_processor_fails_cleanly_when_assets_missing(tmp_path: Path) -> None:
    store = FakeStore()
    store.article["full_content"] = ARTICLE_TEXT  # type: ignore[index]
    store.media_settings_row = small_media_row()
    article_id = str(store.article["id"])  # type: ignore[index]
    job_id = str(uuid.uuid4())
    script = {
        "id": str(uuid.uuid4()),
        "article_id": article_id,
        "status": "approved",
        "full_text": ARTICLE_TEXT,
    }
    store.scripts = [script]
    store.replace_scenes(job_id, make_scenes())
    processor = RenderProcessor(
        store,
        make_settings(),
        "render-worker",
        storage=LocalStorage(tmp_path / "empty"),
    )

    assert processor.process(make_job_dict(job_id, article_id)) is False

    assert store.failed_jobs == []
    assert store.scheduled_retries
    retry = store.scheduled_retries[-1]
    assert retry["stage"] == "rendering"
    assert "Aset media belum lengkap" in retry["error"]
    assert "dapat di-regenerate" in retry["error"]
    assert retry["retry_count"] == 1
    assert retry["delay_seconds"] == 60
    assert store.generated_videos == []
    assert store.logs[-1]["stage"] == "rendering"
    assert store.logs[-1]["level"] == "warning"


@requires_ffmpeg
def test_render_processor_runs_full_pipeline_and_saves_library_video(tmp_path: Path) -> None:
    store, job_id, storage, article, script, prepared = prepare_media(tmp_path)
    assert prepared["assets"]["generated_ai"] == 3
    article_id = str(article["id"])
    store.render_jobs = [make_job_dict(job_id, article_id)]
    processor = RenderProcessor(
        store,
        make_settings(),
        "render-worker",
        storage=storage,
    )

    assert processor.run_once() is True
    assert processor.run_once() is False
    assert processor.drain() == 0

    assert store.completed == [(job_id, "completed")]
    stages = [(call["status"], call["stage"], call["progress"]) for call in store.job_status_calls]
    assert ("rendering", "rendering", 8) in stages
    assert ("quality_check", "quality_check", 90) in stages

    video = store.get_generated_video(job_id)
    assert video is not None
    assert video["qc_status"] == "passed"
    assert video["deleted_at"] is None
    assert video["storage_key"] == f"videos/{article_id}/{job_id}.mp4"
    assert video["thumbnail_key"] == f"videos/{article_id}/{job_id}.jpg"
    assert video["subtitle_key"] == f"videos/{article_id}/{job_id}.srt"
    assert (video["width"], video["height"], video["fps"]) == (270, 480, 10)
    assert 4.0 <= float(video["duration_seconds"]) <= 20.0
    assert video["file_size_bytes"] > 1000
    assert video["qc_details"]["passed"] is True
    assert video["qc_details"]["failed_checks"] == []
    assert len(video["qc_details"]["checks"]) >= 11
    assert all(item["passed"] for item in video["qc_details"]["checks"])

    assert storage.exists(video["storage_key"])
    assert storage.exists(video["thumbnail_key"])
    assert storage.exists(video["subtitle_key"])
    srt_text = storage.get_bytes(video["subtitle_key"]).decode("utf-8")
    assert "-->" in srt_text
    thumbnail_assets = [asset for asset in store.media_assets if asset["type"] == "thumbnail"]
    assert len(thumbnail_assets) == 1
    assert thumbnail_assets[0]["storage_key"] == video["thumbnail_key"]
    assert thumbnail_assets[0]["provider"] == "ffmpeg"

    downloaded = tmp_path / "downloaded.mp4"
    downloaded.write_bytes(storage.get_bytes(video["storage_key"]))
    probe = probe_media(downloaded)
    assert (probe["width"], probe["height"]) == (270, 480)
    assert probe["video_codec"] == "h264"
    assert probe["audio_codec"] == "aac"
    assert probe["has_audio"] is True
    assert is_faststart_mp4(downloaded) is True
    assert 4.0 <= float(probe["duration_seconds"]) <= 20.0

    messages = " | ".join(str(log.get("message")) for log in store.logs)
    assert "Render job mulai menyusun video" in messages
    assert "Komposisi video selesai" in messages
    assert "Semua pemeriksaan QC lulus" in messages
    assert "Video, thumbnail, dan SRT diunggah ke storage" in messages
    assert "Video selesai dirender dan masuk library" in messages
    log_stages = [log["stage"] for log in store.logs]
    assert "rendering" in log_stages
    assert "quality_check" in log_stages
    assert "upload" in log_stages
    assert "completed" in log_stages
    assert script["id"] == store.scripts[-1]["id"]


@requires_ffmpeg
def test_render_processor_marks_failed_qc_and_job_actionable(tmp_path: Path) -> None:
    store, job_id, storage, article, _script, _prepared = prepare_media(tmp_path)
    article_id = str(article["id"])
    failed_qc = QCResult(
        passed=False,
        checks=[
            QCCheck(
                id="visual_quality",
                label="Tidak ada frame hitam/korup",
                passed=False,
                detail="segmen frame gelap terdeteksi: 0.0-4.0s",
            )
        ],
        probe={
            "duration_seconds": 4.0,
            "width": 270,
            "height": 480,
            "fps": 10.0,
            "size_bytes": 10_000,
        },
        timeline_duration_seconds=4.0,
        scene_count=3,
        cue_count=3,
    )
    processor = RenderProcessor(
        store,
        make_settings(),
        "render-worker",
        storage=storage,
        qc_runner=lambda _inputs: failed_qc,
    )

    assert processor.process(make_job_dict(job_id, article_id)) is False

    assert store.completed == []
    stage, error = store.failed_jobs[-1]
    assert stage == "quality_check"
    assert "QC gagal: [visual_quality]" in error
    video = store.get_generated_video(job_id)
    assert video is not None
    assert video["qc_status"] == "failed"
    assert video["storage_key"] is None
    assert video["thumbnail_key"] is None
    assert video["deleted_at"] is None
    assert not storage.exists(f"videos/{article_id}/{job_id}.mp4")
    qc_logs = [log for log in store.logs if log["stage"] == "quality_check"]
    assert any(
        log["level"] == "error" and "QC video gagal" in str(log["message"]) for log in qc_logs
    )
