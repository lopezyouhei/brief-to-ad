"""Downloads the local models on first use and checks them against a known hash."""

import hashlib
import tarfile
from pathlib import Path

import httpx

RELEASES = "https://github.com/{}/releases/download"
KOKORO = RELEASES.format("thewh1teagle/kokoro-onnx") + "/model-files-v1.0"
SHERPA = RELEASES.format("k2-fsa/sherpa-onnx") + "/asr-models"
CLIP = (
    "https://clip-as-service.s3.us-east-2.amazonaws.com"
    "/models-436c69702d61732d53657276696365/onnx/ViT-B-32"
)

FILES = {
    "kokoro-v1.0.onnx": (
        f"{KOKORO}/kokoro-v1.0.onnx",
        "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
    ),
    "voices-v1.0.bin": (
        f"{KOKORO}/voices-v1.0.bin",
        "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
    ),
    "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2": (
        f"{SHERPA}/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2",
        "a2bc508667e1016024d4a335627c1f3d866a0b9e70a2279fed299b18e756e3d1",
    ),
    "clip-vit-b32-visual.onnx": (
        f"{CLIP}/visual.onnx",
        "06395063c0a5c28b1a8d4bd585261501a878c8f52d1216db6c4cbb651f7c13f1",
    ),
}


def weights(name: str, folder: Path) -> Path:
    """Path to a model file, or to the unpacked folder if the download is an archive."""
    archive = name.endswith(".tar.bz2")
    target = folder / name.removesuffix(".tar.bz2")
    if target.exists():
        return target

    folder.mkdir(parents=True, exist_ok=True)
    url, expected = FILES[name]
    part = folder / f"{name}.part"
    digest = hashlib.sha256()
    print(f"Downloading {name}")
    with (
        httpx.stream("GET", url, follow_redirects=True, timeout=60) as response,
        part.open("wb") as f,
    ):
        response.raise_for_status()
        for chunk in response.iter_bytes(1 << 20):
            digest.update(chunk)
            f.write(chunk)
    if digest.hexdigest() != expected:
        part.unlink()
        raise RuntimeError(f"{name} does not match its expected hash, so it was deleted")

    if archive:
        unpacked = folder / f"{target.name}.unpacking"
        with tarfile.open(part) as tar:
            tar.extractall(unpacked, filter="data")
        (unpacked / target.name).rename(target)
        unpacked.rmdir()
        part.unlink()
    else:
        part.rename(target)
    return target
