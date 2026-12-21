# Numbers check for the README, the Devpost text and the video script (2026-12-21)

Review table, not for the public text. Each number is matched to the file it comes from.

| Claim | Where it is used | Source | Result |
|---|---|---|---|
| Run C: 54 gap-runs the model wrote a test for, 54 closed | README results, Devpost | `docs/evidence/eval_2026-10-24_runC.md`, Headline: "generated gaps exhausted 0/54", "closed on attempt 1 37/54 (69%)" | matches |
| Run C: Nano closed 37 (69%) on attempt 1 | README, Devpost | same file, Headline | matches |
| Run A / B Nano first attempt 31% / 25% | README, Devpost ("25-31%") | `eval_2026-10-23_runA.md` (18/59), `eval_2026-10-24_runB.md` (14/56, 25%) | matches |
| Held-out: 69 gap-runs, 61 closed (88%), Nano 36 (52%) | README, Devpost | `docs/evidence/eval_2026-10-24_heldout.md`, Headline: "61/69 (88%)", "36/69 (52%)", reuse 0/69 | matches |
| Mutation: 99 of 147 killed (67%) | README, Devpost | `docs/evidence/mutation_2026-10-24_runC.md`: "Overall kill rate: 99/147 (67%)" | matches |
| Real public repos: 4 PRs, 1 gap (boltons #453) closed by Nano on attempt 1 | README | `docs/evidence/real_repos_2026-10-24_droptests.md` (table: boltons #453 gaps 1, closed 1; others 0) and `real_mahmoud_boltons_pull_453_droptests.md` ("Verified in 1 attempt(s), tier `nemotron-nano`") | matches |
| inventory has 6 gaps, textkit has 8 | README, `scripts/make_demo_repo.py` | measured 2026-12-14: `cli.py --repo-url <built repo> --ref <feature> --base-ref main --generator stub` printed "**6** gap(s) found" and "**8** gap(s) found"; the eval tables list 6 and 8 per repeat | matches |
| billing has 3 gaps | README, judge script | `scripts/make_demo_repo.py` docstring; stub run on the Forge panel (the user's screenshot) | matches |
| 267 Python tests, 12 panel tests | README status | `pytest` and `npm test` output, 2026-12-16 | matches at the time of writing; re-run before submission |
| Runs A/B/C: closed 46/59, 47/56, 54/54; escalation 28 (26/2), 33 (28/5), 17 (15/2); exhausted 13, 9, 0; reuse 28, 31, 33 | README, DESCRIPTION, FEEDBACK | headline tables of the three `eval_*_run{A,B,C}.md` | matches |
| Token Factory calls 117, 114, 90, 134; "about 460" | README, DESCRIPTION, FEEDBACK | `FEEDBACK_NOTES.md` item 7 | matches |
| Held-out: 25 (20/5) escalated, 8 exhausted, 0 reuse; 7 of 8 invented names; ledger 15/21, logscan 23/24, ratefeed 23/24 | README, DESCRIPTION, FEEDBACK | `eval_2026-10-24_heldout.md` | headline matches; per-repo and name counts carried from the report text |
| Mutation: loop 90%, exception 50% | README, DESCRIPTION | `mutation_2026-10-24_runC.md` (27/30, 9/18) | matches |
| Manual sample 9/10 (B), 10/10 (C) | README, DESCRIPTION | `verified_sample_2026-10-24_run{B,C}.md` | matches |
| Lint: 2204 tests, 27 flagged (15/5/7) | README, DESCRIPTION | `lint_precision_2026-10-24.md` | total and count match; the split is carried from the report |
| 32 `NameError` attempts, 30 from Nano; 9 Nano rejections in run C | FEEDBACK, README | `FEEDBACK_NOTES.md` item 8; `eval_2026-10-24_runC.jsonl` | matches |
| Context cut at 8,000 characters; 30 s per model request | README, Devpost | `files-c/section-b/generator.py` (`MAX_CONTEXT_CHARS`, `LLM_CALL_TIMEOUT`) | matches |
| 4 of 5 runtime assumptions checked | Devpost | `forge-app/README.md`, first analysis run | matches |
| Four PASS lines from the isolation check | video script | `demo/deploy/check_isolation.py` checks a to d | four checks exist; not yet run on a VM |
| Panel to backend to 3 verified gaps, stub generator, 2026-12-12 | README status, Devpost | the user's screenshot (not seen by the writer); `backend.log`: `POST /jobs 202`, `GET /jobs/<id> 200` | panel text unverified by the writer |
| 5 analyses per installation per day, 40 per day overall | README limits, judge script | `backend/app.py` defaults (`VTGA_PER_INSTALLATION_PER_DAY`, `VTGA_GLOBAL_PER_DAY`) | matches |
| Time per analysis "1 to 3 minutes" | judge script | none for the real model; the stub took 8 s on billing | **UNKNOWN, marked in the script** |
| Cross-tenant canary test | Devpost | `backend/tests/test_backend.py` (`CANARY-OTHER-TENANT-...`), commit `2ed6994` | matches |
| Live run: 6 gaps, 6 verified (4 own test, 2 by an earlier test), 0 not verified, 0 skipped | README, Devpost, video script | `docs/evidence/codegeist_live_2026-12-20.json` (`counts`), job `R5qYovZq...` on the VM | matches |
| Live run: 6 model calls (5 Nano, 1 Super; 1 of the Nano calls was the lint repair) | README, Devpost | the VM's reply log for that job, saved as `model_calls` in the JSON | matches |
| Live run: 21.6 s, 18.98 s in the pipeline | README, Devpost, judge script | job record: created 08:38:13.615, finished 08:38:35.222 UTC; JSON `pipeline_seconds` | matches; the panel shows it up to about 6 s later (poll interval seen in the log) |
| Live run: 10 of 12 mutants killed; Nano first attempt on 3 of the 4 own tests | README, Devpost, video script | JSON `records[].mutation` (1/2, 2/2, 4/4, 3/4) and `attempts` | matches |
| Live run: tokens | not stated anywhere | the reply log has no usage field | deliberately **not** claimed |
| Back within 26 s and 23 s of two reboots | README, Devpost | `VM_RUNBOOK.md` "Verified on 2026-12-20"; polling output, laptop to HTTPS | matches |
| 5 analyses per workspace per day (during recording: 15) | README, Devpost, judge script, video script | `backend/app.py` default; VM env value 15 until `RECORDING_CHECKLIST.md` resets it | true only after the reset to 5; `scripts/preflight.ps1` checks it |
| Planned to run until Feb 3 2027 | README, Devpost, video script | the contest's judging window (`VM_RUNBOOK.md` title) | an intention, worded as one |
| 54 of 54, 61 of 69, 52%, one real gap | video script | rows above | matches |

## Banned phrases

Command: `git grep -nIiE '100 ?%|production[- ]ready|catches all bugs|independent held-out|uses nebius sandboxes' -- . ':!docs/evidence'`

- Removed "(100%)" from the run C rows in `README.md` and `docs/submission/DESCRIPTION.md` (now "all, in-sample").
- Remaining hits are legitimate: CSS (`max-width:100%`), a pytest progress line in `docs/codegeist/JOB_API_NOTES.md`, a comment in
  `files-c/section-a/demo.py`, and sentences that say we did **not** use Nebius Sandboxes or must not say "100%" (`FEEDBACK*.md`,
  `DESCRIPTION.md`, `VIDEO_SCRIPT.md`). Re-run the command before submitting.

Re-run on 2026-12-21 over `README.md`, `docs/submission` and `docs/codegeist`: no positive use of any phrase. The hits are the
"do not say" list in `CODEGEIST_VIDEO_SCRIPT.md`, a pytest progress line (`JOB_API_NOTES.md`), and the NVIDIA-hackathon files
that say we did not use Nebius Sandboxes. `README.md` and `CODEGEIST_DEVPOST.md` have none.
