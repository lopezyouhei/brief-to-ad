import pytest

from brief_to_ad.models import (
    Beat,
    Captions,
    Check,
    Footage,
    JobStatus,
    QAReport,
    Renders,
    StepName,
    VariantReport,
    Voiceover,
)
from brief_to_ad.pipeline import NotReady, Pipeline
from brief_to_ad.steps import Step


class FakeSteps:
    """The real step graph with instant steps that count how often they run."""

    def __init__(self, script, failing=()):
        self.script = script
        self.failing = failing
        self.ran = []
        self.crash_in = None

    def step(self, name, make, **reads):
        def run(ctx):
            if self.crash_in == name:
                raise RuntimeError("power cut")
            self.ran.append(name.value)
            return make(ctx)

        return Step(name, run, **reads)

    def renders(self, ctx):
        videos = {}
        for name in ("hook-1", "hook-2"):
            videos[name] = ctx.folder / f"{name}.mp4"
            videos[name].write_text(f"{name} for {ctx.spec.cta}")
        return Renders(videos=videos)

    def report(self, ctx):
        def result(name):
            passed = name not in self.failing
            return VariantReport(checks=[Check(name="x", passed=passed, value=0, limit="")])

        return QAReport(variants={name: result(name) for name in ("hook-1", "hook-2")})

    def all(self):
        s = StepName
        beat = Beat(shot_id="cta", start=0, end=1, voice_at=0)
        return [
            self.step(s.SCRIPT, lambda ctx: self.script, spec=("key_message",)),
            self.step(s.TTS, lambda ctx: Voiceover(lines={}), needs=(s.SCRIPT,)),
            self.step(s.CLIPS, lambda ctx: Footage(clips={}), needs=(s.TTS,), spec=("aspect",)),
            self.step(
                s.CAPTIONS,
                lambda ctx: Captions(timelines={"hook-1": [beat]}, files={}),
                needs=(s.TTS,),
            ),
            self.step(s.ASSEMBLE, self.renders, needs=(s.CLIPS, s.CAPTIONS), spec=("cta",)),
            self.step(s.QA, self.report, needs=(s.ASSEMBLE,)),
        ]


@pytest.fixture
def steps(script):
    return FakeSteps(script)


@pytest.fixture
def pipeline(settings, steps, spec):
    pipeline = Pipeline(settings, steps.all())
    pipeline.submit(spec)
    return pipeline


ALL = ["script", "tts", "clips", "captions", "assemble", "qa"]


def test_second_run_does_nothing(pipeline, steps):
    assert pipeline.run("job") is JobStatus.AWAITING_APPROVAL
    assert steps.ran == ALL
    pipeline.run("job")
    assert steps.ran == ALL


def test_only_steps_that_read_the_change_run_again(pipeline, steps, spec):
    pipeline.run("job")
    steps.ran.clear()
    pipeline.submit(spec.model_copy(update={"cta": "Buy now"}))
    pipeline.run("job")
    assert steps.ran == ["assemble", "qa"]


def test_same_output_stops_the_chain(pipeline, steps, spec):
    # The script step reruns, but writes the same script, so nothing after it has to.
    pipeline.run("job")
    steps.ran.clear()
    pipeline.submit(spec.model_copy(update={"key_message": "Something else"}))
    pipeline.run("job")
    assert steps.ran == ["script"]


def test_crash_resumes_at_the_failed_step(pipeline, steps):
    steps.crash_in = StepName.ASSEMBLE
    with pytest.raises(RuntimeError):
        pipeline.run("job")
    job = pipeline.db.job("job")
    assert (job["status"], job["error"]) == ("failed", "RuntimeError: power cut")

    steps.crash_in = None
    steps.ran.clear()
    pipeline.run("job")
    assert steps.ran == ["assemble", "qa"]


def test_deleted_video_is_rendered_again(pipeline, steps, settings):
    pipeline.run("job")
    steps.ran.clear()
    (settings.runs_dir / "job" / "hook-1.mp4").unlink()
    pipeline.run("job")
    assert steps.ran == ["assemble"]


def test_nothing_is_published_without_approval(pipeline, settings):
    pipeline.run("job")
    assert not (settings.runs_dir / "published").exists()


def test_approving_twice_publishes_once(pipeline, settings):
    pipeline.run("job")
    urls = pipeline.approve("job")
    assert set(urls) == {"hook-1", "hook-2"}
    published = settings.runs_dir / "published" / "job-hook-1.mp4"
    published.unlink()
    assert pipeline.approve("job") == urls
    assert not published.exists()
    assert pipeline.run("job") is JobStatus.DONE


def test_changed_ad_needs_a_new_approval(pipeline, spec):
    pipeline.run("job")
    pipeline.approve("job")
    pipeline.submit(spec.model_copy(update={"cta": "Buy now"}))
    with pytest.raises(NotReady):
        pipeline.approve("job")
    assert pipeline.run("job") is JobStatus.AWAITING_APPROVAL


def test_variant_that_failed_qa_cannot_be_published(pipeline, steps):
    steps.failing = ("hook-2",)
    assert pipeline.run("job") is JobStatus.AWAITING_APPROVAL
    with pytest.raises(NotReady, match="hook-2 did not pass"):
        pipeline.approve("job", ["hook-2"])
    assert set(pipeline.approve("job")) == {"hook-1"}


def test_job_is_rejected_when_every_variant_fails(pipeline, steps):
    steps.failing = ("hook-1", "hook-2")
    assert pipeline.run("job") is JobStatus.REJECTED
    with pytest.raises(NotReady):
        pipeline.approve("job")
