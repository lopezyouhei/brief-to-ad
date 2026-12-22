import shutil
from pathlib import Path

from PIL import Image

from brief_to_ad.media.ass import FONT, SIZES
from brief_to_ad.media.ffmpeg import ffmpeg, measure_loudness
from brief_to_ad.models import Beat, Renders
from brief_to_ad.steps.context import Context

FPS = 30


def assemble(ctx: Context) -> Renders:
    fonts = ctx.folder / "fonts"
    fonts.mkdir(exist_ok=True)
    shutil.copy(FONT, fonts)

    videos = {}
    for variant, beats in ctx.captions.timelines.items():
        audio = ctx.folder / f"{variant}.wav"
        mix_audio(ctx, beats, audio)
        videos[variant] = ctx.folder / f"{variant}.mp4"
        render(ctx, beats, audio, ctx.captions.files[variant], videos[variant])
        audio.unlink()
    return Renders(videos=videos)


def mix_audio(ctx: Context, beats: list[Beat], out: Path) -> None:
    """Voice lines at their times, over music that ducks while the voice speaks."""
    end = beats[-1].end
    inputs, chains = [], []
    for i, beat in enumerate(beats):
        inputs += ["-i", ctx.voiceover.lines[beat.shot_id].audio]
        delay = round(beat.voice_at * 1000)
        chains.append(f"[{i}:a]aresample=48000,adelay={delay}:all=1[v{i}]")
    voices = "".join(f"[v{i}]" for i in range(len(beats)))
    chains.append(
        f"{voices}amix=inputs={len(beats)}:normalize=0,apad=whole_dur={end},"
        f"aformat=channel_layouts=stereo[voice]"
    )
    if ctx.spec.music:
        inputs += ["-stream_loop", "-1", "-i", ctx.settings.asset(ctx.spec.music)]
        chains += [
            "[voice]asplit[voice][key]",
            f"[{len(beats)}:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.35,"
            f"atrim=0:{end},afade=t=out:st={end - 0.8}:d=0.8[music]",
            "[music][key]sidechaincompress=threshold=0.03:ratio=6:attack=15:release=300[ducked]",
            "[voice][ducked]amix=inputs=2:normalize=0[mix]",
        ]
    label = "[mix]" if ctx.spec.music else "[voice]"
    ffmpeg(
        *inputs,
        *("-filter_complex", ";".join(chains), "-map", label, "-t", f"{end}"),
        *("-ar", "48000", "-c:a", "pcm_s24le", out),
    )


def render(ctx: Context, beats: list[Beat], audio: Path, captions: Path, out: Path) -> None:
    width, height = SIZES[ctx.spec.aspect]
    end = beats[-1].end
    fill = (
        f"fps={FPS},scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={width}:{height},setsar=1,format=yuv420p"
    )
    inputs, chains = [], []
    clips = ctx.footage.clips
    if ctx.spec.layout == "fullscreen":
        inputs += ["-stream_loop", "-1", "-i", clips["body-1"].path.resolve()]
        chains.append(f"[0:v]trim=0:{end},setpts=PTS-STARTPTS,{fill}[cut]")
    else:
        for i, beat in enumerate(beats):
            # Looping covers the case where a line runs longer than its clip.
            inputs += ["-stream_loop", "-1", "-i", clips[beat.shot_id].path.resolve()]
            length = beat.end - beat.start
            chains.append(f"[{i}:v]trim=0:{length},setpts=PTS-STARTPTS,{fill}[c{i}]")
        cuts = "".join(f"[c{i}]" for i in range(len(beats)))
        chains.append(f"{cuts}concat=n={len(beats)}:v=1[cut]")

    video = "[cut]"
    if ctx.spec.layout == "overlay":
        if not ctx.references:
            raise ValueError("The overlay layout needs a reference image")
        trimmed = ctx.folder / "packshot.png"
        image = Image.open(ctx.references[0]).convert("RGBA")
        image.crop(image.getbbox()).save(trimmed)
        packshot = inputs.count("-i")
        inputs += ["-loop", "1", "-t", f"{end}", "-i", trimmed.resolve()]
        chains += [
            f"[{packshot}:v]fps={FPS},scale=-1:{round(height * 0.42)}[packshot]",
            "[cut][packshot]overlay=(W-w)/2:H*0.1+H*0.006*sin(t*2):shortest=1[over]",
        ]
        video = "[over]"
    # The caption file is named relative to cwd: absolute Windows paths need three rounds of
    # escaping inside a filtergraph.
    chains.append(f"{video}ass={captions.name}:fontsdir=fonts[out]")

    limits = ctx.settings.qa
    target, peak = limits.lufs, limits.true_peak_db - 0.5  # AAC can overshoot a little
    measured = measure_loudness(audio, target, peak)
    loudnorm = (
        f"loudnorm=I={target}:TP={peak}:LRA=11:linear=true"
        f":measured_I={measured['input_i']}:measured_TP={measured['input_tp']}"
        f":measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}"
        f":offset={measured['target_offset']},aresample=48000"
    )
    ffmpeg(
        *inputs,
        *("-i", audio.resolve()),
        *("-filter_complex", ";".join(chains), "-map", "[out]"),
        *("-map", f"{inputs.count('-i')}:a", "-af", loudnorm),
        *("-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p"),
        *("-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", f"{end}"),
        out.name,
        cwd=ctx.folder,
    )
