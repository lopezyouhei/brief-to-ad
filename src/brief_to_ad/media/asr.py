import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
import sherpa_onnx

from brief_to_ad.models import Word
from brief_to_ad.weights import weights

SAMPLE_RATE = 16_000


@lru_cache(maxsize=1)
def _recognizer(models_dir: Path) -> sherpa_onnx.OfflineRecognizer:
    folder = weights("sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2", models_dir)
    return sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=str(folder / "encoder.int8.onnx"),
        decoder=str(folder / "decoder.int8.onnx"),
        joiner=str(folder / "joiner.int8.onnx"),
        tokens=str(folder / "tokens.txt"),
        model_type="nemo_transducer",
        num_threads=4,
    )


def transcribe(media: Path, models_dir: Path) -> list[Word]:
    """Words heard in an audio or video file, with their times."""
    command = [
        *("ffmpeg", "-v", "error", "-nostdin", "-i", str(media)),
        *("-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "-"),
    ]
    audio = subprocess.run(command, check=True, capture_output=True).stdout
    recognizer = _recognizer(models_dir)
    stream = recognizer.create_stream()
    stream.accept_waveform(SAMPLE_RATE, np.frombuffer(audio, dtype=np.float32))
    recognizer.decode_stream(stream)
    result = stream.result
    return join_tokens(result.tokens, result.timestamps, result.durations)


def join_tokens(tokens: list[str], starts: list[float], durations: list[float]) -> list[Word]:
    """The model returns word pieces; a leading space marks a new word."""
    words: list[Word] = []
    for token, start, duration in zip(tokens, starts, durations, strict=True):
        if token.startswith(" ") or not words:
            words.append(Word(text=token.strip(), start=start, end=start + duration))
        else:
            words[-1].text += token
            words[-1].end = start + duration
    return [word for word in words if word.text]
