from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from condend_worker.media.config import MediaSettings
from condend_worker.media.probe import (
    MediaToolError,
    probe_media,
    require_tool,
    run_tool,
)
from condend_worker.media.subtitles import SubtitleCue, validate_subtitles

STOPWORDS = {
    "yang",
    "untuk",
    "dengan",
    "dalam",
    "akan",
    "dari",
    "pada",
    "tidak",
    "bisa",
    "dapat",
    "juga",
    "atau",
    "sebagai",
    "oleh",
    "karena",
    "lebih",
    "sudah",
    "telah",
    "masih",
    "agar",
    "supaya",
    "mereka",
    "kita",
    "kami",
    "saat",
    "ketika",
    "setelah",
    "sebelum",
    "kepada",
    "bagi",
    "para",
    "adalah",
    "ialah",
    "merupakan",
    "memiliki",
    "mempunyai",
    "menjadi",
    "dilakukan",
    "melalui",
    "secara",
    "tersebut",
    "ini",
    "itu",
    "serta",
    "namun",
    "tetapi",
    "bahwa",
    "sehingga",
    "maka",
    "jika",
    "bila",
    "apabila",
    "antara",
    "tentang",
    "seperti",
    "hanya",
    "sangat",
    "paling",
    "semua",
    "seluruh",
    "setiap",
    "beberapa",
    "banyak",
    "sedikit",
    "baru",
    "lama",
    "besar",
    "kecil",
    "tinggi",
    "rendah",
    "baik",
    "buruk",
    "satu",
    "dua",
    "tiga",
    "empat",
    "lima",
    "enam",
    "tujuh",
    "delapan",
    "sembilan",
    "sepuluh",
    "orang",
    "tahun",
    "hari",
    "kali",
    "waktu",
    "tempat",
    "cara",
    "hal",
    "lain",
    "lainnya",
    "sama",
    "sesuai",
    "terhadap",
    "adanya",
    "sebuah",
    "seorang",
    "anda",
    "kamu",
    "ia",
    "dia",
}

TOKEN_PATTERN = re.compile(r"[A-Za-zÀ-ÿ]+")
NUMBER_PATTERN = re.compile(r"\d+(?:[.,]\d+)*")


@dataclass
class QCCheck:
    id: str
    label: str
    passed: bool
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "passed": self.passed,
            "detail": self.detail,
        }


@dataclass
class QCResult:
    passed: bool
    checks: list[QCCheck]
    probe: dict[str, Any] = field(default_factory=dict)
    timeline_duration_seconds: float | None = None
    scene_count: int = 0
    cue_count: int = 0

    @property
    def failed_checks(self) -> list[QCCheck]:
        return [check for check in self.checks if not check.passed]

    @property
    def error_message(self) -> str:
        if self.passed:
            return ""
        parts = [f"[{check.id}] {check.detail}" for check in self.failed_checks]
        message = "QC gagal: " + "; ".join(parts)
        return message[:4000]

    def to_details(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "summary": (
                f"{len(self.checks)}/{len(self.checks)} pemeriksaan lulus"
                if self.passed
                else f"{len(self.failed_checks)} dari {len(self.checks)} pemeriksaan gagal"
            ),
            "checked_at": datetime.now(UTC).isoformat(),
            "checks": [check.to_dict() for check in self.checks],
            "failed_checks": [check.id for check in self.failed_checks],
            "probe": self.probe,
            "timeline_duration_seconds": self.timeline_duration_seconds,
            "scene_count": self.scene_count,
            "cue_count": self.cue_count,
        }


@dataclass
class QCInputs:
    video_path: Path
    thumbnail_path: Path
    ass_path: Path
    srt_text: str
    voiceover_path: Path
    scenes: Sequence[Mapping[str, Any]]
    cues: Sequence[SubtitleCue]
    media_settings: MediaSettings
    script_text: str
    article_text: str
    voiceover_metadata: Mapping[str, Any] = field(default_factory=dict)
    visual_asset_keys: Sequence[str] = field(default_factory=tuple)
    timeline_duration_seconds: float = 0.0


