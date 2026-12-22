from __future__ import annotations

import json
import os
import uuid

import psycopg
import pytest
from psycopg.rows import dict_row

from condend_worker.config import Settings
from condend_worker.media.config import MediaSettings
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


def test_claim_video_job_includes_approved_and_media_stages_but_not_rendering(
    db: psycopg.Connection,
) -> None:
    approved = new_job(db, new_article(db, "approved"), priority=1_000_500)
    db.execute("update public.video_jobs set status = 'approved' where id = %s", (approved,))
    asset_stage = new_job(db, new_article(db, "asset-stage"), priority=1_000_450)
    db.execute(
        "update public.video_jobs set status = 'asset_generating' where id = %s",
        (asset_stage,),
    )
    rendering = new_job(db, new_article(db, "rendering"), priority=1_000_600)
    db.execute(
        """
        update public.video_jobs
           set status = 'rendering', current_stage = 'rendering'
         where id = %s
        """,
        (rendering,),
    )

    first = db.execute(
        "select * from public.claim_video_job(%s, %s)", ("media-worker", 60)
    ).fetchone()
    assert first["id"] == approved
    assert first["lease_owner"] == "media-worker"

    second = db.execute(
        "select * from public.claim_video_job(%s, %s)", ("media-worker", 60)
    ).fetchone()
    assert second["id"] == asset_stage

    remaining = db.execute(
        "select * from public.claim_video_job(%s, %s)", ("media-worker", 60)
    ).fetchone()
    assert remaining is None


def test_claim_render_job_honors_concurrency_and_expired_leases(db: psycopg.Connection) -> None:
    first = new_job(db, new_article(db, "render-first"), priority=1_000_700)
    second = new_job(db, new_article(db, "render-second"), priority=1_000_800)
    db.execute(
        """
        update public.video_jobs
           set status = 'rendering', current_stage = 'rendering'
         where id in (%s, %s)
        """,
        (first, second),
    )
    db.execute(
        """
        insert into public.app_settings (key, value) values ('concurrency', '{"render": 1}'::jsonb)
        on conflict (key) do update set value = excluded.value
        """
    )

    claimed = db.execute(
        "select * from public.claim_render_job(%s, %s)", ("render-worker", 900)
    ).fetchone()
    assert claimed["id"] == second
    assert claimed["lease_owner"] == "render-worker"

    # Concurrency limit 1 is reached while the lease is active.
    blocked = db.execute(
        "select * from public.claim_render_job(%s, %s)", ("render-worker-2", 900)
    ).fetchone()
    assert blocked is None

    # Content workers never claim rendering jobs.
    content = db.execute(
        "select * from public.claim_video_job(%s, %s)", ("media-worker", 60)
    ).fetchone()
    assert content is None

    db.execute(
        "update public.video_jobs set lease_expires_at = now() - interval '1 minute' where id = %s",
        (second,),
    )
    reclaimed = db.execute(
        "select * from public.claim_render_job(%s, %s)", ("render-worker-2", 900)
    ).fetchone()
    assert reclaimed["id"] == second
    assert reclaimed["lease_owner"] == "render-worker-2"

    # Explicit job id only claims that rendering job.
    db.execute(
        """
        update public.video_jobs
           set lease_owner = null, lease_expires_at = null
         where id in (%s, %s)
        """,
        (first, second),
    )
    targeted = db.execute(
        "select * from public.claim_render_job(%s, %s, %s)",
        ("render-worker-3", 900, first),
    ).fetchone()
    assert targeted["id"] == first
    assert targeted["lease_owner"] == "render-worker-3"

    privileges = db.execute(
        """
        select
          has_function_privilege(
            'authenticated', 'public.claim_render_job(text, integer, uuid)', 'execute'
          ) as authenticated_can_execute,
          has_function_privilege(
            'service_role', 'public.claim_render_job(text, integer, uuid)', 'execute'
          ) as service_can_execute
        """
    ).fetchone()
    assert privileges["authenticated_can_execute"] is False
    assert privileges["service_can_execute"] is True


def test_claim_render_job_rejects_blank_worker_and_small_lease(db: psycopg.Connection) -> None:
    with pytest.raises(psycopg.errors.InvalidParameterValue), db.transaction():
        db.execute("select * from public.claim_render_job(%s, %s)", ("   ", 60))

    with pytest.raises(psycopg.errors.InvalidParameterValue), db.transaction():
        db.execute("select * from public.claim_render_job(%s, %s)", ("worker-a", 2))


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
    with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction():
        db.execute("select * from public.claim_render_job(%s, %s)", ("dashboard-admin", 60))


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


