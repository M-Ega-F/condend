from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

from condend_worker.pipeline.r2_expiry import run_r2_expiry
from condend_worker.storage import R2Object, R2Storage

NOW = datetime(2026, 12, 22, 12, tzinfo=UTC)


class Store:
    def __init__(self, enabled=True):
        self.enabled = enabled
        self.pending = {}
        self.finished = []

    def r2_expiry_enabled(self):
        return self.enabled

    def queue_r2_expiry(self, key, etag):
        self.pending.setdefault(key, etag)

    def pending_r2_expiry(self):
        return [{"storage_key": k, "etag": v} for k, v in self.pending.items()]

    def discard_r2_expiry(self, key, etag):
        self.pending.pop(key, None)

    def finish_r2_expiry(self, key, etag):
        self.finished.append(key)
        self.pending.pop(key, None)


def test_expiry_deletes_only_old_objects_and_preview_is_read_only():
    old = R2Object("old", NOW - timedelta(hours=24), "a")
    young = R2Object("young", NOW - timedelta(hours=23), "b")
    storage = Mock(spec=R2Storage)
    storage.list_objects.return_value = [old, young]
    storage.object_info.return_value = old
    store = Store()
    preview = run_r2_expiry(store, storage, dry_run=True, now=NOW)
    assert preview["eligible"] == 1
    assert not store.pending
    storage.delete_listed_object.assert_not_called()
    result = run_r2_expiry(store, storage, now=NOW)
    assert result["deleted"] == 1
    storage.delete_listed_object.assert_called_once_with("old")
    assert store.finished == ["old"]


def test_disabled_and_replaced_objects_are_never_deleted():
    old = R2Object("key", NOW - timedelta(days=2), "old")
    storage = Mock(spec=R2Storage)
    storage.list_objects.return_value = [old]
    store = Store(enabled=False)
    assert run_r2_expiry(store, storage, now=NOW)["deleted"] == 0
    storage.list_objects.assert_not_called()
    store.enabled = True
    storage.object_info.return_value = R2Object("key", NOW, "new")
    assert run_r2_expiry(store, storage, now=NOW)["deleted"] == 0
    storage.delete_listed_object.assert_not_called()
    assert not store.pending


def test_failed_metadata_update_remains_pending_for_reconciliation():
    old = R2Object("key", NOW - timedelta(days=2), "etag")
    storage = Mock(spec=R2Storage)
    storage.list_objects.return_value = [old]
    storage.object_info.return_value = old
    store = Store()
    store.finish_r2_expiry = Mock(side_effect=RuntimeError())
    assert run_r2_expiry(store, storage, now=NOW)["errors"]
    assert store.pending == {"key": "etag"}
    storage.list_objects.return_value = []
    storage.object_info.return_value = None
    store.finish_r2_expiry = Mock()
    assert run_r2_expiry(store, storage, now=NOW)["deleted"] == 1
    store.finish_r2_expiry.assert_called_once_with("key", "etag")
