from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from condend_worker.config import Settings
from condend_worker.media.config import MediaSettings
from condend_worker.media.probe import MediaToolError, probe_media, require_tool, run_tool

logger = logging.getLogger(__name__)

ALLOWED_MOTION_PRESETS = {
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "ken_burns",
    "parallax",
}


@dataclass
class SceneRenderInput:
    scene_order: int
    duration_seconds: float
    start_seconds: float
    visual_path: Path
    motion_preset: str = "ken_burns"
    transition: str = "fade"
    visual_type: str = "ai_image"
    subtitle_text: str | None = None
    narration: str | None = None
    is_video: bool = False
    source_duration_seconds: float | None = None


@dataclass
class RenderInputs:
    scenes: list[SceneRenderInput]
    voiceover_path: Path
    music_path: Path
    ass_path: Path
    output_path: Path
    thumbnail_path: Path
    duration_seconds: float
    media_settings: MediaSettings
    subtitle_burn_in: bool = True
    fonts_dir: str | None = None


@dataclass
class RenderOutput:
    video_path: Path
    thumbnail_path: Path
    probe: dict[str, Any] = field(default_factory=dict)


def _num(value: float) -> str:
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return text or "0"


def _escape_filter_value(value: str) -> str:
    cleaned = value.replace("\\", "/")
    cleaned = cleaned.replace(":", "\\:")
    return cleaned.replace("'", "\\'")


def map_xfade_transition(raw: str | None, position: int) -> str:
    value = (raw or "fade").strip().lower()
    if "slide" in value or "geser" in value:
        return "slideleft" if position % 2 else "slideright"
    if "wipe" in value:
        return "wipeleft"
    if "zoom" in value:
        return "zoomin" if position % 2 else "zoomout"
    if "circle" in value or "radial" in value:
        return "circleopen"
    if "dissolve" in value:
        return "dissolve"
    return "fade"


def transition_duration(raw: str | None, media_settings: MediaSettings) -> float:
    value = (raw or "fade").strip().lower()
    configured = max(0.05, media_settings.motion.transition_seconds)
    if value == "cut":
        return min(0.12, configured)
    return configured


def motion_expressions(
    preset: str,
    *,
    frames: int,
    strength: float = 1.0,
) -> tuple[str, str, str]:
    safe_frames = max(1, frames - 1)
    progress = f"(on/{safe_frames})"
    amount = 0.16 * max(0.2, strength)
    zoom_max = 1.0 + amount
    if preset == "zoom_in":
        zoom = f"min(1+{_num(amount)}*{progress},{_num(zoom_max)})"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif preset == "zoom_out":
        zoom = f"max({_num(zoom_max)}-{_num(amount)}*{progress},1)"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif preset == "pan_left":
        zoom = _num(1.14)
        x = f"(iw-iw/zoom)*(1-{progress})"
        y = "(ih-ih/zoom)/2"
    elif preset == "pan_right":
        zoom = _num(1.14)
        x = f"(iw-iw/zoom)*{progress}"
        y = "(ih-ih/zoom)/2"
    elif preset == "parallax":
        zoom = _num(1.18)
        x = f"(iw-iw/zoom)*{progress}"
        y = f"(ih-ih/zoom)*(1-{progress})"
    else:  # ken_burns and unknown presets
        zoom = f"min(1+{_num(amount)}*{progress},{_num(zoom_max)})"
        x = f"(iw-iw/zoom)*0.25*{progress}"
        y = f"(ih-ih/zoom)*0.25*(1-{progress})"
    return zoom, x, y


def build_video_scene_filter(
    index: int,
    scene: SceneRenderInput,
    *,
    frames: int,
    width: int,
    height: int,
    fps: int,
) -> str:
    """Normalize a manual clip: fill 9:16, exact fps, trim, slow/freeze short clips."""
    target_duration = frames / fps
    source_duration = max(0.1, float(scene.source_duration_seconds or target_duration))
    # Never speed a clip up: trim handles longer sources. Short sources are
    # stretched by at most 15 percent (slow motion), the rest is a freeze frame.
    stretch = min(1.15, max(1.0, target_duration / source_duration))
    remaining = max(0.0, target_duration - source_duration * stretch)
    parts = [
        f"[{index}:v]scale={width}:{height}:force_original_aspect_ratio=increase",
        f"crop={width}:{height}",
        "setsar=1",
        f"fps={fps}",
        f"setpts=(PTS-STARTPTS)*{_num(stretch)}",
        f"trim=end_frame={frames}",
    ]
    if remaining > 0.01:
        parts.append(f"tpad=stop_mode=clone:stop_duration={_num(remaining + 1)}")
        parts.append(f"trim=end_frame={frames}")
    parts.extend(["setpts=PTS-STARTPTS", "format=yuv420p"])
    return ",".join(parts) + f"[v{index}]"


