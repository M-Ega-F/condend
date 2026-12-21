from __future__ import annotations

import argparse
import sys
import urllib.error
import urllib.request
from collections.abc import Sequence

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

    sub.add_parser("rss-poll", help="Run the scheduled RSS polling job (skeleton until Phase 2)")
    sub.add_parser("render", help="Run the one-off render job (skeleton until Phase 4)")

    health_cmd = sub.add_parser("healthcheck", help="Call the local /healthz endpoint")
    health_cmd.add_argument("--url", default=None, help="Defaults to http://127.0.0.1:$PORT/healthz")

    r2_cmd = sub.add_parser("r2-setup", help="Create the R2 bucket and apply CORS + lifecycle")
    r2_cmd.add_argument(
        "--dry-run", action="store_true", help="Print CORS/lifecycle config without calling R2"
    )
    return parser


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

        return rss_poll.run(settings)

    if args.command == "render":
        from condend_worker.pipeline import render

        return render.run(settings)

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
