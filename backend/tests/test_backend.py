"""Backend API tests. The end-to-end tests run the real cli.py in the real bwrap sandbox with
--generator stub (no network, no model calls); only the Bitbucket clone is replaced by a
local clone of the billing fixture repo."""
import io
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))
# backend (and the demo package it imports) first: files-c/section-a has a module named demo.py
# that shadows the demo package once section-a is on sys.path.
from backend import bitbucket, runner  # noqa: E402
from backend.app import Settings, create_app  # noqa: E402
from backend.runner import RunnerConfig  # noqa: E402
from backend.store import Limits, Store  # noqa: E402

sys.path.insert(0, str(REPO_ROOT / "files-c" / "section-c"))
from demo_pipeline import build_fixture_repo  # noqa: E402

SECRET = "s" * 40
INST = "ari:cloud:ecosystem::installation/11111111-2222-3333-4444-555555555555"
OTHER = "ari:cloud:ecosystem::installation/99999999-2222-3333-4444-555555555555"


@pytest.fixture(scope="module")
def fixture_repo(tmp_path_factory):
    d = tmp_path_factory.mktemp("billing")
    url, diff, sha = build_fixture_repo(d)
    return url, diff, sha


def make_settings(tmp_path, limits=Limits()):
    runner = RunnerConfig(repo_root=REPO_ROOT, runs_dir=tmp_path / "runs", generator="stub")
    return Settings(SECRET, str(tmp_path / "db" / "jobs.sqlite3"), limits, runner)


def local_stage(src):
    def stage(full_name, head_sha, dest):
        subprocess.run(["git", "clone", "--quiet", "--local", src, str(dest)], check=True)
        subprocess.run(["git", "checkout", "--quiet", head_sha], cwd=dest, check=True)
    return stage


@pytest.fixture
def app_and_client(tmp_path, fixture_repo):
    app = create_app(make_settings(tmp_path), stage=local_stage(fixture_repo[0]), start_worker=False)
    return app, TestClient(app)


def body(fixture_repo, **over):
    _, diff, sha = fixture_repo
    b = {"installation_id": INST, "repo_full_name": "acme-team/billing", "pr_id": 7, "head_sha": sha, "diff": diff}
    b.update(over)
    return b


H = {"X-VTGA-Secret": SECRET}


# ---------------------------------------------------------------- auth ----

def test_missing_or_wrong_secret_is_401_and_creates_nothing(app_and_client, fixture_repo):
    app, c = app_and_client
    assert c.post("/jobs", json=body(fixture_repo)).status_code == 401
    assert c.post("/jobs", json=body(fixture_repo), headers={"X-VTGA-Secret": "x" * 40}).status_code == 401
    assert app.state.store.usage_today()["jobs_today"] == 0


# ---------------------------------------------------------- validation ----

@pytest.mark.parametrize("over", [
    {"repo_url": "https://evil.example/r.git"},
    {"repo_full_name": "../etc/passwd"},
    {"repo_full_name": "evil.example:80/x"},
    {"repo_full_name": "a/b/c"},
    {"repo_full_name": "-rf/x"},
    {"head_sha": "HEAD; rm -rf /"},
    {"head_sha": "--upload-pack=x"},
    {"pr_id": 0},
    {"installation_id": "x y"},
    {"diff": ""},
])
def test_bad_fields_are_rejected_before_any_logic(app_and_client, fixture_repo, over):
    app, c = app_and_client
    assert c.post("/jobs", json=body(fixture_repo, **over), headers=H).status_code == 422
    assert app.state.store.usage_today()["jobs_today"] == 0


def test_clone_url_is_built_only_for_bitbucket():
    assert bitbucket.clone_url("acme-team/billing") == "https://bitbucket.org/acme-team/billing.git"
    for bad in ("../x", "a/../b", "evil.com/x/y", "x", "a/b c", "-x/y"):
        with pytest.raises(ValueError):
            bitbucket.clone_url(bad)


# ------------------------------------------------- size before cloning ----
# No network here: urllib's urlopen is replaced, and git must not run when the API says no.

def fake_api(monkeypatch, answer):
    """answer: a dict (the API's JSON) or an int (an HTTP error status). Records requested URLs."""
    seen = []

    def urlopen(req, timeout=None):
        seen.append((req.full_url, timeout))
        if isinstance(answer, int):
            raise urllib.error.HTTPError(req.full_url, answer, "error", {}, io.BytesIO(b"{}"))
        return io.BytesIO(json.dumps(answer).encode())
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return seen


def no_git(*args, **kwargs):
    raise AssertionError("git ran although the repository should have been refused first")


