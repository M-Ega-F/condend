from __future__ import annotations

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


def test_validate_url_keeps_public_http_urls() -> None:
    assert validate_url("https://example.com/feed.xml") == "https://example.com/feed.xml"
