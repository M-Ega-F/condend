from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from condend_worker.config import Settings
from condend_worker.ingest.fetch import FetchError, fetch_url
from condend_worker.media.config import MediaSettings
from condend_worker.media.probe import MediaToolError, probe_media, require_tool, run_tool
from condend_worker.net import HttpResponse

logger = logging.getLogger(__name__)

HTTP_CALLABLE = Callable[..., HttpResponse]


class MusicError(Exception):
    """Raised when no usable background music track can be prepared."""


@dataclass
class MusicResult:
    path: Path
    mime_type: str
    provider: str
    model: str
    title: str
    license_info: dict[str, Any] = field(default_factory=dict)


def configured_tracks(settings: Settings, media_settings: MediaSettings) -> list[dict[str, Any]]:
    tracks: list[dict[str, Any]] = []
    for item in media_settings.music.tracks:
        track = dict(item)
        track.setdefault("source", "Pixabay Music")
        track.setdefault("provider", media_settings.music.provider or "pixabay")
        track.setdefault("license", "Pixabay Content License")
        tracks.append(track)
    for url in settings.music_track_urls:
        cleaned = str(url).strip()
        if not cleaned:
            continue
        tracks.append(
            {
                "url": cleaned,
                "title": Path(cleaned.split("?", 1)[0]).name or "Pixabay Music track",
                "source": "Pixabay Music",
                "provider": media_settings.music.provider or "pixabay",
                "license": "Pixabay Content License",
            }
        )
    return tracks


