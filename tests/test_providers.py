import base64
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import anthropic
import fal_client
import httpx
import httpx2
import pytest

from brief_to_ad.budget import BudgetExceeded
from brief_to_ad.cache import AssetCache
from brief_to_ad.config import Settings
from brief_to_ad.providers.footage import (
    ClipRequest,
    FalVideo,
    Generated,
    GenerationFailed,
    LocalLibrary,
    NoFootage,
    Pixabay,
)
from brief_to_ad.providers.publishers import YouTube
from brief_to_ad.providers.voices import ElevenLabs, wav_duration
from brief_to_ad.providers.writer import ScriptError, check_script, write_script

from .conftest import shot


@pytest.fixture
def request_(tmp_path):
    reference = tmp_path / "packshot.png"
    reference.write_bytes(b"png")
    return ClipRequest(
        shot=shot(product=True), seconds=3.4, aspect="9:16", reference=reference, used=frozenset()
    )


class FakeGenerator:
    name = "fake"

    def __init__(self):
        self.submitted = 0
        self.answers = [None, "https://cdn.test/clip.mp4"]

    def seconds(self, wanted):
        return 4

    def price(self, seconds, aspect):
        return 0.4

    def submit(self, *args):
        self.submitted += 1
        return f"request-{self.submitted}"

    def poll(self, request_id):
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def generated(settings, db, budget):
    http = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, content=b"v")))
    cache = AssetCache(settings.runs_dir / "cache")
    return Generated(FakeGenerator(), cache, db, budget, http, sleep=lambda _: None)


def test_same_shot_is_bought_once(generated, request_, db):
    first, second = generated.fetch(request_), generated.fetch(request_)
    assert first == second
    assert first.path.read_bytes() == b"v"
    assert generated.generator.submitted == 1
    assert db.spent("job") == 0.4


def test_crash_while_waiting_does_not_buy_the_clip_again(generated, request_, db):
    generated.generator.answers = [None, ConnectionError(), "https://cdn.test/clip.mp4"]
    with pytest.raises(ConnectionError):
        generated.fetch(request_)
    generated.fetch(request_)
    assert generated.generator.submitted == 1
    assert db.spent("job") == 0.4


def test_failed_generation_can_be_tried_again(generated, request_):
    generated.generator.answers = [GenerationFailed(), "https://cdn.test/clip.mp4"]
    with pytest.raises(GenerationFailed):
        generated.fetch(request_)
    generated.fetch(request_)
    assert generated.generator.submitted == 2


def test_budget_stops_the_call_before_it_is_made(generated, request_, budget):
    budget.record("fake", "earlier", 0.7)
    with pytest.raises(BudgetExceeded):
        generated.fetch(request_)
    assert generated.generator.submitted == 0


def test_fal_price_matches_their_example():
    # fal's page: a 5 second 1080p clip costs about $0.243
    fal = FalVideo(Settings(_env_file=None, fal_resolution="1080p"), client=object())
    assert fal.price(5, "9:16") == pytest.approx(0.243)


def test_fal_request(tmp_path):
    calls = []

    class Client:
        statuses = [fal_client.InProgress(logs=None), fal_client.Completed(logs=None, metrics={})]

        def upload_file(self, path):
            return f"https://fal.test/{path.name}"

        def submit(self, model, arguments):
            calls.append((model, arguments))
            return SimpleNamespace(request_id="abc")

        def status(self, model, request_id):
            return self.statuses.pop(0)

        def result(self, model, request_id):
            return {"video": {"url": f"https://fal.test/{request_id}.mp4"}, "seed": 1}

    fal = FalVideo(Settings(_env_file=None), client=Client())
    assert fal.submit("A sachet turns", tmp_path / "packshot.png", 4, "9:16") == "abc"
    assert calls[0][1] == {
        "prompt": "A sachet turns",
        "image_url": "https://fal.test/packshot.png",
        "resolution": "480p",
        "duration": "4",
        "aspect_ratio": "9:16",
    }
    assert fal.poll("abc") is None
    assert fal.poll("abc") == "https://fal.test/abc.mp4"

    fal.client.statuses = [fal_client.Completed(logs=None, metrics={}, error="bad image")]
    with pytest.raises(GenerationFailed, match="bad image"):
        fal.poll("abc")


def test_youtube_upload_is_private_and_labelled(tmp_path, spec, script):
    pytest.importorskip("googleapiclient")
    video = tmp_path / "x.mp4"
    video.write_bytes(b"video")
    service = MagicMock()
    insert = service.videos.return_value.insert
    insert.return_value.next_chunk.side_effect = [(None, None), (None, {"id": "xyz"})]
    url = YouTube(tmp_path / "token.json", service).publish(video, "hook-1", spec, script)
    assert url == "https://youtu.be/xyz"
    body = insert.call_args.kwargs["body"]
    assert body["status"]["privacyStatus"] == "private"
    assert body["status"]["containsSyntheticMedia"] is True
    assert body["snippet"]["description"] == "Salt, sorted.\n\n#running #trailrun"


def test_fal_buys_whole_seconds():
    fal = FalVideo(Settings(_env_file=None), client=object())
    assert [fal.seconds(s) for s in (0.8, 3.4, 5, 30)] == [2, 4, 5, 12]


