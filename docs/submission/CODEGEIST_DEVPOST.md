# Devpost draft (Codegeist 2026), DRAFT, Dec 5

Every number below must be re-checked against `docs/evidence` before submission (P9). `[CHECK]` marks a claim
not yet verified for the Forge version.

## Name
Verified Test Gaps: tests that prove they ran the code your PR changed

## Elevator pitch (under 200 characters)
A Bitbucket panel that finds the lines a pull request left untested and delivers tests that are only accepted
after they ran in a sandbox and actually executed those lines.

## What it does
- Runs the PR's existing tests with branch coverage and joins the result with the PR's diff. That gives each new
  or changed line nobody tests, and each `if` where one side was never taken.
- For each gap, NVIDIA Nemotron (Nano first, escalating to Super and then Ultra on failure) writes one pytest test.
- A test counts only if it **passes**, **runs the gap** (for a half-tested `if`, takes the branch that was never
  taken) and **asserts something non-constant**. It is run in a bubblewrap sandbox with no network. A small
  mutation check shows how many deliberate code changes the test catches.
- In Bitbucket: a pull-request panel with every gap, its verified test and its mutation score.
  In Rovo: a **Ship check** agent answers "is this PR safe to ship?" from the same results, and never says a
  PR is correct.

## Why
Coverage percentages are easy to game. Atlassian's own write-up of agent-written tests reports coverage going up
while the mocks were noise `[CHECK: quote exactly or drop]`. A green test that never runs the new lines proves
nothing. We reject such tests by construction, and we show the evidence.

## How we built it
- Forge app (UI Kit panel, resolvers, `rovo:agent` and an action) reads the PR and its diff with
  `requestBitbucket` and sends only identifiers and the diff to our backend over HTTPS with a shared secret.
- Python backend (FastAPI, SQLite job queue): clones public Bitbucket repos on the host, then runs every repo
  and test command inside bubblewrap (no network, read-only host, secrets scrubbed, state directory hidden).
- Limits that survive restarts: per installation, global per day, a job deadline that returns partial results
  rather than nothing, and a 30 s cap per model request.

## Results (measured, with caveats)
| Set | Gaps attempted | Closed | Closed by Nano on attempt 1 | Note |
|---|---|---|---|---|
| Seeded repos, run C | 54 | 54 | 37 | **in-sample**: the fixes were found on these repos |
| Held-out repos | 69 | 61 (88%) | 36 (52%) | **not independent**: written by the same AI agent that fixed the generator |
| Independent real-repo PRs | `[P7]` | | | PRs picked by a person, PR tests dropped |
Mutation check on run C's verified tests: 99 of 147 mutants killed (67%, a lower bound: survivors include
equivalent mutants).

## Challenges
- Two bugs that the evals found in our own pipeline, not in the model: generated tests missing `import pytest`, and
  a prompt with unnumbered code. Fixing them took Nano's first-attempt rate from 25-31% to 69% (in-sample).
- A cross-tenant leak we found with a canary test: code under test could read the job database. Fixed by hiding
  the state directory inside the sandbox.

## Existing project disclosure
The verification engine and eval harness were built for the Nebius x NVIDIA hackathon (Oct 2026; repo
`github.com/skanda137/NVIDIA`, boundary commit `95eef4e`). For Codegeist we built on Forge: the Bitbucket PR panel,
the Rovo agent and action, the job API and its limits, the Bitbucket staging path, the mutation score, the job
deadline and the hardening. See the README's Provenance section for the exact list.

## Privacy
The PR's diff and source code are sent to Nebius Token Factory for the model calls. Only public repositories are
accepted.

## Category and bonus
Apps for Software Teams. Bonus: Best Agents (`rovo:agent` and `rovo:action`).
