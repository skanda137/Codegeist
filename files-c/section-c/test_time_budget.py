"""Job wall-clock budget (PipelineConfig.deadline_seconds / cli.py --deadline).

Simulated clock: fake find_gaps, verify_test and model call each advance the clock by what they
could take at worst (suite run 300 s, verify 120 s, model call 30 s), so nothing really sleeps
and no model or network is called."""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _paths  # noqa: E402,F401
import run_pipeline as rp  # noqa: E402
from models import CandidateTest, Gap, VerificationResult  # noqa: E402
from pipeline_models import PipelineConfig  # noqa: E402

SUITE, VERIFY, MODEL = 300, 120, 30   # verifier.SUITE_TIMEOUT, CANDIDATE_TIMEOUT; a slow model call
GAPS = [Gap("m.py", i * 10, i * 10 + 2, "f", "uncovered") for i in range(1, 6)]  # 5 gaps = backend max_gaps


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture
def sim(monkeypatch):
    """The first gap's first test verifies; every other test fails after the full verify timeout."""
    clock = Clock()

    def find_gaps(sandbox, repo_path, diff, files):
        clock.t += SUITE
        return list(GAPS)

    def verify_test(sandbox, repo_path, candidate):
        clock.t += VERIFY
        ok = candidate.target_gap == GAPS[0] and candidate.attempt_number == 1
        return VerificationResult("pass" if ok else "fail", ok, "ok" if ok else "assert failed")

    def generate(gap, examples, attempt, prior_failure, source):
        clock.t += MODEL
        return CandidateTest(code=f"def test_{attempt}(): assert f() == 1", target_gap=gap,
                             model_tier_used="fake", attempt_number=attempt)

    monkeypatch.setattr(rp, "checkout_repo", lambda *a, **k: None)
    monkeypatch.setattr(rp, "collect_example_tests", lambda *a, **k: [])
    monkeypatch.setattr(rp, "find_gaps", find_gaps)
    monkeypatch.setattr(rp, "verify_test", verify_test)
    sandbox = type("SB", (), {"read_file": lambda self, p: "def f():\n    return 1\n"})()

    def run(config):
        result = rp.run_pipeline(sandbox, "repo", "abc1234", "diff", ["m.py"], config=config,
                                 generate=generate, clock=clock)
        return result, clock.t
    return run


def test_without_a_deadline_the_worst_case_passes_the_600_s_job_timeout(sim):
    """The bug: the backend kills cli.py at 600 s and the user gets no result at all."""
    result, seconds = sim(PipelineConfig(max_attempts_per_gap=3, max_gaps=5))
    # 300 suite + 150 (gap 1) + 4 x (120 reuse check + 3 x 150 attempts) = 2730 s
    assert seconds == 2730 and seconds > 600
    assert [r.final_status for r in result.records] == ["verified_pass"] + ["exhausted"] * 4


def test_the_deadline_stops_new_work_and_keeps_what_is_done(sim):
    result, seconds = sim(PipelineConfig(max_attempts_per_gap=3, max_gaps=5, deadline_seconds=540))
    assert seconds <= 540  # 600 s job timeout minus 60 s headroom
    assert [r.final_status for r in result.records] == ["verified_pass"] + ["skipped_time"] * 4
    assert result.records[0].best_candidate.code  # the verified test is kept
    assert result.gaps_skipped_time == 4
    assert "skipped (time budget)" in result.report_markdown


def test_a_gap_cut_short_between_attempts_keeps_its_attempts(sim):
    # 300 suite + 150 gap 1 + 120 reuse + 150 first attempt of gap 2 = 720; next attempt needs 120 more.
    result, seconds = sim(PipelineConfig(max_attempts_per_gap=3, max_gaps=5, deadline_seconds=800))
    assert seconds <= 800
    gap2 = result.records[1]
    assert gap2.final_status == "skipped_time" and len(gap2.attempts) == 1


def test_cli_writes_partial_json_when_the_deadline_has_passed(monkeypatch, tmp_path):
    """Real cli.py on the billing fixture (bwrap sandbox, stub generator): with a 1 s deadline every
    gap is skipped_time, the JSON is still written and the counts say so."""
    import json
    from test_cli_json_output import _run_cli
    out = _run_cli(monkeypatch, tmp_path, "late", "--deadline", "1", "--json-output", "{out}/result.json")
    data = json.loads((out / "result.json").read_text())
    assert data["counts"]["gaps_found"] == 3
    assert data["counts"]["skipped_time"] == 3
    assert [r["final_status"] for r in data["records"]] == ["skipped_time"] * 3


def test_stalled_model_calls_cannot_push_the_job_past_the_deadline(monkeypatch, sim):
    """Every model call takes its full bound (generator.LLM_CALL_TIMEOUT per try, all tries, first
    call and repair). An attempt only starts if that plus one verify run still fits."""
    import generator as g
    per_attempt = g.LLM_CALL_TIMEOUT * (g.LLM_MAX_RETRIES + 1) * g.LLM_CALLS_PER_ATTEMPT
    monkeypatch.setattr(sys.modules[__name__], "MODEL", per_attempt)
    result, seconds = sim(PipelineConfig(max_attempts_per_gap=3, max_gaps=5, deadline_seconds=540))
    assert seconds <= 540
    assert result.records[0].final_status == "verified_pass"


def test_a_failed_model_call_spends_the_attempt_instead_of_failing_the_job(monkeypatch, sim):
    """With no SDK retries, connection errors and 5xx must cost one attempt, as timeouts and 429 do."""
    import httpx
    import openai
    req = httpx.Request("POST", "http://127.0.0.1/v1/chat/completions")
    errors = [openai.APIConnectionError(request=req),
              openai.InternalServerError("boom", response=httpx.Response(500, request=req), body=None)]
    assert all(isinstance(e, rp.TRANSIENT_LLM_ERRORS) for e in errors)
