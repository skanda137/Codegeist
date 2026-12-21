# Codegeist video script (about 3:30; the limit is 5:00, public on YouTube)

One recording session. You read the quoted words. Every number you say comes from the screen, or from
`docs/evidence/codegeist_live_2026-12-20.md`. **Never act out something that did not happen.**

Setup: browser zoom 110%, one panel only (**Verified test gaps**), a **fresh** pull request (`feature/stock-tools-take2`
into `main` on `inventory-demo`) so the run is live. Everything else is in `RECORDING_CHECKLIST.md`.

| Scene | Time | Seconds |
|---|---|---|
| 1 The problem | 0:00-0:15 | 15 |
| 2 The live run | 0:15-1:10 | 55 |
| 3 A test that was rejected, then one that passed | 1:10-1:55 | 45 |
| 4 How a test is judged | 1:55-2:15 | 20 |
| 5 The sandbox and the leak | 2:15-2:35 | 20 |
| 6 The numbers, with their labels | 2:35-2:55 | 20 |
| 7 Close: limits and the repository | 2:55-3:30 | 35 |

## 1. The problem (0:00-0:15)
**Screen:** the pull request in Bitbucket: new code in `inventory.py`, the diff, the empty **Verified test gaps** panel.
**Say:** "AI can write tests that pass without testing anything. A green check does not mean the lines this pull request
changed ever ran. This panel finds those lines, and keeps a generated test only if it can prove it ran them."

## 2. The live run (0:15-1:10)
**Screen:** press **Find untested changes**. **Do not cut the wait.** Caption on screen: "Real run, not sped up."
**Say while it works:** "The app runs the repository's own tests under branch coverage and joins that with the diff.
Then for each gap, Nemotron on Nebius Token Factory writes a pytest test, starting with the small model."
**When the result appears, say the number the panel shows:** "It found `<N>` changes no test runs, and `<M>` have a verified test."
(Our first real run: 6 found, 6 verified, 21.6 seconds on the server. Yours may differ; read the screen, not this line.)

## 3. A test that was rejected, then one that passed (1:10-1:55)
**If this run has a gap whose panel entry shows more than one attempt:** open it, open **Show verified test**, and say what
the panel says: which tier failed and why, then which tier passed.
**If it does not:** show `docs/evidence/codegeist_live_2026-12-20.md` on screen for at least 3 seconds (the `low_stock` row
and the "rejected, then verified" section) and say: "On our first run, the small model's test for `low_stock` failed,
because it assumed the wrong order. The next model's test passed, and only then was it kept. This is from that run's record,
not this one."
**Then say:** "A small mutation check changes the code and sees whether the test notices. On that first run, 10 of 12
changes were caught. That is a measure, not a promise."

## 4. How a test is judged (1:55-2:15)
**Screen:** the README sentence "kept only if it passes and provably executes the gap", or the architecture diagram.
**Say:** "A test counts only if it passes in a sandbox, executes the exact lines, or for a half-tested `if` takes the
branch the suite never took, and asserts something that is not a constant. A green test that touches nothing is rejected."

## 5. The sandbox and the leak (2:15-2:35)
**Screen:** the architecture diagram (`docs/submission/architecture.svg`), the sandbox box.
**Say:** "Repository code and generated tests run in bubblewrap: no network, a read-only filesystem, secrets scrubbed, and the
backend's own database hidden. A canary test once found that code under test could read that database. We fixed it and
kept the test. Our first real job also failed because the service's own hardening stopped the sandbox from starting. We
found the line, removed it, and the setup script now checks it."

## 6. The numbers, with their labels (2:35-2:55)
**Screen:** the README results table.
**Say:** "On the repos where we found and fixed our own bugs, 54 of 54, and that is in-sample. On new repos written by the
same agent, 61 of 69, and the small model got 52 percent on its first try. That is not an independent test. On real public
pull requests we have one gap, closed. We did not run a larger independent evaluation, and we say so."

## 7. Close (2:55-3:30)
**Screen:** the README "Limitations" part, then the repository URL and the install link.
**Say:** "It handles Python on public Bitbucket repositories. Each workspace gets five analyses a day. The backend runs
on one VM and is planned to run until February third. The pull request's diff and the source go to Nebius for the model
calls. You can install it on your own Bitbucket team workspace in three steps; the judge script is in the repository."

## Do not say
"100%" (use "all, in-sample"), "production-ready", "catches all bugs", "independent held-out" for the agent-written
repositories, "Nebius Sandboxes" (the sandbox is bubblewrap), anything about token cost (it was not recorded), or anything
about a Rovo agent (not verified). Do not show a recorded result as if it were live.
