"""Core of the public demo: allowlist, argv construction, limits, replays and live jobs.

No FastAPI in here, so every rule below can be tested directly.

The rules that matter for a public endpoint:
  * The only thing a request chooses is WHICH allowlisted case to use (and replay vs live).
    The argv of the live subprocess is built from the allowlist entry plus server-generated
    paths. No request field ever reaches argv.
  * Live runs go through files-c/section-c/cli.py, which runs every repo and test command
    in the bwrap sandbox (LocalSandboxClient). It has no flag to turn the sandbox off.
  * Caps: one live job at a time, 3 live runs per IP per hour, 60 live runs per day in
    total, 300 s per job. When a cap is hit or the API key is unset the run falls back to a
    recorded replay and the response says so.
  * The API key lives only in the server's environment. It is passed to the cli subprocess
    and scrubbed from anything shown to the user.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

JOB_TIMEOUT_SECONDS = 300
LIVE_PER_IP_PER_HOUR = 3
LIVE_PER_DAY_TOTAL = 60
MAX_CASES = 6
CASE_KINDS = ("seeded", "pr", "constructed")
KEY_ENV = "TOKEN_FACTORY_API_KEY"

# Flags an allowlist entry may use, all of them cli.py flags. The server itself sets
# --sandbox-cwd, --output and --json-output, so those can never appear in the allowlist.
ALLOWED_FLAGS = ("--repo-url", "--ref", "--diff-file", "--changed-files", "--max-attempts", "--repo-path")
REQUIRED_FLAGS = ("--repo-url", "--ref", "--diff-file", "--changed-files")
PLACEHOLDERS = ("{repo_root}", "{seed_dir}")

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
_RAW_VALUE_RE = re.compile(r"^[A-Za-z0-9_./,:+=@{}-]{1,300}$")  # no spaces/quotes/shell metachars
_REF_RE = re.compile(r"^[A-Za-z0-9._/][A-Za-z0-9._/-]{0,99}$")
_REPO_PATH_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_SAFE_PATH_RE = re.compile(r"^[A-Za-z0-9_./-]+$")


class AllowlistError(ValueError):
    pass


@dataclass(frozen=True)
class Case:
    id: str
    label: str
    kind: str
    cli_args: tuple


def _validate_case(raw: dict) -> Case:
    if not isinstance(raw, dict):
        raise AllowlistError("each case must be an object")
    extra = set(raw) - {"id", "label", "kind", "cli_args"}
    if extra:
        raise AllowlistError(f"unknown keys in case: {sorted(extra)}")
    cid, label, kind, args = raw.get("id"), raw.get("label"), raw.get("kind"), raw.get("cli_args")
    if not isinstance(cid, str) or not _ID_RE.match(cid):
        raise AllowlistError(f"bad case id: {cid!r}")
    if not isinstance(label, str) or not (1 <= len(label) <= 120):
        raise AllowlistError(f"{cid}: label must be 1-120 characters")
    if kind not in CASE_KINDS:
        raise AllowlistError(f"{cid}: kind must be one of {CASE_KINDS}")
    if not isinstance(args, list) or not args or len(args) % 2 or not all(isinstance(a, str) for a in args):
        raise AllowlistError(f"{cid}: cli_args must be a non-empty list of flag/value strings")
    pairs = {}
    for flag, value in zip(args[0::2], args[1::2]):
        if flag in ("--sandbox", "--sandbox-cwd", "--output", "--json-output"):
            raise AllowlistError(f"{cid}: {flag} is set by the server and may not appear in the allowlist")
        if flag not in ALLOWED_FLAGS:
            raise AllowlistError(f"{cid}: flag {flag!r} is not allowed")
        if flag in pairs:
            raise AllowlistError(f"{cid}: flag {flag} given twice")
        if not _RAW_VALUE_RE.match(value):
            raise AllowlistError(f"{cid}: value for {flag} has characters that are not allowed")
        for token in re.findall(r"\{[^}]*\}", value):
            if token not in PLACEHOLDERS:
                raise AllowlistError(f"{cid}: unknown placeholder {token}")
        pairs[flag] = value
    for flag in REQUIRED_FLAGS:
        if flag not in pairs:
            raise AllowlistError(f"{cid}: missing {flag}")
    repo = pairs["--repo-url"]
    if "://" in repo or repo.startswith("git@"):
        raise AllowlistError(f"{cid}: --repo-url must be a local path: the sandbox has no network")
    if not _REF_RE.match(pairs["--ref"]):
        raise AllowlistError(f"{cid}: bad --ref")
    if "--max-attempts" in pairs and not (pairs["--max-attempts"].isdigit() and 1 <= int(pairs["--max-attempts"]) <= 5):
        raise AllowlistError(f"{cid}: --max-attempts must be 1-5")
    if "--repo-path" in pairs and not _REPO_PATH_RE.match(pairs["--repo-path"]):
        raise AllowlistError(f"{cid}: --repo-path must be a plain directory name")
    return Case(cid, label, kind, tuple(args))


def load_allowlist(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise AllowlistError(f"cannot read allowlist {path}: {exc}") from exc
    if not isinstance(data, dict) or set(data) - {"cases", "_comment"} or not isinstance(data.get("cases"), list):
        raise AllowlistError('allowlist must be {"cases": [...]}')
    if not (1 <= len(data["cases"]) <= MAX_CASES):
        raise AllowlistError(f"allowlist must have 1 to {MAX_CASES} cases")
    cases = {}
    for raw in data["cases"]:
        case = _validate_case(raw)
        if case.id in cases:
            raise AllowlistError(f"duplicate case id {case.id}")
        cases[case.id] = case
    return cases


@dataclass
class Config:
    repo_root: Path
    allowlist_path: Path
    replays_dir: Path
    cli_path: Path
    runs_dir: Path
    seed_dir: Path
    python: str = sys.executable
    repo_url_public: str = ""
    api_key: Optional[str] = field(default=None, repr=False)   # never printed
    passthrough_env: dict = field(default_factory=dict, repr=False)
    job_timeout: int = JOB_TIMEOUT_SECONDS
    per_ip_per_hour: int = LIVE_PER_IP_PER_HOUR
    per_day_total: int = LIVE_PER_DAY_TOTAL
    clock: Callable = time.time

    @classmethod
    def from_env(cls, repo_root: Optional[Path] = None) -> "Config":
        root = Path(os.environ.get("VTGA_REPO_ROOT") or repo_root or Path(__file__).resolve().parent.parent).resolve()
        env = os.environ
        return cls(
            repo_root=root,
            allowlist_path=Path(env.get("VTGA_ALLOWLIST", root / "demo" / "allowlist.json")),
            replays_dir=Path(env.get("VTGA_REPLAYS_DIR", root / "demo" / "replays")),
            cli_path=Path(env.get("VTGA_CLI", root / "files-c" / "section-c" / "cli.py")),
            runs_dir=Path(env.get("VTGA_RUNS_DIR", "/tmp/vtga-runs")),
            seed_dir=Path(env.get("VTGA_SEED_DIR", root / "demo" / "seed_out")),
            repo_url_public=env.get("VTGA_REPO_URL", ""),
            api_key=env.get(KEY_ENV) or None,
            passthrough_env={k: v for k, v in env.items() if k.startswith("TOKEN_FACTORY_") and k != KEY_ENV},
        )


# ---------------------------------------------------------------- argv ----

def substitute(value: str, cfg: Config) -> str:
    return value.replace("{repo_root}", str(cfg.repo_root)).replace("{seed_dir}", str(cfg.seed_dir))


def resolved_args(case: Case, cfg: Config) -> dict:
    """flag -> value with placeholders filled in (server-side values only)."""
    return {f: substitute(v, cfg) for f, v in zip(case.cli_args[0::2], case.cli_args[1::2])}


def case_files_ready(case: Case, cfg: Config) -> Optional[str]:
    """None if the case's repo and diff exist on this machine, else the reason they do not."""
    a = resolved_args(case, cfg)
    if not (Path(a["--repo-url"]) / ".git").exists() and not Path(a["--repo-url"]).joinpath("HEAD").exists():
        return "this case's repository has not been seeded on this server"
    if not Path(a["--diff-file"]).is_file():
        return "this case's diff file has not been seeded on this server"
    return None


