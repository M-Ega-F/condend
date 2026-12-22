from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageStat

from condend_worker.config import Settings
from condend_worker.media.config import MediaSettings
from condend_worker.media.motion_graphics import (
    HEIGHT,
    WIDTH,
    classify_template,
    extract_stat,
    render_motion_graphic,
)
from condend_worker.media.music import (
    MusicError,
    configured_tracks,
    fetch_track,
    generate_fallback_bed,
    prepare_music,
    select_track,
)
from condend_worker.media.probe import probe_media
from condend_worker.net import HttpResponse
from tests.media_helpers import (
    make_wav_bytes,
    requires_ffmpeg,
    small_media_settings,
)


def make_settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


def test_extract_stat_and_template_classification() -> None:
    assert extract_stat("Inflasi turun menjadi 2,8% tahun ini") == "2,8%"
    assert extract_stat("Anggaran Rp 5,2 miliar disetujui") in {"5,2 miliar", "Rp 5,2 miliar"}
    assert extract_stat("Tidak ada angka di sini") is None

    assert classify_template({"subtitle_text": "Nilai ekspor naik 12%"}, 1, 3) == "stat_card"
    assert (
        classify_template({"subtitle_text": "Pejabat menyampaikan keterangan hari ini"}, 2, 3)
        == "scene_title"
    )
    assert classify_template({"subtitle_text": "Kutipan pejabat hari ini"}, 2, 3) == "quote"
    assert classify_template({"subtitle_text": 'Dia berkata "kita siap"'}, 1, 3) == "quote"
    assert classify_template({"subtitle_text": "Penutup berita"}, 3, 3) == "quote"


@pytest.mark.parametrize(
    ("scene", "position", "total", "expected_template"),
    [
        (
            {
                "subtitle_text": "Pemerintah memperpanjang pendaftaran CPNS 2026.",
                "narration": "Pemerintah memperpanjang pendaftaran CPNS.",
            },
            1,
            3,
            "stat_card",
        ),
        (
            {
                "subtitle_text": "Jumlah pelamar mencapai 3,4 juta orang.",
                "narration": "Jumlah pelamar mencapai 3,4 juta orang.",
            },
            2,
            3,
            "stat_card",
        ),
        (
            {
                "subtitle_text": "Pelamar membaca pengumuman resmi instansi.",
                "narration": "Pelamar membaca pengumuman resmi instansi.",
            },
            3,
            3,
            "quote",
        ),
        (
            {
                "subtitle_text": "Seleksi administrasi berjalan sesuai jadwal.",
                "narration": "Seleksi administrasi berjalan sesuai jadwal.",
            },
            1,
            3,
            "scene_title",
        ),
    ],
)
def test_render_motion_graphic_templates_produce_vertical_bright_cards(
    scene: dict[str, str], position: int, total: int, expected_template: str
) -> None:
    graphic = render_motion_graphic(scene, position=position, total=total, brand_name="Condend")

    assert graphic.template == expected_template
    assert graphic.mime_type == "image/png"
    assert (graphic.width, graphic.height) == (WIDTH, HEIGHT) == (1080, 1920)
    assert graphic.license_info["provider"] == "internal"
    with Image.open(io.BytesIO(graphic.data)) as image:
        assert image.size == (1080, 1920)
        top_band = image.convert("L").crop((0, 0, 1080, 200))
        mean_brightness = ImageStat.Stat(top_band).mean[0]
    # Background top is lifted so blackdetect does not flag template scenes.
    assert mean_brightness > 35


def test_configured_tracks_merges_settings_and_env_with_defaults() -> None:
    settings = make_settings(music_track_urls=["https://cdn.example.com/a.mp3?token=1"])
    media = small_media_settings()
    media_with_tracks = MediaSettings.from_row(
        {
            **{
                "music": {
                    "tracks": [
                        {
                            "url": "https://cdn.example.com/b.mp3",
                            "title": "B",
                            "artist": "Artis",
                        }
                    ]
                }
            }
        }
    )
    tracks = configured_tracks(settings, media_with_tracks)
    assert [track["url"] for track in tracks] == [
        "https://cdn.example.com/b.mp3",
        "https://cdn.example.com/a.mp3?token=1",
    ]
    assert all(track["source"] == "Pixabay Music" for track in tracks)
    assert all(track["license"] == "Pixabay Content License" for track in tracks)
    assert tracks[1]["title"] == "a.mp3"
    assert configured_tracks(make_settings(), media) == []


def test_select_track_is_deterministic_and_handles_empty() -> None:
    tracks = [{"url": "a"}, {"url": "b"}, {"url": "c"}]
    first = select_track("job-123", tracks)
    assert first == select_track("job-123", tracks)
    assert first in tracks
    assert select_track("job-123", []) is None


