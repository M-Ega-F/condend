from __future__ import annotations

import hashlib
import json
import logging
import shutil
import subprocess
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class MediaToolError(Exception):
    """Raised when ffmpeg/ffprobe is missing or fails."""


def require_tool(binary: str) -> str:
    path = shutil.which(binary)
    if not path:
        raise MediaToolError(
            f"{binary} tidak ditemukan di PATH. "
            "Pasang ffmpeg (termasuk ffprobe) di worker/render job."
        )
    return path


def run_tool(
    args: list[str],
    *,
    timeout: float = 120.0,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(
            args,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise MediaToolError(f"gagal menjalankan {args[0]}: {exc}") from exc
    if result.returncode != 0:
        stderr = (result.stderr or result.stdout or "").strip()
        if len(stderr) > 1200:
            stderr = stderr[-1200:]
        raise MediaToolError(f"{args[0]} gagal (kode {result.returncode}): {stderr}")
    return result


def ffprobe_json(path: Path, *, timeout: float = 60.0) -> dict[str, Any]:
    ffprobe = require_tool("ffprobe")
    result = run_tool(
        [
            ffprobe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        timeout=timeout,
    )
    try:
        return json.loads(result.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise MediaToolError(f"ffprobe mengembalikan JSON tidak valid: {exc}") from exc


def parse_frame_rate(value: Any) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str) or not value or value in {"0/0", "N/A"}:
        return None
    if "/" in value:
        numerator, _, denominator = value.partition("/")
        try:
            num = float(numerator)
            den = float(denominator)
        except ValueError:
            return None
        if den == 0:
            return None
        return num / den
    try:
        return float(value)
    except ValueError:
        return None


def _to_float(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed


def _to_int(value: Any) -> int | None:
    try:
        parsed = int(float(value))
    except (TypeError, ValueError):
        return None
    return parsed


def summarize_probe(data: dict[str, Any], *, size_bytes: int | None = None) -> dict[str, Any]:
    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)

    summary: dict[str, Any] = {
        "format_name": fmt.get("format_name"),
        "duration_seconds": _to_float(fmt.get("duration")),
        "size_bytes": _to_int(fmt.get("size")) or size_bytes,
        "bit_rate": _to_int(fmt.get("bit_rate")),
        "has_video": video is not None,
        "has_audio": audio is not None,
    }
    if video is not None:
        summary.update(
            {
                "video_codec": video.get("codec_name"),
                "video_profile": video.get("profile"),
                "width": _to_int(video.get("width")),
                "height": _to_int(video.get("height")),
                "pix_fmt": video.get("pix_fmt"),
                "fps": parse_frame_rate(video.get("avg_frame_rate"))
                or parse_frame_rate(video.get("r_frame_rate")),
                "video_duration_seconds": _to_float(video.get("duration")),
                "video_bit_rate": _to_int(video.get("bit_rate")),
            }
        )
        if summary["duration_seconds"] is None:
            summary["duration_seconds"] = summary["video_duration_seconds"]
    if audio is not None:
        summary.update(
            {
                "audio_codec": audio.get("codec_name"),
                "audio_sample_rate": _to_int(audio.get("sample_rate")),
                "audio_channels": _to_int(audio.get("channels")),
                "audio_bit_rate": _to_int(audio.get("bit_rate")),
                "audio_duration_seconds": _to_float(audio.get("duration")),
            }
        )
    return summary


def probe_media(path: Path, *, timeout: float = 60.0) -> dict[str, Any]:
    size = Path(path).stat().st_size if Path(path).is_file() else None
    data = ffprobe_json(path, timeout=timeout)
    summary = summarize_probe(data, size_bytes=size)
    summary["stream_count"] = len(data.get("streams") or [])
    return summary


def media_duration(path: Path, *, timeout: float = 60.0) -> float:
    summary = probe_media(path, timeout=timeout)
    duration = summary.get("duration_seconds")
    if duration is None or duration <= 0:
        raise MediaToolError(f"durasi media tidak valid untuk {Path(path).name}")
    return float(duration)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
