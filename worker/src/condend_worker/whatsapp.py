from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import threading
import time
from typing import Any
from urllib.parse import urlencode, urlsplit
from uuid import UUID

from condend_worker.config import Settings
from condend_worker.net import http_request

logger = logging.getLogger(__name__)
NUMBER = re.compile(r"^[1-9][0-9]{7,14}$")
CHAT = re.compile(r"^([1-9][0-9]{7,14})@c\.us$")
APPROVE = re.compile(r"^APPROVE ([0-9a-fA-F-]{36})$")


class SessionResolutionError(RuntimeError):
    """OpenWA session could not be safely selected."""


def verify_signature(body: bytes, signature: str, secret: str) -> bool:
    if len(secret) < 32 or not re.fullmatch(r"sha256=[0-9a-f]{64}", signature):
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def approval_message(payload: Any, session_id: str) -> tuple[str, str, str] | None:
    """Return the verified delivery's recipient, approval token and deduplication key."""
    if not isinstance(payload, dict) or payload.get("event") != "message.received":
        return None
    if not session_id or payload.get("sessionId") != session_id:
        return None
    data = payload.get("data")
    key = payload.get("idempotencyKey")
    if not isinstance(data, dict) or not isinstance(key, str) or not 1 <= len(key) <= 512:
        return None
    if data.get("fromMe") is not False or data.get("isGroup") is not False:
        return None
    if data.get("type") != "text" or data.get("kind", "individual") != "individual":
        return None
    sender = CHAT.fullmatch(str(data.get("from") or ""))
    command = APPROVE.fullmatch(str(data.get("body") or "").strip())
    if not sender or not command or data.get("chatId") != data.get("from"):
        return None
    try:
        token = str(UUID(command.group(1)))
    except ValueError:
        return None
    return sender.group(1), token, key


