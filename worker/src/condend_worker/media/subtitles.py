from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from condend_worker.media.config import BrandingSettings, SubtitleSettings


@dataclass(frozen=True)
class SubtitleCue:
    start: float
    end: float
    lines: tuple[str, ...]

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": round(self.start, 3),
            "end": round(self.end, 3),
            "text": self.text,
        }


def _word_parts(item: Any) -> tuple[str, float, float]:
    if isinstance(item, Mapping):
        return (
            str(item.get("text") or ""),
            float(item.get("start") or 0.0),
            float(item.get("end") or item.get("start") or 0.0),
        )
    return str(item.text), float(item.start), float(item.end)


def wrap_subtitle_lines(
    words: Sequence[str],
    max_chars_per_line: int,
    max_lines: int,
) -> tuple[str, ...]:
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if not current:
            current = word
        elif len(candidate) <= max_chars_per_line:
            current = candidate
            continue
        else:
            lines.append(current)
            current = word
        while len(current) > max_chars_per_line:
            lines.append(current[:max_chars_per_line])
            current = current[max_chars_per_line:]
    if current:
        lines.append(current)
    return tuple(lines[:max_lines])


def build_cues(
    words: Sequence[Any],
    *,
    max_chars_per_line: int = 34,
    max_lines: int = 2,
    max_cue_seconds: float = 4.0,
) -> list[SubtitleCue]:
    items = []
    for raw in words:
        text, start, end = _word_parts(raw)
        clean = re.sub(r"\s+", " ", text).strip()
        if not clean:
            continue
        end = max(end, start + 0.05)
        items.append((clean, start, end))
    items.sort(key=lambda item: item[1])

    cues: list[SubtitleCue] = []
    current_words: list[str] = []
    cue_start: float | None = None
    cue_end: float | None = None
    previous_word_end: float | None = None

    def flush() -> None:
        nonlocal current_words, cue_start, cue_end
        if current_words and cue_start is not None and cue_end is not None:
            lines = wrap_subtitle_lines(current_words, max_chars_per_line, max_lines)
            if lines:
                cues.append(SubtitleCue(start=cue_start, end=cue_end, lines=lines))
        current_words = []
        cue_start = None
        cue_end = None

    for word, start, end in items:
        if previous_word_end is not None and start - previous_word_end > 0.9 and current_words:
            flush()
        if current_words and cue_start is not None and cue_end is not None:
            candidate_words = [*current_words, word]
            candidate_lines = wrap_subtitle_lines(candidate_words, max_chars_per_line, max_lines)
            too_long = (
                len(" ".join(candidate_words)) > max_chars_per_line * max_lines
                or len(candidate_lines) > max_lines
                or any(len(line) > max_chars_per_line for line in candidate_lines)
            )
            too_slow = end - cue_start > max_cue_seconds
            if too_long or too_slow:
                flush()
        if not current_words:
            cue_start = start
        current_words.append(word)
        cue_end = end
        previous_word_end = end
        stripped = word.rstrip("\"')]}")
        if stripped and stripped[-1] in ".?!" and cue_end - (cue_start or start) >= 0.6:
            flush()
    flush()

    # Keep cues monotonic and non-overlapping; extend very short cues slightly.
    adjusted: list[SubtitleCue] = []
    for index, cue in enumerate(cues):
        next_start = cues[index + 1].start if index + 1 < len(cues) else None
        start = max(0.0, cue.start)
        end = max(cue.end, start + 0.35)
        if next_start is not None:
            end = min(end, max(start + 0.12, next_start - 0.01))
        adjusted.append(SubtitleCue(start=start, end=end, lines=cue.lines))
    return adjusted


def format_srt_timestamp(seconds: float) -> str:
    total_ms = max(0, round(seconds * 1000))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def format_ass_timestamp(seconds: float) -> str:
    total_cs = max(0, round(seconds * 100))
    hours, remainder = divmod(total_cs, 360_000)
    minutes, remainder = divmod(remainder, 6_000)
    secs, centis = divmod(remainder, 100)
    return f"{hours:d}:{minutes:02d}:{secs:02d}.{centis:02d}"


