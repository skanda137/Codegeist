"""cli.py --json-output: an extra structured dump; without the flag nothing else is written.
Runs the real pipeline in the bwrap sandbox with --generator stub (no network, no LLM)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cli  # noqa: E402
from demo_pipeline import build_fixture_repo  # noqa: E402


def _run_cli(monkeypatch, tmp_path, name, *extra):
    (tmp_path / f"{name}-src").mkdir()
    url, diff, sha = build_fixture_repo(tmp_path / f"{name}-src")
    out = tmp_path / f"{name}-out"
    out.mkdir()
    (tmp_path / f"{name}.diff").write_text(diff)
    monkeypatch.setattr(sys, "argv", [
        "cli.py", "--repo-url", url, "--ref", sha, "--diff-file", str(tmp_path / f"{name}.diff"),
        "--changed-files", "billing.py", "--generator", "stub", "--sandbox-cwd", str(tmp_path / f"{name}-sbx"),
        "--output", str(out / "report.md"), *[a.format(out=out) for a in extra]])
    cli.main()
    return out


def test_without_json_output_only_the_report_is_written(monkeypatch, tmp_path):
    out = _run_cli(monkeypatch, tmp_path, "plain")
    assert sorted(p.name for p in out.iterdir()) == ["report.md"]


def test_json_output_dumps_every_gap_attempt_and_the_report(monkeypatch, tmp_path):
    out = _run_cli(monkeypatch, tmp_path, "json", "--json-output", "{out}/result.json")
    dump = json.loads((out / "result.json").read_text())
    assert dump["counts"] == {"gaps_found": 3, "tests_generated": dump["counts"]["tests_generated"],
                              "verified": 3, "not_verified": dump["counts"]["not_verified"], "errored": 0,
                              "closed_by_earlier_test": 2, "skipped_budget": 0, "skipped_time": 0}
    assert dump["report_markdown"] == (out / "report.md").read_text()
    assert [r["final_status"] for r in dump["records"]] == ["verified_pass"] * 3
    attempts = [a for r in dump["records"] for a in r["attempts"]]
    assert all(set(a) == {"attempt", "tier", "code", "verdict"} for a in attempts)
    assert any(a["verdict"]["status"] == "fail" for a in attempts), "the stub's failing first attempt is recorded"
    assert {"file", "start_line", "end_line", "function_context", "reason", "label",
            "missing_branches"} == set(dump["records"][0]["gap"])


def test_json_output_carries_missing_branches_and_reuse_counts(monkeypatch, tmp_path):
    """The Forge PR panel needs to say WHICH branch was untaken, and how many gaps a reused
    test closed or the budget skipped; PipelineResult has these, so the dump must too."""
    out = _run_cli(monkeypatch, tmp_path, "mb", "--json-output", "{out}/result.json")
    dump = json.loads((out / "result.json").read_text())
    by_reason = {r["gap"]["reason"]: r for r in dump["records"]}
    assert by_reason["partial_branch"]["gap"]["missing_branches"] == ["5:8"]
    assert by_reason["uncovered"]["gap"]["missing_branches"] == []
    assert dump["counts"]["closed_by_earlier_test"] == 2
    assert dump["counts"]["skipped_budget"] == 0
    assert all(isinstance(r["seconds"], float) for r in dump["records"])
