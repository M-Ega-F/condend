from __future__ import annotations

import logging
import shutil
import tempfile
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from condend_worker.config import Settings
from condend_worker.media.config import MediaSettings
from condend_worker.media.manual_clip import (
    ManualClipError,
    ManualClipInfo,
    ManualClipSpec,
    validate_manual_clip,
)
from condend_worker.pipeline.media import (
    MediaPipeline,
    MediaPipelineError,
    StageLeaseLostError,
)
from condend_worker.storage import ObjectStorage, StorageError, build_storage

logger = logging.getLogger(__name__)


class ManualAssemblyError(Exception):
    """Semi auto assembly failed; stage tells the runner where to record it."""

    def __init__(self, stage: str, message: str) -> None:
        super().__init__(message)
        self.stage = stage


class ManualAssembly:
    """Phase 5: validate uploaded manual clips, then run the audio pipeline.

    The render job takes over after this stage, composing the uploaded clips
    with the generated voice-over, subtitles, and music.
    """

    def __init__(
        self,
        store: Any,
        settings: Settings,
        worker_id: str,
        *,
        storage: ObjectStorage | None = None,
        media_pipeline: MediaPipeline | None = None,
    ) -> None:
        self._store = store
        self._settings = settings
        self._worker_id = worker_id
        self._storage_override = storage
        self._media_pipeline = media_pipeline

    def _storage(self) -> ObjectStorage:
        if self._storage_override is not None:
            return self._storage_override
        return build_storage(self._settings)

    def _media(self) -> MediaPipeline:
        if self._media_pipeline is None:
            self._media_pipeline = MediaPipeline(self._store, self._settings, self._worker_id)
        return self._media_pipeline

    def _set_stage(self, job_id: str, stage: str, progress: int) -> None:
        if not self._store.set_job_status(
            job_id,
            self._worker_id,
            status="assembling",
            stage=stage,
            progress=progress,
        ):
            raise StageLeaseLostError("lease lost before assembly stage update")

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
    ) -> None:
        self._store.log_event(
            job_id=job_id,
            article_id=article_id,
            stage=stage,
            level=level,
            message=message,
            details=dict(details or {}),
            provider=provider,
        )

    def _return_to_awaiting(
        self,
        job_id: str,
        article_id: str,
        *,
        failed_scenes: int,
        reason: str,
    ) -> None:
        updated = self._store.set_job_status(
            job_id,
            self._worker_id,
            status="awaiting_manual_assets",
            stage="manual_assets_validation",
            progress=50,
            release_lease=True,
        )
        if not updated:
            raise StageLeaseLostError("lease lost while returning job to awaiting_manual_assets")
        self._log(
            job_id,
            article_id,
            stage="assembling",
            level="warning",
            message="Klip manual belum lolos validasi; job kembali menunggu unggahan",
            details={"failed_scenes": failed_scenes, "reason": reason},
        )

    def prepare(
        self,
        *,
        job_id: str,
        article: Mapping[str, Any],
        script: Mapping[str, Any] | None,
    ) -> dict[str, Any] | None:
        """Validate clips and prepare audio.

        Returns None when the job was sent back to `awaiting_manual_assets`.
        """
        article_id = str(article["id"])
        if script is None:
            script = self._store.get_latest_script(article_id)
        if script is None:
            raise ManualAssemblyError(
                "assembling", "Script belum tersedia. Setujui script terlebih dahulu."
            )

        row = self._store.get_media_settings_row()
        if bool(row.get("kill_switch")):
            raise ManualAssemblyError(
                "assembling",
                "Kill switch aktif di pengaturan; matikan terlebih dahulu sebelum produksi.",
            )
        media_settings = MediaSettings.from_row(row)
        spec = ManualClipSpec.from_row(row.get("manual_clips"))
        scenes = self._store.get_scenes(job_id)
        if not scenes:
            raise ManualAssemblyError(
                "assembling", "Storyboard belum tersedia untuk job ini."
            )

        self._set_stage(job_id, "assembling", 55)
        self._log(
            job_id,
            article_id,
            stage="assembling",
            level="info",
            message="Mulai memvalidasi klip manual",
            details={
                "scene_count": len(scenes),
                "min_width": spec.min_width,
                "min_height": spec.min_height,
                "duration_tolerance": spec.duration_tolerance,
            },
        )

        storage = self._storage()
        workdir = Path(tempfile.mkdtemp(prefix="condend-manual-"))
        validated: dict[str, ManualClipInfo] = {}
        failed = 0
        try:
            ordered = sorted(scenes, key=lambda item: int(item.get("scene_order") or 0))
            for scene in ordered:
                scene_id = str(scene["id"])
                order = int(scene.get("scene_order") or 0)
                asset_id = scene.get("asset_id")
                if not asset_id:
                    self._store.update_scene_manual(
                        scene_id,
                        status="rejected",
                        error=f"Scene {order}: klip belum diunggah.",
                    )
                    failed += 1
                    continue
                asset = self._store.get_media_asset(str(asset_id))
                if asset is None or asset.get("deleted_at") is not None:
                    self._store.update_scene_manual(
                        scene_id,
                        status="rejected",
                        error=f"Scene {order}: aset klip tidak ditemukan. Unggah ulang.",
                    )
                    failed += 1
                    continue

                key = str(asset.get("storage_key") or "")
                suffix = Path(key).suffix or ".mp4"
                target = workdir / f"scene-{order:02d}{suffix}"
                try:
                    storage.download_file(key, target)
                except StorageError as exc:
                    self._store.update_scene_manual(
                        scene_id,
                        status="rejected",
                        error=f"Scene {order}: klip tidak dapat diunduh ({exc}). Unggah ulang.",
                    )
                    failed += 1
                    continue

                try:
                    info = validate_manual_clip(
                        target,
                        scene_duration_seconds=float(scene.get("duration_seconds") or 0),
                        spec=spec,
                        scene_order=order,
                    )
                except ManualClipError as exc:
                    message = str(exc)[:1000]
                    self._store.update_scene_manual(
                        scene_id, status="rejected", error=message
                    )
                    self._log(
                        job_id,
                        article_id,
                        stage="assembling",
                        level="warning",
                        message=f"Klip manual scene {order} ditolak",
                        details={"scene_order": order, "error": message},
                    )
                    failed += 1
                    continue

                self._store.update_scene_manual(scene_id, status="validated", error=None)
                self._store.update_media_asset_metadata(
                    str(asset_id),
                    metadata={
                        "validation": info.to_metadata(),
                        "validated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    },
                    duration_seconds=info.duration_seconds,
                    width=info.width,
                    height=info.height,
                )
                validated[scene_id] = info
                self._log(
                    job_id,
                    article_id,
                    stage="assembling",
                    level="info",
                    message=f"Klip manual scene {order} lolos validasi",
                    details={
                        "scene_order": order,
                        **info.to_metadata(),
                    },
                    provider="ffprobe",
                )

            if failed:
                self._return_to_awaiting(
                    job_id,
                    article_id,
                    failed_scenes=failed,
                    reason="validasi klip",
                )
                return None

            audio = self._media().prepare_audio(
                job_id=job_id,
                article=article,
                script=script,
                scenes=scenes,
                workdir=workdir / "audio",
            )

            refreshed = {str(scene["id"]): scene for scene in self._store.get_scenes(job_id)}
            too_short: list[str] = []
            for scene_id, info in validated.items():
                slot = float(refreshed.get(scene_id, {}).get("duration_seconds") or 0)
                if slot > 0 and info.duration_seconds < slot * (1 - spec.duration_tolerance):
                    order = int(refreshed[scene_id].get("scene_order") or 0)
                    message = (
                        f"Scene {order}: klip {info.duration_seconds:.2f} detik lebih pendek "
                        f"dari durasi final {slot:.2f} detik (toleransi "
                        f"{spec.duration_tolerance:.0%}). Buat klip lebih panjang "
                        "lalu unggah ulang."
                    )
                    self._store.update_scene_manual(
                        scene_id, status="rejected", error=message[:1000]
                    )
                    too_short.append(message)
            if too_short:
                self._return_to_awaiting(
                    job_id,
                    article_id,
                    failed_scenes=len(too_short),
                    reason="durasi klip vs timeline",
                )
                return None

            self._log(
                job_id,
                article_id,
                stage="assembling",
                level="info",
                message="Semua klip manual valid; audio siap untuk render",
                details={
                    "clip_count": len(validated),
                    "timeline_duration_seconds": audio.get("timeline_duration_seconds"),
                    "video_spec": {
                        "width": media_settings.video.width,
                        "height": media_settings.video.height,
                        "fps": media_settings.video.fps,
                    },
                },
            )
            return {
                "audio": audio,
                "clips": {
                    "count": len(validated),
                    "durations": {
                        scene_id: round(info.duration_seconds, 3)
                        for scene_id, info in validated.items()
                    },
                },
            }
        except MediaPipelineError as exc:
            raise ManualAssemblyError(exc.stage, str(exc)) from exc
        finally:
            shutil.rmtree(workdir, ignore_errors=True)


__all__ = ["ManualAssembly", "ManualAssemblyError"]
