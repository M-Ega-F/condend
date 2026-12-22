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


def http_request(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    data: bytes | dict[str, Any] | None = None,
    timeout: float = 30.0,
    user_agent: str = "CondendBot/0.4 (media pipeline)",
) -> HttpResponse:
    request_headers = {"User-Agent": user_agent}
    request_headers.update(headers or {})
    body: bytes | None
    if isinstance(data, dict):
        body = json.dumps(data).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/json")
    else:
        body = data
    request = urllib.request.Request(url, data=body, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return HttpResponse(
                status=int(response.status),
                headers={key.lower(): value for key, value in response.headers.items()},
                body=response.read(),
            )
    except urllib.error.HTTPError as exc:
        try:
            payload = exc.read()
        except Exception:
            payload = b""
        return HttpResponse(
            status=int(exc.code),
            headers={key.lower(): value for key, value in (exc.headers or {}).items()},
            body=payload,
        )