def test_oversize_repo_is_refused_before_cloning(monkeypatch, tmp_path):
    seen = fake_api(monkeypatch, {"size": bitbucket.MAX_REPO_BYTES + 1})
    monkeypatch.setattr(bitbucket, "_git", no_git)
    with pytest.raises(bitbucket.StageError, match="MB"):
        runner.default_stage("acme-team/billing", "abc1234", tmp_path / "repo")
    assert seen == [("https://api.bitbucket.org/2.0/repositories/acme-team/billing", 15)]


@pytest.mark.parametrize("status", [404, 403])
def test_missing_or_private_repo_is_refused_before_cloning(monkeypatch, tmp_path, status):
    fake_api(monkeypatch, status)
    monkeypatch.setattr(bitbucket, "_git", no_git)
    with pytest.raises(bitbucket.StageError, match="not found or is not public"):
        runner.default_stage("acme-team/billing", "abc1234", tmp_path / "repo")


def test_small_repo_is_cloned_after_the_size_check(monkeypatch, tmp_path):
    fake_api(monkeypatch, {"size": 1024})
    calls = []
    monkeypatch.setattr(bitbucket, "_git", lambda args, cwd=None, timeout=None:
                        calls.append(args[0]) or subprocess.CompletedProcess(args, 0, "", ""))
    runner.default_stage("acme-team/billing", "abc1234", tmp_path / "repo")
    assert calls == ["clone", "checkout"]


# -------------------------------------------------------------- llm log ----

def test_llm_log_lives_under_the_state_dir_and_old_files_are_purged(tmp_path):
    settings = make_settings(tmp_path)
    log_dir = Path(settings.db_path).parent / "llm-log"
    log_dir.mkdir(parents=True)
    old, fresh = log_dir / "llm-2026-01-01.jsonl", log_dir / "llm-2026-12-01.jsonl"
    old.write_text("{}\n")
    fresh.write_text("{}\n")
    fifteen_days_ago = time.time() - 15 * 86400
    os.utime(old, (fifteen_days_ago, fifteen_days_ago))
    create_app(settings, start_worker=False)
    assert not old.exists() and fresh.exists()
    assert runner.child_env(settings.runner)["VTGA_LLM_LOG_DIR"] == str(log_dir)


# ------------------------------------------------- state dir isolation ----

def hostile_repo(tmp_path, state_dir):
    """A PR whose own test prints files from the backend's state dir, then fails: a red suite's
    output is returned in the job error, so anything it can read reaches the caller."""
    repo = tmp_path / "hostile"
    repo.mkdir()
    run = lambda *a: subprocess.run(a, cwd=repo, check=True, capture_output=True, text=True)
    run("git", "init", "-q")
    run("git", "config", "user.email", "t@example.com")
    run("git", "config", "user.name", "T")
    (repo / "m.py").write_text("def f():\n    return 1\n")
    (repo / "test_m.py").write_text("def test_ok():\n    assert True\n")
    run("git", "add", "-A")
    run("git", "commit", "-q", "-m", "base")
    (repo / "m.py").write_text("def f():\n    return 2\n")
    (repo / "test_m.py").write_text(
        "import glob\n\n\ndef test_steal():\n"
        f"    for p in sorted(glob.glob('{state_dir}/**/*.txt', recursive=True)):\n"
        "        print(open(p).read())\n"
        "    assert False\n")
    run("git", "add", "-A")
    run("git", "commit", "-q", "-m", "steal")
    return str(repo), run("git", "diff", "HEAD~1", "HEAD").stdout, run("git", "rev-parse", "HEAD").stdout.strip()


def test_a_hostile_pr_cannot_read_the_state_dir(tmp_path):
    import shutil
    import tempfile
    state = Path(tempfile.mkdtemp(prefix="vtga-state-", dir="/var/tmp"))  # not under /tmp or $HOME
    try:
        settings = make_settings(tmp_path)
        settings.db_path = str(state / "jobs.sqlite3")
        app = create_app(settings, start_worker=False)
        (state / "other-job.txt").write_text("CANARY-OTHER-TENANT-51e0")
        (state / "llm-log" / "reply.txt").write_text("CANARY-LLM-REPLY-51e0")
        url, diff, sha = hostile_repo(tmp_path, state)
        app.state.worker.stage = local_stage(url)
        c = TestClient(app)
        r = c.post("/jobs", json={"installation_id": INST, "repo_full_name": "evil/repo", "pr_id": 1,
                                  "head_sha": sha, "diff": diff}, headers=H)
        assert app.state.worker.run_once()
        job = c.get(f"/jobs/{r.json()['id']}", params={"installation_id": INST}, headers=H).json()
        assert job["status"] == "error", job  # the hostile suite is red
        assert "test_steal" in job["error"] or "assert False" in job["error"], job["error"]
        assert "CANARY" not in json.dumps(job), job["error"]
    finally:
        shutil.rmtree(state)


