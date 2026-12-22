from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from condend_worker.config import Settings
from condend_worker.ingest.fetch import FetchError, FetchResult
from condend_worker.ingest.runner import execute_run
from condend_worker.ingest.store import ArticleRecord, InsertOutcome
from condend_worker.ingest.wib import WIB

SOURCE_ID = str(uuid.uuid4())


def make_settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


def make_source() -> dict[str, Any]:
    return {
        "id": SOURCE_ID,
        "name": "CNBC Indonesia",
        "feed_url": "https://feed.example/rss",
        "website_url": "https://feed.example",
        "language": "id",
        "sitemap_url": None,
    }


class FakeIngestionStore:
    def __init__(self, *, cap: int = 5) -> None:
        self.cap = cap
        self.counts: dict[date, int] = {}
        self.articles: list[dict[str, Any]] = []
        self.logs: list[dict[str, Any]] = []
        self.extractions: list[dict[str, Any]] = []
        self.health: list[tuple[str, str | None]] = []
        self.archive_oldest: datetime | None = None
        self.feed_meta: dict[str, Any] | None = None
        self.finished: dict[str, Any] | None = None

    def list_sources(self, source_id: str | None = None) -> list[dict[str, Any]]:
        return [make_source()]

    def get_setting_int(self, key: str, default: int) -> int:
        return self.cap

    def update_source_feed(
        self,
        source_id: str,
        *,
        feed_title: str | None,
        feed_description: str | None,
        item_count: int,
    ) -> None:
        self.feed_meta = {"feed_title": feed_title, "item_count": item_count}

    def mark_source_healthy(self, source_id: str) -> None:
        self.health.append(("healthy", None))

    def mark_source_degraded(self, source_id: str, message: str) -> None:
        self.health.append(("degraded", message))

    def mark_source_error(self, source_id: str, message: str) -> None:
        self.health.append(("error", message))

    def touch_archive(self, source_id: str, oldest: datetime | None) -> None:
        self.archive_oldest = oldest

    def finish_run(
        self,
        run_id: str,
        *,
        status: str,
        counters: dict[str, int],
        error: str | None = None,
        archive_from: date | None = None,
        archive_to: date | None = None,
    ) -> None:
        self.finished = {
            "status": status,
            "counters": dict(counters),
            "error": error,
            "archive_from": archive_from,
            "archive_to": archive_to,
        }

    def try_insert_article(
        self,
        record: ArticleRecord,
        *,
        daily_cap: int,
        wib_date: date,
        near_duplicate_lookback_days: int,
    ) -> InsertOutcome:
        if self.counts.get(wib_date, 0) >= daily_cap:
            return InsertOutcome(article_id=None, reason="cap")
        if any(row["normalized_url"] == record.normalized_url for row in self.articles):
            return InsertOutcome(article_id=None, reason="duplicate")
        article_id = str(uuid.uuid4())
        self.counts[wib_date] = self.counts.get(wib_date, 0) + 1
        self.articles.append(
            {
                "id": article_id,
                "title": record.title,
                "normalized_url": record.normalized_url,
                "wib_date": wib_date,
            }
        )
        return InsertOutcome(article_id=article_id)

    def save_extraction(
        self,
        article_id: str,
        *,
        success: bool,
        method: str,
        text: str | None,
        error: str | None,
        content_hash: str | None,
    ) -> None:
        self.extractions.append(
            {
                "article_id": article_id,
                "success": success,
                "method": method,
                "text": text,
                "error": error,
            }
        )

    def log(
        self,
        *,
        stage: str,
        level: str,
        message: str,
        article_id: str | None = None,
        details: dict[str, Any] | None = None,
        provider: str | None = None,
        duration_ms: int | None = None,
    ) -> None:
        self.logs.append({"stage": stage, "level": level, "message": message})


