from __future__ import annotations

import logging

from condend_worker.config import Settings

logger = logging.getLogger(__name__)


def run(settings: Settings) -> int:
    # Phase 2 replaces this skeleton with RSS polling and ingestion.
    logger.info(
        "rss-poll job skeleton executed; feed polling arrives in Phase 2",
        extra={"stage": "rss_poll_skeleton", "environment": settings.environment},
    )
    return 0
