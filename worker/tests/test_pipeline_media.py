from __future__ import annotations

import uuid
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from condend_worker.config import Settings
from condend_worker.media.config import MediaSettings
from condend_worker.pipeline.media import (
    MediaPipeline,
    MediaPipelineError,
    StageLeaseLostError,
    compute_timeline,
)
from condend_worker.storage import LocalStorage
from tests.fakes import FakeStore, make_article
from tests.media_helpers import (
    StubImageProvider,
    StubTTSProvider,
    png_bytes,
    requires_ffmpeg,
    small_media_row,
)


def make_settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


def media_row(**overrides: Any) -> dict[str, Any]:
    row = small_media_row(**overrides)
    row["video"] = dict(row["video"])
    row["video"].update({"scenes_min": 1, "scenes_max": 6})
    return row


def make_store(
    scenes: list[dict[str, Any]],
    *,
    row: dict[str, Any] | None = None,
    article: dict[str, Any] | None = None,
) -> tuple[FakeStore, str, dict[str, Any], dict[str, Any]]:
    store = FakeStore()
    if article is not None:
        store.article = article
    store.media_settings_row = row or media_row()
    job_id = str(uuid.uuid4())
    store.replace_scenes(job_id, scenes)
    script = {
        "id": str(uuid.uuid4()),
        "article_id": store.article["id"],  # type: ignore[index]
        "status": "approved",
        "full_text": "Script lengkap untuk produksi.",
    }
    store.scripts = [script]
    return store, job_id, store.article, script  # type: ignore[return-value]


def scene(order: int, *, prompt: str = "Kantor berita", **extra: Any) -> dict[str, Any]:
    narration = extra.pop("narration", f"Narasi scene {order} pendek.")
    return {
        "scene_order": order,
        "narration": narration,
        "subtitle_text": extra.pop("subtitle_text", narration),
        "visual_type": extra.pop("visual_type", "ai_image"),
        "visual_prompt": prompt,
        "negative_prompt": "teks, watermark",
        "motion_preset": "ken_burns",
        "transition": "fade",
        "duration_seconds": 20.0,
        **extra,
    }


def make_pipeline(
    store: FakeStore,
    storage: LocalStorage,
    *,
    image_providers: list[Any] | None = None,
    tts_provider: Any | None = None,
) -> MediaPipeline:
    return MediaPipeline(
        store,
        make_settings(),
        "worker-test",
        storage=storage,
        image_providers=image_providers
        if image_providers is not None
        else [StubImageProvider(name="workers_ai")],
        tts_provider=tts_provider or StubTTSProvider(),
        sleep=lambda _: None,
    )


def test_compute_timeline_pads_to_minimum_and_keeps_sum_exact() -> None:
    slots = compute_timeline(
        [("a", 1, 0.5), ("b", 2, 0.5), ("c", 3, 0.5)],
        min_total_seconds=4.0,
        max_total_seconds=10.0,
    )
    assert [slot.scene_id for slot in slots] == ["a", "b", "c"]
    assert sum(slot.duration_seconds for slot in slots) == pytest.approx(4.0)
    assert slots[0].start_seconds == 0.0
    assert slots[1].start_seconds == slots[0].duration_seconds
    assert slots[2].start_seconds == pytest.approx(
        slots[0].duration_seconds + slots[1].duration_seconds
    )
    assert all(slot.duration_seconds > 0.5 for slot in slots)


def test_compute_timeline_shrinks_gap_before_exceeding_max() -> None:
    slots = compute_timeline(
        [("a", 1, 29.85), ("b", 2, 29.85), ("c", 3, 29.85)],
        min_total_seconds=45.0,
        max_total_seconds=90.0,
    )
    total = sum(slot.duration_seconds for slot in slots)
    assert total <= 90.0
    assert total == pytest.approx(89.91)
    assert all(
        slot.duration_seconds >= audio + 0.1
        for slot, audio in zip(slots, [29.85, 29.85, 29.85], strict=True)
    )


def test_compute_timeline_raises_when_narration_exceeds_max() -> None:
    with pytest.raises(MediaPipelineError) as exc_info:
        compute_timeline(
            [("a", 1, 30.0), ("b", 2, 30.0), ("c", 3, 30.0)],
            min_total_seconds=45.0,
            max_total_seconds=90.0,
        )
    assert exc_info.value.stage == "audio_generating"
    assert "melebihi durasi maksimum" in str(exc_info.value)

    with pytest.raises(MediaPipelineError, match="Tidak ada scene"):
        compute_timeline([], min_total_seconds=45, max_total_seconds=90)


