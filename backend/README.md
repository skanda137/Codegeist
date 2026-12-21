# Backend for the Forge app

Status tags: **VERIFIED** = run in a test. **INFERRED** = follows from code or docs, not run.

The Forge app cannot run pytest, coverage.py or bubblewrap (Forge functions are Node.js with a
25 s limit), so it sends each analysis here. This service queues the job, clones the public
Bitbucket repository on the host, and runs `files-c/section-c/cli.py`, which does all repository
and test execution inside the bubblewrap sandbox.

```
Forge resolver --(HTTPS, X-VTGA-Secret)--> POST /jobs --> SQLite queue --> worker (one at a time)
                                                         --> git clone bitbucket.org/<full_name> (host)
                                                         --> cli.py --generator llm (sandboxed tests)
Forge panel polls GET /jobs/{id}?installation_id=...  <-- result JSON (gaps, missing branches, tests)
```

## API

| Method | Path | Body / query | Returns |
|---|---|---|---|
| POST | `/jobs` | `installation_id`, `repo_full_name` (`workspace/slug`), `pr_id`, `head_sha`, `diff` | 202 `{id, status}`; 429 with the limit reached; 422 on any bad or extra field |
| GET | `/jobs/{id}` | `installation_id` | status, result (cli.py `--json-output` schema), error. 404 for another installation's job |
| GET | `/prs/latest` | `installation_id`, `repo_full_name`, `pr_id` | latest job for that PR (used by the PR panel) |
| GET | `/public/prs/latest` | `repo_full_name`, `pr_id` | latest job for that PR from any installation (Rovo agent; acceptable only while repos are public-only) |
| GET | `/healthz` | | `{ok, generator, jobs_today, global_per_day, queued_or_running}` |

All but `/healthz` need the `X-VTGA-Secret` header (VERIFIED by tests: wrong or missing -> 401).

## Trust model

The installation id is not chosen by end users. The Forge resolver reads it from the Forge
invocation context (`context.installContext`, `forge-app/src/index.js`) and sends it with the
shared secret. The secret is a Forge encrypted variable: it lives only in the Forge function and on
this server, and never reaches a browser or an end user, so end users cannot call this API
directly. **If the secret leaks**, a caller can send any installation id and get around the
per-installation limit; the global daily cap (default 40) is then the real backstop, and the fix is
to rotate the secret. Forge Remote with Forge Invocation Token (FIT) validation would let the
backend verify the installation itself. **That is not built.**

## Rules (each has a test in `backend/tests/test_backend.py`)

- No URL is accepted from a caller. The clone URL is built from a validated full name and only
  for `https://bitbucket.org` (SSRF). `head_sha` must be hex, so no ref can start with `-`.
- Limits are checked atomically when a job is accepted and are stored in SQLite, so a restart
  does not reset them: per installation per UTC day (default 5), global per UTC day (default 40),
  queued + running at most 10. One job runs at a time.
