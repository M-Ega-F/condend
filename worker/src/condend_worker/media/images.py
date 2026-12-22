from __future__ import annotations

import base64
import hashlib
import io
import logging
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from PIL import Image

from condend_worker.config import Settings
from condend_worker.ingest.fetch import FetchError, fetch_url
from condend_worker.media.config import MediaSettings
from condend_worker.net import HttpResponse, http_request

logger = logging.getLogger(__name__)

HTTP_CALLABLE = Callable[..., HttpResponse]
PROMPT_MAX_CHARS = 2000
RETRY_HINT_PATTERN = re.compile(r"retry after (\d+)s", re.IGNORECASE)
MAX_RATE_LIMIT_WAIT_SECONDS = 60.0


class ImageGenerationError(Exception):
    """Raised when an image provider cannot produce a valid image."""


@dataclass
class GeneratedImage:
    data: bytes
    mime_type: str
    width: int | None
    height: int | None
    provider: str
    model: str
    license_info: dict[str, Any] = field(default_factory=dict)
    prompt: str = ""
    seed: int | None = None


class ImageProvider:
    name = "base"

    def generate(
        self,
        *,
        prompt: str,
        negative_prompt: str,
        width: int,
        height: int,
        seed: int,
    ) -> GeneratedImage:
        raise NotImplementedError


