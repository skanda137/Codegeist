# Devpost text (Codegeist 2026), final

Every number is traced in `docs/submission/NUMBERS_CHECK.md`. Three items are yours to fill, marked `<<...>>`: the video
URL, the install link and the contact address. The form map is at the end of this file.

## Name
Verified Test Gaps: tests that prove they ran the code your PR changed

## Elevator pitch (under 200 characters)
A Bitbucket panel that finds the lines a pull request left untested and delivers tests that are only accepted after they ran in a sandbox and actually executed those lines.

## What it does
- Runs the PR's existing tests with branch coverage and joins the result with the PR's diff. That gives each new
  or changed line nobody tests, and each `if` where one side was never taken.
- For each gap, NVIDIA Nemotron (Nano first, escalating to Super and then Ultra on failure) writes one pytest test.
- A test counts only if it **passes**, **runs the gap** (for a half-tested `if`, takes the branch that was never
  taken) and **asserts something non-constant**. It is run in a bubblewrap sandbox with no network. A small
  mutation check shows how many deliberate code changes the test catches.
- In Bitbucket: a pull-request panel with every gap, its verified test, its mutation score, and what was rejected on the way.

## Why
Coverage percentages are easy to game, and a green test that never runs the new lines proves nothing. We
reject such tests by construction, and we show the evidence for each one.

## How we built it
- Forge app: a UI Kit panel on `bitbucket:repoPullRequestOverviewPanel` with resolvers. It reads the PR and its diff with
  `requestBitbucket` and sends only identifiers and the diff to our backend over HTTPS with a shared secret.
- Python backend (FastAPI, SQLite job queue) on an Azure VM: clones public Bitbucket repos, then runs every repository
  and test command inside bubblewrap (no network, read-only host, secrets scrubbed, state directory hidden).
- Limits that survive restarts: per workspace and global per day, a job deadline that returns partial results
  rather than nothing, and a 30 s cap per model request.

## How it meets the Forge requirement
The panel is a Forge module, the Bitbucket data is read through Forge's `requestBitbucket`, and the egress to our backend
is declared in `manifest.yml`. The heavy work (clone, run the repository's tests, call the model, run candidate tests in
a sandbox) cannot run inside a Forge function, so it runs on our own server. That server is outside Atlassian's platform,
and the app is not eligible for Runs on Atlassian. The package also contains a Rovo agent module that we have not
verified; we do not claim it.

## Results (measured, with caveats)
| Set | Gap-runs where the model wrote a test | Closed | Closed by Nano on attempt 1 | Note |
|---|---|---|---|---|
| Seeded repos, run C | 54 | 54 | 37 (69%) | **in-sample**: the fixes were found on these repos |
| Held-out repos | 69 | 61 (88%) | 36 (52%) | **not independent**: written by the same AI agent that fixed the generator |
| Real public repos, PR tests dropped | 1 | 1 | 1 | n = 1; an evaluation on PRs chosen by a person was **not run** |
| Live run through the Bitbucket panel | 6 gaps | 6 (4 by their own test, 2 by an earlier test) | 3 of the 4 own tests | **one run, not a rate**; our own demo repository; 6 model calls, 21.6 s, 10 of 12 mutants killed |

Mutation check on run C's verified tests: 99 of 147 mutants killed (67%, a lower bound: survivors include
equivalent mutants). Verified means "passes, runs the gap, asserts a non-constant value"; it does not mean the test
catches every bug.

## Accomplishments we are proud of
- A real pull request, through the production Forge panel and our hosted backend, to 6 verified tests with the real
  model (2026-12-20). One gap shows the point: Nano's first test failed on the order of the results, and Super's passed.
  Another first reply forgot `import pytest`; our lint caught it and one repair call fixed it.
- Our own evals found two bugs in our pipeline rather than in the model, and fixing them moved Nano's
  first-attempt rate from 25-31% to 69% (in-sample).
- A canary test found that code under test could read the backend's job database; it is hidden inside the sandbox now,
  and the test stays (`backend/tests/test_backend.py`).
