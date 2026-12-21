from __future__ import annotations

import json
import threading
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class _HealthServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler: type[BaseHTTPRequestHandler],
        *,
        worker_id: str,
        ready_check: Callable[[], bool],
    ) -> None:
        self.worker_id = worker_id
        self.ready_check = ready_check
        super().__init__(server_address, handler)


class _HealthHandler(BaseHTTPRequestHandler):
    server: _HealthServer

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/healthz":
            self._respond(HTTPStatus.OK, {"status": "ok", "worker_id": self.server.worker_id})
        elif path == "/readyz":
            try:
                ready = bool(self.server.ready_check())
            except Exception:
                ready = False
            status = HTTPStatus.OK if ready else HTTPStatus.SERVICE_UNAVAILABLE
            state = "ready" if ready else "not_ready"
            self._respond(status, {"status": state, "worker_id": self.server.worker_id})
        else:
            self._respond(HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def _respond(self, status: HTTPStatus, payload: dict[str, str]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        # Health probes would otherwise spam stdout every few seconds.
        return


class HealthServer:
    """Tiny HTTP server exposing /healthz (liveness) and /readyz (DB readiness)."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        worker_id: str,
        ready_check: Callable[[], bool],
    ) -> None:
        self._httpd = _HealthServer(
            (host, port), _HealthHandler, worker_id=worker_id, ready_check=ready_check
        )
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, name="health-server", daemon=True
        )

    @property
    def port(self) -> int:
        return int(self._httpd.server_address[1])

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join(timeout=5)
