from __future__ import annotations

from pathlib import Path

import pytest

from condend_worker.media.audio import (
    AudioValidationError,
    concat_voiceover,
    validate_audio_file,
    volume_levels,
)
from condend_worker.media.composer import (
    RenderInputs,
    SceneRenderInput,
    VideoComposer,
    build_filter_graph,
    build_render_arguments,
    build_scene_filter,
    map_xfade_transition,
    motion_expressions,
    transition_duration,
)
from condend_worker.media.config import BrandingSettings
from condend_worker.media.probe import probe_media
from condend_worker.media.subtitles import SubtitleCue, render_ass
from tests.media_helpers import (
    png_bytes,
    requires_ffmpeg,
    small_media_settings,
    write_wav,
)


@requires_ffmpeg
def test_validate_audio_file_accepts_audible_wav_and_rejects_bad_input(tmp_path: Path) -> None:
    good = write_wav(tmp_path / "good.wav", 1.0, amplitude=0.3)
    info = validate_audio_file(good)
    assert info["duration_seconds"] == pytest.approx(1.0, abs=0.05)
    assert info["probe"]["has_audio"] is True
    assert info["mean_volume_db"] > -45
    assert info["peak_volume_db"] > -35

    with pytest.raises(AudioValidationError, match="kosong atau tidak ditemukan"):
        validate_audio_file(tmp_path / "missing.wav")

    silent = write_wav(tmp_path / "silent.wav", 1.0, amplitude=0.0)
    with pytest.raises(AudioValidationError, match=r"terlalu senyap|peak"):
        validate_audio_file(silent)

    short = write_wav(tmp_path / "short.wav", 0.1)
    with pytest.raises(AudioValidationError, match="terlalu pendek"):
        validate_audio_file(short, min_duration_seconds=0.5)

    broken = tmp_path / "broken.wav"
    broken.write_bytes(b"not audio")
    with pytest.raises(AudioValidationError):
        validate_audio_file(broken)


@requires_ffmpeg
def test_volume_levels_returns_values(tmp_path: Path) -> None:
    path = write_wav(tmp_path / "level.wav", 0.5, amplitude=0.25)
    mean, peak = volume_levels(path)
    assert mean is not None and peak is not None
    assert peak >= mean


@requires_ffmpeg
def test_concat_voiceover_places_scene_audio_on_timeline(tmp_path: Path) -> None:
    first = write_wav(tmp_path / "a.wav", 0.5, frequency=440)
    second = write_wav(tmp_path / "b.wav", 0.4, frequency=660)
    output = tmp_path / "voiceover.m4a"

    total = concat_voiceover([(first, 1.0), (second, 0.8)], output, sample_rate=48000)

    assert total == pytest.approx(1.8)
    assert output.is_file()
    info = validate_audio_file(output, min_duration_seconds=1.2)
    assert info["duration_seconds"] == pytest.approx(1.8, abs=0.2)
    assert info["sample_rate"] == 48000
    assert info["channels"] == 2
    assert info["codec"] == "aac"

    with pytest.raises(AudioValidationError, match="tidak ada audio"):
        concat_voiceover([], tmp_path / "none.m4a")


def test_motion_expressions_and_transition_mapping() -> None:
    zoom_in, x_in, y_in = motion_expressions("zoom_in", frames=300, strength=1.0)
    assert "min(1+" in zoom_in and x_in == "iw/2-(iw/zoom/2)" and y_in == "ih/2-(ih/zoom/2)"
    zoom_out, _, _ = motion_expressions("zoom_out", frames=300)
    assert zoom_out.startswith("max(")
    assert motion_expressions("pan_left", frames=300)[1].startswith("(iw-iw/zoom)*(1-")
    assert motion_expressions("pan_right", frames=300)[1].startswith("(iw-iw/zoom)*(")
    parallax = motion_expressions("parallax", frames=300)
    assert parallax[0] == "1.18"
    assert "(ih-ih/zoom)*(1-(" in parallax[2]
    assert "(iw-iw/zoom)*(" in parallax[1]
    fallback = motion_expressions("unknown", frames=300)
    assert fallback == motion_expressions("ken_burns", frames=300)
    assert motion_expressions("zoom_in", frames=300, strength=0.1)[0] != zoom_in

    assert map_xfade_transition("slide", 0) == "slideright"
    assert map_xfade_transition("slide", 1) == "slideleft"
    assert map_xfade_transition("wipe", 1) == "wipeleft"
    assert map_xfade_transition("zoom", 0) == "zoomout"
    assert map_xfade_transition("zoom", 1) == "zoomin"
    assert map_xfade_transition("circle", 1) == "circleopen"
    assert map_xfade_transition("dissolve", 1) == "dissolve"
    assert map_xfade_transition("fade", 1) == "fade"
    assert map_xfade_transition(None, 1) == "fade"

    media = small_media_settings()
    assert transition_duration("cut", media) < transition_duration("fade", media)