def test_phase4_store_media_assets_usage_videos_and_retention() -> None:
    assert DB_URL is not None
    job_id: uuid.UUID | None = None
    article_id: uuid.UUID | None = None
    settings = Settings(
        _env_file=None,
        supabase_db_url=DB_URL,
        worker_id=f"it-phase4-{uuid.uuid4().hex[:8]}",
        worker_lease_seconds=30,
        worker_heartbeat_interval_seconds=10,
        worker_poll_interval_seconds=0.1,
    )
    pool = create_pool(settings)
    store = PostgresJobStore(pool)
    try:
        with psycopg.connect(DB_URL, row_factory=dict_row) as setup_conn:
            article_id = new_article(setup_conn, "phase4-e2e")
            job_id = new_job(setup_conn, article_id, priority=2_100_000)
            setup_conn.execute(
                """
                update public.video_jobs
                   set status = 'approved', current_stage = 'approved'
                 where id = %s
                """,
                (job_id,),
            )
            setup_conn.commit()

        claimed = store.claim_next_job(settings.worker_id, 60)
        assert claimed is not None
        assert claimed["id"] == job_id
        assert claimed["status"] == "approved"
        assert claimed["lease_owner"] == settings.worker_id

        media_row = store.get_media_settings_row()
        assert media_row["tts"]["provider"] == "edge_tts"
        assert media_row["tts"]["voice"] == "id-ID-GadisNeural"
        assert media_row["subtitle"]["burn_in"] is True
        assert media_row["branding"]["name"] == "Condend"
        assert media_row["motion"]["fps"] == 30
        assert media_row["image_style"]["style"].startswith("Editorial news illustration")
        assert media_row["retention_days"] == 3
        assert media_row["concurrency"]["render"] == 1
        assert media_row["kill_switch"] is False
        media = MediaSettings.from_row(media_row)
        assert (media.video.width, media.video.height, media.video.fps) == (1080, 1920, 30)
        assert media.tts.provider == "edge_tts"

        store.replace_scenes(
            str(job_id),
            [
                {
                    "scene_order": 1,
                    "duration_seconds": 20.0,
                    "narration": "Narasi pertama.",
                    "subtitle_text": "Narasi pertama.",
                    "visual_type": "ai_image",
                    "visual_prompt": "Gedung pemerintahan",
                    "negative_prompt": "teks",
                    "motion_preset": "zoom_in",
                    "transition": "fade",
                    "asset_requirements": "9:16",
                },
                {
                    "scene_order": 2,
                    "duration_seconds": 20.0,
                    "narration": "Narasi kedua.",
                    "subtitle_text": "Narasi kedua.",
                    "visual_type": "motion_graphic",
                    "visual_prompt": "Narasi kedua.",
                    "negative_prompt": None,
                    "motion_preset": "ken_burns",
                    "transition": "fade",
                    "asset_requirements": "9:16",
                },
            ],
        )
        scenes = store.get_scenes(str(job_id))
        assert len(scenes) == 2
        first_scene_id = str(scenes[0]["id"])
        second_scene_id = str(scenes[1]["id"])

        asset = store.insert_media_asset(
            job_id=str(job_id),
            scene_id=first_scene_id,
            asset_type="ai_image",
            source="ai_generated",
            storage_key=f"jobs/{job_id}/assets/scene-01.png",
            mime_type="image/png",
            size_bytes=12345,
            width=1080,
            height=1920,
            checksum="abc123",
            license_info={"provider": "Cloudflare Workers AI", "ai_generated": True},
            provider="workers_ai",
            metadata={"prompt": "Gedung pemerintahan", "seed": 42, "model": "flux-1-schnell"},
        )
        assert asset["job_id"] == job_id
        assert asset["scene_id"] == uuid.UUID(first_scene_id)
        assert asset["type"] == "ai_image"
        assert asset["source"] == "ai_generated"
        assert asset["status"] == "ready"
        assert asset["metadata"] == {
            "prompt": "Gedung pemerintahan",
            "seed": 42,
            "model": "flux-1-schnell",
        }
        assert asset["license_info"]["ai_generated"] is True

        fetched_asset = store.get_media_asset(str(asset["id"]))
        assert fetched_asset is not None
        assert fetched_asset["storage_key"] == f"jobs/{job_id}/assets/scene-01.png"
        assert [str(item["id"]) for item in store.get_job_assets(str(job_id))] == [str(asset["id"])]

        store.update_scene_asset(
            first_scene_id,
            asset_id=str(asset["id"]),
            generation_status="completed",
            generation_error=None,
        )
        store.update_scene_asset(
            second_scene_id,
            asset_id=None,
            generation_status="failed",
            generation_error="provider down",
        )
        refreshed = {str(scene["id"]): scene for scene in store.get_scenes(str(job_id))}
        assert refreshed[first_scene_id]["generation_status"] == "completed"
        assert str(refreshed[first_scene_id]["asset_id"]) == str(asset["id"])
        assert refreshed[first_scene_id]["generation_error"] is None
        assert refreshed[second_scene_id]["generation_status"] == "failed"
        assert refreshed[second_scene_id]["generation_error"] == "provider down"

        store.update_scene_timeline(
            str(job_id),
            [
                {"scene_id": first_scene_id, "start_seconds": 0.0, "duration_seconds": 1.25},
                {"scene_id": second_scene_id, "start_seconds": 1.25, "duration_seconds": 2.75},
            ],
        )
        refreshed = store.get_scenes(str(job_id))
        assert float(refreshed[0]["start_seconds"]) == 0.0
        assert float(refreshed[0]["duration_seconds"]) == 1.25
        assert float(refreshed[1]["start_seconds"]) == 1.25
        assert float(refreshed[1]["duration_seconds"]) == 2.75

        workers_before = store.get_daily_usage("workers_ai", "image")
        all_before = store.get_daily_usage(None, "image")
        store.record_provider_usage(
            provider="workers_ai",
            usage_type="image",
            units=1,
            unit_label="image",
            job_id=str(job_id),
            metadata={"scene_order": 1},
            estimated_cost_usd=0.0,
        )
        store.record_provider_usage(
            provider="pollinations",
            usage_type="image",
            units=1,
            unit_label="image",
            job_id=str(job_id),
        )
        store.record_provider_usage(
            provider="workers_ai",
            usage_type="image",
            units=2,
            unit_label="image",
            job_id=str(job_id),
        )
        assert store.get_daily_usage("workers_ai", "image") == workers_before + 3
        assert store.get_daily_usage(None, "image") == all_before + 4
        assert store.get_daily_usage("workers_ai", "tts") == 0.0

        failed_video = store.upsert_generated_video(
            job_id=str(job_id),
            article_id=str(article_id),
            storage_key=None,
            thumbnail_key=None,
            subtitle_key=None,
            duration_seconds=None,
            width=None,
            height=None,
            fps=None,
            file_size_bytes=None,
            qc_status="failed",
            qc_details={"passed": False, "failed_checks": ["visual_quality"]},
        )
        assert failed_video["qc_status"] == "failed"
        assert failed_video["deleted_at"] is None
        video_id = str(failed_video["id"])

        passed_video = store.upsert_generated_video(
            job_id=str(job_id),
            article_id=str(article_id),
            storage_key=f"videos/{article_id}/{job_id}.mp4",
            thumbnail_key=f"videos/{article_id}/{job_id}.jpg",
            subtitle_key=f"videos/{article_id}/{job_id}.srt",
            duration_seconds=52.5,
            width=1080,
            height=1920,
            fps=30,
            file_size_bytes=12_345_678,
            qc_status="passed",
            qc_details={"passed": True, "checks": [{"id": "file_integrity", "passed": True}]},
        )
        assert str(passed_video["id"]) == video_id
        assert passed_video["qc_status"] == "passed"
        assert passed_video["subtitle_key"] == f"videos/{article_id}/{job_id}.srt"
        assert passed_video["deleted_at"] is None
        stored_video = store.get_generated_video(str(job_id))
        assert stored_video is not None
        assert float(stored_video["duration_seconds"]) == 52.5
        assert stored_video["qc_details"]["passed"] is True

        with psycopg.connect(DB_URL, row_factory=dict_row) as publish_conn:
            publish_conn.execute(
                "update public.generated_videos set published_at = now() where id = %s",
                (video_id,),
            )
            publish_conn.commit()
        due = {str(video["id"]) for video in store.list_videos_due_retention(3)}
        assert video_id in due

        store.mark_generated_video_deleted(video_id)
        deleted_video = store.get_generated_video(str(job_id))
        assert deleted_video is not None and deleted_video["deleted_at"] is not None
        due_after = {str(video["id"]) for video in store.list_videos_due_retention(3)}
        assert video_id not in due_after

        regenerated_video = store.upsert_generated_video(
            job_id=str(job_id),
            article_id=str(article_id),
            storage_key=f"videos/{article_id}/{job_id}.mp4",
            thumbnail_key=f"videos/{article_id}/{job_id}.jpg",
            subtitle_key=f"videos/{article_id}/{job_id}.srt",
            duration_seconds=52.5,
            width=1080,
            height=1920,
            fps=30,
            file_size_bytes=12_345_678,
            qc_status="passed",
            qc_details={"passed": True},
        )
        assert str(regenerated_video["id"]) == video_id
        assert regenerated_video["deleted_at"] is None

        with psycopg.connect(DB_URL, row_factory=dict_row) as render_conn:
            render_conn.execute(
                """
                update public.video_jobs
                   set status = 'rendering',
                       current_stage = 'rendering',
                       lease_owner = null,
                       lease_expires_at = null
                 where id = %s
                """,
                (job_id,),
            )
            render_conn.commit()
        render_job = store.claim_next_render_job(settings.worker_id, 900, str(job_id))
        assert render_job is not None
        assert render_job["id"] == job_id
        assert render_job["status"] == "rendering"
        assert render_job["lease_owner"] == settings.worker_id
    finally:
        pool.close()
        with psycopg.connect(DB_URL, autocommit=True) as cleanup:
            if job_id is not None:
                cleanup.execute("delete from public.provider_usage where job_id = %s", (job_id,))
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
