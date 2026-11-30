"""Recording demo: the toy billing PR, verified end to end with live Nemotron.

    . ~/tgvenv/bin/activate && set -a && . ./.env && set +a
    python scripts/demo_live.py            # live Nemotron on Token Factory
    python scripts/demo_live.py --stub     # offline fallback, no API key needed

Act 1 shows the verifier rejecting a green test that never takes the untested
branch. Act 2 runs the full pipeline with the real generator (section-b), which
is patched in here because run_pipeline.py still imports the stub.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# section-b last: it holds an empty run_pipeline.py that would shadow section-c's.
for sub in ("section-b", "section-c", "section-a"):
    sys.path.insert(0, str(ROOT / "files-c" / sub))

import run_pipeline as rp  # noqa: E402
from demo_pipeline import build_fixture_repo  # noqa: E402
from models import CandidateTest  # noqa: E402
from pipeline_models import PipelineConfig  # noqa: E402
from sandbox_client import LocalSandboxClient  # noqa: E402
from verifier import find_gaps, verify_test  # noqa: E402

REPO = "checked_out_repo"
LAZY_TEST = """def test_discount_is_green():
    from billing import calculate_discount
    assert calculate_discount(100.0, is_member=True) == 80.0
"""


def banner(text: str) -> None:
    print(f"\n{'=' * 70}\n  {text}\n{'=' * 70}", flush=True)


def act1(sandbox, url, diff, sha) -> None:
    banner("ACT 1 - a green test is not a useful test")
    rp.checkout_repo(sandbox, REPO, url, sha)
    gaps = find_gaps(sandbox, REPO, diff, ["billing.py"])
    print(f"find_gaps on the PR: {len(gaps)} gap(s) the existing suite never executes")
    for g in gaps:
        print(f"  - {g}")
    branch_gap = next(g for g in gaps if g.reason == "partial_branch")
    print(f"\nCandidate test for {branch_gap}:\n")
    print(LAZY_TEST)
    v = verify_test(sandbox, REPO, CandidateTest(LAZY_TEST, branch_gap, "hand-written"))
    print(f"pytest status : {v.status.upper()}")
    print(f"took the missing branch: {v.coverage_hit}")
    print(f"VERDICT       : {'ACCEPTED' if v.verified else 'REJECTED - passes, but proves nothing about the gap'}")


def act2(sandbox, url, diff, sha, live: bool) -> None:
    banner("ACT 2 - full pipeline: " + ("live Nemotron on Nebius Token Factory" if live else "stub generator"))
    if live:
        import generator as g
        # Model IDs only. Never print g._provider(): its first value is the API key.
        for var in ("TOKEN_FACTORY_MODEL_NANO", "TOKEN_FACTORY_MODEL_SUPER", "TOKEN_FACTORY_MODEL_ULTRA"):
            print(f"  {var:26s} -> {os.getenv(var, '(unset)')}")

        def real_generate(gap, example_tests, attempt=1, prior_failure=None, source=None):
            source = source if source is not None else sandbox.read_file(f"{REPO}/{gap.file}")
            t0 = time.monotonic()
            c = g.generate_test(gap, example_tests, attempt, prior_failure, source=source)
            print(f"  [{gap}] attempt {attempt}: {c.model_tier_used} wrote a test in {time.monotonic() - t0:.1f}s",
                  flush=True)
            return c

        generate = real_generate
    else:
        import generator_stub
        generate = generator_stub.generate_test

    # Pass generate= explicitly: run_pipeline's default is bound to the LLM generator at import.
    r = rp.run_pipeline(sandbox, url, sha, diff, ["billing.py"],
                        config=PipelineConfig(max_attempts_per_gap=3), repo_path=REPO, generate=generate)
    banner("RESULT")
    for rec in r.records:
        trail = ", ".join(f"{c.model_tier_used}:{'OK' if v.verified else v.status + ('/missed-gap' if v.status == 'pass' else '')}"
                          for c, v in zip(rec.attempts, rec.verifications))
        print(f"  {'VERIFIED ' if rec.final_status == 'verified_pass' else 'NOT VERIFIED'}  {rec.gap}\n      attempts: {trail}")
    print(f"\n{r.gaps_found} gaps | {r.tests_generated} tests generated | "
          f"{r.tests_verified_pass} verified | {r.duration_seconds:.1f}s")
    out = Path.home() / "vtga-video" / "demo_report.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(r.report_markdown, encoding="utf-8")
    print(f"full markdown report: {out}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stub", action="store_true", help="use the deterministic stub instead of Nemotron")
    ap.add_argument("--act", choices=["1", "2", "all"], default="all")
    args = ap.parse_args()
    live = not args.stub
    if live and not os.getenv("TOKEN_FACTORY_API_KEY"):
        sys.exit("TOKEN_FACTORY_API_KEY not set: source .env first, or pass --stub")

    with tempfile.TemporaryDirectory() as tmp:
        url, diff, sha = build_fixture_repo(Path(tmp))
        sandbox = LocalSandboxClient(cwd=tmp)
        if args.act in ("1", "all"):
            act1(sandbox, url, diff, sha)
        if args.act in ("2", "all"):
            act2(sandbox, url, diff, sha, live)


if __name__ == "__main__":
    main()