def build_scene_filter(
    index: int,
    scene: SceneRenderInput,
    *,
    frames: int,
    width: int,
    height: int,
    fps: int,
    motion_strength: float,
) -> str:
    if scene.is_video:
        return build_video_scene_filter(
            index, scene, frames=frames, width=width, height=height, fps=fps
        )
    preset = scene.motion_preset if scene.motion_preset in ALLOWED_MOTION_PRESETS else "ken_burns"
    zoom, x_expr, y_expr = motion_expressions(preset, frames=frames, strength=motion_strength)
    canvas_w = int(width * 1.5)
    canvas_h = int(height * 1.5)
    return (
        f"[{index}:v]scale={canvas_w}:{canvas_h}:force_original_aspect_ratio=increase"
        f":in_range=full:out_range=tv,"
        f"crop={canvas_w}:{canvas_h},"
        f"zoompan=z='{zoom}':x='{x_expr}':y='{y_expr}':d={frames}:"
        f"s={width}x{height}:fps={fps},"
        f"trim=end_frame={frames},setpts=PTS-STARTPTS,settb=AVTB,format=yuv420p[v{index}]"
    )


def build_filter_graph(inputs: RenderInputs) -> str:
    if not inputs.scenes:
        raise MediaToolError("tidak ada scene untuk dirender")
    media = inputs.media_settings
    width, height, fps = media.video.width, media.video.height, media.video.fps
    total_duration = inputs.duration_seconds
    filters: list[str] = []

    clip_durations: list[float] = []
    for index, scene in enumerate(inputs.scenes):
        next_transition = (
            inputs.scenes[index + 1].transition if index + 1 < len(inputs.scenes) else None
        )
        extra = (
            transition_duration(next_transition, media) if index + 1 < len(inputs.scenes) else 0.0
        )
        clip_durations.append(max(0.1, scene.duration_seconds + extra))

    for index, scene in enumerate(inputs.scenes):
        frames = max(1, round(clip_durations[index] * fps))
        filters.append(
            build_scene_filter(
                index,
                scene,
                frames=frames,
                width=width,
                height=height,
                fps=fps,
                motion_strength=media.motion.motion_strength,
            )
        )

    current_label = "[v0]"
    cumulative = 0.0
    for index in range(1, len(inputs.scenes)):
        cumulative += float(inputs.scenes[index - 1].duration_seconds)
        transition = map_xfade_transition(inputs.scenes[index].transition, index)
        duration = transition_duration(inputs.scenes[index].transition, media)
        offset = max(0.0, cumulative)
        output_label = f"[vx{index}]"
        filters.append(
            f"{current_label}[v{index}]xfade=transition={transition}:"
            f"duration={_num(duration)}:offset={_num(offset)}{output_label}"
        )
        current_label = output_label

    if inputs.subtitle_burn_in:
        ass_value = "subtitle.ass"
        if inputs.fonts_dir:
            ass_value += f":fontsdir={_escape_filter_value(inputs.fonts_dir)}"
        filters.append(f"{current_label}ass=filename={ass_value},fps={fps}[vout]")
    else:
        filters.append(f"{current_label}fps={fps},format=yuv420p[vout]")

    voice_index = len(inputs.scenes)
    music_index = len(inputs.scenes) + 1
    music = media.music
    volume_linear = max(0.0001, min(1.0, 10 ** (music.volume_db / 20)))
    fade_start = max(0.0, total_duration - 1.5)
    audio_filters = (
        f"[{voice_index}:a]aresample={media.video.audio_sample_rate_hz},"
        f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"apad=whole_dur={_num(total_duration)},atrim=0:{_num(total_duration)},"
        f"asetpts=PTS-STARTPTS[vo];"
        "[vo]asplit=2[vo_sc][vo2];"
        f"[{music_index}:a]aresample={media.video.audio_sample_rate_hz},"
        f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"volume={_num(volume_linear)},atrim=0:{_num(total_duration)},"
        f"asetpts=PTS-STARTPTS[bgm];"
        "[bgm][vo_sc]sidechaincompress="
        f"threshold={_num(music.ducking_threshold)}:"
        f"ratio={_num(music.ducking_ratio)}:attack={music.ducking_attack_ms}:"
        f"release={music.ducking_release_ms}[ducked];"
        f"[vo2][ducked]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
        f"atrim=0:{_num(total_duration)},afade=t=out:st={_num(fade_start)}:d=1.5,"
        f"alimiter=limit=0.95[aout]"
    )
    filters.append(audio_filters)
    return ";".join(filters)