def test_local_library_picks_by_tags_and_never_repeats(tmp_path):
    clips = [
        {"file": "sea.mp4", "tags": "sea water", "shows_product": False},
        {"file": "hill.mp4", "tags": "green hill", "shows_product": False},
    ]
    (tmp_path / "library.json").write_text(json.dumps(clips))
    library = LocalLibrary(tmp_path)

    def fetch(used):
        return library.fetch(ClipRequest(shot(), 3, "9:16", None, frozenset(used))).source

    assert fetch([]) == "sea.mp4"
    assert fetch(["sea.mp4"]) == "hill.mp4"
    with pytest.raises(NoFootage):
        fetch(["sea.mp4", "hill.mp4"])


def test_pixabay_prefers_vertical_clips_and_caches_the_search(settings, request_):
    def hit(id, width, height, duration):
        video = {"url": f"https://cdn.test/{id}.mp4", "width": width, "height": height}
        page = f"https://pixabay.com/videos/id-{id}/"
        base = {"id": id, "duration": duration, "user": "ana", "pageURL": page}
        return base | {"videos": {"medium": video}}

    searches = []

    def answer(request):
        if request.url.host == "cdn.test":
            return httpx.Response(200, content=request.url.path.encode())
        searches.append(request)
        hits = [hit(1, 1920, 1080, 10), hit(2, 1080, 1920, 10), hit(3, 1080, 1920, 2)]
        return httpx.Response(200, json={"hits": hits})

    settings.pixabay_api_key = "key"
    cache = AssetCache(settings.runs_dir / "cache")
    pixabay = Pixabay(settings, cache, httpx.MockTransport(answer))
    clip = pixabay.fetch(request_)
    pixabay.fetch(request_)
    assert clip.source == "pixabay-2"  # 1 is landscape and 3 is too short
    assert clip.credit == "ana on Pixabay, https://pixabay.com/videos/id-2/"
    assert len(searches) == 1


def test_elevenlabs(settings, budget, db, tmp_path):
    def answer(request):
        assert request.headers["xi-api-key"] == "key"
        assert request.url.path == "/v1/text-to-speech/george/with-timestamps"
        text = json.loads(request.content)["text"]
        return httpx.Response(
            200,
            json={
                "audio_base64": base64.b64encode(b"\0\0" * 24_000).decode(),
                "alignment": {
                    "characters": list(text),
                    "character_start_times_seconds": [i / 10 for i in range(len(text))],
                    "character_end_times_seconds": [(i + 1) / 10 for i in range(len(text))],
                },
            },
        )

    settings.elevenlabs_api_key = "key"
    voice = ElevenLabs(settings, budget, httpx.MockTransport(answer))
    words = voice.speak("Hello you", "george", "en", tmp_path / "x.wav")
    assert [w.text for w in words] == ["Hello", "you"]
    assert wav_duration(tmp_path / "x.wav") == 1.0
    assert db.spent("job") == pytest.approx(9 * 0.04 / 1000)


def claude(replies):
    """The real SDK client on top of canned HTTP responses."""
    sent = []

    def answer(request):
        sent.append(json.loads(request.content))
        script, stop_reason = replies.pop(0)
        return httpx2.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": "claude-opus-5-6",
                "stop_reason": stop_reason,
                "stop_sequence": None,
                "content": [{"type": "text", "text": script}] if script else [],
                "usage": {"input_tokens": 1000, "output_tokens": 500},
            },
        )

    http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(answer))
    return anthropic.Anthropic(api_key="key", http_client=http), sent


def test_script_from_claude(spec, script, settings, budget, db):
    client, sent = claude([(script.model_dump_json(), "end_turn")])
    assert write_script(spec, settings, budget, client) == script
    assert db.spent("job") == pytest.approx(0.014)
    assert "Saltline" in sent[0]["messages"][0]["content"]


def test_claude_gets_one_chance_to_fix_the_script(spec, script, settings, budget):
    short = script.model_copy(update={"hooks": script.hooks[:1]})
    client, sent = claude(
        [(short.model_dump_json(), "end_turn"), (script.model_dump_json(), "end_turn")]
    )
    assert write_script(spec, settings, budget, client) == script
    assert "1 hooks and the brief asks for 2" in sent[1]["messages"][0]["content"]


def test_refusal_is_an_error(spec, settings, budget):
    client, _ = claude([(None, "refusal")])
    with pytest.raises(ScriptError, match="refusal"):
        write_script(spec, settings, budget, client)


def test_script_checks(spec, script):
    assert check_script(script, spec) is None
    assert "words long" in check_script(script, spec.model_copy(update={"duration_s": 40}))
    hidden = script.model_copy(update={"body": [shot()], "cta": shot()})
    assert "never in frame" in check_script(hidden, spec)


def test_example_scripts_fit_their_briefs():
    from brief_to_ad.briefs import load_brief, load_sheet
    from brief_to_ad.models import Script

    folder = Path(__file__).parent.parent / "examples" / "saltline"
    for spec in [load_brief(folder / "brief.json"), *load_sheet(folder / "briefs.csv")]:
        path = folder.parent.parent / spec.script
        assert check_script(Script.model_validate_json(path.read_text()), spec) is None, spec.id
