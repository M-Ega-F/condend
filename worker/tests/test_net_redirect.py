from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from condend_worker.net import http_request


def test_authenticated_request_can_refuse_redirect() -> None:
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append(self.path)
            self.send_response(302 if self.path == "/start" else 200)
            if self.path == "/start":
                self.send_header("Location", "/destination")
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        response = http_request(
            "GET",
            f"http://127.0.0.1:{server.server_port}/start",
            headers={"Authorization": "Bearer test"},
            follow_redirects=False,
        )
        assert response.status == 302
        assert seen == ["/start"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
