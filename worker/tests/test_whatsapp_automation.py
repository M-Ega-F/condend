import hashlib
import hmac
import json
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock
from uuid import uuid4

import pytest

from condend_worker.config import Settings
from condend_worker.net import HttpResponse
from condend_worker.whatsapp import (
    SessionResolutionError,
    WhatsAppBridge,
    approval_message,
    verify_signature,
)

SECRET = "a" * 32
SESSION = str(uuid4())
TOKEN = str(uuid4())


def test_session_lookup_tracks_recreated_session(monkeypatch):
    replacement = str(uuid4())
    replies = [
        [{"id": SESSION, "name": "condend", "status": "ready"}],
        [{"id": replacement, "name": "condend", "status": "ready"}],
    ]
    request = Mock(side_effect=lambda *args, **kwargs: HttpResponse(
        200, {}, json.dumps(replies.pop(0)).encode()
    ))
    monkeypatch.setattr("condend_worker.whatsapp.http_request", request)
    settings = Settings(
        _env_file=None, openwa_base_url="https://openwa.example",
        openwa_api_key="key", openwa_session_name="condend", openwa_webhook_secret=SECRET,
    )
    bridge = WhatsAppBridge(settings, Mock())
    assert bridge.configured()
    assert bridge.resolve_session() == SESSION
    assert bridge.resolve_session() == SESSION
    assert request.call_count == 1
    assert bridge.resolve_session(refresh=True) == replacement
    assert "name=condend" in request.call_args.args[1]
    assert request.call_args.kwargs["headers"] == {"X-API-Key": "key"}


def test_session_lookup_refuses_ambiguity_and_selects_singleton(monkeypatch):
    sessions = [
        {"id": SESSION, "status": "ready"},
        {"id": str(uuid4()), "status": "ready"},
    ]
    request = Mock(return_value=HttpResponse(200, {}, json.dumps(sessions).encode()))
    monkeypatch.setattr("condend_worker.whatsapp.http_request", request)
    settings = Settings(
        _env_file=None, openwa_base_url="https://openwa.example",
        openwa_api_key="key", openwa_webhook_secret=SECRET,
    )
    bridge = WhatsAppBridge(settings, Mock())
    with pytest.raises(SessionResolutionError, match="Multiple"):
        bridge.resolve_session()
    request.return_value = HttpResponse(200, {}, json.dumps(sessions[:1]).encode())
    assert bridge.resolve_session() == SESSION


def test_webhook_refreshes_session_on_rotation():
    settings = Settings(
        _env_file=None, openwa_base_url="https://openwa.example",
        openwa_api_key="key", openwa_webhook_secret=SECRET,
    )
    bridge = WhatsAppBridge(settings, Mock())
    bridge.resolve_session = Mock(side_effect=[str(uuid4()), SESSION])
    bridge._approve = Mock(return_value=True)
    body = json.dumps(delivery()).encode()
    assert bridge.webhook(body, signed(body)) == 200
    bridge._approve.assert_called_once_with("628123456789", TOKEN, "message-1")
    assert bridge.resolve_session.call_args.kwargs == {"refresh": True}


def delivery():
    return {
        "event": "message.received",
        "sessionId": SESSION,
        "idempotencyKey": "message-1",
        "data": {
            "from": "628123456789@c.us", "chatId": "628123456789@c.us",
            "body": f"APPROVE {TOKEN}", "type": "text", "fromMe": False,
            "isGroup": False, "kind": "individual",
        },
    }


def signed(body):
    return "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()


def test_signature_and_message_validation():
    body = json.dumps(delivery()).encode()
    assert verify_signature(body, signed(body), SECRET)
    assert not verify_signature(body + b" ", signed(body), SECRET)
    assert not verify_signature(body, signed(body), "short")
    assert approval_message(delivery(), SESSION) == ("628123456789", TOKEN, "message-1")
    assert approval_message(delivery(), str(uuid4())) is None
    for field, value in [("isGroup", True), ("fromMe", True), ("type", "image"),
                         ("from", "628123456789@lid"), ("body", "APPROVE invalid")]:
        payload = delivery()
        payload["data"][field] = value
        assert approval_message(payload, SESSION) is None


