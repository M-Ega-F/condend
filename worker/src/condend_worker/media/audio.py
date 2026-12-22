from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from condend_worker.media.probe import MediaToolError, probe_media, require_tool, run_tool


class AudioValidationError(Exception):
    """Raised when synthesized or assembled audio is unusable."""


def volume_levels(path: Path, *, timeout: float = 120.0) -> tuple[float | None, float | None]:
    ffmpeg = require_tool("ffmpeg")
    try:
        result = run_tool(
            [
                ffmpeg,
                "-hide_banner",
                "-i",
                str(path),
                "-vn",
                "-af",
                "volumedetect",
                "-f",
                "null",
                "-",
            ],
            timeout=timeout,
        )
    except MediaToolError:
        return None, None
    stderr = result.stderr or ""
    mean_match = re.search(r"mean_volume:\s*(-?[0-9.]+)\s*dB", stderr)
    max_match = re.search(r"max_volume:\s*(-?[0-9.]+)\s*dB", stderr)
    mean = float(mean_match.group(1)) if mean_match else None
    peak = float(max_match.group(1)) if max_match else None
    return mean, peak


def validate_audio_file(
    path: Path,
    *,
    min_duration_seconds: float = 0.2,
    min_mean_volume_db: float = -45.0,
    min_peak_volume_db: float = -35.0,
) -> dict[str, Any]:
    path = Path(path)
    if not path.is_file() or path.stat().st_size == 0:
        raise AudioValidationError("file audio kosong atau tidak ditemukan")
    try:
        probe = probe_media(path)
    except MediaToolError as exc:
        raise AudioValidationError(f"ffprobe gagal membaca audio: {exc}") from exc
    if not probe.get("has_audio"):
        raise AudioValidationError("stream audio tidak ditemukan")
    duration = probe.get("duration_seconds")
    if duration is None or float(duration) < min_duration_seconds:
        raise AudioValidationError(
            f"durasi audio terlalu pendek ({duration if duration is not None else '?'}s)"
        )
    mean_volume, peak_volume = volume_levels(path)
    if mean_volume is None or peak_volume is None:
        raise AudioValidationError("level audio tidak dapat diukur")
    if mean_volume <= min_mean_volume_db:
        raise AudioValidationError(f"audio terlalu senyap (mean {mean_volume:.1f} dB)")
    if peak_volume <= min_peak_volume_db:
        raise AudioValidationError(f"peak audio terlalu rendah ({peak_volume:.1f} dB)")
    return {
        "probe": probe,
        "duration_seconds": float(duration),
        "mean_volume_db": mean_volume,
        "peak_volume_db": peak_volume,
        "sample_rate": probe.get("audio_sample_rate"),
        "channels": probe.get("audio_channels"),
        "codec": probe.get("audio_codec"),
    }


def concat_voiceover(
    scene_audio: Sequence[tuple[Path, float]],
    output_path: Path,
    *,
    sample_rate: int = 48000,
    bitrate_kbps: int = 128,
    timeout: float = 300.0,
) -> float:
    """Place each scene narration at its scene start and pad to scene duration."""
    if not scene_audio:
        raise AudioValidationError("tidak ada audio narasi untuk digabung")
    ffmpeg = require_tool("ffmpeg")
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    args: list[str] = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    for audio_path, _ in scene_audio:
        args.extend(["-i", str(audio_path)])
    filters: list[str] = []
    labels: list[str] = []
    total_duration = 0.0
    for index, (_, duration) in enumerate(scene_audio):
        scene_duration = max(0.1, float(duration))
        total_duration += scene_duration
        filters.append(
            f"[{index}:a]aresample={sample_rate},"
            f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"apad=whole_dur={scene_duration:.3f},"
            f"atrim=0:{scene_duration:.3f},"
            f"asetpts=PTS-STARTPTS[a{index}]"
        )
        labels.append(f"[a{index}]")
    filters.append(f"{''.join(labels)}concat=n={len(scene_audio)}:v=0:a=1[out]")
    args.extend(
        [
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[out]",
            "-c:a",
            "aac",
            "-b:a",
            f"{bitrate_kbps}k",
            "-ar",
            str(sample_rate),
            "-ac",
            "2",
            "-t",
            f"{total_duration:.3f}",
            str(output_path),
        ]
    )
    try:
        run_tool(args, timeout=timeout)
    except MediaToolError as exc:
        raise AudioValidationError(f"gagal menggabungkan voiceover: {exc}") from exc
    info = validate_audio_file(
        output_path,
        min_duration_seconds=max(1.0, total_duration - 0.5),
    )
    if abs(info["duration_seconds"] - total_duration) > 0.35:
        raise AudioValidationError(
            f"durasi voiceover {info['duration_seconds']:.2f}s tidak sesuai timeline "
            f"{total_duration:.2f}s"
        )
    return total_duration
