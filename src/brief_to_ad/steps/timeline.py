from brief_to_ad.models import Beat, Voiceover

LEAD = 0.1  # before the first word; any longer and the hook starts on silence
GAP = 0.22  # between lines
TAIL = 0.9  # after the last word, so the button can be read


def lay_out(shot_ids: list[str], voiceover: Voiceover) -> list[Beat]:
    """Cut on the sentence: each picture lasts as long as its line."""
    beats, at = [], 0.0
    for shot_id in shot_ids:
        voice_at = at + (0 if beats else LEAD)
        pause = TAIL if shot_id == shot_ids[-1] else GAP
        end = voice_at + voiceover.lines[shot_id].duration + pause
        beats.append(Beat(shot_id=shot_id, start=at, end=end, voice_at=voice_at))
        at = end
    return beats