def test_webhook_rejects_forgery_before_database():
    settings = Settings(
        _env_file=None, openwa_base_url="https://openwa.example",
        openwa_api_key="key", openwa_session_id=SESSION, openwa_webhook_secret=SECRET,
    )
    pool = Mock()
    bridge = WhatsAppBridge(settings, pool)
    bridge.resolve_session = Mock(return_value=SESSION)
    body = json.dumps(delivery()).encode()
    assert bridge.webhook(body, "sha256=bad") == 401
    pool.connection.assert_not_called()
    bridge._approve = Mock(return_value=True)
    assert bridge.webhook(body, signed(body)) == 200
    bridge._approve.assert_called_once_with("628123456789", TOKEN, "message-1")


def test_approval_requires_current_allowlist_and_pending_job():
    settings = Settings(_env_file=None)
    conn = Mock()
    conn.transaction.return_value = nullcontext()
    pool = Mock()
    pool.connection.return_value = nullcontext(conn)
    conn.execute.return_value.fetchone.return_value = None
    assert not WhatsAppBridge(settings, pool)._approve("628123456789", TOKEN, "message-1")
    assert conn.execute.call_count == 1


def test_approval_checks_snapshot_and_updates_job_atomically():
    now = datetime.now(UTC)
    job = {
        "job_id": "job", "script_id": "script", "script_updated_at": now,
        "created_at": now, "article_id": "article", "production_mode": "auto",
        "status": "awaiting_review",
    }
    conn = Mock()
    conn.transaction.return_value = nullcontext()
    pool = Mock()
    pool.connection.return_value = nullcontext(conn)
    bridge = WhatsAppBridge(Settings(_env_file=None), pool)

    def query(row):
        result = Mock()
        result.fetchone.return_value = row
        return result

    conn.execute.side_effect = [
        query(job), query({"value": {"enabled": True, "numbers": ["628123456789"]}}),
        query({"id": "script", "status": "draft", "updated_at": now}),
        query({"idempotency_key": "message-1"}), Mock(), Mock(), Mock(),
    ]
    assert bridge._approve("628123456789", TOKEN, "message-1")
    statements = [call.args[0] for call in conn.execute.call_args_list]
    assert any("update public.video_scripts" in sql for sql in statements)
    assert any("update public.video_jobs" in sql for sql in statements)

    conn.execute.reset_mock()
    conn.execute.side_effect = [
        query(job), query({"value": {"enabled": True, "numbers": ["628123456789"]}}),
        query({"id": "script", "status": "draft", "updated_at": now + timedelta(seconds=1)}),
    ]
    assert not bridge._approve("628123456789", TOKEN, "message-2")
    assert conn.execute.call_count == 3


def test_dispatch_sends_script_and_records_result(monkeypatch):
    now = datetime.now(UTC)
    conn = Mock()
    conn.transaction.return_value = nullcontext()
    pool = Mock()
    pool.connection.return_value = nullcontext(conn)
    config = Mock()
    config.fetchone.return_value = {"value": {"enabled": True, "numbers": ["628123456789"]}}
    pending = Mock()
    pending.fetchall.return_value = [{
        "id": TOKEN, "job_id": "job", "script_id": "script", "recipient": "628123456789",
        "event": "awaiting_review", "script_updated_at": now, "attempts": 1,
    }]
    script = Mock()
    script.fetchone.return_value = {"full_text": "Isi script.", "updated_at": now,
                                    "status": "awaiting_review"}
    conn.execute.side_effect = [config, Mock(), pending, script, Mock()]
    send = Mock(return_value=HttpResponse(200, {}, b"{}"))
    monkeypatch.setattr("condend_worker.whatsapp.http_request", send)
    settings = Settings(
        _env_file=None, openwa_base_url="https://openwa.example",
        openwa_api_key="key", openwa_session_id=SESSION, openwa_webhook_secret=SECRET,
    )
    bridge = WhatsAppBridge(settings, pool)
    bridge.resolve_session = Mock(return_value=SESSION)
    bridge.dispatch()
    assert "Isi script." in send.call_args.kwargs["data"]["text"]
    assert f"APPROVE {TOKEN}" in send.call_args.kwargs["data"]["text"]
    assert "sent_at = now()" in conn.execute.call_args.args[0]
