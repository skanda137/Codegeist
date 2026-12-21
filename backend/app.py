"""HTTP API the Forge app calls. Run (from the repo root):

    uvicorn backend.app:create_app --factory --host 127.0.0.1 --port 8100

Endpoints (all but /healthz need the X-VTGA-Secret header):
    POST /jobs                      start an analysis of one pull request -> 202 {id, status}
    GET  /jobs/{id}?installation_id=   poll a job (visible only to the installation that made it)
    GET  /prs/latest?installation_id=&repo_full_name=&pr_id=   latest job for a PR (PR panel)
    GET  /public/prs/latest?repo_full_name=&pr_id=   same, any installation (Rovo agent; public repos only)
    GET  /healthz

Auth: the Forge app's backend function sends a shared secret (a Forge environment variable,
encrypted) in X-VTGA-Secret. The installation id comes from the Forge invocation context,
so per-installation limits cannot be set by the end user. Chosen over Forge Remote for
the first version: one mechanism, no JWT validation code (CODEGEIST_PLAN.md section 4).

Environment:
    VTGA_SHARED_SECRET   required, at least 32 characters
    VTGA_GENERATOR       required: llm | stub (stub = offline canned tests, development only)
    VTGA_DB              SQLite path (default /var/lib/vtga/jobs.sqlite3)
    VTGA_RUNS_DIR        per-job scratch dirs (default /tmp/vtga-backend-runs)
    VTGA_PER_INSTALLATION_PER_DAY, VTGA_GLOBAL_PER_DAY, VTGA_MAX_QUEUED, VTGA_MAX_GAPS
    VTGA_MUTANTS_PER_GAP mutants per verified test for its mutation score (default 6, 0 = off)
    TOKEN_FACTORY_*      for VTGA_GENERATOR=llm
"""

from __future__ import annotations

import hmac
import os
import threading
import time
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from backend.bitbucket import FULL_NAME_RE, SHA_RE
from backend.runner import KEY_ENV, RunnerConfig, StageFn, default_stage, run_job
from backend.store import LimitExceeded, Limits, Store

REPO_ROOT = Path(__file__).resolve().parent.parent
LLM_LOG_RETENTION_DAYS = 14  # raw replies contain code from the analysed repos; keep them briefly
INSTALLATION_RE = r"^[A-Za-z0-9:/._{}-]{1,200}$"   # Forge installation ids are ARIs, e.g. ari:cloud:...
MAX_DIFF_CHARS = 500_000

SECURITY_HEADERS = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                    "Cache-Control": "no-store", "Content-Security-Policy": "default-src 'none'"}


class JobRequest(BaseModel):
    """The only fields a request may carry (extra fields -> 422). None of them is a URL."""
    model_config = ConfigDict(extra="forbid")
    installation_id: str = Field(pattern=INSTALLATION_RE)
    repo_full_name: str = Field(pattern=FULL_NAME_RE.pattern, max_length=125)
    pr_id: int = Field(ge=1, le=10_000_000)
    head_sha: str = Field(pattern=SHA_RE.pattern)
    diff: str = Field(min_length=1, max_length=MAX_DIFF_CHARS)


class Settings:
    def __init__(self, secret: str, db_path: str, limits: Limits, runner: RunnerConfig):
        if len(secret) < 32:
            raise ValueError("VTGA_SHARED_SECRET must be at least 32 characters")
        self.secret = secret
        self.db_path = db_path
        self.limits = limits
        self.runner = runner

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        for name in ("VTGA_SHARED_SECRET", "VTGA_GENERATOR"):
            if not env.get(name):
                raise RuntimeError(f"{name} is not set")
        runner = RunnerConfig(
            repo_root=REPO_ROOT,
            runs_dir=Path(env.get("VTGA_RUNS_DIR", "/tmp/vtga-backend-runs")),
            generator=env["VTGA_GENERATOR"],
            max_gaps=int(env.get("VTGA_MAX_GAPS", "5")),
            mutants_per_gap=int(env.get("VTGA_MUTANTS_PER_GAP", "6")),
            api_key=env.get(KEY_ENV) or None,
            passthrough_env={k: v for k, v in env.items() if k.startswith("TOKEN_FACTORY_") and k != KEY_ENV},
        )
        limits = Limits(per_installation_per_day=int(env.get("VTGA_PER_INSTALLATION_PER_DAY", "5")),
                        global_per_day=int(env.get("VTGA_GLOBAL_PER_DAY", "40")),
                        max_queued=int(env.get("VTGA_MAX_QUEUED", "10")))
        return cls(env["VTGA_SHARED_SECRET"], env.get("VTGA_DB", "/var/lib/vtga/jobs.sqlite3"), limits, runner)


