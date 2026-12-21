from __future__ import annotations

import json

from condend_worker.config import Settings
from condend_worker.ops.r2_setup import (
    build_cors_rules,
    build_lifecycle_rules,
    build_setup_plan,
    run_r2_setup,
)


def make_settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


def test_cors_allows_only_configured_origin_and_upload_headers() -> None:
    rules = build_cors_rules(["https://dashboard.example.com"], 3600)

    assert len(rules) == 1
    rule = rules[0]
    assert rule["AllowedOrigins"] == ["https://dashboard.example.com"]
    assert rule["AllowedMethods"] == ["PUT", "GET", "HEAD"]
    assert "Content-Type" in rule["AllowedHeaders"]
    assert "ETag" in rule["ExposeHeaders"]
    assert rule["MaxAgeSeconds"] == 3600


def test_lifecycle_aborts_multipart_and_expires_only_tmp_prefix() -> None:
    rules = build_lifecycle_rules(tmp_retention_days=7, abort_multipart_days=1)

    assert len(rules) == 2
    abort_rule, expire_rule = rules
    assert abort_rule["AbortIncompleteMultipartUpload"] == {"DaysAfterInitiation": 1}
    assert expire_rule["Filter"] == {"Prefix": "tmp/"}
    assert expire_rule["Expiration"] == {"Days": 7}
    # Final assets and videos are deleted by the app after publish/retention_days.
    assert all("Expiration" not in rule or rule["Filter"]["Prefix"] == "tmp/" for rule in rules)


def test_dry_run_prints_plan_without_credentials(capsys) -> None:  # type: ignore[no-untyped-def]
    settings = make_settings(
        r2_bucket_name="condend-media",
        r2_allowed_origins=["https://app.example.com"],
    )

    assert run_r2_setup(settings, dry_run=True) == 0

    plan = json.loads(capsys.readouterr().out)
    assert plan["bucket"] == "condend-media"
    assert plan["cors"][0]["AllowedOrigins"] == ["https://app.example.com"]
    assert plan["lifecycle"][1]["ID"] == "expire-tmp-objects"


def test_missing_credentials_returns_2_without_network(capsys) -> None:  # type: ignore[no-untyped-def]
    assert run_r2_setup(make_settings(), dry_run=False) == 2
    assert "R2_ACCOUNT_ID" in capsys.readouterr().err


def test_setup_plan_contains_endpoint_when_account_set() -> None:
    plan = build_setup_plan(make_settings(r2_account_id="abc123", r2_bucket_name="media"))

    assert plan["endpoint"] == "https://abc123.r2.cloudflarestorage.com"
