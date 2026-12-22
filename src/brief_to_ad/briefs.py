import csv
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from brief_to_ad.models import JobSpec


def load_brief(path: Path) -> JobSpec:
    return JobSpec.model_validate_json(path.read_text(encoding="utf-8"))


def load_sheet(path: Path) -> list[JobSpec]:
    """Read a CSV export of the brief sheet: one row per job, column names as in JobSpec."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [from_row(row) for row in csv.DictReader(f)]


def from_row(row: dict[str, Any]) -> JobSpec:
    """An empty cell means "use the default". Columns that aren't brief fields are ignored."""
    fields: dict[str, Any] = {
        name: str(value).strip()
        for name, value in row.items()
        if name in JobSpec.model_fields and value is not None and str(value).strip()
    }
    if "reference_images" in fields:
        fields["reference_images"] = [p.strip() for p in fields["reference_images"].split(",")]
    return JobSpec.model_validate(fields)


def explain(error: ValidationError) -> list[str]:
    return [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()]
