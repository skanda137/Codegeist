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
                              "verified": 3, "not_verified": dump["counts"]["not_verified"], "errored": 0}
    assert dump["report_markdown"] == (out / "report.md").read_text()
    assert [r["final_status"] for r in dump["records"]] == ["verified_pass"] * 3
    attempts = [a for r in dump["records"] for a in r["attempts"]]
    assert all(set(a) == {"attempt", "tier", "code", "verdict"} for a in attempts)
    assert any(a["verdict"]["status"] == "fail" for a in attempts), "the stub's failing first attempt is recorded"
    assert {"file", "start_line", "end_line", "function_context", "reason", "label"} == set(dump["records"][0]["gap"])
