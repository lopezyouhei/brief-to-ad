from pathlib import Path
from typing import Literal

from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

FootageName = Literal["local", "pixabay", "fal"]


class Limits(BaseModel):
    """What QA lets through. The README says where the less obvious numbers come from."""

    lufs: float = -14.0
    lufs_tolerance: float = 1.0
    true_peak_db: float = -1.0
    black_s: float = 0.2
    frozen_s: float = 1.5
    word_error_rate: float = 0.10
    product_similarity: float = 0.63
    colour_share: float = 0.01
    duplicate_bits: int = 10
    duration_tolerance: float = 0.25


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_nested_delimiter="__", env_ignore_empty=True, extra="ignore"
    )

    runs_dir: Path = Path("runs")
    models_dir: Path = Path.home() / ".cache" / "brief-to-ad"
    asset_root: Path = Path(".")

    voice: Literal["kokoro", "elevenlabs"] = "kokoro"
    product_footage: FootageName = "local"
    broll_footage: FootageName = "local"
    publisher: Literal["folder", "youtube"] = "folder"

    footage_dir: Path = Path("examples/saltline/footage")
    claude_model: str = "claude-opus-5-6"
    fal_resolution: Literal["480p", "720p", "1080p"] = "480p"
    youtube_token: Path = Path("youtube-token.json")

    anthropic_api_key: str | None = None
    elevenlabs_api_key: str | None = None
    fal_key: str | None = None
    pixabay_api_key: str | None = None
    api_token: str | None = None

    job_budget_usd: float = 2.0
    monthly_budget_usd: float = 40.0

    qa: Limits = Limits()

    def asset(self, path: Path) -> Path:
        """Resolve a path from a brief. Briefs can come from a spreadsheet, so stay in the root."""
        root = self.asset_root.resolve()
        full = (root / path).resolve()
        if not full.is_relative_to(root):
            raise ValueError(f"{path} is outside {root}")
        if not full.is_file():
            raise FileNotFoundError(f"{path} not found in {root}")
        return full
