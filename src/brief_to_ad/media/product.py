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
