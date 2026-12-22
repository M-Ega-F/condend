from __future__ import annotations

import io
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from condend_worker.config import Settings

WIDTH = 1080
HEIGHT = 1920

PAPER = (246, 240, 228)
MUTED = (189, 178, 160)
ACCENT = (240, 133, 98)
SURFACE = (30, 26, 21)
RULE = (58, 51, 42)

FONT_CANDIDATES_BOLD = (
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/calibrib.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
)
FONT_CANDIDATES_REGULAR = (
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/calibri.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)


class MotionGraphicError(Exception):
    """Raised when a motion graphic template cannot be rendered."""


@dataclass
class GeneratedMotionGraphic:
    data: bytes
    mime_type: str
    width: int
    height: int
    template: str
    headline: str
    provider: str = "internal"
    model: str = "motion-graphics-v1"
    license_info: dict[str, Any] = field(default_factory=dict)


def find_font_path(settings: Settings | None, *, bold: bool = False) -> Path | None:
    explicit = settings.render_font_path if settings is not None else None
    if explicit and Path(explicit).is_file():
        return Path(explicit)
    for candidate in FONT_CANDIDATES_BOLD if bold else FONT_CANDIDATES_REGULAR:
        path = Path(candidate)
        if path.is_file():
            return path
    return None


def _load_font(
    settings: Settings | None, size: int, *, bold: bool = False
) -> ImageFont.FreeTypeFont:
    path = find_font_path(settings, bold=bold)
    if path is not None:
        try:
            return ImageFont.truetype(str(path), size)
        except OSError as exc:
            raise MotionGraphicError(f"gagal memuat font {path}: {exc}") from exc
    try:
        return ImageFont.load_default(size=size)
    except Exception as exc:
        raise MotionGraphicError(
            "font tidak ditemukan; pasang fonts-liberation atau atur RENDER_FONT_PATH"
        ) from exc


def wrap_text(text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if not current or font.getlength(candidate) <= max_width:
            current = candidate
            continue
        lines.append(current)
        current = word
        while font.getlength(current) > max_width and len(current) > 1:
            cut = len(current)
            while cut > 1 and font.getlength(current[:cut]) > max_width:
                cut -= 1
            lines.append(current[:cut])
            current = current[cut:]
    if current:
        lines.append(current)
    return lines


def _fit_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    settings: Settings | None,
    *,
    max_width: int,
    max_lines: int,
    start_size: int,
    min_size: int = 44,
    bold: bool = True,
) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    size = start_size
    while size >= min_size:
        font = _load_font(settings, size, bold=bold)
        lines = wrap_text(text, font, max_width)
        if lines and len(lines) <= max_lines:
            return font, lines
        size -= 8
    font = _load_font(settings, min_size, bold=bold)
    return font, wrap_text(text, font, max_width)[:max_lines]


def _draw_lines(
    draw: ImageDraw.ImageDraw,
    lines: list[str],
    font: ImageFont.FreeTypeFont,
    *,
    x: int,
    y: int,
    line_height: int,
    fill: tuple[int, int, int],
) -> int:
    cursor = y
    for line in lines:
        draw.text((x, cursor), line, font=font, fill=fill)
        cursor += line_height
    return cursor


def _gradient_background() -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), (26, 21, 17))
    draw = ImageDraw.Draw(image)
    top = (58, 47, 36)
    bottom = (30, 24, 19)
    for row in range(HEIGHT):
        ratio = row / (HEIGHT - 1)
        color = tuple(int(top[i] + (bottom[i] - top[i]) * ratio) for i in range(3))
        draw.line([(0, row), (WIDTH, row)], fill=color)
    return image


STAT_PATTERN = re.compile(
    r"(?:Rp\s*)?\d[\d.,]*\s*(?:%|persen|juta|miliar|triliun|ribu|orang|tahun|hari|poin|kursi|formasi)?",
    re.IGNORECASE,
)


def extract_stat(text: str) -> str | None:
    matches = [match.group(0).strip() for match in STAT_PATTERN.finditer(text or "")]
    matches = [item for item in matches if any(char.isdigit() for char in item)]
    if not matches:
        return None
    best = max(matches, key=len)
    return best if len(best) >= 2 else None


def classify_template(scene: Mapping[str, Any], position: int, total: int) -> str:
    text = " ".join(
        part
        for part in (str(scene.get("subtitle_text") or ""), str(scene.get("narration") or ""))
        if part
    )
    if extract_stat(text):
        return "stat_card"
    if position == total or '"' in text or "“" in text or "kutipan" in text.lower():
        return "quote"
    return "scene_title"


