from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from condend_worker.config import Settings
from condend_worker.net import HttpResponse
from condend_worker.ops.northflank import build_trigger_payload, trigger_render_job
from condend_worker.pipeline.retention import resolve_retention_days, run_retention_cleanup
from condend_worker.storage import (
    LocalStorage,
    StorageError,
    build_storage,
    normalize_key,
)
from tests.fakes import FakeStore


def make_settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


def test_normalize_key_and_local_storage_roundtrip(tmp_path: Path) -> None:
    assert normalize_key("/jobs//1/assets\\a.png") == "jobs/1/assets/a.png"
    assert normalize_key("./a/./b.png") == "a/b.png"
    for invalid in ("", "/", ".", "a/../b", "..", "a/.."):
        with pytest.raises(StorageError):
            normalize_key(invalid)

    storage = LocalStorage(tmp_path / "root")
    storage.put_bytes("a/b/c.txt", b"hello", "text/plain")
    assert storage.exists("a/b/c.txt") is True
    assert storage.exists("a/b/missing.txt") is False
    assert storage.get_bytes("a/b/c.txt") == b"hello"

    source = tmp_path / "source.bin"
    source.write_bytes(b"binary-data")
    storage.put_file("files/source.bin", source, "application/octet-stream")
    target = tmp_path / "nested" / "target.bin"
    storage.download_file("files/source.bin", target)
    assert target.read_bytes() == b"binary-data"

    storage.delete("a/b/c.txt")
    assert storage.exists("a/b/c.txt") is False
    storage.delete("never/existed.txt")
    with pytest.raises(StorageError, match="object not found"):
        storage.get_bytes("a/b/c.txt")
    with pytest.raises(StorageError, match="invalid storage key"):
        storage.put_bytes("../escape.txt", b"x", "text/plain")


def test_build_storage_selects_backend_and_requires_r2_credentials(tmp_path: Path) -> None:
    local = build_storage(
        make_settings(storage_backend="auto", local_storage_dir=str(tmp_path / "local"))
    )
    assert isinstance(local, LocalStorage)
    explicit_local = build_storage(
        make_settings(storage_backend="local", local_storage_dir=str(tmp_path / "local2"))
    )
    assert isinstance(explicit_local, LocalStorage)
    default_local = build_storage(
        make_settings(storage_backend="auto", local_storage_dir=str(tmp_path / "default-local"))
    )
    assert isinstance(default_local, LocalStorage)
    with pytest.raises(StorageError, match="R2 storage requires"):
        build_storage(make_settings(storage_backend="r2"))


def test_retention_resolves_days_and_removes_video_and_srt_only(tmp_path: Path) -> None:
    store = FakeStore()
    assert resolve_retention_days(store) == 3
    store.media_settings_row = {"retention_days": "7"}
    assert resolve_retention_days(store) == 7
    store.media_settings_row = {"retention_days": "invalid"}
    assert resolve_retention_days(store) == 3
    store.media_settings_row = {"retention_days": 0}
    assert resolve_retention_days(store) == 1

    storage = LocalStorage(tmp_path / "media")
    storage.put_bytes("videos/a/1.mp4", b"video", "video/mp4")
    storage.put_bytes("videos/a/1.srt", b"srt", "application/x-subrip")
    storage.put_bytes("videos/a/1.jpg", b"thumb", "image/jpeg")
    due = {
        "id": "video-1",
        "job_id": "job-1",
        "article_id": "article-1",
        "storage_key": "videos/a/1.mp4",
        "subtitle_key": "videos/a/1.srt",
        "thumbnail_key": "videos/a/1.jpg",
        "deleted_at": None,
    }
    store.retention_due_videos = [dict(due)]
    store.generated_videos = [dict(due)]

    result = run_retention_cleanup(store, storage, retention_days=5)

    assert result == {"checked": 1, "deleted": 1, "errors": []}
    assert store.deleted_video_ids == ["video-1"]
    assert not storage.exists("videos/a/1.mp4")
    assert not storage.exists("videos/a/1.srt")
    assert storage.exists("videos/a/1.jpg")
    assert store.logs[-1]["stage"] == "retention"
    assert store.logs[-1]["details"]["deleted_keys"] == [
        "videos/a/1.mp4",
        "videos/a/1.srt",
    ]

    # Already marked deleted: next run does nothing.
    second = run_retention_cleanup(store, storage, retention_days=5)
    assert second == {"checked": 0, "deleted": 0, "errors": []}


