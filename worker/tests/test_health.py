from __future__ import annotations

import json
import urllib.error
import urllib.request

from condend_worker.health import HealthServer


def _get(url: str) -> tuple[int, dict[str, str]]:
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_health_and_ready_endpoints() -> None:
    ready = {"value": True}
    server = HealthServer(
        host="127.0.0.1", port=0, worker_id="worker-a", ready_check=lambda: ready["value"]
    )
    server.start()
    base = f"http://127.0.0.1:{server.port}"
    try:
        status, body = _get(f"{base}/healthz")
        assert status == 200
        assert body == {"status": "ok", "worker_id": "worker-a"}

        status, body = _get(f"{base}/readyz")
        assert status == 200
        assert body == {"status": "ready", "worker_id": "worker-a"}

        ready["value"] = False
        status, body = _get(f"{base}/readyz")
        assert status == 503
        assert body["status"] == "not_ready"

        status, body = _get(f"{base}/unknown")
        assert status == 404
        assert body == {"error": "not_found"}
    finally:
        server.stop()


def test_readyz_is_503_when_check_raises() -> None:
    def broken() -> bool:
        raise RuntimeError("db down")

    server = HealthServer(host="127.0.0.1", port=0, worker_id="worker-b", ready_check=broken)
    server.start()
    try:
        status, body = _get(f"http://127.0.0.1:{server.port}/readyz")
        assert status == 503
        assert body["status"] == "not_ready"
    finally:
        server.stop()
