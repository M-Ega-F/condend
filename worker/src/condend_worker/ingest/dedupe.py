from __future__ import annotations

import hashlib
import re
import urllib.parse
from difflib import SequenceMatcher

_VIDEO_TITLE = re.compile(r"^\s*video\s*:", re.IGNORECASE)
_TRACKING_PARAMS = {
    "fbclid",
    "gclid",
    "igshid",
    "mc_cid",
    "mc_eid",
    "ref",
    "ref_src",
    "source",
    "utm_campaign",
    "utm_content",
    "utm_medium",
    "utm_source",
    "utm_term",
}
_WHITESPACE = re.compile(r"\s+")


def is_video_title(title: str) -> bool:
    """CNBC-style 'Video: ...' entries are thin video pages, not articles."""
    return bool(_VIDEO_TITLE.match(title))


def normalize_url(url: str) -> str:
    """Canonical form used for dedupe: no fragment, no tracking params, stable path."""
    parts = urllib.parse.urlsplit(url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    port = parts.port
    if port is not None and not (
        (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    ):
        host = f"{host}:{port}"
    path = re.sub(r"/{2,}", "/", parts.path) or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    query_pairs = [
        (key, value)
        for key, value in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
        if key.lower() not in _TRACKING_PARAMS and not key.lower().startswith("utm_")
    ]
    query = urllib.parse.urlencode(sorted(query_pairs))
    return urllib.parse.urlunsplit((scheme, host, path, query, ""))


def content_hash(text: str) -> str:
    normalized = _WHITESPACE.sub(" ", text).strip().lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def normalize_title(title: str) -> str:
    return _WHITESPACE.sub(" ", title).strip().lower()


def title_similarity(left: str, right: str) -> float:
    a, b = normalize_title(left), normalize_title(right)
    if not a or not b:
        return 0.0
    ratio = SequenceMatcher(None, a, b).ratio()
    tokens_a, tokens_b = set(a.split()), set(b.split())
    jaccard = len(tokens_a & tokens_b) / len(tokens_a | tokens_b) if tokens_a | tokens_b else 0.0
    return max(ratio, jaccard)


def is_near_duplicate_title(left: str, right: str, *, threshold: float = 0.9) -> bool:
    return title_similarity(left, right) >= threshold


def category_from_url(url: str) -> str | None:
    """CNBC puts the section in the first path segment (e.g. /news/, /market/)."""
    segments = [part for part in urllib.parse.urlsplit(url).path.split("/") if part]
    if len(segments) >= 2:
        return segments[0]
    return None
