import pytest

from condend_worker.ai.schemas import ContentValidationError, validate_storyboard
from tests.fakes import default_storyboard


def test_sentence_storyboard_requires_complete_script_and_one_sentence_per_image() -> None:
    storyboard = default_storyboard()
    script = " ".join(scene.narration for scene in storyboard.scenes)
    validate_storyboard(
        storyboard, production_mode="auto", one_sentence_per_scene=True, script_text=script
    )
    with pytest.raises(ContentValidationError, match="complete script"):
        validate_storyboard(
            storyboard,
            production_mode="auto",
            one_sentence_per_scene=True,
            script_text="Different.",
        )
    storyboard.scenes[0].narration = "Kalimat pertama. Kalimat kedua."
    with pytest.raises(ContentValidationError, match="one sentence"):
        validate_storyboard(storyboard, production_mode="auto", one_sentence_per_scene=True)
