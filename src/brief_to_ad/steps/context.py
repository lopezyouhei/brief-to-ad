from dataclasses import dataclass, field
from pathlib import Path

from brief_to_ad.budget import Budget
from brief_to_ad.cache import AssetCache
from brief_to_ad.config import Settings
from brief_to_ad.db import Database
from brief_to_ad.models import (
    Captions,
    Footage,
    JobSpec,
    QAReport,
    Renders,
    Script,
    StepName,
    Voiceover,
)

OUTPUTS = {
    StepName.SCRIPT: Script,
    StepName.TTS: Voiceover,
    StepName.CLIPS: Footage,
    StepName.CAPTIONS: Captions,
    StepName.ASSEMBLE: Renders,
    StepName.QA: QAReport,
}


@dataclass
class Context:
    spec: JobSpec
    settings: Settings
    db: Database
    budget: Budget
    outputs: dict = field(default_factory=dict)

    @property
    def folder(self) -> Path:
        path = self.settings.runs_dir / self.spec.id
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def cache(self) -> AssetCache:
        return AssetCache(self.settings.runs_dir / "cache")

    @property
    def script(self) -> Script:
        return self.outputs[StepName.SCRIPT]

    @property
    def voiceover(self) -> Voiceover:
        return self.outputs[StepName.TTS]

    @property
    def footage(self) -> Footage:
        return self.outputs[StepName.CLIPS]

    @property
    def captions(self) -> Captions:
        return self.outputs[StepName.CAPTIONS]

    @property
    def renders(self) -> Renders:
        return self.outputs[StepName.ASSEMBLE]

    @property
    def report(self) -> QAReport:
        return self.outputs[StepName.QA]

    @property
    def references(self) -> list[Path]:
        return [self.settings.asset(path) for path in self.spec.reference_images]
