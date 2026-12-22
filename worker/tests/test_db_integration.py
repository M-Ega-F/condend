from __future__ import annotations

import json
import os
import uuid

import psycopg
import pytest
from psycopg.rows import dict_row

from condend_worker.config import Settings
from condend_worker.runner import JobRunner
from condend_worker.store import PostgresJobStore, create_pool
from tests.fakes import FakeGenerator

DB_URL = os.environ.get("CONDEND_INTEGRATION_DB_URL")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not DB_URL, reason="CONDEND_INTEGRATION_DB_URL is not set"),
]

JWT_CLAIMS = "select set_config('request.jwt.claims', %s, true)"


@pytest.fixture()
def db():
    with psycopg.connect(DB_URL, row_factory=dict_row) as conn:
        yield conn
        conn.rollback()


def new_article(conn: psycopg.Connection, label: str) -> uuid.UUID:
    suffix = uuid.uuid4().hex
    source_id = conn.execute(
        """
        insert into public.rss_sources (name, feed_url)
        values (%s, %s)
        returning id
        """,
        (f"test-{label}-{suffix[:8]}", f"https://integration.invalid/{suffix}/feed.xml"),
    ).fetchone()["id"]
    article_id = conn.execute(
        """
        insert into public.articles (source_id, title, canonical_url, normalized_url)
        values (%s, %s, %s, %s)
        returning id
        """,
        (
            source_id,
            f"Integration {label}",
            f"https://integration.invalid/{suffix}/article",
            f"https://integration.invalid/{suffix}/article",
        ),
    ).fetchone()["id"]
    return article_id


def new_job(conn: psycopg.Connection, article_id: uuid.UUID, priority: int) -> uuid.UUID:
    return conn.execute(
        "insert into public.video_jobs (article_id, priority) values (%s, %s) returning id",
        (article_id, priority),
    ).fetchone()["id"]


def set_jwt(
    conn: psycopg.Connection, *, email: str | None = None, role: str = "authenticated"
) -> None:
    claims = {"role": role, "sub": str(uuid.uuid4())}
    if email is not None:
        claims["email"] = email
    conn.execute(JWT_CLAIMS, (json.dumps(claims),))


def set_admin_emails(conn: psycopg.Connection, *emails: str) -> None:
    conn.execute(
        """
        insert into public.app_settings (key, value) values ('admin_emails', %s::jsonb)
        on conflict (key) do update set value = excluded.value
        """,
        (json.dumps(list(emails)),),
    )


def test_claim_respects_priority_and_active_lease(db: psycopg.Connection) -> None:
    low = new_job(db, new_article(db, "low"), priority=1_000_100)
    high = new_job(db, new_article(db, "high"), priority=1_000_200)

    claimed = db.execute(
        "select * from public.claim_video_job(%s, %s)", ("worker-a", 60)
    ).fetchone()
    assert claimed["id"] == high
    assert claimed["lease_owner"] == "worker-a"
    assert claimed["lease_expires_at"] is not None
    assert claimed["started_at"] is not None
    assert claimed["status"] == "queued"

    # Active lease: another worker must not get the same job.
    again = db.execute(
        "select * from public.claim_video_job(%s, %s, %s)", ("worker-b", 60, high)
    ).fetchone()
    assert again is None

    # Next claim gets the remaining job.
    second = db.execute("select * from public.claim_video_job(%s, %s)", ("worker-b", 60)).fetchone()
    assert second["id"] == low
    assert second["lease_owner"] == "worker-b"


def test_expired_lease_can_be_reclaimed_and_renewal_checks_owner(db: psycopg.Connection) -> None:
    job_id = new_job(db, new_article(db, "lease"), priority=1_000_300)
    db.execute("select * from public.claim_video_job(%s, %s, %s)", ("worker-a", 60, job_id))

    wrong_owner = db.execute(
        "select public.renew_video_job_lease(%s, %s, %s) as renewed", (job_id, "worker-b", 60)
    ).fetchone()
    assert wrong_owner["renewed"] is False

    owner = db.execute(
        "select public.renew_video_job_lease(%s, %s, %s) as renewed", (job_id, "worker-a", 60)
    ).fetchone()
    assert owner["renewed"] is True

    db.execute(
        "update public.video_jobs set lease_expires_at = now() - interval '1 minute' where id = %s",
        (job_id,),
    )
    reclaimed = db.execute(
        "select * from public.claim_video_job(%s, %s, %s)", ("worker-b", 60, job_id)
    ).fetchone()
    assert reclaimed["id"] == job_id
    assert reclaimed["lease_owner"] == "worker-b"


def test_claim_rejects_blank_worker_and_small_lease(db: psycopg.Connection) -> None:
    with pytest.raises(psycopg.errors.InvalidParameterValue), db.transaction():
        db.execute("select * from public.claim_video_job(%s, %s)", ("   ", 60))

    with pytest.raises(psycopg.errors.InvalidParameterValue), db.transaction():
        db.execute("select * from public.claim_video_job(%s, %s)", ("worker-a", 2))


def test_claim_skips_completed_jobs(db: psycopg.Connection) -> None:
    article_id = new_article(db, "completed")
    job_id = new_job(db, article_id, priority=1_000_400)
    db.execute("update public.video_jobs set status = 'completed' where id = %s", (job_id,))

    claimed = db.execute(
        "select * from public.claim_video_job(%s, %s, %s)", ("worker-a", 60, job_id)
    ).fetchone()
    assert claimed is None


