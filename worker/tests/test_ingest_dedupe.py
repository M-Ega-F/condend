from __future__ import annotations

from condend_worker.ingest.dedupe import (
    category_from_url,
    content_hash,
    is_near_duplicate_title,
    is_video_title,
    normalize_url,
)


def test_video_title_detection() -> None:
    assert is_video_title("Video: Pasar Anjlok")
    assert is_video_title("  video : apa ini")
    assert not is_video_title("VIDEOGRAFIS jadi tren")
    assert not is_video_title("Pasar Anjlok")


def test_normalize_url_removes_tracking_and_fragment() -> None:
    left = "https://Example.com/News/Artikel/?utm_source=x&utm_medium=y&b=2&a=1#top"
    right = "https://example.com/News/Artikel?a=1&b=2"

    assert normalize_url(left) == right
    assert normalize_url("https://example.com") == "https://example.com/"


def test_content_hash_ignores_case_and_whitespace() -> None:
    assert content_hash("Halo   Dunia") == content_hash("halo dunia")


def test_near_duplicate_titles() -> None:
    assert is_near_duplicate_title(
        "Harga Emas Naik Tajam Hari Ini",
        "Harga Emas Naik Tajam Hari Ini!",
    )
    assert not is_near_duplicate_title(
        "Harga Emas Naik Tajam",
        "Kurs Rupiah Melemah Pagi Ini",
    )


def test_category_from_cnbc_style_url() -> None:
    assert (
        category_from_url("https://www.cnbcindonesia.com/market/20261221192000-17-1/judul")
        == "market"
    )
    assert category_from_url("https://example.com/artikel") is None
