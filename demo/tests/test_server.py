import json
import os
import re
import time
from pathlib import Path

import pytest

from demo.core import Config
from demo.server import create_app
from demo.tests.conftest import CANARY_KEY, wait_done

BODY = {"case_id": "billing-toy", "mode": "live"}


def alive(pid: int) -> bool:
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except OSError:
        return False
    return state != "Z"


# ------------------------------------------------------------ routing ----

def test_unknown_case_is_404_in_both_modes(rig):
    c = rig.client(create_app(rig.cfg))
    for mode in ("replay", "live"):
        for cid in ("nope", "../etc/passwd", "billing-toy; rm -rf /", ""):
            r = c.post("/api/run", json={"case_id": cid, "mode": mode})
            assert r.status_code == 404, (cid, mode, r.text)
    assert rig.logged_argvs() == []          # nothing was ever launched


def test_unknown_run_id_is_404(rig):
    assert rig.client(create_app(rig.cfg)).get("/api/run/doesnotexist").status_code == 404


def test_extra_or_invalid_request_fields_are_rejected_before_any_logic(rig):
    c = rig.client(create_app(rig.cfg))
    for body in (
        {**BODY, "repo_url": "https://evil.example/r.git"},
        {**BODY, "ref": "-x"},
        {**BODY, "args": ["--sandbox", "local"]},
        {**BODY, "cli_args": ["--output", "/etc/passwd"]},
        {"case_id": "billing-toy", "mode": "turbo"},
        {"case_id": "billing-toy"},
        {"mode": "live"},
        "just a string",
    ):
        assert c.post("/api/run", json=body).status_code == 422, body
    assert rig.logged_argvs() == []


# ------------------------------------------------------------- replay ----

def test_replay_needs_no_key_no_cli_and_no_sandbox(rig):
    rig.cfg.api_key = None
    rig.cfg.cli_path = rig.tmp / "this-file-does-not-exist.py"
    rig.write_replay(provenance="real_run")
    c = rig.client(create_app(rig.cfg))
    r = c.post("/api/run", json={"case_id": "billing-toy", "mode": "replay"})
    assert r.status_code == 200
    job = r.json()
    assert job["mode_effective"] == "replay" and job["status"] == "done" and job["fallback_reason"] is None
    assert job["banner"] == "REPLAY of a real run on 2026-10-20, commit abcdef1"
    assert job["result"]["report_markdown"] == "# replayed report"
    assert c.get(f"/api/run/{job['id']}").json()["result"] == job["result"]      # pollable
    assert rig.logged_argvs() == []


def test_a_replay_that_is_not_marked_real_says_so(rig):
    rig.write_replay(provenance="test-fixture")
    job = rig.client(create_app(rig.cfg)).post("/api/run", json={"case_id": "billing-toy", "mode": "replay"}).json()
    assert job["banner"].startswith("REPLAY of a recorded run on 2026-10-20, commit abcdef1")
    assert "not a verified real run" in job["banner"]


def test_replay_without_a_recording_is_409_not_a_made_up_page(rig):
    r = rig.client(create_app(rig.cfg)).post("/api/run", json={"case_id": "billing-toy", "mode": "replay"})
    assert r.status_code == 409 and "no replay" in r.json()["detail"]


def test_malformed_replays_are_ignored(rig):
    rig.cfg.replays_dir.mkdir()
    (rig.cfg.replays_dir / "billing-toy.json").write_text("{not json")
    c = rig.client(create_app(rig.cfg))
    assert c.post("/api/run", json={"case_id": "billing-toy", "mode": "replay"}).status_code == 409
    (rig.cfg.replays_dir / "billing-toy.json").write_text(json.dumps({"case_id": "other", "result": {}, "recorded_at": "x", "commit_sha": "y"}))
    assert c.post("/api/run", json={"case_id": "billing-toy", "mode": "replay"}).status_code == 409


# ---------------------------------------------- fallback to replay ----

def test_live_without_a_key_falls_back_to_replay_and_says_so(rig):
    rig.cfg.api_key = None
    rig.write_replay()
    job = rig.client(create_app(rig.cfg)).post("/api/run", json=BODY).json()
    assert job["mode_requested"] == "live" and job["mode_effective"] == "replay"
    assert "not configured" in job["fallback_reason"]
    assert rig.logged_argvs() == []