def select_track(job_id: str, tracks: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not tracks:
        return None
    digest = hashlib.sha256(job_id.encode()).digest()
    index = int.from_bytes(digest[:4], "big") % len(tracks)
    return tracks[index]


def _sniff_mime(data: bytes) -> str:
    if data.startswith(b"ID3") or (len(data) > 1 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0):
        return "audio/mpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav"
    if len(data) > 12 and data[4:8] == b"ftyp":
        return "audio/mp4"
    if data[:4] == b"OggS":
        return "audio/ogg"
    raise MusicError("file musik bukan audio yang dikenali (MP3/WAV/MP4/OGG)")


def fetch_track(
    track: dict[str, Any],
    destination: Path,
    *,
    timeout: float = 90.0,
    http: HTTP_CALLABLE | None = None,
    local_root: str | None = None,
) -> MusicResult:
    url = str(track.get("url") or "").strip()
    if not url:
        raise MusicError("track musik tidak memiliki URL")
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    mime = "audio/mpeg"
    if url.startswith(("http://", "https://")):
        if http is None:
            try:
                fetched = fetch_url(url, timeout=timeout, max_bytes=30 * 1024 * 1024)
            except FetchError as exc:
                raise MusicError("unduhan musik ditolak atau gagal") from exc
            response = HttpResponse(fetched.status, {}, fetched.body)
        else:
            response = http("GET", url, timeout=timeout)
        if response.status != 200:
            raise MusicError(f"unduh musik HTTP {response.status} dari {url}")
        data = response.body
        if not data:
            raise MusicError(f"track musik kosong dari {url}")
        if b"<html" in data[:200].lower():
            raise MusicError(f"URL musik mengembalikan halaman HTML, bukan audio: {url}")
        mime = _sniff_mime(data)
    else:
        if not local_root:
            raise MusicError("folder musik lokal belum diizinkan")
        root = Path(local_root).resolve()
        raw_path = Path(url.removeprefix("file://")).resolve()
        if not raw_path.is_relative_to(root) or not raw_path.is_file():
            raise MusicError(f"file musik tidak ditemukan: {url}")
        with raw_path.open("rb") as stream:
            data = stream.read(30 * 1024 * 1024 + 1)
        mime = _sniff_mime(data)
    if len(data) > 30 * 1024 * 1024:
        raise MusicError("track musik melebihi 30 MB")
    extension = {
        "audio/mpeg": "mp3",
        "audio/mp3": "mp3",
        "audio/wav": "wav",
        "audio/x-wav": "wav",
        "audio/mp4": "m4a",
        "audio/ogg": "ogg",
    }.get(mime, "mp3")
    destination = destination.with_suffix(f".{extension}")
    destination.write_bytes(data)
    title = str(track.get("title") or destination.name)
    source = str(track.get("source") or "Pixabay Music")
    provider = str(track.get("provider") or "pixabay")
    license_info = {
        "name": title,
        "provider": source,
        "source": source,
        "url": url,
        "license": str(track.get("license") or "Pixabay Content License"),
        "artist": track.get("artist"),
        "license_url": track.get("license_url"),
        "royalty_free": True,
    }
    return MusicResult(
        path=destination,
        mime_type=mime,
        provider=provider,
        model=provider,
        title=title,
        license_info=license_info,
    )


def generate_fallback_bed(
    destination: Path,
    duration_seconds: float,
    *,
    timeout: float = 120.0,
) -> MusicResult:
    """Create a subtle royalty-free ambient bed with ffmpeg when no track is configured."""
    ffmpeg = require_tool("ffmpeg")
    duration = max(5.0, round(float(duration_seconds) + 1.0, 2))
    destination = Path(destination).with_suffix(".mp3")
    destination.parent.mkdir(parents=True, exist_ok=True)
    fade_out_start = max(0.0, duration - 2.5)
    filter_graph = (
        "[0:a]volume=0.16,tremolo=f=0.10:d=0.35[a0];"
        "[1:a]volume=0.12,tremolo=f=0.13:d=0.30[a1];"
        "[2:a]volume=0.10,tremolo=f=0.16:d=0.40[a2];"
        "[a0][a1][a2]amix=inputs=3:normalize=0,lowpass=f=1100,"
        "aecho=0.8:0.6:120|220:0.25|0.18,"
        f"afade=t=in:st=0:d=1.5,afade=t=out:st={fade_out_start:.2f}:d=2.5,"
        "aresample=48000[out]"
    )
    try:
        run_tool(
            [
                ffmpeg,
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency=196:sample_rate=48000:duration={duration}",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency=246.94:sample_rate=48000:duration={duration}",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency=293.66:sample_rate=48000:duration={duration}",
                "-filter_complex",
                filter_graph,
                "-map",
                "[out]",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "128k",
                str(destination),
            ],
            timeout=timeout,
        )
    except MediaToolError as exc:
        raise MusicError(f"gagal membuat musik latar fallback: {exc}") from exc
    return MusicResult(
        path=destination,
        mime_type="audio/mpeg",
        provider="generated",
        model="ambient-bed-v1",
        title="Condend ambient bed",
        license_info={
            "name": "Condend ambient bed (generated in-worker)",
            "provider": "internal",
            "source": "Generated with ffmpeg (no external asset)",
            "license": "Royalty-free procedural audio generated by the worker",
            "royalty_free": True,
        },
    )


def prepare_music(
    job_id: str,
    media_settings: MediaSettings,
    settings: Settings,
    *,
    duration_seconds: float,
    workdir: Path,
    http: HTTP_CALLABLE | None = None,
) -> MusicResult:
    tracks = configured_tracks(settings, media_settings)
    track = select_track(job_id, tracks)
    errors: list[str] = []
    if track is not None:
        try:
            result = fetch_track(
                track,
                Path(workdir) / "music-track",
                timeout=settings.image_request_timeout_seconds,
                http=http,
                local_root=settings.music_local_root,
            )
            probe = probe_media(result.path)
            if not probe.get("duration_seconds") or probe["duration_seconds"] <= 0:
                raise MusicError("durasi track musik tidak valid")
            return result
        except (MusicError, MediaToolError, OSError) as exc:
            errors.append(str(exc))
            logger.warning("background music track failed", extra={"error": str(exc)})
    if media_settings.music.fallback == "none" and track is not None:
        raise MusicError("; ".join(errors) or "track musik gagal diunduh")
    result = generate_fallback_bed(Path(workdir) / "music-fallback", duration_seconds)
    if errors:
        result.license_info["fallback_reason"] = "; ".join(errors)[:500]
    return result
