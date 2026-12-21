"""SQLite job store and usage counters for the Codegeist backend.

Why SQLite: the demo server kept jobs and rate-limit counters in memory, so a restart
(or a crash loop under systemd Restart=on-failure) reset the daily cap
(docs/codegeist/JOB_API_NOTES.md, section d). Here both live on disk.

Counting rule: a job counts against the daily limits when it is ACCEPTED (queued), not when
it finishes, so a burst of requests cannot slip past the cap while earlier jobs are queued.
Days are UTC.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id              TEXT PRIMARY KEY,
    installation_id TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('queued','running','done','error','timeout')),
    request_json    TEXT NOT NULL,
    result_json     TEXT,
    error           TEXT,
    created_at      REAL NOT NULL,
    started_at      REAL,
    finished_at     REAL
);
CREATE INDEX IF NOT EXISTS jobs_status_created ON jobs (status, created_at);
CREATE TABLE IF NOT EXISTS usage (
    day             TEXT NOT NULL,
    installation_id TEXT NOT NULL,
    jobs            INTEGER NOT NULL,
    PRIMARY KEY (day, installation_id)
);
"""

TERMINAL = ("done", "error", "timeout")


@dataclass(frozen=True)
class Limits:
    per_installation_per_day: int = 5
    global_per_day: int = 40
    max_queued: int = 10


class LimitExceeded(Exception):
    """Raised by Store.enqueue; the message is safe to show to the caller."""


class Store:
    def __init__(self, path: str, limits: Limits, clock: Callable[[], float] = time.time):
        self.limits = limits
        self.clock = clock
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)

    def _day(self) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(self.clock()))

    # ------------------------------------------------------------ writes ----

    def enqueue(self, installation_id: str, request: dict) -> str:
        """Check every limit and insert the job atomically. Raises LimitExceeded."""
        day = self._day()
        with self._lock:
            db = self._db
            db.execute("BEGIN IMMEDIATE")
            try:
                mine = db.execute("SELECT jobs FROM usage WHERE day=? AND installation_id=?",
                                  (day, installation_id)).fetchone()
                total = db.execute("SELECT COALESCE(SUM(jobs),0) FROM usage WHERE day=?", (day,)).fetchone()[0]
                queued = db.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0]
                if mine and mine["jobs"] >= self.limits.per_installation_per_day:
                    raise LimitExceeded(f"daily limit reached for this installation "
                                        f"({self.limits.per_installation_per_day} analyses per UTC day)")
                if total >= self.limits.global_per_day:
                    raise LimitExceeded(f"the service's daily limit is reached "
                                        f"({self.limits.global_per_day} analyses per UTC day); try tomorrow")
                if queued >= self.limits.max_queued:
                    raise LimitExceeded("the queue is full; try again in a few minutes")
                job_id = secrets.token_urlsafe(12)
                db.execute("INSERT INTO jobs (id, installation_id, status, request_json, created_at) "
                           "VALUES (?, ?, 'queued', ?, ?)",
                           (job_id, installation_id, json.dumps(request), self.clock()))
                db.execute("INSERT INTO usage (day, installation_id, jobs) VALUES (?, ?, 1) "
                           "ON CONFLICT(day, installation_id) DO UPDATE SET jobs = jobs + 1",
                           (day, installation_id))
                db.execute("COMMIT")
                return job_id
            except BaseException:
                db.execute("ROLLBACK")
                raise

    def claim_next(self) -> Optional[dict]:
        """Oldest queued job -> running, or None."""
        with self._lock:
            db = self._db
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
            if row is None:
                db.execute("COMMIT")
                return None
            db.execute("UPDATE jobs SET status='running', started_at=? WHERE id=?", (self.clock(), row["id"]))
            db.execute("COMMIT")
            job = dict(row)
            job["request"] = json.loads(job.pop("request_json"))
            return job

    def finish(self, job_id: str, status: str, result: Optional[dict], error: Optional[str]) -> None:
        if status not in TERMINAL:
            raise ValueError(f"not a terminal status: {status}")
        with self._lock:
            self._db.execute("UPDATE jobs SET status=?, result_json=?, error=?, finished_at=? WHERE id=?",
                             (status, json.dumps(result) if result is not None else None, error,
                              self.clock(), job_id))

    def fail_interrupted(self) -> int:
        """At startup: a job left 'running' was killed with the previous process."""
        with self._lock:
            cur = self._db.execute("UPDATE jobs SET status='error', error=?, finished_at=? WHERE status='running'",
                                   ("the server restarted while this job was running; start it again",
                                    self.clock()))
            return cur.rowcount

    # ------------------------------------------------------------- reads ----

    def get(self, job_id: str, installation_id: str) -> Optional[dict]:
        """A job is visible only to the installation that created it."""
        with self._lock:
            row = self._db.execute("SELECT * FROM jobs WHERE id=? AND installation_id=?",
                                   (job_id, installation_id)).fetchone()
        if row is None:
            return None
        job = dict(row)
        job["request"] = json.loads(job.pop("request_json"))
        raw = job.pop("result_json")
        job["result"] = json.loads(raw) if raw is not None else None
        return job

    def latest_for_pr(self, repo_full_name: str, pr_id: int, installation_id: Optional[str]) -> Optional[dict]:
        """Most recent job for one PR. installation_id=None searches every installation: the Rovo
        agent is a different installation from the Bitbucket panel (public repositories only)."""
        with self._lock:
            if installation_id is None:
                rows = self._db.execute("SELECT id, installation_id, request_json FROM jobs "
                                        "ORDER BY created_at DESC LIMIT 1000").fetchall()
            else:
                rows = self._db.execute("SELECT id, installation_id, request_json FROM jobs WHERE installation_id=? "
                                        "ORDER BY created_at DESC LIMIT 200", (installation_id,)).fetchall()
        for row in rows:
            req = json.loads(row["request_json"])
            if req.get("repo_full_name") == repo_full_name and req.get("pr_id") == pr_id:
                return self.get(row["id"], row["installation_id"])
        return None

    def usage_today(self) -> dict:
        with self._lock:
            total = self._db.execute("SELECT COALESCE(SUM(jobs),0) FROM usage WHERE day=?",
                                     (self._day(),)).fetchone()[0]
            busy = self._db.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0]
        return {"jobs_today": total, "global_per_day": self.limits.global_per_day, "queued_or_running": busy}