def test_sentence_timeline_uses_audio_and_rejects_excess_padding() -> None:
    slots = compute_timeline(
        [("a", 1, 10.0), ("b", 2, 15.0), ("c", 3, 20.0)],
        min_total_seconds=45,
        max_total_seconds=90,
        pad_to_minimum=False,
    )
    assert [slot.duration_seconds for slot in slots] == [10.45, 15.45, 20.45]
    with pytest.raises(MediaPipelineError, match="Perpanjang script"):
        compute_timeline(
            [("a", 1, 2.0)], min_total_seconds=45, max_total_seconds=90, pad_to_minimum=False
        )


def test_sentence_visuals_generate_each_scene_even_with_identical_prompt(tmp_path: Path) -> None:
    scenes = [scene(1, prompt="Gedung"), scene(2, prompt="Gedung"), scene(3, prompt="Gedung")]
    store, job_id, _article, _script = make_store(scenes)
    image = StubImageProvider(name="workers_ai")
    pipeline = make_pipeline(store, LocalStorage(tmp_path / "media"), image_providers=[image])
    result = pipeline._prepare_assets(
        job_id=job_id,
        article_id="article-1",
        media_settings=MediaSettings.from_row(media_row()),
        scenes=store.scenes,
        seed_salt="",
        sentence_visuals=True,
    )
    assert result["generated_ai"] == 3
    assert len(image.calls) == 3
    assert len({item["asset_id"] for item in store.scenes}) == 3


