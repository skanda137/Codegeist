# Devpost text (Codegeist 2026), DRAFT

Numbers were checked against `docs/evidence` on 2026-12-14 (review table: `docs/submission/NUMBERS_CHECK.md`).
Nothing below may be claimed as working until its line in the checklist is ticked.

## Checklist before submitting (delete this block from the Devpost text)

- [ ] Backend running on the VM over HTTPS, `curl https://<host>/healthz` from another network answers
- [ ] **One real-model job** through the Forge app on a PR (the only run so far used the stub generator); record gaps, verified count, seconds, calls
- [ ] A second Atlassian account installed the app from the share link (panel visible; later, a job)
- [ ] Rovo "Ship check" answered once with a real result, **or** delete the bonus-prize lines below
- [ ] Video under 5 minutes, public on YouTube; paste its URL
- [ ] Judge script cold-tested by someone who did not write it
- [ ] Repository URL and install link pasted in; `grep` for the banned phrases (list in `NUMBERS_CHECK.md`) returns nothing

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
Coverage percentages are easy to game, and a green test that never runs the new lines proves nothing. We
reject such tests by construction, and we show the evidence for each one.

## How we built it
- Forge app (UI Kit panel on `bitbucket:repoPullRequestOverviewPanel`, resolvers, `rovo:agent` and an action) reads the PR and
  its diff with `requestBitbucket` and sends only identifiers and the diff to our backend over HTTPS with a shared secret.
- Python backend (FastAPI, SQLite job queue): clones public Bitbucket repos on the host, then runs every repo
  and test command inside bubblewrap (no network, read-only host, secrets scrubbed, state directory hidden).
- Limits that survive restarts: per installation, global per day, a job deadline that returns partial results
  rather than nothing, and a 30 s cap per model request.

## How it meets the Forge requirement
The app is a Forge app: the panel and the Rovo agent are Forge modules, the Bitbucket data is read through Forge's
`requestBitbucket`, and the egress to our backend is declared in `manifest.yml`. The heavy work (clone, run the
repository's tests, call the model, run candidate tests in a sandbox) cannot run inside a Forge function, so it runs on
our own server. That server is outside Atlassian's platform, and the app is not eligible for Runs on Atlassian.

## Results (measured, with caveats)
| Set | Gap-runs where the model wrote a test | Closed | Closed by Nano on attempt 1 | Note |
|---|---|---|---|---|
| Seeded repos, run C | 54 | 54 | 37 (69%) | **in-sample**: the fixes were found on these repos |
| Held-out repos | 69 | 61 (88%) | 36 (52%) | **not independent**: written by the same AI agent that fixed the generator |
| Real public repos, PR tests dropped | 1 | 1 | 1 | n = 1; an evaluation on PRs chosen by a person was **not run** |

Mutation check on run C's verified tests: 99 of 147 mutants killed (67%, a lower bound: survivors include
equivalent mutants). Verified means "passes, runs the gap, asserts a non-constant value"; it does not mean the test
catches every bug.

## Accomplishments we are proud of
- A real Bitbucket pull request, through the Forge panel and our backend, to 3 verified tests with the untaken branch
  named and a mutation score (2026-12-12, with the offline stub generator; not yet with the real model through Forge).
- Our own evals found two bugs in our pipeline rather than in the model, and fixing them moved Nano's
  first-attempt rate from 25-31% to 69% (in-sample).
- A canary test found that code under test could read the backend's job database; it is hidden inside the sandbox now,
  and the test stays (`backend/tests/test_backend.py`).

## Challenges
- Two bugs that the evals found in our own pipeline: generated tests missing `import pytest`, and a prompt with
  unnumbered code.
- Forge details we could only learn by deploying: which context fields exist on Bitbucket (4 of 5 runtime
  assumptions checked on a real PR; the Rovo action's inputs are not yet).
- Keeping a laptop tunnel alive for development; the hosted backend replaces it.

## What we learned
- Evidence labels matter: the same fix looks like 69% on the repos it was found on and 52% on new ones. We label each row.
- A sandbox is part of the product, not a detail: the first thing the canary test found was our own leak.

## What's next
- An evaluation on pull requests that a person chose, not an agent.
- Forge Remote with invocation-token validation instead of a shared secret.
- Private repositories, and languages other than Python.

## Testing instructions
`docs/codegeist/JUDGE_SCRIPT.md`: three steps, a Bitbucket team workspace you administer, and the install link.

## Existing project disclosure
The verification engine and eval harness were built for the Nebius x NVIDIA hackathon (Oct 2026; its earlier history is
in a private repository, available on request). This repository started as an import of that
project on 2026-11-30, recorded in `docs/IMPORTS.md`. For Codegeist we built the Forge app (Bitbucket PR panel, Rovo agent and action), the job API and its
limits, the Bitbucket clone path, the mutation score, the job deadline, the sandbox hardening, CI and the VM setup. See the
README's Provenance section for the exact list.

## Privacy
The PR's diff and source code are sent to Nebius Token Factory for the model calls. Only public repositories are
accepted.

## Category and bonus
Apps for Software Teams. Bonus: Best Agents (`rovo:agent` and `rovo:action`), **only if the Rovo checklist item is done**.