def build_render_arguments(inputs: RenderInputs, ffmpeg: str = "ffmpeg") -> list[str]:
    media = inputs.media_settings
    total_duration = inputs.duration_seconds
    bitrate = max(
        media.video.target_bitrate_kbps_min,
        min(media.video.target_bitrate_kbps_max, media.video.target_bitrate_kbps),
    )
    args: list[str] = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    for scene in inputs.scenes:
        args.extend(["-i", str(scene.visual_path)])
    args.extend(["-i", str(inputs.voiceover_path)])
    args.extend(["-stream_loop", "-1", "-i", str(inputs.music_path)])
    args.extend(["-filter_complex", build_filter_graph(inputs)])
    args.extend(
        [
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-c:v",
            media.video.video_codec,
            "-preset",
            "veryfast",
            "-profile:v",
            "high",
            "-level",
            "4.2",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(media.video.fps),
            "-b:v",
            f"{bitrate}k",
            "-minrate",
            f"{bitrate}k",
            "-maxrate",
            f"{bitrate}k",
            "-bufsize",
            f"{bitrate * 2}k",
            "-x264-params",
            "nal-hrd=cbr:force-cfr=1",
            "-c:a",
            media.video.audio_codec,
            "-b:a",
            f"{media.video.audio_bitrate_kbps}k",
            "-ar",
            str(media.video.audio_sample_rate_hz),
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            "-color_range",
            "tv",
            "-colorspace",
            "bt709",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-t",
            _num(total_duration),
            str(inputs.output_path),
        ]
    )
    return args


def build_thumbnail_arguments(inputs: RenderInputs, ffmpeg: str = "ffmpeg") -> list[str]:
    timestamp = min(1.0, max(0.0, inputs.duration_seconds / 2))
    return [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        _num(timestamp),
        "-i",
        str(inputs.output_path),
        "-frames:v",
        "1",
        "-vf",
        "scale=540:960",
        "-q:v",
        "3",
        str(inputs.thumbnail_path),
    ]


class VideoComposer:
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings

    def compose(self, inputs: RenderInputs) -> RenderOutput:
        ffmpeg = require_tool("ffmpeg")
        timeout = (
            float(self._settings.render_timeout_seconds) if self._settings is not None else 1200.0
        )
        inputs.output_path.parent.mkdir(parents=True, exist_ok=True)
        inputs.thumbnail_path.parent.mkdir(parents=True, exist_ok=True)
        command = build_render_arguments(inputs, ffmpeg)
        logger.info(
            "rendering final video with ffmpeg",
            extra={
                "scene_count": len(inputs.scenes),
                "duration_seconds": inputs.duration_seconds,
                "output": str(inputs.output_path),
            },
        )
        run_tool(command, timeout=timeout, cwd=inputs.ass_path.parent)
        if not inputs.output_path.is_file() or inputs.output_path.stat().st_size == 0:
            raise MediaToolError("ffmpeg selesai tetapi file video tidak dihasilkan")
        run_tool(
            build_thumbnail_arguments(inputs, ffmpeg),
            timeout=120.0,
            cwd=inputs.ass_path.parent,
        )
        if not inputs.thumbnail_path.is_file() or inputs.thumbnail_path.stat().st_size == 0:
            raise MediaToolError("thumbnail gagal dibuat")
        probe = probe_media(inputs.output_path)
        return RenderOutput(
            video_path=inputs.output_path,
            thumbnail_path=inputs.thumbnail_path,
            probe=probe,
        )
