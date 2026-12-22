from __future__ import annotations

import logging
import urllib.parse
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol

from condend_worker.config import Settings
from condend_worker.ingest.dedupe import (
    category_from_url,
    content_hash,
    is_video_title,
    normalize_url,
)
from condend_worker.ingest.extract import ExtractionResult, extract_article
from condend_worker.ingest.feed import FeedItem, parse_feed
from condend_worker.ingest.fetch import FetchError, FetchResult, fetch_url
from condend_worker.ingest.sitemap import (
    SitemapArticle,
    parse_news_sitemap,
    parse_sitemap_index,
)
from condend_worker.ingest.store import ArticleRecord, PostgresIngestionStore
from condend_worker.ingest.wib import now_wib, wib_day

logger = logging.getLogger(__name__)

_HTML_TYPES = ("text/html", "application/xhtml+xml")
_DAILY_IMPORT_CAP = 5
_ARCHIVE_SITEMAP_LIMIT = 40


class IngestionStore(Protocol):
    def list_sources(self, source_id: str | None = None) -> list[dict[str, Any]]: ...
    def get_setting_int(self, key: str, default: int) -> int: ...
    def update_source_feed(
        self,
        source_id: str,
        *,
        feed_title: str | None,
        feed_description: str | None,
        item_count: int,
    ) -> None: ...
    def mark_source_healthy(self, source_id: str) -> None: ...
    def mark_source_degraded(self, source_id: str, message: str) -> None: ...
    def mark_source_error(self, source_id: str, message: str) -> None: ...
    def touch_archive(self, source_id: str, oldest: datetime | None) -> None: ...
    def finish_run(
        self,
        run_id: str,
        *,
        status: str,
        counters: Mapping[str, int],
        error: str | None = None,
        archive_from: date | None = None,
        archive_to: date | None = None,
    ) -> None: ...
    def try_insert_article(
        self,
        record: ArticleRecord,
        *,
        daily_cap: int,
        wib_date: date,
        near_duplicate_lookback_days: int,
    ) -> Any: ...
    def save_extraction(
        self,
        article_id: str,
        *,
        success: bool,
        method: str,
        text: str | None,
        error: str | None,
        content_hash: str | None,
    ) -> None: ...
    def log(
        self,
        *,
        stage: str,
        level: str,
        message: str,
        article_id: str | None = None,
        details: Mapping[str, Any] | None = None,
        provider: str | None = None,
        duration_ms: int | None = None,
    ) -> None: ...


Fetcher = Callable[..., FetchResult]
Extractor = Callable[..., ExtractionResult]


@dataclass
class RunCounters:
    found: int = 0
    imported: int = 0
    skipped_video: int = 0
    skipped_duplicate: int = 0
    skipped_cap: int = 0
    failed: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "found": self.found,
            "imported": self.imported,
            "skipped_video": self.skipped_video,
            "skipped_duplicate": self.skipped_duplicate,
            "skipped_cap": self.skipped_cap,
            "failed": self.failed,
        }


@dataclass
class Candidate:
    title: str
    url: str
    guid: str | None = None
    published_at: datetime | None = None
    description: str | None = None
    author: str | None = None
    image_url: str | None = None
    categories: tuple[str, ...] = ()


@dataclass
class SourceOutcome:
    ok: bool = False
    error: str | None = None
    archive_dates: list[date] = field(default_factory=list)


def _feed_candidate(item: FeedItem) -> Candidate:
    return Candidate(
        title=item.title,
        url=item.link,
        guid=item.guid,
        published_at=item.published_at,
        description=item.description,
        author=item.author,
        image_url=item.image_url,
        categories=item.categories,
    )


def _sitemap_candidate(item: SitemapArticle) -> Candidate:
    return Candidate(title=item.title or item.url, url=item.url, published_at=item.published_at)


def _sort_newest_first(candidates: list[Candidate]) -> list[Candidate]:
    floor = datetime.min.replace(tzinfo=None)
    indexed = list(enumerate(candidates))

    def key(pair: tuple[int, Candidate]) -> tuple[int, float, int]:
        index, candidate = pair
        published = candidate.published_at
        timestamp = published.timestamp() if published else floor.timestamp()
        return (1 if published else 0, timestamp, -index)

    return [candidate for _, candidate in sorted(indexed, key=key, reverse=True)]


def _in_daily_window(candidate: Candidate, today: date, now: datetime) -> bool:
    return wib_day(candidate.published_at or now) == today


def _in_range(candidate: Candidate, range_from: date, range_to: date) -> bool:
    if candidate.published_at is None:
        return False
    return range_from <= wib_day(candidate.published_at) <= range_to


def _fetch_feed(
    source: Mapping[str, Any], settings: Settings, fetcher: Fetcher
) -> tuple[list[Candidate], bool, str | None]:
    result = fetcher(
        str(source["feed_url"]),
        timeout=settings.rss_request_timeout_seconds,
        max_bytes=settings.rss_max_feed_bytes,
        user_agent=settings.rss_user_agent,
        max_redirects=settings.rss_max_redirects,
    )
    parsed = parse_feed(result.body)
    return [_feed_candidate(item) for item in parsed.items], parsed.bozo, parsed.bozo_message


