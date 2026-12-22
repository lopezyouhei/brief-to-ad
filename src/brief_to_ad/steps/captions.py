from brief_to_ad.media.align import align
from brief_to_ad.media.asr import transcribe
from brief_to_ad.media.ass import write_captions
from brief_to_ad.models import Captions, SpokenLine, Word
from brief_to_ad.steps.context import Context
from brief_to_ad.steps.timeline import lay_out


def make_captions(ctx: Context) -> Captions:
    words = {
        shot_id: line.words or listen(line, ctx) for shot_id, line in ctx.voiceover.lines.items()
    }
    timelines, files = {}, {}
    for variant, shots in ctx.script.variants().items():
        beats = lay_out(list(shots), ctx.voiceover)
        spoken = [
            Word(text=w.text, start=w.start + beat.voice_at, end=w.end + beat.voice_at)
            for beat in beats
            for w in words[beat.shot_id]
        ]
        path = ctx.folder / f"{variant}.ass"
        button = (ctx.spec.cta, beats[-1].start, beats[-1].end)
        write_captions(path, spoken, ctx.spec.aspect, ctx.spec.accent, button)
        timelines[variant], files[variant] = beats, path
    return Captions(timelines=timelines, files=files)


def listen(line: SpokenLine, ctx: Context) -> list[Word]:
    return align(line.text, transcribe(line.audio, ctx.settings.models_dir), line.duration)
