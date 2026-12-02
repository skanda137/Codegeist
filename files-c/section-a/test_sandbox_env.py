"""Child processes run by the sandbox clients must not see API keys."""
import os
import sys

import pytest

from sandbox_client import LocalSandboxClient, scrubbed_env

PLANTED = "planted-fake-value-3f9c1e"


def test_local_sandbox_env_does_not_leak_token_factory_key(monkeypatch, tmp_path):
    monkeypatch.setenv("TOKEN_FACTORY_API_KEY", PLANTED)
    assert os.environ["TOKEN_FACTORY_API_KEY"] == PLANTED
    r = LocalSandboxClient(cwd=str(tmp_path)).run("env")
    assert r.ok
    assert "PATH=" in r.stdout
    assert PLANTED not in r.stdout + r.stderr


def test_sandboxed_python_sees_no_secret_looking_variables(monkeypatch, tmp_path):
    """What generated test code would see: no TOKEN_FACTORY_* and no name containing KEY,
    TOKEN or SECRET, whatever the parent process (the CLI, the demo server) holds."""
    planted = ("TOKEN_FACTORY_API_KEY", "TOKEN_FACTORY_BASE_URL", "TOKEN_FACTORY_MODEL_NANO",
               "OPENAI_API_KEY", "GH_TOKEN", "AWS_SECRET_ACCESS_KEY", "my_secret", "apikey")
    for name in planted:
        monkeypatch.setenv(name, PLANTED)
    r = LocalSandboxClient(cwd=str(tmp_path)).run(
        f"{sys.executable} -c 'import os; print(chr(10).join(f\"{{k}}={{v}}\" for k, v in os.environ.items()))'")
    assert r.ok, r.stderr
    names = [line.split("=", 1)[0] for line in r.stdout.splitlines() if "=" in line]
    assert "PATH" in names
    leaked = [n for n in names if n.upper().startswith("TOKEN_FACTORY")
              or any(s in n.upper() for s in ("KEY", "TOKEN", "SECRET"))]
    assert leaked == []
    assert PLANTED not in r.stdout + r.stderr


def test_scrubbed_env_drop_rules(monkeypatch):
    for name in ("OPENAI_API_KEY", "GH_TOKEN", "my_secret", "NEBIUS_PROFILE", "TOKEN_FACTORY_BASE_URL"):
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("KEEP_ME_NOT", "x")  # contains KEY? no: "KEEP" is not "KEY"
    env = scrubbed_env()
    for name in ("OPENAI_API_KEY", "GH_TOKEN", "my_secret", "NEBIUS_PROFILE", "TOKEN_FACTORY_BASE_URL"):
        assert name not in env
    assert env["KEEP_ME_NOT"] == "x"
    assert "PATH" in env


# Isolation proofs: the bwrap mounts, not just the env scrub, keep generated code in.
REPO_ENV = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".env")


@pytest.mark.parametrize("exe", ["/tmp/clone/.venv/bin/python", "/mnt/c/Users/x/repo/.venv/bin/python"])
def test_python_hidden_by_sandbox_fails_fast(monkeypatch, tmp_path, exe):
    """The fresh-clone failure: a .venv inside a clone under /tmp or /mnt/c is masked inside
    bwrap. The client must refuse up front instead of failing every test run later."""
    if exe.startswith("/mnt/c") and not os.path.isdir("/mnt/c"):
        pytest.skip("no /mnt/c on this machine")
    monkeypatch.setattr(sys, "executable", exe)
    with pytest.raises(RuntimeError, match=r"under /(tmp|mnt/c), which the sandbox hides.*venv under \$HOME"):
        LocalSandboxClient(cwd=str(tmp_path))


def test_python_under_home_is_accepted(tmp_path):
    assert sys.executable.startswith(os.path.expanduser("~")), "test suite must run from a venv under $HOME"
    LocalSandboxClient(cwd=str(tmp_path))


def test_hidden_python_really_is_not_found_inside_the_sandbox(tmp_path):
    """Reproduces the failure the check prevents: an interpreter under /tmp is not there inside bwrap."""
    fake = tmp_path / "venv" / "bin" / "python"
    fake.parent.mkdir(parents=True)
    fake.symlink_to(sys.executable)
    assert os.path.exists(fake)
    (tmp_path / "sbx").mkdir()
    sb = LocalSandboxClient(cwd=str(tmp_path / "sbx"))
    r = sb.run(f"{fake} -c 'print(1)'")
    assert not r.ok and "not found" in r.stderr, r.stderr


