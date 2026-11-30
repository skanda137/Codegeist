import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def run_recorder(rig, *args, key=None):
    env = {"PATH": os.environ["PATH"], "HOME": str(rig.tmp), "VTGA_ALLOWLIST": str(rig.cfg.allowlist_path),
           "VTGA_SEED_DIR": str(rig.cfg.seed_dir), "VTGA_REPLAYS_DIR": str(rig.cfg.replays_dir),
           "VTGA_RUNS_DIR": str(rig.cfg.runs_dir), "VTGA_CLI": str(rig.cfg.cli_path)}
    if key:
        env["TOKEN_FACTORY_API_KEY"] = key
    return subprocess.run([sys.executable, str(REPO_ROOT / "demo" / "record_replays.py"), *args], cwd=REPO_ROOT,
                          env=env, capture_output=True, text=True)


def test_check_mode_makes_no_calls_and_reports_readiness(rig):
    r = run_recorder(rig, "--check")
    assert r.returncode == 0, r.stderr
    assert "billing-toy: ready" in r.stdout and "no model calls were made" in r.stdout
    assert not rig.argv_log.exists()


def test_recording_refuses_without_a_key(rig):
    r = run_recorder(rig)
    assert r.returncode == 1 and "TOKEN_FACTORY_API_KEY is not set" in r.stderr
    assert not rig.argv_log.exists() and not rig.cfg.replays_dir.exists()


def test_recording_refuses_an_unseeded_case(rig):
    rig.cfg.seed_dir = rig.tmp / "empty"
    r = run_recorder(rig, "--check")
    assert r.returncode == 1 and "NOT READY" in r.stdout