class Worker:
    """One job at a time, oldest first. Woken when a job is queued."""

    def __init__(self, store: Store, runner: RunnerConfig, stage: StageFn):
        self.store, self.runner, self.stage = store, runner, stage
        self._wake = threading.Event()

    def run_once(self) -> bool:
        job = self.store.claim_next()
        if job is None:
            return False
        status, result, error = run_job(self.runner, job["id"], job["request"], self.stage)
        self.store.finish(job["id"], status, result, error)
        return True

    def notify(self) -> None:
        self._wake.set()

    def loop(self) -> None:
        while True:
            while self.run_once():
                pass
            self._wake.wait(timeout=30)
            self._wake.clear()


def public_view(job: dict) -> dict:
    req = job["request"]
    return {"id": job["id"], "status": job["status"], "repo_full_name": req["repo_full_name"],
            "pr_id": req["pr_id"], "head_sha": req["head_sha"], "created_at": job["created_at"],
            "started_at": job["started_at"], "finished_at": job["finished_at"],
            "result": job["result"], "error": job["error"]}


def purge_old_logs(log_dir: Path, days: int, now: Optional[float] = None) -> int:
    """Delete *.jsonl files in log_dir last written more than `days` ago. Returns how many."""
    cutoff = (now if now is not None else time.time()) - days * 86400
    removed = 0
    for f in log_dir.glob("*.jsonl"):
        if f.stat().st_mtime < cutoff:
            f.unlink()
            removed += 1
    return removed


def create_app(settings: Optional[Settings] = None, stage: StageFn = default_stage,
               start_worker: bool = True) -> FastAPI:
    settings = settings or Settings.from_env()
    Path(settings.db_path).parent.mkdir(parents=True, exist_ok=True)
    settings.runner.runs_dir.mkdir(parents=True, exist_ok=True)
    # Raw model replies go next to the job store (the state dir), kept LLM_LOG_RETENTION_DAYS.
    log_dir = Path(settings.db_path).parent / "llm-log"
    log_dir.mkdir(exist_ok=True)
    purge_old_logs(log_dir, LLM_LOG_RETENTION_DAYS)
    settings.runner.llm_log_dir = log_dir
    # Code under test must not see other jobs or model replies: the sandbox ro-binds /.
    settings.runner.hidden_paths = [Path(settings.db_path).parent, log_dir]
    store = Store(settings.db_path, settings.limits)
    store.fail_interrupted()
    worker = Worker(store, settings.runner, stage)

    app = FastAPI(title="Verified Test-Gap Agent backend", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store, app.state.worker = store, worker
    if start_worker:
        threading.Thread(target=worker.loop, daemon=True, name="vtga-worker").start()

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        return response

    def require_secret(x_vtga_secret: str = Header(default="")) -> None:
        if not hmac.compare_digest(x_vtga_secret.encode(), settings.secret.encode()):
            raise HTTPException(status_code=401, detail="unauthorized")

    @app.post("/jobs", dependencies=[Depends(require_secret)])
    def start(body: JobRequest) -> JSONResponse:
        try:
            job_id = store.enqueue(body.installation_id, body.model_dump())
        except LimitExceeded as exc:
            return JSONResponse({"detail": str(exc)}, status_code=429)
        worker.notify()
        return JSONResponse({"id": job_id, "status": "queued"}, status_code=202)

    @app.get("/jobs/{job_id}", dependencies=[Depends(require_secret)])
    def poll(job_id: str, installation_id: str = Query(pattern=INSTALLATION_RE)) -> dict:
        job = store.get(job_id, installation_id)
        if job is None:
            raise HTTPException(status_code=404, detail="unknown job")
        return public_view(job)

    @app.get("/prs/latest", dependencies=[Depends(require_secret)])
    def latest(installation_id: str = Query(pattern=INSTALLATION_RE),
               repo_full_name: str = Query(pattern=FULL_NAME_RE.pattern),
               pr_id: int = Query(ge=1)) -> dict:
        job = store.latest_for_pr(repo_full_name, pr_id, installation_id)
        if job is None:
            raise HTTPException(status_code=404, detail="this pull request has not been analysed")
        return public_view(job)

    @app.get("/public/prs/latest", dependencies=[Depends(require_secret)])
    def latest_any_installation(repo_full_name: str = Query(pattern=FULL_NAME_RE.pattern),
                                pr_id: int = Query(ge=1)) -> dict:
        """For the Rovo agent, which is installed on the Atlassian site, not the Bitbucket workspace.
        Safe only because the backend accepts public repositories only: the analysis is derived
        from public code. Remove this endpoint before supporting private repositories."""
        job = store.latest_for_pr(repo_full_name, pr_id, None)
        if job is None:
            raise HTTPException(status_code=404, detail="this pull request has not been analysed")
        return public_view(job)

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True, "generator": settings.runner.generator, **store.usage_today()}

    return app