def test_build_scene_filter_and_filter_graph_contain_expected_stages(tmp_path: Path) -> None:
    media = small_media_settings()
    scene = SceneRenderInput(
        scene_order=1,
        duration_seconds=2.0,
        start_seconds=0.0,
        visual_path=tmp_path / "scene-01.png",
        motion_preset="zoom_in",
        transition="fade",
    )
    filter_text = build_scene_filter(
        0,
        scene,
        frames=20,
        width=270,
        height=480,
        fps=10,
        motion_strength=1.0,
    )
    assert "scale=405:720:force_original_aspect_ratio=increase:in_range=full:out_range=tv" in (
        filter_text
    )
    assert "crop=405:720" in filter_text
    assert "zoompan=z='" in filter_text
    assert "s=270x480:fps=10" in filter_text
    assert "trim=end_frame=20" in filter_text
    assert filter_text.endswith("format=yuv420p[v0]")

    inputs = RenderInputs(
        scenes=[
            SceneRenderInput(1, 2.0, 0.0, tmp_path / "a.png", "zoom_in", "fade"),
            SceneRenderInput(2, 2.0, 2.0, tmp_path / "b.png", "pan_left", "slide"),
        ],
        voiceover_path=tmp_path / "voice.m4a",
        music_path=tmp_path / "music.mp3",
        ass_path=tmp_path / "subtitle.ass",
        output_path=tmp_path / "out.mp4",
        thumbnail_path=tmp_path / "thumb.jpg",
        duration_seconds=4.0,
        media_settings=media,
        subtitle_burn_in=True,
        fonts_dir="C:/fonts/with space",
    )
    graph = build_filter_graph(inputs)
    assert "[0:v]scale=405:720" in graph and "[1:v]scale=405:720" in graph
    assert "xfade=transition=slideleft:duration=0.3:offset=2" in graph
    assert "ass=filename=subtitle.ass:fontsdir=C\\:/fonts/with space" in graph
    assert "sidechaincompress=threshold=0.03:ratio=8" in graph
    assert "[vo]asplit=2[vo_sc][vo2]" in graph
    assert "[vo2][ducked]amix=inputs=2" in graph
    assert "alimiter=limit=0.95[aout]" in graph
    assert graph.endswith("[aout]")

    no_burn = RenderInputs(**{**inputs.__dict__, "subtitle_burn_in": False})
    assert "ass=filename" not in build_filter_graph(no_burn)

    args = build_render_arguments(inputs, ffmpeg="ffmpeg")
    assert args[:4] == ["ffmpeg", "-y", "-hide_banner", "-loglevel"]
    assert "-stream_loop" in args and "-filter_complex" in args
    assert args[args.index("-c:v") + 1] == "libx264"
    assert args[args.index("-profile:v") + 1] == "high"
    assert args[args.index("-level") + 1] == "4.2"
    assert args[args.index("-pix_fmt") + 1] == "yuv420p"
    assert args[args.index("-b:v") + 1] == "550k"
    assert args[args.index("-c:a") + 1] == "aac"
    assert args[args.index("-ar") + 1] == "48000"
    assert args[args.index("-movflags") + 1] == "+faststart"
    assert args[args.index("-color_range") + 1] == "tv"
    assert args[args.index("-colorspace") + 1] == "bt709"
    assert args[-3:-1] == ["-t", "4"]
    assert args[-1] == str(inputs.output_path)


@requires_ffmpeg
def test_video_composer_composes_scenes_audio_and_subtitles(tmp_path: Path) -> None:
    media = small_media_settings()
    scenes_dir = tmp_path / "scenes"
    scenes_dir.mkdir()
    first_image = scenes_dir / "a.png"
    second_image = scenes_dir / "b.png"
    first_image.write_bytes(png_bytes(180, 320, (210, 120, 80)))
    second_image.write_bytes(png_bytes(180, 320, (70, 110, 160)))
    voice = write_wav(tmp_path / "voice.wav", 2.0, amplitude=0.3)
    music = write_wav(tmp_path / "music.wav", 2.0, amplitude=0.08, frequency=220)
    cues = [SubtitleCue(start=0.1, end=0.9, lines=("Baris subtitle uji",))]
    scenes = [
        {
            "scene_order": 1,
            "start_seconds": 0.0,
            "duration_seconds": 1.0,
            "narration": "Narasi pertama.",
            "subtitle_text": "Narasi pertama.",
        },
        {
            "scene_order": 2,
            "start_seconds": 1.0,
            "duration_seconds": 1.0,
            "narration": "Narasi kedua.",
            "subtitle_text": "Narasi kedua.",
        },
    ]
    ass_path = tmp_path / "subtitle.ass"
    ass_path.write_text(
        render_ass(
            cues,
            subtitle=media.subtitle,
            branding=BrandingSettings(show_scene_titles=False, show_branding=False),
            scenes=scenes,
            video_width=270,
            video_height=480,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "final.mp4"
    thumbnail = tmp_path / "thumb.jpg"
    inputs = RenderInputs(
        scenes=[
            SceneRenderInput(1, 1.0, 0.0, first_image, "zoom_in", "fade"),
            SceneRenderInput(2, 1.0, 1.0, second_image, "pan_left", "fade"),
        ],
        voiceover_path=voice,
        music_path=music,
        ass_path=ass_path,
        output_path=output,
        thumbnail_path=thumbnail,
        duration_seconds=2.0,
        media_settings=media,
        subtitle_burn_in=True,
    )

    result = VideoComposer().compose(inputs)

    assert result.video_path == output and output.stat().st_size > 1000
    assert thumbnail.is_file() and thumbnail.stat().st_size > 500
    probe = probe_media(output)
    assert probe["width"] == 270 and probe["height"] == 480
    assert probe["has_audio"] is True
    assert probe["video_codec"] == "h264"
    assert probe["audio_codec"] == "aac"
    assert abs(float(probe["duration_seconds"]) - 2.0) < 0.35
    assert result.probe["width"] == 270