def _short_headline(scene: Mapping[str, Any], max_chars: int = 96) -> str:
    subtitle = str(scene.get("subtitle_text") or "").strip()
    narration = str(scene.get("narration") or "").strip()
    source = subtitle or narration
    source = source.split(". ")[0].strip()
    if len(source) > max_chars:
        cut = source[:max_chars].rsplit(" ", 1)[0]
        return (cut or source[:max_chars]).rstrip(".,;:") + "…"
    return source.rstrip(".,;:")


def render_motion_graphic(
    scene: Mapping[str, Any],
    *,
    position: int,
    total: int,
    settings: Settings | None = None,
    brand_name: str = "Condend",
) -> GeneratedMotionGraphic:
    template = classify_template(scene, position, total)
    headline = _short_headline(scene)
    image = _gradient_background()
    draw = ImageDraw.Draw(image)

    # Decorative geometry: editorial news card with warm accent block.
    draw.rectangle([0, 0, 24, HEIGHT], fill=ACCENT)
    draw.rectangle([72, 150, WIDTH - 72, 153], fill=RULE)
    draw.ellipse([WIDTH - 520, 240, WIDTH + 220, 980], outline=RULE, width=4)
    draw.ellipse([WIDTH - 390, 370, WIDTH + 90, 850], outline=(80, 69, 55), width=2)

    small = _load_font(settings, 34, bold=True)
    meta = f"{brand_name.upper()}  ·  {position:02d}/{total:02d}"
    draw.text((84, 190), meta, font=small, fill=ACCENT)
    label = {"stat_card": "ANGKA UTAMA", "quote": "KUTIPAN", "scene_title": "SOROTAN"}[template]
    draw.text((84, 244), label, font=small, fill=MUTED)

    content_x = 96
    max_width = WIDTH - content_x - 96
    if template == "stat_card":
        stat = (
            extract_stat(f"{scene.get('subtitle_text') or ''} {scene.get('narration') or ''}")
            or headline
        )
        stat_font, stat_lines = _fit_text(
            draw,
            stat,
            settings,
            max_width=max_width,
            max_lines=2,
            start_size=230,
            min_size=110,
            bold=True,
        )
        _draw_lines(
            draw,
            stat_lines,
            stat_font,
            x=content_x - 6,
            y=560,
            line_height=int(stat_font.size * 1.05),
            fill=PAPER,
        )
        cursor = 560 + len(stat_lines) * int(stat_font.size * 1.05) + 40
        draw.rectangle([content_x, cursor, content_x + 140, cursor + 10], fill=ACCENT)
        body_font, body_lines = _fit_text(
            draw,
            headline,
            settings,
            max_width=max_width,
            max_lines=4,
            start_size=64,
            min_size=42,
            bold=False,
        )
        _draw_lines(
            draw,
            body_lines,
            body_font,
            x=content_x,
            y=cursor + 54,
            line_height=int(body_font.size * 1.32),
            fill=PAPER,
        )
    elif template == "quote":
        quote_mark_font = _load_font(settings, 240, bold=True)
        draw.text((content_x - 10, 430), "“", font=quote_mark_font, fill=ACCENT)
        body_font, body_lines = _fit_text(
            draw,
            headline,
            settings,
            max_width=max_width,
            max_lines=7,
            start_size=78,
            min_size=46,
            bold=False,
        )
        _draw_lines(
            draw,
            body_lines,
            body_font,
            x=content_x,
            y=780,
            line_height=int(body_font.size * 1.34),
            fill=PAPER,
        )
    else:
        title_font, title_lines = _fit_text(
            draw,
            headline,
            settings,
            max_width=max_width,
            max_lines=5,
            start_size=104,
            min_size=54,
            bold=True,
        )
        draw.rectangle([content_x, 590, content_x + 180, 600], fill=ACCENT)
        _draw_lines(
            draw,
            title_lines,
            title_font,
            x=content_x,
            y=660,
            line_height=int(title_font.size * 1.18),
            fill=PAPER,
        )

    # Footer strip stays above the burned subtitle safe area.
    draw.rectangle([72, HEIGHT - 520, WIDTH - 72, HEIGHT - 517], fill=RULE)
    footer = _load_font(settings, 30, bold=False)
    draw.text((84, HEIGHT - 490), "9:16 · 1080x1920 · 30 fps", font=footer, fill=MUTED)

    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return GeneratedMotionGraphic(
        data=buffer.getvalue(),
        mime_type="image/png",
        width=WIDTH,
        height=HEIGHT,
        template=template,
        headline=headline,
        license_info={
            "name": f"Condend motion graphic ({template})",
            "provider": "internal",
            "license": "Generated in-worker template, no external asset",
            "template": template,
        },
    )
