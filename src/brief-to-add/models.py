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
    reference_images: list[Path] = Field(default_factory=list)
    landing_url: HttpUrl | None = None
    hook_count: int = Field(default=3, ge=1, le=5)
    voice_id: str | None = None
    music: Path | None = None
    language: str = "en"

    def input_hash(self) -> str:
        """Stable hash so the runner can skip steps whose inputs are unchanged."""
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()[:16]