def build_argv(case: Case, cfg: Config, workdir: Path, staged_repo: Path, json_output: bool) -> list:
    """argv for the live subprocess. Inputs: the allowlist entry, the config, and paths the
    server generated itself. Nothing from a request."""
    a = resolved_args(case, cfg)
    a["--repo-url"] = str(staged_repo)   # sandbox has no network and cannot see the seed dir
    argv = [cfg.python, str(cfg.cli_path)]
    for flag in ALLOWED_FLAGS:
        if flag in a:
            argv += [flag, a[flag]]
    argv += ["--sandbox-cwd", str(workdir / "sbx"), "--output", str(workdir / "report.md")]
    if json_output:
        argv += ["--json-output", str(workdir / "result.json")]
    return argv


def child_env(cfg: Config, workdir: Path) -> dict:
    # HOME stays the real one: the sandbox hides whatever $HOME points at, so pointing it at
    # the job dir would leave the service user's real home visible to generated tests.
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": os.path.expanduser("~"),
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    env.update(cfg.passthrough_env)
    if cfg.api_key:
        env[KEY_ENV] = cfg.api_key
    return env


def redact(text: str, cfg: Config) -> str:
    if cfg.api_key and text:
        text = text.replace(cfg.api_key, "[redacted]")
    return text


def _tail(text: str, n: int = 3000) -> str:
    return text if len(text) <= n else "...[truncated]\n" + text[-n:]


