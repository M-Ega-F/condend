from __future__ import annotations

import asyncio
import itertools
import sys
import types

import pytest

from condend_worker.config import Settings
from condend_worker.media.config import BrandingSettings, SubtitleSettings, TtsSettings
from condend_worker.media.subtitles import (
    SubtitleCue,
    ass_color,
    build_cues,
    format_ass_timestamp,
    format_srt_timestamp,
    render_ass,
    render_srt,
    validate_subtitles,
    wrap_subtitle_lines,
)
from condend_worker.media.tts import (
    EdgeTTSProvider,
    FallbackTTSProvider,
    PiperTTSProvider,
    TTSProviderError,
    UnavailableTTSProvider,
    _boundaries_from_chunks,
    build_tts_provider,
    derive_word_timings,
    ensure_word_timings,
    normalize_rate,
)
from tests.media_helpers import StubTTSProvider


def test_normalize_rate_formats_percentages() -> None:
    assert normalize_rate(None) == "+0%"
    assert normalize_rate("10") == "+10%"
    assert normalize_rate("-5%") == "-5%"
    assert normalize_rate(12) == "+12%"
    assert normalize_rate("abc") == "+0%"


def test_derive_word_timings_weights_words_and_covers_span() -> None:
    timings = derive_word_timings("Pemerintah buka pendaftaran CPNS", 0.0, 2.0)
    assert [item.text for item in timings] == ["Pemerintah", "buka", "pendaftaran", "CPNS"]
    assert timings[0].start == 0.0
    assert timings[-1].end == 2.0
    for previous, current in itertools.pairwise(timings):
        assert current.start == pytest.approx(previous.end)
    assert timings[0].end - timings[0].start > timings[1].end - timings[1].start
    assert derive_word_timings("   ", 0, 1) == []


def test_ensure_word_timings_falls_back_when_boundaries_missing() -> None:
    existing = derive_word_timings("satu dua", 0.0, 1.0)[:1]
    assert ensure_word_timings(existing, "satu dua", 1.0) == existing
    derived = ensure_word_timings([], "satu dua", 1.0)
    assert len(derived) == 2
    assert derived[0].start == 0.05
    assert derived[-1].end == 0.95


def test_boundaries_from_word_and_sentence_chunks() -> None:
    words = _boundaries_from_chunks(
        [
            {"type": "WordBoundary", "offset": 10_000_000, "duration": 5_000_000, "text": "Halo"},
            {"type": "WordBoundary", "offset": 16_000_000, "duration": 4_000_000, "text": "dunia"},
        ],
        "Halo dunia",
    )
    assert [(item.text, item.start, item.end) for item in words] == [
        ("Halo", 1.0, 1.5),
        ("dunia", 1.6, 2.0),
    ]

    sentence_words = _boundaries_from_chunks(
        [
            {
                "type": "SentenceBoundary",
                "offset": 0,
                "duration": 20_000_000,
                "text": "Halo dunia hari ini",
            }
        ],
        "Halo dunia hari ini",
    )
    assert [item.text for item in sentence_words] == ["Halo", "dunia", "hari", "ini"]
    assert sentence_words[-1].end == 2.0


def test_edge_tts_provider_collects_audio_and_boundaries(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    captured: dict[str, object] = {}

    class FakeCommunicate:
        def __init__(self, text, *, voice, rate, boundary, receive_timeout):  # type: ignore[no-untyped-def]
            captured.update(
                {
                    "text": text,
                    "voice": voice,
                    "rate": rate,
                    "boundary": boundary,
                    "receive_timeout": receive_timeout,
                }
            )

        async def stream(self):  # type: ignore[no-untyped-def]
            yield {"type": "audio", "data": b"mp3-bytes"}
            yield {
                "type": "WordBoundary",
                "offset": 1_000_000,
                "duration": 5_000_000,
                "text": "Halo",
            }

    fake_module = types.ModuleType("edge_tts")
    fake_module.Communicate = FakeCommunicate  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "edge_tts", fake_module)

    provider = EdgeTTSProvider(timeout_seconds=30.7)
    result = provider.synthesize(text="Halo", voice="id-ID-GadisNeural", rate="10%")

    assert result.data == b"mp3-bytes"
    assert result.mime_type == "audio/mpeg"
    assert result.provider == "edge_tts"
    assert [(item.text, item.start, item.end) for item in result.boundaries] == [("Halo", 0.1, 0.6)]
    assert captured == {
        "text": "Halo",
        "voice": "id-ID-GadisNeural",
        "rate": "+10%",
        "boundary": "WordBoundary",
        "receive_timeout": 30,
    }
    assert result.license_info["voice"] == "id-ID-GadisNeural"


