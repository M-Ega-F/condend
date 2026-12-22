from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

import trafilatura

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ExtractionResult:
    text: str | None
    method: str
    error: str | None = None


class FallbackExtractor(Protocol):
    name: str

    def extract(self, html: str, url: str) -> str | None: ...


class NullFallbackExtractor:
    """Placeholder fallback: no external provider is called in Phase 2."""

    name = "none"

    def extract(self, html: str, url: str) -> str | None:
        return None


def extract_article(
    html: str,
    url: str,
    *,
    fallback: FallbackExtractor | None = None,
) -> ExtractionResult:
    try:
        document = trafilatura.bare_extraction(
            html,
            url=url,
            with_metadata=True,
            include_comments=False,
            include_tables=True,
            favor_recall=True,
        )
        text = getattr(document, "text", None) if document is not None else None
        if text and text.strip():
            return ExtractionResult(text=text.strip(), method="trafilatura")
    except Exception as exc:  # trafilatura raises various parser errors
        logger.warning("trafilatura failed", extra={"url": url, "error": str(exc)})

    fallback = fallback or NullFallbackExtractor()
    try:
        text = fallback.extract(html, url)
    except Exception as exc:
        logger.warning("fallback extractor failed", extra={"url": url, "error": str(exc)})
        return ExtractionResult(text=None, method=fallback.name, error=f"fallback failed: {exc}")
    if text and text.strip():
        return ExtractionResult(text=text.strip(), method=fallback.name)
    return ExtractionResult(
        text=None,
        method=fallback.name,
        error="no readable content found",
    )
