import pytest

from brief_to_ad.media.align import align
from brief_to_ad.media.asr import join_tokens
from brief_to_ad.media.ass import SIZES, group_words, text_width, timestamp, write_captions
from brief_to_ad.models import Word
from brief_to_ad.providers.voices import words_from_characters


def heard(*words):
    return [Word(text=w, start=i, end=i + 0.8) for i, w in enumerate(words)]


def test_captions_keep_the_script_spelling():
    words = align("Try Saltline today.", heard("Try", "salt", "line", "today"), 4)
    assert [w.text for w in words] == ["Try", "Saltline", "today."]
    assert (words[1].start, words[1].end) == (1, 2.8)


def test_numbers_share_the_time_of_what_was_heard():
    words = align("Now twenty percent off", heard("Now", "20%", "off"), 3)
    assert [w.text for w in words] == ["Now", "twenty", "percent", "off"]
    assert words[1].start == 1
    assert words[1].end == words[2].start
    assert words[2].end == 1.8


def test_words_the_recognizer_missed_fill_the_gap():
    words = align("One two three", heard("One"), 3)
    assert [w.text for w in words] == ["One", "two", "three"]
    assert words[-1].end == 3


def test_nothing_heard_still_gives_captions():
    assert len(align("One two three", [], 3)) == 3


def test_word_pieces_are_joined():
    words = join_tokens([" Sa", "chet", " ", "5", "0"], [0, 0.1, 0.4, 0.5, 0.6], [0.1] * 5)
    assert [w.text for w in words] == ["Sachet", "50"]
    assert words[0].end == pytest.approx(0.2)


def test_elevenlabs_characters_become_words():
    words = words_from_characters(list("Hi  you"), list(range(7)), list(range(1, 8)))
    assert [(w.text, w.start, w.end) for w in words] == [("Hi", 0, 2), ("you", 4, 7)]


def test_groups_fit_the_safe_width_and_stop_at_punctuation():
    words = heard("Real", "electrolytes,", "extraordinarily", "uncomplicated", "citrus", "and")
    groups = group_words(words, 88, 820)
    assert [w.text for w in groups[0]] == ["Real", "electrolytes,"]
    assert all(text_width(" ".join(w.text for w in g), 88) <= 820 or len(g) == 1 for g in groups)


def test_ass_file(tmp_path):
    path = tmp_path / "x.ass"
    write_captions(path, heard("One", "{two}"), "9:16", "#F7C93E", ("Buy", 1, 2))
    events = [line for line in path.read_text().splitlines() if line.startswith("Dialogue")]
    assert len(events) == 3
    assert "&H003EC9F7" in events[0]
    assert "{two}" not in events[0]
    # held until the next word, not until its own end
    assert ",0:00:01.00," in events[0]


def test_timestamp_rounds_up_into_the_next_minute():
    assert timestamp(59.999) == "0:01:00.00"


@pytest.mark.parametrize("aspect", ["9:16", "1:1", "16:9"])
def test_button_stays_inside_the_frame(tmp_path, aspect):
    path = tmp_path / "x.ass"
    write_captions(path, heard("One"), aspect, "#F7C93E", ("Buy", 1, 2))
    button = next(
        line for line in path.read_text().splitlines() if line.startswith("Style: Button")
    )
    assert int(button.split(",")[-1]) >= 0.05 * SIZES[aspect][1]
