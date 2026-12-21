"""Opt-in raw prompt/reply log (VTGA_LLM_LOG_DIR). Fake LLM only; conftest.py blocks the network.

Why: run C's lint rejections could not be explained because raw replies were never saved
(PROJECT_CONTEXT section 16). The log must record each model call without changing what the
generator sends or returns, and must never contain the API key or any other environment value."""
import hashlib
import json

import pytest

import generator as g
from models import Gap

SOURCE = "def apply(price, code):\n    if code == 'VIP':\n        return price * 0.8\n    return price\n"
GAP = Gap(file="shop/pricing.py", start_line=2, end_line=2, function_context="apply",
          reason="partial_branch", missing_branches=("2:3",))
GOOD = "```python\nfrom shop.pricing import apply\n\ndef test_vip():\n    assert apply(100, 'VIP') == 80\n```"
BAD = "```python\ndef test_vip():\n    assert True\n```"
CANARY = "nvapi-FAKE-CANARY-LOG-456"
FIELDS = {"time", "gap", "tier", "attempt", "call", "prompt_sha256", "raw_reply", "extracted_code", "lint_problems"}


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("TOKEN_FACTORY_API_KEY", CANARY)
    monkeypatch.setenv("TOKEN_FACTORY_BASE_URL", "https://fake-base.invalid/v1/")
    monkeypatch.setenv("TOKEN_FACTORY_MODEL_NANO", "fake/model-nano-id")
    monkeypatch.setenv("TOKEN_FACTORY_MODEL_SUPER", "fake/model-super-id")
    monkeypatch.setenv("TOKEN_FACTORY_MODEL_ULTRA", "fake/model-ultra-id")


class FakeLLM:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def __call__(self, model, messages, temperature):
        self.calls.append(messages)
        return self.replies.pop(0)


def log_lines(d):
    return [json.loads(line) for f in sorted(d.glob("*.jsonl")) for line in f.read_text().splitlines()]


def test_nothing_is_written_when_the_variable_is_unset(env, monkeypatch, tmp_path):
    monkeypatch.delenv("VTGA_LLM_LOG_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    g.generate_test(GAP, [], source=SOURCE, llm=FakeLLM(GOOD))
    assert list(tmp_path.rglob("*")) == []


def test_one_line_per_model_call_including_the_repair_round(env, monkeypatch, tmp_path):
    monkeypatch.setenv("VTGA_LLM_LOG_DIR", str(tmp_path / "log"))
    llm = FakeLLM(BAD, GOOD)
    out = g.generate_test(GAP, [], attempt=2, prior_failure="AssertionError", source=SOURCE, llm=llm)
    first, repair = log_lines(tmp_path / "log")
    assert set(first) == FIELDS and set(repair) == FIELDS
    assert (first["call"], repair["call"]) == ("first", "repair")
    assert first["gap"] == str(GAP) and first["tier"] == "nemotron-super" and first["attempt"] == 2
    assert first["raw_reply"] == BAD and first["lint_problems"] and repair["lint_problems"] == []
    assert repair["extracted_code"] == out.code
    for line, messages in zip((first, repair), llm.calls):
        assert line["prompt_sha256"] == hashlib.sha256(json.dumps(messages, sort_keys=True).encode()).hexdigest()


def test_a_rejected_candidate_is_logged_before_the_error(env, monkeypatch, tmp_path):
    monkeypatch.setenv("VTGA_LLM_LOG_DIR", str(tmp_path))
    with pytest.raises(g.CandidateRejected):
        g.generate_test(GAP, [], source=SOURCE, llm=FakeLLM(BAD, BAD))
    assert [line["call"] for line in log_lines(tmp_path)] == ["first", "repair"]


def test_the_key_and_other_environment_values_never_reach_the_log(env, monkeypatch, tmp_path):
    monkeypatch.setenv("VTGA_LLM_LOG_DIR", str(tmp_path))
    g.generate_test(GAP, [], attempt=3, source=SOURCE, llm=FakeLLM(BAD, GOOD))
    text = "".join(f.read_text() for f in tmp_path.glob("*.jsonl"))
    assert text, "nothing was logged"
    for secret in (CANARY, "fake-base.invalid", "fake/model-ultra-id"):
        assert secret not in text
