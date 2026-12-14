# Verified Test-Gap Agent: written description

Nebius x NVIDIA Global AI Hackathon, Coding & Agentic Engineering track.

## The problem

AI coding tools can write tests that pass without testing anything. A test that imports
a module and asserts `True` is green, and a test that calls the wrong function is green
too. Reviewers then have to read every generated test to find out whether it covers the
code the pull request changed.

## What it does

Given a pull request, the agent:

1. **Finds the gaps.** It checks out the PR in a sandbox and runs the repo's own suite
   under branch coverage. It intersects the result with the diff, giving the new or
   changed lines that no test executes, plus half-tested `if` statements whose other
   branch is never taken. This step is deterministic and uses no LLM.
2. **Writes a test for each gap** with NVIDIA Nemotron 3 on Nebius Token Factory. The
   prompt shows the function with numbered lines, marks the target lines, and includes
   the repo's existing test style. It starts with Nano and escalates to Super, then Ultra,
   only when a cheaper model's test fails verification.
3. **Keeps a test only if it is verified.** The test must pass and must provably execute
   the gap under coverage. For a partial branch it must take the branch the suite never
   took. A green test that touches nothing is rejected. A static lint also rejects tests
   with no real assertion or with undefined names, and asks the model once for a repair.
4. **Reports** every gap: closed (with the test, the model tier and the attempt number),
   or exhausted (with the reason each attempt failed).

Every repo command and every generated test runs inside a `bubblewrap` sandbox. The root
filesystem is read-only, `/tmp` is private, the host home directory and the Windows drives
are hidden, and API keys are scrubbed from the environment. Network is off except while
cloning and installing dependencies.

## How we use Nebius and NVIDIA

- **NVIDIA Nemotron 3 (Nano 30B, Super 120B, Ultra 550B)** writes the tests. The tiers
  form a cost ladder: in our post-fix eval, Nano closed 69% of generated gaps on the first
  attempt, and Super and Ultra handled the rest.
- **Nebius Token Factory** serves all three tiers through its OpenAI-compatible API. Every
  test-generation call at runtime goes there: about 460 calls in our evaluations, with no
  API errors. We disable Nemotron's reasoning mode with
  `chat_template_kwargs.enable_thinking=False`, so the token budget goes to the test.
- **What we did not use:** Nebius Sandboxes. We could not install its CLI (see our
  feedback), so isolation is local `bubblewrap`. Nebius is our inference provider only.

## Test generation with Nemotron 3 (generator section)

**Three tiers, cheapest first.** Every gap starts with Nemotron 3 Nano (30B-A3B) on Nebius
Token Factory. If its test fails verification, the retry goes to Super (120B-A12B), then
Ultra (550B-A55B). The temperature rises a little on each retry: 0.2, 0.4, then 0.6.
Nemotron 3 reasons by default and ignores system-prompt switches, so every call sets
`chat_template_kwargs.enable_thinking=False`. Otherwise reasoning eats the token budget.

**What the prompt contains:**
- the file, an import hint, the target lines, and why the gap exists. For a half-tested
  `if`, the prompt names the branch that was never taken, for example "from line 22 to
  line 23";
- the enclosing function, with each line numbered and the target lines marked;
- up to three of the repo's own tests, for style;
- on a retry, the sandbox's real failure text.

The rules ask for exactly one test with a real assertion, no network and no randomness.

**Lint, then one repair call.** The generated code is checked statically before anything
runs. It must:
- parse, and contain a test function;
- assert something that is not a constant, or use `pytest.raises`;
- avoid banned modules such as `subprocess` and `socket`;
- use no names it never imports or defines.

If a check fails, the model gets the exact problem back once. If the code still fails,
that attempt is rejected and the next tier takes over.

We ran the lint on 2,204 passing human-written tests. The undefined-name check flagged
none. The assertion check flagged 27 (1.2%): 7 are smoke tests that check nothing, and
the other 20 check through a helper or a hand-written `raise`.