def test_writes_outside_workdir_fail_read_only(tmp_path):
    sb = LocalSandboxClient(cwd=str(tmp_path))
    for target in ("/usr/_sbx_probe", "/etc/_sbx_probe", os.path.join(sys.prefix, "_sbx_probe")):
        r = sb.run(f"echo x > {target}")
        assert not r.ok
        assert "Read-only file system" in r.stderr, r.stderr
        assert not os.path.exists(target)
    home_probe = os.path.expanduser("~/_sbx_probe")  # $HOME is a throwaway tmpfs inside
    assert sb.run(f"echo x > {home_probe}").ok
    assert not os.path.exists(home_probe)
    assert sb.run("echo x > inside.txt").ok
    assert (tmp_path / "inside.txt").read_text() == "x\n"


def test_repo_env_and_home_config_are_masked(tmp_path):
    sb = LocalSandboxClient(cwd=str(tmp_path))
    for secret in (REPO_ENV, os.path.expanduser("~/.config"), os.path.expanduser("~/.ssh")):
        r = sb.run(f"cat {secret} 2>&1; ls -A {secret} 2>&1")
        assert "TOKEN_FACTORY" not in r.stdout
        assert "No such file or directory" in r.stdout, r.stdout


def test_default_run_has_no_network(tmp_path):
    probe = ("python3 -c \"import socket; s = socket.socket(); s.settimeout(3); "
             "s.connect(('1.1.1.1', 443)); print('CONNECTED')\"")
    sb = LocalSandboxClient(cwd=str(tmp_path))
    r = sb.run(probe)
    assert not r.ok
    assert "CONNECTED" not in r.stdout
    assert "Network is unreachable" in r.stderr, r.stderr


@pytest.fixture
def state_dir():
    """A stand-in for the backend's /var/lib/vtga: outside /tmp, $HOME and /mnt, which the sandbox
    already hides, so without hidden_paths the code under test could read it."""
    import shutil
    import tempfile
    d = tempfile.mkdtemp(prefix="vtga-state-", dir="/var/tmp")
    (open(os.path.join(d, "jobs.sqlite3"), "w")).write("CANARY-STATE-7c1d\n")
    os.mkdir(os.path.join(d, "llm-log"))
    (open(os.path.join(d, "llm-log", "llm-2026-12-02.jsonl"), "w")).write("CANARY-LOG-7c1d\n")
    yield d
    shutil.rmtree(d)


def test_state_dir_is_readable_without_hidden_paths(tmp_path, state_dir):
    """Control: the leak the fix closes (the sandbox ro-binds /, so other jobs' data is visible)."""
    r = LocalSandboxClient(cwd=str(tmp_path)).run(f"cat {state_dir}/jobs.sqlite3")
    assert r.ok and "CANARY-STATE-7c1d" in r.stdout, r.stderr


def test_hidden_paths_are_empty_inside_the_sandbox(tmp_path, state_dir):
    sb = LocalSandboxClient(cwd=str(tmp_path), hidden_paths=[state_dir, os.path.join(state_dir, "llm-log")])
    r = sb.run(f"cat {state_dir}/jobs.sqlite3 {state_dir}/llm-log/*.jsonl 2>&1; ls -A {state_dir}")
    assert "CANARY" not in r.stdout + r.stderr
    assert "No such file or directory" in r.stdout, r.stdout
    assert sb.hidden_paths == [os.path.realpath(state_dir)]  # llm-log is under it: no extra mount point
    assert sb.run(f"ls -A {state_dir}").stdout == ""
    assert sb.run(f"echo x > {state_dir}/planted").ok  # a throwaway tmpfs, like $HOME
    assert sorted(os.listdir(state_dir)) == ["jobs.sqlite3", "llm-log"]  # host side untouched
    assert sb.run("echo x > inside.txt").ok  # the workdir still works


def test_hidden_paths_that_do_not_exist_are_skipped(tmp_path):
    sb = LocalSandboxClient(cwd=str(tmp_path), hidden_paths=["/var/lib/vtga-does-not-exist"])
    assert sb.run("true").ok


def test_hidden_path_may_not_contain_the_workdir(tmp_path):
    with pytest.raises(ValueError, match="workdir"):
        LocalSandboxClient(cwd=str(tmp_path / "x"), hidden_paths=[str(tmp_path)])
