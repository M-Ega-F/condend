from __future__ import annotations

import logging

from condend_worker.config import Settings
from condend_worker.store import PostgresJobStore, create_pool

logger = logging.getLogger(__name__)


def enqueue_article(settings: Settings, article_id: str, production_mode: str | None = None) -> int:
    pool = create_pool(settings)
    try:
        store = PostgresJobStore(pool)
        job = store.enqueue_article_job(article_id, production_mode)
        logger.info(
            "video job queued",
            extra={
                "job_id": str(job["id"]),
                "article_id": article_id,
                "production_mode": job.get("production_mode"),
                "status": job.get("status"),
            },
        )
        return 0
    finally:
        pool.close()
