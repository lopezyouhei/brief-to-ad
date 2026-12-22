"""Checks the finished files, not the parts. What gets judged is what would be uploaded."""

import re
from itertools import combinations
from pathlib import Path

import jiwer
from PIL import Image
from whisper_normalizer.basic import BasicTextNormalizer
from whisper_normalizer.english import EnglishTextNormalizer

from brief_to_ad.config import Limits
from brief_to_ad.media.asr import transcribe
from brief_to_ad.media.ass import CAPTION_TOP, SIZES
from brief_to_ad.media.ffmpeg import ffmpeg, grab_frame, probe
from brief_to_ad.media.product import brand_hues, difference_hash, hue_share, similarity
from brief_to_ad.models import Beat, Check, QAReport, VariantReport
from brief_to_ad.steps.context import Context


def check_quality(ctx: Context) -> QAReport:
    report = QAReport(
        variants={variant: check_variant(ctx, variant) for variant in ctx.renders.videos}
    )
    (ctx.folder / "qa.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return report


def check_variant(ctx: Context, variant: str) -> VariantReport:
    video = ctx.renders.videos[variant]
    beats = ctx.captions.timelines[variant]
    shots = ctx.script.variants()[variant]
    limits = ctx.settings.qa

    checks = [
        check_format(video, ctx.spec.aspect),
        check_duration(video, ctx.spec.duration_s, limits),
        *check_signal(video, ctx.spec.aspect, limits),
        check_speech(
            " ".join(shot.line for shot in shots.values()),
            " ".join(word.text for word in transcribe(video, ctx.settings.models_dir)),
            ctx.spec.product_name,
            ctx.spec.language,
            limits,
        ),
    ]
    if ctx.spec.layout != "fullscreen":
        checks.append(check_repeats(video, beats, ctx.spec.aspect, limits))
    if ctx.references:
        with_product = [
            beat
            for beat in beats
            if ctx.spec.layout != "sequential" or shots[beat.shot_id].shows_product
        ]
        checks.extend(check_product(ctx, video, with_product))
    return VariantReport(checks=checks)


def check_format(video: Path, aspect: str) -> Check:
    streams = probe(video)["streams"]
    picture = streams["video"]
    found = (picture["width"], picture["height"], picture["codec_name"], picture["pix_fmt"])
    wanted = (*SIZES[aspect], "h264", "yuv420p")
    return Check(
        name="format",
        passed=found == wanted and "audio" in streams,
        value=" ".join(map(str, found)),
        limit=" ".join(map(str, wanted)),
    )


def check_duration(video: Path, target: float, limits: Limits) -> Check:
    seconds = probe(video)["duration"]
    low, high = (target * (1 + sign * limits.duration_tolerance) for sign in (-1, 1))
    return Check(
        name="duration",
        passed=low <= seconds <= high,
        value=round(seconds, 2),
        limit=f"{low:.1f} to {high:.1f} s",
    )


def check_signal(video: Path, aspect: str, limits: Limits) -> list[Check]:
    """Loudness, black frames and frozen frames, in one pass through the file."""
    # The captions keep changing over a frozen clip and would hide it, so only look above them.
    log = ffmpeg(
        *("-i", video, "-af", "ebur128=peak=true", "-vf"),
        f"crop=iw:ih*{CAPTION_TOP[aspect]}:0:0,blackdetect=d=0.05:pix_th=0.08,"
        f"freezedetect=n=0.0005:d=0.5",
        *("-f", "null", "-"),
    )
    summary = log[log.rindex("Summary:") :]
    lufs = float(re.search(r"I:\s+(-?[\d.]+|-inf) LUFS", summary)[1])
    peak = float(re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", summary)[1])
    black = sum(map(float, re.findall(r"black_duration:([\d.]+)", log)))
    return [
        Check(
            name="loudness",
            passed=abs(lufs - limits.lufs) <= limits.lufs_tolerance,
            value=lufs,
            limit=f"{limits.lufs:g} ±{limits.lufs_tolerance:g} LUFS",
        ),
        Check(
            name="true peak",
            passed=peak <= limits.true_peak_db,
            value=peak,
            limit=f"at most {limits.true_peak_db:g} dBTP",
        ),
        Check(
            name="black frames",
            passed=black <= limits.black_s,
            value=round(black, 2),
            limit=f"at most {limits.black_s:g} s",
        ),
        check_freezes(log, probe(video)["duration"], limits),
    ]


def check_freezes(log: str, duration: float, limits: Limits) -> Check:
    starts = [float(s) for s in re.findall(r"freeze_start: ([\d.]+)", log)]
    ends = [float(s) for s in re.findall(r"freeze_end: ([\d.]+)", log)]
    ends += [duration] * (len(starts) - len(ends))  # still frozen when the video ends
    longest, at = max(
        ((end - start, start) for start, end in zip(starts, ends, strict=True)), default=(0.0, 0.0)
    )
    return Check(
        name="frozen picture",
        passed=longest <= limits.frozen_s,
        value=round(longest, 2),
        limit=f"at most {limits.frozen_s:g} s",
        detail=f"from {at:.1f} s" if longest else "",
    )


def check_speech(script: str, heard: str, product: str, language: str, limits: Limits) -> Check:
    """Does a listener hear the script over the music?"""
    normalize = EnglishTextNormalizer() if language == "en" else BasicTextNormalizer()
    wanted, got = normalize(script), normalize(heard)
    name = normalize(product)
    # Recognizers split made-up names ("salt line"). That is a spelling choice, not a mistake.
    got = re.sub(r"\s?".join(map(re.escape, name.replace(" ", ""))), name, got)
    rate = jiwer.wer(wanted, got) if got else 1.0
    missing = name not in got and name in wanted
    return Check(
        name="speech",
        passed=rate <= limits.word_error_rate and not missing,
        value=round(rate, 3),
        limit=f"at most {limits.word_error_rate:g} word error rate, product name audible",
        detail=f"{product} was not heard" if missing else "",
    )


def check_repeats(video: Path, beats: list[Beat], aspect: str, limits: Limits) -> Check:
    hashes = {
        beat.shot_id: difference_hash(footage_frame(video, _middle(beat), aspect)) for beat in beats
    }
    bits, pair = min(
        ((hashes[a] ^ hashes[b]).bit_count(), f"{a} and {b}") for a, b in combinations(hashes, 2)
    )
    return Check(
        name="repeated shots",
        passed=bits >= limits.duplicate_bits,
        value=bits,
        limit=f"at least {limits.duplicate_bits} of 64 bits apart",
        detail=f"closest: {pair}",
    )


def check_product(ctx: Context, video: Path, beats: list[Beat]) -> list[Check]:
    """Every product shot must show the product, in its own colours."""
    limits = ctx.settings.qa
    hues = {hue for path in ctx.references[:1] for hue in brand_hues(path)}
    matches, colours = {}, {}
    for beat in beats:
        times = [beat.start + (beat.end - beat.start) * share for share in (0.2, 0.5, 0.8)]
        frames = [footage_frame(video, at, ctx.spec.aspect) for at in times]
        matches[beat.shot_id] = max(
            similarity(frame, ctx.references, ctx.settings.models_dir) for frame in frames
        )
        colours[beat.shot_id] = min(
            (max(hue_share(frame, hue) for frame in frames) for hue in hues), default=1.0
        )
    if not beats:
        return [
            Check(name="product visible", passed=False, value="no product shot", limit="at least 1")
        ]
    return [
        _weakest("product visible", matches, limits.product_similarity, "similarity"),
        _weakest("product colours", colours, limits.colour_share, "of the frame per colour"),
    ]


def _weakest(name: str, scores: dict[str, float], limit: float, unit: str) -> Check:
    shot_id = min(scores, key=scores.get)
    return Check(
        name=name,
        passed=scores[shot_id] >= limit,
        value=round(scores[shot_id], 3),
        limit=f"at least {limit:g} {unit}",
        detail=f"weakest: {shot_id}",
    )


def footage_frame(video: Path, at: float, aspect: str) -> Image.Image:
    """A half-size frame, without the part that has captions on it."""
    width, height = (side // 2 for side in SIZES[aspect])
    frame = Image.frombytes("RGB", (width, height), grab_frame(video, at, width, height))
    return frame.crop((0, 0, width, round(height * CAPTION_TOP[aspect])))


def _middle(beat: Beat) -> float:
    return (beat.start + beat.end) / 2