class FakeFetcher:
    def __init__(
        self,
        routes: dict[str, bytes],
        errors: dict[str, Exception] | None = None,
    ) -> None:
        self.routes = routes
        self.errors = errors or {}

    def __call__(self, url: str, **kwargs: Any) -> FetchResult:
        if url in self.errors:
            raise self.errors[url]
        if url not in self.routes:
            raise FetchError(f"no route for {url}")
        return FetchResult(
            url=url,
            status=200,
            content_type="text/html",
            body=self.routes[url],
        )


def rss(items: list[tuple[str, str, str]]) -> bytes:
    entries = "".join(
        f"<item><title>{title}</title><link>{link}</link>"
        f"<pubDate>{published}</pubDate><description>Ringkasan {title}</description></item>"
        for title, link, published in items
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0"><channel><title>Kanald</title>'
        "<link>https://feed.example</link><description>Berita</description>"
        f"{entries}</channel></rss>"
    ).encode()


def article_html(title: str) -> bytes:
    return (
        f"<html><body><article><h1>{title}</h1>"
        "<p>Paragraf pertama berisi fakta penting tentang pasar modal Indonesia hari ini.</p>"
        "<p>Paragraf kedua menjelaskan dampaknya bagi investor ritel dan institusi.</p>"
        "</article></body></html>"
    ).encode()


def make_run(
    trigger: str = "scheduled",
    *,
    range_from: date | None = None,
    range_to: date | None = None,
) -> dict[str, Any]:
    return {
        "id": str(uuid.uuid4()),
        "trigger": trigger,
        "source_id": None,
        "range_from": range_from,
        "range_to": range_to,
    }


NOW = datetime(2026, 12, 21, 6, 0, tzinfo=WIB)


def test_daily_poll_picks_five_newest_and_skips_video_titles() -> None:
    items = [
        ("Video: Kilas Pasar", "https://feed.example/video/1", "Mon, 21 Dec 2026 20:00:00 +0700"),
    ]
    items += [
        (
            f"Artikel {hour}",
            f"https://feed.example/news/{hour}",
            f"Mon, 21 Dec 2026 {hour}:00:00 +0700",
        )
        for hour in range(19, 12, -1)
    ]
    routes = {"https://feed.example/rss": rss(items)}
    for _, link, _ in items:
        routes[link] = article_html(link)
    store = FakeIngestionStore()

    code = execute_run(
        make_settings(),
        store,
        make_run(),
        fetcher=FakeFetcher(routes),
        now=NOW,
    )

    assert code == 0
    assert store.finished is not None
    assert store.finished["status"] == "completed"
    assert store.finished["counters"]["imported"] == 5
    assert store.finished["counters"]["skipped_video"] == 1
    assert store.finished["counters"]["skipped_cap"] == 1
    assert [row["title"] for row in store.articles] == [
        "Artikel 19",
        "Artikel 18",
        "Artikel 17",
        "Artikel 16",
        "Artikel 15",
    ]
    assert store.counts[date(2026, 12, 21)] == 5
    assert len(store.extractions) == 5
    assert all(row["success"] for row in store.extractions)


def test_repeated_trigger_same_day_imports_nothing() -> None:
    items = [
        (
            f"Artikel {hour}",
            f"https://feed.example/news/{hour}",
            f"Mon, 21 Dec 2026 {hour}:00:00 +0700",
        )
        for hour in range(19, 12, -1)
    ]
    routes = {"https://feed.example/rss": rss(items)}
    for _, link, _ in items:
        routes[link] = article_html(link)
    store = FakeIngestionStore()
    settings = make_settings()

    execute_run(settings, store, make_run(), fetcher=FakeFetcher(routes), now=NOW)
    execute_run(settings, store, make_run(), fetcher=FakeFetcher(routes), now=NOW)

    assert len(store.articles) == 5
    assert store.finished is not None
    assert store.finished["counters"]["imported"] == 0
    assert store.finished["counters"]["skipped_cap"] >= 1


