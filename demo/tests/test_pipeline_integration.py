"""The demo against the real pipeline: our cli.py, our bwrap sandbox (LocalSandboxClient), the
offline stub generator. No network, no model calls.

Section-c code runs in a subprocess started inside files-c/section-c, because its _paths puts
files-c/section-a (which has a demo.py) on sys.path, and that would shadow the demo/ package."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from demo.build_replay_site import render_case
from demo.core import ALLOWED_FLAGS, Case, Config, build_argv, child_env
from demo.seed import billing_toy

ROOT = Path(__file__).resolve().parents[2]
SECTION_C = ROOT / "files-c" / "section-c"
CLI = SECTION_C / "cli.py"
CANARY = "canary-env-leak-check-7d41"


def in_section_c(code: str, env=None, timeout=180):
    return subprocess.run([sys.executable, "-c", code], cwd=SECTION_C, env=env, capture_output=True, text=True,
                          timeout=timeout)


def cli_flags() -> set:
    out = subprocess.run([sys.executable, str(CLI), "--help"], cwd=SECTION_C, capture_output=True, text=True,
                         check=True).stdout
    return set(re.findall(r"(--[a-z][a-z-]*)", out))


def billing_case(tmp_path):
    info = billing_toy(tmp_path / "seed")
    cfg = Config(repo_root=ROOT, allowlist_path=tmp_path / "al.json", replays_dir=tmp_path / "replays",
                 cli_path=CLI, runs_dir=tmp_path / "runs", seed_dir=tmp_path / "seed")
    case = Case("billing-toy", "Toy billing PR", "constructed",
                ("--repo-url", "{seed_dir}/billing-toy/repo", "--ref", info["ref"],
                 "--diff-file", "{seed_dir}/billing-toy/pr.diff", "--changed-files", "billing.py",
                 "--max-attempts", "3"))
    return cfg, case


def test_every_flag_the_server_can_pass_is_a_cli_flag(tmp_path):
    cfg, case = billing_case(tmp_path)
    argv = build_argv(case, cfg, tmp_path / "job", tmp_path / "job" / "sbx" / "case_repo", json_output=True)
    passed = {a for a in argv if a.startswith("--")}
    assert passed <= cli_flags(), passed - cli_flags()
    assert set(ALLOWED_FLAGS) <= cli_flags(), set(ALLOWED_FLAGS) - cli_flags()
    assert "--sandbox" not in argv


def test_child_env_keeps_the_real_home_so_the_sandbox_hides_it(tmp_path):
    cfg, _ = billing_case(tmp_path)
    assert child_env(cfg, tmp_path / "job")["HOME"] == os.path.expanduser("~")


def test_sandbox_does_not_expose_the_parents_environment(tmp_path):
    """The canary stands in for TOKEN_FACTORY_API_KEY, which the demo server passes to cli.py.
    Generated test code must not be able to read it."""
    code = ("import sys, tempfile\nfrom sandbox_client import LocalSandboxClient\n"
            "with tempfile.TemporaryDirectory() as t:\n"
            "    s = LocalSandboxClient(cwd=t)\n"
            f"    r = s.run(sys.executable + ' -c \"import os; print(os.environ.get(\\'TOKEN_FACTORY_API_KEY\\', \\'<not visible>\\'))\"')\n"
            "    print(r.stdout.strip())\n"
            "    print(s.run(sys.executable + ' -c \"import pytest, coverage\"').returncode)\n")
    r = in_section_c("import _paths\n" + code, env={**os.environ, "TOKEN_FACTORY_API_KEY": CANARY})
    assert r.stdout.strip().splitlines() == ["<not visible>", "0"], r.stdout + r.stderr


def test_server_argv_runs_the_real_cli_and_the_dump_renders(tmp_path):
    """The argv build_argv makes (plus --generator stub, so no model is called), run against our
    real cli.py: git clone, coverage and pytest inside bwrap, then --json-output, then the site."""
    cfg, case = billing_case(tmp_path)
    work = tmp_path / "runs" / "job1"
    staged = work / "sbx" / "case_repo"
    (work / "sbx").mkdir(parents=True)
    subprocess.run(["git", "clone", "--quiet", "--local", str(cfg.seed_dir / "billing-toy" / "repo"), str(staged)],
                   check=True, capture_output=True)
    argv = build_argv(case, cfg, work, staged, json_output=True) + ["--generator", "stub"]
    r = subprocess.run(argv, cwd=ROOT, env=child_env(cfg, work), capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-2000:]
    dump = json.loads((work / "result.json").read_text())
    assert dump["counts"]["gaps_found"] == 3 and dump["counts"]["verified"] == 3
    attempts = [a for rec in dump["records"] for a in rec["attempts"]]
    assert any(a["verdict"]["status"] == "fail" for a in attempts), "the retry (a real failed attempt) must be in the dump"
    assert all({"attempt", "tier", "code", "verdict"} <= set(a) for a in attempts)
    assert dump["report_markdown"] == (work / "report.md").read_text()
    page = render_case("Pipeline dump", {"result": dump, "recorded_at": "2026-10-20T00:00:00Z",
                                         "commit_sha": "abcdef1234", "provenance": "test-fixture"}, "")
    assert "Attempt 1" in page and "calculate_discount" in page


@pytest.fixture(autouse=True)
def _needs_bwrap():
    if subprocess.run(["sh", "-c", "command -v bwrap"], capture_output=True).returncode != 0:
        pytest.skip("bubblewrap not installed")
