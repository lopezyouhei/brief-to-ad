import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel


def file_digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fingerprint(value: Any) -> str:
    """Hash a value, counting a Path as the content of its file and not as its name."""
    return hashlib.sha256(json.dumps(_plain(value), sort_keys=True).encode()).hexdigest()


def _plain(value: Any) -> Any:
    match value:
        case BaseModel():
            return _plain(value.model_dump())
        case dict():
            return {str(k): _plain(v) for k, v in value.items()}
        case list() | tuple():
            return [_plain(v) for v in value]
        case Path() if value.is_dir():
            return {file.name: file_digest(file) for file in value.iterdir() if file.is_file()}
        case Path():
            return file_digest(value)
        case str() | int() | float() | None:
            return value
        case _:
            return str(value)
