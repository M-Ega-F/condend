from __future__ import annotations

import asyncio
import logging
import re
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from condend_worker.media.config import TtsSettings

logger = logging.getLogger(__name__)

TICKS_PER_SECOND = 10_000_000


class TTSProviderError(Exception):
    """Raised when no configured TTS provider can synthesize speech."""


@dataclass(frozen=True)
class WordTiming:
    text: str
    start: float
    end: float

    def to_dict(self) -> dict[str, Any]:
        return {"text": self.text, "start": round(self.start, 3), "end": round(self.end, 3)}


@dataclass
class TTSAudio:
    data: bytes
    mime_type: str
    provider: str
    model: str
    boundaries: list[WordTiming] = field(default_factory=list)
    license_info: dict[str, Any] = field(default_factory=dict)


class TTSProvider(Protocol):
    name: str

    def synthesize(self, *, text: str, voice: str, rate: str) -> TTSAudio: ...


def normalize_rate(value: str | float | int | None) -> str:
    if isinstance(value, (int, float)):
        return f"{int(value):+d}%"
    raw = str(value or "+0%").strip()
    match = re.fullmatch(r"([+-]?\d+)\s*%?", raw)
    if not match:
        return "+0%"
    percent = int(match.group(1))
    return f"{percent:+d}%"


def derive_word_timings(text: str, start: float, end: float) -> list[WordTiming]:
    words = [word for word in re.findall(r"\S+", text or "") if word]
    if not words:
        return []
    span = max(0.05, end - start)
    weights = [max(1, len(re.sub(r"\W", "", word))) for word in words]
    total = sum(weights)
    cursor = start
    result: list[WordTiming] = []
    for index, (word, weight) in enumerate(zip(words, weights, strict=True)):
        portion = span * weight / total
        word_end = cursor + portion
        if index == len(words) - 1:
            word_end = max(cursor + 0.02, end)
        result.append(WordTiming(text=word, start=cursor, end=word_end))
        cursor = word_end
    return result


def ensure_word_timings(
    boundaries: list[WordTiming], text: str, duration_seconds: float
) -> list[WordTiming]:
    if boundaries:
        return boundaries
    return derive_word_timings(text, 0.05, max(0.1, duration_seconds - 0.05))


def _boundaries_from_chunks(chunks: list[dict[str, Any]], text: str) -> list[WordTiming]:
    words: list[WordTiming] = []
    sentences: list[tuple[float, float, str]] = []
    for chunk in chunks:
        kind = chunk["type"]
        offset = float(chunk["offset"]) / TICKS_PER_SECOND
        duration = float(chunk["duration"]) / TICKS_PER_SECOND
        chunk_text = str(chunk.get("text") or "")
        if kind == "WordBoundary" and chunk_text.strip():
            words.append(WordTiming(text=chunk_text.strip(), start=offset, end=offset + duration))
        elif kind == "SentenceBoundary" and chunk_text.strip():
            sentences.append((offset, offset + duration, chunk_text.strip()))
    if words:
        return words
    for start, end, sentence in sentences:
        words.extend(derive_word_timings(sentence, start, end))
    return words


class EdgeTTSProvider:
    name = "edge_tts"

    def __init__(self, *, timeout_seconds: float = 60.0) -> None:
        self._timeout_seconds = timeout_seconds

    def synthesize(self, *, text: str, voice: str, rate: str) -> TTSAudio:
        if not text.strip():
            raise TTSProviderError("teks narasi kosong")
        try:
            import edge_tts
        except ImportError as exc:
            raise TTSProviderError("paket edge-tts belum terpasang di worker") from exc

        async def _collect() -> tuple[bytes, list[dict[str, Any]], str]:
            communicate = edge_tts.Communicate(
                text,
                voice=voice,
                rate=normalize_rate(rate),
                boundary="WordBoundary",
                receive_timeout=max(1, int(self._timeout_seconds)),
            )
            audio = bytearray()
            chunks: list[dict[str, Any]] = []
            detected_voice = voice
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio.extend(chunk["data"])
                elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                    chunks.append(
                        {
                            "type": chunk["type"],
                            "offset": chunk["offset"],
                            "duration": chunk["duration"],
                            "text": chunk.get("text", ""),
                        }
                    )
            return bytes(audio), chunks, detected_voice

        try:
            audio, chunks, used_voice = asyncio.run(_collect())
        except Exception as exc:
            raise TTSProviderError(f"Edge TTS gagal: {exc}") from exc
        if not audio:
            raise TTSProviderError("Edge TTS mengembalikan audio kosong")
        boundaries = _boundaries_from_chunks(chunks, text)
        return TTSAudio(
            data=audio,
            mime_type="audio/mpeg",
            provider="edge_tts",
            model="edge-tts",
            boundaries=boundaries,
            license_info={
                "name": f"Microsoft Edge Neural TTS ({used_voice})",
                "provider": "Edge TTS",
                "voice": used_voice,
                "rate": normalize_rate(rate),
                "license": "Microsoft Edge online TTS service via edge-tts client",
                "ai_generated": True,
            },
        )


