from __future__ import annotations

import json
import logging
import sys
from typing import Any

from condend_worker.config import Settings

logger = logging.getLogger(__name__)

REQUIRED_R2_FIELDS = (
    "r2_account_id",
    "r2_access_key_id",
    "r2_secret_access_key",
    "r2_bucket_name",
)


def build_cors_rules(origins: list[str], max_age_seconds: int) -> list[dict[str, Any]]:
    """Browser uploads use presigned PUT URLs from the dashboard origin only."""
    return [
        {
            "AllowedOrigins": origins,
            "AllowedMethods": ["PUT", "GET", "HEAD"],
            "AllowedHeaders": ["Content-Type", "Range"],
            "ExposeHeaders": ["ETag", "Content-Length", "Content-Range"],
            "MaxAgeSeconds": max_age_seconds,
        }
    ]


def build_lifecycle_rules(
    *,
    tmp_prefix: str = "tmp/",
    tmp_retention_days: int = 7,
    abort_multipart_days: int = 1,
) -> list[dict[str, Any]]:
    """Only temporary objects expire automatically.

    Final media and videos follow per-record ``retention_days`` in the
    application so provenance metadata and thumbnails stay in Postgres.
    """
    return [
        {
            "ID": "abort-incomplete-multipart-uploads",
            "Status": "Enabled",
            "Filter": {"Prefix": ""},
            "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": abort_multipart_days},
        },
        {
            "ID": "expire-tmp-objects",
            "Status": "Enabled",
            "Filter": {"Prefix": tmp_prefix},
            "Expiration": {"Days": tmp_retention_days},
        },
    ]


def build_setup_plan(settings: Settings) -> dict[str, Any]:
    return {
        "bucket": settings.r2_bucket_name,
        "endpoint": settings.r2_endpoint_url,
        "cors": build_cors_rules(settings.r2_allowed_origins, settings.r2_cors_max_age_seconds),
        "lifecycle": build_lifecycle_rules(
            tmp_retention_days=settings.r2_tmp_retention_days,
            abort_multipart_days=settings.r2_abort_multipart_days,
        ),
    }


def run_r2_setup(settings: Settings, *, dry_run: bool = False) -> int:
    plan = build_setup_plan(settings)
    if dry_run:
        print(json.dumps(plan, indent=2))
        return 0

    missing = [field.upper() for field in REQUIRED_R2_FIELDS if not getattr(settings, field)]
    if missing:
        print(f"Missing R2 settings: {', '.join(missing)}", file=sys.stderr)
        return 2

    import boto3
    from botocore.config import Config
    from botocore.exceptions import ClientError

    client = boto3.client(
        "s3",
        endpoint_url=settings.r2_endpoint_url,
        aws_access_key_id=settings.r2_access_key_id,
        aws_secret_access_key=settings.r2_secret_access_key,
        region_name="auto",
        config=Config(signature_version="s3v4", retries={"max_attempts": 3, "mode": "standard"}),
    )
    bucket = settings.r2_bucket_name

    try:
        try:
            client.head_bucket(Bucket=bucket)
            created = False
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in {"404", "NoSuchBucket", "NotFound"} or status == 404:
                client.create_bucket(Bucket=bucket)
                created = True
            else:
                raise
        client.put_bucket_cors(Bucket=bucket, CORSConfiguration={"CORSRules": plan["cors"]})
        client.put_bucket_lifecycle_configuration(
            Bucket=bucket, LifecycleConfiguration={"Rules": plan["lifecycle"]}
        )
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "Unknown")
        message = exc.response.get("Error", {}).get("Message", str(exc))
        print(f"R2 setup failed ({code}): {message}", file=sys.stderr)
        return 1

    summary = {
        "bucket": bucket,
        "created": created,
        "cors_rules": len(plan["cors"]),
        "lifecycle_rules": len(plan["lifecycle"]),
    }
    print(json.dumps(summary))
    return 0
