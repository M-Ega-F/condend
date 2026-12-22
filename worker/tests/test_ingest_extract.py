from __future__ import annotations

from condend_worker.ingest.extract import NullFallbackExtractor, extract_article

ARTICLE_HTML = """
<html><head><title>Judul</title></head><body>
<article>
  <h1>Judul</h1>
  <p>Paragraf pertama berisi fakta penting tentang pasar modal Indonesia hari ini.</p>
  <p>Paragraf kedua menjelaskan dampaknya bagi investor ritel dan institusi.</p>
  <p>Paragraf ketiga menutup dengan ringkasan singkat dari redaksi.</p>
</article>
</body></html>
"""


def test_trafilatura_extracts_main_content() -> None:
    result = extract_article(ARTICLE_HTML, "https://example.com/news/1")

    assert result.method == "trafilatura"
    assert result.error is None
    assert result.text is not None
    assert "Paragraf pertama" in result.text


def test_fallback_runs_when_trafilatura_returns_nothing(monkeypatch) -> None:
    monkeypatch.setattr(
        "condend_worker.ingest.extract.trafilatura.bare_extraction",
        lambda *args, **kwargs: None,
    )

    class FakeFallback:
        name = "fake"

        def extract(self, html: str, url: str) -> str | None:
            return "isi cadangan"

    result = extract_article(ARTICLE_HTML, "https://example.com/news/1", fallback=FakeFallback())

    assert result.method == "fake"
    assert result.text == "isi cadangan"


def test_null_fallback_reports_error(monkeypatch) -> None:
    monkeypatch.setattr(
        "condend_worker.ingest.extract.trafilatura.bare_extraction",
        lambda *args, **kwargs: None,
    )

    result = extract_article("<html></html>", "https://example.com/1")

    assert result.method == NullFallbackExtractor.name
    assert result.text is None
    assert result.error == "no readable content found"
