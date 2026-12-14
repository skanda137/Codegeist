# Codegeist video script (target 4:15; the limit is 5:00, public on YouTube)

Record the real panel in a real Bitbucket workspace. **Every number on screen must come from that real run or from
`docs/evidence/`.** Nothing below is a result yet: it is the plan, and the `[RUN]` marks are numbers to read off the
recording day's run.

## Before recording (all must be true, or change the script)

- Backend on the VM, `VTGA_GENERATOR=llm`, `/healthz` answers over HTTPS.
- Demo repository built with `python scripts/make_demo_repo.py <dir> --demo inventory` (6 gaps), pushed to your own team
  workspace as a public repo, with its pull request open. Do one dry run first; the daily limit is 5 analyses per installation.
- Pick the gap to show: one whose attempt count in the panel is above 1, so a rejected test is on screen.

## 0:00-0:25 The problem
**Screen:** a pull request in Bitbucket with new code and a green pipeline.
**Say:** "AI can write tests that pass without testing anything. A green check does not mean the lines this
pull request changed ever ran. This panel finds those lines, and keeps a generated test only if it can prove
it ran them."

## 0:25-1:00 What the reviewer sees
**Screen:** open the **Verified test gaps** panel on the PR, press **Find untested changes**, and let it run.
**Say:** "Our app runs the repository's own tests under branch coverage, joins that with the diff, and lists the
changed lines no test executes: `[RUN]` here." Cut the wait; show the real elapsed time in a corner (`[RUN]` seconds).

## 1:00-2:15 A test that was rejected, then one that was accepted
**Screen:** the gap whose attempt count is above 1; open **Show verified test**.
**Say:** "For each gap, Nemotron on Nebius writes a pytest test. It starts with the small model and escalates only when
a test fails. A test counts only if it passes in a sandbox, executes those exact lines, or for a half-tested `if` takes
the branch the suite never took, and asserts something that is not a constant. This first attempt was rejected because
`[RUN: the reason shown by the panel or the report]`. The next one passed, and the panel shows which branch it took."
**Screen:** the mutation score next to it. **Say:** "A small mutation check changes the code and sees whether the test
notices: `[RUN]` of `[RUN]`. That is a measure, not a promise."

## 2:15-3:00 Why you can trust it, and why not too much
**Screen:** the README results table.
**Say:** "Measured numbers, each with its label. On the repos where we found and fixed our own bugs, `54 of 54`, and that
is in-sample. On new repos written by the same agent, 88 percent, and the small model got 52 percent on the first try.
That is not an independent test. On real public pull requests we have one gap, closed. We did not run a larger independent
evaluation, and we say so." (Say "in-sample" and "not independent" every time; see the banned phrases.)

## 3:00-3:35 It runs on code you do not trust
**Screen:** the "Trust model and privacy" part of the README, or the four PASS lines from `check_isolation.py` on the VM.
**Say:** "Generated and repository code runs in bubblewrap: no network, a read-only filesystem, secrets scrubbed, and the
backend's own database hidden. A canary test found that it could read that database once. We fixed it and kept the test."

## 3:35-4:05 Rovo (only if the agent answered on camera; otherwise cut this)
**Screen:** Rovo chat, the **Ship check** agent, the question "Is `<workspace>/inventory-demo` pull request 1 safe to ship?"
**Say:** read the real answer. It must say "not safe to call fully tested" if anything is flagged or skipped.

## 4:05-4:15 Close
**Screen:** the install link and the repository URL. **Say:** "Install it on your own Bitbucket team workspace in three
steps. The judge script is in the repository."

## Do not say
"100%" (use "all, in-sample"), "production-ready", "catches all bugs", "independent held-out" for the agent-written
repositories, or "Nebius Sandboxes" (the sandbox is bubblewrap). Do not show a recorded result as if it were live.
