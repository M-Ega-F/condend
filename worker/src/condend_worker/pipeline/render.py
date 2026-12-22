from __future__ import annotations

import logging
import shutil
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

from condend_worker.config import Settings
from condend_worker.media.composer import RenderInputs, SceneRenderInput, VideoComposer
from condend_worker.media.config import MediaSettings
from condend_worker.media.probe import MediaToolError, probe_media, require_tool
from condend_worker.media.qc import QCInputs, QCResult, run_quality_checks
from condend_worker.media.subtitles import SubtitleCue
from condend_worker.reliability import schedule_or_fail
from condend_worker.runner import LeaseKeeper
from condend_worker.storage import ObjectStorage, StorageError, build_storage

logger = logging.getLogger(__name__)

QC_CALLABLE = Callable[[QCInputs], QCResult]


class RenderError(Exception):
    """Raised when the render job cannot compose or upload a video."""


@dataclass
class LoadedRenderAssets:
    scenes: list[SceneRenderInput]
    voiceover_path: Path
    music_path: Path
    ass_path: Path
    srt_text: str
    voiceover_metadata: dict[str, Any]
    music_metadata: dict[str, Any]
    subtitle_metadata: dict[str, Any]
    visual_asset_keys: list[str]
    cues: list[SubtitleCue]


def _extension_from_key_or_mime(key: str, mime_type: str | None, default: str) -> str:
    suffix = Path(key).suffix.lstrip(".")
    if suffix and len(suffix) <= 5:
        return suffix
    mapping = {
        "video/mp4": "mp4",
        "video/quicktime": "mov",
        "video/webm": "webm",
        "image/jpeg": "jpg",
        "image/png": "png",
        "image/webp": "webp",
        "audio/mp4": "m4a",
        "audio/mpeg": "mp3",
        "audio/wav": "wav",
        "text/x-ssa": "ass",
        "application/x-subrip": "srt",
    }
    return mapping.get((mime_type or "").lower(), default)


def _latest_ready(assets: Sequence[Mapping[str, Any]], **filters: Any) -> dict[str, Any] | None:
    matches: list[dict[str, Any]] = []
    for asset in assets:
        if str(asset.get("status")) != "ready":
            continue
        ok = True
        for key, value in filters.items():
            if key == "metadata_format":
                metadata = asset.get("metadata") or {}
                if not isinstance(metadata, Mapping) or metadata.get("format") != value:
                    ok = False
                    break
            elif str(asset.get(key) or "") != str(value):
                ok = False
                break
        if ok:
            matches.append(dict(asset))
    if not matches:
        return None
    matches.sort(key=lambda item: str(item.get("created_at") or ""))
    return matches[-1]


def _parse_cues_from_metadata(metadata: Mapping[str, Any]) -> list[SubtitleCue]:
    raw = metadata.get("cues")
    if not isinstance(raw, list):
        return []
    cues: list[SubtitleCue] = []
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        text = str(item.get("text") or "")
        if not text.strip():
            continue
        cues.append(
            SubtitleCue(
                start=float(item.get("start") or 0.0),
                end=float(item.get("end") or 0.0),
                lines=tuple(line for line in text.split("\n") if line.strip()),
            )
        )
    return cues


