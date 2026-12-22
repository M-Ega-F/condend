from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from condend_worker.config import Settings
from condend_worker.net import HttpResponse, http_request

logger = logging.getLogger(__name__)

HTTP_CALLABLE = Callable[..., HttpResponse]


def trigger_render_job(
    settings: Settings,
    *,
    condend_job_id: str,
    http: HTTP_CALLABLE = http_request,
) -> bool:
    """Best-effort trigger for the one-off Northflank render job.

    The render job drains `rendering`/`quality_check` jobs itself, so no job id
    argument is required. A failed trigger never fails the production job: the
    render job can still be started manually or by its schedule.
    """
    if not settings.northflank_render_configured:
        logger.info(
            "northflank render trigger not configured; start `condend-worker render` manually",
            extra={"condend_job_id": condend_job_id},
        )
        return False
    url = (
        f"{settings.northflank_api_base_url.rstrip('/')}/projects/"
        f"{settings.northflank_project_id}/jobs/{settings.northflank_render_job_id}/runs"
    )
    try:
        response = http(
            "POST",
            url,
            headers={
                "Authorization": f"Bearer {settings.northflank_api_token}",
                "Accept": "application/json",
            },
            data={},
            timeout=20.0,
        )
    except Exception as exc:
        logger.warning(
            "failed to trigger northflank render job",
            extra={"condend_job_id": condend_job_id, "error": str(exc)},
        )
        return False
    if 200 <= response.status < 300:
        logger.info(
            "triggered northflank render job",
            extra={"condend_job_id": condend_job_id, "status": response.status},
        )
        return True
    logger.warning(
        "northflank render trigger rejected",
        extra={
            "condend_job_id": condend_job_id,
            "status": response.status,
            "body": response.text[:300],
        },
    )
    return False


def build_trigger_payload() -> dict[str, Any]:
    return {}
