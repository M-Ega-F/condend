from __future__ import annotations

import logging
from datetime import date

from condend_worker.config import Settings
from condend_worker.ingest.runner import run_from_cli
from condend_worker.ingest.store import PostgresIngestionStore
from condend_worker.store import create_pool

logger = logging.getLogger(__name__)


def run(
    settings: Settings,
    *,
    manual: bool = False,
    historical: bool = False,
    range_from: date | None = None,
    range_to: date | None = None,
    source_id: str | None = None,
) -> int:
    """Poll RSS sources or import history. Scheduled by the Northflank rss-poll cron."""
    trigger = "historical" if historical else ("manual" if manual else "scheduled")
    pool = create_pool(settings)
    try:
        store = PostgresIngestionStore(pool)
        logger.info(
            "rss-poll starting",
            extra={"trigger": trigger, "source_id": source_id or "all"},
        )
        return run_from_cli(
            settings,
            store,
            trigger=trigger,
            source_id=source_id,
            range_from=range_from,
            range_to=range_to,
        )
    finally:
        pool.close()