def _discover_archive(
    source: Mapping[str, Any],
    settings: Settings,
    fetcher: Fetcher,
    range_from: date,
    range_to: date,
) -> tuple[list[Candidate], list[date]]:
    website = source.get("website_url")
    sitemap_url = source.get("sitemap_url") or (
        urllib.parse.urljoin(str(website), "/sitemap.xml") if website else None
    )
    if not sitemap_url:
        raise FetchError("source has no website_url or sitemap_url for historical import")
    index = fetcher(
        sitemap_url,
        timeout=settings.rss_request_timeout_seconds,
        max_bytes=settings.rss_max_feed_bytes,
        user_agent=settings.rss_user_agent,
        max_redirects=settings.rss_max_redirects,
    )
    children = parse_sitemap_index(index.body)
    news_children = [url for url in children if url.rstrip("/").endswith("sitemap_news.xml")]
    targets = (news_children or children)[:_ARCHIVE_SITEMAP_LIMIT]
    candidates: list[Candidate] = []
    dates: list[date] = []
    for child in targets:
        try:
            body = fetcher(
                child,
                timeout=settings.rss_request_timeout_seconds,
                max_bytes=settings.rss_max_feed_bytes,
                user_agent=settings.rss_user_agent,
                max_redirects=settings.rss_max_redirects,
            )
            entries = parse_news_sitemap(body.body)
        except FetchError as exc:
            logger.warning("archive sitemap fetch failed", extra={"url": child, "error": str(exc)})
            continue
        for entry in entries:
            if entry.published_at is not None:
                dates.append(wib_day(entry.published_at))
            if entry.published_at and _in_range(_sitemap_candidate(entry), range_from, range_to):
                candidates.append(_sitemap_candidate(entry))
    return candidates, dates


def _import_candidates(
    settings: Settings,
    store: IngestionStore,
    run: Mapping[str, Any],
    source: Mapping[str, Any],
    candidates: list[Candidate],
    counters: RunCounters,
    *,
    historical: bool,
    daily_cap: int,
    today: date,
    now: datetime,
    fetcher: Fetcher,
    extractor: Extractor,
) -> None:
    seen_urls: set[str] = set()
    for candidate in candidates:
        if is_video_title(candidate.title):
            counters.skipped_video += 1
            continue
        if historical:
            if counters.imported >= _DAILY_IMPORT_CAP:
                break
        elif not _in_daily_window(candidate, today, now):
            continue

        normalized = normalize_url(candidate.url)
        if normalized in seen_urls:
            counters.skipped_duplicate += 1
            continue
        seen_urls.add(normalized)

        day = wib_day(candidate.published_at or now)
        category = (
            candidate.categories[0] if candidate.categories else category_from_url(candidate.url)
        )
        record = ArticleRecord(
            source_id=str(source["id"]),
            title=candidate.title,
            canonical_url=candidate.url,
            normalized_url=normalized,
            language=str(source.get("language") or "id"),
            website_name=str(source["name"]) if source.get("name") else None,
            author=candidate.author,
            published_at=candidate.published_at,
            description=candidate.description,
            featured_image_url=candidate.image_url,
            category=category,
            content_hash=content_hash(candidate.description or candidate.title),
            source_guid=candidate.guid,
        )
        outcome = store.try_insert_article(
            record,
            daily_cap=daily_cap,
            wib_date=day,
            near_duplicate_lookback_days=settings.rss_near_duplicate_lookback_days,
        )
        if outcome.reason == "cap":
            counters.skipped_cap += 1
            if not historical:
                break
            continue
        if outcome.reason == "duplicate":
            counters.skipped_duplicate += 1
            continue
        if not outcome.article_id:
            counters.failed += 1
            continue

        counters.imported += 1
        article_id = outcome.article_id
        store.log(
            stage="ingestion",
            level="info",
            message="article imported",
            article_id=article_id,
            details={
                "run_id": str(run["id"]),
                "source_id": str(source["id"]),
                "url": candidate.url,
                "wib_date": day.isoformat(),
                "near_duplicate_of": outcome.near_duplicate_of,
            },
        )
        try:
            page = fetcher(
                candidate.url,
                timeout=settings.rss_request_timeout_seconds,
                max_bytes=settings.rss_max_article_bytes,
                user_agent=settings.rss_user_agent,
                max_redirects=settings.rss_max_redirects,
                allowed_content_types=_HTML_TYPES,
            )
        except FetchError as exc:
            counters.failed += 1
            store.save_extraction(
                article_id,
                success=False,
                method="none",
                text=None,
                error=str(exc),
                content_hash=None,
            )
            store.log(
                stage="extraction",
                level="warning",
                message="article fetch failed",
                article_id=article_id,
                details={"run_id": str(run["id"]), "url": candidate.url, "error": str(exc)},
            )
            continue

        extraction = extractor(page.body.decode("utf-8", errors="replace"), candidate.url)
        if extraction.text:
            store.save_extraction(
                article_id,
                success=True,
                method=extraction.method,
                text=extraction.text,
                error=None,
                content_hash=content_hash(extraction.text),
            )
            store.log(
                stage="extraction",
                level="info",
                message="article extracted",
                article_id=article_id,
                provider=extraction.method,
                details={"run_id": str(run["id"]), "url": candidate.url},
            )
        else:
            counters.failed += 1
            store.save_extraction(
                article_id,
                success=False,
                method=extraction.method,
                text=None,
                error=extraction.error or "extraction returned no text",
                content_hash=None,
            )
            store.log(
                stage="extraction",
                level="warning",
                message="article extraction failed",
                article_id=article_id,
                details={
                    "run_id": str(run["id"]),
                    "url": candidate.url,
                    "error": extraction.error,
                },
            )


