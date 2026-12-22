from __future__ import annotations

import socket

import pytest

from condend_worker.ingest.fetch import FetchError, validate_url


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/feed",
        "http://localhost:8000/",
        "http://127.0.0.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://10.0.0.5/",
        "http://user:pass@example.com/",
        "http://example.com:80@127.0.0.1/",
    ],
)
def test_validate_url_blocks_unsafe_targets(url: str) -> None:
    with pytest.raises(FetchError):
        validate_url(url)


def test_validate_url_keeps_public_http_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket, "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ],
    )
    assert validate_url("https://example.com/feed.xml") == "https://example.com/feed.xml"


def test_connection_rejects_dns_rebinding(monkeypatch: pytest.MonkeyPatch) -> None:
    from condend_worker.ingest.fetch import _connect_public

    monkeypatch.setattr(
        socket, "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))],
    )
    with pytest.raises(FetchError, match="blocked"):
        _connect_public("example.com", 443, 1)
