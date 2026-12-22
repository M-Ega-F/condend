from __future__ import annotations

import re
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
DEFAULT_PROMPT_VERSION = "v1"

_VERSION_PATTERN = re.compile(r"^v\d+$")
_STAGE_PATTERN = re.compile(r"^[a-z_]+$")


class PromptError(Exception):
    """Raised when a prompt version or stage cannot be loaded."""


def load_prompt(version: str, stage: str) -> str:
    if not _VERSION_PATTERN.match(version):
        raise PromptError(f"invalid prompt version: {version!r}")
    if not _STAGE_PATTERN.match(stage):
        raise PromptError(f"invalid prompt stage: {stage!r}")
    path = PROMPTS_DIR / version / f"{stage}.md"
    if not path.is_file():
        raise PromptError(f"prompt not found: {path}")
    return path.read_text(encoding="utf-8")


def render_prompt(template: str, **values: str) -> str:
    # Substitute only placeholders in the template, never inside article data.
    return re.sub(
        r"\{\{([a-z_]+)\}\}",
        lambda match: values.get(match.group(1), match.group(0)),
        template,
    )
