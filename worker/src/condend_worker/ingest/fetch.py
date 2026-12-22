from __future__ import annotations

import http.client
import ipaddress
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

DEFAULT_USER_AGENT = "CondendBot/0.2 (RSS ingestion)"


class FetchError(Exception):
    """Raised when a URL cannot be fetched safely."""


@dataclass(frozen=True)
class FetchResult:
    url: str
    status: int
    content_type: str | None
    body: bytes


def _is_public_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        address = mapped
    return address.is_global and not address.is_multicast


def _public_addresses(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise FetchError(f"cannot resolve host {host}: {exc}") from exc
    addresses = list(dict.fromkeys(info[4][0] for info in infos))
    if not addresses or any(not _is_public_ip(address) for address in addresses):
        raise FetchError(f"host {host} resolves to a blocked address")
    return addresses


def validate_url(url: str) -> str:
    """Reject non-http(s) URLs, credentials, and hosts resolving to private IPs."""
    try:
        parts = urllib.parse.urlsplit(url.strip())
    except ValueError as exc:
        raise FetchError("invalid URL") from exc
    if parts.scheme not in ("http", "https"):
        raise FetchError(f"unsupported URL scheme: {parts.scheme or '(none)'}")
    if not parts.hostname:
        raise FetchError("URL has no host")
    if parts.username is not None or parts.password is not None:
        raise FetchError("URL must not contain credentials")
    host = parts.hostname
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as exc:
        raise FetchError("invalid URL port") from exc
    _public_addresses(host, port)
    return parts.geturl()


def _connect_public(host: str, port: int, timeout: float) -> socket.socket:
    # Connect to the validated address itself to prevent DNS rebinding.
    last_error: OSError | None = None
    for address in _public_addresses(host, port):
        try:
            return socket.create_connection((address, port), timeout)
        except OSError as exc:
            last_error = exc
    raise last_error or OSError("connection failed")


class _PublicHTTPConnection(http.client.HTTPConnection):
    def connect(self) -> None:
        self.sock = _connect_public(self.host, self.port, self.timeout)


class _PublicHTTPSConnection(http.client.HTTPSConnection):
    def connect(self) -> None:
        sock = _connect_public(self.host, self.port, self.timeout)
        try:
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


class _PublicHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):  # type: ignore[no-untyped-def]
        return self.do_open(_PublicHTTPConnection, req)


class _PublicHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):  # type: ignore[no-untyped-def]
        return self.do_open(_PublicHTTPSConnection, req, context=self._context)


class _ValidatedRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, max_redirects: int) -> None:
        self._max_redirects = max_redirects
        self.redirects = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        self.redirects += 1
        if self.redirects > self._max_redirects:
            raise FetchError(f"too many redirects (>{self._max_redirects})")
        validate_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_url(
    url: str,
    *,
    timeout: float = 20.0,
    max_bytes: int = 5_000_000,
    user_agent: str = DEFAULT_USER_AGENT,
    max_redirects: int = 5,
    allowed_content_types: tuple[str, ...] | None = None,
) -> FetchResult:
    target = validate_url(url)
    redirects = _ValidatedRedirectHandler(max_redirects)
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), _PublicHTTPHandler(), _PublicHTTPSHandler(), redirects
    )
    request = urllib.request.Request(
        target,
        headers={"User-Agent": user_agent, "Accept": "*/*"},
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            final_url = response.geturl()
            if final_url != target:
                validate_url(final_url)
            content_type = response.headers.get("Content-Type")
            if allowed_content_types is not None:
                media_type = (content_type or "").split(";")[0].strip().lower()
                if media_type not in allowed_content_types:
                    raise FetchError(f"unexpected content type: {content_type or '(none)'}")
            body = response.read(max_bytes + 1)
            status = response.status
    except FetchError:
        raise
    except urllib.error.HTTPError as exc:
        raise FetchError(f"HTTP {exc.code} for {target}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise FetchError(f"request failed for {target}: {exc}") from exc
    if len(body) > max_bytes:
        raise FetchError(f"response exceeds {max_bytes} bytes for {target}")
    return FetchResult(url=final_url, status=status, content_type=content_type, body=body)
