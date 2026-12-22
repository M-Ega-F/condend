from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from condend_worker.media.probe import MediaToolError, probe_media

# Containers the PRD accepts for manual clips: MP4/MOV (isom family) and WebM.
ALLOWED_CONTAINERS = {"mp4", "mov", "m4v", "webm", "matroska"}
ALLOWED_VIDEO_CODECS = frozenset({"h264", "hevc", "vp9", "av1"})
ASPECT_RATIO = 9 / 16


class ManualClipError(Exception):
    """A manual clip failed validation; the message is shown to the operator."""


@dataclass(frozen=True)
class ManualClipSpec:
    max_size_bytes: int = 200 * 1024 * 1024
    min_width: int = 1080
    min_height: int = 1920
    aspect_tolerance: float = 0.05
    duration_tolerance: float = 0.15

    @classmethod
    def from_row(cls, row: Mapping[str, Any] | None) -> ManualClipSpec:
        value = row if isinstance(row, Mapping) else {}
        max_size_mb = _positive_float(value.get("max_size_mb"), 200.0)
        return cls(
            max_size_bytes=int(max_size_mb * 1024 * 1024),
            min_width=_positive_int(value.get("min_width"), 1080),
            min_height=_positive_int(value.get("min_height"), 1920),
            aspect_tolerance=_positive_float(value.get("aspect_tolerance"), 0.05),
            duration_tolerance=min(
                0.5, _positive_float(value.get("duration_tolerance"), 0.15)
            ),
        )


def _positive_float(value: Any, default: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def _positive_int(value: Any, default: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


@dataclass(frozen=True)
class ManualClipInfo:
    width: int
    height: int
    duration_seconds: float
    fps: float | None
    video_codec: str
    format_name: str
    size_bytes: int
    has_audio: bool

    def to_metadata(self) -> dict[str, Any]:
        return {
            "width": self.width,
            "height": self.height,
            "duration_seconds": round(self.duration_seconds, 3),
            "fps": round(self.fps, 3) if self.fps else None,
            "video_codec": self.video_codec,
            "format_name": self.format_name,
            "size_bytes": self.size_bytes,
            "has_audio": self.has_audio,
        }


def _container_name(format_name: str) -> str | None:
    for part in (format_name or "").lower().split(","):
        part = part.strip()
        if part in ALLOWED_CONTAINERS:
            return part
    return None


def validate_manual_clip(
    path: Path,
    *,
    scene_duration_seconds: float,
    spec: ManualClipSpec | None = None,
    scene_order: int | None = None,
) -> ManualClipInfo:
    """Validate integrity, container, codec, resolution, aspect, fps, and duration.

    Raises ManualClipError with an actionable Indonesian message on failure.
    """
    spec = spec or ManualClipSpec()
    path = Path(path)
    label = f"Scene {scene_order}" if scene_order is not None else "Klip"
    try:
        size_bytes = path.stat().st_size
    except OSError as exc:
        raise ManualClipError(f"{label}: file klip tidak dapat dibaca ({exc}).") from exc
    if size_bytes <= 0:
        raise ManualClipError(f"{label}: file klip kosong. Unggah ulang.")
    if size_bytes > spec.max_size_bytes:
        limit_mb = spec.max_size_bytes / (1024 * 1024)
        raise ManualClipError(
            f"{label}: ukuran {size_bytes / (1024 * 1024):.1f} MB melebihi batas "
            f"{limit_mb:.0f} MB. Kompres klip lalu unggah ulang."
        )

    try:
        probe = probe_media(path)
    except MediaToolError as exc:
        raise ManualClipError(
            f"{label}: file tidak dapat dibaca sebagai media ({exc}). "
            "Pastikan format MP4, MOV, atau WebM yang utuh."
        ) from exc

    if not probe.get("has_video"):
        raise ManualClipError(f"{label}: klip tidak memiliki stream video.")
    container = _container_name(str(probe.get("format_name") or ""))
    if container is None:
        raise ManualClipError(
            f"{label}: kontainer {probe.get('format_name') or 'tidak dikenal'} tidak didukung. "
            "Gunakan MP4, MOV, atau WebM."
        )

    width = int(probe.get("width") or 0)
    height = int(probe.get("height") or 0)
    if width <= 0 or height <= 0:
        raise ManualClipError(f"{label}: resolusi video tidak terbaca.")
    if width < spec.min_width or height < spec.min_height:
        raise ManualClipError(
            f"{label}: resolusi {width}x{height} di bawah minimum "
            f"{spec.min_width}x{spec.min_height} (9:16)."
        )
    aspect = width / height
    if abs(aspect - ASPECT_RATIO) > spec.aspect_tolerance:
        raise ManualClipError(
            f"{label}: rasio {width}x{height} bukan 9:16 vertikal. "
            "Ekspor ulang dalam orientasi portrait 9:16."
        )

    codec = str(probe.get("video_codec") or "").lower()
    if codec not in ALLOWED_VIDEO_CODECS:
        raise ManualClipError(
            f"{label}: codec video {codec or 'tidak dikenal'} tidak didukung. "
            "Gunakan H.264/H.265 (MP4/MOV) atau VP9/AV1 (WebM)."
        )

    fps = probe.get("fps")
    try:
        fps_value = float(fps) if fps is not None else None
    except (TypeError, ValueError):
        fps_value = None
    if fps_value is not None and (fps_value <= 0 or fps_value > 240):
        raise ManualClipError(f"{label}: fps {fps_value:.1f} tidak valid.")

    duration = probe.get("duration_seconds") or probe.get("video_duration_seconds")
    try:
        duration_value = float(duration)
    except (TypeError, ValueError):
        duration_value = 0.0
    if duration_value <= 0:
        raise ManualClipError(f"{label}: durasi klip tidak terbaca atau nol.")

    minimum = max(0.0, float(scene_duration_seconds)) * (1 - spec.duration_tolerance)
    if scene_duration_seconds > 0 and duration_value < minimum:
        raise ManualClipError(
            f"{label}: durasi klip {duration_value:.2f} detik terlalu pendek untuk scene "
            f"{float(scene_duration_seconds):.2f} detik (minimal {minimum:.2f} detik, "
            f"toleransi {spec.duration_tolerance:.0%}). Buat klip lebih panjang lalu unggah ulang."
        )

    return ManualClipInfo(
        width=width,
        height=height,
        duration_seconds=duration_value,
        fps=fps_value,
        video_codec=codec,
        format_name=str(probe.get("format_name") or ""),
        size_bytes=size_bytes,
        has_audio=bool(probe.get("has_audio")),
    )


__all__ = [
    "ALLOWED_VIDEO_CODECS",
    "ManualClipError",
    "ManualClipInfo",
    "ManualClipSpec",
    "validate_manual_clip",
]