class PiperTTSProvider:
    """Open-source offline fallback when a Piper binary + voice model are configured."""

    name = "piper"

    def __init__(
        self,
        *,
        executable: str | None,
        model_path: str | None,
        timeout_seconds: float = 120.0,
        voice: str | None = None,
    ) -> None:
        self._executable = executable
        self._model_path = model_path
        self._timeout_seconds = timeout_seconds
        self._voice = voice

    def synthesize(self, *, text: str, voice: str, rate: str) -> TTSAudio:
        if not text.strip():
            raise TTSProviderError("teks narasi kosong")
        if not self._executable or not self._model_path:
            raise TTSProviderError(
                "fallback Piper belum dikonfigurasi (set PIPER_EXECUTABLE dan PIPER_MODEL_PATH)"
            )
        if not Path(self._model_path).is_file():
            raise TTSProviderError(f"model Piper tidak ditemukan: {self._model_path}")
        with tempfile.TemporaryDirectory(prefix="condend-piper-") as tmp:
            output_path = Path(tmp) / "speech.wav"
            command = [
                self._executable,
                "--model",
                self._model_path,
                "--output_file",
                str(output_path),
            ]
            try:
                result = subprocess.run(
                    command,
                    input=text,
                    text=True,
                    encoding="utf-8",
                    capture_output=True,
                    timeout=self._timeout_seconds,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                raise TTSProviderError(f"Piper gagal dijalankan: {exc}") from exc
            if result.returncode != 0 or not output_path.is_file():
                message = (result.stderr or result.stdout or "").strip()[-500:]
                raise TTSProviderError(f"Piper gagal (kode {result.returncode}): {message}")
            data = output_path.read_bytes()
            if not data:
                raise TTSProviderError("Piper mengembalikan audio kosong")
        return TTSAudio(
            data=data,
            mime_type="audio/wav",
            provider="piper",
            model="piper",
            boundaries=[],
            license_info={
                "name": "Piper TTS (open source)",
                "provider": "Piper",
                "voice": self._voice or "piper",
                "license": "MIT / model-specific open voice license",
                "ai_generated": True,
            },
        )


class UnavailableTTSProvider:
    def __init__(self, name: str, reason: str) -> None:
        self.name = name
        self._reason = reason

    def synthesize(self, *, text: str, voice: str, rate: str) -> TTSAudio:
        raise TTSProviderError(self._reason)


class FallbackTTSProvider:
    """Tries the primary provider, then the configured open-source fallback."""

    def __init__(
        self,
        primary: TTSProvider | None,
        fallback: TTSProvider | None = None,
        *,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self._primary = primary
        self._fallback = fallback
        self._sleep = sleep

    @property
    def name(self) -> str:
        return self._primary.name if self._primary is not None else "unconfigured"

    def synthesize(self, *, text: str, voice: str, rate: str) -> TTSAudio:
        errors: list[str] = []
        for provider in (self._primary, self._fallback):
            if provider is None:
                continue
            try:
                return provider.synthesize(text=text, voice=voice, rate=rate)
            except Exception as exc:
                errors.append(f"{provider.name}: {exc}")
                logger.warning(
                    "TTS provider failed",
                    extra={"provider": provider.name, "error": str(exc)},
                )
                if provider is self._primary and self._fallback is not None and self._sleep:
                    self._sleep(0.2)
        raise TTSProviderError("; ".join(errors) or "tidak ada provider TTS yang dikonfigurasi")


def build_tts_provider(
    settings: Any,
    tts: TtsSettings,
    *,
    primary_override: TTSProvider | None = None,
    fallback_override: TTSProvider | None = None,
) -> TTSProvider:

    def make(name: str) -> TTSProvider | None:
        normalized = (name or "").strip().lower()
        if not normalized or normalized == "none":
            return None
        if normalized in {"edge_tts", "edge-tts", "edge"}:
            return EdgeTTSProvider(timeout_seconds=tts.timeout_seconds)
        if normalized in {"piper", "piper_tts"}:
            return PiperTTSProvider(
                executable=getattr(settings, "piper_executable", None),
                model_path=getattr(settings, "piper_model_path", None),
                voice=tts.piper_voice,
            )
        if normalized in {"kokoro"}:
            return UnavailableTTSProvider(
                "kokoro",
                "fallback Kokoro tidak dibundel di image worker; "
                "gunakan Piper atau provider edge_tts",
            )
        raise TTSProviderError(f"provider TTS tidak dikenal: {name}")

    primary = primary_override if primary_override is not None else make(tts.provider)
    fallback = fallback_override if fallback_override is not None else make(tts.fallback)
    return FallbackTTSProvider(primary, fallback)
