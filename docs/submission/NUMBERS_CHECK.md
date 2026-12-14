# Numbers check for the README and the Devpost text (2026-12-14)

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
| 262 Python tests, 12 panel tests | README status | `pytest` and `npm test` output, 2026-12-14 | matches at the time of writing; re-run before submission |
| Panel to backend to 3 verified gaps, stub generator, 2026-12-12 | README status, Devpost | the user's screenshot (not seen by the writer); `backend.log`: `POST /jobs 202`, `GET /jobs/<id> 200` | panel text unverified by the writer |
| 5 analyses per installation per day, 40 per day overall | README limits, judge script | `backend/app.py` defaults (`VTGA_PER_INSTALLATION_PER_DAY`, `VTGA_GLOBAL_PER_DAY`) | matches |
| Time per analysis "1 to 3 minutes" | judge script | none for the real model; the stub took 8 s on billing | **UNKNOWN, marked in the script** |
| Cross-tenant canary test | Devpost | `backend/tests/test_backend.py` (`CANARY-OTHER-TENANT-...`), commit `2ed6994` | matches |

## Banned phrases

Command: `git grep -nIiE '100 ?%|production[- ]ready|catches all bugs|independent held-out|uses nebius sandboxes' -- . ':!docs/evidence'`

- Removed "(100%)" from the run C rows in `README.md` and `docs/submission/DESCRIPTION.md` (now "all, in-sample").
- Remaining hits are legitimate: CSS (`max-width:100%`), a pytest progress line in `docs/codegeist/JOB_API_NOTES.md`, a comment in
  `files-c/section-a/demo.py`, and sentences that say we did **not** use Nebius Sandboxes or must not say "100%" (`FEEDBACK*.md`,
  `DESCRIPTION.md`, `VIDEO_SCRIPT.md`). Re-run the command before submitting.
