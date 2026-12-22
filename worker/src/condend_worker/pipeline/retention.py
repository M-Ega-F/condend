from __future__ import annotations

import logging
from typing import Any

from condend_worker.storage import ObjectStorage, StorageError

logger = logging.getLogger(__name__)


def resolve_retention_days(store: Any) -> int:
    try:
        row = store.get_media_settings_row()
    except Exception:
        row = {}
    value = row.get("retention_days")
    try:
        days = int(value)
    except (TypeError, ValueError):
        days = 3
    return max(1, days)


def run_retention_cleanup(
    store: Any,
    storage: ObjectStorage,
    *,
    retention_days: int | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    """Delete expired final videos (and SRT sidecars) while keeping metadata/thumbnail."""
    if retention_days is None:
        retention_days = resolve_retention_days(store)
    videos = store.list_videos_due_retention(retention_days)[:limit]
    deleted = 0
    errors: list[str] = []
    for video in videos:
        video_id = str(video["id"])
        keys = [str(key) for key in (video.get("storage_key"), video.get("subtitle_key")) if key]
        failed_keys: list[str] = []
        for key in keys:
            try:
                storage.delete(key)
            except StorageError as exc:
                failed_keys.append(f"{key}: {exc}")
        if failed_keys:
            errors.append(f"video {video_id}: " + "; ".join(failed_keys))
            continue
        try:
            store.mark_generated_video_deleted(video_id)
        except Exception as exc:
            errors.append(f"video {video_id}: gagal menandai deleted_at: {exc}")
            continue
        deleted += 1
        try:
            store.log_event(
                job_id=video.get("job_id"),
                article_id=video.get("article_id"),
                stage="retention",
                level="info",
                message="Video dihapus dari storage sesuai kebijakan retensi",
                details={
                    "video_id": video_id,
                    "retention_days": retention_days,
                    "deleted_keys": keys,
                    "thumbnail_key": video.get("thumbnail_key"),
                },
            )
        except Exception:
            logger.exception("failed to log retention deletion", extra={"video_id": video_id})
    result = {"checked": len(videos), "deleted": deleted, "errors": errors}
    if deleted or errors:
        logger.info("retention cleanup finished", extra=result)
    return result