@requires_ffmpeg
def test_prepare_generates_assets_audio_subtitles_and_music(tmp_path: Path) -> None:
    article = make_article()
    scenes = [
        scene(1, narration="Pemerintah memperpanjang pendaftaran CPNS 2026."),
        scene(2, prompt="Kantor berita", narration="Jumlah pelamar mencapai tiga juta orang."),
        scene(
            3,
            visual_type="motion_graphic",
            prompt="",
            narration="Pelamar membaca pengumuman resmi instansi.",
        ),
    ]
    store, job_id, article, script = make_store(scenes, article=article)
    storage = LocalStorage(tmp_path / "media")
    image = StubImageProvider(name="workers_ai")
    tts = StubTTSProvider()
    pipeline = make_pipeline(store, storage, image_providers=[image], tts_provider=tts)

    result = pipeline.prepare(job_id=job_id, article=article, script=script)

    assert result["assets"] == {
        "scene_count": 3,
        "generated_ai": 1,
        "generated_motion": 1,
        "reused": 1,
        "unique_assets": 1,
    }
    assert result["audio"]["scene_count"] == 3
    assert result["audio"]["tts_providers"] == ["stub_tts"]
    assert result["audio"]["music"]["provider"] == "generated"
    assert result["audio"]["music"]["generated_fallback"] is True
    assert 4.0 <= result["audio"]["timeline_duration_seconds"] <= 20.0
    assert len(image.calls) == 1
    assert len(tts.calls) == 3

    assert store.job_updates == [
        ("asset_generating", "asset_generating", 52),
        ("audio_generating", "audio_generating", 72),
    ]

    ordered = sorted(store.scenes, key=lambda item: item["scene_order"])
    assert all(item["asset_id"] for item in ordered)
    assert all(item["generation_status"] == "completed" for item in ordered)
    assert all(item["generation_error"] is None for item in ordered)
    assert ordered[0]["asset_id"] == ordered[1]["asset_id"]
    assert ordered[2]["asset_id"] != ordered[0]["asset_id"]
    assert ordered[0]["start_seconds"] == 0.0
    assert ordered[1]["start_seconds"] == pytest.approx(ordered[0]["duration_seconds"], abs=0.01)
    assert sum(item["duration_seconds"] for item in ordered) == pytest.approx(
        result["audio"]["timeline_duration_seconds"], abs=0.02
    )

    types = Counter(asset["type"] for asset in store.media_assets)
    assert types == {
        "ai_image": 1,
        "motion_graphic": 1,
        "subtitle": 2,
        "voiceover": 1,
        "music": 1,
    }
    ai_asset = next(asset for asset in store.media_assets if asset["type"] == "ai_image")
    assert ai_asset["provider"] == "workers_ai"
    assert ai_asset["source"] == "ai_generated"
    assert ai_asset["metadata"]["prompt"].startswith("Kantor berita.")
    assert ai_asset["metadata"]["scene_order"] == 1
    assert "license" in ai_asset["license_info"]

    subtitle_assets = [asset for asset in store.media_assets if asset["type"] == "subtitle"]
    srt_asset = next(asset for asset in subtitle_assets if asset["metadata"]["format"] == "srt")
    ass_asset = next(asset for asset in subtitle_assets if asset["metadata"]["format"] == "ass")
    assert srt_asset["metadata"]["cue_count"] > 0
    assert srt_asset["metadata"]["cues"][0]["text"]
    srt_text = storage.get_bytes(srt_asset["storage_key"]).decode("utf-8")
    ass_text = storage.get_bytes(ass_asset["storage_key"]).decode("utf-8")
    assert "-->" in srt_text
    assert "[Events]" in ass_text and "Style: Subtitle," in ass_text
    assert storage.exists(result["audio"]["srt_key"])
    assert storage.exists(result["audio"]["ass_key"])

    voiceover = next(asset for asset in store.media_assets if asset["type"] == "voiceover")
    assert storage.exists(voiceover["storage_key"])
    metadata = voiceover["metadata"]
    assert metadata["scene_count"] == 3
    assert metadata["duration_seconds"] == pytest.approx(
        result["audio"]["timeline_duration_seconds"], abs=0.05
    )
    assert len(metadata["scenes"]) == 3
    assert len(metadata["cues"]) == result["audio"]["cue_count"]
    assert len(metadata["word_boundaries"]) > 0
    assert all(scene_info["audio_duration_seconds"] > 0 for scene_info in metadata["scenes"])
    assert metadata["scenes"][0]["boundaries"][0]["start"] >= 0.0

    music = next(asset for asset in store.media_assets if asset["type"] == "music")
    assert music["source"] == "template"
    assert music["provider"] == "generated"
    assert music["license_info"]["royalty_free"] is True
    assert storage.exists(result["audio"]["music_key"])

    assert [
        (record["provider"], record["usage_type"], record["units"])
        for record in store.usage_records
    ] == [
        ("workers_ai", "image", 1.0),
        ("stub_tts", "tts", len("Pemerintah memperpanjang pendaftaran CPNS 2026.")),
        ("stub_tts", "tts", len("Jumlah pelamar mencapai tiga juta orang.")),
        ("stub_tts", "tts", len("Pelamar membaca pengumuman resmi instansi.")),
    ]
    log_messages = " | ".join(str(log.get("message")) for log in store.logs)
    assert "Motion graphic scene 3 dibuat" in log_messages
    assert "memakai ulang gambar yang sama" in log_messages
    assert "Voice-over scene 1 dibuat" in log_messages
    assert "Musik latar siap" in log_messages
    assert "Voice-over, subtitle, dan musik latar selesai" in log_messages


@requires_ffmpeg
def test_prepare_limits_unique_ai_images_and_reuses_visuals(tmp_path: Path) -> None:
    row = media_row()
    row["video"]["scenes_max"] = 2
    scenes = [
        scene(1, prompt="Gedung pemerintahan"),
        scene(2, prompt="Pelamar membaca pengumuman"),
        scene(3, prompt="Suasana kantor layanan publik"),
    ]
    store, job_id, article, script = make_store(scenes, row=row)
    storage = LocalStorage(tmp_path / "media")
    image = StubImageProvider(name="workers_ai")
    pipeline = make_pipeline(store, storage, image_providers=[image])

    result = pipeline.prepare(job_id=job_id, article=article, script=script)

    assert len(image.calls) == 2
    assert result["assets"]["generated_ai"] == 2
    assert result["assets"]["unique_assets"] == 2
    assert result["assets"]["reused"] == 1
    ordered = sorted(store.scenes, key=lambda item: item["scene_order"])
    assert ordered[2]["asset_id"] == ordered[0]["asset_id"]
    assert len([r for r in store.usage_records if r["usage_type"] == "image"]) == 2