# -------------------------------------------------------------- limits ----

class LiveLimiter:
    """One live job at a time; N per IP per hour; M per day in total. Sliding windows."""

    def __init__(self, per_ip_per_hour: int, per_day_total: int, clock: Callable = time.time):
        self.per_ip_per_hour, self.per_day_total, self.clock = per_ip_per_hour, per_day_total, clock
        self._lock = threading.Lock()
        self._ip: dict = {}
        self._all: deque = deque()
        self._busy: Optional[str] = None

    @property
    def busy(self) -> bool:
        return self._busy is not None

    def try_reserve(self, ip: str, job_id: str) -> Optional[str]:
        """Reserve the single live slot. Returns None on success, else the reason it was refused."""
        with self._lock:
            now = self.clock()
            while self._all and now - self._all[0] >= 86400:
                self._all.popleft()
            hits = self._ip.get(ip, deque())
            while hits and now - hits[0] >= 3600:
                hits.popleft()
            if not hits:
                self._ip.pop(ip, None)
            if len(hits) >= self.per_ip_per_hour:
                return f"this address has used its {self.per_ip_per_hour} live runs for this hour"
            if len(self._all) >= self.per_day_total:
                return f"the demo's daily budget of {self.per_day_total} live runs is used up"
            if self._busy is not None:
                return "another live run is in progress (one at a time)"
            hits.append(now)
            self._ip[ip] = hits
            self._all.append(now)
            self._busy = job_id
            return None

    def release(self, job_id: str) -> None:
        with self._lock:
            if self._busy == job_id:
                self._busy = None


# ------------------------------------------------------------- replays ----

def load_replay(replays_dir: Path, case_id: str) -> Optional[dict]:
    """The recorded run for a case, or None if absent or malformed."""
    if not _ID_RE.match(case_id):
        return None
    path = Path(replays_dir) / f"{case_id}.json"
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    ok = (isinstance(data, dict) and isinstance(data.get("result"), dict)
          and isinstance(data.get("recorded_at"), str) and isinstance(data.get("commit_sha"), str)
          and data.get("case_id") == case_id)
    return data if ok else None


def replay_banner(replay: dict) -> str:
    date, sha = replay["recorded_at"][:10], replay["commit_sha"][:7]
    if replay.get("provenance") == "real_run":
        return f"REPLAY of a real run on {date}, commit {sha}"
    return f"REPLAY of a recorded run on {date}, commit {sha} (provenance: {replay.get('provenance')!r}, not a verified real run)"


# ---------------------------------------------------------------- jobs ----

def kill_session(sid: int) -> None:
    """SIGKILL every process in session `sid` (cli.py plus the `timeout`/`prlimit`/`bwrap`
    chain it spawned, which sit in other process groups of the same session)."""
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            stat = Path(f"/proc/{entry}/stat").read_text()
            fields = stat[stat.rindex(")") + 2:].split()
            if int(fields[3]) == sid:
                os.kill(int(entry), signal.SIGKILL)
        except (OSError, ValueError, IndexError):
            continue