def is_faststart_mp4(path: Path, *, max_scan_bytes: int = 4 * 1024 * 1024) -> bool:
    """Return True when the moov atom precedes mdat (faststart layout)."""
    try:
        with Path(path).open("rb") as handle:
            scanned = 0
            while scanned < max_scan_bytes:
                header = handle.read(8)
                if len(header) < 8:
                    return False
                size = int.from_bytes(header[0:4], "big")
                kind = header[4:8]
                header_size = 8
                if size == 1:
                    extended = handle.read(8)
                    if len(extended) < 8:
                        return False
                    size = int.from_bytes(extended, "big")
                    header_size = 16
                elif size == 0:
                    size = max_scan_bytes
                if kind == b"moov":
                    return True
                if kind == b"mdat":
                    return False
                if size < header_size:
                    return False
                handle.seek(size - header_size, 1)
                scanned += size
    except OSError:
        return False
    return False


def _run_ffmpeg_probe(ffmpeg: str, args: list[str], *, timeout: float = 180.0) -> tuple[bool, str]:
    try:
        result = run_tool([ffmpeg, *args], timeout=timeout)
        return True, result.stderr or ""
    except MediaToolError as exc:
        return False, str(exc)


def _decode_errors(video_path: Path, *, timeout: float = 240.0) -> tuple[bool, str]:
    ffmpeg = require_tool("ffmpeg")
    ok, stderr = _run_ffmpeg_probe(
        ffmpeg,
        ["-hide_banner", "-v", "error", "-i", str(video_path), "-f", "null", "-"],
        timeout=timeout,
    )
    if not ok:
        return False, stderr[-400:]
    cleaned = stderr.strip()
    return not cleaned, cleaned[-400:]


def _black_segments(video_path: Path, *, timeout: float = 240.0) -> tuple[bool, list[str], str]:
    ffmpeg = require_tool("ffmpeg")
    ok, stderr = _run_ffmpeg_probe(
        ffmpeg,
        [
            "-hide_banner",
            "-v",
            "info",
            "-i",
            str(video_path),
            "-vf",
            "blackdetect=d=0.4:pix_th=0.06",
            "-an",
            "-f",
            "null",
            "-",
        ],
        timeout=timeout,
    )
    segments = re.findall(r"black_start:([0-9.]+) black_end:([0-9.]+)", stderr)
    formatted = [f"{start}-{end}s" for start, end in segments]
    return ok, formatted, stderr[-400:]


def _volume_levels(path: Path, *, timeout: float = 120.0) -> tuple[float | None, float | None]:
    ffmpeg = require_tool("ffmpeg")
    ok, stderr = _run_ffmpeg_probe(
        ffmpeg,
        ["-hide_banner", "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"],
        timeout=timeout,
    )
    if not ok:
        return None, None
    mean_match = re.search(r"mean_volume:\s*(-?[0-9.]+)\s*dB", stderr)
    max_match = re.search(r"max_volume:\s*(-?[0-9.]+)\s*dB", stderr)
    mean = float(mean_match.group(1)) if mean_match else None
    peak = float(max_match.group(1)) if max_match else None
    return mean, peak


def _significant_tokens(text: str) -> set[str]:
    tokens = {
        token.lower()
        for token in TOKEN_PATTERN.findall(text or "")
        if len(token) >= 4 and token.lower() not in STOPWORDS
    }
    return tokens


def _normalize_number(value: str) -> str:
    cleaned = value.replace(".", "").replace(",", ".")
    try:
        number = float(cleaned)
    except ValueError:
        return value.strip()
    if number.is_integer():
        return str(int(number))
    return f"{number:g}"


def factual_spot_check(script_text: str, article_text: str) -> tuple[bool, str]:
    script = (script_text or "").strip()
    article = (article_text or "").strip()
    if not script or not article:
        return False, "Script atau artikel kosong untuk spot check fakta."
    script_tokens = _significant_tokens(script)
    article_tokens = _significant_tokens(article)
    article_lower = article.lower()
    if script_tokens:
        matched = sorted(
            token for token in script_tokens if token in article_tokens or token in article_lower
        )
        ratio = len(matched) / len(script_tokens)
    else:
        matched = []
        ratio = 0.0
    numbers = [_normalize_number(item) for item in NUMBER_PATTERN.findall(script)]
    unique_numbers = sorted(set(numbers))
    article_numbers = {_normalize_number(item) for item in NUMBER_PATTERN.findall(article)}
    missing_numbers = [item for item in unique_numbers if item not in article_numbers]
    numeric_ok = True
    if len(unique_numbers) >= 2:
        numeric_ratio = (len(unique_numbers) - len(missing_numbers)) / len(unique_numbers)
        numeric_ok = numeric_ratio >= 0.5
    term_ok = bool(matched) and (ratio >= 0.15 or len(matched) >= 4)
    if not term_ok or not numeric_ok:
        detail = (
            f"Kecocokan istilah script vs artikel {ratio:.0%} "
            f"({len(matched)}/{len(script_tokens)} istilah kunci)"
        )
        if missing_numbers:
            detail += f"; angka tidak ditemukan di artikel: {', '.join(missing_numbers[:5])}"
        return False, detail
    detail = (
        f"Kecocokan istilah {ratio:.0%} ({len(matched)}/{len(script_tokens)}); "
        f"{len(unique_numbers) - len(missing_numbers)}/{len(unique_numbers)} angka cocok"
    )
    return True, detail


