import base64
import wave
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import httpx
import numpy as np

from brief_to_ad.budget import Budget
from brief_to_ad.config import Settings
from brief_to_ad.models import Word
from brief_to_ad.weights import weights

SAMPLE_RATE = 24_000


class VoiceProvider(Protocol):
    name: str
    default_voice: str

    def speak(self, text: str, voice: str, language: str, out: Path) -> list[Word] | None:
        """Write a WAV file. Returns word times if the provider knows them."""


def get_voice(settings: Settings, budget: Budget) -> VoiceProvider:
    if settings.voice == "elevenlabs":
        return ElevenLabs(settings, budget)
    return Kokoro(settings.models_dir)


class Kokoro:
    """Free, runs on the CPU at about twice real-time speed. No German."""

    name = "kokoro-v1.0"
    default_voice = "af_heart"
    languages = {"es": "es", "fr": "fr-fr", "hi": "hi", "it": "it", "pt": "pt-br"}

    def __init__(self, models_dir: Path):
        self.models_dir = models_dir

    def speak(self, text: str, voice: str, language: str, out: Path) -> None:
        if language == "en":
            language = "en-gb" if voice.startswith("b") else "en-us"
        elif language in self.languages:
            language = self.languages[language]
        else:
            raise ValueError(f"Kokoro doesn't speak {language!r}. Set VOICE=elevenlabs instead.")
        samples, _ = _kokoro(self.models_dir).create(text, voice=voice, lang=language)
        write_wav(out, (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())


@lru_cache(maxsize=1)
def _kokoro(models_dir: Path):
    from kokoro_onnx import Kokoro as Model

    return Model(
        str(weights("kokoro-v1.0.onnx", models_dir)), str(weights("voices-v1.0.bin", models_dir))
    )


class ElevenLabs:
    name = "eleven_flash_v2_5"
    default_voice = "JBFqnCBsd6RMkjVDRZzb"
    usd_per_character = 0.04 / 1000

    def __init__(self, settings: Settings, budget: Budget, transport=None):
        if not settings.elevenlabs_api_key:
            raise RuntimeError("Set ELEVENLABS_API_KEY to use the ElevenLabs voice")
        self.budget = budget
        self.http = httpx.Client(
            base_url="https://api.elevenlabs.io/v1",
            headers={"xi-api-key": settings.elevenlabs_api_key},
            timeout=60,
            transport=transport,
        )

    def speak(self, text: str, voice: str, language: str, out: Path) -> list[Word]:
        usd = len(text) * self.usd_per_character
        self.budget.check(usd)
        response = self.http.post(
            f"/text-to-speech/{voice}/with-timestamps",
            params={"output_format": f"pcm_{SAMPLE_RATE}"},
            json={"text": text, "model_id": self.name, "language_code": language},
        )
        response.raise_for_status()
        self.budget.record("elevenlabs", f"{len(text)} characters", usd)
        body = response.json()
        write_wav(out, base64.b64decode(body["audio_base64"]))
        return words_from_characters(**body["alignment"])


def words_from_characters(
    characters: list[str],
    character_start_times_seconds: list[float],
    character_end_times_seconds: list[float],
) -> list[Word]:
    words: list[Word] = []
    new_word = True
    for char, start, end in zip(
        characters, character_start_times_seconds, character_end_times_seconds, strict=True
    ):
        if char.isspace():
            new_word = True
        elif new_word:
            words.append(Word(text=char, start=start, end=end))
            new_word = False
        else:
            words[-1].text += char
            words[-1].end = end
    return words


def write_wav(path: Path, pcm: bytes) -> None:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE)
        f.writeframes(pcm)


def wav_duration(path: Path) -> float:
    with wave.open(str(path)) as f:
        return f.getnframes() / f.getframerate()
