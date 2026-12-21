from __future__ import annotations

import logging
import shutil
import subprocess

from condend_worker.config import Settings

logger = logging.getLogger(__name__)


def _tool_version(binary: str) -> str | None:
    if shutil.which(binary) is None:
        return None
    try:
        result = subprocess.run(
            [binary, "-version"], capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    first_line = result.stdout.splitlines()[0] if result.stdout else ""
    return first_line or None


def run(settings: Settings) -> int:
    # Phase 4 replaces this skeleton with the ffmpeg composition pipeline.
    ffmpeg = _tool_version("ffmpeg")
    ffprobe = _tool_version("ffprobe")
    logger.info(
        "render job skeleton executed; composition arrives in Phase 4",
        extra={
            "stage": "render_skeleton",
            "environment": settings.environment,
            "ffmpeg_available": ffmpeg is not None,
            "ffprobe_available": ffprobe is not None,
            "ffmpeg_version": ffmpeg,
            "ffprobe_version": ffprobe,
        },
    )
    return 0
