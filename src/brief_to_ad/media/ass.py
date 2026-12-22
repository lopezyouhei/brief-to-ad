"""Writes the captions as an ASS subtitle file, one event per word so the spoken word lights up."""

from functools import lru_cache
from itertools import zip_longest
from pathlib import Path

from PIL import ImageFont

from brief_to_ad.models import Word

FONT = Path(__file__).parent.parent / "fonts" / "Inter-ExtraBold.otf"
SIZES = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080)}

# Share of the frame kept clear at the sides and below the captions. The vertical format needs the
# most, because TikTok, Reels and Shorts put their buttons and description on top of the video.
SIDE_MARGIN = {"9:16": 0.12, "1:1": 0.08, "16:9": 0.15}
BOTTOM_MARGIN = {"9:16": 0.27, "1:1": 0.20, "16:9": 0.20}

# Everything above this line stays free of captions, so QA can look at the footage alone.
CAPTION_TOP = {"9:16": 0.60, "1:1": 0.66, "16:9": 0.70}

HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, BorderStyle, Outline, \
Shadow, Alignment, MarginL, MarginR, MarginV
Style: Words,Inter ExtraBold,{size},&H00FFFFFF,&H002B1A10,&H802B1A10,1,{outline},2,2,{side},\
{side},{bottom}
Style: Button,Inter ExtraBold,{button_size},&H002B1A10,{accent},&H00000000,3,{padding},0,2,{side},\
{side},{button_bottom}

[Events]
Format: Layer, Start, End, Style, Text
"""


def write_captions(
    path: Path, words: list[Word], aspect: str, accent: str, button: tuple[str, float, float]
) -> None:
    """`button` is the on-screen call to action: its text, start and end."""
    width, height = SIZES[aspect]
    size = round(min(width, height) * 0.082)
    side = round(width * SIDE_MARGIN[aspect])
    text, button_start, button_end = button
    button_size = fit(text, round(size * 0.68), width - 2 * side)
    bottom = round(height * BOTTOM_MARGIN[aspect])

    lines = [
        HEADER.format(
            width=width,
            height=height,
            size=size,
            outline=round(size * 0.07),
            side=side,
            bottom=bottom,
            button_size=button_size,
            button_bottom=bottom - round(size * 1.45),
            padding=round(size * 0.26),
            accent=ass_colour(accent),
        )
    ]
    # Hold each word until the next one starts, or the caption flickers in the short gaps.
    holds = {
        id(word): after.start if after and after.start - word.end < 0.4 else word.end
        for word, after in zip_longest(words, words[1:])
    }
    for group in group_words(words, size, width - 2 * side):
        for word in group:
            end = holds[id(word)]
            text_line = " ".join(
                f"{{\\c{ass_colour(accent)}}}{escape(w.text)}{{\\c&H00FFFFFF}}"
                if w is word
                else escape(w.text)
                for w in group
            )
            lines.append(
                f"Dialogue: 0,{timestamp(word.start)},{timestamp(end)},Words,{text_line}\n"
            )
    lines.append(
        f"Dialogue: 1,{timestamp(button_start)},{timestamp(button_end)},Button,"
        f"{{\\fad(150,0)}}{escape(text)}\n"
    )
    path.write_text("".join(lines), encoding="utf-8")


def group_words(words: list[Word], size: int, max_width: int) -> list[list[Word]]:
    """Split into captions of up to four words that fit on one line and end with the sentence."""
    groups: list[list[Word]] = []
    for word in words:
        group = groups[-1] if groups else []
        fits = text_width(" ".join(w.text for w in [*group, word]), size) <= max_width
        if not group or len(group) == 4 or not fits or group[-1].text[-1] in ".?!,:;":
            groups.append([word])
        else:
            group.append(word)
    return groups


def fit(text: str, size: int, max_width: int) -> int:
    return min(size, int(size * max_width / text_width(text, size)))


def text_width(text: str, size: int) -> float:
    return _font(size).getlength(text)


@lru_cache
def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), size)


def ass_colour(hex_colour: str) -> str:
    red, green, blue = hex_colour[1:3], hex_colour[3:5], hex_colour[5:7]
    return f"&H00{blue}{green}{red}".upper()


def escape(text: str) -> str:
    return text.replace("\\", "/").replace("{", "(").replace("}", ")")


def timestamp(seconds: float) -> str:
    centis = round(seconds * 100)
    return f"{centis // 360000}:{centis // 6000 % 60:02}:{centis // 100 % 60:02}.{centis % 100:02}"