def test_edge_tts_provider_wraps_failures(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    class BrokenCommunicate:
        def __init__(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            pass

        async def stream(self):  # type: ignore[no-untyped-def]
            if False:
                yield {}
            raise RuntimeError("network down")

    fake_module = types.ModuleType("edge_tts")
    fake_module.Communicate = BrokenCommunicate  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "edge_tts", fake_module)

    with pytest.raises(TTSProviderError, match="Edge TTS gagal"):
        EdgeTTSProvider().synthesize(text="Halo", voice="v", rate="+0%")


def test_fallback_tts_provider_tries_primary_then_fallback() -> None:
    primary = StubTTSProvider(name="edge_tts", fail=True)
    fallback = StubTTSProvider(name="piper")
    sleeps: list[float] = []

    provider = FallbackTTSProvider(primary, fallback, sleep=sleeps.append)
    result = provider.synthesize(text="Halo dunia", voice="v", rate="+0%")

    assert provider.name == "edge_tts"
    assert result.provider == "piper"
    assert [call["text"] for call in primary.calls] == ["Halo dunia"]
    assert [call["text"] for call in fallback.calls] == ["Halo dunia"]
    assert sleeps == [0.2]


def test_fallback_tts_provider_error_when_everything_fails() -> None:
    provider = FallbackTTSProvider(
        StubTTSProvider(name="edge_tts", fail=True),
        StubTTSProvider(name="piper", fail=True),
    )
    with pytest.raises(TTSProviderError, match="edge_tts: edge_tts failed") as exc_info:
        provider.synthesize(text="Halo", voice="v", rate="+0%")
    assert "piper: piper failed" in str(exc_info.value)


def test_piper_provider_requires_binary_and_model() -> None:
    provider = PiperTTSProvider(executable=None, model_path=None)
    with pytest.raises(TTSProviderError, match="belum dikonfigurasi"):
        provider.synthesize(text="Halo", voice="v", rate="+0%")
    provider = PiperTTSProvider(executable="piper", model_path="missing.onnx")
    with pytest.raises(TTSProviderError, match="tidak ditemukan"):
        provider.synthesize(text="Halo", voice="v", rate="+0%")


def test_build_tts_provider_names_and_fallbacks() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    provider = build_tts_provider(settings, TtsSettings())
    assert isinstance(provider, FallbackTTSProvider)
    assert provider.name == "edge_tts"

    kokoro = build_tts_provider(settings, TtsSettings(provider="kokoro", fallback="none"))
    assert isinstance(kokoro, FallbackTTSProvider)
    with pytest.raises(TTSProviderError, match="Kokoro"):
        kokoro.synthesize(text="Halo", voice="v", rate="+0%")

    unavailable = UnavailableTTSProvider("kokoro", "tidak tersedia")
    with pytest.raises(TTSProviderError, match="tidak tersedia"):
        unavailable.synthesize(text="Halo", voice="v", rate="+0%")

    with pytest.raises(TTSProviderError, match="tidak dikenal"):
        build_tts_provider(settings, TtsSettings(provider="elevenlabs"))


def test_wrap_subtitle_lines_respects_limits_and_splits_long_words() -> None:
    lines = wrap_subtitle_lines(["Pemerintah", "memperpanjang", "pendaftaran"], 16, 2)
    assert lines == ("Pemerintah", "memperpanjang")
    assert all(len(line) <= 16 for line in lines)

    long_word = "x" * 35
    lines = wrap_subtitle_lines([long_word], 10, 4)
    assert lines == ("x" * 10, "x" * 10, "x" * 10, "x" * 5)
    assert wrap_subtitle_lines([], 10, 2) == ()


def test_build_cues_groups_words_and_keeps_order() -> None:
    words = [
        {"text": "Pemerintah", "start": 0.0, "end": 0.4},
        {"text": "memperpanjang", "start": 0.4, "end": 0.9},
        {"text": "pendaftaran", "start": 0.9, "end": 1.3},
        {"text": "CPNS.", "start": 1.3, "end": 1.7},
        {"text": "Pelamar", "start": 1.75, "end": 2.0},
        {"text": "diminta", "start": 2.0, "end": 2.4},
        {"text": "membaca", "start": 2.4, "end": 2.8},
        {"text": "pengumuman.", "start": 2.8, "end": 3.2},
    ]
    cues = build_cues(words, max_chars_per_line=24, max_lines=2, max_cue_seconds=4.0)

    assert len(cues) == 2
    assert cues[0].start == 0.0
    assert cues[0].text.startswith("Pemerintah")
    assert cues[1].start >= cues[0].end
    assert all(cue.end > cue.start for cue in cues)
    assert all(len(line) <= 24 for cue in cues for line in cue.lines)
    assert validate_subtitles(cues, timeline_duration=3.4)["ok"] is True


def test_build_cues_respects_max_cue_duration_and_max_lines() -> None:
    words = [
        {"text": f"kata{index}", "start": index * 0.5, "end": index * 0.5 + 0.5}
        for index in range(10)
    ]
    cues = build_cues(words, max_chars_per_line=12, max_lines=1, max_cue_seconds=1.2)
    assert len(cues) >= 4
    assert all(cue.end - cue.start <= 1.25 for cue in cues)
    assert all(len(cue.lines) == 1 for cue in cues)


def test_timestamp_and_color_helpers() -> None:
    assert format_srt_timestamp(0) == "00:00:00,000"
    assert format_srt_timestamp(3723.456) == "01:02:03,456"
    assert format_ass_timestamp(0) == "0:00:00.00"
    assert format_ass_timestamp(3723.456) == "1:02:03.46"
    assert ass_color("#fdf8ee") == "&H00EEF8FD"
    assert ass_color("invalid") == "&H00EEF8FD"
    assert ass_color("#16130f", alpha="80") == "&H800F1316"


def test_render_srt_and_ass_include_branding_and_escape_text() -> None:
    cues = [
        SubtitleCue(start=0.0, end=1.2, lines=("Baris {satu}", "baris dua")),
        SubtitleCue(start=1.3, end=2.5, lines=("Penutup.",)),
    ]
    srt = render_srt(cues)
    assert "1\n00:00:00,000 --> 00:00:01,200\nBaris {satu}\nbaris dua\n" in srt
    assert "2\n00:00:01,300 --> 00:00:02,500\nPenutup.\n" in srt

    scenes = [
        {
            "scene_order": 1,
            "start_seconds": 0.0,
            "duration_seconds": 1.5,
            "subtitle_text": "Pemerintah memperpanjang pendaftaran CPNS 2026.",
            "narration": "Pemerintah memperpanjang pendaftaran CPNS 2026.",
        },
        {
            "scene_order": 2,
            "start_seconds": 1.5,
            "duration_seconds": 1.0,
            "subtitle_text": "Pelamar membaca pengumuman.",
        },
    ]
    ass = render_ass(
        cues,
        subtitle=SubtitleSettings(),
        branding=BrandingSettings(),
        scenes=scenes,
        video_width=1080,
        video_height=1920,
    )
    assert "PlayResX: 1080" in ass and "PlayResY: 1920" in ass
    assert "Style: Subtitle,Arial,54" in ass
    assert "Dialogue: 1,0:00:00.00,0:00:01.50,SceneTitle" in ass
    assert "SCENE 01 · Pemerintah memperpanjang pendaftaran CPNS 2026" in ass
    assert "LowerThird" in ass and "CONDEND · Meja produksi video dari RSS" in ass
    assert "Style: Brand," in ass
    assert "Baris (satu)\\Nbaris dua" in ass

    no_brand = render_ass(
        cues,
        subtitle=SubtitleSettings(),
        branding=BrandingSettings(show_scene_titles=False, show_branding=False),
        scenes=scenes,
    )
    assert "SceneTitle,," not in no_brand
    assert "LowerThird,," not in no_brand
    assert "Brand,," not in no_brand


def test_validate_subtitles_reports_actionable_issues() -> None:
    empty = validate_subtitles([], timeline_duration=10.0)
    assert empty["ok"] is False
    assert "Tidak ada cue" in empty["issues"][0]

    too_long = validate_subtitles(
        [SubtitleCue(start=0.0, end=20.0, lines=("x" * 70,))],
        timeline_duration=10.0,
    )
    issues = " ".join(too_long["issues"])
    assert "melewati durasi video" in issues
    assert "terlalu panjang" in issues

    early = validate_subtitles(
        [SubtitleCue(start=0.0, end=1.0, lines=("Halo",))],
        timeline_duration=10.0,
        narration_end_seconds=10.0,
    )
    assert early["ok"] is False
    assert any("terlalu awal" in issue for issue in early["issues"])

    overlapping = validate_subtitles(
        [
            SubtitleCue(start=0.0, end=2.0, lines=("Satu",)),
            SubtitleCue(start=1.0, end=3.0, lines=("Dua",)),
        ],
        timeline_duration=3.5,
        narration_end_seconds=3.0,
    )
    assert any("tumpang tindih" in issue for issue in overlapping["issues"])

    ok = validate_subtitles(
        [SubtitleCue(start=0.1, end=1.0, lines=("Satu",))],
        timeline_duration=2.0,
        narration_end_seconds=1.5,
    )
    assert ok["ok"] is True
    assert ok["cue_count"] == 1
    assert ok["first_cue_start"] == 0.1
    assert ok["last_cue_end"] == 1.0


def test_asyncio_not_required_for_sync_provider_contract() -> None:
    assert asyncio.iscoroutinefunction(FallbackTTSProvider.synthesize) is False