def test_fetch_track_downloads_http_audio_and_sniffs_mime(tmp_path: Path) -> None:
    calls: list[dict[str, object]] = []
    mp3_bytes = b"ID3" + b"\x00" * 32

    def fake_http(method, url, **kwargs):  # type: ignore[no-untyped-def]
        calls.append({"method": method, "url": url, **kwargs})
        return HttpResponse(
            status=200,
            headers={"content-type": "audio/mpeg"},
            body=mp3_bytes,
        )

    track = {
        "url": "https://cdn.example.com/track",
        "title": "Warm News Bed",
        "artist": "Pixabay Artist",
        "source": "Pixabay Music",
    }
    result = fetch_track(track, tmp_path / "music", http=fake_http)

    assert result.path == tmp_path / "music.mp3"
    assert result.path.read_bytes() == mp3_bytes
    assert result.mime_type == "audio/mpeg"
    assert result.provider == "pixabay"
    assert result.title == "Warm News Bed"
    assert result.license_info["royalty_free"] is True
    assert result.license_info["artist"] == "Pixabay Artist"
    assert calls[0]["url"] == "https://cdn.example.com/track"


def test_fetch_track_supports_local_path_and_rejects_html(tmp_path: Path) -> None:
    wav_path = tmp_path / "local.wav"
    wav_path.write_bytes(make_wav_bytes(0.2))
    result = fetch_track(
        {"url": str(wav_path), "title": "Local"}, tmp_path / "copy", local_root=str(tmp_path)
    )
    assert result.path.suffix == ".wav"
    assert result.mime_type == "audio/wav"

    def html_http(*args, **kwargs):  # type: ignore[no-untyped-def]
        return HttpResponse(status=200, headers={"content-type": "text/html"}, body=b"<html>x")

    with pytest.raises(MusicError, match="HTML"):
        fetch_track({"url": "https://x.invalid/a"}, tmp_path / "x", http=html_http)

    def status_404(*args, **kwargs):  # type: ignore[no-untyped-def]
        return HttpResponse(status=404, headers={}, body=b"nope")

    with pytest.raises(MusicError, match="HTTP 404"):
        fetch_track({"url": "https://x.invalid/a"}, tmp_path / "x", http=status_404)

    with pytest.raises(MusicError, match="tidak memiliki URL"):
        fetch_track({}, tmp_path / "x")


@requires_ffmpeg
def test_prepare_music_falls_back_to_generated_bed_when_track_fails(tmp_path: Path) -> None:
    settings = make_settings()
    media = small_media_settings(
        music={
            "provider": "pixabay",
            "tracks": [{"url": "https://cdn.example.com/missing.mp3"}],
            "fallback": "generated",
            "volume_db": -22,
        }
    )

    def failing_http(*args, **kwargs):  # type: ignore[no-untyped-def]
        return HttpResponse(status=503, headers={}, body=b"down")

    result = prepare_music(
        "job-1",
        media,
        settings,
        duration_seconds=4.0,
        workdir=tmp_path,
        http=failing_http,
    )

    assert result.provider == "generated"
    assert result.path.is_file() and result.path.stat().st_size > 0
    assert result.license_info["provider"] == "internal"
    assert "fallback_reason" in result.license_info
    assert "HTTP 503" in result.license_info["fallback_reason"]


@requires_ffmpeg
def test_prepare_music_fallback_none_raises(tmp_path: Path) -> None:
    media = small_media_settings(
        music={
            "tracks": [{"url": "https://cdn.example.com/missing.mp3"}],
            "fallback": "none",
        }
    )

    def failing_http(*args, **kwargs):  # type: ignore[no-untyped-def]
        return HttpResponse(status=500, headers={}, body=b"down")

    with pytest.raises(MusicError, match="HTTP 500"):
        prepare_music(
            "job-1",
            media,
            make_settings(),
            duration_seconds=4.0,
            workdir=tmp_path,
            http=failing_http,
        )


@requires_ffmpeg
def test_generate_fallback_bed_produces_audio(tmp_path: Path) -> None:
    result = generate_fallback_bed(tmp_path / "bed", 4.0, timeout=60)
    assert result.provider == "generated"
    assert result.mime_type == "audio/mpeg"
    assert result.path.suffix == ".mp3"
    assert result.path.stat().st_size > 1000
    probe = probe_media(result.path)
    assert probe["has_audio"] is True
    assert float(probe["duration_seconds"]) >= 4.0
    assert result.license_info["royalty_free"] is True
