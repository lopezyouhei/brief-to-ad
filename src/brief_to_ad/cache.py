import os
import uuid
from collections.abc import Callable
from pathlib import Path

from brief_to_ad.hashing import fingerprint


class AssetCache:
    """Voice lines and clips, stored under a hash of what they were made from.

    Shared between jobs, so rewriting one hook doesn't pay for the other shots again.
    """

    def __init__(self, folder: Path):
        self.folder = folder

    def path(self, suffix: str, **made_from) -> Path:
        return self.folder / f"{fingerprint(made_from)[:24]}{suffix}"

    def get_or_make(self, path: Path, make: Callable[[Path], None]) -> Path:
        if not path.exists():
            self.folder.mkdir(parents=True, exist_ok=True)
            # Written under another name first, so a crash can't leave half a file in the cache.
            part = path.with_name(f"{uuid.uuid4().hex}{path.suffix}")
            try:
                make(part)
                os.replace(part, path)
            finally:
                part.unlink(missing_ok=True)
        return path
