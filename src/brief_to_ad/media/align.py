import re
from difflib import SequenceMatcher

from brief_to_ad.models import Word


def align(text: str, heard: list[Word], duration: float) -> list[Word]:
    """Give the script's own words the timing of what the recognizer heard.

    Captions must show "Saltline" even when the recognizer writes "salt line", so its text is only
    used to find the times. Where the two differ, the script words share the time in between.
    """
    script = text.split()
    matcher = SequenceMatcher(
        a=[_key(word) for word in script], b=[_key(word.text) for word in heard], autojunk=False
    )
    words: list[Word] = []
    for op, a1, a2, b1, b2 in matcher.get_opcodes():
        if op == "equal":
            for text_word, heard_word in zip(script[a1:a2], heard[b1:b2], strict=True):
                words.append(heard_word.model_copy(update={"text": text_word}))
        elif op == "replace":
            words += spread(script[a1:a2], heard[b1].start, heard[b2 - 1].end)
        elif op == "delete":
            start = heard[b1 - 1].end if b1 else 0.0
            end = heard[b1].start if b1 < len(heard) else duration
            words += spread(script[a1:a2], start, end)
    return words


def spread(words: list[str], start: float, end: float) -> list[Word]:
    """Share a stretch of time between words, longer words getting more of it."""
    total = sum(map(len, words))
    result, at = [], start
    for word in words:
        until = at + (end - start) * len(word) / total
        result.append(Word(text=word, start=at, end=until))
        at = until
    return result


def _key(word: str) -> str:
    return re.sub(r"\W", "", word).lower()
