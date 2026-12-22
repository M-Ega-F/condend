from __future__ import annotations

import argparse
import sys
import urllib.error
import urllib.request
from collections.abc import Sequence
from datetime import date
from uuid import UUID

from condend_worker import __version__
from condend_worker.config import Settings
from condend_worker.logging_setup import configure_logging


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="condend-worker", description="Condend RSS-to-Video pipeline worker"
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    serve_cmd = sub.add_parser("serve", help="Run the always-on worker loop")
    serve_cmd.add_argument(
        "--once", action="store_true", help="Claim and process at most one job, then exit"
    )

    render_cmd = sub.add_parser(
        "render", help="Run the one-off render job (compose, QC, upload to library)"
    )
    render_mode = render_cmd.add_mutually_exclusive_group()
    render_mode.add_argument(
        "--once", action="store_true", help="Claim and process at most one render job, then exit"
    )
    render_mode.add_argument("--job-id", type=UUID, help="Render one specific job, then exit")

    retention_cmd = sub.add_parser(
        "retention-cleanup", help="Delete expired final videos from storage (keeps metadata)"
    )
    retention_cmd.add_argument(
        "--days", type=int, default=None, help="Override app_settings.retention_days"
    )
    sub.add_parser("r2-expiry-preview", help="Count expired R2 objects without deleting")

    rss_cmd = sub.add_parser("rss-poll", help="Poll RSS sources or import historical articles")
    rss_cmd.add_argument("--manual", action="store_true", help="Record the run as a manual trigger")
    rss_cmd.add_argument(
        "--historical",
        action="store_true",
        help="Import from the source sitemap archive instead of the live feed",
    )
    rss_cmd.add_argument(
        "--from", dest="range_from", type=_parse_date, default=None, metavar="YYYY-MM-DD"
    )
    rss_cmd.add_argument(
        "--to", dest="range_to", type=_parse_date, default=None, metavar="YYYY-MM-DD"
    )
    rss_cmd.add_argument("--source-id", default=None, help="Limit to one RSS source id")

    enqueue_cmd = sub.add_parser("enqueue", help="Queue a video job for an article")
    enqueue_cmd.add_argument("--article-id", required=True)
    enqueue_cmd.add_argument("--mode", choices=["auto", "manual_clips"], default=None)

    health_cmd = sub.add_parser("healthcheck", help="Call the local /healthz endpoint")
    health_cmd.add_argument(
        "--url", default=None, help="Defaults to http://127.0.0.1:$PORT/healthz"
    )

    r2_cmd = sub.add_parser("r2-setup", help="Create the R2 bucket and apply CORS + lifecycle")
    r2_cmd.add_argument(
        "--dry-run", action="store_true", help="Print CORS/lifecycle config without calling R2"
    )
    return parser


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid date {value!r}; expected YYYY-MM-DD") from exc


def _healthcheck(url: str, timeout: float = 3.0) -> int:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            status = response.status
            body = response.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"unhealthy: {exc}", file=sys.stderr)
        return 1
    print(body)
    return 0 if status == 200 else 1


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    settings = Settings()

    if args.command == "r2-setup":
        from condend_worker.ops.r2_setup import run_r2_setup

        return run_r2_setup(settings, dry_run=args.dry_run)

    configure_logging(settings.log_level, worker_id=settings.worker_id)

    if args.command == "serve":
        from condend_worker.service import serve

        return serve(settings, once=args.once)

    if args.command == "healthcheck":
        url = args.url or f"http://127.0.0.1:{settings.port}/healthz"
        return _healthcheck(url)

    if args.command == "rss-poll":
        from condend_worker.pipeline import rss_poll

        if args.historical and (args.range_from is None or args.range_to is None):
            print("rss-poll --historical requires --from and --to", file=sys.stderr)
            return 2
        return rss_poll.run(
            settings,
            manual=args.manual,
            historical=args.historical,
            range_from=args.range_from,
            range_to=args.range_to,
            source_id=args.source_id,
        )

    if args.command == "enqueue":
        from condend_worker.pipeline.enqueue import enqueue_article

        return enqueue_article(settings, args.article_id, args.mode)

    if args.command == "render":
        from condend_worker.pipeline import render

        return render.run(
            settings, once=args.once, job_id=str(args.job_id) if args.job_id else None
        )

    if args.command == "retention-cleanup":
        import json

        from condend_worker.pipeline.retention import run_retention_cleanup
        from condend_worker.storage import build_storage
        from condend_worker.store import PostgresJobStore, create_pool

        pool = create_pool(settings)
        try:
            store = PostgresJobStore(pool)
            storage = build_storage(settings)
            result = run_retention_cleanup(store, storage, retention_days=args.days, limit=500)
            print(json.dumps(result, ensure_ascii=False))
            return 0 if not result["errors"] else 1
        finally:
            pool.close()

    if args.command == "r2-expiry-preview":
        import json

        from condend_worker.pipeline.r2_expiry import run_r2_expiry
        from condend_worker.storage import build_storage
        from condend_worker.store import PostgresJobStore, create_pool

        pool = create_pool(settings)
        try:
            result = run_r2_expiry(PostgresJobStore(pool), build_storage(settings), dry_run=True)
            print(json.dumps(result, ensure_ascii=False))
            return 1 if result["errors"] else 0
        finally:
            pool.close()

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
