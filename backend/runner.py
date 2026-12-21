"""Runs one job: stage the repo on the host, then run cli.py in a child process.

cli.py runs every repository and test command inside the bubblewrap sandbox
(LocalSandboxClient, network off for test execution). This module never runs repository
code itself. The argv is built only from validated job fields and server-generated paths.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from backend import bitbucket
from demo.core import kill_session  # SIGKILLs the whole session cli.py started (bwrap chain included)

KEY_ENV = "TOKEN_FACTORY_API_KEY"
_SAFE_PATH_RE = re.compile(r"^[A-Za-z0-9_./-]+$")  # runs dir reaches the pipeline's shell commands


@dataclass
class RunnerConfig:
    repo_root: Path
    runs_dir: Path
    generator: str                      # "llm" (Nemotron on Token Factory) or "stub" (offline tests)
    python: str = sys.executable
    max_attempts: int = 3
    max_gaps: int = 5                   # gaps that may call the model, per job
    mutants_per_gap: int = 6            # mutation score per verified test (cli.py --mutants); 0 = off
    job_timeout: int = 600
    api_key: Optional[str] = field(default=None, repr=False)
    passthrough_env: dict = field(default_factory=dict, repr=False)
    hidden_paths: list = field(default_factory=list)  # shown empty in the sandbox (cli.py --hide-path); set by create_app
    llm_log_dir: Optional[Path] = None  # raw model replies (generator.py VTGA_LLM_LOG_DIR); set by create_app

    def __post_init__(self):
        if self.generator not in ("llm", "stub"):
            raise ValueError(f"generator must be 'llm' or 'stub', got {self.generator!r}")
        if self.generator == "llm" and not self.api_key:
            raise ValueError(f"generator 'llm' needs {KEY_ENV} in the service environment")
        if not _SAFE_PATH_RE.match(str(self.runs_dir)):
            raise ValueError("runs dir contains characters unsafe for the pipeline's shell commands")

    @property
    def cli_path(self) -> Path:
        return self.repo_root / "files-c" / "section-c" / "cli.py"


def redact(text: str, cfg: RunnerConfig) -> str:
    if cfg.api_key and text:
        text = text.replace(cfg.api_key, "[redacted]")
    return text


def child_env(cfg: RunnerConfig) -> dict:
    env = {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "HOME": os.path.expanduser("~"),
           "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}
    env.update(cfg.passthrough_env)
    if cfg.llm_log_dir:
        env["VTGA_LLM_LOG_DIR"] = str(cfg.llm_log_dir)
    if cfg.api_key:
        env[KEY_ENV] = cfg.api_key
    return env


def build_argv(cfg: RunnerConfig, workdir: Path, staged: Path, head_sha: str) -> list:
    return [cfg.python, str(cfg.cli_path),
            "--repo-url", str(staged), "--ref", head_sha, "--diff-file", str(workdir / "pr.diff"),
            "--max-attempts", str(cfg.max_attempts), "--max-gaps", str(cfg.max_gaps),
            "--mutants", str(cfg.mutants_per_gap),
            # 60 s before the runner kills cli.py, so partial results are written, not lost.
            "--deadline", str(max(cfg.job_timeout - 60, 60)),
            "--generator", cfg.generator,
            *[a for p in cfg.hidden_paths for a in ("--hide-path", str(p))],
            "--sandbox-cwd", str(workdir / "sbx"), "--output", str(workdir / "report.md"),
            "--json-output", str(workdir / "result.json")]


def _tail(text: str, n: int = 3000) -> str:
    return text if len(text) <= n else "...[truncated]\n" + text[-n:]


StageFn = Callable[[str, str, Path], None]  # (full_name, head_sha, dest)


def default_stage(full_name: str, head_sha: str, dest: Path) -> None:
    bitbucket.stage_repo(full_name, head_sha, dest)


def run_job(cfg: RunnerConfig, job_id: str, request: dict, stage: StageFn = default_stage) -> tuple:
    """Returns (status, result, error), status in {"done", "error", "timeout"}. Never raises."""
    workdir = Path(cfg.runs_dir) / job_id
    try:
        (workdir / "sbx").mkdir(parents=True)
        staged = workdir / "sbx" / "pr_repo"
        stage(request["repo_full_name"], request["head_sha"], staged)
        (workdir / "pr.diff").write_text(request["diff"])
        argv = build_argv(cfg, workdir, staged, request["head_sha"])
        proc = subprocess.Popen(argv, cwd=cfg.repo_root, env=child_env(cfg), stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            out, err = proc.communicate(timeout=cfg.job_timeout)
        except subprocess.TimeoutExpired:
            kill_session(proc.pid)
            proc.communicate()
            return "timeout", None, f"stopped after {cfg.job_timeout} s"
        if proc.returncode != 0:
            return "error", None, redact(_tail(err or out or "no output").replace(str(workdir), "<job>"), cfg)
        # Show the repository's name, never the server's staging path.
        text = (workdir / "result.json").read_text().replace(str(staged), request["repo_full_name"])
        result = json.loads(redact(text, cfg))
        result["repo"] = request["repo_full_name"]
        return "done", result, None
    except bitbucket.StageError as exc:
        return "error", None, str(exc)
    except Exception as exc:  # noqa: BLE001 - a job must always end in a terminal state
        return "error", None, redact(f"{type(exc).__name__}: {exc}", cfg)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