def test_rls_blocks_non_admin_authenticated_and_anon(db: psycopg.Connection) -> None:
    new_article(db, "rls-outsider")
    set_admin_emails(db, "boss@example.com")

    db.execute("set local role authenticated")
    set_jwt(db, email="outsider@example.com")

    assert db.execute("select public.is_admin() as ok").fetchone()["ok"] is False
    assert db.execute("select count(*) as n from public.articles").fetchone()["n"] == 0
    with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction():
        db.execute(
            "insert into public.rss_sources (name, feed_url) values ('x', 'https://x.invalid/rss')"
        )

    db.execute("reset role")
    db.execute("set local role anon")
    with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction():
        db.execute("select count(*) from public.articles")


def test_rls_allows_allowlisted_admin_and_keeps_audit_tables_read_only(
    db: psycopg.Connection,
) -> None:
    article_id = new_article(db, "rls-admin")
    set_admin_emails(db, "boss@example.com")

    db.execute("set local role authenticated")
    set_jwt(db, email="Boss@Example.com")

    assert db.execute("select public.is_admin() as ok").fetchone()["ok"] is True
    visible = db.execute(
        "select count(*) as n from public.articles where id = %s", (article_id,)
    ).fetchone()
    assert visible["n"] == 1
    assert db.execute("select count(*) as n from public.app_settings").fetchone()["n"] > 0

    updated = db.execute(
        "update public.articles set title = 'Renamed by admin' where id = %s returning title",
        (article_id,),
    ).fetchone()
    assert updated["title"] == "Renamed by admin"

    with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction():
        db.execute(
            "insert into public.workflow_logs (stage, message) "
            "values ('rls', 'admin cannot write logs')"
        )

    # Dashboard users cannot call worker-only queue functions.
    with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction():
        db.execute("select * from public.claim_video_job(%s, %s)", ("dashboard-admin", 60))


def test_worker_store_end_to_end_against_postgres() -> None:
    assert DB_URL is not None
    job_id: uuid.UUID | None = None
    article_id: uuid.UUID | None = None
    settings = Settings(
        _env_file=None,
        supabase_db_url=DB_URL,
        worker_id=f"it-worker-{uuid.uuid4().hex[:8]}",
        worker_lease_seconds=30,
        worker_heartbeat_interval_seconds=10,
        worker_poll_interval_seconds=0.1,
    )
    pool = create_pool(settings)
    store = PostgresJobStore(pool)
    try:
        with psycopg.connect(DB_URL, row_factory=dict_row) as setup_conn:
            article_id = new_article(setup_conn, "worker-e2e")
            job_id = new_job(setup_conn, article_id, priority=2_000_000)
            setup_conn.commit()

        claimed = store.claim_next_job(settings.worker_id, settings.worker_lease_seconds)
        assert claimed is not None
        assert claimed["id"] == job_id
        assert claimed["lease_owner"] == settings.worker_id

        runner = JobRunner(
            store,
            worker_id=settings.worker_id,
            lease_seconds=settings.worker_lease_seconds,
            heartbeat_interval_seconds=settings.worker_heartbeat_interval_seconds,
            generator=FakeGenerator(),
        )
        assert runner.process(claimed) is True

        with psycopg.connect(DB_URL, row_factory=dict_row) as check_conn:
            row = check_conn.execute(
                """
                select status, current_stage, progress, lease_owner, lease_expires_at, completed_at
                from public.video_jobs where id = %s
                """,
                (job_id,),
            ).fetchone()
            logs = check_conn.execute(
                """
                select stage, level from public.workflow_logs
                where job_id = %s order by created_at, id
                """,
                (job_id,),
            ).fetchall()
            analysis_count = check_conn.execute(
                "select count(*) as n from public.article_analysis where article_id = %s",
                (article_id,),
            ).fetchone()["n"]
            script_count = check_conn.execute(
                "select count(*) as n from public.video_scripts where article_id = %s",
                (article_id,),
            ).fetchone()["n"]
            scene_count = check_conn.execute(
                "select count(*) as n from public.video_scenes where job_id = %s",
                (job_id,),
            ).fetchone()["n"]

        assert row["status"] == "awaiting_review"
        assert row["current_stage"] == "awaiting_review"
        assert row["progress"] == 90
        assert row["lease_owner"] is None
        assert row["lease_expires_at"] is None
        assert [(log["stage"], log["level"]) for log in logs] == [("awaiting_review", "info")]
        assert analysis_count == 1
        assert script_count == 1
        assert scene_count == 3
    finally:
        pool.close()
        with psycopg.connect(DB_URL, autocommit=True) as cleanup:
            if job_id is not None:
                cleanup.execute("delete from public.workflow_logs where job_id = %s", (job_id,))
                cleanup.execute("delete from public.video_jobs where id = %s", (job_id,))
            if article_id is not None:
                cleanup.execute("delete from public.articles where id = %s", (article_id,))
            cleanup.execute(
                """
                delete from public.rss_sources s
                where s.feed_url like 'https://integration.invalid/%'
                  and not exists (select 1 from public.articles a where a.source_id = s.id)
                """
            )
