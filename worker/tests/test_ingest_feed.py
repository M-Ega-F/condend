from __future__ import annotations

from datetime import UTC, datetime

import pytest

from condend_worker.ingest.feed import FeedParseError, parse_feed

RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Kanald</title>
    <link>https://feed.example</link>
    <description>Berita contoh</description>
    <item>
      <title>Artikel Satu</title>
      <link>https://feed.example/news/1</link>
      <guid>guid-1</guid>
      <pubDate>Mon, 21 Dec 2026 19:20:00 +0700</pubDate>
      <description>Ringkasan satu</description>
      <author>Redaksi</author>
    </item>
    <item>
      <title>Video: Klip Pendek</title>
      <link>https://feed.example/video/2</link>
      <pubDate>Mon, 21 Dec 2026 18:00:00 +0700</pubDate>
    </item>
    <item>
      <title>Tanpa Tanggal</title>
      <link>https://feed.example/news/3</link>
    </item>
  </channel>
</rss>
"""


def test_parse_feed_maps_items() -> None:
    parsed = parse_feed(RSS)

    assert parsed.title == "Kanald"
    assert parsed.description == "Berita contoh"
    assert parsed.bozo is False
    assert [item.title for item in parsed.items] == [
        "Artikel Satu",
        "Video: Klip Pendek",
        "Tanpa Tanggal",
    ]
    first = parsed.items[0]
    assert first.guid == "guid-1"
    assert first.published_at == datetime(2026, 12, 21, 12, 20, tzinfo=UTC)
    assert first.description == "Ringkasan satu"
    assert first.author == "Redaksi"
    assert parsed.items[2].published_at is None


def test_unparseable_feed_raises() -> None:
    with pytest.raises(FeedParseError):
        parse_feed(b"not a feed at all")
