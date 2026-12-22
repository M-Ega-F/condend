from __future__ import annotations

import io
import json
import math
import shutil
import struct
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from condend_worker.media.config import MediaSettings
from condend_worker.media.images import GeneratedImage, ImageGenerationError, ImageProvider
from condend_worker.media.tts import TTSAudio, TTSProviderError, WordTiming, derive_word_timings
from condend_worker.net import HttpResponse

HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
requires_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe not installed")


def png_bytes(
    width: int = 180,
    height: int = 320,
    color: tuple[int, int, int] = (240, 133, 98),
) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buffer, format="PNG")
    return buffer.getvalue()


def make_wav_bytes(
    duration_seconds: float = 1.0,
    *,
    frequency: float = 440.0,
    sample_rate: int = 48000,
    amplitude: float = 0.3,
) -> bytes:
    frames = max(1, int(duration_seconds * sample_rate))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        samples = bytearray()
        for index in range(frames):
            value = amplitude * math.sin(2 * math.pi * frequency * index / sample_rate)
            samples.extend(struct.pack("<h", int(value * 32767)))
        handle.writeframes(bytes(samples))
    return buffer.getvalue()


def write_wav(path: Path, duration_seconds: float = 1.0, **kwargs: Any) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(make_wav_bytes(duration_seconds, **kwargs))
    return path


def make_video_file(
    path: Path,
    *,
    duration_seconds: float = 2.0,
    width: int = 180,
    height: int = 320,
    fps: int = 30,
    with_audio: bool = False,
) -> Path:
    """Render a tiny test clip with ffmpeg; requires ffmpeg/ffprobe."""
    import subprocess

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required for make_video_file")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    args = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"testsrc2=size={width}x{height}:rate={fps}:duration={duration_seconds}",
    ]
    if with_audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration_seconds}"]
        args += ["-c:a", "aac", "-shortest"]
    args += [
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-preset",
        "ultrafast",
        str(path),
    ]
    subprocess.run(args, check=True, capture_output=True)
    return path


def json_response(payload: dict[str, Any], status: int = 200) -> HttpResponse:
    return HttpResponse(
        status=status,
        headers={"content-type": "application/json"},
        body=json.dumps(payload).encode("utf-8"),
    )


def small_media_row(**overrides: Any) -> dict[str, Any]:
    """Media settings row tuned for fast, low-resolution local ffmpeg tests."""
    row: dict[str, Any] = {
        "video": {
            "width": 270,
            "height": 480,
            "fps": 10,
            "duration_min_seconds": 4,
            "duration_max_seconds": 20,
            "target_bitrate_kbps_min": 300,
            "target_bitrate_kbps_max": 800,
            "max_file_size_mb": 20,
            "audio_sample_rate_hz": 48000,
            "audio_bitrate_kbps": 128,
            "scenes_min": 3,
            "scenes_max": 6,
        },
        "tts": {
            "provider": "edge_tts",
            "fallback": "piper",
            "voice": "id-ID-GadisNeural",
            "language": "id",
            "rate": "+0%",
        },
        "subtitle": {
            "font": "Arial",
            "font_size": 20,
            "margin_h": 16,
            "margin_v": 80,
            "max_chars_per_line": 28,
            "max_lines": 2,
            "max_cue_seconds": 4.0,
            "burn_in": True,
        },
        "music": {
            "provider": "pixabay",
            "tracks": [],
            "volume_db": -22,
            "ducking_threshold": 0.03,
            "ducking_ratio": 8,
            "fallback": "generated",
        },
        "motion": {"fps": 10, "transition_seconds": 0.3, "motion_strength": 1.0},
        "kill_switch": False,
    }
    row.update(overrides)
    return row


def small_media_settings(**overrides: Any) -> MediaSettings:
    return MediaSettings.from_row(small_media_row(**overrides))


@dataclass
class StubImageProvider(ImageProvider):
    name: str = "stub"
    model: str = "stub-model"
    image: bytes = field(default_factory=png_bytes)
    mime_type: str = "image/png"
    width: int | None = 180
    height: int | None = 320
    fail_times: int = 0
    fail_message: str = "provider down"
    calls: list[dict[str, Any]] = field(default_factory=list)
    _failures: int = 0

    def generate(
        self,
        *,
        prompt: str,
        negative_prompt: str,
        width: int,
        height: int,
        seed: int,
    ) -> GeneratedImage:
        self.calls.append(
            {
                "prompt": prompt,
                "negative_prompt": negative_prompt,
                "width": width,
                "height": height,
                "seed": seed,
            }
        )
        if self._failures < self.fail_times:
            self._failures += 1
            raise ImageGenerationError(self.fail_message)
        return GeneratedImage(
            data=self.image,
            mime_type=self.mime_type,
            width=self.width,
            height=self.height,
            provider=self.name,
            model=self.model,
            license_info={"provider": self.name, "license": "test"},
            prompt=prompt,
            seed=seed,
        )


@dataclass
class StubTTSProvider:
    name: str = "stub_tts"
    model: str = "stub-tts"
    seconds_per_character: float = 0.02
    min_seconds: float = 0.5
    fail: bool = False
    calls: list[dict[str, Any]] = field(default_factory=list)

    def synthesize(self, *, text: str, voice: str, rate: str) -> TTSAudio:
        self.calls.append({"text": text, "voice": voice, "rate": rate})
        if self.fail:
            raise TTSProviderError(f"{self.name} failed")
        duration = max(self.min_seconds, len(text) * self.seconds_per_character)
        boundaries = [
            WordTiming(text=item.text, start=item.start, end=item.end)
            for item in derive_word_timings(text, 0.05, duration - 0.05)
        ]
        return TTSAudio(
            data=make_wav_bytes(duration),
            mime_type="audio/wav",
            provider=self.name,
            model=self.model,
            boundaries=boundaries,
            license_info={"voice": voice, "rate": rate, "license": "test-license"},
        )


def make_job_dict(job_id: str, article_id: str, **extra: Any) -> dict[str, Any]:
    return {
        "id": job_id,
        "article_id": article_id,
        "production_mode": "auto",
        "priority": 5,
        "status": "rendering",
        **extra,
    }