def test_live_with_nothing_to_fall_back_to_is_409_and_explains(rig):
    rig.cfg.api_key = None
    r = rig.client(create_app(rig.cfg)).post("/api/run", json=BODY)
    assert r.status_code == 409 and "live run unavailable" in r.json()["detail"]


def test_live_for_an_unseeded_case_falls_back(rig):
    rig.write_replay()
    rig.cfg.seed_dir = rig.tmp / "empty-seed"
    job = rig.client(create_app(rig.cfg)).post("/api/run", json=BODY).json()
    assert job["mode_effective"] == "replay" and "not been seeded" in job["fallback_reason"]


# ------------------------------------------------------- live path ----

def test_live_run_passes_only_allowlisted_values_to_argv(rig):
    """The full live path with a fake cli: argv is exactly what the allowlist and the server's own
    paths dictate, even when the request carries hostile query strings and headers."""
    app = create_app(rig.cfg)
    c = rig.client(app)
    r = c.post("/api/run?repo_url=http://evil&ref=-x&sandbox=local", json=BODY,
               headers={"X-Forwarded-For": "1.2.3.4; rm -rf /", "X-Ref": "--sandbox local", "User-Agent": "$(id)"})
    assert r.status_code == 202
    job = wait_done(c, r.json()["id"])
    assert job["status"] == "done" and job["mode_effective"] == "live"
    assert job["result"]["report_markdown"] == "# fake report"

    run = rig.cfg.runs_dir / job["id"]
    seed = rig.cfg.seed_dir
    expected = [str(rig.cfg.cli_path),
                "--repo-url", f"{run}/sbx/case_repo", "--ref", rig.ref,
                "--diff-file", f"{seed}/billing-toy/pr.diff", "--changed-files", "billing.py", "--max-attempts", "3",
                "--sandbox-cwd", f"{run}/sbx", "--output", f"{run}/report.md",
                "--json-output", f"{run}/result.json"]
    assert rig.logged_argvs() == [expected]
    flat = " ".join(rig.logged_argvs()[0])
    for hostile in ("evil", "rm -rf", "$(id)", "--sandbox local", "1.2.3.4"):
        assert hostile not in flat
    assert not run.exists()                               # per-job directory is cleaned up


def test_the_staged_repo_is_a_real_clone_inside_the_sandbox_dir(rig):
    rig.cfg.passthrough_env["TOKEN_FACTORY_FAKE_MODE"] = "hold"
    app = create_app(rig.cfg)
    c = rig.client(app)
    jid = c.post("/api/run", json=BODY).json()["id"]
    staged = rig.cfg.runs_dir / jid / "sbx" / "case_repo"
    for _ in range(100):
        if rig.argv_log.exists():
            break
        time.sleep(0.1)
    assert (staged / "billing.py").is_file() and (staged / ".git").exists()
    rig.release.write_text("go")
    assert wait_done(c, jid)["status"] == "done"


def test_cli_without_json_output_still_works(rig, monkeypatch):
    monkeypatch.setenv("FAKE_CLI_NO_JSON", "1")
    c = rig.client(create_app(rig.cfg))
    job = wait_done(c, c.post("/api/run", json=BODY).json()["id"])
    assert job["status"] == "done" and "--json-output" not in rig.logged_argvs()[0]
    assert job["result"] == {"report_markdown": "# fake report"}


def test_a_failing_run_is_an_error_and_the_key_is_redacted(rig):
    rig.cfg.passthrough_env["TOKEN_FACTORY_FAKE_MODE"] = "fail"
    c = rig.client(create_app(rig.cfg))
    job = wait_done(c, c.post("/api/run", json=BODY).json()["id"])
    assert job["status"] == "error"
    assert "boom" in job["error"] and "[redacted]" in job["error"] and CANARY_KEY not in json.dumps(job)


def test_timeout_stops_the_whole_process_tree_and_frees_the_slot(rig):
    rig.cfg.passthrough_env["TOKEN_FACTORY_FAKE_MODE"] = "sleep"
    rig.cfg.job_timeout = 2
    c = rig.client(create_app(rig.cfg))
    t0 = time.time()
    job = wait_done(c, c.post("/api/run", json=BODY).json()["id"], timeout=30)
    assert job["status"] == "timeout" and "time limit" in job["banner"]
    assert time.time() - t0 < 20
    grandchild = int(rig.pid_log.read_text())
    for _ in range(50):
        if not alive(grandchild):
            break
        time.sleep(0.1)
    assert not alive(grandchild), "the timeout command spawned by cli.py was left running"
    assert c.get("/healthz").json()["live_busy"] is False


