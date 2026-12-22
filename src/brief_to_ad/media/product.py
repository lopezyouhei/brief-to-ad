"""Is the product in the picture, and does it still look like the product?"""

from functools import lru_cache
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image

from brief_to_ad.weights import weights

MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)


@lru_cache(maxsize=1)
def _session(models_dir: Path) -> ort.InferenceSession:
    return ort.InferenceSession(weights("clip-vit-b32-visual.onnx", models_dir))


def embed(images: list[Image.Image], models_dir: Path) -> np.ndarray:
    pixels = np.stack([np.asarray(im.resize((224, 224)), dtype=np.float32) for im in images])
    batch = ((pixels / 255 - MEAN) / STD).transpose(0, 3, 1, 2)
    session = _session(models_dir)
    vectors = session.run(None, {session.get_inputs()[0].name: batch})[0]
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def similarity(frame: Image.Image, references: list[Path], models_dir: Path) -> float:
    """Best match between any part of the frame and any reference image, from 0 to 1.

    The product rarely fills the shot, so the whole frame would mostly measure the background.
    """
    found = embed(crops(frame), models_dir)
    wanted = _references(tuple(references), models_dir)
    return float((found @ wanted.T).max())


@lru_cache
def _references(paths: tuple[Path, ...], models_dir: Path) -> np.ndarray:
    return embed([square(load_reference(path)) for path in paths], models_dir)


def crops(frame: Image.Image) -> list[Image.Image]:
    """Square windows over the frame, at 100%, 70% and 50% of its short side."""
    windows = []
    for scale in (1.0, 0.7, 0.5):
        side = int(min(frame.size) * scale)
        for left in _offsets(frame.width, side):
            for top in _offsets(frame.height, side):
                windows.append(frame.crop((left, top, left + side, top + side)))
    return windows


def _offsets(length: int, side: int) -> list[int]:
    steps = max(1, -(-(length - side) // (side // 2)))
    return sorted({round(i * (length - side) / steps) for i in range(steps + 1)})


def load_reference(path: Path) -> Image.Image:
    image = Image.open(path).convert("RGBA")
    image = image.crop(image.getbbox())
    background = Image.new("RGBA", image.size, (200, 200, 200, 255))
    return Image.alpha_composite(background, image).convert("RGB")


def square(image: Image.Image) -> Image.Image:
    side = max(image.size)
    canvas = Image.new("RGB", (side, side), (200, 200, 200))
    canvas.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
    return canvas


def difference_hash(frame: Image.Image) -> int:
    """64-bit dHash: is each pixel of a tiny grey version brighter than its neighbour?"""
    grey = np.asarray(frame.convert("L").resize((9, 8)), dtype=np.int16)
    bits = (grey[:, 1:] > grey[:, :-1]).flatten()
    return int("".join("1" if bit else "0" for bit in bits), 2)


def brand_hues(reference: Path) -> list[int]:
    """The strong colours of the packaging as hues in degrees. Empty for black, white or grey."""
    image = Image.open(reference).convert("RGBA")
    opaque = np.asarray(image)[..., 3] > 200
    hue, vivid = _hue(image.convert("RGB"))
    counts = np.histogram(hue[opaque & vivid], bins=24, range=(0, 360))[0]
    # A colour that sits on the edge of a bin is split over two, so look at pairs.
    pairs = counts + np.roll(counts, -1)
    hues = []
    for i in np.argsort(-pairs):
        middle = int(i) * 15 + 15
        if pairs[i] < 0.15 * opaque.sum():
            break
        if all(_apart(middle, other) >= 45 for other in hues):
            hues.append(middle)
    return hues


def hue_share(frame: Image.Image, wanted: int) -> float:
    """Share of the frame that has about this hue."""
    hue, vivid = _hue(frame)
    return float((vivid & (_apart(hue, wanted) <= 20)).mean())


def _hue(image: Image.Image) -> tuple[np.ndarray, np.ndarray]:
    hsv = np.asarray(image.convert("HSV"), dtype=np.float32) / 255
    return hsv[..., 0] * 360, (hsv[..., 1] > 0.4) & (hsv[..., 2] > 0.15)


def _apart(a, b):
    return abs((a - b + 180) % 360 - 180)
