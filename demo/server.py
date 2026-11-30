"""FastAPI wiring for the public demo. All rules live in demo/core.py.

Run (from the repo root):  uvicorn demo.server:create_app --factory --host 0.0.0.0 --port 8000
Endpoints: GET /  |  GET /api/cases  |  POST /api/run  |  GET /api/run/<id>  |  GET /healthz
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from demo.core import Config, Runtime

PAGE = Path(__file__).resolve().parent / "static" / "index.html"

SECURITY_HEADERS = {
    # One inline script and one inline style, nothing from anywhere else, no framing.
    "Content-Security-Policy": ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class RunRequest(BaseModel):
    """The ONLY fields a request may carry. Extra fields are rejected with 422, so nothing
    else can reach the server's logic, let alone argv."""
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(max_length=100)
    mode: Literal["replay", "live"]


def render_page(cfg: Config) -> str:
    base = cfg.repo_url_public.rstrip("/")
    text = PAGE.read_text()
    if base.startswith(("https://", "http://")):
        evidence = f'<a href="{html.escape(base)}/tree/main/docs/evidence">eval reports</a>'
        limits = f'<a href="{html.escape(base)}/blob/main/README.md#limitations">Limitations</a>'
    else:  # no public repo URL configured: say where the files are instead of linking nowhere
        evidence = "eval reports (docs/evidence in the repository)"
        limits = "Limitations (README, Limitations section)"
    return text.replace("{{EVIDENCE_LINK}}", evidence).replace("{{LIMITATIONS_LINK}}", limits)


def create_app(cfg: Optional[Config] = None) -> FastAPI:
    cfg = cfg or Config.from_env()
    rt = Runtime(cfg)
    app = FastAPI(title="Verified Test-Gap Agent demo", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.runtime = rt
    page = render_page(cfg)

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        return response

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return page

    @app.get("/api/cases")
    def cases() -> list:
        return rt.case_summaries()

    @app.post("/api/run")
    def run(body: RunRequest, request: Request) -> JSONResponse:
        ip = request.client.host if request.client else "unknown"
        status, payload = rt.start(body.case_id, body.mode, ip)
        return JSONResponse(payload, status_code=status)

    @app.get("/api/run/{job_id}")
    def poll(job_id: str) -> dict:
        job = rt.get_job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="unknown run")
        return job

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True, "live_available": bool(cfg.api_key), "live_busy": rt.limiter.busy,
                "cases": len(rt.cases), "replays": sum(1 for c in rt.case_summaries() if c["replay"]["available"])}

    return app
