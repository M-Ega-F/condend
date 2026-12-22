from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from condend_worker.config import Settings
from condend_worker.pipeline.manual_assets import ManualAssembly
from condend_worker.pipeline.media import MediaPipeline
from condend_worker.pipeline.render import RenderProcessor
from condend_worker.storage import LocalStorage
from tests.fakes import FakeStore, make_article
from tests.media_helpers import (
    StubTTSProvider,
    make_job_dict,
    make_video_file,
    requires_ffmpeg,
    small_media_row,
)

NARRATIONS = [
    "Pemerintah memperpanjang pendaftaran.",
    "Jumlah pelamar bertambah.",
    "Pelamar membaca pengumuman.",
]
ARTICLE_TEXT = " ".join(NARRATIONS)


def make_settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


def make_manual_row() -> dict[str, Any]:
    row = small_media_row()
    row["manual_clips"] = {
        "max_size_mb": 20,
        "min_width": 16,
        "min_height": 16,
        "aspect_tolerance": 0.05,
        "duration_tolerance": 0.15,
    }
    return row


def setup_store(
    tmp_path: Path,
    *,
    clip_duration: float = 2.0,
    bad_scene: int | None = None,
) -> tuple[FakeStore, str, LocalStorage, dict[str, Any]]:
    article = make_article()
    article["full_content"] = ARTICLE_TEXT
    store = FakeStore()
    store.article = article
    store.media_settings_row = make_manual_row()
    job_id = str(uuid.uuid4())
    scenes = [
        {
            "scene_order": order,
            "narration": NARRATIONS[order - 1],
            "subtitle_text": NARRATIONS[order - 1],
            "visual_type": "manual_clip",
            "visual_prompt": f"Prompt scene {order}",
            "negative_prompt": "teks, watermark",
            "motion_preset": "ken_burns",
            "transition": "fade",
            "duration_seconds": 1.0,
            "prompt_pack": {"prompt": f"Prompt scene {order}", "aspect_ratio": "9:16"},
        }
        for order in (1, 2, 3)
    ]
    store.replace_scenes(job_id, scenes)
    storage = LocalStorage(tmp_path / "media")
    for scene in store.scenes:
        order = int(scene["scene_order"])
        width, height = (180, 320)
        if bad_scene == order:
            width, height = (320, 180)
        clip = make_video_file(
            tmp_path / f"clip-{order}.mp4",
            duration_seconds=clip_duration,
            width=width,
            height=height,
        )
        key = f"jobs/{job_id}/manual/scene-{order:02d}.mp4"
        storage.put_file(key, clip, "video/mp4")
        asset = store.insert_media_asset(
            job_id=job_id,
            scene_id=str(scene["id"]),
            asset_type="manual_clip",
            source="manual_upload",
            storage_key=key,
            mime_type="video/mp4",
            size_bytes=clip.stat().st_size,
            provider="manual",
            status="ready",
        )
        scene["asset_id"] = asset["id"]
        scene["manual_asset_status"] = "uploaded"
    script = {
        "id": str(uuid.uuid4()),
        "article_id": article["id"],
        "status": "approved",
        "version": 1,
        "full_text": ARTICLE_TEXT,
    }
    store.scripts = [script]
    return store, job_id, storage, script


def build_assembly(
    store: FakeStore, storage: LocalStorage
) -> ManualAssembly:
    pipeline = MediaPipeline(
        store,
        make_settings(),
        "worker-test",
        storage=storage,
        tts_provider=StubTTSProvider(),
    )
    return ManualAssembly(
        store,
        make_settings(),
        "worker-test",
        storage=storage,
        media_pipeline=pipeline,
    )


@requires_ffmpeg
def test_assembly_validates_clips_and_prepares_audio(tmp_path: Path) -> None:
    store, job_id, storage, script = setup_store(tmp_path)
    assembly = build_assembly(store, storage)

    result = assembly.prepare(job_id=job_id, article=store.article, script=script)  # type: ignore[arg-type]

    assert result is not None
    assert result["clips"]["count"] == 3
    assert result["audio"]["timeline_duration_seconds"] >= 4.0
    assert all(scene["manual_asset_status"] == "validated" for scene in store.scenes)
    assert all(scene["manual_asset_error"] is None for scene in store.scenes)
    assert any(asset["type"] == "voiceover" for asset in store.media_assets)
    manual_assets = [asset for asset in store.media_assets if asset["type"] == "manual_clip"]
    assert all(asset["metadata"].get("validation") for asset in manual_assets)
    stages = [(call["status"], call["stage"]) for call in store.job_status_calls]
    assert ("assembling", "assembling") in stages
    assert ("audio_generating", "audio_generating") in stages


@requires_ffmpeg
def test_assembly_rejects_invalid_clip_and_returns_to_awaiting(tmp_path: Path) -> None:
    store, job_id, storage, script = setup_store(tmp_path, bad_scene=2)
    assembly = build_assembly(store, storage)

    result = assembly.prepare(job_id=job_id, article=store.article, script=script)  # type: ignore[arg-type]

    assert result is None
    rejected = [scene for scene in store.scenes if scene["manual_asset_status"] == "rejected"]
    assert len(rejected) == 1
    assert rejected[0]["scene_order"] == 2
    assert "9:16" in str(rejected[0]["manual_asset_error"])
    last = store.job_status_calls[-1]
    assert last["status"] == "awaiting_manual_assets"
    assert last["release_lease"] is True
    assert not any(asset["type"] == "voiceover" for asset in store.media_assets)


@requires_ffmpeg
def test_assembly_rejects_clip_shorter_than_final_timeline(tmp_path: Path) -> None:
    store, job_id, storage, script = setup_store(tmp_path, clip_duration=1.0)
    assembly = build_assembly(store, storage)

    result = assembly.prepare(job_id=job_id, article=store.article, script=script)  # type: ignore[arg-type]

    assert result is None
    rejected = [scene for scene in store.scenes if scene["manual_asset_status"] == "rejected"]
    assert rejected
    assert any("durasi final" in str(scene["manual_asset_error"]) for scene in rejected)
    last = store.job_status_calls[-1]
    assert last["status"] == "awaiting_manual_assets"


@requires_ffmpeg
def test_semi_auto_render_produces_library_video(tmp_path: Path) -> None:
    store, job_id, storage, script = setup_store(tmp_path)
    assembly = build_assembly(store, storage)
    assert assembly.prepare(job_id=job_id, article=store.article, script=script) is not None  # type: ignore[arg-type]

    article_id = str(store.article["id"])  # type: ignore[index]
    store.render_jobs = [make_job_dict(job_id, article_id)]
    processor = RenderProcessor(store, make_settings(), "render-worker", storage=storage)

    assert processor.run_once() is True
    video = store.get_generated_video(job_id)
    assert video is not None
    assert video["qc_status"] == "passed"
    assert video["qc_details"]["failed_checks"] == []
    assert storage.exists(video["storage_key"])