def ass_color(color: str, *, alpha: str = "00") -> str:
    cleaned = str(color or "").strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", cleaned):
        cleaned = "fdf8ee"
    red, green, blue = cleaned[0:2], cleaned[2:4], cleaned[4:6]
    return f"&H{alpha}{blue}{green}{red}".upper()


def _ass_escape(text: str) -> str:
    safe = text.replace("\\", "/").replace("{", "(").replace("}", ")")
    return safe.replace("\n", "\\N")


def _ass_dialogue(cue: SubtitleCue) -> str:
    lines = [_ass_escape(line) for line in cue.lines]
    text = "\\N".join(lines)
    return (
        f"Dialogue: 0,{format_ass_timestamp(cue.start)},{format_ass_timestamp(cue.end)},"
        f"Subtitle,,0,0,0,,{text}"
    )


def render_srt(cues: Sequence[SubtitleCue]) -> str:
    blocks = []
    for index, cue in enumerate(cues, start=1):
        blocks.append(
            f"{index}\n"
            f"{format_srt_timestamp(cue.start)} --> {format_srt_timestamp(cue.end)}\n"
            f"{cue.text}\n"
        )
    return "\n".join(blocks)


def _scene_title_text(scene: Mapping[str, Any]) -> str:
    raw = str(scene.get("subtitle_text") or scene.get("narration") or "").strip()
    raw = raw.split(". ")[0].strip().rstrip(".,;:")
    words = raw.split()
    shortened = " ".join(words[:7])
    if len(shortened) > 46:
        shortened = shortened[:45].rstrip() + "…"
    return shortened


def render_ass(
    cues: Sequence[SubtitleCue],
    *,
    subtitle: SubtitleSettings,
    branding: BrandingSettings,
    scenes: Sequence[Mapping[str, Any]],
    video_width: int = 1080,
    video_height: int = 1920,
) -> str:
    primary = ass_color(subtitle.primary_color)
    outline = ass_color(subtitle.outline_color)
    brand_box = ass_color("#16130f")
    accent = ass_color("#f08562")
    title_size = max(30, int(subtitle.font_size * 0.72))
    brand_size = max(26, int(subtitle.font_size * 0.62))
    lower_third_margin_v = subtitle.margin_v + int(subtitle.font_size * 2.6)

    style_format = (
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding"
    )
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {video_width}",
        f"PlayResY: {video_height}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "YCbCr Matrix: TV.709",
        "",
        "[V4+ Styles]",
        style_format,
        (
            f"Style: Subtitle,{subtitle.font},{subtitle.font_size},{primary},{primary},"
            f"{outline},&H80000000,-1,0,0,0,100,100,0,0,1,{subtitle.outline:g},"
            f"{subtitle.shadow:g},2,{subtitle.margin_h},{subtitle.margin_h},"
            f"{subtitle.margin_v},1"
        ),
        (
            f"Style: SceneTitle,{subtitle.font},{title_size},{primary},{primary},"
            f"{outline},&H80000000,-1,0,0,0,100,100,1,0,3,{max(8.0, subtitle.outline * 2):g},0,"
            f"7,{subtitle.margin_h},{subtitle.margin_h},170,1"
        ),
        (
            f"Style: LowerThird,{subtitle.font},{brand_size},{primary},{primary},"
            f"{brand_box},&H80000000,-1,0,0,0,100,100,1,0,3,{max(8.0, subtitle.outline * 2):g},0,"
            f"1,{subtitle.margin_h},{subtitle.margin_h},{lower_third_margin_v},1"
        ),
        (
            f"Style: Brand,{subtitle.font},{brand_size},{accent},{accent},"
            f"{outline},&H80000000,-1,0,0,0,100,100,1,0,1,2,0,"
            f"9,{subtitle.margin_h},{subtitle.margin_h},170,1"
        ),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    dialogues: list[str] = []
    for scene in scenes:
        start = float(scene.get("start_seconds") or 0.0)
        duration = float(scene.get("duration_seconds") or 0.0)
        title_end = min(start + branding.title_duration_seconds, max(start + 0.5, start + duration))
        if branding.show_scene_titles:
            order = int(scene.get("scene_order") or 0)
            title = _scene_title_text(scene)
            if title:
                label = f"{{\\fad(250,250)}}SCENE {order:02d} · {_ass_escape(title)}"
                dialogues.append(
                    f"Dialogue: 1,{format_ass_timestamp(start)},{format_ass_timestamp(title_end)},"
                    f"SceneTitle,,0,0,0,,{label}"
                )
    if branding.show_branding:
        first_start = float(scenes[0].get("start_seconds") or 0.0) if scenes else 0.0
        first_duration = float(scenes[0].get("duration_seconds") or 0.0) if scenes else 0.0
        end = first_start + min(max(3.0, branding.title_duration_seconds * 1.4), first_duration)
        lower_text = _ass_escape(
            f"{branding.name.upper()} · {branding.tagline}"
            if branding.tagline
            else branding.name.upper()
        )
        dialogues.append(
            f"Dialogue: 2,{format_ass_timestamp(first_start)},{format_ass_timestamp(end)},"
            f"LowerThird,,0,0,0,,{{\\fad(200,250)}}{lower_text}"
        )
        brand_end = first_start + max(1.0, first_duration)
        dialogues.append(
            f"Dialogue: 1,{format_ass_timestamp(first_start)},{format_ass_timestamp(brand_end)},"
            f"Brand,,0,0,0,,{_ass_escape(branding.name.upper())}"
        )
    dialogues.extend(_ass_dialogue(cue) for cue in cues)
    lines.extend(dialogues)
    return "\n".join(lines) + "\n"


