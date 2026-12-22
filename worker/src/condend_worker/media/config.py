from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


def _dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    if value is None:
        return default
    return bool(value)


def _int(value: Any, default: int, *, minimum: int | None = None) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    if minimum is not None and parsed < minimum:
        parsed = minimum
    return parsed


def _float(value: Any, default: float, *, minimum: float | None = None) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        parsed = default
    if minimum is not None and parsed < minimum:
        parsed = minimum
    return parsed


def _str(value: Any, default: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return default


@dataclass(frozen=True)
class VideoSpec:
    width: int = 1080
    height: int = 1920
    fps: int = 30
    duration_min_seconds: float = 45.0
    duration_max_seconds: float = 90.0
    target_bitrate_kbps_min: int = 3500
    target_bitrate_kbps_max: int = 4500
    max_file_size_mb: float = 50.0
    video_codec: str = "libx264"
    audio_codec: str = "aac"
    audio_bitrate_kbps: int = 128
    audio_sample_rate_hz: int = 48000
    scenes_min: int = 3
    scenes_max: int = 6

    @property
    def target_bitrate_kbps(self) -> int:
        return (self.target_bitrate_kbps_min + self.target_bitrate_kbps_max) // 2


@dataclass(frozen=True)
class TtsSettings:
    provider: str = "edge_tts"
    fallback: str = "piper"
    voice: str = "id-ID-GadisNeural"
    language: str = "id"
    rate: str = "+0%"
    timeout_seconds: float = 60.0
    piper_voice: str | None = None


@dataclass(frozen=True)
class SubtitleSettings:
    font: str = "Arial"
    font_size: int = 54
    primary_color: str = "#fdf8ee"
    outline_color: str = "#16130f"
    outline: float = 4.0
    shadow: float = 0.0
    margin_h: int = 96
    margin_v: int = 300
    max_chars_per_line: int = 34
    max_lines: int = 2
    max_cue_seconds: float = 4.0
    burn_in: bool = True


@dataclass(frozen=True)
class BrandingSettings:
    name: str = "Condend"
    tagline: str = "Meja produksi video dari RSS"
    show_scene_titles: bool = True
    show_branding: bool = True
    title_duration_seconds: float = 2.5


@dataclass(frozen=True)
class MusicSettings:
    provider: str = "pixabay"
    tracks: list[dict[str, Any]] = field(default_factory=list)
    volume_db: float = -22.0
    ducking_threshold: float = 0.03
    ducking_ratio: float = 8.0
    ducking_attack_ms: int = 20
    ducking_release_ms: int = 350
    fallback: str = "generated"


@dataclass(frozen=True)
class MotionSettings:
    fps: int = 30
    transition_seconds: float = 0.4
    motion_strength: float = 1.0


DEFAULT_IMAGE_STYLE = (
    "Editorial news illustration, cinematic realistic lighting, warm muted palette, "
    "rich texture, vertical 9:16 composition, clear focal subject"
)
DEFAULT_IMAGE_NEGATIVE = (
    "text, letters, typography, caption, watermark, logo, signature, user interface, "
    "blurry, deformed, duplicate"
)


@dataclass(frozen=True)
class MediaSettings:
    image_provider: str = "workers_ai"
    image_model: str = "flux-1-schnell"
    image_fallback: str = "ai_horde"
    image_steps: int = 4
    image_style: str = DEFAULT_IMAGE_STYLE
    image_negative_suffix: str = DEFAULT_IMAGE_NEGATIVE
    video: VideoSpec = field(default_factory=VideoSpec)
    tts: TtsSettings = field(default_factory=TtsSettings)
    subtitle: SubtitleSettings = field(default_factory=SubtitleSettings)
    branding: BrandingSettings = field(default_factory=BrandingSettings)
    music: MusicSettings = field(default_factory=MusicSettings)
    motion: MotionSettings = field(default_factory=MotionSettings)
    daily_image_limit: int = 60
    daily_tts_character_limit: int = 60_000
    retention_days: int = 3

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> MediaSettings:
        ai = _dict(row.get("ai"))
        video = _dict(row.get("video"))
        tts = _dict(row.get("tts"))
        subtitle = _dict(row.get("subtitle"))
        branding = _dict(row.get("branding"))
        music = _dict(row.get("music"))
        motion = _dict(row.get("motion"))
        style = _dict(row.get("image_style"))
        quotas = _dict(row.get("quota_limits"))
        workers_ai = _dict(quotas.get("workers_ai"))
        tts_quota = _dict(quotas.get("tts"))

        tracks = [
            dict(track)
            for track in (music.get("tracks") or [])
            if isinstance(track, Mapping) and track.get("url")
        ]

        return cls(
            image_provider=(
                "none" if _str(ai.get("image_provider"), "workers_ai") == "none" else "workers_ai"
            ),
            image_model="flux-1-schnell",
            image_fallback="ai_horde",
            image_steps=_int(ai.get("image_steps"), 4, minimum=1),
            image_style=_str(style.get("style"), DEFAULT_IMAGE_STYLE),
            image_negative_suffix=_str(style.get("negative_suffix"), DEFAULT_IMAGE_NEGATIVE),
            video=VideoSpec(
                width=_int(video.get("width"), 1080, minimum=16),
                height=_int(video.get("height"), 1920, minimum=16),
                fps=_int(video.get("fps"), 30, minimum=1),
                duration_min_seconds=_float(video.get("duration_min_seconds"), 45.0, minimum=1),
                duration_max_seconds=_float(video.get("duration_max_seconds"), 90.0, minimum=1),
                target_bitrate_kbps_min=_int(
                    video.get("target_bitrate_kbps_min"), 3500, minimum=100
                ),
                target_bitrate_kbps_max=_int(
                    video.get("target_bitrate_kbps_max"), 4500, minimum=100
                ),
                max_file_size_mb=_float(video.get("max_file_size_mb"), 50.0, minimum=1),
                video_codec=_str(video.get("video_codec"), "libx264"),
                audio_codec=_str(video.get("audio_codec"), "aac"),
                audio_bitrate_kbps=_int(video.get("audio_bitrate_kbps"), 128, minimum=32),
                audio_sample_rate_hz=_int(video.get("audio_sample_rate_hz"), 48000, minimum=8000),
                scenes_min=_int(video.get("scenes_min"), 3, minimum=1),
                scenes_max=_int(video.get("scenes_max"), 6, minimum=1),
            ),
            tts=TtsSettings(
                provider=_str(tts.get("provider") or ai.get("tts_provider"), "edge_tts"),
                fallback=_str(tts.get("fallback") or ai.get("tts_fallback"), "piper"),
                voice=_str(tts.get("voice"), "id-ID-GadisNeural"),
                language=_str(tts.get("language"), "id"),
                rate=_str(tts.get("rate"), "+0%"),
                timeout_seconds=_float(tts.get("timeout_seconds"), 60.0, minimum=5),
                piper_voice=_str(tts.get("piper_voice"), "") or None,
            ),
            subtitle=SubtitleSettings(
                font=_str(subtitle.get("font"), "Arial"),
                font_size=_int(subtitle.get("font_size"), 54, minimum=12),
                primary_color=_str(subtitle.get("primary_color"), "#fdf8ee"),
                outline_color=_str(subtitle.get("outline_color"), "#16130f"),
                outline=_float(subtitle.get("outline"), 4.0, minimum=0),
                shadow=_float(subtitle.get("shadow"), 0.0, minimum=0),
                margin_h=_int(subtitle.get("margin_h"), 96, minimum=0),
                margin_v=_int(subtitle.get("margin_v"), 300, minimum=0),
                max_chars_per_line=_int(subtitle.get("max_chars_per_line"), 34, minimum=10),
                max_lines=_int(subtitle.get("max_lines"), 2, minimum=1),
                max_cue_seconds=_float(subtitle.get("max_cue_seconds"), 4.0, minimum=0.5),
                burn_in=_bool(subtitle.get("burn_in"), True),
            ),
            branding=BrandingSettings(
                name=_str(branding.get("name"), "Condend"),
                tagline=_str(branding.get("tagline"), "Meja produksi video dari RSS"),
                show_scene_titles=_bool(branding.get("show_scene_titles"), True),
                show_branding=_bool(branding.get("show_branding"), True),
                title_duration_seconds=_float(
                    branding.get("title_duration_seconds"), 2.5, minimum=0.5
                ),
            ),
            music=MusicSettings(
                provider=_str(music.get("provider"), "pixabay"),
                tracks=[dict(track) for track in tracks],
                volume_db=_float(music.get("volume_db"), -22.0),
                ducking_threshold=_float(music.get("ducking_threshold"), 0.03, minimum=0.001),
                ducking_ratio=_float(music.get("ducking_ratio"), 8.0, minimum=1),
                ducking_attack_ms=_int(music.get("ducking_attack_ms"), 20, minimum=1),
                ducking_release_ms=_int(music.get("ducking_release_ms"), 350, minimum=10),
                fallback=_str(music.get("fallback"), "generated"),
            ),
            motion=MotionSettings(
                fps=_int(motion.get("fps"), _int(video.get("fps"), 30, minimum=1), minimum=1),
                transition_seconds=_float(motion.get("transition_seconds"), 0.4, minimum=0.05),
                motion_strength=_float(motion.get("motion_strength"), 1.0, minimum=0.1),
            ),
            daily_image_limit=_int(workers_ai.get("daily_image_limit"), 60, minimum=1),
            daily_tts_character_limit=_int(
                tts_quota.get("daily_character_limit"), 60_000, minimum=1
            ),
            retention_days=_int(row.get("retention_days"), 3, minimum=1),
        )
