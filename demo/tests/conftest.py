import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from demo.core import Config  # noqa: E402
from demo.seed import billing_toy  # noqa: E402
from demo.server import create_app  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
FAKE_CLI = Path(__file__).with_name("fake_cli.py")
CANARY_KEY = "canary-key-abc123XYZ"


@dataclass
class Rig:
    cfg: Config
    tmp: Path
    ref: str
    argv_log: Path
    pid_log: Path
    release: Path

    def client(self, app, ip="203.0.113.5"):
        return TestClient(app, client=(ip, 50000))

    def logged_argvs(self):
        return [json.loads(line) for line in self.argv_log.read_text().splitlines()] if self.argv_log.exists() else []

    def write_replay(self, case_id="billing-toy", provenance="test-fixture", recorded_at="2026-10-20T10:00:00Z",
                     commit="abcdef1234567890"):
        self.cfg.replays_dir.mkdir(parents=True, exist_ok=True)
        data = {"case_id": case_id, "provenance": provenance, "recorded_at": recorded_at, "commit_sha": commit,
                "result": {"counts": {"gaps_found": 1, "tests_generated": 1, "verified": 1, "not_verified": 0, "errored": 0},
                           "records": [{"gap": {"file": "billing.py", "start_line": 5, "end_line": 5, "function_context": "f",
                                                "reason": "partial_branch", "label": "billing.py:5 (in f) [partial_branch]"},
                                        "final_status": "verified_pass",
                                        "attempts": [{"attempt": 1, "tier": "t1", "code": "def test_a():\n    assert 1 == 1",
                                                      "verdict": {"status": "pass", "coverage_hit": True, "verified": True, "message": "ok"}}]}],
                           "report_markdown": "# replayed report"}}
        (self.cfg.replays_dir / f"{case_id}.json").write_text(json.dumps(data))


@pytest.fixture
def rig(tmp_path):
    seed_dir = tmp_path / "seed"
    info = billing_toy(seed_dir)
    allowlist = {"cases": [{
        "id": "billing-toy", "label": "Toy billing PR", "kind": "constructed",
        "cli_args": ["--repo-url", "{seed_dir}/billing-toy/repo", "--ref", info["ref"],
                     "--diff-file", "{seed_dir}/billing-toy/pr.diff", "--changed-files", "billing.py", "--max-attempts", "3"]}]}
    (tmp_path / "allowlist.json").write_text(json.dumps(allowlist))
    argv_log, pid_log, release = tmp_path / "argv.log", tmp_path / "pid.log", tmp_path / "release"
    cfg = Config(
        repo_root=REPO_ROOT, allowlist_path=tmp_path / "allowlist.json", replays_dir=tmp_path / "replays",
        cli_path=FAKE_CLI, runs_dir=tmp_path / "runs", seed_dir=seed_dir, api_key=CANARY_KEY,
        passthrough_env={"TOKEN_FACTORY_FAKE_MODE": "ok", "TOKEN_FACTORY_FAKE_ARGV_LOG": str(argv_log),
                         "TOKEN_FACTORY_FAKE_PID_LOG": str(pid_log), "TOKEN_FACTORY_FAKE_RELEASE": str(release)},
    )
    return Rig(cfg, tmp_path, info["ref"], argv_log, pid_log, release)


def wait_done(client, job_id, timeout=20.0):
    """Poll GET /api/run/<id> until the job leaves queued/running."""
    end = time.time() + timeout
    while time.time() < end:
        job = client.get(f"/api/run/{job_id}").json()
        if job["status"] not in ("queued", "running"):
            return job
        time.sleep(0.1)
    raise AssertionError(f"job {job_id} did not finish in {timeout}s")