def load_render_assets(
    store: Any,
    storage: ObjectStorage,
    *,
    job_id: str,
    scenes: Sequence[Mapping[str, Any]],
    media_settings: MediaSettings,
    workdir: Path,
) -> LoadedRenderAssets:
    assets = [dict(item) for item in store.get_job_assets(job_id)]
    voiceover = _latest_ready(assets, type="voiceover")
    music = _latest_ready(assets, type="music")
    subtitle_ass = _latest_ready(assets, type="subtitle", metadata_format="ass")
    subtitle_srt = _latest_ready(assets, type="subtitle", metadata_format="srt")
    missing = [
        name
        for name, item in (
            ("voiceover", voiceover),
            ("musik", music),
            ("subtitle ASS", subtitle_ass),
            ("subtitle SRT", subtitle_srt),
        )
        if item is None
    ]
    if missing:
        raise RenderError(
            "Aset media belum lengkap ("
            + ", ".join(missing)
            + "). Jalankan/nunggu tahap audio_generating selesai lalu render ulang."
        )

    scene_dir = workdir / "scenes"
    scene_dir.mkdir(parents=True, exist_ok=True)
    ordered = sorted(scenes, key=lambda item: int(item.get("scene_order") or 0))
    render_scenes: list[SceneRenderInput] = []
    visual_keys: list[str] = []
    cumulative = 0.0
    for scene in ordered:
        order = int(scene.get("scene_order") or 0)
        asset_id = scene.get("asset_id")
        if not asset_id:
            raise RenderError(f"Scene {order} belum memiliki aset visual.")
        asset = store.get_media_asset(str(asset_id))
        if asset is None or str(asset.get("status")) != "ready":
            raise RenderError(f"Aset visual scene {order} tidak ditemukan atau belum siap.")
        key = str(asset["storage_key"])
        mime_type = str(asset.get("mime_type") or "")
        is_video = str(asset.get("type") or "") == "manual_clip" or mime_type.startswith(
            "video/"
        )
        extension = _extension_from_key_or_mime(
            key, mime_type, "mp4" if is_video else "png"
        )
        target = scene_dir / f"scene-{order:02d}.{extension}"
        try:
            storage.download_file(key, target)
        except StorageError as exc:
            raise RenderError(f"Gagal mengunduh aset scene {order}: {exc}") from exc
        source_duration: float | None = None
        if is_video:
            try:
                probe = probe_media(target)
            except MediaToolError as exc:
                raise RenderError(f"Klip manual scene {order} korup: {exc}") from exc
            if not probe.get("has_video"):
                raise RenderError(f"Klip manual scene {order} tidak memiliki stream video.")
            source_duration = float(probe.get("duration_seconds") or 0) or None
            if source_duration is None:
                raise RenderError(f"Durasi klip manual scene {order} tidak terbaca.")
        elif extension in {"png", "jpg", "jpeg", "webp"}:
            try:
                with Image.open(target) as image:
                    image.verify()
            except Exception as exc:
                raise RenderError(f"Gambar scene {order} korup: {exc}") from exc
        start_seconds = scene.get("start_seconds")
        if start_seconds is None:
            start_seconds = cumulative
        duration_seconds = float(scene.get("duration_seconds") or 0)
        if duration_seconds <= 0:
            raise RenderError(f"Scene {order} memiliki durasi tidak valid.")
        if is_video and source_duration is not None and source_duration < duration_seconds * 0.85:
            raise RenderError(
                f"Klip manual scene {order} ({source_duration:.2f} detik) lebih pendek dari "
                f"85% durasi scene ({duration_seconds:.2f} detik). Unggah klip yang lebih panjang "
                "lalu jalankan ulang produksi."
            )
        cumulative = round(cumulative + duration_seconds, 2)
        visual_keys.append(key)
        render_scenes.append(
            SceneRenderInput(
                scene_order=order,
                duration_seconds=duration_seconds,
                start_seconds=float(start_seconds),
                visual_path=target,
                motion_preset=str(scene.get("motion_preset") or "ken_burns"),
                transition=str(scene.get("transition") or "fade"),
                visual_type=str(scene.get("visual_type") or "ai_image"),
                subtitle_text=scene.get("subtitle_text"),
                narration=scene.get("narration"),
                is_video=is_video,
                source_duration_seconds=source_duration,
            )
        )

    voiceover_path = workdir / (
        "voiceover."
        + _extension_from_key_or_mime(
            str(voiceover["storage_key"]), voiceover.get("mime_type"), "m4a"
        )
    )
    music_path = workdir / (
        "music."
        + _extension_from_key_or_mime(str(music["storage_key"]), music.get("mime_type"), "mp3")
    )
    ass_path = workdir / "subtitle.ass"
    srt_path = workdir / "subtitle.srt"
    try:
        storage.download_file(str(voiceover["storage_key"]), voiceover_path)
        storage.download_file(str(music["storage_key"]), music_path)
        storage.download_file(str(subtitle_ass["storage_key"]), ass_path)
        storage.download_file(str(subtitle_srt["storage_key"]), srt_path)
    except StorageError as exc:
        raise RenderError(f"Gagal mengunduh aset audio/subtitle: {exc}") from exc
    srt_text = srt_path.read_text(encoding="utf-8", errors="replace")
    voiceover_metadata = dict(voiceover.get("metadata") or {})
    cues = _parse_cues_from_metadata(voiceover_metadata)
    if not cues:
        cues = _parse_cues_from_metadata(subtitle_srt.get("metadata") or {})
    return LoadedRenderAssets(
        scenes=render_scenes,
        voiceover_path=voiceover_path,
        music_path=music_path,
        ass_path=ass_path,
        srt_text=srt_text,
        voiceover_metadata=voiceover_metadata,
        music_metadata=dict(music.get("metadata") or {}),
        subtitle_metadata=dict(subtitle_srt.get("metadata") or {}),
        visual_asset_keys=visual_keys,
        cues=cues,
    )


