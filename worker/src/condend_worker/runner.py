from __future__ import annotations

import logging
import threading
from collections.abc import Mapping
from typing import Any

from condend_worker.ai.gemini import GeminiError, StructuredGenerator, build_generator
from condend_worker.config import Settings
from condend_worker.db import JobStore
from condend_worker.ops.render_trigger import trigger_render_job
from condend_worker.pipeline.ai_content import (
    ContentSettings,
    analyze_article,
    generate_script,
    generate_storyboard,
)
from condend_worker.pipeline.manual_assets import ManualAssembly, ManualAssemblyError
from condend_worker.pipeline.media import (
    MediaPipeline,
    MediaPipelineError,
    ProductionPausedError,
    StageLeaseLostError,
)
from condend_worker.reliability import schedule_or_fail

logger = logging.getLogger(__name__)

MEDIA_JOB_STATUSES = {"approved", "asset_generating", "audio_generating"}
MANUAL_JOB_STATUSES = {"manual_assets_ready", "assembling"}
MEDIA_STAGES = {"approved", "asset_generating", "audio_generating"}
MANUAL_STAGES = {"manual_assets_ready", "assembling", "awaiting_manual_assets"}
RENDER_STAGES = {"rendering", "quality_check"}


class PipelineError(Exception):
    """Raised when a job cannot run the content pipeline."""


class LeaseKeeper:
    """Renews the lease in the background so long stages keep their claim."""

    def __init__(
        self,
        store: JobStore,
        *,
        job_id: str,
        worker_id: str,
        lease_seconds: int,
        interval_seconds: float,
    ) -> None:
        self._store = store
        self._job_id = job_id
        self._worker_id = worker_id
        self._lease_seconds = lease_seconds
        self._interval_seconds = interval_seconds
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"lease-{job_id[:8]}", daemon=True)

    def start(self) -> None:
        if self._interval_seconds > 0:
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop.wait(self._interval_seconds):
            try:
                renewed = self._store.renew_lease(
                    self._job_id, self._worker_id, self._lease_seconds
                )
            except Exception:
                logger.exception("lease renewal failed", extra={"job_id": self._job_id})
                continue
            if not renewed:
                logger.warning(
                    "lease renewal rejected; job is no longer owned by this worker",
                    extra={"job_id": self._job_id},
                )
                return


