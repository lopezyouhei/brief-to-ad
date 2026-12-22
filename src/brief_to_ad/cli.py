import time
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from brief_to_ad.briefs import load_brief, load_sheet
from brief_to_ad.config import Settings
from brief_to_ad.models import JobStatus, QAReport, StepName
from brief_to_ad.pipeline import NotReady, Pipeline

app = typer.Typer(no_args_is_help=True, help="Turn ad briefs into finished video ads.")

Brief = Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="A brief as JSON")]


def fail(message: str) -> typer.Exit:
    typer.secho(message, fg="red", err=True)
    return typer.Exit(1)


def read(load, path: Path):
    try:
        return load(path)
    except ValidationError as error:
        problems = [f"  {'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()]
        raise fail("\n".join([f"{path} has problems:", *problems])) from None


def show_step(name: str, seconds: float | None) -> None:
    typer.echo(f"  {name:<10}" + ("unchanged" if seconds is None else f"{seconds:6.1f} s"))


def show_report(report: QAReport) -> None:
    for variant, result in report.variants.items():
        typer.secho(
            f"\n{variant}: {'passed' if result.passed else 'FAILED'}",
            fg="green" if result.passed else "red",
        )
        for check in result.checks:
            line = f"  {'ok ' if check.passed else 'BAD'} {check.name:<15} {check.value}"
            typer.echo(line if check.passed else f"{line}, wanted {check.limit}. {check.detail}")


def report_of(pipeline: Pipeline, job_id: str) -> QAReport | None:
    row = pipeline.db.step(job_id, StepName.QA)
    return row and QAReport.model_validate_json(row["output"])


@app.command()
def validate(brief: Brief) -> None:
    """Check a brief without running it."""
    typer.echo(read(load_brief, brief).model_dump_json(indent=2))


@app.command()
def run(brief: Brief) -> None:
    """Make the ads for one brief. Run it again after a change and only the affected steps rerun."""
    spec = read(load_brief, brief)
    pipeline = Pipeline(Settings(), on_step=show_step)
    pipeline.submit(spec)
    typer.echo(spec.id)
    try:
        status = pipeline.run(spec.id)
    except Exception as error:
        raise fail(f"{type(error).__name__}: {error}") from None
    show_report(report_of(pipeline, spec.id))
    typer.echo(
        f"\nCost ${pipeline.db.spent(spec.id):.2f}. Files in {pipeline.settings.runs_dir / spec.id}"
    )
    if status is JobStatus.AWAITING_APPROVAL:
        typer.echo(f"Watch them, then: brief-to-ad approve {spec.id}")


@app.command()
def batch(
    sheet: Annotated[Path, typer.Argument(exists=True, help="CSV, one brief per row")],
) -> None:
    """Make the ads for every row of a CSV. One bad row doesn't stop the others."""
    specs = read(load_sheet, sheet)
    pipeline = Pipeline(Settings())
    failed = 0
    typer.echo(f"{'job':<28}{'status':<20}{'variants':<10}{'seconds':>8}{'cost':>8}")
    for spec in specs:
        pipeline.submit(spec)
        started = time.perf_counter()
        note = ""
        try:
            status = pipeline.run(spec.id)
        except Exception as error:
            status, note = JobStatus.FAILED, f"  {type(error).__name__}: {error}"
        failed += status in (JobStatus.FAILED, JobStatus.REJECTED)
        report = report_of(pipeline, spec.id) if status is not JobStatus.FAILED else None
        passed = f"{len(report.passing())}/{len(report.variants)}" if report else "-"
        typer.echo(
            f"{spec.id:<28}{status:<20}{passed:<10}{time.perf_counter() - started:>8.1f}"
            f"{pipeline.db.spent(spec.id):>7.2f}${note}"
        )
    if failed:
        raise fail(f"{failed} of {len(specs)} jobs need a look")


@app.command()
def status(job_id: Annotated[str | None, typer.Argument()] = None) -> None:
    """List all jobs, or show one with its QA report."""
    pipeline = Pipeline(Settings())
    if job_id is None:
        for job in pipeline.db.jobs():
            typer.echo(f"{job['id']:<28}{job['status']:<20}${pipeline.db.spent(job['id']):.2f}")
        return
    job = pipeline.db.job(job_id)
    if job is None:
        raise fail(f"No job called {job_id}")
    typer.echo(f"{job_id}: {job['status']}{': ' + job['error'] if job['error'] else ''}")
    if report := report_of(pipeline, job_id):
        show_report(report)


@app.command()
def approve(
    job_id: str,
    variant: Annotated[list[str] | None, typer.Option(help="Only this one, e.g. hook-2")] = None,
) -> None:
    """Publish a job's ads. Variants that failed QA are never published."""
    try:
        urls = Pipeline(Settings()).approve(job_id, variant)
    except (KeyError, NotReady) as error:
        raise fail(error.args[0]) from None
    for name, url in urls.items():
        typer.echo(f"{name}: {url}")


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Start the HTTP API that n8n talks to."""
    import uvicorn

    from brief_to_ad.api import create_app

    settings = Settings()
    if host != "127.0.0.1" and not settings.api_token:
        raise fail("Set API_TOKEN before listening on anything but 127.0.0.1")
    uvicorn.run(create_app(settings), host=host, port=port)


@app.command()
def youtube_login(client_secret: Annotated[Path, typer.Argument(exists=True)]) -> None:
    """Sign in to YouTube once, so approved ads can be uploaded."""
    from brief_to_ad.providers.publishers import youtube_login as login

    login(client_secret, Settings().youtube_token)
