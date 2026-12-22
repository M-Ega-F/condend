from __future__ import annotations

from datetime import datetime

from condend_worker.ingest.sitemap import parse_news_sitemap, parse_sitemap_index

INDEX = b"""<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://example.com/news/sitemap_news.xml</loc></sitemap>
  <sitemap><loc>https://example.com/news/sitemap_image.xml</loc></sitemap>
</sitemapindex>
"""

NEWS = b"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
  <url>
    <loc><![CDATA[ https://example.com/news/artikel-1 ]]></loc>
    <news:news>
      <news:publication><news:name>Kanald</news:name><news:language>id</news:language></news:publication>
      <news:publication_date>2026-12-21T19:25:01+07:00</news:publication_date>
      <news:title><![CDATA[Judul Satu]]></news:title>
    </news:news>
  </url>
  <url>
    <loc>https://example.com/news/artikel-2</loc>
    <news:news>
      <news:publication_date>2026-12-20T08:00:00+07:00</news:publication_date>
      <news:title>Judul Dua</news:title>
    </news:news>
  </url>
</urlset>
"""


def test_parse_sitemap_index() -> None:
    assert parse_sitemap_index(INDEX) == [
        "https://example.com/news/sitemap_news.xml",
        "https://example.com/news/sitemap_image.xml",
    ]


def test_parse_news_sitemap() -> None:
    entries = parse_news_sitemap(NEWS)

    assert len(entries) == 2
    first, second = entries
    assert first.url == "https://example.com/news/artikel-1"
    assert first.title == "Judul Satu"
    assert first.published_at == datetime.fromisoformat("2026-12-21T19:25:01+07:00")
    assert second.title == "Judul Dua"