- A job left `running` by a restart becomes `error` with a clear message.
- Results never contain the server's staging path; the API key is redacted from results and errors.
- The repository is cloned outside the sandbox; the sandbox keeps no network for test execution.
- Each verified test gets a mutation score (`VTGA_MUTANTS_PER_GAP`, default 6): at most 20 s per
  mutant run and 180 s for all of a job's mutant runs. Tests not scored in time get `"mutation": null,
  "mutation_skipped": "budget"`; timed-out mutants are counted as `timed_out`, not in the score.
- The state dir (jobs DB, model reply logs) is shown empty inside the sandbox (`cli.py --hide-path`).
  Without this, a PR's own failing test could print other jobs' data into its job error, because
  the sandbox mounts `/` read-only (test: `test_a_hostile_pr_cannot_read_the_state_dir`).
- Every model call is logged to `<state dir>/llm-log/llm-<UTC date>.jsonl` (the directory holding
  `VTGA_DB`): gap, tier, attempt, prompt hash, raw reply, extracted code, lint result. Never the key
  or any other environment value. Files older than 14 days are deleted at startup. The replies
  contain code from the analysed repositories; disclose this.
- Repos over 200 MB are refused before cloning, using the `size` field of Bitbucket's anonymous
  `GET /2.0/repositories/<full_name>` (15 s timeout; anything but HTTP 200 means "not found or not
  public"). The size is checked again after checkout, and clones over 120 s are refused. PRs from forks are refused
  (the head commit is not in the target repository's clone) - known limit.
- A job has a 600 s limit. cli.py gets `--deadline 540` (60 s earlier), so it stops starting work in time and
  writes what it has: unfinished gaps become `skipped_time` ("Skipped (time budget)" in the panel), and verified
  gaps are kept. Without it, an overrunning job ends as `timeout` with no result at all.

### Worst case per phase (INFERRED: simulated, not measured on a real repo)

From `files-c/section-c/test_time_budget.py` and `test_mutation_score.py`, which use a simulated clock.
The numbers assume 5 gaps, 3 attempts each, a 30 s model call, and every sandbox run hitting its timeout.

| Phase | Bound per step | Worst case without budgets | With budgets |
|---|---|---|---|
| Existing suite run with coverage | 300 s (`SUITE_TIMEOUT`) | 300 s | 300 s, not interruptible |
| Model calls | 30 s per request, no SDK retries (`generator.LLM_CALL_TIMEOUT`); 2 calls per attempt (first + repair) | was 3 tries x 90 s = about 271 s per call, about 543 s per attempt: one stalled attempt passed the deadline (963 s simulated) | 60 s per attempt |
| Generation and verification | 120 s per verify (`CANDIDATE_TIMEOUT`) + model calls | 2430 s (15 attempts x 150 s + 4 reuse checks x 120 s) | an attempt starts only with 180 s left (60 s calls + 120 s verify), a reuse check with 120 s |
| Mutation score | 20 s per mutant (was 120 s) | 3605 s for 5 verified tests (was) | at most 180 s, and never past the deadline |
| Whole job | | 2730 s generation path (test), 600 s kill | done by 540 s |

The 30 s call timeout is over twice the longest call seen in the evals (at most 13.5 s: gap seconds divided by model
calls in `docs/evidence/eval_*.csv`, 238 gaps). Not covered: the clone (120 s limit, before the job's clock), and
httpx's timeout being per read, so a reply that trickles in slowly could take longer (INFERRED). The 60 s headroom
is meant for these.

## Run locally (WSL, no key, no model calls)

```bash
export VTGA_SHARED_SECRET=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')
# The runs dir must be outside the database's folder: that folder is hidden from the sandbox,
# and every job fails with "hidden path ... contains the sandbox workdir" if the runs are inside it.
export VTGA_GENERATOR=stub VTGA_DB=$HOME/vtga-backend/state/jobs.sqlite3 VTGA_RUNS_DIR=$HOME/vtga-backend/runs
$PY -m uvicorn backend.app:create_app --factory --host 127.0.0.1 --port 8100
curl -s localhost:8100/healthz
```

`stub` only has canned tests for the billing fixture; any real repository needs `VTGA_GENERATOR=llm`
and the `TOKEN_FACTORY_*` variables (load them without printing: see PROJECT_CONTEXT section 11).

## Expose it to Forge (INFERRED, not run yet)

Development: `cloudflared tunnel --url http://127.0.0.1:8100` gives a temporary
`https://<random>.trycloudflare.com` URL. Forge egress must list that exact domain in
`forge-app/manifest.yml` (`permissions.external.fetch.backend`), and the URL changes on every run,
so use a named tunnel on your own domain for anything longer than an afternoon.

Judging window (Dec 22 to Feb 3): the VM, with `backend/deploy/vtga-backend.service` and
`demo/deploy/README.md` steps 1-3 and 6b. Run `check_isolation.py` as `vtga` before the first start.

## Tests

```bash
$PY -m pytest -q -p no:cacheprovider backend
```

The end-to-end tests run the real cli.py in the real bwrap sandbox with `--generator stub`; only the
Bitbucket clone is replaced with a local clone of the billing fixture.