@requires_ffmpeg
def test_prepare_reuses_existing_ready_scene_asset_from_storage(tmp_path: Path) -> None:
    scenes = [scene(1, narration="Narasi pertama pendek.")]
    store, job_id, article, script = make_store(scenes)
    storage = LocalStorage(tmp_path / "media")
    scene_id = store.scenes[0]["id"]
    storage_key = f"jobs/{job_id}/assets/existing.png"
    storage.put_bytes(storage_key, png_bytes(), "image/png")
    existing = store.insert_media_asset(
        job_id=job_id,
        scene_id=scene_id,
        asset_type="ai_image",
        source="ai_generated",
        storage_key=storage_key,
        mime_type="image/png",
        size_bytes=len(png_bytes()),
        width=180,
        height=320,
        license_info={"provider": "test"},
        provider="workers_ai",
        metadata={"prompt": "existing"},
    )
    store.scenes[0]["asset_id"] = existing["id"]
    image = StubImageProvider(name="workers_ai")
    pipeline = make_pipeline(store, storage, image_providers=[image])

    result = pipeline.prepare(job_id=job_id, article=article, script=script)

    assert image.calls == []
    assert result["assets"]["generated_ai"] == 0
    assert result["assets"]["reused"] == 1
    assert store.scenes[0]["generation_status"] == "completed"


@requires_ffmpeg
def test_prepare_falls_back_to_second_image_provider_and_records_errors(tmp_path: Path) -> None:
    scenes = [scene(1, narration="Narasi pertama pendek.")]
    store, job_id, article, script = make_store(scenes)
    storage = LocalStorage(tmp_path / "media")
    primary = StubImageProvider(name="workers_ai", fail_times=5, fail_message="API down")
    fallback = StubImageProvider(name="ai_horde")
    sleeps: list[float] = []
    pipeline = MediaPipeline(
        store,
        make_settings(),
        "worker-test",
        storage=storage,
        image_providers=[primary, fallback],
        tts_provider=StubTTSProvider(),
        sleep=sleeps.append,
    )

    pipeline.prepare(job_id=job_id, article=article, script=script)

    assert len(primary.calls) == 2
    assert len(fallback.calls) == 1
    assert sleeps == [0.5]
    ai_asset = next(asset for asset in store.media_assets if asset["type"] == "ai_image")
    assert ai_asset["provider"] == "ai_horde"
    assert any("workers_ai" in error for error in ai_asset["metadata"]["provider_errors"])
    warning_logs = [
        log
        for log in store.logs
        if log["stage"] == "asset_generating" and log["level"] == "warning"
    ]
    assert warning_logs and warning_logs[0]["details"]["fallback_used"] is True
    usage_providers = [r["provider"] for r in store.usage_records if r["usage_type"] == "image"]
    assert usage_providers == ["ai_horde"]


@requires_ffmpeg
def test_prepare_skips_workers_ai_when_daily_image_quota_is_exhausted(tmp_path: Path) -> None:
    row = media_row(quota_limits={"workers_ai": {"daily_image_limit": 1}})
    scenes = [scene(1, narration="Narasi pertama pendek.")]
    store, job_id, article, script = make_store(scenes, row=row)
    store.record_provider_usage(
        provider="workers_ai", usage_type="image", units=1, unit_label="image"
    )
    storage = LocalStorage(tmp_path / "media")
    primary = StubImageProvider(name="workers_ai")
    fallback = StubImageProvider(name="ai_horde")
    pipeline = make_pipeline(store, storage, image_providers=[primary, fallback])

    pipeline.prepare(job_id=job_id, article=article, script=script)

    assert primary.calls == []
    assert len(fallback.calls) == 1
    ai_asset = next(asset for asset in store.media_assets if asset["type"] == "ai_image")
    assert ai_asset["provider"] == "ai_horde"


@requires_ffmpeg
def test_prepare_image_failure_marks_scene_failed_and_raises(tmp_path: Path) -> None:
    scenes = [scene(1, narration="Narasi pertama pendek.")]
    store, job_id, article, script = make_store(scenes)
    storage = LocalStorage(tmp_path / "media")
    pipeline = make_pipeline(
        store,
        storage,
        image_providers=[
            StubImageProvider(name="workers_ai", fail_times=9, fail_message="down"),
            StubImageProvider(name="ai_horde", fail_times=9, fail_message="down too"),
        ],
    )

    with pytest.raises(MediaPipelineError) as exc_info:
        pipeline.prepare(job_id=job_id, article=article, script=script)

    assert exc_info.value.stage == "asset_generating"
    assert "Gagal membuat gambar AI scene 1" in str(exc_info.value)
    assert "regenerate" in str(exc_info.value)
    assert store.scenes[0]["generation_status"] == "failed"
    assert "down too" in store.scenes[0]["generation_error"]
    assert not [asset for asset in store.media_assets if asset["type"] == "ai_image"]
    assert not [asset for asset in store.media_assets if asset["type"] == "voiceover"]
    assert store.logs[-1]["level"] == "error"


