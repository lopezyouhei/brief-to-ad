from brief_to_ad.models import Clip, Footage
from brief_to_ad.providers.footage import ClipRequest, get_source
from brief_to_ad.steps.context import Context
from brief_to_ad.steps.timeline import GAP, TAIL


def find_clips(ctx: Context) -> Footage:
    """Stock footage can't show the client's product, so product shots have their own source."""
    product, broll = (
        get_source(name, ctx.settings, ctx.db, ctx.budget)
        for name in (ctx.settings.product_footage, ctx.settings.broll_footage)
    )
    shots = ctx.script.shots()
    if ctx.spec.layout == "fullscreen":
        shots = {"body-1": shots["body-1"]}  # one clip runs under the whole ad

    clips: dict[str, Clip] = {}
    for shot_id, shot in shots.items():
        source = product if shot.shows_product else broll
        clips[shot_id] = source.fetch(
            ClipRequest(
                shot=shot,
                seconds=ctx.voiceover.lines[shot_id].duration + (TAIL if shot_id == "cta" else GAP),
                aspect=ctx.spec.aspect,
                reference=ctx.references[0] if ctx.references else None,
                used=frozenset(clip.source for clip in clips.values()),
            )
        )
    return Footage(clips=clips)
