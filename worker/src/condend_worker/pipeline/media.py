from __future__ import annotations

import hashlib
import logging
import re
import shutil
import tempfile
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from condend_worker.config import Settings
from condend_worker.media.audio import (
    AudioValidationError,
    concat_voiceover,
    validate_audio_file,
)
from condend_worker.media.config import MediaSettings, TtsSettings
from condend_worker.media.images import (
    ImageGenerationError,
    ImageProvider,
    build_image_prompt,
    build_image_provider,
    deterministic_seed,
    generate_image_with_fallback,
)
from condend_worker.media.motion_graphics import (
    MotionGraphicError,
    render_motion_graphic,
)
from condend_worker.media.music import MusicError, prepare_music
from condend_worker.media.probe import MediaToolError
from condend_worker.media.subtitles import (
    SubtitleCue,
    build_cues,
    render_ass,
    render_srt,
    validate_subtitles,
)
from condend_worker.media.tts import (
    PiperTTSProvider,
    TTSAudio,
    TTSProvider,
    TTSProviderError,
    build_tts_provider,
    derive_word_timings,
    ensure_word_timings,
)
from condend_worker.net import http_request
from condend_worker.storage import ObjectStorage, build_storage

logger = logging.getLogger(__name__)

ASSET_SOURCE_BY_TYPE = {
    "ai_image": "ai_generated",
    "motion_graphic": "template",
    "voiceover": "ai_generated",
    "subtitle": "template",
    "music": "stock_music",
    "thumbnail": "template",
}


class MediaPipelineError(Exception):
    """Media preparation failed; stage tells the runner where to record it."""

    def __init__(self, stage: str, message: str) -> None:
        super().__init__(message)
        self.stage = stage


class StageLeaseLostError(Exception):
    """The worker lost its lease while preparing media."""


class ProductionPausedError(MediaPipelineError):
    """Production is paused (kill switch); the job should retry later instead of failing."""


@dataclass(frozen=True)
class TimelineSlot:
    scene_id: str
    scene_order: int
    start_seconds: float
    duration_seconds: float


def compute_timeline(
    scene_audio_durations: list[tuple[str, int, float]],
    *,
    min_total_seconds: float,
    max_total_seconds: float,
    preferred_gap_seconds: float = 0.45,
    minimum_gap_seconds: float = 0.12,
    pad_to_minimum: bool = True,
) -> list[TimelineSlot]:
    """Build scene start/duration values that honor narration and 45-90s bounds."""
    if not scene_audio_durations:
        raise MediaPipelineError("audio_generating", "Tidak ada scene untuk timeline audio.")
    gap = preferred_gap_seconds
    raw_total = sum(duration + gap for _, _, duration in scene_audio_durations)
    if raw_total > max_total_seconds:
        gap = minimum_gap_seconds
        raw_total = sum(duration + gap for _, _, duration in scene_audio_durations)
    if raw_total > max_total_seconds + 1e-6:
        narration_total = sum(duration for _, _, duration in scene_audio_durations)
        raise MediaPipelineError(
            "audio_generating",
            f"Total narasi {narration_total:.1f} detik + jeda melebihi durasi maksimum "
            f"{max_total_seconds:g} detik. Persingkat script atau naikkan kecepatan TTS "
            "di pengaturan, lalu regenerate.",
        )

    count = len(scene_audio_durations)
    target_total = raw_total
    bonus = 0.0
    if raw_total < min_total_seconds:
        if not pad_to_minimum:
            raise MediaPipelineError(
                "audio_generating",
                f"Narasi dan jeda hanya {raw_total:.1f} detik, kurang dari "
                f"{min_total_seconds:g} detik. Perpanjang script lalu buat ulang storyboard.",
            )
        target_total = min_total_seconds
        bonus = (min_total_seconds - raw_total) / count

    durations = [round(duration + gap + bonus, 2) for _, _, duration in scene_audio_durations]
    for index, (_, _order, audio_duration) in enumerate(scene_audio_durations):
        minimum = round(audio_duration + 0.05, 2)
        if durations[index] < minimum:
            durations[index] = minimum
    target_total = round(target_total, 2)
    diff = round(target_total - sum(durations), 2)
    if abs(diff) >= 0.005:
        # Spread the rounding remainder over the last scenes so the sum matches.
        for offset in range(count):
            idx = count - 1 - offset
            candidate = round(durations[idx] + diff, 2)
            minimum = round(scene_audio_durations[idx][2] + 0.05, 2)
            if candidate >= minimum:
                durations[idx] = candidate
                diff = 0.0
                break
        if diff:
            durations[-1] = round(durations[-1] + diff, 2)

    slots: list[TimelineSlot] = []
    cursor = 0.0
    for index, (scene_id, order, _) in enumerate(scene_audio_durations):
        start = round(cursor, 2)
        duration = durations[index]
        slots.append(
            TimelineSlot(
                scene_id=scene_id,
                scene_order=order,
                start_seconds=start,
                duration_seconds=duration,
            )
        )
        cursor = round(cursor + duration, 2)
    return slots


def _normalized_prompt_key(prompt: str) -> str:
    cleaned = re.sub(r"\s+", " ", prompt or "").strip().lower()
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


