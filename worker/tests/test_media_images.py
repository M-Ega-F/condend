from __future__ import annotations

import base64
import json

import pytest

from condend_worker.config import Settings
from condend_worker.media.images import (
    ImageGenerationError,
    PollinationsImageProvider,
    WorkersAIImageProvider,
    build_image_prompt,
    build_image_provider,
    deterministic_seed,
    generate_image_with_fallback,
)
from condend_worker.net import HttpResponse
from tests.media_helpers import StubImageProvider, json_response, png_bytes, small_media_settings


def test_deterministic_seed_is_stable_and_varies() -> None:
    first = deterministic_seed("job-1", 1)
    assert first == deterministic_seed("job-1", 1)
    assert first != deterministic_seed("job-1", 2)
    assert first != deterministic_seed("job-2", 1)
    assert 0 <= first <= 0x7FFFFFFF


def test_build_image_prompt_includes_style_and_guardrails() -> None:
    settings = small_media_settings()
    prompt, negative = build_image_prompt(
        {
            "visual_prompt": "Suasana   kantor berita",
            "negative_prompt": "orang nyata",
        },
        settings,
    )

    assert prompt.startswith("Suasana kantor berita.")
    assert "Consistent series style:" in prompt
    assert "9:16" in prompt
    assert "No text" in prompt and "watermark" in prompt and "logo" in prompt
    assert "orang nyata" in negative
    assert "watermark" in negative
    assert "Avoid: orang nyata" in prompt
    assert "  " not in prompt


def test_build_image_prompt_truncates_long_prompt() -> None:
    settings = small_media_settings()
    prompt, _ = build_image_prompt({"visual_prompt": "visual " * 500}, settings)
    assert len(prompt) <= 2000
    assert prompt.endswith("…")


def test_workers_ai_provider_posts_and_decodes_image() -> None:
    calls: list[dict[str, object]] = []
    encoded = base64.b64encode(png_bytes()).decode()

    def fake_http(method, url, **kwargs):  # type: ignore[no-untyped-def]
        calls.append({"method": method, "url": url, **kwargs})
        return json_response({"success": True, "result": {"image": encoded}})

    provider = WorkersAIImageProvider(
        account_id="acct",
        api_token="token",
        model="flux-1-schnell",
        steps=6,
        http=fake_http,
    )
    image = provider.generate(
        prompt="kantor",
        negative_prompt="teks",
        width=1080,
        height=1920,
        seed=42,
    )

    assert image.provider == "workers_ai"
    assert image.mime_type == "image/png"
    assert (image.width, image.height) == (180, 320)
    assert image.license_info["ai_generated"] is True
    assert "FLUX.1" in image.license_info["name"]
    assert len(calls) == 1
    call = calls[0]
    assert call["method"] == "POST"
    assert str(call["url"]).endswith("/accounts/acct/ai/run/@cf/black-forest-labs/flux-1-schnell")
    assert call["headers"] == {"Authorization": "Bearer token"}
    assert call["data"] == {"prompt": "kantor", "steps": 6}


def test_workers_ai_provider_requires_credentials() -> None:
    provider = WorkersAIImageProvider(account_id=None, api_token=None)
    with pytest.raises(ImageGenerationError, match="CF_ACCOUNT_ID"):
        provider.generate(prompt="x", negative_prompt="", width=10, height=10, seed=1)


def test_workers_ai_provider_errors_on_http_and_empty_payload() -> None:
    def http_500(*args, **kwargs):  # type: ignore[no-untyped-def]
        return HttpResponse(status=500, headers={}, body=b"boom")

    provider = WorkersAIImageProvider(account_id="a", api_token="t", http=http_500)
    with pytest.raises(ImageGenerationError, match="HTTP 500"):
        provider.generate(prompt="x", negative_prompt="", width=10, height=10, seed=1)

    def http_false(*args, **kwargs):  # type: ignore[no-untyped-def]
        return json_response({"success": False, "errors": ["no quota"]})

    provider = WorkersAIImageProvider(account_id="a", api_token="t", http=http_false)
    with pytest.raises(ImageGenerationError, match="menolak"):
        provider.generate(prompt="x", negative_prompt="", width=10, height=10, seed=1)

    def http_empty(*args, **kwargs):  # type: ignore[no-untyped-def]
        return HttpResponse(
            status=200,
            headers={},
            body=json.dumps({"success": True, "result": {}}).encode(),
        )

    provider = WorkersAIImageProvider(account_id="a", api_token="t", http=http_empty)
    with pytest.raises(ImageGenerationError, match="tidak mengembalikan gambar"):
        provider.generate(prompt="x", negative_prompt="", width=10, height=10, seed=1)


