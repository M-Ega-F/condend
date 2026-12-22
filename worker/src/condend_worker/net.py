from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


def _read_limited(stream: Any, limit: int) -> bytes:
    body = stream.read(limit + 1)
    if len(body) > limit:
        raise ValueError("HTTP response exceeds size limit")
    return body


def http_request(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    data: bytes | dict[str, Any] | None = None,
    timeout: float = 30.0,
    user_agent: str = "CondendBot/0.4 (media pipeline)",
    follow_redirects: bool = True,
    max_bytes: int = 64 * 1024 * 1024,
) -> HttpResponse:
    if max_bytes < 1:
        raise ValueError("max_bytes must be positive")
    request_headers = {"User-Agent": user_agent}
    request_headers.update(headers or {})
    body: bytes | None
    if isinstance(data, dict):
        body = json.dumps(data).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/json")
    else:
        body = data
    request = urllib.request.Request(url, data=body, headers=request_headers, method=method)
    # Authorization headers must never be forwarded to a redirect destination.
    sensitive = any(
        name.lower() in {"authorization", "proxy-authorization", "cookie", "apikey", "x-api-key"}
        for name in request_headers
    )
    opener = (
        urllib.request.urlopen
        if follow_redirects and not sensitive
        else urllib.request.build_opener(_NoRedirect()).open
    )
    try:
        with opener(request, timeout=timeout) as response:
            return HttpResponse(
                status=int(response.status),
                headers={key.lower(): value for key, value in response.headers.items()},
                body=_read_limited(response, max_bytes),
            )
    except urllib.error.HTTPError as exc:
        try:
            payload = _read_limited(exc, max_bytes)
        except ValueError:
            raise
        except Exception:
            payload = b""
        return HttpResponse(
            status=int(exc.code),
            headers={key.lower(): value for key, value in (exc.headers or {}).items()},
            body=payload,
        )