def _extension_for_audio(mime_type: str) -> str:
    return {
        "audio/mpeg": "mp3",
        "audio/mp3": "mp3",
        "audio/wav": "wav",
        "audio/x-wav": "wav",
        "audio/mp4": "m4a",
        "audio/ogg": "ogg",
    }.get((mime_type or "").lower(), "bin")


def _extension_for_image(mime_type: str) -> str:
    return {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}.get(
        (mime_type or "").lower(), "png"
    )


class MediaPipeline:
    """Phase 4 asset/audio preparation before the one-off render job.

    Stages handled here: asset_generating -> audio_generating. The runner then
    moves the job to `rendering` and triggers the render job.
    """

    def __init__(
        self,
        store: Any,
        settings: Settings,
        worker_id: str,
        *,
        storage: ObjectStorage | None = None,
        image_providers: list[ImageProvider] | None = None,
        tts_provider: TTSProvider | None = None,
        http: Any = http_request,
        sleep: Any = time.sleep,
    ) -> None:
        self._store = store
        self._settings = settings
        self._worker_id = worker_id
        self._storage_override = storage
        self._image_providers_override = image_providers
        self._tts_provider_override = tts_provider
        self._http = http
        self._sleep = sleep

    # -- public API ------------------------------------------------------
    def prepare(
        self,
        *,
        job_id: str,
        article: Mapping[str, Any],
        script: Mapping[str, Any] | None,
        seed_salt: str = "",
    ) -> dict[str, Any]:
        article_id = str(article["id"])
        row = self._store.get_media_settings_row()
        if bool(row.get("kill_switch")):
            raise ProductionPausedError(
                "asset_generating",
                "Kill switch aktif di pengaturan; matikan terlebih dahulu sebelum produksi.",
            )
        media_settings = MediaSettings.from_row(row)
        scenes = self._store.get_scenes(job_id)
        if not scenes:
            raise MediaPipelineError(
                "asset_generating",
                "Storyboard belum tersedia. Setujui script dan buat storyboard ulang.",
            )
        if script is None:
            raise MediaPipelineError(
                "audio_generating",
                "Script belum tersedia untuk narasi. Setujui script terlebih dahulu.",
            )
        if not str(script.get("full_text") or "").strip():
            raise MediaPipelineError("audio_generating", "Script tidak memiliki teks narasi.")

        workdir = Path(tempfile.mkdtemp(prefix="condend-media-"))
        try:
            stage = "asset_generating"
            self._set_stage(job_id, stage, 52, status=stage)
            self._log(
                job_id,
                article_id,
                stage=stage,
                level="info",
                message="Mulai menghasilkan aset visual",
                details={"scene_count": len(scenes)},
            )
            try:
                assets = self._prepare_assets(
                    job_id=job_id,
                    article_id=article_id,
                    media_settings=media_settings,
                    scenes=scenes,
                    seed_salt=seed_salt,
                    sentence_visuals=script.get("prompt_version") == "v2",
                )
            except MediaPipelineError:
                raise
            except Exception as exc:
                raise MediaPipelineError(stage, f"{type(exc).__name__}: {exc}") from exc

            audio = self.prepare_audio(
                job_id=job_id,
                article=article,
                script=script,
                scenes=scenes,
                workdir=workdir,
            )
            return {"assets": assets, "audio": audio}
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    def prepare_audio(
        self,
        *,
        job_id: str,
        article: Mapping[str, Any],
        script: Mapping[str, Any] | None,
        scenes: list[dict[str, Any]] | None = None,
        workdir: Path | None = None,
    ) -> dict[str, Any]:
        """Run voice-over, subtitle, and music preparation.

        Shared by the full auto pipeline and the semi auto assembly after the
        manual clips have been validated.
        """
        article_id = str(article["id"])
        row = self._store.get_media_settings_row()
        if bool(row.get("kill_switch")):
            raise ProductionPausedError(
                "audio_generating",
                "Kill switch aktif di pengaturan; matikan terlebih dahulu sebelum produksi.",
            )
        media_settings = MediaSettings.from_row(row)
        scenes = scenes if scenes is not None else self._store.get_scenes(job_id)
        if not scenes:
            raise MediaPipelineError(
                "audio_generating",
                "Storyboard belum tersedia. Setujui script dan buat storyboard ulang.",
            )
        if script is None:
            raise MediaPipelineError(
                "audio_generating",
                "Script belum tersedia untuk narasi. Setujui script terlebih dahulu.",
            )
        if not str(script.get("full_text") or "").strip():
            raise MediaPipelineError("audio_generating", "Script tidak memiliki teks narasi.")

        own_workdir = workdir is None
        workdir = workdir or Path(tempfile.mkdtemp(prefix="condend-audio-"))
        workdir.mkdir(parents=True, exist_ok=True)
        try:
            stage = "audio_generating"
            self._set_stage(job_id, stage, 72, status=stage)
            self._log(
                job_id,
                article_id,
                stage=stage,
                level="info",
                message="Mulai membuat voice-over, subtitle, dan musik latar",
                details={
                    "tts_provider": media_settings.tts.provider,
                    "voice": media_settings.tts.voice,
                    "language": media_settings.tts.language,
                },
                provider=media_settings.tts.provider,
            )
            try:
                audio = self._prepare_audio(
                    job_id=job_id,
                    article_id=article_id,
                    article=article,
                    script=script,
                    media_settings=media_settings,
                    scenes=scenes,
                    workdir=workdir,
                )
            except MediaPipelineError:
                raise
            except Exception as exc:
                raise MediaPipelineError(stage, f"{type(exc).__name__}: {exc}") from exc
            return audio
        finally:
            if own_workdir:
                shutil.rmtree(workdir, ignore_errors=True)

    # -- helpers ---------------------------------------------------------
    def _storage(self) -> ObjectStorage:
        if self._storage_override is not None:
            return self._storage_override
        return build_storage(self._settings)

    def _set_stage(
        self,
        job_id: str,
        stage: str,
        progress: int,
        *,
        status: str | None = None,
    ) -> None:
        updated = self._store.set_job_status(
            job_id,
            self._worker_id,
            status=status or stage,
            stage=stage,
            progress=progress,
        )
        if not updated:
            raise StageLeaseLostError("lease lost before media stage update")

    def _log(
        self,
        job_id: str,
        article_id: str,
        *,
        stage: str,
        level: str,
        message: str,
        details: Mapping[str, Any] | None = None,
        provider: str | None = None,
        duration_ms: int | None = None,
    ) -> None:
        self._store.log_event(
            job_id=job_id,
            article_id=article_id,
            stage=stage,
            level=level,
            message=message,
            details=dict(details or {}),
            provider=provider,
            duration_ms=duration_ms,
        )

    def _insert_asset(
        self,
        *,
        job_id: str,
        scene_id: str | None,
        asset_type: str,
        source: str,
        storage_key: str,
        mime_type: str,
        size_bytes: int,
        width: int | None = None,
        height: int | None = None,
        duration_seconds: float | None = None,
        checksum: str | None = None,
        license_info: Mapping[str, Any] | None = None,
        provider: str | None = None,
        metadata: Mapping[str, Any] | None = None,
        status: str = "ready",
    ) -> dict[str, Any]:
        return self._store.insert_media_asset(
            job_id=job_id,
            scene_id=scene_id,
            asset_type=asset_type,
            source=source,
            storage_key=storage_key,
            mime_type=mime_type,
            size_bytes=size_bytes,
            width=width,
            height=height,
            duration_seconds=duration_seconds,
            checksum=checksum,
            license_info=dict(license_info or {}),
            provider=provider,
            metadata=dict(metadata or {}),
            status=status,
        )

    def _daily_usage(self, provider: str | None, usage_type: str) -> float:
        try:
            return float(self._store.get_daily_usage(provider, usage_type))
        except Exception:
            logger.exception("failed to read daily provider usage")
            return 0.0

    def _record_usage(
        self,
        *,
        provider: str,
        usage_type: str,
        units: float,
        unit_label: str,
        job_id: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        try:
            self._store.record_provider_usage(
                provider=provider,
                usage_type=usage_type,
                units=units,
                unit_label=unit_label,
                job_id=job_id,
                metadata=dict(metadata or {}),
            )
        except Exception:
            logger.exception("failed to record provider usage")

    # -- asset stage -----------------------------------------------------
    def _image_providers(self, media_settings: MediaSettings) -> list[ImageProvider]:
        if self._image_providers_override is not None:
            return list(self._image_providers_override)
        if media_settings.image_provider == "none":
            return []
        providers: list[ImageProvider] = []
        for name in (media_settings.image_provider, media_settings.image_fallback):
            if not name or name.strip().lower() == "none":
                continue
            try:
                provider = build_image_provider(name, self._settings, media_settings)
            except ImageGenerationError as exc:
                logger.warning(
                    "image provider unavailable",
                    extra={"provider": name, "error": str(exc)},
                )
                continue
            if provider is not None:
                providers.append(provider)
        return providers

    def _prepare_assets(
        self,
        *,
        job_id: str,
        article_id: str,
        media_settings: MediaSettings,
        scenes: list[dict[str, Any]],
        seed_salt: str,
        sentence_visuals: bool = False,
    ) -> dict[str, Any]:
        storage = self._storage()
        ordered = sorted(scenes, key=lambda item: int(item.get("scene_order") or 0))
        max_unique_ai = max(1, min(6, media_settings.video.scenes_max))
        prompt_cache: dict[str, dict[str, Any]] = {}
        unique_ai_assets: list[dict[str, Any]] = []
        first_ai_asset: dict[str, Any] | None = None
        reused = 0
        generated_ai = 0
        generated_motion = 0

        for scene in ordered:
            scene_id = str(scene["id"])
            order = int(scene.get("scene_order") or 0)
            visual_type = str(scene.get("visual_type") or "ai_image")

            existing_id = scene.get("asset_id")
            if existing_id:
                existing = self._store.get_media_asset(str(existing_id))
                if (
                    existing is not None
                    and str(existing.get("status")) == "ready"
                    and storage.exists(str(existing["storage_key"]))
                ):
                    reused += 1
                    if visual_type == "ai_image":
                        prompt, _ = build_image_prompt(scene, media_settings)
                        prompt_cache[_normalized_prompt_key(prompt)] = existing
                        unique_ai_assets.append(existing)
                        first_ai_asset = first_ai_asset or existing
                    if str(scene.get("generation_status")) != "completed":
                        self._store.update_scene_asset(
                            scene_id,
                            asset_id=str(existing["id"]),
                            generation_status="completed",
                            generation_error=None,
                        )
                    continue

            if visual_type == "manual_clip":
                raise MediaPipelineError(
                    "asset_generating",
                    f"Scene {order} memakai klip manual (manual_clip). Mode semi-auto "
                    "tersedia di Fase 5; gunakan produksi full auto atau ganti storyboard.",
                )

            if visual_type == "motion_graphic":
                started = time.monotonic()
                try:
                    graphic = render_motion_graphic(
                        scene,
                        position=order,
                        total=len(ordered),
                        settings=self._settings,
                        brand_name=media_settings.branding.name,
                    )
                except MotionGraphicError as exc:
                    self._store.update_scene_asset(
                        scene_id,
                        asset_id=None,
                        generation_status="failed",
                        generation_error=str(exc)[:1000],
                    )
                    raise MediaPipelineError(
                        "asset_generating",
                        f"Gagal membuat motion graphic scene {order}: {exc}. "
                        "Pastikan font tersedia (RENDER_FONT_PATH/fonts-liberation).",
                    ) from exc
                storage_key = (
                    f"jobs/{job_id}/assets/scene-{order:02d}-motion-{uuid.uuid4().hex[:8]}.png"
                )
                storage.put_bytes(storage_key, graphic.data, graphic.mime_type)
                asset = self._insert_asset(
                    job_id=job_id,
                    scene_id=scene_id,
                    asset_type="motion_graphic",
                    source="template",
                    storage_key=storage_key,
                    mime_type=graphic.mime_type,
                    size_bytes=len(graphic.data),
                    width=graphic.width,
                    height=graphic.height,
                    checksum=hashlib.sha256(graphic.data).hexdigest(),
                    license_info=graphic.license_info,
                    provider=graphic.provider,
                    metadata={
                        "template": graphic.template,
                        "headline": graphic.headline,
                        "scene_order": order,
                        "model": graphic.model,
                    },
                )
                self._store.update_scene_asset(
                    scene_id,
                    asset_id=str(asset["id"]),
                    generation_status="completed",
                    generation_error=None,
                )
                generated_motion += 1
                self._log(
                    job_id,
                    article_id,
                    stage="asset_generating",
                    level="info",
                    message=f"Motion graphic scene {order} dibuat",
                    details={
                        "scene_order": order,
                        "template": graphic.template,
                        "storage_key": storage_key,
                    },
                    provider="internal",
                    duration_ms=int((time.monotonic() - started) * 1000),
                )
                continue

            # AI image path
            prompt, negative = build_image_prompt(scene, media_settings)
            cache_key = _normalized_prompt_key(prompt)
            cached = prompt_cache.get(cache_key)
            if cached is not None and not sentence_visuals:
                self._store.update_scene_asset(
                    scene_id,
                    asset_id=str(cached["id"]),
                    generation_status="completed",
                    generation_error=None,
                )
                reused += 1
                self._log(
                    job_id,
                    article_id,
                    stage="asset_generating",
                    level="info",
                    message=f"Scene {order} memakai ulang gambar yang sama",
                    details={
                        "scene_order": order,
                        "reused_asset_id": str(cached["id"]),
                        "storage_key": cached["storage_key"],
                    },
                )
                continue
            if (
                not sentence_visuals
                and len(unique_ai_assets) >= max_unique_ai
                and first_ai_asset is not None
            ):
                self._store.update_scene_asset(
                    scene_id,
                    asset_id=str(first_ai_asset["id"]),
                    generation_status="completed",
                    generation_error=None,
                )
                reused += 1
                self._log(
                    job_id,
                    article_id,
                    stage="asset_generating",
                    level="info",
                    message=(
                        f"Batas {max_unique_ai} gambar unik tercapai; scene {order} "
                        "memakai ulang gambar pertama"
                    ),
                    details={"scene_order": order, "max_unique_ai": max_unique_ai},
                )
                continue

            providers = self._image_providers(media_settings)
            workers_used = self._daily_usage("workers_ai", "image")
            quota_exceeded = workers_used >= media_settings.daily_image_limit
            if quota_exceeded:
                providers = [p for p in providers if p.name != "workers_ai"]
            if not providers:
                message = (
                    f"Kuota gambar harian Workers AI ({media_settings.daily_image_limit}) "
                    "tercapai dan provider fallback tidak tersedia."
                    if quota_exceeded
                    else "Tidak ada provider gambar yang dikonfigurasi."
                )
                self._store.update_scene_asset(
                    scene_id,
                    asset_id=None,
                    generation_status="failed",
                    generation_error=message[:1000],
                )
                raise MediaPipelineError("asset_generating", message)

            started = time.monotonic()
            seed = deterministic_seed(f"{job_id}:{seed_salt}", order)
            provider_errors: list[str] = []
            try:
                image, provider_errors = generate_image_with_fallback(
                    providers,
                    prompt=prompt,
                    negative_prompt=negative,
                    width=media_settings.video.width,
                    height=media_settings.video.height,
                    seed=seed,
                    attempts_per_provider=2,
                    sleep=self._sleep,
                )
            except ImageGenerationError as exc:
                provider_errors = [part.strip() for part in str(exc).split(";") if part.strip()]
                message = (
                    f"Gagal membuat gambar AI scene {order} setelah retry dan fallback: {exc}. "
                    "Periksa CF_ACCOUNT_ID/CF_API_TOKEN atau koneksi AI Horde, "
                    "lalu regenerate video."
                )
                self._store.update_scene_asset(
                    scene_id,
                    asset_id=None,
                    generation_status="failed",
                    generation_error=message[:1000],
                )
                self._log(
                    job_id,
                    article_id,
                    stage="asset_generating",
                    level="error",
                    message=f"Gagal membuat gambar AI scene {order}",
                    details={"scene_order": order, "errors": provider_errors[-4:]},
                )
                raise MediaPipelineError("asset_generating", message) from exc

            storage_key = (
                f"jobs/{job_id}/assets/scene-{order:02d}-{image.provider}-"
                f"{uuid.uuid4().hex[:8]}.{_extension_for_image(image.mime_type)}"
            )
            storage.put_bytes(storage_key, image.data, image.mime_type)
            metadata = {
                "prompt": prompt,
                "negative_prompt": negative,
                "seed": image.seed,
                "scene_order": order,
                "style": media_settings.image_style,
                "model": image.model,
                "provider_errors": provider_errors[-4:],
                "requested_width": media_settings.video.width,
                "requested_height": media_settings.video.height,
            }
            asset = self._insert_asset(
                job_id=job_id,
                scene_id=scene_id,
                asset_type="ai_image",
                source="ai_generated",
                storage_key=storage_key,
                mime_type=image.mime_type,
                size_bytes=len(image.data),
                width=image.width,
                height=image.height,
                checksum=hashlib.sha256(image.data).hexdigest(),
                license_info=image.license_info,
                provider=image.provider,
                metadata=metadata,
            )
            self._store.update_scene_asset(
                scene_id,
                asset_id=str(asset["id"]),
                generation_status="completed",
                generation_error=None,
            )
            self._record_usage(
                provider=image.provider,
                usage_type="image",
                units=1,
                unit_label="image",
                job_id=job_id,
                metadata={
                    "model": image.model,
                    "scene_order": order,
                    "seed": image.seed,
                },
            )
            prompt_cache[cache_key] = asset
            unique_ai_assets.append(asset)
            first_ai_asset = first_ai_asset or asset
            generated_ai += 1
            self._log(
                job_id,
                article_id,
                stage="asset_generating",
                level="warning" if provider_errors else "info",
                message=f"Gambar AI scene {order} dibuat oleh {image.provider}",
                details={
                    "scene_order": order,
                    "provider": image.provider,
                    "model": image.model,
                    "seed": image.seed,
                    "storage_key": storage_key,
                    "fallback_used": bool(provider_errors),
                    "provider_errors": provider_errors[-4:],
                },
                provider=image.provider,
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        return {
            "scene_count": len(ordered),
            "generated_ai": generated_ai,
            "generated_motion": generated_motion,
            "reused": reused,
            "unique_assets": len(unique_ai_assets),
        }

    # -- audio / subtitle / music stage ---------------------------------
    def _tts_provider(self, media_settings: MediaSettings) -> TTSProvider:
        if self._tts_provider_override is not None:
            return self._tts_provider_override
        return build_tts_provider(self._settings, media_settings.tts)

    def _quota_fallback_tts(self, tts: TtsSettings) -> TTSProvider:
        if self._tts_provider_override is not None:
            return self._tts_provider_override
        if self._settings.piper_executable and self._settings.piper_model_path:
            return PiperTTSProvider(
                executable=self._settings.piper_executable,
                model_path=self._settings.piper_model_path,
                voice=tts.piper_voice,
            )
        raise MediaPipelineError(
            "audio_generating",
            "Kuota karakter TTS harian tercapai dan fallback Piper belum dikonfigurasi "
            "(set PIPER_EXECUTABLE dan PIPER_MODEL_PATH).",
        )

    def _synthesize_scene(
        self,
        *,
        provider: TTSProvider,
        text: str,
        tts: TtsSettings,
        destination_base: Path,
    ) -> tuple[TTSAudio, Path, dict[str, Any]]:
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                audio = provider.synthesize(text=text, voice=tts.voice, rate=tts.rate)
                audio_path = destination_base.with_suffix(
                    f".{_extension_for_audio(audio.mime_type)}"
                )
                audio_path.write_bytes(audio.data)
                validation = validate_audio_file(audio_path, min_duration_seconds=0.25)
                return audio, audio_path, validation
            except (TTSProviderError, AudioValidationError, OSError) as exc:
                last_error = exc
                logger.warning(
                    "TTS attempt failed",
                    extra={"attempt": attempt + 1, "error": str(exc)},
                )
                if attempt == 0:
                    self._sleep(0.4)
        raise TTSProviderError(str(last_error) if last_error else "TTS gagal")

    def _prepare_audio(
        self,
        *,
        job_id: str,
        article_id: str,
        article: Mapping[str, Any],
        script: Mapping[str, Any],
        media_settings: MediaSettings,
        scenes: list[dict[str, Any]],
        workdir: Path,
    ) -> dict[str, Any]:
        storage = self._storage()
        ordered = sorted(scenes, key=lambda item: int(item.get("scene_order") or 0))
        provider = self._tts_provider(media_settings)
        tts = media_settings.tts
        used_chars = self._daily_usage(None, "tts")
        limit_chars = media_settings.daily_tts_character_limit
        fallback_provider: TTSProvider | None = None

        scene_infos: list[dict[str, Any]] = []
        for scene in ordered:
            order = int(scene.get("scene_order") or 0)
            scene_id = str(scene["id"])
            text = str(scene.get("narration") or scene.get("subtitle_text") or "").strip()
            if not text:
                raise MediaPipelineError(
                    "audio_generating",
                    f"Scene {order} tidak memiliki narasi atau subtitle untuk di-TTS.",
                )
            active_provider = provider
            if used_chars + len(text) > limit_chars:
                if fallback_provider is None:
                    fallback_provider = self._quota_fallback_tts(tts)
                active_provider = fallback_provider
            destination_base = workdir / f"scene-{order:02d}"
            started = time.monotonic()
            try:
                audio, audio_path, validation = self._synthesize_scene(
                    provider=active_provider,
                    text=text,
                    tts=tts,
                    destination_base=destination_base,
                )
            except (TTSProviderError, AudioValidationError) as exc:
                raise MediaPipelineError(
                    "audio_generating",
                    f"Gagal membuat voice-over scene {order}: {exc}. Periksa koneksi Edge TTS "
                    "atau konfigurasi fallback Piper, lalu regenerate video.",
                ) from exc
            used_chars += len(text)
            duration = float(validation["duration_seconds"])
            boundaries = ensure_word_timings(audio.boundaries, text, duration)
            voice_used = str(audio.license_info.get("voice") or tts.voice)
            self._record_usage(
                provider=audio.provider,
                usage_type="tts",
                units=len(text),
                unit_label="characters",
                job_id=job_id,
                metadata={
                    "model": audio.model,
                    "voice": voice_used,
                    "rate": tts.rate,
                    "scene_order": order,
                },
            )
            scene_infos.append(
                {
                    "scene_id": scene_id,
                    "scene_order": order,
                    "provider": audio.provider,
                    "model": audio.model,
                    "mime_type": audio.mime_type,
                    "voice": voice_used,
                    "rate": tts.rate,
                    "license_info": audio.license_info,
                    "audio_path": audio_path,
                    "audio_duration_seconds": round(duration, 3),
                    "mean_volume_db": validation["mean_volume_db"],
                    "peak_volume_db": validation["peak_volume_db"],
                    "char_count": len(text),
                    "boundaries": [item.to_dict() for item in boundaries],
                    "synthesized_at_start": time.monotonic(),
                    "duration_ms": int((time.monotonic() - started) * 1000),
                }
            )
            self._log(
                job_id,
                article_id,
                stage="audio_generating",
                level="info",
                message=f"Voice-over scene {order} dibuat ({audio.provider})",
                details={
                    "scene_order": order,
                    "provider": audio.provider,
                    "model": audio.model,
                    "voice": voice_used,
                    "rate": tts.rate,
                    "audio_duration_seconds": round(duration, 3),
                    "characters": len(text),
                    "word_boundaries": len(boundaries),
                },
                provider=audio.provider,
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        slots = compute_timeline(
            [
                (info["scene_id"], info["scene_order"], info["audio_duration_seconds"])
                for info in scene_infos
            ],
            min_total_seconds=media_settings.video.duration_min_seconds,
            max_total_seconds=media_settings.video.duration_max_seconds,
            pad_to_minimum=script.get("prompt_version") != "v2",
        )
        self._store.update_scene_timeline(
            job_id,
            [
                {
                    "scene_id": slot.scene_id,
                    "start_seconds": slot.start_seconds,
                    "duration_seconds": slot.duration_seconds,
                }
                for slot in slots
            ],
        )
        slot_by_order = {slot.scene_order: slot for slot in slots}
        timeline_duration = round(sum(slot.duration_seconds for slot in slots), 2)

        global_words: list[dict[str, Any]] = []
        narration_end = 0.0
        scenes_for_ass: list[dict[str, Any]] = []
        voiceover_scenes: list[dict[str, Any]] = []
        for info in scene_infos:
            slot = slot_by_order[info["scene_order"]]
            offset = slot.start_seconds
            local_words = info["boundaries"]
            if not local_words:
                local_words = [
                    item.to_dict()
                    for item in derive_word_timings(
                        str(
                            next(
                                (
                                    scene.get("narration") or scene.get("subtitle_text") or ""
                                    for scene in ordered
                                    if str(scene["id"]) == info["scene_id"]
                                ),
                                "",
                            )
                        ),
                        0.05,
                        max(0.1, info["audio_duration_seconds"] - 0.05),
                    )
                ]
            global_scene_words = []
            for word in local_words:
                start = round(offset + float(word["start"]), 3)
                end = round(offset + min(float(word["end"]), info["audio_duration_seconds"]), 3)
                if end <= start:
                    end = round(start + 0.05, 3)
                global_words.append({"text": word["text"], "start": start, "end": end})
                global_scene_words.append({"text": word["text"], "start": start, "end": end})
            narration_end = max(narration_end, offset + info["audio_duration_seconds"])
            scene_row = next(scene for scene in ordered if str(scene["id"]) == info["scene_id"])
            scenes_for_ass.append(
                {
                    "scene_order": info["scene_order"],
                    "narration": scene_row.get("narration"),
                    "subtitle_text": scene_row.get("subtitle_text"),
                    "start_seconds": slot.start_seconds,
                    "duration_seconds": slot.duration_seconds,
                }
            )
            voiceover_scenes.append(
                {
                    "scene_id": info["scene_id"],
                    "scene_order": info["scene_order"],
                    "provider": info["provider"],
                    "model": info["model"],
                    "voice": info["voice"],
                    "rate": info["rate"],
                    "audio_duration_seconds": info["audio_duration_seconds"],
                    "scene_start_seconds": slot.start_seconds,
                    "scene_duration_seconds": slot.duration_seconds,
                    "char_count": info["char_count"],
                    "mean_volume_db": info["mean_volume_db"],
                    "peak_volume_db": info["peak_volume_db"],
                    "license_info": info["license_info"],
                    "boundaries": global_scene_words,
                }
            )

        cues: list[SubtitleCue] = build_cues(
            global_words,
            max_chars_per_line=media_settings.subtitle.max_chars_per_line,
            max_lines=media_settings.subtitle.max_lines,
            max_cue_seconds=media_settings.subtitle.max_cue_seconds,
        )
        if not cues:
            raise MediaPipelineError(
                "audio_generating",
                "Tidak ada cue subtitle yang bisa dibuat dari timestamp TTS.",
            )
        subtitle_validation = validate_subtitles(
            cues,
            timeline_duration=timeline_duration,
            narration_end_seconds=round(narration_end, 3),
        )
        if not subtitle_validation["ok"]:
            raise MediaPipelineError(
                "audio_generating",
                "Validasi subtitle gagal: " + "; ".join(subtitle_validation["issues"]),
            )

        srt_text = render_srt(cues)
        ass_text = render_ass(
            cues,
            subtitle=media_settings.subtitle,
            branding=media_settings.branding,
            scenes=scenes_for_ass,
            video_width=media_settings.video.width,
            video_height=media_settings.video.height,
        )
        subtitle_license = {
            "name": "Subtitle generated from TTS word boundaries",
            "provider": "internal",
            "license": "Generated in-worker, no external asset",
        }
        srt_key = f"jobs/{job_id}/subtitles/subtitles-{uuid.uuid4().hex[:8]}.srt"
        ass_key = f"jobs/{job_id}/subtitles/subtitles-{uuid.uuid4().hex[:8]}.ass"
        srt_bytes = srt_text.encode("utf-8")
        ass_bytes = ass_text.encode("utf-8")
        storage.put_bytes(srt_key, srt_bytes, "application/x-subrip; charset=utf-8")
        storage.put_bytes(ass_key, ass_bytes, "text/x-ssa; charset=utf-8")
        self._insert_asset(
            job_id=job_id,
            scene_id=None,
            asset_type="subtitle",
            source="template",
            storage_key=srt_key,
            mime_type="application/x-subrip",
            size_bytes=len(srt_bytes),
            checksum=hashlib.sha256(srt_bytes).hexdigest(),
            license_info=subtitle_license,
            provider="internal",
            metadata={
                "format": "srt",
                "cue_count": len(cues),
                "cues": [cue.to_dict() for cue in cues],
                "timeline_duration_seconds": timeline_duration,
                "narration_end_seconds": round(narration_end, 3),
            },
        )
        self._insert_asset(
            job_id=job_id,
            scene_id=None,
            asset_type="subtitle",
            source="template",
            storage_key=ass_key,
            mime_type="text/x-ssa",
            size_bytes=len(ass_bytes),
            checksum=hashlib.sha256(ass_bytes).hexdigest(),
            license_info=subtitle_license,
            provider="internal",
            metadata={
                "format": "ass",
                "cue_count": len(cues),
                "timeline_duration_seconds": timeline_duration,
            },
        )

        voiceover_path = workdir / "voiceover.m4a"
        try:
            voiceover_duration = concat_voiceover(
                [
                    (info["audio_path"], slot_by_order[info["scene_order"]].duration_seconds)
                    for info in scene_infos
                ],
                voiceover_path,
                sample_rate=media_settings.video.audio_sample_rate_hz,
                bitrate_kbps=media_settings.video.audio_bitrate_kbps,
            )
        except AudioValidationError as exc:
            raise MediaPipelineError(
                "audio_generating", f"Gagal menggabungkan voice-over: {exc}"
            ) from exc
        voiceover_bytes = voiceover_path.read_bytes()
        providers_used = sorted({info["provider"] for info in scene_infos})
        voiceover_key = f"jobs/{job_id}/audio/voiceover-{uuid.uuid4().hex[:8]}.m4a"
        storage.put_bytes(voiceover_key, voiceover_bytes, "audio/mp4")
        voiceover_asset = self._insert_asset(
            job_id=job_id,
            scene_id=None,
            asset_type="voiceover",
            source="ai_generated",
            storage_key=voiceover_key,
            mime_type="audio/mp4",
            size_bytes=len(voiceover_bytes),
            duration_seconds=round(voiceover_duration, 2),
            checksum=hashlib.sha256(voiceover_bytes).hexdigest(),
            license_info={
                "name": "AI voice-over narration",
                "provider": "+".join(providers_used),
                "voices": sorted({info["voice"] for info in scene_infos}),
                "license": "Provider-specific TTS terms; see per-scene license_info",
                "ai_generated": True,
            },
            provider="+".join(providers_used),
            metadata={
                "duration_seconds": round(voiceover_duration, 3),
                "timeline_duration_seconds": timeline_duration,
                "narration_end_seconds": round(min(narration_end, timeline_duration), 3),
                "voice": tts.voice,
                "language": tts.language,
                "rate": tts.rate,
                "sample_rate": media_settings.video.audio_sample_rate_hz,
                "scene_count": len(scene_infos),
                "scenes": voiceover_scenes,
                "cues": [cue.to_dict() for cue in cues],
                "word_boundaries": global_words,
            },
        )

        music_summary: dict[str, Any] = {}
        try:
            music = prepare_music(
                job_id,
                media_settings,
                self._settings,
                duration_seconds=timeline_duration,
                workdir=workdir / "music",
                http=self._http,
            )
        except (MusicError, MediaToolError) as exc:
            raise MediaPipelineError(
                "audio_generating", f"Gagal menyiapkan musik latar: {exc}"
            ) from exc
        from condend_worker.media.probe import probe_media

        music_probe = probe_media(music.path)
        music_duration = float(music_probe.get("duration_seconds") or 0.0)
        music_bytes = music.path.read_bytes()
        music_ext = music.path.suffix.lstrip(".") or "mp3"
        music_key = f"jobs/{job_id}/audio/music-{uuid.uuid4().hex[:8]}.{music_ext}"
        storage.put_bytes(music_key, music_bytes, music.mime_type)
        is_generated = music.provider in {"generated", "internal"}
        music_asset = self._insert_asset(
            job_id=job_id,
            scene_id=None,
            asset_type="music",
            source="template" if is_generated else "stock_music",
            storage_key=music_key,
            mime_type=music.mime_type,
            size_bytes=len(music_bytes),
            duration_seconds=round(music_duration, 2) if music_duration > 0 else None,
            checksum=hashlib.sha256(music_bytes).hexdigest(),
            license_info=music.license_info,
            provider=music.provider,
            metadata={
                "title": music.title,
                "generated_fallback": is_generated,
                "volume_db": media_settings.music.volume_db,
            },
        )
        if not is_generated:
            self._record_usage(
                provider=music.provider,
                usage_type="music",
                units=1,
                unit_label="track",
                job_id=job_id,
                metadata={"title": music.title, "url": music.license_info.get("url")},
            )
        music_summary = {
            "provider": music.provider,
            "title": music.title,
            "duration_seconds": round(music_duration, 2),
            "generated_fallback": is_generated,
            "asset_id": str(music_asset["id"]),
        }
        self._log(
            job_id,
            article_id,
            stage="audio_generating",
            level="info",
            message=f"Musik latar siap ({music.provider}: {music.title})",
            details={
                "provider": music.provider,
                "title": music.title,
                "generated_fallback": is_generated,
                "license": music.license_info,
                "storage_key": music_key,
            },
            provider=music.provider,
        )

        self._log(
            job_id,
            article_id,
            stage="audio_generating",
            level="info",
            message="Voice-over, subtitle, dan musik latar selesai",
            details={
                "timeline_duration_seconds": timeline_duration,
                "narration_end_seconds": round(narration_end, 3),
                "cue_count": len(cues),
                "voiceover_asset_id": str(voiceover_asset["id"]),
                "tts_providers": providers_used,
                "music": music_summary,
            },
            provider="+".join(providers_used),
        )
        return {
            "timeline_duration_seconds": timeline_duration,
            "narration_end_seconds": round(narration_end, 3),
            "cue_count": len(cues),
            "scene_count": len(scene_infos),
            "voiceover_key": voiceover_key,
            "srt_key": srt_key,
            "ass_key": ass_key,
            "music_key": music_key,
            "tts_providers": providers_used,
            "music": music_summary,
        }


__all__ = [
    "MediaPipeline",
    "MediaPipelineError",
    "StageLeaseLostError",
    "TimelineSlot",
    "compute_timeline",
]