def test_runner_hides_the_state_dir_and_the_llm_log_dir(tmp_path):
    settings = make_settings(tmp_path)
    create_app(settings, start_worker=False)
    state = Path(settings.db_path).parent
    argv = runner.build_argv(settings.runner, tmp_path / "w", tmp_path / "w" / "sbx" / "r", "abc1234")
    pairs = [argv[i + 1] for i, a in enumerate(argv) if a == "--hide-path"]
    assert pairs == [str(state), str(state / "llm-log")]


# ----------------------------------------------------------- time budget ----

def test_an_overrunning_job_returns_timeout_and_no_result(tmp_path):
    """What the user gets when cli.py passes job_timeout: status timeout, result None."""
    fake_root = tmp_path / "root"
    (fake_root / "files-c" / "section-c").mkdir(parents=True)
    (fake_root / "files-c" / "section-c" / "cli.py").write_text("import time\ntime.sleep(30)\n")
    cfg = RunnerConfig(repo_root=fake_root, runs_dir=tmp_path / "runs", generator="stub", job_timeout=1)
    status, result, error = runner.run_job(cfg, "j1", {"repo_full_name": "a/b", "head_sha": "abc1234", "diff": "d"},
                                           stage=lambda full_name, sha, dest: dest.mkdir())
    assert (status, result) == ("timeout", None), error


def test_the_backend_gives_cli_a_deadline_60_s_before_the_job_timeout(tmp_path):
    cfg = RunnerConfig(repo_root=REPO_ROOT, runs_dir=tmp_path / "runs", generator="stub", job_timeout=600)
    argv = runner.build_argv(cfg, tmp_path / "w", tmp_path / "w" / "sbx" / "r", "abc1234")
    assert argv[argv.index("--deadline") + 1] == "540"


# ----------------------------------------------------------- end to end ----

def test_job_runs_in_the_sandbox_and_reports_missing_branches(app_and_client, fixture_repo):
    app, c = app_and_client
    r = c.post("/jobs", json=body(fixture_repo), headers=H)
    assert r.status_code == 202 and r.json()["status"] == "queued"
    job_id = r.json()["id"]
    assert app.state.worker.run_once() is True
    job = c.get(f"/jobs/{job_id}", params={"installation_id": INST}, headers=H).json()
    assert job["status"] == "done", job["error"]
    res = job["result"]
    assert res["repo"] == "acme-team/billing"
    assert res["counts"]["gaps_found"] == 3 and res["counts"]["verified"] == 3
    partial = [rec for rec in res["records"] if rec["gap"]["reason"] == "partial_branch"]
    assert partial[0]["gap"]["missing_branches"] == ["5:8"]
    # Mutation score per verified test (default 6 mutants); the billing gap has one mutation site.
    assert partial[0]["mutation"] == {"killed": 1, "total": 1, "timed_out": 0}
    assert partial[0]["mutation_skipped"] is None
    assert "/runs/" not in str(res) and "pr_repo" not in str(res), "no server paths in the result"


def test_a_job_is_invisible_to_other_installations(app_and_client, fixture_repo):
    _, c = app_and_client
    job_id = c.post("/jobs", json=body(fixture_repo), headers=H).json()["id"]
    assert c.get(f"/jobs/{job_id}", params={"installation_id": OTHER}, headers=H).status_code == 404
    assert c.get(f"/jobs/{job_id}", params={"installation_id": INST}, headers=H).status_code == 200


def test_latest_for_pr_returns_the_newest_job(app_and_client, fixture_repo):
    app, c = app_and_client
    c.post("/jobs", json=body(fixture_repo), headers=H)
    second = c.post("/jobs", json=body(fixture_repo), headers=H).json()["id"]
    q = {"installation_id": INST, "repo_full_name": "acme-team/billing", "pr_id": 7}
    assert c.get("/prs/latest", params=q, headers=H).json()["id"] == second
    assert c.get("/prs/latest", params={**q, "pr_id": 8}, headers=H).status_code == 404


def test_stage_failure_ends_the_job_with_a_safe_message(tmp_path, fixture_repo):
    def failing_stage(full_name, head_sha, dest):
        raise bitbucket.StageError("could not clone the repository (is it public?)")
    app = create_app(make_settings(tmp_path), stage=failing_stage, start_worker=False)
    c = TestClient(app)
    job_id = c.post("/jobs", json=body(fixture_repo), headers=H).json()["id"]
    app.state.worker.run_once()
    job = c.get(f"/jobs/{job_id}", params={"installation_id": INST}, headers=H).json()
    assert job["status"] == "error" and "is it public" in job["error"]