def validate_subtitles(
    cues: Sequence[SubtitleCue],
    *,
    timeline_duration: float,
    narration_end_seconds: float | None = None,
) -> dict[str, Any]:
    issues: list[str] = []
    if not cues:
        issues.append("Tidak ada cue subtitle yang dihasilkan.")
    tolerance = 0.35
    previous_end = -1.0
    for index, cue in enumerate(cues, start=1):
        if cue.end <= cue.start:
            issues.append(
                f"Cue {index} memiliki durasi tidak valid ({cue.start:.2f}-{cue.end:.2f})."
            )
        if cue.start < previous_end - 0.02:
            issues.append(f"Cue {index} tumpang tindih dengan cue sebelumnya.")
        if cue.end > timeline_duration + tolerance:
            issues.append(
                f"Cue {index} berakhir {cue.end:.2f}s, "
                f"melewati durasi video {timeline_duration:.2f}s."
            )
        for line in cue.lines:
            if len(line) > 60:
                issues.append(f"Cue {index} memiliki baris terlalu panjang ({len(line)} karakter).")
        previous_end = cue.end
    if cues:
        last_end = cues[-1].end
        speech_end = (
            narration_end_seconds if narration_end_seconds is not None else timeline_duration
        )
        if last_end > timeline_duration + tolerance:
            issues.append(
                f"Subtitle melewati akhir audio ({last_end:.2f}s > {timeline_duration:.2f}s)."
            )
        if speech_end - last_end > 1.5:
            issues.append(
                f"Subtitle berakhir terlalu awal dari narasi "
                f"({last_end:.2f}s vs {speech_end:.2f}s)."
            )
    return {
        "ok": not issues,
        "issues": issues,
        "cue_count": len(cues),
        "first_cue_start": round(cues[0].start, 3) if cues else None,
        "last_cue_end": round(cues[-1].end, 3) if cues else None,
        "timeline_duration": round(timeline_duration, 3),
        "narration_end_seconds": round(
            narration_end_seconds if narration_end_seconds is not None else timeline_duration, 3
        ),
    }