def test_duplicate_urls_are_skipped() -> None:
    items = [
        (
            "Artikel Satu",
            "https://feed.example/news/1?utm_source=a",
            "Mon, 21 Dec 2026 10:00:00 +0700",
        ),
        ("Artikel Satu Lagi", "https://feed.example/news/1", "Mon, 21 Dec 2026 09:00:00 +0700"),
    ]
    routes = {
        "https://feed.example/rss": rss(items),
        "https://feed.example/news/1?utm_source=a": article_html("Satu"),
        "https://feed.example/news/1": article_html("Satu"),
    }
    store = FakeIngestionStore()

    execute_run(make_settings(), store, make_run(), fetcher=FakeFetcher(routes), now=NOW)

    assert len(store.articles) == 1
    assert store.finished is not None
    assert store.finished["counters"]["skipped_duplicate"] == 1


def test_extraction_failure_is_logged_and_consumes_slot() -> None:
    link = "https://feed.example/news/rusak"
    items = [("Artikel Rusak", link, "Mon, 21 Dec 2026 10:00:00 +0700")]
    fetcher = FakeFetcher(
        {"https://feed.example/rss": rss(items)},
        errors={link: FetchError("boom")},
    )
    store = FakeIngestionStore()

    execute_run(make_settings(), store, make_run(), fetcher=fetcher, now=NOW)

    assert len(store.articles) == 1
    assert store.counts[date(2026, 12, 21)] == 1
    assert store.extractions[0]["success"] is False
    assert store.extractions[0]["error"] == "boom"
    assert store.finished is not None
    assert store.finished["counters"]["failed"] == 1
    assert any(log["level"] == "warning" for log in store.logs)


def test_historical_import_filters_range_and_caps_at_five() -> None:
    index = (
        b'<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        b"<sitemap><loc>https://feed.example/news/sitemap_news.xml</loc></sitemap>"
        b"</sitemapindex>"
    )
    entries = [
        (
            f"Arsip {day}-{hour}",
            f"https://feed.example/arsip/{day}-{hour}",
            f"2026-12-{day:02d}T{hour:02d}:00:00+07:00",
        )
        for day in (20, 19)
        for hour in (22, 20, 18)
    ]
    entries.append(("Arsip Lama", "https://feed.example/arsip/lama", "2026-12-10T10:00:00+07:00"))
    urls = "".join(
        f"<url><loc>{url}</loc><news:news>"
        f"<news:publication_date>{published}</news:publication_date>"
        f"<news:title>{title}</news:title></news:news></url>"
        for title, url, published in entries
    )
    news_sitemap = (
        '<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">'
        f"{urls}</urlset>"
    ).encode()
    routes: dict[str, bytes] = {
        "https://feed.example/sitemap.xml": index,
        "https://feed.example/news/sitemap_news.xml": news_sitemap,
    }
    for _, url, _ in entries:
        routes[url] = article_html(url)
    store = FakeIngestionStore()

    code = execute_run(
        make_settings(),
        store,
        make_run("historical", range_from=date(2026, 12, 19), range_to=date(2026, 12, 20)),
        fetcher=FakeFetcher(routes),
        now=NOW,
    )

    assert code == 0
    assert len(store.articles) == 5
    assert all(
        row["wib_date"] in (date(2026, 12, 19), date(2026, 12, 20)) for row in store.articles
    )
    assert store.finished is not None
    assert store.finished["counters"]["found"] == 6
    assert store.finished["counters"]["imported"] == 5
    assert store.finished["archive_from"] == date(2026, 12, 10)
    assert store.finished["archive_to"] == date(2026, 12, 20)


def test_feed_failure_marks_source_error_and_run_failed() -> None:
    fetcher = FakeFetcher({}, errors={"https://feed.example/rss": FetchError("jaringan mati")})
    store = FakeIngestionStore()

    code = execute_run(make_settings(), store, make_run(), fetcher=fetcher, now=NOW)

    assert code == 1
    assert store.health == [("error", "jaringan mati")]
    assert store.finished is not None
    assert store.finished["status"] == "failed"
    assert "jaringan mati" in (store.finished["error"] or "")