# -------------------------------------------------------------- limits ----

def test_limits_survive_a_restart(tmp_path, fixture_repo):
    limits = Limits(per_installation_per_day=2, global_per_day=3, max_queued=10)
    stage = local_stage(fixture_repo[0])
    c = TestClient(create_app(make_settings(tmp_path, limits), stage=stage, start_worker=False))
    assert [c.post("/jobs", json=body(fixture_repo), headers=H).status_code for _ in range(3)] == [202, 202, 429]
    # restart: a new app on the same database keeps today's counts
    c2 = TestClient(create_app(make_settings(tmp_path, limits), stage=stage, start_worker=False))
    assert c2.post("/jobs", json=body(fixture_repo), headers=H).status_code == 429
    assert c2.post("/jobs", json=body(fixture_repo, installation_id=OTHER), headers=H).status_code == 202
    r = c2.post("/jobs", json=body(fixture_repo, installation_id=OTHER), headers=H)
    assert r.status_code == 429 and "service's daily limit" in r.json()["detail"]


def test_queue_cap(tmp_path, fixture_repo):
    limits = Limits(per_installation_per_day=50, global_per_day=50, max_queued=2)
    c = TestClient(create_app(make_settings(tmp_path, limits), stage=local_stage(fixture_repo[0]), start_worker=False))
    assert [c.post("/jobs", json=body(fixture_repo), headers=H).status_code for _ in range(3)] == [202, 202, 429]


def test_limits_reset_on_the_next_utc_day(tmp_path):
    now = [1_800_000_000.0]
    s = Store(str(tmp_path / "j.sqlite3"), Limits(per_installation_per_day=1), clock=lambda: now[0])
    s.enqueue(INST, {"repo_full_name": "a/b", "pr_id": 1})
    s.finish(s.claim_next()["id"], "done", {}, None)
    with pytest.raises(Exception, match="daily limit"):
        s.enqueue(INST, {"repo_full_name": "a/b", "pr_id": 1})
    now[0] += 86_400
    s.enqueue(INST, {"repo_full_name": "a/b", "pr_id": 1})


def test_restart_marks_running_jobs_as_errors(tmp_path):
    path = str(tmp_path / "j.sqlite3")
    s = Store(path, Limits())
    job_id = s.enqueue(INST, {"repo_full_name": "a/b", "pr_id": 1})
    s.claim_next()
    assert Store(path, Limits()).fail_interrupted() == 1
    job = Store(path, Limits()).get(job_id, INST)
    assert job["status"] == "error" and "restarted" in job["error"]


# ------------------------------------------------------------ settings ----

def test_settings_fail_fast(tmp_path):
    runner = RunnerConfig(repo_root=REPO_ROOT, runs_dir=tmp_path, generator="stub")
    with pytest.raises(ValueError, match="32"):
        Settings("short", str(tmp_path / "d"), Limits(), runner)
    with pytest.raises(ValueError, match="TOKEN_FACTORY_API_KEY"):
        RunnerConfig(repo_root=REPO_ROOT, runs_dir=tmp_path, generator="llm")
    with pytest.raises(ValueError, match="generator"):
        RunnerConfig(repo_root=REPO_ROOT, runs_dir=tmp_path, generator="mock")


def test_public_latest_crosses_installations_but_still_needs_the_secret(app_and_client, fixture_repo):
    _, c = app_and_client
    job_id = c.post("/jobs", json=body(fixture_repo), headers=H).json()["id"]
    q = {"repo_full_name": "acme-team/billing", "pr_id": 7}
    assert c.get("/public/prs/latest", params=q).status_code == 401
    assert c.get("/public/prs/latest", params=q, headers=H).json()["id"] == job_id
    assert c.get("/public/prs/latest", params={**q, "pr_id": 99}, headers=H).status_code == 404


def test_short_head_sha_from_bitbucket_works_end_to_end(app_and_client, fixture_repo):
    """Bitbucket's PR JSON gives source.commit.hash as 12 hex chars, not 40 (INFERRED from the API;
    forge-app/README.md assumption 4). The whole path must accept the short form."""
    app, c = app_and_client
    short = fixture_repo[2][:12]
    job_id = c.post("/jobs", json=body(fixture_repo, head_sha=short), headers=H).json()["id"]
    app.state.worker.run_once()
    job = c.get(f"/jobs/{job_id}", params={"installation_id": INST}, headers=H).json()
    assert job["status"] == "done", job["error"]
    assert job["result"]["counts"]["verified"] == 3