def execute_run(
    settings: Settings,
    store: IngestionStore,
    run: Mapping[str, Any],
    *,
    fetcher: Fetcher | None = None,
    extractor: Extractor | None = None,
    now: datetime | None = None,
) -> int:
    """Execute one ingestion run. Returns a process exit code."""
    fetcher = fetcher or fetch_url
    extractor = extractor or extract_article
    now = now or now_wib()
    today = wib_day(now)
    trigger = str(run.get("trigger") or "scheduled")
    historical = trigger == "historical"
    range_from = run.get("range_from")
    range_to = run.get("range_to")
    if historical and (range_from is None or range_to is None):
        store.finish_run(
            str(run["id"]),
            status="failed",
            counters={},
            error="historical import requires range_from and range_to",
        )
        return 2

    daily_cap = store.get_setting_int("daily_article_cap", _DAILY_IMPORT_CAP)
    counters = RunCounters()
    archive_dates: list[date] = []
    sources = store.list_sources(run.get("source_id"))
    failures: list[str] = []

    store.log(
        stage="ingestion",
        level="info",
        message="ingestion run started",
        details={"run_id": str(run["id"]), "trigger": trigger, "sources": len(sources)},
    )

    for source in sources:
        source_id = str(source["id"])
        try:
            if historical:
                candidates, dates = _discover_archive(
                    source, settings, fetcher, range_from, range_to
                )
                archive_dates.extend(dates)
                store.touch_archive(source_id, min(dates) if dates else None)
            else:
                candidates, bozo, bozo_message = _fetch_feed(source, settings, fetcher)
                store.update_source_feed(
                    source_id,
                    feed_title=None,
                    feed_description=None,
                    item_count=len(candidates),
                )
                if bozo and bozo_message:
                    store.mark_source_degraded(source_id, bozo_message)
                else:
                    store.mark_source_healthy(source_id)
        except Exception as exc:
            failures.append(f"{source.get('name')}: {exc}")
            store.mark_source_error(source_id, str(exc))
            store.log(
                stage="ingestion",
                level="error",
                message="source poll failed",
                details={"run_id": str(run["id"]), "source_id": source_id, "error": str(exc)},
            )
            continue

        counters.found += len(candidates)
        ordered = _sort_newest_first(candidates)
        _import_candidates(
            settings,
            store,
            run,
            source,
            ordered,
            counters,
            historical=historical,
            daily_cap=daily_cap,
            today=today,
            now=now,
            fetcher=fetcher,
            extractor=extractor,
        )

    if not sources:
        status, error = "failed", "no enabled RSS sources"
    elif failures and len(failures) == len(sources):
        status, error = "failed", "; ".join(failures)[:2000]
    else:
        status, error = "completed", ("; ".join(failures)[:2000] if failures else None)

    store.finish_run(
        str(run["id"]),
        status=status,
        counters=counters.as_dict(),
        error=error,
        archive_from=min(archive_dates) if archive_dates else None,
        archive_to=max(archive_dates) if archive_dates else None,
    )
    store.log(
        stage="ingestion",
        level="info" if status == "completed" else "error",
        message="ingestion run finished",
        details={"run_id": str(run["id"]), **counters.as_dict(), "status": status},
    )
    return 0 if status == "completed" else 1


def run_from_cli(
    settings: Settings,
    store: PostgresIngestionStore,
    *,
    trigger: str,
    source_id: str | None,
    range_from: date | None,
    range_to: date | None,
) -> int:
    run = store.create_run(
        trigger=trigger,
        source_id=source_id,
        range_from=range_from,
        range_to=range_to,
    )
    return execute_run(settings, store, run)


def run_queued(settings: Settings, store: PostgresIngestionStore) -> bool:
    """Claim and execute one queued dashboard request, if any."""
    run = store.claim_run(settings.worker_id, settings.ingestion_lease_seconds)
    if run is None:
        return False
    execute_run(settings, store, run)
    return True
