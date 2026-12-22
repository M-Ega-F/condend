from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel


class ContentValidationError(Exception):
    """Raised when a structurally valid Gemini answer breaks content rules."""


class AnalysisResult(BaseModel):
    """FR-06/FR-07 structured output."""

    topic: str
    summary: str
    main_facts: list[str]
    entities: list[str]
    dates_numbers: list[str]
    story_angle: str
    quality_score: float
    eligibility_score: float
    eligibility: Literal["eligible", "rejected"]
    rejection_reason: str
    estimated_duration_seconds: int


class ScriptResult(BaseModel):
    """FR-08 structured output."""

    hook: str
    context: str
    main_story: str
    supporting_facts: list[str]
    closing: str
    full_text: str
    estimated_duration_seconds: int


class SceneResult(BaseModel):
    """One storyboard scene (FR-09)."""

    scene_order: int
    duration_seconds: float
    narration: str
    subtitle_text: str
    visual_type: Literal["ai_image", "motion_graphic", "manual_clip"]
    visual_prompt: str
    negative_prompt: str
    motion_preset: Literal["zoom_in", "zoom_out", "pan_left", "pan_right", "ken_burns", "parallax"]
    transition: str
    asset_requirements: str


class StoryboardResult(BaseModel):
    scenes: list[SceneResult]


def _non_empty(value: str) -> bool:
    return bool(value and value.strip())


def validate_analysis(result: AnalysisResult) -> None:
    if not 0 <= result.quality_score <= 100:
        raise ContentValidationError("quality_score must be between 0 and 100")
    if not 0 <= result.eligibility_score <= 100:
        raise ContentValidationError("eligibility_score must be between 0 and 100")
    if not 45 <= result.estimated_duration_seconds <= 90:
        raise ContentValidationError("estimated_duration_seconds must be within 45-90")
    if not _non_empty(result.topic) or not _non_empty(result.summary):
        raise ContentValidationError("topic and summary are required")
    if not result.main_facts:
        raise ContentValidationError("main_facts must not be empty")
    if result.eligibility == "rejected" and not _non_empty(result.rejection_reason):
        raise ContentValidationError("rejection_reason is required when rejected")


def _without_title_periods(text: str) -> str:
    return re.sub(r"\b(Dr|dr|Prof|Ir|H|Sdr|Bpk|Ibu|No|Rp|PT|CV|Tbk)\.", r"\1", text)


def validate_script(
    result: ScriptResult, *, one_sentence_per_scene: bool = False, scene_limit: int = 12,
    scene_min: int = 3,
) -> None:
    for name in ("hook", "context", "main_story", "closing", "full_text"):
        if not _non_empty(getattr(result, name)):
            raise ContentValidationError(f"{name} must not be empty")
    if not result.supporting_facts:
        raise ContentValidationError("supporting_facts must not be empty")
    if not 45 <= result.estimated_duration_seconds <= 90:
        raise ContentValidationError("estimated_duration_seconds must be within 45-90")
    words = len(result.full_text.split())
    if not 60 <= words <= 260:
        raise ContentValidationError(f"full_text word count out of range: {words}")
    if one_sentence_per_scene:
        normalized = _without_title_periods(result.full_text.strip())
        sentences = re.split(r"(?<=[.!?])\s+", normalized)
        if (
            not normalized.endswith((".", "!", "?"))
            or not scene_min <= len(sentences) <= scene_limit
        ):
            raise ContentValidationError(
                f"full_text must contain {scene_min}-{scene_limit} sentences"
            )


def validate_storyboard(
    result: StoryboardResult,
    *,
    production_mode: str,
    one_sentence_per_scene: bool = False,
    script_text: str | None = None,
    scene_limit: int = 12,
    scene_min: int = 3,
) -> None:
    scenes = result.scenes
    maximum = scene_limit if one_sentence_per_scene and production_mode == "auto" else 6
    minimum = scene_min if one_sentence_per_scene and production_mode == "auto" else 3
    if not minimum <= len(scenes) <= maximum:
        raise ContentValidationError(f"storyboard must have {minimum}-{maximum} scenes")
    total = sum(scene.duration_seconds for scene in scenes)
    if not 45 <= total <= 90:
        raise ContentValidationError(f"total scene duration out of range: {total}")
    allowed = (
        {"ai_image", "motion_graphic"}
        if production_mode == "auto"
        else {"manual_clip", "motion_graphic"}
    )
    if one_sentence_per_scene and production_mode == "auto":
        allowed = {"ai_image"}
        if script_text is not None:
            spoken = " ".join(" ".join(scene.narration.split()) for scene in scenes)
            if spoken != " ".join(script_text.split()):
                raise ContentValidationError("scene narration must reproduce the complete script")
    for position, scene in enumerate(scenes, start=1):
        if one_sentence_per_scene and production_mode == "auto":
            # Ignore common Indonesian titles and decimal punctuation.
            narration = _without_title_periods(scene.narration)
            if re.search(r"[.!?]+\s+\S", narration.strip()):
                raise ContentValidationError(f"scene {position}: narration must be one sentence")
        if scene.scene_order != position:
            raise ContentValidationError("scene_order must be sequential starting at 1")
        if scene.duration_seconds <= 0:
            raise ContentValidationError("scene duration must be positive")
        for name in ("narration", "subtitle_text", "visual_prompt", "negative_prompt"):
            if not _non_empty(getattr(scene, name)):
                raise ContentValidationError(f"scene {position}: {name} must not be empty")
        if scene.visual_type not in allowed:
            raise ContentValidationError(
                f"scene {position}: visual_type {scene.visual_type} "
                f"not allowed for {production_mode}"
            )
