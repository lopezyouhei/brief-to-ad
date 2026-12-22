import hashlib
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class Tone(StrEnum):
    PLAYFUL = "playful"
    PREMIUM = "premium"
    URGENT = "urgent"
    CALM = "calm"


class StepName(StrEnum):
    SCRIPT = "script"
    TTS = "tts"
    CLIPS = "clips"
    CAPTIONS = "captions"
    ASSEMBLE = "assemble"
    QA = "qa"
    PUBLISH = "publish"


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    REJECTED = "rejected"  # no variant got through QA
    DONE = "done"
    FAILED = "failed"


class JobSpec(BaseModel):
    """One brief --> one ad job"""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    id: str = Field(min_length=1, pattern=r"^[a-z0-9-]+$")
    product_name: str = Field(min_length=1)
    product_description: str = Field(min_length=10)
    audience: str
    key_message: str
    cta: str = Field(max_length=60)
    tone: Tone = Tone.PLAYFUL
    duration_s: int = Field(default=20, ge=6, le=60)
    aspect: Literal["9:16", "1:1", "16:9"] = "9:16"
    layout: Literal["sequential", "fullscreen", "overlay"] = "sequential"
    accent: str = Field(default="#F7C93E", pattern=r"^#[0-9a-fA-F]{6}$")
    reference_images: list[Path] = Field(default_factory=list)
    landing_url: HttpUrl | None = None
    hook_count: int = Field(default=3, ge=1, le=5)
    voice_id: str | None = None
    music: Path | None = None
    script: Path | None = None  # finished copy from the client; skips the LLM
    language: str = "en"

    def input_hash(self) -> str:
        """Stable hash so the runner can skip steps whose inputs are unchanged."""
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()[:16]


class Shot(BaseModel):
    """One spoken line and the picture that goes with it."""

    line: str = Field(description="What the voice says. One or two short sentences.")
    visual: str = Field(description="What we see, written as a prompt for a video model.")
    search: str = Field(description="Two to four stock footage keywords for the same picture.")
    shows_product: bool = Field(description="True if the product itself must be in frame.")


class Script(BaseModel):
    """One body and CTA, with several hooks that can each open the same ad."""

    hooks: list[Shot]
    body: list[Shot]
    cta: Shot
    caption: str
    hashtags: list[str]

    def shots(self) -> dict[str, Shot]:
        hooks = {f"hook-{i}": shot for i, shot in enumerate(self.hooks, 1)}
        return hooks | self.shared_shots()

    def shared_shots(self) -> dict[str, Shot]:
        return {f"body-{i}": shot for i, shot in enumerate(self.body, 1)} | {"cta": self.cta}

    def variants(self) -> dict[str, dict[str, Shot]]:
        """Variant name (its hook) -> the shots in playing order."""
        shots = self.shots()
        return {
            name: {name: shots[name]} | self.shared_shots()
            for name in shots
            if name.startswith("hook-")
        }


class Word(BaseModel):
    text: str
    start: float
    end: float


class SpokenLine(BaseModel):
    text: str
    audio: Path
    duration: float
    words: list[Word] | None = None  # None if the voice provider has no timestamps


class Voiceover(BaseModel):
    lines: dict[str, SpokenLine]


class Clip(BaseModel):
    path: Path
    source: str
    credit: str | None = None


class Footage(BaseModel):
    clips: dict[str, Clip]


class Beat(BaseModel):
    """A shot placed on the timeline of one variant."""

    shot_id: str
    start: float
    end: float
    voice_at: float


class Captions(BaseModel):
    timelines: dict[str, list[Beat]]
    files: dict[str, Path]


class Renders(BaseModel):
    videos: dict[str, Path]


class Check(BaseModel):
    name: str
    passed: bool
    value: float | str
    limit: str
    detail: str = ""


class VariantReport(BaseModel):
    checks: list[Check]

    @property
    def passed(self) -> bool:
        return all(check.passed for check in self.checks)


class QAReport(BaseModel):
    variants: dict[str, VariantReport]

    def passing(self) -> list[str]:
        return [name for name, report in self.variants.items() if report.passed]


class Published(BaseModel):
    urls: dict[str, str]