def test_pollinations_provider_builds_vertical_url_and_validates_bytes() -> None:
    calls: list[dict[str, object]] = []
    image_bytes = png_bytes()

    def fake_http(method, url, **kwargs):  # type: ignore[no-untyped-def]
        calls.append({"method": method, "url": url, **kwargs})
        return HttpResponse(status=200, headers={"content-type": "image/png"}, body=image_bytes)

    provider = PollinationsImageProvider(http=fake_http)
    image = provider.generate(
        prompt="kantor berita & meja",
        negative_prompt="teks, watermark",
        width=1080,
        height=1920,
        seed=7,
    )

    assert image.provider == "pollinations"
    assert image.data == image_bytes
    assert image.width == 180
    assert image.license_info["provider"] == "Pollinations"
    url = str(calls[0]["url"])
    assert url.startswith("https://image.pollinations.ai/prompt/kantor%20berita%20%26%20meja?")
    assert "width=1080&height=1920&model=flux&nologo=true&seed=7" in url
    assert "negative_prompt=teks%2C%20watermark" in url


def test_pollinations_rejects_non_image_body() -> None:
    def fake_http(*args, **kwargs):  # type: ignore[no-untyped-def]
        return HttpResponse(status=200, headers={}, body=b"<html>oops</html>")

    provider = PollinationsImageProvider(http=fake_http)
    with pytest.raises(ImageGenerationError, match="bukan gambar"):
        provider.generate(prompt="x", negative_prompt="", width=10, height=10, seed=1)


def test_fallback_provider_retries_then_uses_second_provider() -> None:
    primary = StubImageProvider(name="workers_ai", fail_times=5, fail_message="down")
    fallback = StubImageProvider(name="pollinations")
    sleeps: list[float] = []

    image, errors = generate_image_with_fallback(
        [primary, fallback],
        prompt="p",
        negative_prompt="n",
        width=1080,
        height=1920,
        seed=10,
        attempts_per_provider=2,
        sleep=sleeps.append,
    )

    assert image.provider == "pollinations"
    assert len(primary.calls) == 2
    assert [call["seed"] for call in primary.calls] == [10, 11]
    assert len(fallback.calls) == 1
    assert len(errors) == 2
    assert "workers_ai attempt 1" in errors[0]
    assert sleeps == [0.5]


def test_fallback_waits_for_retry_hint_before_next_attempt() -> None:
    provider = StubImageProvider(
        name="pollinations",
        fail_times=1,
        fail_message="Pollinations HTTP 402: Free limit reached. Retry after 38s",
    )
    sleeps: list[float] = []

    image, errors = generate_image_with_fallback(
        [provider],
        prompt="p",
        negative_prompt="n",
        width=1080,
        height=1920,
        seed=1,
        attempts_per_provider=2,
        sleep=sleeps.append,
    )

    assert image.provider == "pollinations"
    assert len(errors) == 1
    assert sleeps == [39.0]


def test_fallback_provider_raises_after_all_attempts_fail() -> None:
    primary = StubImageProvider(name="workers_ai", fail_times=10, fail_message="down")
    fallback = StubImageProvider(name="pollinations", fail_times=10, fail_message="timeout")

    with pytest.raises(ImageGenerationError, match="timeout"):
        generate_image_with_fallback(
            [primary, fallback],
            prompt="p",
            negative_prompt="n",
            width=1080,
            height=1920,
            seed=1,
            sleep=lambda _: None,
        )
    assert len(primary.calls) == 2
    assert len(fallback.calls) == 2


def test_build_image_provider_selection() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    media = small_media_settings()

    assert build_image_provider("none", settings, media) is None
    assert isinstance(build_image_provider("workers_ai", settings, media), WorkersAIImageProvider)
    assert isinstance(
        build_image_provider("pollinations", settings, media), PollinationsImageProvider
    )
    with pytest.raises(ImageGenerationError, match="tidak dikenal"):
        build_image_provider("midjourney", settings, media)
