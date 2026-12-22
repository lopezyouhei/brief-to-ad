"""Runs real ffmpeg on small generated clips. No models are needed for these."""

import subprocess

import pytest
from PIL import Image

from brief_to_ad.config import Limits
from brief_to_ad.media.ffmpeg import ffmpeg, probe
from brief_to_ad.media.product import brand_hues, hue_share
from brief_to_ad.models import Beat, Clip, Footage, SpokenLine, StepName, Voiceover, Word
from brief_to_ad.steps.assemble import assemble
from brief_to_ad.steps.captions import make_captions
from brief_to_ad.steps.context import Context
from brief_to_ad.steps.qa import check_format, check_repeats, check_signal, check_speech
from brief_to_ad.steps.timeline import lay_out

LIMITS = Limits()


def make(path, video, audio="sine=frequency=300:duration=4", *extra):
    """Encode a lavfi test source."""
    ffmpeg(
        *("-f", "lavfi", "-i", video, "-f", "lavfi", "-i", audio),
        *("-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", *extra),
        *("-shortest", path),
    )
    return path


def failed(path):
    return {check.name for check in check_signal(path, "9:16", LIMITS) if not check.passed}


MOVING = "testsrc2=size=270x480:rate=30:duration=4"
LEVEL = "sine=frequency=300:duration=4,volume=8dB"


def test_good_signal_passes(tmp_path):
    assert failed(make(tmp_path / "x.mp4", MOVING, LEVEL)) == set()


def test_quiet_audio_is_caught(tmp_path):
    assert failed(make(tmp_path / "x.mp4", MOVING, f"{LEVEL},volume=-20dB")) == {"loudness"}


def test_black_frames_are_caught(tmp_path):
    video = f"{MOVING},drawbox=enable='between(t,1,1.5)':color=black:t=fill"
    assert failed(make(tmp_path / "x.mp4", video, LEVEL)) == {"black frames"}


def test_frozen_footage_is_caught_under_moving_captions(tmp_path):
    # The picture stops after a second, while something in the caption area keeps moving.
    video = f"{MOVING},trim=0:1,tpad=stop_mode=clone:stop_duration=3[a];{MOVING}"
    video = f"{video},crop=270:180:0:300[b];[a][b]overlay=0:300"
    assert failed(make(tmp_path / "x.mp4", video, LEVEL)) == {"frozen picture"}


def test_repeated_shot_is_caught(tmp_path):
    video = "mandelbrot=size=270x480:rate=30:start_scale=2:end_scale=1.9:end_pts=60,trim=0:4"
    path = make(tmp_path / "x.mp4", video, LEVEL)
    beats = [Beat(shot_id=str(i), start=i, end=i + 2, voice_at=i) for i in (0, 2)]
    assert not check_repeats(path, beats, "9:16", LIMITS).passed


@pytest.mark.parametrize(
    "heard, passed",
    [
        ("Try salt line today, 20% off your first box", True),
        ("Try today twenty percent off your first box", False),  # the brand is gone
        ("Try Saltline today", False),
    ],
)
def test_speech(heard, passed):
    script = "Try Saltline today, twenty percent off your first box."
    assert check_speech(script, heard, "Saltline", "en", LIMITS).passed is passed


def test_brand_hues_and_their_share(tmp_path):
    packshot = Image.new("RGBA", (100, 200), (0, 0, 0, 0))
    packshot.paste((247, 201, 62, 255), (10, 10, 90, 120))
    packshot.paste((18, 50, 74, 255), (10, 120, 90, 190))
    packshot.save(tmp_path / "x.png")
    yellow, navy = brand_hues(tmp_path / "x.png")
    assert abs(yellow - 45) <= 15
    assert abs(navy - 206) <= 15

    frame = Image.new("RGB", (100, 100), "white")
    frame.paste((247, 201, 62), (0, 0, 100, 10))
    assert hue_share(frame, yellow) == pytest.approx(0.1)
    assert hue_share(frame, navy) == 0


def test_grey_packaging_has_no_brand_hues(tmp_path):
    Image.new("RGB", (50, 50), "grey").save(tmp_path / "x.png")
    assert brand_hues(tmp_path / "x.png") == []


def test_timeline_cuts_with_the_voice():
    line = SpokenLine(text="x", audio="x.wav", duration=2.0)
    beats = lay_out(["hook-1", "cta"], Voiceover(lines={"hook-1": line, "cta": line}))
    assert beats[0].start == 0
    assert beats[0].end == beats[1].start == beats[1].voice_at
    assert beats[1].end == pytest.approx(5.22)


@pytest.mark.parametrize("layout", ["sequential", "fullscreen", "overlay"])
def test_assemble(settings, db, budget, spec, script, tmp_path, layout):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red@0.5:s=100x200,format=rgba"]
        + ["-frames:v", "1", tmp_path / "packshot.png"],
        check=True,
    )
    script = script.model_copy(update={"hooks": script.hooks[:1]})
    spec = spec.model_copy(
        update={"layout": layout, "reference_images": ["packshot.png"], "aspect": "1:1"}
    )
    clip = Clip(path=make(tmp_path / "clip.mp4", MOVING), source="clip")
    voice = tmp_path / "voice.wav"
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=300:duration=0.8", "-ar", "24000", voice)
    lines = {
        name: SpokenLine(
            text=shot.line,
            audio=voice,
            duration=0.8,
            words=[Word(text="Hello", start=0, end=0.8)],
        )
        for name, shot in script.shots().items()
    }
    ctx = Context(spec, settings, db, budget)
    ctx.outputs = {
        StepName.SCRIPT: script,
        StepName.TTS: Voiceover(lines=lines),
        StepName.CLIPS: Footage(clips=dict.fromkeys(lines, clip)),
    }
    ctx.outputs[StepName.CAPTIONS] = captions = make_captions(ctx)
    video = assemble(ctx).videos["hook-1"]
    assert check_format(video, "1:1").passed
    assert probe(video)["duration"] == pytest.approx(captions.timelines["hook-1"][-1].end, abs=0.1)
    loudness = check_signal(video, "1:1", LIMITS)[0]
    assert loudness.passed, loudness.value
