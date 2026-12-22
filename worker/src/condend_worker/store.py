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

    # -- AI content pipeline (Phase 3) ----------------------------------
    def get_article(self, article_id: str) -> dict[str, Any] | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                select a.*, s.name as source_name, s.feed_url as source_feed_url,
                       s.website_url as source_website_url
                  from public.articles a
                  join public.rss_sources s on s.id = a.source_id
                 where a.id = %s::uuid
                """,
                (article_id,),
            ).fetchone()
        return dict(row) if row is not None else None

    def get_content_settings(self) -> dict[str, Any]:
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                select key, value from public.app_settings
                 where key in ('language', 'tone', 'ai', 'approval_required',
                               'eligibility_min_score')
                """
            ).fetchall()
        values = {row["key"]: row["value"] for row in rows}
        ai = values.get("ai") if isinstance(values.get("ai"), dict) else {}
        return {
            "language": values.get("language") or "id",
            "tone": values.get("tone") or "informatif",
            "prompt_version": ai.get("prompt_version") or "v1",
            "model": ai.get("text_model") or "gemini-2.5-flash",
            "approval_required": bool(values.get("approval_required", True)),
            "min_score": int(values.get("eligibility_min_score") or 60),
        }

    def get_analysis(self, article_id: str) -> dict[str, Any] | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                "select * from public.article_analysis where article_id = %s::uuid",
                (article_id,),
            ).fetchone()
        return dict(row) if row is not None else None

    def save_analysis(
        self,
        article_id: str,
        *,
        result: Mapping[str, Any],
        model: str,
        prompt_version: str,
        eligibility_status: str,
        rejection_reason: str | None,
    ) -> dict[str, Any]:
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                insert into public.article_analysis
                    (article_id, model, prompt_version, topic, summary, main_facts,
                     entities, dates_numbers, story_angle, quality_score,
                     eligibility_score, eligibility_status, estimated_duration_seconds,
                     rejection_reason, raw_response)
                values (%s::uuid, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb,
                        %s, %s, %s, %s::public.eligibility_status, %s, %s, %s::jsonb)
                on conflict (article_id) do update set
                    model = excluded.model,
                    prompt_version = excluded.prompt_version,
                    topic = excluded.topic,
                    summary = excluded.summary,
                    main_facts = excluded.main_facts,
                    entities = excluded.entities,
                    dates_numbers = excluded.dates_numbers,
                    story_angle = excluded.story_angle,
                    quality_score = excluded.quality_score,
                    eligibility_score = excluded.eligibility_score,
                    eligibility_status = excluded.eligibility_status,
                    estimated_duration_seconds = excluded.estimated_duration_seconds,
                    rejection_reason = excluded.rejection_reason,
                    raw_response = excluded.raw_response
                returning *
                """,
                (
                    article_id,
                    model,
                    prompt_version,
                    result["topic"],
                    result["summary"],
                    json.dumps(result["main_facts"], ensure_ascii=False),
                    json.dumps(result["entities"], ensure_ascii=False),
                    json.dumps(result["dates_numbers"], ensure_ascii=False),
                    result["story_angle"],
                    result["quality_score"],
                    result["eligibility_score"],
                    eligibility_status,
                    result["estimated_duration_seconds"],
                    rejection_reason,
                    json.dumps(dict(result), ensure_ascii=False),
                ),
            ).fetchone()
        assert row is not None
        return dict(row)

    def set_article_status(self, article_id: str, status: str) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                "update public.articles set status = %s::public.article_status where id = %s::uuid",
                (status, article_id),
            )

    def get_latest_script(self, article_id: str) -> dict[str, Any] | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                select * from public.video_scripts
                 where article_id = %s::uuid
                 order by version desc
                 limit 1
                """,
                (article_id,),
            ).fetchone()
        return dict(row) if row is not None else None

    def next_script_version(self, article_id: str) -> int:
        with self._pool.connection() as conn:
            row = conn.execute(
                "select coalesce(max(version), 0) + 1 as next from public.video_scripts "
                "where article_id = %s::uuid",
                (article_id,),
            ).fetchone()
        return int(row["next"]) if row is not None else 1

    def insert_script(
        self,
        article_id: str,
        job_id: str,
        *,
        result: Mapping[str, Any],
        model: str,
        prompt_version: str,
        language: str,
        tone: str,
    ) -> dict[str, Any]:
        with self._pool.connection() as conn:
            version_row = conn.execute(
                "select coalesce(max(version), 0) + 1 as next from public.video_scripts "
                "where article_id = %s::uuid",
                (article_id,),
            ).fetchone()
            version = int(version_row["next"]) if version_row is not None else 1
            row = conn.execute(
                """
                insert into public.video_scripts
                    (article_id, job_id, language, tone, version, hook, context,
                     main_story, supporting_facts, closing, full_text, word_count,
                     estimated_duration_seconds, status, model, prompt_version)
                values (%s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s, %s::jsonb, %s,
                        %s, %s, %s, 'draft', %s, %s)
                returning *
                """,
                (
                    article_id,
                    job_id,
                    language,
                    tone,
                    version,
                    result["hook"],
                    result["context"],
                    result["main_story"],
                    json.dumps(result["supporting_facts"], ensure_ascii=False),
                    result["closing"],
                    result["full_text"],
                    len(str(result["full_text"]).split()),
                    result["estimated_duration_seconds"],
                    model,
                    prompt_version,
                ),
            ).fetchone()
        assert row is not None
        return dict(row)

    def approve_script(self, script_id: str, approver_id: str | None = None) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                """
                update public.video_scripts
                   set status = 'approved', approved_by = %s::uuid, approved_at = now()
                 where id = %s::uuid
                """,
                (approver_id, script_id),
            )

    def get_scenes(self, job_id: str) -> list[dict[str, Any]]:
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select * from public.video_scenes where job_id = %s::uuid order by scene_order",
                (job_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def replace_scenes(self, job_id: str, scenes: list[Mapping[str, Any]]) -> None:
        with self._pool.connection() as conn, conn.transaction():
            conn.execute("delete from public.video_scenes where job_id = %s::uuid", (job_id,))
            for scene in scenes:
                conn.execute(
                    """
                    insert into public.video_scenes
                        (job_id, scene_order, duration_seconds, narration, subtitle_text,
                         visual_type, visual_prompt, negative_prompt, motion_preset,
                         transition, asset_requirements, prompt_pack)
                    values (%s::uuid, %s, %s, %s, %s, %s::public.visual_type, %s, %s,
                            %s, %s, %s, %s::jsonb)
                    """,
                    (
                        job_id,
                        scene["scene_order"],
                        scene["duration_seconds"],
                        scene["narration"],
                        scene["subtitle_text"],
                        scene["visual_type"],
                        scene["visual_prompt"],
                        scene["negative_prompt"],
                        scene["motion_preset"],
                        scene["transition"],
                        scene["asset_requirements"],
                        json.dumps(scene.get("prompt_pack") or {}, ensure_ascii=False),
                    ),
                )

    def delete_scenes(self, job_id: str) -> None:
        with self._pool.connection() as conn:
            conn.execute("delete from public.video_scenes where job_id = %s::uuid", (job_id,))

    def set_job_status(
        self,
        job_id: str,
        worker_id: str,
        *,
        status: str,
        stage: str,
        progress: int,
        release_lease: bool = False,
    ) -> bool:
        with self._pool.connection() as conn:
            cur = conn.execute(
                """
                update public.video_jobs
                   set status = %s::public.job_status,
                       current_stage = %s,
                       progress = %s,
                       lease_owner = case when %s then null else lease_owner end,
                       lease_expires_at = case when %s then null else lease_expires_at end,
                       updated_at = now()
                 where id = %s::uuid
                   and lease_owner = %s
                """,
                (status, stage, progress, release_lease, release_lease, job_id, worker_id),
            )
            return cur.rowcount == 1

    def fail_job(self, job_id: str, worker_id: str, *, stage: str, error: str) -> bool:
        with self._pool.connection() as conn:
            cur = conn.execute(
                """
                update public.video_jobs
                   set status = 'failed',
                       current_stage = %s,
                       last_error = left(%s, 4000),
                       lease_owner = null,
                       lease_expires_at = null,
                       completed_at = now(),
                       updated_at = now()
                 where id = %s::uuid
                   and lease_owner = %s
                   and status not in ('completed', 'cancelled')
                """,
                (stage, error, job_id, worker_id),
            )
            return cur.rowcount == 1

    def enqueue_article_job(
        self, article_id: str, production_mode: str | None = None
    ) -> dict[str, Any]:
        with self._pool.connection() as conn:
            existing = conn.execute(
                """
                select * from public.video_jobs
                 where article_id = %s::uuid
                   and status not in ('completed', 'failed', 'cancelled')
                 order by created_at
                 limit 1
                """,
                (article_id,),
            ).fetchone()
            if existing is not None:
                return dict(existing)
            row = conn.execute(
                """
                insert into public.video_jobs (article_id, production_mode, status, current_stage)
                values (%s::uuid, coalesce(%s, 'auto')::public.production_mode, 'queued', 'queued')
                returning *
                """,
                (article_id, production_mode),
            ).fetchone()
        assert row is not None
        return dict(row)
