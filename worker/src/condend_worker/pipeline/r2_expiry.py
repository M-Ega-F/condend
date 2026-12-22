from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from condend_worker.storage import R2Storage

logger = logging.getLogger(__name__)
TTL = timedelta(hours=24)


def run_r2_expiry(
    store: Any, storage: Any, *, dry_run: bool = False, now: datetime | None = None
) -> dict[str, Any]:
    """Expire all objects in the dedicated R2 bucket when explicitly enabled."""
    enabled = store.r2_expiry_enabled()
    result: dict[str, Any] = {"enabled": enabled, "eligible": 0, "deleted": 0, "errors": []}
    if not isinstance(storage, R2Storage):
        if enabled or dry_run:
            result["errors"].append("Auto delete requires R2 storage")
        return result
    if not enabled and not dry_run:
        return result
    cutoff = (now or datetime.now(UTC)) - TTL
    # Persist intent before deleting. A later pass can reconcile a missing object
    # if the metadata update fails after the R2 deletion.
    try:
        for obj in storage.list_objects():
            if obj.modified > cutoff:
                continue
            result["eligible"] += 1
            if not dry_run:
                store.queue_r2_expiry(obj.key, obj.etag)
    except Exception as exc:
        result["errors"].append(f"list/queue: {type(exc).__name__}")
    if not dry_run:
        for item in store.pending_r2_expiry():
            if not store.r2_expiry_enabled():
                break
            try:
                current = storage.object_info(item["storage_key"])
                if current is not None and (
                    current.etag != item["etag"] or current.modified > cutoff
                ):
                    store.discard_r2_expiry(item["storage_key"], item["etag"])
                    continue
                if current is not None:
                    storage.delete_listed_object(current.key)
                store.finish_r2_expiry(item["storage_key"], item["etag"])
                result["deleted"] += 1
            except Exception as exc:
                result["errors"].append(f"{item['storage_key']}: {type(exc).__name__}")
    if result["errors"] or result["deleted"] or result["eligible"]:
        logger.info("R2 expiry pass finished", extra={"result": result, "dry_run": dry_run})
    return result
