import json
import math
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import httpx

from brief_to_ad.budget import Budget
from brief_to_ad.cache import AssetCache
from brief_to_ad.config import Settings
from brief_to_ad.db import Database
from brief_to_ad.models import Clip, Shot


class NoFootage(RuntimeError):
    pass


@dataclass(frozen=True)
class ClipRequest:
    shot: Shot
    seconds: float
    aspect: str
    reference: Path | None
    used: frozenset[str]  # sources already in this ad, so shots don't repeat


class FootageSource(Protocol):
    def fetch(self, request: ClipRequest) -> Clip: ...


def get_source(name: str, settings: Settings, db: Database, budget: Budget) -> FootageSource:
    cache = AssetCache(settings.runs_dir / "cache")
    if name == "pixabay":
        return Pixabay(settings, cache)
    if name == "fal":
        return Generated(FalVideo(settings), cache, db, budget)
    return LocalLibrary(settings.footage_dir)


def words_in(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+", text.lower()))


class LocalLibrary:
    """A folder of clips with a library.json that says what is in each of them."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.entries = json.loads((folder / "library.json").read_text(encoding="utf-8"))

    def fetch(self, request: ClipRequest) -> Clip:
        wanted = words_in(f"{request.shot.search} {request.shot.visual}")
        unused = [
            entry
            for entry in self.entries
            if entry["file"] not in request.used
            and entry["shows_product"] == request.shot.shows_product
        ]
        if not unused:
            kind = "product" if request.shot.shows_product else "b-roll"
            raise NoFootage(f"{self.folder} has no unused {kind} clip left for this ad")
        best = max(unused, key=lambda entry: len(wanted & words_in(entry["tags"])))
        return Clip(path=self.folder / best["file"], source=best["file"], credit=best.get("credit"))


class Pixabay:
    """Free stock clips. Their terms ask for searches to be cached for a day."""

    def __init__(self, settings: Settings, cache: AssetCache, transport=None):
        if not settings.pixabay_api_key:
            raise RuntimeError("Set PIXABAY_API_KEY to use Pixabay footage")
        self.key = settings.pixabay_api_key
        self.cache = cache
        self.http = httpx.Client(timeout=60, follow_redirects=True, transport=transport)

    def fetch(self, request: ClipRequest) -> Clip:
        hits = [
            hit
            for hit in self.search(request.shot.search)
            if f"pixabay-{hit['id']}" not in request.used and hit["duration"] >= request.seconds
        ]
        if not hits:
            raise NoFootage(f"Pixabay has no unused clip for {request.shot.search!r}")
        # Most stock is landscape. Prefer clips that lose the least when cropped to the ad's shape.
        width, height = map(int, request.aspect.split(":"))
        target = math.log(width / height)
        hit = min(hits, key=lambda h: abs(math.log(_ratio(h)) - target))
        rendition = hit["videos"]["medium"]
        path = self.cache.path(".mp4", pixabay=hit["id"], rendition="medium")
        self.cache.get_or_make(path, lambda out: download(self.http, rendition["url"], out))
        return Clip(
            path=path,
            source=f"pixabay-{hit['id']}",
            credit=f"{hit['user']} on Pixabay, {hit['pageURL']}",
        )

    def search(self, query: str) -> list[dict]:
        path = self.cache.path(".json", pixabay_search=query)
        if path.exists() and time.time() - path.stat().st_mtime > 24 * 3600:
            path.unlink()

        def ask(out: Path) -> None:
            response = self.http.get(
                "https://pixabay.com/api/videos/",
                params={"key": self.key, "q": query[:100], "safesearch": "true", "per_page": 50},
            )
            if response.is_error:  # not raise_for_status, which would print the key in the URL
                raise RuntimeError(f"Pixabay search failed with HTTP {response.status_code}")
            out.write_text(response.text, encoding="utf-8")

        self.cache.get_or_make(path, ask)
        return json.loads(path.read_text(encoding="utf-8"))["hits"]


def _ratio(hit: dict) -> float:
    video = hit["videos"]["medium"]
    return video["width"] / video["height"]


class VideoGenerator(Protocol):
    """A paid model behind a queue. Add a provider by writing these four."""

    name: str

    def seconds(self, wanted: float) -> int:
        """The shortest clip the model sells that covers `wanted` seconds."""

    def price(self, seconds: int, aspect: str) -> float: ...

    def submit(self, prompt: str, image: Path, seconds: int, aspect: str) -> str:
        """Start a generation and return its request id."""

    def poll(self, request_id: str) -> str | None:
        """URL of the finished video, or None while it is still running."""


class GenerationFailed(RuntimeError):
    pass


class Generated:
    def __init__(
        self,
        generator: VideoGenerator,
        cache: AssetCache,
        db: Database,
        budget: Budget,
        http: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.generator = generator
        self.cache = cache
        self.db = db
        self.budget = budget
        self.http = http or httpx.Client(timeout=120, follow_redirects=True)
        self.sleep = sleep

    def fetch(self, request: ClipRequest) -> Clip:
        if request.reference is None:
            raise NoFootage("Generated shots start from a reference image, and the brief has none")
        seconds = self.generator.seconds(request.seconds)
        path = self.cache.path(
            ".mp4",
            model=self.generator.name,
            prompt=request.shot.visual,
            image=request.reference,
            seconds=seconds,
            aspect=request.aspect,
        )
        self.cache.get_or_make(path, lambda out: self.generate(path.stem, request, seconds, out))
        return Clip(path=path, source=path.stem, credit=f"Generated with {self.generator.name}")

    def generate(self, key: str, request: ClipRequest, seconds: int, out: Path) -> None:
        # The request id is saved as soon as there is one. If we crash while waiting, the next run
        # picks up the clip that is already paid for.
        request_id = self.db.pending_generation(key)
        if request_id is None:
            usd = self.generator.price(seconds, request.aspect)
            self.budget.check(usd)
            request_id = self.generator.submit(
                request.shot.visual, request.reference, seconds, request.aspect
            )
            self.db.save_generation(key, request_id)
            self.budget.record(self.generator.name, f"{seconds}s clip", usd)
        try:
            url = self.wait(request_id)
        except GenerationFailed:
            self.db.forget_generation(key)
            raise
        download(self.http, url, out)
        self.db.forget_generation(key)

    def wait(self, request_id: str, timeout: float = 900) -> str:
        waited, delay = 0.0, 2.0
        while (url := self.generator.poll(request_id)) is None:
            if waited >= timeout:
                raise TimeoutError(f"{request_id} is still running after {timeout:.0f}s")
            self.sleep(delay)
            waited += delay
            delay = min(delay * 1.5, 15)
        return url


class FalVideo:
    """Seedance 1.0 Pro Fast on fal.ai, image to video. $1 per million video tokens."""

    name = "fal-ai/bytedance/seedance/v1/pro/fast/image-to-video"
    short_side = {"480p": 480, "720p": 720, "1080p": 1080}

    def __init__(self, settings: Settings, client=None):
        if client is None:
            import fal_client

            if not settings.fal_key:
                raise RuntimeError("Set FAL_KEY to generate footage")
            client = fal_client.SyncClient(key=settings.fal_key)
        self.client = client
        self.resolution = settings.fal_resolution

    def seconds(self, wanted: float) -> int:
        return min(12, max(2, math.ceil(wanted)))

    def price(self, seconds: int, aspect: str) -> float:
        width, height = map(int, aspect.split(":"))
        short = self.short_side[self.resolution]
        long = short * max(width, height) / min(width, height)
        return short * long * 24 * seconds / 1024 / 1_000_000

    def submit(self, prompt: str, image: Path, seconds: int, aspect: str) -> str:
        handle = self.client.submit(
            self.name,
            {
                "prompt": prompt,
                "image_url": self.client.upload_file(image),
                "resolution": self.resolution,
                "duration": str(seconds),
                "aspect_ratio": aspect,
            },
        )
        return handle.request_id

    def poll(self, request_id: str) -> str | None:
        import fal_client

        status = self.client.status(self.name, request_id)
        if not isinstance(status, fal_client.Completed):
            return None
        if status.error:
            raise GenerationFailed(f"fal request {request_id} failed: {status.error}")
        return self.client.result(self.name, request_id)["video"]["url"]


def download(http: httpx.Client, url: str, out: Path) -> None:
    with http.stream("GET", url) as response, out.open("wb") as f:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            f.write(chunk)
