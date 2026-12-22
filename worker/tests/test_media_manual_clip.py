from __future__ import annotations

from pathlib import Path

import pytest

from condend_worker.media.manual_clip import (
    ManualClipError,
    ManualClipSpec,
    validate_manual_clip,
)
from tests.media_helpers import make_video_file, requires_ffmpeg, write_wav

SMALL_SPEC = ManualClipSpec(
    max_size_bytes=20 * 1024 * 1024,
    min_width=16,
    min_height=16,
    aspect_tolerance=0.05,
    duration_tolerance=0.15,
)


@requires_ffmpeg
def test_valid_portrait_clip_passes(tmp_path: Path) -> None:
    clip = make_video_file(
        tmp_path / "scene.mp4", duration_seconds=2.0, width=180, height=320, fps=30
    )
    info = validate_manual_clip(
        clip, scene_duration_seconds=1.5, spec=SMALL_SPEC, scene_order=1
    )
    assert (info.width, info.height) == (180, 320)
    assert info.video_codec == "h264"
    assert info.duration_seconds == pytest.approx(2.0, abs=0.15)
    assert info.has_audio is False
    assert info.to_metadata()["width"] == 180


@requires_ffmpeg
def test_clip_with_audio_is_detected(tmp_path: Path) -> None:
    clip = make_video_file(
        tmp_path / "scene.mp4", duration_seconds=1.5, width=180, height=320, with_audio=True
    )
    info = validate_manual_clip(clip, scene_duration_seconds=1.0, spec=SMALL_SPEC)
    assert info.has_audio is True


@requires_ffmpeg
def test_short_clip_is_rejected_with_tolerance_message(tmp_path: Path) -> None:
    clip = make_video_file(tmp_path / "short.mp4", duration_seconds=1.0, width=180, height=320)
    with pytest.raises(ManualClipError) as exc_info:
        validate_manual_clip(clip, scene_duration_seconds=2.0, spec=SMALL_SPEC, scene_order=2)
    message = str(exc_info.value)
    assert "Scene 2" in message
    assert "terlalu pendek" in message
    assert "unggah ulang" in message.lower()


@requires_ffmpeg
def test_landscape_clip_is_rejected(tmp_path: Path) -> None:
    clip = make_video_file(tmp_path / "wide.mp4", duration_seconds=2.0, width=320, height=180)
    with pytest.raises(ManualClipError) as exc_info:
        validate_manual_clip(clip, scene_duration_seconds=1.0, spec=SMALL_SPEC)
    assert "9:16" in str(exc_info.value)


@requires_ffmpeg
def test_resolution_below_minimum_is_rejected(tmp_path: Path) -> None:
    clip = make_video_file(tmp_path / "small.mp4", duration_seconds=2.0, width=90, height=160)
    tall_spec = ManualClipSpec(
        max_size_bytes=20 * 1024 * 1024,
        min_width=100,
        min_height=200,
    )
    with pytest.raises(ManualClipError) as exc_info:
        validate_manual_clip(clip, scene_duration_seconds=1.0, spec=tall_spec)
    assert "di bawah minimum" in str(exc_info.value)


@requires_ffmpeg
def test_audio_only_file_is_rejected(tmp_path: Path) -> None:
    audio = write_wav(tmp_path / "only.wav", 1.0)
    with pytest.raises(ManualClipError) as exc_info:
        validate_manual_clip(audio, scene_duration_seconds=1.0, spec=SMALL_SPEC)
    assert "stream video" in str(exc_info.value)


@requires_ffmpeg
def test_oversized_clip_is_rejected(tmp_path: Path) -> None:
    clip = make_video_file(tmp_path / "big.mp4", duration_seconds=2.0, width=180, height=320)
    tiny_spec = ManualClipSpec(
        max_size_bytes=100,
        min_width=16,
        min_height=16,
    )
    with pytest.raises(ManualClipError) as exc_info:
        validate_manual_clip(clip, scene_duration_seconds=1.0, spec=tiny_spec)
    assert "melebihi batas" in str(exc_info.value)


def test_missing_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ManualClipError) as exc_info:
        validate_manual_clip(tmp_path / "absent.mp4", scene_duration_seconds=1.0)
    assert "tidak dapat dibaca" in str(exc_info.value)


def test_spec_from_row_uses_defaults_and_overrides() -> None:
    default = ManualClipSpec.from_row(None)
    assert (default.min_width, default.min_height) == (1080, 1920)
    assert default.duration_tolerance == pytest.approx(0.15)
    custom = ManualClipSpec.from_row(
        {"max_size_mb": 10, "min_width": 720, "duration_tolerance": 0.2}
    )
    assert custom.max_size_bytes == 10 * 1024 * 1024
    assert custom.min_width == 720
    assert custom.duration_tolerance == pytest.approx(0.2)
