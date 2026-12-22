import pytest

from brief_to_ad.budget import Budget
from brief_to_ad.config import Settings
from brief_to_ad.db import Database
from brief_to_ad.models import JobSpec, Script, Shot


@pytest.fixture
def settings(tmp_path):
    return Settings(_env_file=None, runs_dir=tmp_path / "runs", asset_root=tmp_path)


@pytest.fixture
def db(settings):
    return Database(settings.runs_dir / "jobs.db")


@pytest.fixture
def budget(db):
    return Budget(db, "job", per_job=1.0, per_month=10.0)


@pytest.fixture
def spec():
    return JobSpec(
        id="job",
        product_name="Saltline",
        product_description="Electrolyte sachets",
        audience="Runners",
        key_message="Water is only half of it",
        cta="Try it",
        duration_s=10,
        hook_count=2,
    )


def shot(line="Five words are spoken here.", product=False):
    return Shot(line=line, visual=f"picture of {line}", search="water", shows_product=product)


@pytest.fixture
def script():
    return Script(
        hooks=[shot("Is water really enough for you?"), shot("Your sweat is salty, you know.")],
        body=[shot("Saltline puts the salt back in every glass.", product=True)],
        cta=shot("Try Saltline today.", product=True),
        caption="Salt, sorted.",
        hashtags=["running", "#trail run"],
    )
