from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from condend_worker.config import Settings

logger = logging.getLogger(__name__)


class StorageError(Exception):
    """Raised when a media object cannot be read or written."""


@dataclass(frozen=True)
class R2Object:
    key: str
    modified: datetime
    etag: str


class ObjectStorage(Protocol):
    """Media storage boundary (Cloudflare R2 in production, local dir in tests)."""

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None: ...

    def put_file(self, key: str, path: Path, content_type: str) -> None: ...

    def get_bytes(self, key: str) -> bytes: ...

    def download_file(self, key: str, destination: Path) -> Path: ...

    def delete(self, key: str) -> None: ...

    def exists(self, key: str) -> bool: ...


def normalize_key(key: str) -> str:
    cleaned = key.replace("\\", "/").strip()
    while cleaned.startswith("/"):
        cleaned = cleaned[1:]
    parts = [part for part in cleaned.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise StorageError(f"invalid storage key: {key!r}")
    return "/".join(parts)


class LocalStorage:
    """Filesystem storage for development and tests. Mirrors the R2 key layout."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    @property
    def root(self) -> Path:
        return self._root

    def _path(self, key: str) -> Path:
        path = (self._root / normalize_key(key)).resolve()
        if self._root not in path.parents and path != self._root:
            raise StorageError(f"storage key escapes local root: {key!r}")
        return path

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def put_file(self, key: str, path: Path, content_type: str) -> None:
        self.put_bytes(key, Path(path).read_bytes(), content_type)

    def get_bytes(self, key: str) -> bytes:
        path = self._path(key)
        if not path.is_file():
            raise StorageError(f"object not found: {key}")
        return path.read_bytes()

    def download_file(self, key: str, destination: Path) -> Path:
        data = self.get_bytes(key)
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        return destination

    def delete(self, key: str) -> None:
        path = self._path(key)
        if path.is_file():
            path.unlink()

    def exists(self, key: str) -> bool:
        try:
            return self._path(key).is_file()
        except StorageError:
            return False


class R2Storage:
    """Cloudflare R2 (S3-compatible) object storage via boto3."""

    def __init__(self, settings: Settings) -> None:
        if not settings.r2_configured:
            raise StorageError(
                "R2 storage requires R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, "
                "R2_SECRET_ACCESS_KEY, and R2_BUCKET_NAME"
            )
        import boto3
        from botocore.config import Config

        self._bucket = str(settings.r2_bucket_name)
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.r2_endpoint_url,
            aws_access_key_id=settings.r2_access_key_id,
            aws_secret_access_key=settings.r2_secret_access_key,
            region_name="auto",
            config=Config(
                signature_version="s3v4",
                retries={"max_attempts": 3, "mode": "standard"},
                connect_timeout=15,
                read_timeout=120,
            ),
        )

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            self._client.put_object(
                Bucket=self._bucket,
                Key=normalize_key(key),
                Body=data,
                ContentType=content_type,
            )
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"R2 upload failed for {key}: {exc}") from exc

    def put_file(self, key: str, path: Path, content_type: str) -> None:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            self._client.upload_file(
                str(path),
                self._bucket,
                normalize_key(key),
                ExtraArgs={"ContentType": content_type},
            )
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"R2 upload failed for {key}: {exc}") from exc

    def get_bytes(self, key: str) -> bytes:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            response = self._client.get_object(Bucket=self._bucket, Key=normalize_key(key))
            return response["Body"].read()
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"R2 read failed for {key}: {exc}") from exc

    def download_file(self, key: str, destination: Path) -> Path:
        from botocore.exceptions import BotoCoreError, ClientError

        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._client.download_file(self._bucket, normalize_key(key), str(destination))
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"R2 download failed for {key}: {exc}") from exc
        return destination

    def delete(self, key: str) -> None:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            self._client.delete_object(Bucket=self._bucket, Key=normalize_key(key))
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"R2 delete failed for {key}: {exc}") from exc

    def list_objects(self) -> Iterator[R2Object]:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            pages = self._client.get_paginator("list_objects_v2").paginate(Bucket=self._bucket)
            for page in pages:
                for item in page.get("Contents", []):
                    yield R2Object(item["Key"], item["LastModified"], item["ETag"])
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"R2 list failed: {exc}") from exc

    def object_info(self, key: str) -> R2Object | None:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            item = self._client.head_object(Bucket=self._bucket, Key=key)
            return R2Object(key, item["LastModified"], item["ETag"])
        except ClientError as exc:
            if exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") == 404:
                return None
            raise StorageError(f"R2 head failed for {key}: {exc}") from exc
        except BotoCoreError as exc:
            raise StorageError(f"R2 head failed for {key}: {exc}") from exc

    def delete_listed_object(self, key: str) -> None:
        from botocore.exceptions import BotoCoreError, ClientError

        # Use the exact key returned by R2, including spaces or repeated slashes.
        try:
            self._client.delete_object(Bucket=self._bucket, Key=key)
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"R2 delete failed for {key}: {exc}") from exc

    def exists(self, key: str) -> bool:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            self._client.head_object(Bucket=self._bucket, Key=normalize_key(key))
            return True
        except ClientError as exc:
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            code = str(exc.response.get("Error", {}).get("Code", ""))
            if status == 404 or code in {"404", "NoSuchKey", "NotFound"}:
                return False
            raise StorageError(f"R2 head failed for {key}: {exc}") from exc
        except BotoCoreError as exc:
            raise StorageError(f"R2 head failed for {key}: {exc}") from exc


def build_storage(settings: Settings) -> ObjectStorage:
    backend = settings.storage_backend
    if backend == "auto":
        backend = "r2" if settings.r2_configured else "local"
    if backend == "r2":
        return R2Storage(settings)
    logger.info("using local media storage", extra={"root": settings.local_storage_dir})
    return LocalStorage(Path(settings.local_storage_dir))
