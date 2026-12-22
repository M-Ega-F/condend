from __future__ import annotations

from pathlib import Path

from condend_worker.media.config import MediaSettings
from condend_worker.media.qc import (
    QCCheck,
    QCInputs,
    QCResult,
    factual_spot_check,
    is_faststart_mp4,
    run_quality_checks,
)
from condend_worker.media.subtitles import SubtitleCue, render_ass, render_srt
from tests.media_helpers import small_media_settings


def test_factual_spot_check_matches_and_reports_mismatch() -> None:
    article = (
        "Pemerintah memperpanjang pendaftaran CPNS 2026. "
        "Jumlah pelamar mencapai 3,4 juta orang menurut kementerian."
    )
    ok, detail = factual_spot_check(
        "Pemerintah memperpanjang pendaftaran CPNS 2026. Jumlah pelamar mencapai 3,4 juta orang.",
        article,
    )
    assert ok is True
    assert "Kecocokan istilah" in detail
    assert "2/2 angka cocok" in detail

    bad_terms, bad_detail = factual_spot_check(
        "Komet halley melintas dekat mars minggu lalu.",
        article,
    )
    assert bad_terms is False
    assert "Kecocokan istilah" in bad_detail

    bad_numbers, number_detail = factual_spot_check(
        "Pemerintah memperpanjang pendaftaran CPNS 2026 sebanyak 99 kali dan 123 orang.",
        article,
    )
    assert bad_numbers is False
    assert "angka tidak ditemukan" in number_detail

    empty, empty_detail = factual_spot_check("", article)
    assert empty is False
    assert "kosong" in empty_detail

    no_numbers_ok, _ = factual_spot_check(
        "Pemerintah memperpanjang pendaftaran CPNS bagi pelamar.",
        article,
    )
    assert no_numbers_ok is True


def test_factual_spot_check_requires_numbers_mostly_in_article() -> None:
    article = "Anggaran pendidikan 2026 sebesar Rp 500 triliun disetujui."
    ok, detail = factual_spot_check(
        "Anggaran pendidikan 2026 sebesar Rp 999 triliun dan 777 proyek.",
        article,
    )
    assert ok is False
    assert "999" in detail or "777" in detail


def test_is_faststart_mp4_detects_moov_before_mdat(tmp_path: Path) -> None:
    faststart = tmp_path / "fast.mp4"
    faststart.write_bytes((8).to_bytes(4, "big") + b"ftyp" + (8).to_bytes(4, "big") + b"moov")
    assert is_faststart_mp4(faststart) is True

    slowstart = tmp_path / "slow.mp4"
    slowstart.write_bytes(
        (8).to_bytes(4, "big")
        + b"ftyp"
        + (200).to_bytes(4, "big")
        + b"mdat"
        + b"\x00" * 192
        + (8).to_bytes(4, "big")
        + b"moov"
    )
    assert is_faststart_mp4(slowstart) is False

    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"\x00\x01")
    assert is_faststart_mp4(broken) is False
    assert is_faststart_mp4(tmp_path / "missing.mp4") is False


def _qc_inputs(tmp_path: Path) -> QCInputs:
    cue = SubtitleCue(start=0.0, end=1.0, lines=("Halo dunia",))
    return QCInputs(
        video_path=tmp_path / "missing.mp4",
        thumbnail_path=tmp_path / "missing.jpg",
        ass_path=tmp_path / "missing.ass",
        srt_text=render_srt([cue]),
        voiceover_path=tmp_path / "missing.m4a",
        scenes=[
            {
                "scene_order": 1,
                "start_seconds": 0.0,
                "duration_seconds": 2.0,
                "narration": "Halo dunia",
                "asset_id": "asset-1",
            }
        ],
        cues=[cue],
        media_settings=small_media_settings(),
        script_text="Halo dunia",
        article_text="Halo dunia artikel",
        voiceover_metadata={},
        timeline_duration_seconds=2.0,
    )


def test_run_quality_checks_reports_all_failures_with_actionable_details(tmp_path: Path) -> None:
    result = run_quality_checks(_qc_inputs(tmp_path))

    assert result.passed is False
    failed = {check.id for check in result.failed_checks}
    assert {
        "file_integrity",
        "resolution_aspect",
        "codec_container",
        "duration",
        "audio",
        "subtitles",
        "scene_completeness",
        "narration_sync",
        "visual_quality",
    } <= failed
    assert result.scene_count == 1
    assert result.cue_count == 1
    assert result.error_message.startswith("QC gagal: [file_integrity]")
    details = result.to_details()
    assert details["passed"] is False
    assert details["summary"].endswith("pemeriksaan gagal")
    assert "failed_checks" in details
    assert all(set(item) == {"id", "label", "passed", "detail"} for item in details["checks"])


def test_qc_result_passed_has_empty_error_and_summary() -> None:
    checks = [QCCheck(id="ok", label="Lulus", passed=True, detail="baik")]
    result = QCResult(passed=True, checks=checks)
    assert result.error_message == ""
    assert result.failed_checks == []
    details = result.to_details()
    assert details["summary"] == "1/1 pemeriksaan lulus"
    assert details["failed_checks"] == []


def test_qc_inputs_requires_valid_ass_and_subtitle_count(tmp_path: Path) -> None:
    inputs = _qc_inputs(tmp_path)
    media = inputs.media_settings
    ass = render_ass(
        inputs.cues,
        subtitle=media.subtitle,
        branding=media.branding,
        scenes=inputs.scenes,
        video_width=270,
        video_height=480,
    )
    ass_path = tmp_path / "subtitle.ass"
    ass_path.write_text(ass, encoding="utf-8")
    inputs = QCInputs(
        **{
            **inputs.__dict__,
            "ass_path": ass_path,
            "srt_text": "",
        }
    )
    result = run_quality_checks(inputs)
    subtitle_check = next(check for check in result.checks if check.id == "subtitles")
    assert subtitle_check.passed is False
    assert "SRT kosong" in subtitle_check.detail


def test_subtitle_check_uses_narration_end_not_full_timeline(tmp_path: Path) -> None:
    inputs = _qc_inputs(tmp_path)
    media = inputs.media_settings
    cue = SubtitleCue(start=0.0, end=1.0, lines=("Halo dunia",))
    scenes = [
        {
            "scene_order": 1,
            "start_seconds": 0.0,
            "duration_seconds": 10.0,
            "narration": "Halo dunia",
            "asset_id": "asset-1",
        }
    ]
    ass_path = tmp_path / "subtitle.ass"
    ass_path.write_text(
        render_ass(
            [cue],
            subtitle=media.subtitle,
            branding=media.branding,
            scenes=scenes,
            video_width=270,
            video_height=480,
        ),
        encoding="utf-8",
    )
    inputs = QCInputs(
        **{
            **inputs.__dict__,
            "ass_path": ass_path,
            "cues": [cue],
            "scenes": scenes,
            "timeline_duration_seconds": 10.0,
            "voiceover_metadata": {"narration_end_seconds": 1.0},
        }
    )
    result = run_quality_checks(inputs)
    subtitle_check = next(check for check in result.checks if check.id == "subtitles")
    assert subtitle_check.passed is True, subtitle_check.detail


def test_media_settings_defaults_are_hd_vertical() -> None:
    settings = MediaSettings()
    assert (settings.video.width, settings.video.height, settings.video.fps) == (
        1080,
        1920,
        30,
    )
    assert (settings.video.duration_min_seconds, settings.video.duration_max_seconds) == (
        45.0,
        90.0,
    )
    assert settings.video.audio_sample_rate_hz == 48000
    assert settings.subtitle.max_lines == 2