class WhatsAppBridge:
    def __init__(self, settings: Settings, pool: Any) -> None:
        self.settings = settings
        self.pool = pool
        self._session_lock = threading.Lock()
        self._session_id: str | None = None
        self._session_expires = 0.0

    def configured(self) -> bool:
        return bool(
            self.settings.openwa_base_url
            and self.settings.openwa_api_key
            and len(self.settings.openwa_webhook_secret or "") >= 32
        )

    def base_url(self) -> str:
        base = (self.settings.openwa_base_url or "").rstrip("/")
        try:
            parsed = urlsplit(base)
            valid = (
                parsed.hostname and not parsed.username and not parsed.password
                and not parsed.query and not parsed.fragment
                and (parsed.scheme == "https" or (
                    parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}
                ))
            )
        except ValueError:
            valid = False
        if not valid:
            raise SessionResolutionError(
                "OpenWA base URL must use HTTPS (HTTP allowed for localhost)"
            )
        return base

    def resolve_session(self, *, refresh: bool = False) -> str:
        """Select a ready session visible to this API key, caching it briefly."""
        with self._session_lock:
            if not refresh and self._session_id and time.monotonic() < self._session_expires:
                return self._session_id
            self._session_id = None
            self._session_expires = 0.0
            base = self.base_url()
            name = self.settings.openwa_session_name
            sessions: set[str] = set()
            for offset in range(0, 10000, 1000):
                params: dict[str, str | int] = {"limit": 1000, "offset": offset}
                if name:
                    params["name"] = name
                try:
                    response = http_request(
                        "GET", f"{base}/api/sessions?{urlencode(params)}",
                        headers={"X-API-Key": self.settings.openwa_api_key or ""},
                        timeout=15, max_bytes=4 * 1024 * 1024,
                    )
                    if not 200 <= response.status < 300:
                        raise SessionResolutionError(f"OpenWA session list HTTP {response.status}")
                    items = json.loads(response.body)
                except SessionResolutionError:
                    raise
                except Exception as exc:
                    raise SessionResolutionError(
                        f"OpenWA session lookup failed ({type(exc).__name__})"
                    ) from exc
                if not isinstance(items, list):
                    raise SessionResolutionError("Invalid OpenWA session list")
                for item in items:
                    if not isinstance(item, dict) or item.get("status") != "ready":
                        continue
                    if name and item.get("name") != name:
                        continue
                    try:
                        sessions.add(str(UUID(str(item.get("id", "")))))
                    except ValueError:
                        continue
                if len(items) < 1000:
                    break
            else:
                raise SessionResolutionError("OpenWA session list exceeds lookup limit")
            if len(sessions) == 1:
                selected = next(iter(sessions))
            elif not name and self.settings.openwa_session_id in sessions:
                selected = self.settings.openwa_session_id
            elif not sessions:
                raise SessionResolutionError("No ready OpenWA session found")
            else:
                raise SessionResolutionError(
                    "Multiple ready OpenWA sessions; set OPENWA_SESSION_NAME"
                )
            self._session_id = selected
            self._session_expires = time.monotonic() + 60
            return selected

    def webhook(self, body: bytes, signature: str) -> int:
        if not self.configured():
            return 503
        if not verify_signature(body, signature, self.settings.openwa_webhook_secret or ""):
            return 401
        try:
            payload = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            return 400
        if not isinstance(payload, dict) or payload.get("event") != "message.received":
            return 200
        try:
            session = self.resolve_session()
            if payload.get("sessionId") != session:
                session = self.resolve_session(refresh=True)
        except SessionResolutionError as exc:
            logger.warning("%s", exc)
            return 503
        message = approval_message(payload, session)
        if message is None:
            return 200
        recipient, token, key = message
        self._approve(recipient, token, key)
        return 200

    def _approve(self, recipient: str, token: str, key: str) -> bool:
        with self.pool.connection() as conn, conn.transaction():
            # Lock the request and job before checking current settings and script state.
            row = conn.execute(
                """select o.job_id, o.script_id, o.script_updated_at, o.created_at,
                          j.article_id, j.production_mode, j.status
                     from public.whatsapp_outbox o
                     join public.video_jobs j on j.id = o.job_id
                    where o.id = %s::uuid and o.recipient = %s
                      and o.event = 'awaiting_review'
                    for update of j""",
                (token, recipient),
            ).fetchone()
            if not row or row["status"] != "awaiting_review":
                return False
            config = conn.execute(
                "select value from public.app_settings where key = 'whatsapp'"
            ).fetchone()
            cfg = config["value"] if config else {}
            if not cfg.get("enabled") or recipient not in (cfg.get("numbers") or []):
                return False
            # Expire approval links after 24 hours and require the current script snapshot.
            from datetime import UTC, datetime, timedelta

            if row["created_at"] < datetime.now(UTC) - timedelta(hours=24):
                return False
            script = conn.execute(
                """select id, status, updated_at from public.video_scripts
                    where article_id = %s
                    order by version desc, created_at desc limit 1 for update""",
                (row["article_id"],),
            ).fetchone()
            if (
                not script
                or script["id"] != row["script_id"]
                or script["updated_at"] != row["script_updated_at"]
                or script["status"] != "draft"
            ):
                return False
            receipt = conn.execute(
                """insert into public.whatsapp_receipts(idempotency_key) values (%s)
                   on conflict do nothing returning idempotency_key""",
                (key,),
            ).fetchone()
            if not receipt:
                return False
            deadline_days = 7
            if row["production_mode"] == "manual_clips":
                manual = conn.execute(
                    "select value from public.app_settings where key = 'manual_clips'"
                ).fetchone()
                deadline_days = int((manual["value"] if manual else {}).get("deadline_days", 7))
            conn.execute(
                """update public.video_scripts set status = 'approved', approved_at = now()
                   where id = %s""",
                (row["script_id"],),
            )
            if row["production_mode"] == "manual_clips":
                conn.execute(
                    """update public.video_jobs set status = 'awaiting_manual_assets',
                       current_stage = 'awaiting_manual_assets', progress = 50,
                       manual_deadline_at = case when %s > 0 then now() + make_interval(days => %s)
                                                 else null end,
                       last_error = null, lease_owner = null, lease_expires_at = null
                       where id = %s""",
                    (deadline_days, deadline_days, row["job_id"]),
                )
            else:
                conn.execute(
                    """update public.video_jobs set status = 'approved', current_stage = 'approved',
                       progress = 45, last_error = null, lease_owner = null, lease_expires_at = null
                       where id = %s""",
                    (row["job_id"],),
                )
            conn.execute(
                """insert into public.workflow_logs
                     (job_id, article_id, stage, level, message, details)
                   values (%s, %s, 'approved', 'info',
                           'Script disetujui melalui WhatsApp', %s::jsonb)""",
                (row["job_id"], row["article_id"], json.dumps({"script_id": str(row["script_id"]),
                                                             "recipient": recipient})),
            )
        return True

    def dispatch(self, stop: threading.Event | None = None) -> None:
        if not self.configured():
            return
        try:
            base = self.base_url()
            session = self.resolve_session()
        except SessionResolutionError as exc:
            logger.warning("%s", exc)
            return
        with self.pool.connection() as conn, conn.transaction():
            # Cancel queued messages for numbers removed from the allowlist.
            cfg_row = conn.execute(
                "select value from public.app_settings where key = 'whatsapp'"
            ).fetchone()
            cfg = cfg_row["value"] if cfg_row else {}
            if not cfg.get("enabled"):
                return
            numbers = cfg.get("numbers") or []
            conn.execute(
                """update public.whatsapp_outbox set cancelled_at = now()
                   where sent_at is null and failed_at is null and cancelled_at is null
                     and not (recipient = any(%s::text[]))
                     and (lease_until is null or lease_until < now())""",
                (numbers,),
            )
            rows = conn.execute(
                """with pending as (
                     select id from public.whatsapp_outbox
                      where sent_at is null and failed_at is null and cancelled_at is null
                        and recipient = any(%s::text[]) and next_attempt_at <= now()
                        and (lease_until is null or lease_until < now())
                      order by created_at for update skip locked limit 5
                   ) update public.whatsapp_outbox o
                        set lease_until = now() + interval '5 minutes', attempts = attempts + 1
                      from pending p where o.id = p.id returning o.*""",
                (numbers,),
            ).fetchall()
        for index, row in enumerate(rows):
            if stop is not None and stop.is_set():
                remaining = [str(item["id"]) for item in rows[index:]]
                with self.pool.connection() as conn:
                    conn.execute(
                        """update public.whatsapp_outbox
                           set lease_until = null, attempts = greatest(0, attempts - 1)
                           where id = any(%s::uuid[])""", (remaining,),
                    )
                break
            event = row["event"]
            script_text = ""
            if event == "awaiting_review":
                with self.pool.connection() as conn:
                    script = conn.execute(
                        """select s.full_text, s.updated_at, j.status
                           from public.video_scripts s join public.video_jobs j on j.id = %s
                           where s.id = %s""", (row["job_id"], row["script_id"]),
                    ).fetchone()
                    if (
                        not script or script["status"] != "awaiting_review"
                        or script["updated_at"] != row["script_updated_at"]
                    ):
                        conn.execute(
                            """update public.whatsapp_outbox set cancelled_at = now(),
                               lease_until = null where id = %s""", (row["id"],),
                        )
                        continue
                    script_text = str(script["full_text"])[:5000]
            text = {
                "awaiting_review": f"Script Condend menunggu review. Job {row['job_id']}.\n"
                                   f"{script_text}\n\n"
                                   f"Balas APPROVE {row['id']} untuk menyetujui.",
                "completed": f"Video Condend selesai. Job {row['job_id']}.",
                "failed": f"Produksi Condend gagal. Job {row['job_id']}. Periksa dashboard.",
            }[event]
            error = None
            try:
                response = http_request(
                    "POST", f"{base}/api/sessions/{session}/messages/send-text",
                    headers={"X-API-Key": self.settings.openwa_api_key or ""},
                    data={"chatId": f"{row['recipient']}@c.us", "text": text},
                    timeout=30, max_bytes=1024 * 1024,
                )
                if not 200 <= response.status < 300:
                    error = f"OpenWA HTTP {response.status}"
                    if response.status in {404, 409}:
                        with self._session_lock:
                            self._session_expires = 0.0
            except Exception as exc:
                error = f"OpenWA request failed ({type(exc).__name__})"
            with self.pool.connection() as conn:
                if error:
                    conn.execute(
                        """update public.whatsapp_outbox set lease_until = null, last_error = %s,
                           failed_at = case when attempts >= 8 then now() else null end,
                           next_attempt_at = now() + make_interval(secs => %s) where id = %s""",
                        (error, min(3600, 15 * 2 ** int(row["attempts"])), row["id"]),
                    )
                else:
                    conn.execute(
                        """update public.whatsapp_outbox set sent_at = now(), lease_until = null,
                           last_error = null where id = %s""", (row["id"],),
                    )
