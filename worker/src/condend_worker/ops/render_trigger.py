from __future__ import annotations

import logging
import re
from collections.abc import Callable
from uuid import UUID

from condend_worker.config import Settings
from condend_worker.net import HttpResponse, http_request
from condend_worker.ops.northflank import trigger_render_job as trigger_northflank

logger = logging.getLogger(__name__)
HTTP_CALLABLE = Callable[..., HttpResponse]
_REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


def trigger_render_job(
    settings: Settings, *, condend_job_id: str, http: HTTP_CALLABLE = http_request
) -> bool:
    """Dispatch the job to GitHub Actions when configured, else use Northflank."""
    repository = (settings.github_render_repository or "").strip()
    token = (settings.github_render_token or "").strip()
    if not repository and not token:
        return trigger_northflank(settings, condend_job_id=condend_job_id, http=http)
    if not _REPOSITORY.fullmatch(repository) or not token or not settings.github_render_ref:
        logger.warning("GitHub render configuration is incomplete or invalid")
        return False
    try:
        job_id = str(UUID(condend_job_id))
    except ValueError:
        logger.warning("invalid render job ID")
        return False
    try:
        response = http(
            "POST",
            f"https://api.github.com/repos/{repository}/actions/workflows/render.yml/dispatches",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
            },
            data={"ref": settings.github_render_ref, "inputs": {"job_id": job_id}},
            timeout=20.0,
            follow_redirects=False,
        )
    except Exception:
        logger.exception("GitHub render dispatch failed", extra={"job_id": job_id})
        return False
    if 200 <= response.status < 300:
        logger.info("GitHub render dispatched", extra={"job_id": job_id})
        return True
    logger.warning(
        "GitHub render dispatch rejected", extra={"job_id": job_id, "status": response.status}
    )
    return False