# ----------------------------------------------------- rate limits ----

def run_live_to_completion(c):
    r = c.post("/api/run", json=BODY)
    assert r.status_code == 202, r.text
    assert wait_done(c, r.json()["id"])["status"] == "done"


def test_three_live_runs_per_ip_per_hour_then_replay_with_a_reason(rig):
    rig.write_replay()
    app = create_app(rig.cfg)
    mine, other = rig.client(app, "198.51.100.7"), rig.client(app, "198.51.100.8")
    for _ in range(3):
        run_live_to_completion(mine)
    job = mine.post("/api/run", json=BODY).json()
    assert job["mode_effective"] == "replay" and "this hour" in job["fallback_reason"]
    assert len(rig.logged_argvs()) == 3                                  # the 4th never launched
    run_live_to_completion(other)                                        # a different address still can


def test_daily_total_cap_applies_across_addresses(rig):
    rig.write_replay()
    rig.cfg.per_day_total = 2
    app = create_app(rig.cfg)
    run_live_to_completion(rig.client(app, "192.0.2.1"))
    run_live_to_completion(rig.client(app, "192.0.2.2"))
    job = rig.client(app, "192.0.2.3").post("/api/run", json=BODY).json()
    assert job["mode_effective"] == "replay" and "daily budget" in job["fallback_reason"]


def test_only_one_live_job_at_a_time(rig):
    rig.write_replay()
    rig.cfg.passthrough_env["TOKEN_FACTORY_FAKE_MODE"] = "hold"
    app = create_app(rig.cfg)
    first, second = rig.client(app, "192.0.2.10"), rig.client(app, "192.0.2.11")
    jid = first.post("/api/run", json=BODY).json()["id"]
    assert first.get("/healthz").json()["live_busy"] is True
    job = second.post("/api/run", json=BODY).json()
    assert job["mode_effective"] == "replay" and "in progress" in job["fallback_reason"]
    rig.release.write_text("go")
    assert wait_done(first, jid)["status"] == "done"
    rig.cfg.passthrough_env["TOKEN_FACTORY_FAKE_MODE"] = "ok"
    run_live_to_completion(second)                                       # slot was released


# ------------------------------------------------------ page & misc ----

def test_page_has_no_external_references_and_sends_security_headers(rig):
    c = rig.client(create_app(rig.cfg))
    r = c.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert not re.search(r'(src|href)\s*=\s*"https?://', r.text) and "<link" not in r.text and "<script src" not in r.text
    assert "cdn" not in r.text.lower() and "innerHTML" not in r.text
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"


def test_footer_links_point_at_the_configured_repo_or_say_where_the_files_are(rig):
    page = rig.client(create_app(rig.cfg)).get("/").text
    assert "docs/evidence in the repository" in page and "Limitations (README" in page
    rig.cfg.repo_url_public = "https://github.com/o/r"
    page = rig.client(create_app(rig.cfg)).get("/").text
    assert 'href="https://github.com/o/r/tree/main/docs/evidence"' in page
    assert 'href="https://github.com/o/r/blob/main/README.md#limitations"' in page
    rig.cfg.repo_url_public = 'https://x"><script>alert(1)</script>'
    assert "<script>alert(1)" not in rig.client(create_app(rig.cfg)).get("/").text


def test_cases_endpoint_lists_cases_without_paths_args_or_the_key(rig):
    rig.write_replay(provenance="real_run")
    c = rig.client(create_app(rig.cfg))
    body = c.get("/api/cases").text
    data = json.loads(body)
    assert [d["id"] for d in data] == ["billing-toy"]
    assert data[0]["replay"]["available"] is True and data[0]["live_possible"] is True
    for secret in (CANARY_KEY, str(rig.tmp), "--repo-url", rig.ref):
        assert secret not in body
    assert CANARY_KEY not in c.get("/healthz").text and CANARY_KEY not in repr(rig.cfg)


def test_healthz(rig):
    h = rig.client(create_app(rig.cfg)).get("/healthz").json()
    assert h == {"ok": True, "live_available": True, "live_busy": False, "cases": 1, "replays": 0}
    rig.cfg.api_key = None
    assert rig.client(create_app(rig.cfg)).get("/healthz").json()["live_available"] is False
