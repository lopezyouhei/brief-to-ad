import json
import time
from collections.abc import Callable
from operator import attrgetter

from brief_to_ad.budget import Budget
from brief_to_ad.config import Settings
from brief_to_ad.db import Database
from brief_to_ad.hashing import fingerprint
from brief_to_ad.models import JobSpec, JobStatus
from brief_to_ad.providers.publishers import get_publisher
from brief_to_ad.steps import STEPS, Step
from brief_to_ad.steps.context import OUTPUTS, Context


class NotReady(RuntimeError):
    pass


class Pipeline:
    def __init__(
        self,
        settings: Settings,
        steps: list[Step] = STEPS,
        on_step: Callable[[str, float | None], None] = lambda name, seconds: None,
    ):
        """`on_step` is called after each step with its time in seconds, or None if skipped."""
        self.settings = settings
        self.steps = steps
        self.on_step = on_step
        self.db = Database(settings.runs_dir / "jobs.db")

    def submit(self, spec: JobSpec) -> None:
        self.db.save_job(spec)

    def run(self, job_id: str) -> JobStatus:
        """Bring a job up to date. Steps whose inputs haven't changed are skipped."""
        ctx = self.context(job_id)
        self.db.set_status(job_id, JobStatus.RUNNING)
        try:
            for step in self.steps:
                self.on_step(step.name, self.run_step(step, ctx))
        except Exception as error:
            self.db.set_status(job_id, JobStatus.FAILED, f"{type(error).__name__}: {error}")
            raise
        status = self.finish(ctx)
        self.db.set_status(job_id, status)
        return status

    def finish(self, ctx: Context) -> JobStatus:
        approved = self.db.job(ctx.spec.id)["approved"]
        if not ctx.report.passing():
            return JobStatus.REJECTED
        if approved and all(self.published_url(ctx, name) for name in json.loads(approved)):
            return JobStatus.DONE
        # New renders need a new look, whatever was approved before.
        self.db.clear_approval(ctx.spec.id)
        return JobStatus.AWAITING_APPROVAL

    def run_step(self, step: Step, ctx: Context) -> float | None:
        wanted = self.step_fingerprint(step, ctx)
        if output := self.stored_output(step, ctx, wanted):
            ctx.outputs[step.name] = output
            return None
        started = time.perf_counter()
        output = step.run(ctx)
        seconds = time.perf_counter() - started
        ctx.outputs[step.name] = output
        self.db.save_step(
            ctx.spec.id,
            step.name,
            wanted,
            output.model_dump_json(),
            fingerprint(output),
            seconds,
        )
        return seconds

    def step_fingerprint(self, step: Step, ctx: Context) -> str:
        return fingerprint(
            {
                "step": step.name,
                "version": step.version,
                "spec": {name: getattr(ctx.spec, name) for name in step.spec},
                "files": {name: self.assets(getattr(ctx.spec, name)) for name in step.files},
                "settings": {name: attrgetter(name)(self.settings) for name in step.settings},
                "needs": {name: ctx.outputs[name] for name in step.needs},
            }
        )

    def assets(self, value):
        paths = value if isinstance(value, list) else [value] if value else []
        return [self.settings.asset(path) for path in paths]

    def stored_output(self, step: Step, ctx: Context, wanted: str):
        row = self.db.step(ctx.spec.id, step.name)
        if row is None or row["fingerprint"] != wanted:
            return None
        output = OUTPUTS[step.name].model_validate_json(row["output"])
        try:
            intact = fingerprint(output) == row["output_digest"]
        except FileNotFoundError:
            intact = False
        return output if intact else None

    def approve(self, job_id: str, variants: list[str] | None = None) -> dict[str, str]:
        """Publish the variants that passed QA, or only the ones named. Safe to call twice."""
        ctx = self.context(job_id)
        status = self.db.job(job_id)["status"]
        if status not in (JobStatus.AWAITING_APPROVAL, JobStatus.DONE):
            raise NotReady(f"{job_id} is {status}, so there is nothing to approve")
        for step in self.steps:
            output = self.stored_output(step, ctx, self.step_fingerprint(step, ctx))
            if output is None:
                raise NotReady(f"{job_id} has changed since QA. Run it again first.")
            ctx.outputs[step.name] = output

        passing = ctx.report.passing()
        variants = variants or passing
        if blocked := [name for name in variants if name not in passing]:
            raise NotReady(f"{', '.join(blocked)} did not pass QA")

        self.db.approve(job_id, variants)
        publisher = get_publisher(self.settings)
        urls = {}
        for name in variants:
            urls[name] = self.published_url(ctx, name)
            if urls[name] is None:
                video = ctx.renders.videos[name]
                urls[name] = publisher.publish(video, name, ctx.spec, ctx.script)
                self.db.save_publication(self.publication_key(ctx, name), urls[name])
        self.db.set_status(job_id, JobStatus.DONE)
        return urls

    def published_url(self, ctx: Context, variant: str) -> str | None:
        if variant not in ctx.renders.videos:
            return None
        return self.db.published_url(self.publication_key(ctx, variant))

    def publication_key(self, ctx: Context, variant: str) -> str:
        return fingerprint([ctx.spec.id, self.settings.publisher, ctx.renders.videos[variant]])

    def context(self, job_id: str) -> Context:
        row = self.db.job(job_id)
        if row is None:
            raise KeyError(f"No job called {job_id}")
        budget = Budget(
            self.db, job_id, self.settings.job_budget_usd, self.settings.monthly_budget_usd
        )
        return Context(JobSpec.model_validate_json(row["spec"]), self.settings, self.db, budget)
