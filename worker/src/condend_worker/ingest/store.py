from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from psycopg_pool import ConnectionPool


@dataclass(frozen=True)
class ArticleRecord:
    source_id: str
    title: str
    canonical_url: str
    normalized_url: str
    language: str
    website_name: str | None
    author: str | None = None
    published_at: datetime | None = None
    description: str | None = None
    featured_image_url: str | None = None
    category: str | None = None
    content_hash: str | None = None
    source_guid: str | None = None


@dataclass(frozen=True)
class InsertOutcome:
    article_id: str | None
    reason: str | None = None  # "cap" | "duplicate"
    near_duplicate_of: str | None = None


class PostgresIngestionStore:
    """Ingestion-side persistence: sources, runs, articles, and logs."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    # -- sources ---------------------------------------------------------
    def list_sources(self, source_id: str | None = None) -> list[dict[str, Any]]:
        query = "select * from public.rss_sources"
        params: tuple[Any, ...] = ()
        if source_id:
            query += " where id = %s::uuid"
            params = (source_id,)
        else:
            query += " where enabled = true"
        query += " order by name"
        with self._pool.connection() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def get_setting_int(self, key: str, default: int) -> int:
        with self._pool.connection() as conn:
            row = conn.execute(
                "select value from public.app_settings where key = %s", (key,)
            ).fetchone()
        if row is None:
            return default
        value = row["value"]
        if isinstance(value, bool) or not isinstance(value, int):
            return default
        return value

    def update_source_feed(
        self,
        source_id: str,
        *,
        feed_title: str | None,
        feed_description: str | None,
        item_count: int,
    ) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                """
                update public.rss_sources
                   set feed_title = coalesce(%s, feed_title),
                       feed_description = coalesce(%s, feed_description),
                       feed_item_count = %s
                 where id = %s::uuid
                """,
                (feed_title, feed_description, item_count, source_id),
            )

    def mark_source_healthy(self, source_id: str) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                """
                update public.rss_sources
                   set health_status = 'healthy',
                       last_synced_at = now(),
                       last_success_at = now(),
                       last_error = null
                 where id = %s::uuid
                """,
                (source_id,),
            )

    def mark_source_degraded(self, source_id: str, message: str) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                """
                update public.rss_sources
                   set health_status = 'degraded',
                       last_synced_at = now(),
                       last_error = left(%s, 2000)
                 where id = %s::uuid
                """,
                (message, source_id),
            )

    def mark_source_error(self, source_id: str, message: str) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                """
                update public.rss_sources
                   set health_status = 'error',
                       last_synced_at = now(),
                       last_error = left(%s, 2000)
                 where id = %s::uuid
                """,
                (message, source_id),
            )

    def touch_archive(self, source_id: str, oldest: datetime | None) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                """
                update public.rss_sources
                   set archive_checked_at = now(),
                       archive_oldest_at = case
                         when %s::timestamptz is null then archive_oldest_at
                         when archive_oldest_at is null then %s::timestamptz
                         else least(archive_oldest_at, %s::timestamptz)
                       end
                 where id = %s::uuid
                """,
                (oldest, oldest, oldest, source_id),
            )

    # -- runs ------------------------------------------------------------
    def create_run(
        self,
        *,
        trigger: str,
        source_id: str | None,
        requested_by: str | None = None,
        range_from: date | None = None,
        range_to: date | None = None,
    ) -> dict[str, Any]:
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                insert into public.ingestion_runs
                    (source_id, trigger, status, requested_by, range_from, range_to,
                     started_at)
                values (%s::uuid, %s::public.ingestion_trigger, 'running', %s::uuid,
                        %s, %s, now())
                returning *
                """,
                (source_id, trigger, requested_by, range_from, range_to),
            ).fetchone()
        assert row is not None
        return dict(row)

    def claim_run(self, worker_id: str, lease_seconds: int) -> dict[str, Any] | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                "select * from public.claim_ingestion_run(%s, %s)",
                (worker_id, lease_seconds),
            ).fetchone()
        return dict(row) if row is not None else None

    def finish_run(
        self,
        run_id: str,
        *,
        status: str,
        counters: Mapping[str, int],
        error: str | None = None,
        archive_from: date | None = None,
        archive_to: date | None = None,
    ) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                """
                update public.ingestion_runs
                   set status = %s::public.ingestion_run_status,
                       items_found = %s,
                       items_imported = %s,
                       items_skipped_video = %s,
                       items_skipped_duplicate = %s,
                       items_skipped_cap = %s,
                       items_failed = %s,
                       archive_from = %s,
                       archive_to = %s,
                       error = %s,
                       finished_at = now(),
                       lease_expires_at = null
                 where id = %s::uuid
                """,
                (
                    status,
                    counters.get("found", 0),
                    counters.get("imported", 0),
                    counters.get("skipped_video", 0),
                    counters.get("skipped_duplicate", 0),
                    counters.get("skipped_cap", 0),
                    counters.get("failed", 0),
                    archive_from,
                    archive_to,
                    error,
                    run_id,
                ),
            )

    # -- per-item transaction -------------------------------------------
    def try_insert_article(
        self,
        record: ArticleRecord,
        *,
        daily_cap: int,
        wib_date: date,
        near_duplicate_lookback_days: int,
    ) -> InsertOutcome:
        """Count the day, dedupe, and insert under one advisory lock."""
        with self._pool.connection() as conn, conn.transaction():
            conn.execute(
                "select pg_advisory_xact_lock(hashtext(%s))",
                (f"condend:ingest:{wib_date.isoformat()}",),
            )
            used = conn.execute(
                "select count(*) as n from public.articles where wib_published_date = %s",
                (wib_date,),
            ).fetchone()
            if used is not None and int(used["n"]) >= daily_cap:
                return InsertOutcome(article_id=None, reason="cap")

            existing = conn.execute(
                """
                select id from public.articles
                 where normalized_url = %s
                    or canonical_url = %s
                    or (%s::text is not null and content_hash = %s)
                    or (%s::text is not null and source_id = %s::uuid
                        and source_guid = %s)
                 limit 1
                """,
                (
                    record.normalized_url,
                    record.canonical_url,
                    record.content_hash,
                    record.content_hash,
                    record.source_guid,
                    record.source_id,
                    record.source_guid,
                ),
            ).fetchone()
            if existing is not None:
                return InsertOutcome(article_id=None, reason="duplicate")

            near = conn.execute(
                """
                select id, title from public.articles
                 where source_id = %s::uuid
                   and discovered_at >= now() - make_interval(days => %s)
                 order by discovered_at desc
                 limit 200
                """,
                (record.source_id, near_duplicate_lookback_days),
            ).fetchall()
            near_id = self._find_near_duplicate(record.title, near)

            row = conn.execute(
                """
                insert into public.articles
                    (source_id, title, author, published_at, canonical_url,
                     normalized_url, content_hash, description, featured_image_url,
                     website_name, category, language, status, extraction_status,
                     source_guid, near_duplicate_of)
                values (%s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        'discovered', 'pending', %s, %s::uuid)
                on conflict do nothing
                returning id
                """,
                (
                    record.source_id,
                    record.title,
                    record.author,
                    record.published_at,
                    record.canonical_url,
                    record.normalized_url,
                    record.content_hash,
                    record.description,
                    record.featured_image_url,
                    record.website_name,
                    record.category,
                    record.language,
                    record.source_guid,
                    near_id,
                ),
            ).fetchone()
            if row is None:
                return InsertOutcome(article_id=None, reason="duplicate")
            return InsertOutcome(article_id=str(row["id"]), near_duplicate_of=near_id)

    @staticmethod
    def _find_near_duplicate(title: str, candidates: list[Any]) -> str | None:
        from condend_worker.ingest.dedupe import is_near_duplicate_title

        for candidate in candidates:
            if is_near_duplicate_title(title, str(candidate["title"])):
                return str(candidate["id"])
        return None

    def save_extraction(
        self,
        article_id: str,
        *,
        success: bool,
        method: str,
        text: str | None,
        error: str | None,
        content_hash: str | None,
    ) -> None:
        status = "extracted" if success else "extraction_failed"
        extraction_status = "extracted" if success else "failed"
        with self._pool.connection() as conn:
            conn.execute(
                """
                update public.articles
                   set status = %s::public.article_status,
                       extraction_status = %s::public.extraction_status,
                       extraction_method = %s,
                       full_content = %s,
                       extraction_error = %s,
                       extracted_at = now(),
                       content_hash = coalesce(%s, content_hash)
                 where id = %s::uuid
                """,
                (status, extraction_status, method, text, error, content_hash, article_id),
            )

    def log(
        self,
        *,
        stage: str,
        level: str,
        message: str,
        article_id: str | None = None,
        details: Mapping[str, Any] | None = None,
        provider: str | None = None,
        duration_ms: int | None = None,
    ) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                """
                insert into public.workflow_logs
                    (article_id, stage, level, message, details, provider, duration_ms)
                values (%s::uuid, %s, %s::public.log_level, %s, %s::jsonb, %s, %s)
                """,
                (
                    article_id,
                    stage,
                    level,
                    message,
                    json.dumps(dict(details or {}), ensure_ascii=False),
                    provider,
                    duration_ms,
                ),
            )


__all__ = [
    "ArticleRecord",
    "InsertOutcome",
    "PostgresIngestionStore",
]
