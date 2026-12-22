import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from brief_to_ad.models import JobSpec, JobStatus

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    spec TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT,
    approved TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS steps (
    job_id TEXT NOT NULL REFERENCES jobs(id),
    name TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    output TEXT NOT NULL,
    output_digest TEXT NOT NULL,
    seconds REAL NOT NULL,
    PRIMARY KEY (job_id, name)
);
CREATE TABLE IF NOT EXISTS costs (
    job_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    detail TEXT NOT NULL,
    usd REAL NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS generations (
    key TEXT PRIMARY KEY,
    request_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS publications (
    video_digest TEXT PRIMARY KEY,
    url TEXT NOT NULL
);
"""


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        # A connection per call: the API reads from request threads while the worker writes.
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def save_job(self, spec: JobSpec) -> None:
        """Add a job, or update its brief. A changed brief loses its approval."""
        with self.connect() as db:
            db.execute(
                """INSERT INTO jobs (id, spec, status) VALUES (?, ?, ?)
                   ON CONFLICT (id) DO UPDATE SET
                     approved = CASE WHEN spec = excluded.spec THEN approved END,
                     spec = excluded.spec, updated_at = CURRENT_TIMESTAMP""",
                (spec.id, spec.model_dump_json(), JobStatus.PENDING),
            )

    def job(self, job_id: str) -> sqlite3.Row | None:
        with self.connect() as db:
            return db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()

    def jobs(self, status: JobStatus | None = None) -> list[sqlite3.Row]:
        with self.connect() as db:
            return db.execute(
                "SELECT * FROM jobs WHERE ?1 IS NULL OR status = ?1 ORDER BY created_at, id",
                (status,),
            ).fetchall()

    def set_status(self, job_id: str, status: JobStatus, error: str | None = None) -> None:
        with self.connect() as db:
            db.execute(
                """UPDATE jobs SET status = ?, error = ?, updated_at = CURRENT_TIMESTAMP
                   WHERE id = ?""",
                (status, error, job_id),
            )

    def approve(self, job_id: str, variants: list[str]) -> None:
        with self.connect() as db:
            db.execute("UPDATE jobs SET approved = ? WHERE id = ?", (json.dumps(variants), job_id))

    def clear_approval(self, job_id: str) -> None:
        with self.connect() as db:
            db.execute("UPDATE jobs SET approved = NULL WHERE id = ?", (job_id,))

    def step(self, job_id: str, name: str) -> sqlite3.Row | None:
        with self.connect() as db:
            return db.execute(
                "SELECT * FROM steps WHERE job_id = ? AND name = ?", (job_id, name)
            ).fetchone()

    def save_step(
        self, job_id: str, name: str, fingerprint: str, output: str, digest: str, seconds: float
    ) -> None:
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO steps VALUES (?, ?, ?, ?, ?, ?)",
                (job_id, name, fingerprint, output, digest, seconds),
            )

    def add_cost(self, job_id: str, provider: str, detail: str, usd: float) -> None:
        with self.connect() as db:
            db.execute(
                "INSERT INTO costs (job_id, provider, detail, usd) VALUES (?, ?, ?, ?)",
                (job_id, provider, detail, usd),
            )

    def spent(self, job_id: str) -> float:
        with self.connect() as db:
            return db.execute(
                "SELECT COALESCE(SUM(usd), 0) FROM costs WHERE job_id = ?", (job_id,)
            ).fetchone()[0]

    def spent_this_month(self) -> float:
        with self.connect() as db:
            return db.execute(
                """SELECT COALESCE(SUM(usd), 0) FROM costs
                   WHERE created_at >= date('now', 'start of month')"""
            ).fetchone()[0]

    def pending_generation(self, key: str) -> str | None:
        with self.connect() as db:
            row = db.execute("SELECT request_id FROM generations WHERE key = ?", (key,)).fetchone()
        return row and row[0]

    def save_generation(self, key: str, request_id: str) -> None:
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO generations VALUES (?, ?)", (key, request_id))

    def forget_generation(self, key: str) -> None:
        with self.connect() as db:
            db.execute("DELETE FROM generations WHERE key = ?", (key,))

    def published_url(self, video_digest: str) -> str | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT url FROM publications WHERE video_digest = ?", (video_digest,)
            ).fetchone()
        return row and row[0]

    def save_publication(self, video_digest: str, url: str) -> None:
        with self.connect() as db:
            db.execute("INSERT INTO publications VALUES (?, ?)", (video_digest, url))
