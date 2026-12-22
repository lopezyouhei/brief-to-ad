import time

import pytest
from fastapi.testclient import TestClient

from brief_to_ad.api import create_app
from brief_to_ad.pipeline import Pipeline

from .test_pipeline import FakeSteps

BRIEF = {
    "id": "job",
    "product_name": "Saltline",
    "product_description": "Electrolyte sachets",
    "audience": "Runners",
    "key_message": "Salt matters",
    "cta": "Try it",
}


@pytest.fixture
def client(settings, script):
    pipeline = Pipeline(settings, FakeSteps(script, failing=("hook-2",)).all())
    with TestClient(create_app(settings, pipeline)) as client:
        yield client


def wait(client, headers=None):
    for _ in range(100):
        job = client.get("/jobs/job", headers=headers).json()
        if job["status"] not in ("pending", "running"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"still {job['status']}")


def test_job_from_brief_to_published(client):
    assert client.post("/jobs", json=BRIEF).status_code == 202
    job = wait(client)
    assert job["status"] == "awaiting_approval"
    assert job["variants"]["hook-2"]["problems"] == ["x"]
    assert client.get(job["variants"]["hook-1"]["video"]).status_code == 200

    urls = client.post("/jobs/job/approve").json()["urls"]
    assert set(urls) == {"hook-1"}
    assert client.get("/jobs/job").json()["status"] == "done"


def test_sheet_row(client):
    row = BRIEF | {"duration_s": 15, "aspect": "", "row_number": 2, "status": "ready"}
    assert client.post("/jobs/from-row", json=row).status_code == 202
    bad = client.post("/jobs/from-row", json=row | {"id": "other", "duration_s": 90})
    assert bad.status_code == 422
    assert "duration_s" in bad.json()["detail"]


def test_errors(client):
    assert client.post("/jobs", json=BRIEF | {"duration_s": 90}).status_code == 422
    assert client.get("/jobs/nope").status_code == 404
    client.post("/jobs", json=BRIEF)
    wait(client)
    blocked = client.post("/jobs/job/approve", json={"variants": ["hook-2"]})
    assert blocked.status_code == 409


def test_token(settings, script):
    settings.api_token = "secret"
    app = create_app(settings, Pipeline(settings, FakeSteps(script).all()))
    with TestClient(app) as client:
        assert client.get("/jobs/job").status_code == 401
        assert client.get("/jobs/job", headers={"Authorization": b"Bearer \xe9"}).status_code == 401
        allowed = client.get("/jobs/job", headers={"Authorization": "Bearer secret"})
        assert allowed.status_code == 404


def test_video_links_work_without_the_token(settings, script):
    settings.api_token = "secret"
    token = {"Authorization": "Bearer secret"}
    app = create_app(settings, Pipeline(settings, FakeSteps(script).all()))
    with TestClient(app) as client:
        client.post("/jobs", json=BRIEF, headers=token)
        link = wait(client, token)["variants"]["hook-1"]["video"]
        assert client.get(link).status_code == 200
        assert client.get(link.replace("hook-1", "hook-2")).status_code == 403
        assert client.get(link.split("?")[0]).status_code == 403


def test_unfinished_jobs_restart_with_the_server(settings, script, spec):
    pipeline = Pipeline(settings, FakeSteps(script).all())
    pipeline.submit(spec)
    with TestClient(create_app(settings, pipeline)) as client:
        assert wait(client)["status"] == "awaiting_approval"
