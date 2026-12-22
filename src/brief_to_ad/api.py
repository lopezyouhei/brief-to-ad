import logging
import secrets
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import ValidationError

from brief_to_ad.briefs import explain, from_row
from brief_to_ad.config import Settings
from brief_to_ad.models import JobSpec, JobStatus, QAReport, Renders, StepName
from brief_to_ad.pipeline import NotReady, Pipeline

log = logging.getLogger(__name__)


def create_app(settings: Settings, pipeline: Pipeline | None = None) -> FastAPI:
    pipeline = pipeline or Pipeline(settings)
    db = pipeline.db
    # One worker, because one render already uses every core.
    worker = ThreadPoolExecutor(max_workers=1)

    def work(job_id: str) -> None:
        try:
            pipeline.run(job_id)
        except Exception:
            log.exception("Job %s failed", job_id)  # the reason is also in the database

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        for status in (JobStatus.RUNNING, JobStatus.PENDING):  # left over from the last shutdown
            for job in db.jobs(status):
                worker.submit(work, job["id"])
        yield
        worker.shutdown(cancel_futures=True)

    def check_token(authorization: Annotated[str, Header()] = "") -> None:
        if settings.api_token and not secrets.compare_digest(
            authorization.encode(), f"Bearer {settings.api_token}".encode()
        ):
            raise HTTPException(401, "Missing or wrong token")

    app = FastAPI(title="brief-to-ad", lifespan=lifespan, dependencies=[Depends(check_token)])

    def find(job_id: str):
        job = db.job(job_id)
        if job is None:
            raise HTTPException(404, f"No job called {job_id}")
        return job

    @app.post("/jobs", status_code=202)
    def create_job(spec: JobSpec) -> dict:
        existing = db.job(spec.id)
        if existing and existing["status"] in (JobStatus.PENDING, JobStatus.RUNNING):
            raise HTTPException(409, f"{spec.id} is still {existing['status']}")
        pipeline.submit(spec)
        db.set_status(spec.id, JobStatus.PENDING)
        worker.submit(work, spec.id)
        return {"id": spec.id, "status": JobStatus.PENDING}

    @app.post("/jobs/from-row", status_code=202)
    def create_job_from_row(row: dict[str, Any]) -> dict:
        """The same as a line in the CSV: empty cells and extra columns are fine."""
        try:
            spec = from_row(row)
        except ValidationError as error:
            raise HTTPException(422, "; ".join(explain(error))) from None
        return create_job(spec)

    @app.get("/jobs/{job_id}")
    def get_job(job_id: str, request: Request) -> dict:
        job = find(job_id)
        result = {
            "id": job_id,
            "status": job["status"],
            "error": job["error"],
            "cost_usd": round(db.spent(job_id), 4),
            "variants": {},
        }
        row = db.step(job_id, StepName.QA)
        if row and job["status"] not in (JobStatus.PENDING, JobStatus.RUNNING, JobStatus.FAILED):
            report = QAReport.model_validate_json(row["output"])
            for name, variant in report.variants.items():
                result["variants"][name] = {
                    "passed": variant.passed,
                    "problems": [check.name for check in variant.checks if not check.passed],
                    "video": str(request.url_for("get_video", job_id=job_id, variant=name)),
                }
        return result

    @app.get("/jobs/{job_id}/videos/{variant}")
    def get_video(job_id: str, variant: str) -> FileResponse:
        find(job_id)
        row = db.step(job_id, StepName.ASSEMBLE)
        videos = Renders.model_validate_json(row["output"]).videos if row else {}
        if variant not in videos or not videos[variant].exists():
            raise HTTPException(404, f"{job_id} has no video {variant}")
        return FileResponse(videos[variant], filename=f"{job_id}-{variant}.mp4")

    @app.post("/jobs/{job_id}/approve")
    def approve(
        job_id: str, variants: Annotated[list[str] | None, Body(embed=True)] = None
    ) -> dict:
        find(job_id)
        try:
            return {"id": job_id, "urls": pipeline.approve(job_id, variants)}
        except NotReady as error:
            raise HTTPException(409, str(error)) from None

    return app
