from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_MAX_RETRIES = 3
DEFAULT_BASE_DELAY_SECONDS = 60
DEFAULT_MAX_DELAY_SECONDS = 3600


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class RetryPolicy:
    max_retries: int = DEFAULT_MAX_RETRIES
    base_delay_seconds: int = DEFAULT_BASE_DELAY_SECONDS
    max_delay_seconds: int = DEFAULT_MAX_DELAY_SECONDS

    @classmethod
    def from_controls(cls, controls: Mapping[str, Any] | None) -> RetryPolicy:
        raw = (controls or {}).get("retry_policy")
        policy = raw if isinstance(raw, Mapping) else {}
        return cls(
            max_retries=max(0, _as_int(policy.get("max_retries"), DEFAULT_MAX_RETRIES)),
            base_delay_seconds=max(
                1, _as_int(policy.get("base_delay_seconds"), DEFAULT_BASE_DELAY_SECONDS)
            ),
            max_delay_seconds=max(
                1, _as_int(policy.get("max_delay_seconds"), DEFAULT_MAX_DELAY_SECONDS)
            ),
        )

    def delay_for(self, attempt: int) -> int:
        """Exponential backoff for the given zero-based attempt number."""
        delay = self.base_delay_seconds * (2 ** max(0, attempt))
        return min(self.max_delay_seconds, delay)


def read_controls(store: Any) -> dict[str, Any]:
    try:
        controls = store.get_production_controls()
    except Exception:
        logger.exception("failed to read production controls")
        return {}
    return dict(controls) if isinstance(controls, Mapping) else {}


def production_pause_reason(store: Any) -> str | None:
    """Why new work must not start right now, or None when production may run."""
    controls = read_controls(store)
    if bool(controls.get("kill_switch")):
        return "Kill switch aktif"

    cap = _as_int(controls.get("daily_video_cap"), 0)
    if cap > 0:
        try:
            completed = int(store.count_completed_videos_today())
        except Exception:
            logger.exception("failed to count today's completed videos")
            completed = 0
        if completed >= cap:
            return f"Batas video harian tercapai ({completed}/{cap})"

    limits = controls.get("quota_limits")
    if isinstance(limits, Mapping):
        checks = (
            ("gemini", "gemini_request", "Gemini request", limits.get("gemini")),
            ("workers_ai", "image", "Gambar Workers AI", limits.get("workers_ai")),
            (None, "tts", "Karakter TTS", limits.get("tts")),
        )
        for provider, usage_type, label, raw_limit in checks:
            if not isinstance(raw_limit, Mapping):
                continue
            limit_key = {
                "gemini_request": "daily_request_limit",
                "image": "daily_image_limit",
                "tts": "daily_character_limit",
            }[usage_type]
            limit = _as_int(raw_limit.get(limit_key), 0)
            if limit <= 0:
                continue
            try:
                used = float(store.get_daily_usage(provider, usage_type))
            except Exception:
                logger.exception("failed to read daily usage", extra={"usage_type": usage_type})
                continue
            if used >= limit:
                return f"Kuota {label} harian tercapai ({used:.0f}/{limit})"
    return None


def schedule_or_fail(
    store: Any,
    job: Mapping[str, Any],
    worker_id: str,
    *,
    stage: str,
    error: str,
    permanent: bool = False,
    pause: bool = False,
) -> str:
    """Record a failure: schedule a backoff retry or mark the job failed.

    Returns "failed", "retry" or "lost" (lease no longer owned).
    """
    job_id = str(job["id"])
    retry_count = max(0, _as_int(job.get("retry_count"), 0))
    policy = RetryPolicy.from_controls(read_controls(store))
    error_text = error[:4000]

    if permanent or retry_count >= policy.max_retries:
        if store.fail_job(job_id, worker_id, stage=stage, error=error_text):
            return "failed"
        return "lost"

    if pause:
        delay = policy.max_delay_seconds
        next_count = retry_count
    else:
        delay = policy.delay_for(retry_count)
        next_count = retry_count + 1

    scheduled = store.schedule_retry(
        job_id,
        worker_id,
        stage=stage,
        error=error_text,
        retry_count=next_count,
        delay_seconds=delay,
        max_retries=policy.max_retries,
    )
    return "retry" if scheduled else "lost"
