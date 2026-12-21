from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from condend_worker.config import Settings

logger = logging.getLogger(__name__)


def create_pool(settings: Settings) -> ConnectionPool:
    if not settings.supabase_db_url:
        raise RuntimeError(
            "SUPABASE_DB_URL is required. Use the Supabase Cloud Postgres connection string "
            "(session pooler, port 5432, sslmode=require)."
        )
    pool = ConnectionPool(
        conninfo=settings.supabase_db_url,
        min_size=1,
        max_size=4,
        timeout=10.0,
        open=True,
        kwargs={
            "row_factory": dict_row,
            "application_name": f"condend-worker/{settings.worker_id}",
        },
    )
    try:
        with pool.connection() as conn:
            conn.execute("select 1").fetchone()
    except Exception:
        pool.close()
        raise
    return pool


class PostgresJobStore:
    """Job queue and workflow logging backed by Supabase Postgres."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def claim_next_job(self, worker_id: str, lease_seconds: int) -> dict[str, Any] | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                "select * from public.claim_video_job(%s, %s)",
                (worker_id, lease_seconds),
            ).fetchone()
        return dict(row) if row is not None else None

    def renew_lease(self, job_id: str, worker_id: str, lease_seconds: int) -> bool:
        with self._pool.connection() as conn:
            row = conn.execute(
                "select public.renew_video_job_lease(%s::uuid, %s, %s) as renewed",
                (job_id, worker_id, lease_seconds),
            ).fetchone()
        return bool(row and row["renewed"])

    def mark_progress(self, job_id: str, worker_id: str, stage: str, progress: int) -> bool:
        with self._pool.connection() as conn:
            cur = conn.execute(
                """
                update public.video_jobs
                   set current_stage = %s,
                       progress = %s,
                       updated_at = now()
                 where id = %s::uuid
                   and lease_owner = %s
                   and status not in ('completed', 'failed', 'cancelled')
                """,
                (stage, progress, job_id, worker_id),
            )
            return cur.rowcount == 1

    def complete_job(self, job_id: str, worker_id: str, stage: str) -> bool:
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                update public.video_jobs
                   set status = 'completed',
                       current_stage = %s,
                       progress = 100,
                       last_error = null,
                       lease_owner = null,
                       lease_expires_at = null,
                       completed_at = now(),
                       updated_at = now()
                 where id = %s::uuid
                   and lease_owner = %s
                   and status not in ('completed', 'cancelled')
                returning id
                """,
                (stage, job_id, worker_id),
            ).fetchone()
            return row is not None

    def log_event(
        self,
        *,
        job_id: str | None,
        article_id: str | None,
        stage: str,
        level: str,
        message: str,
        details: Mapping[str, Any] | None = None,
        provider: str | None = None,
        duration_ms: int | None = None,
    ) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                """
                insert into public.workflow_logs
                    (job_id, article_id, stage, level, message, details, provider, duration_ms)
                values (%s::uuid, %s::uuid, %s, %s::public.log_level, %s, %s::jsonb, %s, %s)
                """,
                (
                    job_id,
                    article_id,
                    stage,
                    level,
                    message,
                    json.dumps(dict(details or {}), ensure_ascii=False),
                    provider,
                    duration_ms,
                ),
            )

    def ping(self) -> bool:
        with self._pool.connection() as conn:
            conn.execute("select 1").fetchone()
        return True