**Results.** One row per eval run. Each gap is counted once per repeat, so the unit is the
gap-run. The seeded runs cover 4 repos, 29 gaps and 3 repeats (87 gap-runs each). The
held-out run covers 3 repos, 23 gaps and 3 repeats (69 gap-runs).

| Run | Gap-runs where the model wrote a test | Closed by reuse (no LLM call) | Nano on attempt 1 | Closed (model-written) | Exhausted |
|---|---|---|---|---|---|
| A, pre-fix, seeded | 59 | 28 | 18 (31%) | 46 (78%) | 13 |
| B, pre-fix, seeded | 56 | 31 | 14 (25%) | 47 (84%) | 9 |
| C, post-fix, seeded, **in-sample** | 54 | 33 | 37 (69%) | 54 (all, in-sample) | 0 |
| Held-out, post-fix, **repos written by the same agent that fixed the generator** | 69 | 0 | 36 (52%) | 61 (88%) | 8 |

Percentages are of the model-written gap-runs. Runs A and B found two bugs in our own
generator. Generated tests were missing imports, often `pytest.raises` without
`import pytest`. And the prompt did not show line numbers. Run C reruns the repos those
fixes were found on, so it is in-sample.

On the held-out repos, Super rescued 20 gap-runs and Ultra 5. By repo: ledger 15/21,
logscan 23/24, ratefeed 23/24. One ledger gap (`ledger.py:34-40`, `load_entries`) failed
in all three repeats. 7 of the 8 exhausted gap-runs ended on a field, constructor
keyword or class name the code does not define. The prompt shows only the function under
test, and those names are defined elsewhere in the file. The 8th ended in
`ValueError: ISO string too short`.

A fourth held-out repo declares its dependency only in `pyproject.toml`. Its suite failed
at collection, so it has no result:
`E   ModuleNotFoundError: No module named 'yaml'`.

**How strong are the tests?** A mutation check on run C's verified tests killed 99 of the
147 mutants of the gap lines (67%). The survivors include equivalent mutants, so this is
a lower bound. Loop gaps scored 90%. Exception-path gaps scored 50%: the tests tend to
check the exception type rather than the state or value afterwards. We read a random
sample of 10 verified tests from run C, and all 10 check a value.

**Caveats.** The post-fix seeded numbers are in-sample, because the fixes were found on
those same repos. The held-out repos are new code but were written by the same agent that
diagnosed and fixed the generator, so they are not an independent test. "Verified" means
the test passes, executes the gap and asserts something non-constant. It does not mean
the test catches every bug.

## Results

All numbers come from reports committed in `docs/evidence/`. The eval results are in
the table above.

**Real public PRs.** We ran 4 merged PRs from sqlparse, boltons and more-itertools. All
four checked out, installed and ran green in the sandbox. All four had 0 gaps, because
merged PRs ship with tests. We then removed each PR's own tests: boltons #453 had 1 gap,
which Nano closed on its first attempt. The evidence from real repos is that one gap.

## Limitations

- Runs on Linux or WSL2 only, with bubblewrap installed.
- Installs dependencies from `requirements.txt` only. Dependencies declared only in
  `pyproject.toml` are not installed; our held-out probe confirms this.
- The prompt shows only the function under test, so tests can invent constructor fields
  or class names (7 of 8 exhausted held-out gap-runs).
- "Verified" means the test passes, executes the gap and asserts something non-constant.
  It does not mean the test catches every bug: a third of the mutants survived (run C's
  tests only).
- The held-out repos were written by the same agent that diagnosed and fixed the
  generator. They are new code, but not an independent test.

## Try it

See the README's Quick start. The offline demo needs no credentials: run
`cd files-c/section-c && python demo_pipeline.py`. To run against a public PR, from the
same directory:
`python cli.py --pr-url https://github.com/<owner>/<repo>/pull/<n> --install-deps`.
