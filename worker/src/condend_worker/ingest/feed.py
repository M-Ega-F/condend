from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import UTC, datetime

import feedparser


class FeedParseError(Exception):
    """Raised when a feed body cannot be parsed into entries."""


@dataclass(frozen=True)
class FeedItem:
    title: str
    link: str
    guid: str | None
    published_at: datetime | None
    description: str | None
    author: str | None
    image_url: str | None
    categories: tuple[str, ...]


@dataclass(frozen=True)
class ParsedFeed:
    title: str | None
    description: str | None
    items: tuple[FeedItem, ...]
    bozo: bool
    bozo_message: str | None


def _entry_datetime(entry: dict) -> datetime | None:
    for key in ("published_parsed", "updated_parsed"):
        parsed = entry.get(key)
        if parsed:
            return datetime.fromtimestamp(calendar.timegm(parsed), tz=UTC)
    return None


def _entry_image(entry: dict) -> str | None:
    for media in entry.get("media_content") or []:
        if media.get("url"):
            return str(media["url"])
    for thumb in entry.get("media_thumbnail") or []:
        if thumb.get("url"):
            return str(thumb["url"])
    for enclosure in entry.get("enclosures") or []:
        if str(enclosure.get("type", "")).startswith("image/") and enclosure.get("href"):
            return str(enclosure["href"])
    for link in entry.get("links") or []:
        if link.get("rel") == "enclosure" and str(link.get("type", "")).startswith("image/"):
            return str(link.get("href"))
    return None


def parse_feed(body: bytes) -> ParsedFeed:
    parsed = feedparser.parse(body)
    bozo_message = None
    if parsed.get("bozo"):
        exception = parsed.get("bozo_exception")
        bozo_message = str(exception) if exception else "feed is not well formed"
    entries = parsed.get("entries") or []
    if not entries and bozo_message:
        raise FeedParseError(bozo_message)
    items: list[FeedItem] = []
    for entry in entries:
        link = str(entry.get("link") or "").strip()
        title = str(entry.get("title") or "").strip()
        if not link or not title:
            continue
        categories = tuple(
            str(tag.get("term")) for tag in entry.get("tags") or [] if tag.get("term")
        )
        items.append(
            FeedItem(
                title=title,
                link=link,
                guid=str(entry.get("id")) if entry.get("id") else None,
                published_at=_entry_datetime(entry),
                description=str(entry.get("summary")) if entry.get("summary") else None,
                author=str(entry.get("author")) if entry.get("author") else None,
                image_url=_entry_image(entry),
                categories=categories,
            )
        )
    feed = parsed.get("feed") or {}
    return ParsedFeed(
        title=str(feed.get("title")) if feed.get("title") else None,
        description=str(feed.get("subtitle")) if feed.get("subtitle") else None,
        items=tuple(items),
        bozo=bool(bozo_message),
        bozo_message=bozo_message,
    )