def _detect_mime(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise ImageGenerationError("provider mengembalikan data yang bukan gambar PNG/JPEG/WebP")


def _inspect_dimensions(data: bytes) -> tuple[int | None, int | None]:
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            return int(image.width), int(image.height)
    except Exception as exc:
        raise ImageGenerationError(f"gambar tidak valid: {exc}") from exc


def _extension_for(mime_type: str) -> str:
    return {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}.get(mime_type, "png")


def build_image_prompt(
    scene: Mapping[str, Any],
    media_settings: MediaSettings,
) -> tuple[str, str]:
    visual = str(scene.get("visual_prompt") or "").strip()
    negative = str(scene.get("negative_prompt") or "").strip()
    style = media_settings.image_style
    suffix = media_settings.image_negative_suffix
    avoid = ", ".join(part for part in (negative, suffix) if part)
    prompt = (
        f"{visual}. Consistent series style: {style}. "
        f"Vertical 9:16 portrait frame for 1080x1920 video. "
        f"No text, no letters, no watermark, no logo. Avoid: {avoid}."
    )
    prompt = re.sub(r"\s+", " ", prompt).strip()
    if len(prompt) > PROMPT_MAX_CHARS:
        prompt = prompt[: PROMPT_MAX_CHARS - 1].rstrip() + "…"
    return prompt, avoid


def deterministic_seed(job_id: str, scene_order: int, attempt: int = 0) -> int:
    digest = hashlib.sha256(f"{job_id}:{scene_order}:{attempt}".encode()).digest()
    return int.from_bytes(digest[:4], "big") & 0x7FFFFFFF


def _workers_ai_model_id(model: str) -> str:
    cleaned = model.strip()
    if cleaned.startswith("@cf/"):
        return cleaned
    if cleaned in {"flux-1-schnell", "flux_schnell", "black-forest-labs/flux-1-schnell"}:
        return "@cf/black-forest-labs/flux-1-schnell"
    return cleaned


class WorkersAIImageProvider(ImageProvider):
    name = "workers_ai"

    def __init__(
        self,
        *,
        account_id: str | None,
        api_token: str | None,
        model: str = "flux-1-schnell",
        steps: int = 4,
        timeout: float = 90.0,
        http: HTTP_CALLABLE = http_request,
    ) -> None:
        self._account_id = account_id
        self._api_token = api_token
        self._model = _workers_ai_model_id(model)
        self._steps = max(1, min(8, steps))
        self._timeout = timeout
        self._http = http

    def generate(
        self,
        *,
        prompt: str,
        negative_prompt: str,
        width: int,
        height: int,
        seed: int,
    ) -> GeneratedImage:
        if not self._account_id or not self._api_token:
            raise ImageGenerationError(
                "Cloudflare Workers AI belum dikonfigurasi (CF_ACCOUNT_ID dan CF_API_TOKEN)"
            )
        url = (
            f"https://api.cloudflare.com/client/v4/accounts/{self._account_id}/ai/run/{self._model}"
        )
        response = self._http(
            "POST",
            url,
            headers={"Authorization": f"Bearer {self._api_token}"},
            data={"prompt": prompt, "steps": self._steps, "seed": seed},
            timeout=self._timeout,
        )
        if response.status != 200:
            raise ImageGenerationError(f"Workers AI HTTP {response.status}: {response.text[:300]}")
        try:
            payload = response.json()
        except Exception as exc:
            raise ImageGenerationError(f"Workers AI mengembalikan JSON tidak valid: {exc}") from exc
        if payload.get("success") is False:
            raise ImageGenerationError(f"Workers AI menolak permintaan: {payload.get('errors')}")
        raw_image = (payload.get("result") or {}).get("image")
        if not isinstance(raw_image, str) or not raw_image:
            raise ImageGenerationError("Workers AI tidak mengembalikan gambar")
        if raw_image.startswith("data:"):
            raw_image = raw_image.split(",", 1)[-1]
        try:
            data = base64.b64decode(raw_image, validate=True)
        except Exception:
            try:
                data = base64.b64decode(raw_image)
            except Exception as exc:
                raise ImageGenerationError(f"gambar base64 tidak valid: {exc}") from exc
        if not data:
            raise ImageGenerationError("Workers AI mengembalikan gambar kosong")
        mime = _detect_mime(data)
        width_px, height_px = _inspect_dimensions(data)
        return GeneratedImage(
            data=data,
            mime_type=mime,
            width=width_px,
            height=height_px,
            provider="workers_ai",
            model=self._model,
            license_info={
                "name": "FLUX.1 [schnell] via Cloudflare Workers AI",
                "provider": "Cloudflare Workers AI",
                "model": self._model,
                "url": "https://developers.cloudflare.com/workers-ai/models/flux-1-schnell/",
                "license": (
                    "Black Forest Labs FLUX.1 [schnell] license + Cloudflare Workers AI terms"
                ),
                "ai_generated": True,
            },
            prompt=prompt,
            seed=seed,
        )


class AIHordeImageProvider(ImageProvider):
    name = "ai_horde"

    def __init__(
        self,
        *,
        api_key: str = "0000000000",
        model: str = "AlbedoBase XL (SDXL)",
        timeout: float = 300.0,
        http: HTTP_CALLABLE = http_request,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        download: Callable[..., Any] = fetch_url,
    ) -> None:
        self._api_key = api_key or "0000000000"
        self._model = model
        self._timeout = timeout
        self._http = http
        self._sleep = sleep
        self._clock = clock
        self._download = download

    def generate(
        self,
        *,
        prompt: str,
        negative_prompt: str,
        width: int,
        height: int,
        seed: int,
    ) -> GeneratedImage:
        # SDXL accepts dimensions in multiples of 64. Preserve the portrait ratio.
        scale = max(1, min(width // 576, height // 1024, 2))
        headers = {
            "apikey": self._api_key,
            "Client-Agent": "Condend:0.1:https://github.com/M-Ega-F/condend",
        }
        base = "https://aihorde.net/api/v2/generate"
        response = self._http(
            "POST",
            f"{base}/async",
            headers=headers,
            data={
                "prompt": f"{prompt} ### {negative_prompt}" if negative_prompt else prompt,
                "params": {
                    "width": 576 * scale, "height": 1024 * scale, "steps": 25,
                    "sampler_name": "k_euler_a", "cfg_scale": 7.5,
                    "seed": str(seed), "n": 1,
                },
                "models": [self._model],
                "nsfw": False,
                "censor_nsfw": True,
                "replacement_filter": True,
                "r2": True,
            },
            timeout=min(30.0, self._timeout),
            max_bytes=1024 * 1024,
        )
        if not 200 <= response.status < 300:
            raise ImageGenerationError(f"AI Horde submit HTTP {response.status}")
        try:
            request_id = str(UUID(response.json()["id"]))
        except (ValueError, KeyError, TypeError) as exc:
            raise ImageGenerationError("AI Horde request ID tidak valid") from exc
        deadline = self._clock() + self._timeout
        try:
            while self._clock() < deadline:
                check = self._http(
                    "GET", f"{base}/check/{request_id}", headers=headers,
                    timeout=min(30.0, self._timeout), max_bytes=1024 * 1024,
                )
                if check.status != 200:
                    raise ImageGenerationError(f"AI Horde check HTTP {check.status}")
                state = check.json()
                if state.get("faulted"):
                    raise ImageGenerationError("AI Horde generation faulted")
                if state.get("done"):
                    break
                self._sleep(min(3.0, max(0.0, deadline - self._clock())))
            else:
                raise ImageGenerationError("AI Horde timeout")
            result = self._http(
                "GET", f"{base}/status/{request_id}", headers=headers,
                timeout=min(30.0, self._timeout), max_bytes=32 * 1024 * 1024,
            )
            if result.status != 200:
                raise ImageGenerationError(f"AI Horde status HTTP {result.status}")
            generations = result.json().get("generations") or []
            if not generations or generations[0].get("censored"):
                raise ImageGenerationError("AI Horde tidak menghasilkan gambar yang dapat dipakai")
            encoded = generations[0].get("img")
            if not isinstance(encoded, str) or not encoded:
                raise ImageGenerationError("AI Horde mengembalikan gambar kosong")
            if encoded.startswith("https://") and urlsplit(encoded).hostname:
                try:
                    data = self._download(encoded, timeout=30, max_bytes=24 * 1024 * 1024).body
                except FetchError as exc:
                    raise ImageGenerationError("Unduhan gambar AI Horde gagal") from exc
            else:
                try:
                    data = base64.b64decode(encoded, validate=True)
                except ValueError as exc:
                    raise ImageGenerationError("Gambar AI Horde tidak valid") from exc
        except Exception:
            # Cancel outstanding work when the local deadline or request fails.
            try:
                self._http("DELETE", f"{base}/status/{request_id}", headers=headers, timeout=10)
            except Exception:
                logger.warning("AI Horde cancellation failed")
            raise
        mime = _detect_mime(data)
        width_px, height_px = _inspect_dimensions(data)
        return GeneratedImage(
            data=data,
            mime_type=mime,
            width=width_px,
            height=height_px,
            provider="ai_horde",
            model=self._model,
            license_info={
                "name": f"AI Horde ({self._model})",
                "provider": "AI Horde",
                "model": self._model,
                "url": "https://aihorde.net/",
                "license": "Subject to the selected model license and AI Horde terms",
                "ai_generated": True,
                "request_id": request_id,
            },
            prompt=prompt,
            seed=seed,
        )


def build_image_provider(
    name: str,
    settings: Settings,
    media_settings: MediaSettings,
) -> ImageProvider | None:
    provider = name.strip().lower()
    if not provider or provider == "none":
        return None
    if provider == "workers_ai":
        return WorkersAIImageProvider(
            account_id=settings.cf_account_id,
            api_token=settings.cf_api_token,
            model=media_settings.image_model,
            steps=media_settings.image_steps,
            timeout=settings.image_request_timeout_seconds,
        )
    if provider == "ai_horde":
        return AIHordeImageProvider(
            api_key=settings.ai_horde_api_key,
            model=settings.ai_horde_model,
            timeout=settings.ai_horde_timeout_seconds,
        )
    raise ImageGenerationError(f"provider gambar tidak dikenal: {name}")


def _rate_limit_wait_seconds(message: str) -> float | None:
    """Return the provider's requested wait when a rate-limit hint is present."""
    match = RETRY_HINT_PATTERN.search(message)
    if not match:
        return None
    return min(float(match.group(1)), MAX_RATE_LIMIT_WAIT_SECONDS)


def generate_image_with_fallback(
    providers: list[ImageProvider],
    *,
    prompt: str,
    negative_prompt: str,
    width: int,
    height: int,
    seed: int,
    attempts_per_provider: int = 2,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[GeneratedImage, list[str]]:
    errors: list[str] = []
    for provider in providers:
        for attempt in range(attempts_per_provider):
            try:
                image = provider.generate(
                    prompt=prompt,
                    negative_prompt=negative_prompt,
                    width=width,
                    height=height,
                    seed=seed + attempt,
                )
                return image, errors
            except Exception as exc:
                errors.append(f"{provider.name} attempt {attempt + 1}: {exc}")
                logger.warning(
                    "image provider attempt failed",
                    extra={"provider": provider.name, "attempt": attempt + 1, "error": str(exc)},
                )
                if attempt + 1 < attempts_per_provider:
                    wait = _rate_limit_wait_seconds(str(exc))
                    sleep(wait + 1.0 if wait is not None else 0.5 * (attempt + 1))
    raise ImageGenerationError("; ".join(errors[-4:]) or "tidak ada provider gambar")


__all__ = [
    "AIHordeImageProvider",
    "GeneratedImage",
    "ImageGenerationError",
    "ImageProvider",
    "WorkersAIImageProvider",
    "build_image_prompt",
    "build_image_provider",
    "deterministic_seed",
    "generate_image_with_fallback",
]