class RenderProcessor:
    """One-off render worker: compose, QC, upload, and record the final video."""

    def __init__(
        self,
        store: Any,
        settings: Settings,
        worker_id: str,
        *,
        storage: ObjectStorage | None = None,
        composer: VideoComposer | None = None,
        qc_runner: QC_CALLABLE = run_quality_checks,
    ) -> None:
        self._store = store
        self._settings = settings
        self._worker_id = worker_id
        self._storage_override = storage
        self._composer = composer or VideoComposer(settings)
        self._qc_runner = qc_runner

    def _storage(self) -> ObjectStorage:
        if self._storage_override is not None:
            return self._storage_override
        return build_storage(self._settings)

    def _log(
        self,
        job_id: str,
        article_id: str | None,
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

    def _set_stage(self, job_id: str, *, status: str, stage: str, progress: int) -> bool:
        return bool(
            self._store.set_job_status(
                job_id,
                self._worker_id,
                status=status,
                stage=stage,
                progress=progress,
            )
        )

    def process(self, job: Mapping[str, Any]) -> bool:
        job_id = str(job["id"])
        raw_article_id = job.get("article_id")
        if not raw_article_id:
            logger.error("render job has no article", extra={"job_id": job_id})
            return False
        article_id = str(raw_article_id)
        stage = "rendering"
        lease = LeaseKeeper(
            self._store,
            job_id=job_id,
            worker_id=self._worker_id,
            lease_seconds=self._settings.render_lease_seconds,
            interval_seconds=self._settings.worker_heartbeat_interval_seconds,
        )
        lease.start()
        workdir = Path(tempfile.mkdtemp(prefix="condend-render-"))
        started = time.monotonic()
        try:
            storage = self._storage()
            try:
                controls = self._store.get_production_controls()
            except Exception:
                logger.exception("failed to read production controls", extra={"job_id": job_id})
                controls = {}
            if bool(controls.get("kill_switch")):
                self._record_failure(job, article_id, stage, "Kill switch aktif", pause=True)
                return False
            if not self._set_stage(job_id, status="rendering", stage="rendering", progress=8):
                return False
            article = self._store.get_article(article_id)
            if article is None:
                raise RenderError(f"Artikel {article_id} tidak ditemukan.")
            script = self._store.get_latest_script(article_id)
            if script is None:
                raise RenderError("Script tidak ditemukan untuk artikel ini.")
            scenes = self._store.get_scenes(job_id)
            if not scenes:
                raise RenderError("Storyboard tidak ditemukan untuk job ini.")
            media_row = self._store.get_media_settings_row()
            media_settings = MediaSettings.from_row(media_row)
            self._log(
                job_id,
                article_id,
                stage="rendering",
                level="info",
                message="Render job mulai menyusun video",
                details={"scene_count": len(scenes), "worker_id": self._worker_id},
            )
            loaded = load_render_assets(
                self._store,
                storage,
                job_id=job_id,
                scenes=scenes,
                media_settings=media_settings,
                workdir=workdir,
            )
            timeline_duration = round(
                sum(
                    scene.duration_seconds
                    for scene in sorted(loaded.scenes, key=lambda item: item.scene_order)
                ),
                2,
            )
            if timeline_duration <= 0:
                raise RenderError("Durasi timeline video tidak valid.")
            compose_started = time.monotonic()
            try:
                composer = self._composer
                render_output = composer.compose(
                    RenderInputs(
                        scenes=loaded.scenes,
                        voiceover_path=loaded.voiceover_path,
                        music_path=loaded.music_path,
                        ass_path=loaded.ass_path,
                        output_path=workdir / "final.mp4",
                        thumbnail_path=workdir / "thumbnail.jpg",
                        duration_seconds=timeline_duration,
                        media_settings=media_settings,
                        subtitle_burn_in=media_settings.subtitle.burn_in,
                        fonts_dir=self._settings.render_fonts_dir,
                    )
                )
            except MediaToolError as exc:
                raise RenderError(f"Komposisi ffmpeg gagal: {exc}") from exc
            render_ms = int((time.monotonic() - compose_started) * 1000)
            self._log(
                job_id,
                article_id,
                stage="rendering",
                level="info",
                message="Komposisi video selesai",
                details={
                    "duration_seconds": timeline_duration,
                    "output_bytes": render_output.video_path.stat().st_size,
                    "scene_count": len(loaded.scenes),
                },
                provider="ffmpeg",
                duration_ms=render_ms,
            )

            stage = "quality_check"
            if not self._set_stage(
                job_id, status="quality_check", stage="quality_check", progress=90
            ):
                return False
            self._log(
                job_id,
                article_id,
                stage="quality_check",
                level="info",
                message="Menjalankan quality control ffprobe",
            )
            scene_dicts = []
            for scene in sorted(scenes, key=lambda item: int(item.get("scene_order") or 0)):
                enriched = dict(scene)
                enriched["duration_seconds"] = float(enriched.get("duration_seconds") or 0)
                enriched["start_seconds"] = float(enriched.get("start_seconds") or 0)
                scene_dicts.append(enriched)
            qc_inputs = QCInputs(
                video_path=render_output.video_path,
                thumbnail_path=render_output.thumbnail_path,
                ass_path=loaded.ass_path,
                srt_text=loaded.srt_text,
                voiceover_path=loaded.voiceover_path,
                scenes=scene_dicts,
                cues=loaded.cues,
                media_settings=media_settings,
                script_text=str(script.get("full_text") or ""),
                article_text=str(
                    article.get("full_content")
                    or article.get("description")
                    or article.get("title")
                    or ""
                ),
                voiceover_metadata=loaded.voiceover_metadata,
                visual_asset_keys=loaded.visual_asset_keys,
                timeline_duration_seconds=timeline_duration,
            )
            qc_started = time.monotonic()
            qc_result = self._qc_runner(qc_inputs)
            qc_ms = int((time.monotonic() - qc_started) * 1000)
            self._log(
                job_id,
                article_id,
                stage="quality_check",
                level="info" if qc_result.passed else "error",
                message=(
                    "Semua pemeriksaan QC lulus"
                    if qc_result.passed
                    else "QC video gagal: " + ", ".join(c.id for c in qc_result.failed_checks)
                ),
                details={
                    "passed": qc_result.passed,
                    "summary": qc_result.to_details()["summary"],
                    "failed_checks": [c.to_dict() for c in qc_result.failed_checks],
                },
                provider="ffprobe",
                duration_ms=qc_ms,
            )
            if not qc_result.passed:
                self._store.upsert_generated_video(
                    job_id=job_id,
                    article_id=article_id,
                    storage_key=None,
                    thumbnail_key=None,
                    subtitle_key=None,
                    duration_seconds=qc_result.probe.get("duration_seconds"),
                    width=qc_result.probe.get("width"),
                    height=qc_result.probe.get("height"),
                    fps=(
                        round(float(qc_result.probe["fps"])) if qc_result.probe.get("fps") else None
                    ),
                    file_size_bytes=qc_result.probe.get("size_bytes"),
                    qc_status="failed",
                    qc_details=qc_result.to_details(),
                )
                self._store.fail_job(
                    job_id,
                    self._worker_id,
                    stage="quality_check",
                    error=qc_result.error_message,
                )
                return False

            duration = qc_result.probe.get("duration_seconds") or timeline_duration
            width = int(qc_result.probe.get("width") or media_settings.video.width)
            height = int(qc_result.probe.get("height") or media_settings.video.height)
            fps_value = qc_result.probe.get("fps") or media_settings.video.fps
            fps = round(float(fps_value))
            file_size = int(
                qc_result.probe.get("size_bytes") or render_output.video_path.stat().st_size
            )
            video_key = f"videos/{article_id}/{job_id}.mp4"
            thumbnail_key = f"videos/{article_id}/{job_id}.jpg"
            subtitle_key = f"videos/{article_id}/{job_id}.srt"
            srt_bytes = loaded.srt_text.encode("utf-8")
            upload_started = time.monotonic()
            storage.put_file(video_key, render_output.video_path, "video/mp4")
            storage.put_file(thumbnail_key, render_output.thumbnail_path, "image/jpeg")
            storage.put_bytes(subtitle_key, srt_bytes, "application/x-subrip; charset=utf-8")
            self._log(
                job_id,
                article_id,
                stage="upload",
                level="info",
                message="Video, thumbnail, dan SRT diunggah ke storage",
                details={
                    "storage_key": video_key,
                    "thumbnail_key": thumbnail_key,
                    "subtitle_key": subtitle_key,
                    "file_size_bytes": file_size,
                },
                provider="r2",
                duration_ms=int((time.monotonic() - upload_started) * 1000),
            )
            try:
                self._store.insert_media_asset(
                    job_id=job_id,
                    scene_id=None,
                    asset_type="thumbnail",
                    source="template",
                    storage_key=thumbnail_key,
                    mime_type="image/jpeg",
                    size_bytes=int(render_output.thumbnail_path.stat().st_size),
                    width=540,
                    height=960,
                    provider="ffmpeg",
                    license_info={
                        "name": "Video thumbnail frame",
                        "provider": "internal",
                        "license": "Derived from the generated video",
                    },
                    metadata={"source": "final video frame", "storage_key": thumbnail_key},
                )
            except Exception:
                logger.exception("failed to record thumbnail asset", extra={"job_id": job_id})
            self._store.upsert_generated_video(
                job_id=job_id,
                article_id=article_id,
                storage_key=video_key,
                thumbnail_key=thumbnail_key,
                subtitle_key=subtitle_key,
                duration_seconds=round(float(duration), 2),
                width=width,
                height=height,
                fps=fps,
                file_size_bytes=file_size,
                qc_status="passed",
                qc_details=qc_result.to_details(),
            )
            if not self._store.complete_job(job_id, self._worker_id, stage="completed"):
                logger.warning("lease lost before completing render job", extra={"job_id": job_id})
                return False
            try:
                self._store.record_provider_usage(
                    provider="northflank",
                    usage_type="render",
                    units=round(time.monotonic() - started, 1),
                    unit_label="seconds",
                    job_id=job_id,
                    metadata={
                        "duration_seconds": round(float(duration), 2),
                        "width": width,
                        "height": height,
                        "fps": fps,
                    },
                )
            except Exception:
                logger.exception("failed to record render usage", extra={"job_id": job_id})
            self._log(
                job_id,
                article_id,
                stage="completed",
                level="info",
                message="Video selesai dirender dan masuk library",
                details={
                    "storage_key": video_key,
                    "duration_seconds": round(float(duration), 2),
                    "width": width,
                    "height": height,
                    "fps": fps,
                    "file_size_bytes": file_size,
                    "total_duration_ms": int((time.monotonic() - started) * 1000),
                },
                provider="ffmpeg",
                duration_ms=int((time.monotonic() - started) * 1000),
            )
            return True
        except RenderError as exc:
            logger.error(
                "render job failed",
                extra={"job_id": job_id, "stage": stage, "error": str(exc)},
            )
            self._record_failure(job, article_id, stage, str(exc))
            return False
        except StorageError as exc:
            logger.error(
                "render job storage failure",
                extra={"job_id": job_id, "stage": stage, "error": str(exc)},
            )
            self._record_failure(job, article_id, stage, f"Storage gagal: {exc}")
            return False
        except Exception as exc:
            logger.exception(
                "render job crashed",
                extra={"job_id": job_id, "stage": stage},
            )
            self._record_failure(job, article_id, stage, f"{type(exc).__name__}: {exc}")
            return False
        finally:
            lease.stop()
            shutil.rmtree(workdir, ignore_errors=True)

    def _record_failure(
        self,
        job: Mapping[str, Any],
        article_id: str,
        stage: str,
        message: str,
        *,
        pause: bool = False,
    ) -> None:
        job_id = str(job["id"])
        try:
            outcome = schedule_or_fail(
                self._store,
                job,
                self._worker_id,
                stage=stage,
                error=f"{message} (dapat di-regenerate)",
                pause=pause,
            )
            self._log(
                job_id,
                article_id,
                stage=stage,
                level="warning" if outcome == "retry" else "error",
                message=(
                    "Render job gagal sementara; dijadwalkan ulang dengan backoff"
                    if outcome == "retry"
                    else "Render job gagal"
                ),
                details={"worker_id": self._worker_id, "error": message},
            )
        except Exception:
            logger.exception("failed to record render failure", extra={"job_id": job_id})

    def drain(self, *, max_jobs: int = 50) -> int:
        processed = 0
        for _ in range(max_jobs):
            job = self._store.claim_next_render_job(
                self._worker_id, self._settings.render_lease_seconds
            )
            if job is None:
                break
            logger.info(
                "claimed render job",
                extra={"job_id": str(job["id"]), "status": job.get("status")},
            )
            self.process(job)
            processed += 1
        return processed

    def run_once(self) -> bool:
        job = self._store.claim_next_render_job(
            self._worker_id, self._settings.render_lease_seconds
        )
        if job is None:
            return False
        return self.process(job)


def _check_tools() -> None:
    require_tool("ffmpeg")
    require_tool("ffprobe")


def claim_specific_render_job(store: Any, settings: Settings, job_id: str) -> dict[str, Any] | None:
    """Wait for a render slot while the requested job remains in the render queue."""
    deadline = time.monotonic() + 35 * 60
    while True:
        job = store.claim_next_render_job(settings.worker_id, settings.render_lease_seconds, job_id)
        if job is not None:
            return job
        if store.get_render_job_status(job_id) not in ("rendering", "quality_check"):
            return None
        if time.monotonic() >= deadline:
            raise RenderError("timed out waiting for a render slot")
        time.sleep(10)


def run(settings: Settings, *, once: bool = False, job_id: str | None = None) -> int:
    """Run a one-off render job, a specific job, or drain the render queue."""
    from condend_worker.store import PostgresJobStore, create_pool

    try:
        _check_tools()
    except MediaToolError as exc:
        logger.error("render tools missing", extra={"error": str(exc)})
        return 2
    pool = create_pool(settings)
    try:
        store = PostgresJobStore(pool)
        storage = build_storage(settings)
        processor = RenderProcessor(store, settings, settings.worker_id, storage=storage)
        if job_id:
            try:
                job = claim_specific_render_job(store, settings, job_id)
            except RenderError as exc:
                logger.error("render slot unavailable", extra={"job_id": job_id, "error": str(exc)})
                return 1
            if job is None:
                logger.info("render job not claimable", extra={"job_id": job_id})
                return 0
            return 0 if processor.process(job) else 1
        processed = (1 if processor.run_once() else 0) if once else processor.drain()
        logger.info("render job finished", extra={"processed_jobs": processed})
        return 0
    finally:
        pool.close()


__all__ = [
    "LoadedRenderAssets",
    "RenderError",
    "RenderProcessor",
    "load_render_assets",
    "run",
]
