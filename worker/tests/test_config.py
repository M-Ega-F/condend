from __future__ import annotations

from pydantic import ValidationError

from condend_worker.config import Settings, default_worker_id


def make_settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


def test_defaults_are_safe_when_env_is_missing() -> None:
    settings = make_settings()
    assert settings.environment == "development"
    assert settings.log_level == "INFO"
    assert settings.port == 8000
    assert settings.worker_lease_seconds == 60
    assert settings.supabase_db_url is None
    assert settings.worker_id == default_worker_id()


def test_env_vars_are_read_and_list_is_json(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("WORKER_ID", "nf-worker-1")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv(
        "R2_ALLOWED_ORIGINS", '["https://app.example.com/", "http://localhost:3000"]'
    )

    settings = Settings(_env_file=None)

    assert settings.worker_id == "nf-worker-1"
    assert settings.log_level == "DEBUG"
    assert settings.r2_allowed_origins == ["https://app.example.com", "http://localhost:3000"]


def test_wildcard_r2_origin_is_rejected() -> None:
    try:
        make_settings(r2_allowed_origins=["*"])
    except ValidationError as exc:
        assert "origin" in str(exc)
    else:
        raise AssertionError("wildcard origin must not be accepted")


def test_heartbeat_must_be_shorter_than_lease() -> None:
    try:
        make_settings(worker_lease_seconds=30, worker_heartbeat_interval_seconds=30)
    except ValidationError as exc:
        assert "heartbeat" in str(exc)
    else:
        raise AssertionError("heartbeat >= lease must not be accepted")


def test_invalid_log_level_is_rejected() -> None:
    try:
        make_settings(log_level="verbose")
    except ValidationError:
        pass
    else:
        raise AssertionError("unknown log level must not be accepted")
