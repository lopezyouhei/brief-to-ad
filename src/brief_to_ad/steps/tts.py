from pathlib import Path

from pydantic import TypeAdapter

from brief_to_ad.models import SpokenLine, Voiceover, Word
from brief_to_ad.providers.voices import get_voice, wav_duration
from brief_to_ad.steps.context import Context

WORDS = TypeAdapter(list[Word] | None)


def record_voice(ctx: Context) -> Voiceover:
    """One recording per line, so all hooks share the same body audio."""
    provider = get_voice(ctx.settings, ctx.budget)
    voice = ctx.spec.voice_id or provider.default_voice
    lines = {}
    for shot_id, shot in ctx.script.shots().items():
        audio = ctx.cache.path(
            ".wav", provider=provider.name, voice=voice, language=ctx.spec.language, text=shot.line
        )
        words_file = audio.with_suffix(".words.json")

        def record(out: Path, line: str = shot.line, words_file: Path = words_file) -> None:
            words = provider.speak(line, voice, ctx.spec.language, out)
            words_file.write_bytes(WORDS.dump_json(words))

        ctx.cache.get_or_make(audio, record)
        lines[shot_id] = SpokenLine(
            text=shot.line,
            audio=audio,
            duration=wav_duration(audio),
            words=WORDS.validate_json(words_file.read_bytes()),
        )
    return Voiceover(lines=lines)
