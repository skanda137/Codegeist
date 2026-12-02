"""Opt-in mutation score per verified test (--mutants N / PipelineConfig.mutants_per_gap).
Real pipeline on the billing fixture in the bwrap sandbox, stub generator (no network, no LLM)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _paths  # noqa: E402,F401
import generator_stub  # noqa: E402
import mutants  # noqa: E402
from demo_pipeline import build_fixture_repo  # noqa: E402
from pipeline_models import PipelineConfig  # noqa: E402
from run_pipeline import run_pipeline  # noqa: E402
from sandbox_client import LocalSandboxClient  # noqa: E402
from test_cli_json_output import _run_cli  # noqa: E402


def _pipeline(tmp_path, n):
    (tmp_path / "src").mkdir()
    (tmp_path / "sbx").mkdir()
    url, diff, sha = build_fixture_repo(tmp_path / "src")
    sb = LocalSandboxClient(str(tmp_path / "sbx"), ro_paths=[url])  # local repo visible read-only, as cli.py does
    result = run_pipeline(sb, url, sha, diff, ["billing.py"], config=PipelineConfig(mutants_per_gap=n),
                          generate=generator_stub.generate_test)
    return sb, result


def test_json_has_a_mutation_score_for_each_verified_test(monkeypatch, tmp_path):
    out = _run_cli(monkeypatch, tmp_path, "mut", "--mutants", "6", "--json-output", "{out}/result.json")
    records = json.loads((out / "result.json").read_text())["records"]
    verified = [r for r in records if r["final_status"] == "verified_pass"]
    assert verified
    for r in verified:
        assert set(r["mutation"]) == {"killed", "total", "timed_out"}
        assert 0 <= r["mutation"]["killed"] <= r["mutation"]["total"] <= 6
    assert any(r["mutation"]["total"] > 0 for r in verified)


def test_without_the_flag_mutation_is_null(monkeypatch, tmp_path):
    out = _run_cli(monkeypatch, tmp_path, "nomut", "--json-output", "{out}/result.json")
    records = json.loads((out / "result.json").read_text())["records"]
    assert records and all(r["mutation"] is None for r in records)


def test_cap_is_respected_and_the_repo_is_left_unmutated(tmp_path):
    sb, result = _pipeline(tmp_path, 1)
    scored = [r.mutation for r in result.records if r.mutation is not None]
    assert scored and all(m["total"] <= 1 for m in scored)
    # Tracked files unmodified (untracked .coverage/coverage.xml come from find_gaps' baseline run).
    status = sb.run("cd checked_out_repo && git status --porcelain --untracked-files=no")
    assert status.ok and status.stdout.strip() == "", status.stdout
    assert not sb.run(f"test -e checked_out_repo/{mutants.TEST_FILE}").ok


def test_eval_mutation_check_uses_the_same_mutation_operators():
    sys.path.insert(0, str(HERE.parents[1] / "eval"))
    import mutation_check
    assert mutation_check.sites is mutants.sites and mutation_check.mutate is mutants.mutate


# ------------------------------------------------ time budget (fake sandbox, fake clock) ----
from types import SimpleNamespace  # noqa: E402

from sandbox_client import CommandResult  # noqa: E402

SRC = "def f(a, b):\n    if a == b:\n        return a + b\n    return a - b\n"


class HangingSandbox:
    """Baseline passes in 1 s; every mutant loops until its timeout (returncode 124). `clock` is
    simulated time: each run adds the seconds it would take, so nothing really sleeps."""
    def __init__(self, files):
        self.clock, self.files, self.timeouts = 0.0, dict(files), []

    def now(self):
        return self.clock

    def read_file(self, p):
        return self.files[p]

    def write_file(self, p, c):
        self.files[p] = c
        return CommandResult("", "", 0)

    def run(self, cmd, timeout=120, network=False):
        if "rm -f" in cmd:
            return CommandResult("", "", 0)
        if all(c == SRC for p, c in self.files.items() if p.startswith("r/m")):
            self.clock += 1
            return CommandResult("", "", 0)
        self.timeouts.append(timeout)
        self.clock += timeout
        return CommandResult("", "[timed out]", 124)


def _verified(i):
    gap = SimpleNamespace(file=f"m{i}.py", start_line=1, end_line=4)
    return SimpleNamespace(gap=gap, final_status="verified_pass", best_candidate=SimpleNamespace(code="def test_x(): pass"),
                           mutation=None, mutation_skipped=None, seconds=0.0)


def test_timed_out_mutants_get_a_short_timeout_and_are_not_counted_as_killed():
    sb = HangingSandbox({"r/m0.py": SRC})
    score = mutants.mutation_score(sb, "r", "m0.py", 1, 4, "def test_x(): pass", 6, mutant_timeout=20, clock=sb.now)
    assert sb.timeouts == [20] * 6
    assert score == {"killed": 0, "total": 0, "timed_out": 6}
    assert sb.files["r/m0.py"] == SRC


def test_the_job_mutation_budget_is_never_exceeded_and_the_rest_are_marked():
    """Worst case before the fix: 5 verified gaps x (1 + 6 x 120 s) = 3605 s, past the 600 s job timeout."""
    sb = HangingSandbox({f"r/m{i}.py": SRC for i in range(5)})
    records = [_verified(i) for i in range(5)]
    mutants.score_records(records, sb, "r", mutants_per_gap=6, mutant_timeout=20, budget_seconds=180, clock=sb.now)
    assert sb.clock <= 180
    assert records[0].mutation == {"killed": 0, "total": 0, "timed_out": 6}
    assert [r.mutation for r in records[1:]] == [None] * 4
    assert [r.mutation_skipped for r in records] == [None, "budget", "budget", "budget", "budget"]
    assert all(sb.files[f"r/m{i}.py"] == SRC for i in range(5)), "every module restored"


def test_cli_with_no_mutation_budget_marks_every_verified_test(monkeypatch, tmp_path):
    out = _run_cli(monkeypatch, tmp_path, "budget", "--mutants", "6", "--mutation-budget", "0",
                   "--json-output", "{out}/result.json")
    records = json.loads((out / "result.json").read_text())["records"]
    verified = [r for r in records if r["final_status"] == "verified_pass"]
    assert verified
    assert all(r["mutation"] is None and r["mutation_skipped"] == "budget" for r in verified)
