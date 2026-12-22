"""The pipeline. Each step is a function from the context to one pydantic model."""

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel

from brief_to_ad.models import StepName
from brief_to_ad.steps.assemble import assemble
from brief_to_ad.steps.captions import make_captions
from brief_to_ad.steps.clips import find_clips
from brief_to_ad.steps.context import Context
from brief_to_ad.steps.qa import check_quality
from brief_to_ad.steps.script import make_script
from brief_to_ad.steps.tts import record_voice


@dataclass(frozen=True)
class Step:
    """`needs`, `spec`, `files` and `settings` name everything the step reads.

    They make up its fingerprint, so a field missing here means stale output later. Bump `version`
    when the code of a step changes what it produces.
    """

    name: StepName
    run: Callable[[Context], BaseModel]
    needs: tuple[StepName, ...] = ()
    spec: tuple[str, ...] = ()
    files: tuple[str, ...] = ()  # brief fields that hold paths in the asset root
    settings: tuple[str, ...] = ()
    version: int = 1


SCRIPT, TTS, CLIPS, CAPTIONS, ASSEMBLE, QA, _ = StepName

STEPS = [
    Step(
        SCRIPT,
        make_script,
        spec=(
            *("product_name", "product_description", "audience", "key_message", "cta"),
            *("tone", "duration_s", "hook_count", "language", "layout"),
        ),
        settings=("claude_model",),
        files=("script",),
    ),
    Step(TTS, record_voice, needs=(SCRIPT,), spec=("voice_id", "language"), settings=("voice",)),
    Step(
        CLIPS,
        find_clips,
        needs=(SCRIPT, TTS),
        spec=("aspect", "layout"),
        settings=("product_footage", "broll_footage", "footage_dir", "fal_resolution"),
        files=("reference_images",),
    ),
    Step(CAPTIONS, make_captions, needs=(SCRIPT, TTS), spec=("aspect", "accent", "cta")),
    Step(
        ASSEMBLE,
        assemble,
        needs=(TTS, CLIPS, CAPTIONS),
        spec=("aspect", "layout"),
        settings=("qa.lufs", "qa.true_peak_db"),
        files=("music", "reference_images"),
    ),
    Step(
        QA,
        check_quality,
        needs=(SCRIPT, CAPTIONS, ASSEMBLE),
        spec=("product_name", "duration_s", "aspect", "layout", "language"),
        settings=("qa",),
        files=("reference_images",),
        version=2,
    ),
]