class Runtime:
    """Everything the HTTP layer needs. One instance per app."""

    MAX_JOBS = 200

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.cases = load_allowlist(cfg.allowlist_path)
        self.limiter = LiveLimiter(cfg.per_ip_per_hour, cfg.per_day_total, cfg.clock)
        self.jobs: dict = {}
        self._jobs_lock = threading.Lock()
        self._json_support: Optional[bool] = None
        Path(cfg.runs_dir).mkdir(parents=True, exist_ok=True)

    # -- job bookkeeping
    def _new_job(self, case_id: str, mode_requested: str) -> dict:
        job = {"id": secrets.token_urlsafe(9), "case_id": case_id, "mode_requested": mode_requested,
               "mode_effective": None, "status": "queued", "banner": "", "fallback_reason": None,
               "created_at": self.cfg.clock(), "finished_at": None, "result": None, "error": None}
        with self._jobs_lock:
            self.jobs[job["id"]] = job
            if len(self.jobs) > self.MAX_JOBS:
                for jid in [j for j, v in self.jobs.items() if v["status"] in ("done", "error", "timeout")][: len(self.jobs) - self.MAX_JOBS]:
                    self.jobs.pop(jid, None)
        return job

    def get_job(self, job_id: str) -> Optional[dict]:
        with self._jobs_lock:
            job = self.jobs.get(job_id)
            return dict(job) if job else None

    # -- what the page lists (no paths, no args)
    def case_summaries(self) -> list:
        out = []
        for case in self.cases.values():
            rp = load_replay(self.cfg.replays_dir, case.id)
            out.append({"id": case.id, "label": case.label, "kind": case.kind,
                        "replay": ({"available": True, "recorded_at": rp["recorded_at"], "commit_sha": rp["commit_sha"],
                                    "provenance": rp.get("provenance")} if rp else {"available": False}),
                        "live_possible": bool(self.cfg.api_key) and case_files_ready(case, self.cfg) is None})
        return out

    # -- starting a run
    def start(self, case_id: str, mode: str, ip: str) -> tuple:
        """Returns (http_status, job_or_error_dict). Unknown case -> 404."""
        case = self.cases.get(case_id)
        if case is None:
            return 404, {"detail": "unknown case"}
        job = self._new_job(case_id, mode)
        fallback = None
        if mode == "live":
            if not self.cfg.api_key:
                fallback = f"live mode is not configured on this server ({KEY_ENV} is not set)"
            elif (not_ready := case_files_ready(case, self.cfg)):
                fallback = not_ready
            else:
                fallback = self.limiter.try_reserve(ip, job["id"])
        if mode == "live" and fallback is None:
            job.update(mode_effective="live", status="running", banner="LIVE run: the generator is being called now")
            threading.Thread(target=self._run_live, args=(job["id"], case), daemon=True).start()
            return 202, dict(job)
        replay = load_replay(self.cfg.replays_dir, case_id)
        if replay is None:
            with self._jobs_lock:
                self.jobs.pop(job["id"], None)
            msg = "no replay has been recorded for this case yet"
            return 409, {"detail": f"{msg}; live run unavailable: {fallback}" if fallback else msg}
        job.update(mode_effective="replay", status="done", banner=replay_banner(replay), result=replay["result"],
                   fallback_reason=fallback, finished_at=self.cfg.clock())
        return 200, dict(job)

    # -- the live path
    def json_supported(self) -> bool:
        if self._json_support is None:
            try:
                out = subprocess.run([self.cfg.python, str(self.cfg.cli_path), "--help"], capture_output=True,
                                     text=True, timeout=60, cwd=self.cfg.repo_root).stdout
                self._json_support = "--json-output" in out
            except (OSError, subprocess.SubprocessError):
                self._json_support = False
        return self._json_support

    def _finish(self, job_id: str, **fields) -> None:
        with self._jobs_lock:
            job = self.jobs.get(job_id)
            if job:
                job.update(fields, finished_at=self.cfg.clock())

    def execute_case(self, case: Case, job_id: str) -> tuple:
        """Run one allowlisted case end to end (the ONLY place a live subprocess is launched).
        Returns (status, result, error) with status in {"done", "error", "timeout"}. Used by both
        the server and demo/record_replays.py, so the argv rules below apply to both."""
        cfg = self.cfg
        workdir = Path(cfg.runs_dir) / job_id
        try:
            (workdir / "sbx").mkdir(parents=True)
            if not _SAFE_PATH_RE.match(str(workdir)):
                raise RuntimeError("VTGA_RUNS_DIR contains characters that are unsafe for the pipeline's shell commands")
            env = child_env(cfg, workdir)
            # Stage the seeded repo INSIDE the job's sandbox dir (the sandbox cannot see the seed dir
            # and has no network). Host-side, trusted, local clone.
            staged = workdir / "sbx" / "case_repo"
            src = resolved_args(case, cfg)["--repo-url"]
            subprocess.run(["git", "clone", "--quiet", "--local", src, str(staged)], check=True,
                           capture_output=True, text=True, timeout=60, env=env)
            argv = build_argv(case, cfg, workdir, staged, self.json_supported())
            proc = subprocess.Popen(argv, cwd=cfg.repo_root, env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, start_new_session=True)
            try:
                out, err = proc.communicate(timeout=cfg.job_timeout)
            except subprocess.TimeoutExpired:
                kill_session(proc.pid)
                proc.communicate()
                return "timeout", None, f"stopped after {cfg.job_timeout} s"
            if proc.returncode != 0:
                return "error", None, redact(_tail(err or out or "no output"), cfg)
            rj = workdir / "result.json"
            if rj.exists():
                return "done", json.loads(redact(rj.read_text(), cfg)), None
            rm = workdir / "report.md"
            return "done", {"report_markdown": redact(rm.read_text() if rm.exists() else out, cfg)}, None
        except Exception as exc:  # noqa: BLE001 - a job must always end in a terminal state
            return "error", None, redact(f"{type(exc).__name__}: {exc}", cfg)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    def _run_live(self, job_id: str, case: Case) -> None:
        try:
            status, result, error = self.execute_case(case, job_id)
            banners = {"done": "LIVE run: generated and verified just now, not a replay",
                       "timeout": "LIVE run stopped: it exceeded the time limit", "error": "LIVE run failed"}
            self._finish(job_id, status=status, result=result, error=error, banner=banners[status])
        finally:
            self.limiter.release(job_id)