- The hosted backend came back on its own, in about 25 seconds, after each of two reboots.

## Challenges
- The first real job failed before any model call: the service's own hardening stopped the sandbox from mounting
  `/proc`. Every check we had run earlier went through `sudo`, outside the service's settings. We found the one
  line responsible, removed it, and the setup script now tests the sandbox under the service's settings.
- Forge details we could only learn by deploying: which context fields exist on Bitbucket (4 of 5 runtime
  assumptions checked on a real PR).
- Keeping a laptop tunnel alive for development; the hosted backend replaced it.

## What we learned
- Evidence labels matter: the same fix looks like 69% on the repos it was found on and 52% on new ones. We label each row.
- A sandbox is part of the product, not a detail: the first thing the canary test found was our own leak.
- Check the real running service, not the setup script's own environment.

## What's next
- An evaluation on pull requests that a person chose, not an agent.
- Forge Remote with invocation-token validation instead of a shared secret.
- Private repositories, and languages other than Python.

## Built with
Atlassian Forge (UI Kit, Bitbucket Cloud API), Python, FastAPI, SQLite, bubblewrap, NVIDIA Nemotron 3 (Nano, Super, Ultra),
Nebius Token Factory, Azure, Caddy.

## Try it
Needs a Bitbucket Cloud **team** workspace where you are an admin (create one for free: bitbucket.org, your avatar,
**Create workspace**). Full steps: `docs/codegeist/JUDGE_SCRIPT.md`.
1. **Get the demo pull request.** Create, Repository, Import repository: `https://bitbucket.org/codegeist936/inventory-demo.git`,
   named `inventory-demo`, **public**. Then open a pull request from `feature/stock-tools` into `main`.
2. **Install the app:** open `<<INSTALL LINK>>`, choose your workspace, Install.
3. **Run it:** open the pull request, reload, press **Find untested changes** in the **Verified test gaps** panel.
   Our own run took about half a minute on the server (one run: 21.6 s) and listed 6 changes; the model can write
   different tests each time. Each workspace gets 5 analyses a day, and the service 40.

If the panel says the analysis service is unreachable, the backend is down; that is the honest state, and we show no
recorded result in its place. Contact: `<<CONTACT>>`. The backend is planned to run until Feb 3 2027.

## Existing project disclosure
The verification engine and eval harness were built for the Nebius x NVIDIA hackathon (Oct 2026; its earlier history is
in a private repository, available on request). This repository started as an import of that
project on 2026-11-30, recorded in `docs/IMPORTS.md`. For Codegeist we built the Forge app (Bitbucket PR panel), the job
API and its limits, the Bitbucket clone path, the mutation score, the job deadline, the sandbox hardening, CI, the VM
setup and the demo-repository builder. See the README's Provenance section for the exact list.

## Privacy
The PR's diff and source code are sent to Nebius Token Factory for the model calls. Only public repositories are
accepted.

## Category
Apps for Software Teams.

## Links
- Code: https://github.com/skanda137/Codegeist
- Video: `<<YOUTUBE URL>>`

## Form map (what to paste where)
1. Project name: "Name". Tagline: "Elevator pitch".
2. Story fields: "What it does", "Why", "How we built it", "How it meets the Forge requirement", "Results",
   "Accomplishments", "Challenges", "What we learned", "What's next".
3. Built with: the "Built with" line, one tag each.
4. Category: Apps for Software Teams. No bonus prize.
5. Video link: `<<YOUTUBE URL>>` (public, under 5 minutes).
6. Repository: https://github.com/skanda137/Codegeist (open it logged out first).
7. Testing instructions: "Try it", with the install link and contact filled in.
8. Existing project disclosure and Privacy: paste both as written.
9. Before pressing Submit: run `scripts/preflight.ps1`, and put the per-workspace limit back to 5 (RECORDING_CHECKLIST.md).
10. Submit by 18:00 IST on Dec 21; the official deadline is Dec 23, 01:30 IST.
