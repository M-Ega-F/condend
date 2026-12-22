from pathlib import Path

import pytest

from condend_worker.ai.prompts import render_prompt
from condend_worker.media.music import MusicError, fetch_track


def test_article_cannot_expand_template_placeholders() -> None:
    assert render_prompt(
        "Title: {{title}}\nArticle: {{article}}", title="{{article}}", article="source"
    ) == "Title: {{article}}\nArticle: source"


def test_music_rejects_unapproved_local_files(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    outside = tmp_path / "outside.wav"
    outside.write_bytes(b"RIFF0000WAVE")
    with pytest.raises(MusicError):
        fetch_track({"url": str(outside)}, tmp_path / "out", local_root=str(allowed))
    with pytest.raises(MusicError):
        fetch_track({"url": str(outside)}, tmp_path / "out")