def test_retention_keeps_video_when_storage_delete_fails(tmp_path: Path) -> None:
    class BrokenStorage(LocalStorage):
        def delete(self, key: str) -> None:
            raise StorageError("R2 down")

    store = FakeStore()
    storage = BrokenStorage(tmp_path / "media")
    store.retention_due_videos = [
        {
            "id": "video-2",
            "job_id": "job-2",
            "article_id": "article-2",
            "storage_key": "videos/a/2.mp4",
            "subtitle_key": None,
            "thumbnail_key": "videos/a/2.jpg",
            "deleted_at": None,
        }
    ]
    store.generated_videos = []

    result = run_retention_cleanup(store, storage, retention_days=3)

    assert result["checked"] == 1
    assert result["deleted"] == 0
    assert len(result["errors"]) == 1
    assert "R2 down" in result["errors"][0]
    assert store.deleted_video_ids == []


def test_retention_uses_store_setting_when_days_not_passed(tmp_path: Path) -> None:
    store = FakeStore()
    store.media_settings_row = {"retention_days": 2}
    calls: list[int] = []
    original = store.list_videos_due_retention

    def recording(days: int) -> list[dict[str, Any]]:
        calls.append(days)
        return original(days)

    store.list_videos_due_retention = recording  # type: ignore[method-assign]
    result = run_retention_cleanup(store, LocalStorage(tmp_path / "media"))
    assert result == {"checked": 0, "deleted": 0, "errors": []}
    assert calls == [2]


def test_northflank_trigger_skips_when_not_configured() -> None:
    calls: list[tuple[str, str]] = []

    def fake_http(method: str, url: str, **kwargs: Any) -> HttpResponse:
        calls.append((method, url))
        return HttpResponse(status=200, headers={}, body=b"{}")

    assert trigger_render_job(make_settings(), condend_job_id="job-1", http=fake_http) is False
    assert calls == []
    assert build_trigger_payload() == {}


def test_northflank_trigger_posts_to_runs_endpoint() -> None:
    settings = make_settings(
        northflank_api_token="secret-token",
        northflank_project_id="project-1",
        northflank_render_job_id="render-job",
    )
    calls: list[dict[str, Any]] = []

    def fake_http(method: str, url: str, **kwargs: Any) -> HttpResponse:
        calls.append({"method": method, "url": url, **kwargs})
        return HttpResponse(status=202, headers={}, body=b"{}")

    assert trigger_render_job(settings, condend_job_id="job-1", http=fake_http) is True
    assert len(calls) == 1
    call = calls[0]
    assert call["method"] == "POST"
    assert call["url"] == ("https://api.northflank.com/v1/projects/project-1/jobs/render-job/runs")
    assert call["headers"] == {
        "Authorization": "Bearer secret-token",
        "Accept": "application/json",
    }
    assert call["data"] == {}
    assert call["timeout"] == 20.0


def test_northflank_trigger_never_raises() -> None:
    settings = make_settings(
        northflank_api_token="secret-token",
        northflank_project_id="project-1",
        northflank_render_job_id="render-job",
    )

    def failing_http(*args: Any, **kwargs: Any) -> HttpResponse:
        raise RuntimeError("network down")

    assert trigger_render_job(settings, condend_job_id="job-1", http=failing_http) is False

    def rejected_http(*args: Any, **kwargs: Any) -> HttpResponse:
        return HttpResponse(status=403, headers={}, body=b"forbidden")

    assert trigger_render_job(settings, condend_job_id="job-1", http=rejected_http) is False
