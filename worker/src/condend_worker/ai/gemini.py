from __future__ import annotations

from typing import Protocol

from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError

from condend_worker.ai.schemas import ContentValidationError
from condend_worker.config import Settings


class GeminiError(Exception):
    """Raised when Gemini cannot produce a usable answer."""


class ContentGenerationError(Exception):
    """Raised after the single allowed regeneration also fails (FR-06)."""


class StructuredGenerator(Protocol):
    def generate(self, *, system: str, prompt: str, schema: type[BaseModel]) -> BaseModel: ...


class GeminiClient:
    def __init__(self, *, api_key: str, model: str) -> None:
        self._client = genai.Client(api_key=api_key)
        self._model = model

    def generate(self, *, system: str, prompt: str, schema: type[BaseModel]) -> BaseModel:
        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_schema=schema,
            temperature=0.4,
        )
        try:
            response = self._client.models.generate_content(
                model=self._model, contents=prompt, config=config
            )
        except Exception as exc:
            raise GeminiError(f"Gemini request failed: {exc}") from exc

        parsed = getattr(response, "parsed", None)
        if parsed is not None:
            return parsed if isinstance(parsed, schema) else schema.model_validate(parsed)
        text = getattr(response, "text", None)
        if not text:
            raise GeminiError("Gemini returned an empty response")
        try:
            return schema.model_validate_json(text)
        except ValidationError as exc:
            raise GeminiError(f"Gemini returned invalid JSON: {exc}") from exc


def build_generator(settings: Settings, model: str) -> StructuredGenerator:
    if not settings.gemini_api_key:
        raise GeminiError("GEMINI_API_KEY is not configured")
    return GeminiClient(api_key=settings.gemini_api_key, model=model)


def generate_structured(
    generator: StructuredGenerator,
    *,
    system: str,
    prompt: str,
    schema: type[BaseModel],
    validator=None,  # type: ignore[no-untyped-def]
) -> BaseModel:
    """One attempt plus one corrective regeneration (FR-06)."""
    try:
        result = generator.generate(system=system, prompt=prompt, schema=schema)
        if validator is not None:
            validator(result)
        return result
    except (GeminiError, ValidationError, ContentValidationError) as first_error:
        correction = (
            f"{prompt}\n\n---\nThe previous answer was rejected: {first_error}. "
            "Return the corrected JSON only, fully matching the schema and content rules."
        )
        try:
            result = generator.generate(system=system, prompt=correction, schema=schema)
            if validator is not None:
                validator(result)
            return result
        except (GeminiError, ValidationError, ContentValidationError) as second_error:
            raise ContentGenerationError(str(second_error)) from second_error
