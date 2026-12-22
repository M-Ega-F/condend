from __future__ import annotations

from pathlib import Path

from condend_worker.media.composer import SceneRenderInput, build_scene_filter


def video_scene(source_seconds: float, duration: float = 2.0) -> SceneRenderInput:
    return SceneRenderInput(
        scene_order=1,
        duration_seconds=duration,
        start_seconds=0.0,
        visual_path=Path("clip.mp4"),
        visual_type="manual_clip",
        is_video=True,
        source_duration_seconds=source_seconds,
    )


def test_long_video_clip_is_trimmed_without_stretch() -> None:
    output = build_scene_filter(
        0, video_scene(5.0), frames=60, width=1080, height=1920, fps=30, motion_strength=1.0
    )
    assert "zoompan" not in output
    assert "setpts=(PTS-STARTPTS)*1" in output or "setpts=(PTS-STARTPTS)" in output
    assert "trim=end_frame=60" in output
    assert "tpad" not in output
    assert output.endswith("[v0]")


def test_short_video_clip_is_slowed_within_tolerance() -> None:
    output = build_scene_filter(
        0, video_scene(1.9), frames=60, width=1080, height=1920, fps=30, motion_strength=1.0
    )
    assert "setpts=(PTS-STARTPTS)*" in output
    assert "tpad" not in output


def test_very_short_video_clip_is_frozen_after_max_slowdown() -> None:
    output = build_scene_filter(
        0, video_scene(0.5), frames=60, width=1080, height=1920, fps=30, motion_strength=1.0
    )
    assert "setpts=(PTS-STARTPTS)*1.15" in output
    assert "tpad=stop_mode=clone" in output
    assert output.count("trim=end_frame=60") >= 1
