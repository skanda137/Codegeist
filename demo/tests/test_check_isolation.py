"""demo/deploy/check_isolation.py: passes in our sandbox, and its probe really detects each leak
when run without the sandbox (so a PASS is not vacuous)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "deploy" / "check_isolation.py"
sys.path.insert(0, str(SCRIPT.parent))
import check_isolation  # noqa: E402

CANARY = "vtga-canary-test-0123456789"


def unsandboxed_probe(tmp_path, key_file, state_dir="/nonexistent-vtga-state"):
    """The same probe, run directly (no bwrap) from a parent whose environ holds the canary."""
    probe = tmp_path / "probe.py"
    probe.write_text(check_isolation.PROBE)
    r = subprocess.run([sys.executable, str(probe), CANARY, str(key_file), str(state_dir)],
                       capture_output=True, text=True,
                       env={**os.environ, "TOKEN_FACTORY_API_KEY": CANARY}, check=True)
    return json.loads(r.stdout)


def test_probe_detects_every_leak_without_the_sandbox(tmp_path):
    key_file = tmp_path / "vtga-demo.env"
    key_file.write_text("TOKEN_FACTORY_API_KEY=x\n")
    res = unsandboxed_probe(tmp_path, key_file)
    assert not res["a"]["ok"] and "TOKEN_FACTORY_API_KEY" in res["a"]["detail"]
    assert not res["b"]["ok"] and "/proc/" in res["b"]["detail"]
    assert not res["c"]["ok"] and "readable" in res["c"]["detail"]
    state = tmp_path / "state"
    state.mkdir()
    (state / "jobs.sqlite3").write_text("x")
    res = unsandboxed_probe(tmp_path, key_file, state)
    assert not res["d"]["ok"] and "jobs.sqlite3" in res["d"]["detail"]


def test_unreadable_key_file_passes(tmp_path):
    key_file = tmp_path / "vtga-demo.env"
    key_file.write_text("x")
    key_file.chmod(0)
    if os.access(key_file, os.R_OK):
        pytest.skip("running as root: file permissions do not apply")
    assert unsandboxed_probe(tmp_path, key_file)["c"] == {"ok": True, "detail": f"{key_file}: permission denied"}


def test_script_passes_through_our_sandbox():
    r = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    lines = r.stdout.strip().splitlines()
    assert [ln.split()[0] for ln in lines] == ["PASS", "PASS", "PASS", "PASS"], r.stdout


def test_script_hides_a_real_state_dir():
    """(d) with a state dir that exists and holds a canary (default /var/lib/vtga may not exist here)."""
    import shutil
    import tempfile
    state = Path(tempfile.mkdtemp(prefix="vtga-state-", dir="/var/tmp"))  # not under /tmp or $HOME
    try:
        (state / "jobs.sqlite3").write_text("CANARY-STATE")
        (state / "llm-log").mkdir()
        r = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, timeout=120,
                           env={**os.environ, "VTGA_DB": str(state / "jobs.sqlite3")})
        assert r.returncode == 0, r.stdout + r.stderr
        assert f"PASS (d) state dir {state}: {state} shows nothing" in r.stdout, r.stdout
    finally:
        shutil.rmtree(state)


def test_key_file_is_configurable_for_the_backend_service():
    """The Forge backend's unit reads /etc/vtga-backend.env; the probe must check that file there."""
    out = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import check_isolation as c; print(c.KEY_FILE)",
                          str(SCRIPT.parent)], env={**os.environ, "VTGA_KEY_FILE": "/etc/vtga-backend.env"},
                         capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "/etc/vtga-backend.env"
