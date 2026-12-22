from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime


class SitemapParseError(Exception):
    """Raised when a sitemap body is not valid XML."""


@dataclass(frozen=True)
class SitemapArticle:
    url: str
    title: str | None
    published_at: datetime | None


def _localname(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text(element: ET.Element | None) -> str | None:
    if element is None or element.text is None:
        return None
    value = element.text.strip()
    return value or None


def _parse(body: bytes) -> ET.Element:
    try:
        return ET.fromstring(body)
    except ET.ParseError as exc:
        raise SitemapParseError(str(exc)) from exc


def parse_sitemap_index(body: bytes) -> list[str]:
    root = _parse(body)
    locations: list[str] = []
    for element in root.iter():
        if _localname(element.tag) == "loc":
            value = _text(element)
            if value:
                locations.append(value)
    return locations


def parse_news_sitemap(body: bytes) -> list[SitemapArticle]:
    root = _parse(body)
    articles: list[SitemapArticle] = []
    for url_element in root.iter():
        if _localname(url_element.tag) != "url":
            continue
        loc = title = published = None
        for child in url_element.iter():
            name = _localname(child.tag)
            if name == "loc" and loc is None:
                loc = _text(child)
            elif name == "title" and title is None:
                title = _text(child)
            elif name == "publication_date" and published is None:
                published = _text(child)
        if not loc:
            continue
        published_at: datetime | None = None
        if published:
            try:
                published_at = datetime.fromisoformat(published)
            except ValueError:
                published_at = None
        articles.append(SitemapArticle(url=loc, title=title, published_at=published_at))
    return articles