class JobRunner:
    """Executes the Phase 3 content stages and Phase 4 media preparation.

    Content: analyzing -> script_generating -> storyboard_generating ->
    awaiting_review (or approved when approval is disabled).
    Media prep (after approval): asset_generating -> audio_generating ->
    rendering (handed to the separate render job via claim_render_job).
    """

    def __init__(
        self,
        store: JobStore,
        *,
        worker_id: str,
        lease_seconds: int,
        heartbeat_interval_seconds: float,
        settings: Settings | None = None,
        generator: StructuredGenerator | None = None,
        media_pipeline: MediaPipeline | None = None,
        manual_assembly: ManualAssembly | None = None,
    ) -> None:
        self._store = store
        self._worker_id = worker_id
        self._lease_seconds = lease_seconds
        self._heartbeat_interval_seconds = heartbeat_interval_seconds
        self._settings = settings
        self._generator = generator
        self._media_pipeline = media_pipeline
        self._manual_assembly = manual_assembly

    def _resolve_generator(self, model: str) -> StructuredGenerator:
        if self._generator is not None:
            return self._generator
        if self._settings is None:
            raise PipelineError("settings are required to build the Gemini client")
        return build_generator(self._settings, model)

    def _resolve_media_pipeline(self) -> MediaPipeline:
        if self._media_pipeline is not None:
            return self._media_pipeline
        if self._settings is None:
            raise PipelineError("settings are required to run media pipeline")
        self._media_pipeline = MediaPipeline(self._store, self._settings, self._worker_id)
        return self._media_pipeline

    def _run_media_stages(
        self,
        job: Mapping[str, Any],
        article: Mapping[str, Any],
        script: Mapping[str, Any] | None,
    ) -> bool:
        job_id = str(job["id"])
        article_id = str(article["id"])
        if str(job.get("production_mode") or "auto") == "manual_clips":
            if not self._set_stage(
                job_id,
                article_id,
                status="awaiting_manual_assets",
                stage="awaiting_manual_assets",
                progress=50,
                release_lease=True,
            ):
                return False
            self._store.log_event(
                job_id=job_id,
                article_id=article_id,
                stage="awaiting_manual_assets",
                level="info",
                message="Mode klip manual: menunggu unggahan klip per scene",
                details={"production_mode": "manual_clips"},
            )
            return True
        try:
            pipeline = self._resolve_media_pipeline()
            if script is None:
                script = self._store.get_latest_script(article_id)
                if script is None:
                    raise MediaPipelineError(
                        "asset_generating",
                        "Script belum tersedia. Setujui script terlebih dahulu.",
                    )
            summary = pipeline.prepare(
                job_id=job_id,
                article=article,
                script=script,
                seed_salt=str(job.get("updated_at") or ""),
            )
        except StageLeaseLostError:
            logger.warning("lease lost during media pipeline", extra={"job_id": job_id})
            return False
        except MediaPipelineError as exc:
            logger.error(
                "media pipeline failed",
                extra={"job_id": job_id, "article_id": article_id, "stage": exc.stage},
            )
            return self._handle_failure(
                job,
                article_id,
                exc.stage,
                exc,
                pause=isinstance(exc, ProductionPausedError),
            )
        except Exception as exc:
            logger.exception(
                "media pipeline crashed",
                extra={"job_id": job_id, "article_id": article_id},
            )
            return self._handle_failure(job, article_id, "asset_generating", exc)

        return self._handoff_to_render(
            job_id=job_id,
            article_id=article_id,
            asset_summary=summary.get("assets") if isinstance(summary, Mapping) else {},
            audio_summary=summary.get("audio") if isinstance(summary, Mapping) else {},
        )

    def _handoff_to_render(
        self,
        *,
        job_id: str,
        article_id: str,
        asset_summary: Mapping[str, Any] | None,
        audio_summary: Mapping[str, Any] | None,
        stage: str = "rendering",
    ) -> bool:
        if not self._set_stage(
            job_id,
            article_id,
            status=stage,
            stage=stage,
            progress=88,
            release_lease=True,
        ):
            return False
        self._store.log_event(
            job_id=job_id,
            article_id=article_id,
            stage=stage,
            level="info",
            message=(
                "Job dikembalikan ke render job"
                if stage in RENDER_STAGES
                else "Media siap; job diserahkan ke render job"
            ),
            details={
                "assets": dict(asset_summary or {}),
                "audio": dict(audio_summary or {}),
            },
        )
        triggered = (
            trigger_render_job(self._settings, condend_job_id=job_id)
            if self._settings is not None
            else False
        )
        self._store.log_event(
            job_id=job_id,
            article_id=article_id,
            stage=stage,
            level="info" if triggered else "warning",
            message=(
                "Pemicu render berhasil dikirim"
                if triggered
                else "Render job menunggu dipicu (jalankan `condend-worker render`)"
            ),
            details={"triggered": triggered},
        )
        return True

    def _resolve_manual_assembly(self) -> ManualAssembly:
        if self._manual_assembly is not None:
            return self._manual_assembly
        if self._settings is None:
            raise PipelineError("settings are required to run manual assembly")
        self._manual_assembly = ManualAssembly(self._store, self._settings, self._worker_id)
        return self._manual_assembly

    def _run_manual_assembly(
        self,
        job: Mapping[str, Any],
        article: Mapping[str, Any],
    ) -> bool:
        job_id = str(job["id"])
        article_id = str(article["id"])
        try:
            assembly = self._resolve_manual_assembly()
            summary = assembly.prepare(job_id=job_id, article=article, script=None)
        except StageLeaseLostError:
            logger.warning("lease lost during manual assembly", extra={"job_id": job_id})
            return False
        except ManualAssemblyError as exc:
            logger.error(
                "manual assembly failed",
                extra={"job_id": job_id, "article_id": article_id, "stage": exc.stage},
            )
            return self._handle_failure(job, article_id, exc.stage, exc)
        except Exception as exc:
            logger.exception(
                "manual assembly crashed",
                extra={"job_id": job_id, "article_id": article_id},
            )
            return self._handle_failure(job, article_id, "assembling", exc)

        if summary is None:
            # Validation failed; the job is back in awaiting_manual_assets.
            return True
        return self._handoff_to_render(
            job_id=job_id,
            article_id=article_id,
            asset_summary=summary.get("clips") if isinstance(summary, Mapping) else {},
            audio_summary=summary.get("audio") if isinstance(summary, Mapping) else {},
        )

    def _set_stage(
        self,
        job_id: str,
        article_id: str,
        *,
        status: str,
        stage: str,
        progress: int,
        release_lease: bool = False,
    ) -> bool:
        if self._store.set_job_status(
            job_id,
            self._worker_id,
            status=status,
            stage=stage,
            progress=progress,
            release_lease=release_lease,
        ):
            return True
        logger.warning("lease lost before stage update", extra={"job_id": job_id, "stage": stage})
        self._store.log_event(
            job_id=job_id,
            article_id=article_id,
            stage=stage,
            level="warning",
            message="Lease lost before stage update",
            details={"worker_id": self._worker_id},
        )
        return False

    def _handle_failure(
        self,
        job: Mapping[str, Any],
        article_id: str,
        stage: str,
        exc: BaseException,
        *,
        pause: bool = False,
    ) -> bool:
        job_id = str(job["id"])
        permanent = isinstance(exc, PipelineError) or (
            isinstance(exc, GeminiError) and "not configured" in str(exc).lower()
        )
        outcome = schedule_or_fail(
            self._store,
            job,
            self._worker_id,
            stage=stage,
            error=f"{type(exc).__name__}: {exc}",
            permanent=permanent,
            pause=pause,
        )
        if outcome == "retry":
            self._store.log_event(
                job_id=job_id,
                article_id=article_id,
                stage=stage,
                level="warning",
                message="Job gagal sementara; dijadwalkan ulang dengan backoff",
                details={
                    "worker_id": self._worker_id,
                    "error": str(exc),
                    "paused": pause,
                },
            )
            return True
        if outcome == "failed":
            self._store.log_event(
                job_id=job_id,
                article_id=article_id,
                stage=stage,
                level="error",
                message="Job gagal dan tidak dijadwalkan ulang",
                details={
                    "worker_id": self._worker_id,
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                },
            )
        return False

    def process(self, job: Mapping[str, Any]) -> bool:
        job_id = str(job["id"])
        raw_article_id = job.get("article_id")
        if not raw_article_id:
            logger.error("job has no article", extra={"job_id": job_id})
            return False
        article_id = str(raw_article_id)
        production_mode = str(job.get("production_mode") or "auto")
        initial_status = str(job.get("status") or "queued")
        resume_stage = str(job.get("current_stage") or initial_status)
        if initial_status in MEDIA_JOB_STATUSES or resume_stage in MEDIA_STAGES:
            stage = "asset_generating"
        elif initial_status in MANUAL_JOB_STATUSES or resume_stage in MANUAL_STAGES:
            stage = "assembling"
        elif resume_stage in RENDER_STAGES:
            stage = resume_stage
        else:
            stage = "analyzing"
        lease = LeaseKeeper(
            self._store,
            job_id=job_id,
            worker_id=self._worker_id,
            lease_seconds=self._lease_seconds,
            interval_seconds=self._heartbeat_interval_seconds,
        )
        lease.start()
        try:
            article = self._store.get_article(article_id)
            if article is None:
                raise PipelineError(f"article {article_id} not found")
            if resume_stage in RENDER_STAGES:
                return self._handoff_to_render(
                    job_id=job_id,
                    article_id=article_id,
                    asset_summary=None,
                    audio_summary=None,
                    stage=resume_stage,
                )
            if initial_status in MEDIA_JOB_STATUSES or resume_stage in MEDIA_STAGES:
                return self._run_media_stages(job, article, None)
            if resume_stage == "awaiting_manual_assets":
                return self._set_stage(
                    job_id,
                    article_id,
                    status="awaiting_manual_assets",
                    stage="awaiting_manual_assets",
                    progress=50,
                    release_lease=True,
                )
            if initial_status in MANUAL_JOB_STATUSES or resume_stage in MANUAL_STAGES:
                return self._run_manual_assembly(job, article)
            if resume_stage == "awaiting_review":
                return self._set_stage(
                    job_id,
                    article_id,
                    status="awaiting_review",
                    stage="awaiting_review",
                    progress=90,
                    release_lease=True,
                )
            settings = ContentSettings.from_row(self._store.get_content_settings())
            generator = self._resolve_generator(settings.model)

            if not self._set_stage(
                job_id, article_id, status="analyzing", stage=stage, progress=10
            ):
                return False
            analysis = self._store.get_analysis(article_id)
            if analysis is None:
                analysis = analyze_article(self._store, generator, article, settings)
            if str(analysis.get("eligibility_status")) != "eligible":
                reason = str(analysis.get("rejection_reason") or "artikel tidak layak")
                self._store.fail_job(
                    job_id, self._worker_id, stage=stage, error=f"ditolak: {reason}"
                )
                self._store.log_event(
                    job_id=job_id,
                    article_id=article_id,
                    stage=stage,
                    level="warning",
                    message="Artikel ditolak saat eligibility",
                    details={"reason": reason},
                )
                return True

            stage = "script_generating"
            script = self._store.get_latest_script(article_id)
            if script is None or str(script.get("status")) == "rejected":
                if not self._set_stage(job_id, article_id, status=stage, stage=stage, progress=40):
                    return False
                script = generate_script(
                    self._store, generator, article, analysis, settings, job_id
                )

            stage = "storyboard_generating"
            scenes = self._store.get_scenes(job_id)
            if not scenes:
                if not self._set_stage(job_id, article_id, status=stage, stage=stage, progress=70):
                    return False
                generate_storyboard(
                    self._store,
                    generator,
                    article,
                    script,
                    settings,
                    job_id,
                    production_mode,
                )

            script_status = str(script.get("status") or "")
            if settings.approval_required and script_status != "approved":
                stage = "awaiting_review"
                if not self._set_stage(
                    job_id,
                    article_id,
                    status="awaiting_review",
                    stage=stage,
                    progress=90,
                    release_lease=True,
                ):
                    return False
                self._store.log_event(
                    job_id=job_id,
                    article_id=article_id,
                    stage=stage,
                    level="info",
                    message="Script dan storyboard menunggu review admin",
                    details={"script_id": str(script["id"])},
                )
                return True

            stage = "approved"
            if script_status != "approved":
                self._store.approve_script(str(script["id"]))
            if not self._set_stage(
                job_id,
                article_id,
                status="approved",
                stage=stage,
                progress=45,
            ):
                return False
            self._store.log_event(
                job_id=job_id,
                article_id=article_id,
                stage=stage,
                level="info",
                message="Script dan storyboard disetujui otomatis",
                details={"script_id": str(script["id"])},
            )
            return self._run_media_stages(job, article, script)
        except Exception as exc:
            logger.exception(
                "content pipeline failed",
                extra={"job_id": job_id, "article_id": article_id, "stage": stage},
            )
            return self._handle_failure(job, article_id, stage, exc)
        finally:
            lease.stop()
