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
        assert set(r["mutation"]) == {"killed", "total"}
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
