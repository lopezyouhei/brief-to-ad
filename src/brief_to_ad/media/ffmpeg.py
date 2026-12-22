import json
import re
import subprocess
from pathlib import Path


class FFmpegError(RuntimeError):
    pass


def ffmpeg(*args: str | Path, cwd: Path | None = None) -> str:
    """Run ffmpeg and return its log, which is where the measuring filters write."""
    command = ["ffmpeg", "-hide_banner", "-nostdin", "-y", *map(str, args)]
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, errors="replace")
    if result.returncode:
        raise FFmpegError("\n".join(result.stderr.strip().splitlines()[-8:]))
    return result.stderr


def probe(path: Path) -> dict:
    """Duration and streams of a media file, with streams keyed by type."""
    command = ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise FFmpegError(result.stderr.strip())
    data = json.loads(result.stdout)
    return {
        "duration": float(data["format"]["duration"]),
        "streams": {stream["codec_type"]: stream for stream in data["streams"]},
    }


def grab_frame(video: Path, at: float, width: int, height: int) -> bytes:
    """One frame as raw RGB."""
    command = [
        *("ffmpeg", "-v", "error", "-nostdin", "-ss", f"{at:.3f}", "-i", str(video)),
        *("-frames:v", "1", "-vf", f"scale={width}:{height}"),
        *("-f", "rawvideo", "-pix_fmt", "rgb24", "-"),
    ]
    frame = subprocess.run(command, capture_output=True)
    if len(frame.stdout) != width * height * 3:
        raise FFmpegError(f"no frame at {at:.2f}s in {video.name}: {frame.stderr.decode()}")
    return frame.stdout


def measure_loudness(audio: Path, target_lufs: float, target_peak: float) -> dict[str, str]:
    """First loudnorm pass. The result feeds the second one."""
    log = ffmpeg(
        *("-i", audio, "-f", "null", "-af"),
        *(f"loudnorm=I={target_lufs}:TP={target_peak}:LRA=11:print_format=json", "-"),
    )
    return json.loads(re.findall(r"\{[^{}]+\}", log)[-1])