def _check(
    checks: list[QCCheck],
    check_id: str,
    label: str,
    passed: bool,
    detail: str,
) -> bool:
    checks.append(QCCheck(id=check_id, label=label, passed=bool(passed), detail=detail))
    return bool(passed)


def run_quality_checks(inputs: QCInputs) -> QCResult:
    media = inputs.media_settings
    video_spec = media.video
    checks: list[QCCheck] = []
    probe: dict[str, Any] = {}
    timeline = inputs.timeline_duration_seconds
    if timeline <= 0:
        timeline = sum(float(scene.get("duration_seconds") or 0) for scene in inputs.scenes)

    # 1. File integrity
    integrity_ok = inputs.video_path.is_file() and inputs.video_path.stat().st_size > 0
    integrity_detail = ""
    if not integrity_ok:
        integrity_detail = "File video tidak ditemukan atau kosong."
    else:
        try:
            probe = probe_media(inputs.video_path)
        except MediaToolError as exc:
            integrity_ok = False
            integrity_detail = f"ffprobe gagal membaca file: {exc}"
        else:
            if not probe.get("has_video"):
                integrity_ok = False
                integrity_detail = "Stream video tidak ditemukan."
    if integrity_ok:
        decode_ok, decode_detail = _decode_errors(inputs.video_path)
        if not decode_ok:
            integrity_ok = False
            integrity_detail = f"Frame rusak/tidak bisa didekode: {decode_detail}"
        else:
            integrity_detail = "ffprobe dan dekode penuh berhasil."
    _check(checks, "file_integrity", "Integritas file", integrity_ok, integrity_detail)

    # 2. Resolution & aspect ratio
    width = probe.get("width")
    height = probe.get("height")
    resolution_ok = width == video_spec.width and height == video_spec.height
    aspect_ok = False
    if width and height:
        aspect = width / height
        expected = video_spec.width / video_spec.height
        aspect_ok = abs(aspect - expected) <= 0.01 and height > width
    _check(
        checks,
        "resolution_aspect",
        "Resolusi dan rasio 9:16",
        resolution_ok and aspect_ok,
        f"{width or '?'}x{height or '?'} (target {video_spec.width}x{video_spec.height})",
    )

    # 3. FPS
    fps = probe.get("fps")
    fps_ok = fps is not None and abs(float(fps) - video_spec.fps) <= 0.25
    _check(
        checks,
        "fps",
        "Frame rate",
        fps_ok,
        f"fps terdeteksi: {fps if fps is not None else 'tidak diketahui'} "
        f"(target {video_spec.fps})",
    )

    # 4. Codec / container / faststart / audio stream
    video_codec = str(probe.get("video_codec") or "")
    video_profile = str(probe.get("video_profile") or "")
    audio_codec = str(probe.get("audio_codec") or "")
    sample_rate = probe.get("audio_sample_rate")
    channels = probe.get("audio_channels")
    audio_bit_rate = probe.get("audio_bit_rate")
    format_name = str(probe.get("format_name") or "")
    faststart = is_faststart_mp4(inputs.video_path) if probe else False
    codec_issues: list[str] = []
    if video_codec != "h264":
        codec_issues.append(f"codec video {video_codec or '?'} (harus h264)")
    if not video_profile.lower().startswith("high"):
        codec_issues.append(f"profil {video_profile or '?'} (harus High)")
    if probe.get("pix_fmt") != "yuv420p":
        codec_issues.append(f"pix_fmt {probe.get('pix_fmt') or '?'} (harus yuv420p)")
    if "mp4" not in format_name:
        codec_issues.append(f"container {format_name or '?'} (harus MP4)")
    if not faststart:
        codec_issues.append("moov tidak berada di awal file (faststart)")
    if audio_codec != "aac":
        codec_issues.append(f"codec audio {audio_codec or '?'} (harus aac)")
    if sample_rate != video_spec.audio_sample_rate_hz:
        codec_issues.append(
            f"sample rate {sample_rate or '?'} Hz (harus {video_spec.audio_sample_rate_hz})"
        )
    if channels != 2:
        codec_issues.append(f"kanal audio {channels or '?'} (harus stereo)")
    # The native AAC encoder spends fewer bits on quiet/simple content than the
    # configured 128k target, so only flag implausibly low or oversized streams.
    if audio_bit_rate is not None and not (24_000 <= int(audio_bit_rate) <= 192_000):
        codec_issues.append(f"bitrate audio {int(audio_bit_rate) // 1000} kbps di luar 24-192")
    _check(
        checks,
        "codec_container",
        "Codec, container, dan faststart",
        not codec_issues,
        "; ".join(codec_issues)
        if codec_issues
        else "H.264 High/yuv420p + AAC 48 kHz + MP4 faststart",
    )

    # 5. Duration, file size, bitrate
    duration = probe.get("duration_seconds")
    duration_ok = duration is not None and (video_spec.duration_min_seconds - 0.5) <= float(
        duration
    ) <= (video_spec.duration_max_seconds + 0.5)
    _check(
        checks,
        "duration",
        "Durasi video",
        duration_ok,
        (
            f"durasi {float(duration):.2f}s (target "
            f"{video_spec.duration_min_seconds:g}-{video_spec.duration_max_seconds:g}s)"
            if duration is not None
            else "durasi tidak terbaca"
        ),
    )
    size_bytes = probe.get("size_bytes") or (
        inputs.video_path.stat().st_size if inputs.video_path.is_file() else 0
    )
    max_bytes = int(video_spec.max_file_size_mb * 1024 * 1024)
    size_ok = 0 < size_bytes <= max_bytes
    _check(
        checks,
        "file_size",
        "Ukuran file",
        size_ok,
        f"{size_bytes / (1024 * 1024):.2f} MB (maks {video_spec.max_file_size_mb:g} MB)",
    )
    overall_bitrate = probe.get("bit_rate")
    bitrate_kbps = int(overall_bitrate) / 1000 if overall_bitrate else 0.0
    bitrate_ok = (
        video_spec.target_bitrate_kbps_min * 0.85
        <= bitrate_kbps
        <= video_spec.target_bitrate_kbps_max * 1.15
    )
    _check(
        checks,
        "bitrate",
        "Target bitrate",
        bitrate_ok,
        (
            f"{bitrate_kbps:.0f} kbps (target {video_spec.target_bitrate_kbps_min}-"
            f"{video_spec.target_bitrate_kbps_max} kbps)"
        ),
    )

    # 6. Audio present and audible
    audio_issues: list[str] = []
    if not probe.get("has_audio") or not inputs.voiceover_path.is_file():
        audio_issues.append("stream audio atau voiceover tidak ditemukan")
    audio_duration = probe.get("audio_duration_seconds")
    if (
        duration is not None
        and audio_duration is not None
        and abs(float(duration) - float(audio_duration)) > 0.4
    ):
        audio_issues.append(
            f"durasi audio {float(audio_duration):.2f}s tidak sama dengan video "
            f"{float(duration):.2f}s"
        )
    if probe:
        mean_volume, peak_volume = _volume_levels(inputs.video_path)
        if mean_volume is None or peak_volume is None:
            audio_issues.append("level audio tidak dapat diukur")
        elif mean_volume <= -50.0:
            audio_issues.append(f"audio terlalu senyap (mean {mean_volume:.1f} dB)")
        elif peak_volume <= -30.0:
            audio_issues.append(f"peak audio terlalu rendah ({peak_volume:.1f} dB)")
    _check(
        checks,
        "audio",
        "Audio tersedia dan bersuara",
        not audio_issues,
        "; ".join(audio_issues) if audio_issues else "stream AAC ada, level suara wajar",
    )

    # 7. Subtitle available and synced
    subtitle_issues: list[str] = []
    srt_marks = inputs.srt_text.count("-->") if inputs.srt_text else 0
    if not inputs.srt_text.strip():
        subtitle_issues.append("SRT kosong")
    elif srt_marks != len(inputs.cues):
        subtitle_issues.append(
            f"jumlah cue SRT {srt_marks} tidak sama dengan cue {len(inputs.cues)}"
        )
    ass_text = ""
    if inputs.ass_path.is_file():
        ass_text = inputs.ass_path.read_text(encoding="utf-8", errors="replace")
    if "[Events]" not in ass_text:
        subtitle_issues.append("ASS burn-in tidak memiliki [Events]")
    if ass_text.count("Style: Subtitle,") < 1:
        subtitle_issues.append("style Subtitle tidak ada di ASS")
    narration_end = None
    if isinstance(inputs.voiceover_metadata, Mapping):
        raw_end = inputs.voiceover_metadata.get("narration_end_seconds")
        if raw_end is not None:
            narration_end = float(raw_end)
    subtitle_validation = validate_subtitles(
        inputs.cues,
        timeline_duration=timeline,
        narration_end_seconds=narration_end,
    )
    if not subtitle_validation["ok"]:
        subtitle_issues.extend(str(item) for item in subtitle_validation["issues"])
    if inputs.cues:
        if inputs.cues[0].start > 2.0:
            subtitle_issues.append(
                f"cue pertama mulai terlalu lambat ({inputs.cues[0].start:.2f}s)"
            )
        ordered = sorted(inputs.scenes, key=lambda item: int(item.get("scene_order") or 0))
        for scene in ordered:
            has_narration = bool(str(scene.get("narration") or "").strip())
            if not has_narration:
                continue
            scene_start = float(scene.get("start_seconds") or 0)
            scene_end = scene_start + float(scene.get("duration_seconds") or 0)
            covered = any(
                cue.end > scene_start + 0.05 and cue.start < scene_end - 0.05 for cue in inputs.cues
            )
            if not covered:
                subtitle_issues.append(
                    f"Scene {scene.get('scene_order')} tidak memiliki cue subtitle yang sinkron."
                )
    _check(
        checks,
        "subtitles",
        "Subtitle tersedia dan tersinkron",
        not subtitle_issues,
        "; ".join(subtitle_issues)
        if subtitle_issues
        else f"{len(inputs.cues)} cue selaras dengan timeline {timeline:.2f}s",
    )

    # 8. Scene completeness
    scene_issues: list[str] = []
    scenes = sorted(inputs.scenes, key=lambda item: int(item.get("scene_order") or 0))
    if not (video_spec.scenes_min <= len(scenes) <= video_spec.scenes_max):
        scene_issues.append(
            f"jumlah scene {len(scenes)} di luar {video_spec.scenes_min}-{video_spec.scenes_max}"
        )
    cumulative = 0.0
    for scene in scenes:
        order = scene.get("scene_order")
        scene_duration = float(scene.get("duration_seconds") or 0)
        scene_start = float(scene.get("start_seconds") or 0)
        if scene_duration <= 0:
            scene_issues.append(f"scene {order} durasi tidak valid")
        if abs(scene_start - cumulative) > 0.08:
            scene_issues.append(
                f"scene {order} start {scene_start:.2f}s tidak sesuai akumulasi {cumulative:.2f}s"
            )
        if not scene.get("asset_id"):
            scene_issues.append(f"scene {order} belum memiliki aset visual")
        cumulative += scene_duration
    if scenes and timeline and abs(cumulative - timeline) > 0.1:
        scene_issues.append(
            f"total durasi scene {cumulative:.2f}s tidak sama dengan timeline {timeline:.2f}s"
        )
    unique_visuals = len(set(inputs.visual_asset_keys))
    if inputs.visual_asset_keys and not (1 <= unique_visuals <= video_spec.scenes_max):
        scene_issues.append(
            f"jumlah aset visual unik {unique_visuals} di luar 1-{video_spec.scenes_max}"
        )
    _check(
        checks,
        "scene_completeness",
        "Kelengkapan scene",
        not scene_issues,
        "; ".join(scene_issues)
        if scene_issues
        else f"{len(scenes)} scene lengkap, {unique_visuals} aset visual unik",
    )

    # 9. Narration synchronization
    narration_issues: list[str] = []
    voice_meta = inputs.voiceover_metadata
    voice_duration = voice_meta.get("duration_seconds")
    if voice_duration is not None and timeline and abs(float(voice_duration) - timeline) > 0.3:
        narration_issues.append(
            f"durasi voiceover {float(voice_duration):.2f}s tidak sama dengan timeline "
            f"{timeline:.2f}s"
        )
    voiceover_probe: dict[str, Any] = {}
    if inputs.voiceover_path.is_file():
        try:
            voiceover_probe = probe_media(inputs.voiceover_path)
            actual_voice_duration = voiceover_probe.get("duration_seconds")
            if (
                actual_voice_duration is not None
                and timeline
                and abs(float(actual_voice_duration) - timeline) > 0.35
            ):
                narration_issues.append(
                    f"file voiceover {float(actual_voice_duration):.2f}s meleset dari timeline "
                    f"{timeline:.2f}s"
                )
        except MediaToolError as exc:
            narration_issues.append(f"voiceover tidak valid: {exc}")
    else:
        narration_issues.append("file voiceover tidak ditemukan")
    scene_audio = voice_meta.get("scenes") if isinstance(voice_meta, Mapping) else None
    if isinstance(scene_audio, list) and scenes:
        by_order = {
            int(item.get("scene_order") or 0): item
            for item in scene_audio
            if isinstance(item, Mapping)
        }
        for scene in scenes:
            order = int(scene.get("scene_order") or 0)
            info = by_order.get(order)
            if not info:
                narration_issues.append(f"metadata narasi scene {order} hilang")
                continue
            audio_duration = float(info.get("audio_duration_seconds") or 0)
            scene_duration = float(scene.get("duration_seconds") or 0)
            if audio_duration <= 0:
                narration_issues.append(f"narasi scene {order} tidak bersuara")
            elif audio_duration > scene_duration + 0.08:
                narration_issues.append(
                    f"narasi scene {order} ({audio_duration:.2f}s) melebihi durasi scene "
                    f"({scene_duration:.2f}s)"
                )
        last_end = float(voice_meta.get("narration_end_seconds") or 0)
        if inputs.cues and last_end and timeline:
            if last_end > timeline + 0.35:
                narration_issues.append("narasi melewati akhir timeline")
            cue_end = inputs.cues[-1].end
            if last_end - cue_end > 1.5:
                narration_issues.append(
                    f"subtitle berakhir {last_end - cue_end:.2f}s sebelum narasi selesai"
                )
    else:
        narration_issues.append("metadata timestamp narasi tidak tersedia")
    _check(
        checks,
        "narration_sync",
        "Sinkronisasi narasi",
        not narration_issues,
        "; ".join(narration_issues)
        if narration_issues
        else "voiceover dan narasi per scene sinkron dengan timeline",
    )

    # 10. No black/corrupt frames
    visual_issues: list[str] = []
    if not inputs.thumbnail_path.is_file() or inputs.thumbnail_path.stat().st_size == 0:
        visual_issues.append("thumbnail tidak dihasilkan")
    if probe:
        black_ok, black_segments, black_raw = _black_segments(inputs.video_path)
        if not black_ok:
            visual_issues.append(f"pemeriksaan frame gelap gagal: {black_raw[-200:]}")
        elif black_segments:
            visual_issues.append(f"segmen frame gelap terdeteksi: {', '.join(black_segments[:5])}")
    if not probe:
        visual_issues.append("video tidak dapat diperiksa")
    _check(
        checks,
        "visual_quality",
        "Tidak ada frame hitam/korup",
        not visual_issues,
        "; ".join(visual_issues) if visual_issues else "dekode bersih dan tidak ada segmen hitam",
    )

    # 11. Factual spot check
    factual_ok, factual_detail = factual_spot_check(inputs.script_text, inputs.article_text)
    _check(
        checks,
        "factual_spot_check",
        "Spot check fakta script vs artikel",
        factual_ok,
        factual_detail,
    )

    passed = all(check.passed for check in checks)
    return QCResult(
        passed=passed,
        checks=checks,
        probe=probe,
        timeline_duration_seconds=timeline,
        scene_count=len(scenes),
        cue_count=len(inputs.cues),
    )