@requires_ffmpeg
def test_prepare_tts_failure_raises_audio_stage(tmp_path: Path) -> None:
    scenes = [scene(2, narration="Narasi kedua pendek.")]
    store, job_id, article, script = make_store(scenes)
    storage = LocalStorage(tmp_path / "media")
    pipeline = make_pipeline(
        store, storage, tts_provider=StubTTSProvider(name="stub_tts", fail=True)
    )

    with pytest.raises(MediaPipelineError) as exc_info:
        pipeline.prepare(job_id=job_id, article=article, script=script)

    assert exc_info.value.stage == "audio_generating"
    assert "Gagal membuat voice-over scene 2" in str(exc_info.value)
    assert store.job_updates[-1][0] == "audio_generating"
    assert not [asset for asset in store.media_assets if asset["type"] == "voiceover"]


def test_prepare_tts_quota_without_fallback_raises(tmp_path: Path) -> None:
    row = media_row(quota_limits={"tts": {"daily_character_limit": 5}})
    scenes = [scene(1, narration="Narasi pertama pendek.")]
    store, job_id, article, script = make_store(scenes, row=row)
    store.record_provider_usage(
        provider="edge_tts", usage_type="tts", units=5, unit_label="characters"
    )
    storage = LocalStorage(tmp_path / "media")
    pipeline = MediaPipeline(
        store,
        make_settings(),
        "worker-test",
        storage=storage,
        image_providers=[StubImageProvider(name="workers_ai")],
    )

    with pytest.raises(MediaPipelineError) as exc_info:
        pipeline.prepare(job_id=job_id, article=article, script=script)

    assert exc_info.value.stage == "audio_generating"
    assert "Kuota karakter TTS harian tercapai" in str(exc_info.value)


@requires_ffmpeg
def test_prepare_rejects_kill_switch_manual_clip_and_missing_inputs(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path / "media")

    store, job_id, article, script = make_store([scene(1)], row=media_row(kill_switch=True))
    with pytest.raises(MediaPipelineError, match="Kill switch"):
        make_pipeline(store, storage).prepare(job_id=job_id, article=article, script=script)

    store, job_id, article, script = make_store([scene(1, visual_type="manual_clip")])
    with pytest.raises(MediaPipelineError, match="manual_clip"):
        make_pipeline(store, storage).prepare(job_id=job_id, article=article, script=script)

    store, job_id, article, script = make_store([])
    with pytest.raises(MediaPipelineError, match="Storyboard belum tersedia"):
        make_pipeline(store, storage).prepare(job_id=job_id, article=article, script=script)

    store, job_id, article, script = make_store([scene(1)])
    with pytest.raises(MediaPipelineError) as exc_info:
        make_pipeline(store, storage).prepare(job_id=job_id, article=article, script=None)
    assert exc_info.value.stage == "audio_generating"
    assert "Script belum tersedia" in str(exc_info.value)

    store, job_id, article, script = make_store([scene(1)])
    script["full_text"] = "   "
    with pytest.raises(MediaPipelineError, match="tidak memiliki teks narasi"):
        make_pipeline(store, storage).prepare(job_id=job_id, article=article, script=script)

    store, job_id, article, script = make_store([scene(1, narration="", subtitle_text="")])
    with pytest.raises(MediaPipelineError, match="tidak memiliki narasi"):
        make_pipeline(store, storage).prepare(job_id=job_id, article=article, script=script)


def test_prepare_raises_stage_lease_lost_when_status_update_rejected(tmp_path: Path) -> None:
    store, job_id, article, script = make_store([scene(1)])
    store.fail_stage = True

    with pytest.raises(StageLeaseLostError):
        make_pipeline(store, LocalStorage(tmp_path / "media")).prepare(
            job_id=job_id, article=article, script=script
        )
