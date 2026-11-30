# Job API notes: what the demo server gives the Codegeist backend

Written 2026-11-30 on branch `codegeist-prep` (base `demo-site` @ `95eef4e`, plus the
`shlex.quote` fix in `49ae34e`). This is read-only analysis: no code in this note has been changed.
Files read in full: `demo/server.py`, `demo/core.py`, `files-c/section-c/cli.py`,
`files-c/section-c/run_pipeline.py`, `files-c/section-c/pipeline_models.py`. Also read:
`demo/deploy/vtga-demo.service`, parts of `files-c/section-b/generator.py` and `demo/seed.py`.

Tags: **VERIFIED** means the code was read at the cited line, or the command was run with the
output shown. **INFERRED** means reasoned from the code, and the basis is given.

---

## a. What `server.py` and `core.py` already provide for `POST /jobs` / `GET /jobs/{id}`

| Piece | Where | What it does today | Reusable as is? |
|---|---|---|---|
| Async job lifecycle | `core.py:325-334` `_new_job`; `:353-379` `start`; `:392-396` `_finish`; `:436-443` `_run_live` | A job is a dict with `id` (`secrets.token_urlsafe(9)`), `status` (queued → running → done/error/timeout), `banner`, `result`, `error`, `created_at` and `finished_at`. Live runs execute in a daemon `threading.Thread` (`:369`). `start` returns HTTP 202 for a live run (`:370`). | **Yes, the shape.** VERIFIED. The store is an in-memory dict (`:319`) capped at `MAX_JOBS = 200`, evicting finished jobs (`:313`, `:331-333`). **Jobs are lost on restart** (INFERRED, high: no persistence anywhere in `core.py`). The plan's SQLite store replaces this dict. |
| Poll endpoint | `server.py:79-84` | `GET /api/run/{job_id}` returns a copy of the job (`core.py:336-339`), or 404. | **Yes.** VERIFIED. Rename it to `GET /jobs/{id}`. |
| Run in a subprocess, with a timeout and a hard kill | `core.py:398-434` `execute_case`; `:295-307` `kill_session` | It runs `cli.py` as a child process with `start_new_session=True` (`:416-417`), waits `job_timeout` (300 s, `:35`), then SIGKILLs every process in the session by scanning `/proc` (`:421`). The per-job workdir is removed in `finally` (`:434`). Unexpected exceptions still end in a terminal state (`:431-432`). | **Yes.** VERIFIED. Running the pipeline as a subprocess also isolates the per-process globals listed in section d. |
| One live job at a time, plus per-IP and per-day limits | `core.py:226-266` `LiveLimiter` | A thread-safe sliding window: 3 per IP per hour, 60 per day in total, and one job "busy" slot (`:36-37`, `:240-261`). The slot is released in `finally` (`:443`). | **Mostly.** VERIFIED. Two changes: re-key from IP to installation id, and persist the counters. **The counters are in memory, so a restart resets the daily cap** (INFERRED, high: `:232-233` are plain dict and deque). A spend cap must survive restarts. |
| Allowlist | `core.py:42-126` (`ALLOWED_FLAGS`, regexes `:48-52`, `_validate_case`, `load_allowlist`) | Restricts what reaches `cli.py` argv to vetted flags and values. The value regex bans spaces, quotes and shell metacharacters (`:49`). The server sets `--sandbox-cwd`, `--output` and `--json-output` itself (`:84-85`, `:193-195`). | **The validation style, yes; the case concept, no.** VERIFIED. See section c. |
| No request field reaches argv | `server.py:31-36` `RunRequest` (`extra="forbid"`, `case_id` max 100, `mode` a Literal); `core.py:184-196` `build_argv` | argv is built only from the allowlist entry and paths the server generates. Argv is a list, so there is no shell (`:416`). | **Yes, the principle.** VERIFIED. The new request carries `workspace`, `repo_slug` and `pr_id`, each with a strict regex. |
| Workdir path guard | `core.py:406-407` | Refuses a runs dir whose path has characters outside `[A-Za-z0-9_./-]`, because those paths reach shell commands inside the pipeline. | Yes. VERIFIED. (`verifier.py` now quotes `repo_path` as well, since commit `49ae34e`.) |
| Key handling | `core.py:139` (`repr=False`), `:199-211` `child_env`, `:214-217` `redact` | The child process gets a minimal env: PATH, HOME, LANG, `PYTHONDONTWRITEBYTECODE`, `TOKEN_FACTORY_*`. The key is redacted from errors and results (`:425`, `:428`, `:432`). | **Yes.** VERIFIED. |
| CSP and security headers | `server.py:21-28`, middleware `:58-63` | Strict CSP (`default-src 'none'`), `nosniff`, `no-referrer`, `no-store`, `frame-ancestors 'none'`. API docs are off (`:54`). | **Yes for JSON endpoints.** VERIFIED. A Forge app calls the backend server to server, so the CSP mainly matters if a page is served. |
| X-Forwarded-For handling | **Not in `server.py`.** `server.py:75` uses `request.client.host`. Trust is configured in `demo/deploy/vtga-demo.service:22-24`: `uvicorn --proxy-headers --forwarded-allow-ips=127.0.0.1` | XFF is honoured only from a proxy on localhost. | VERIFIED (both lines). That uvicorn then rewrites `request.client` is INFERRED (high; uvicorn's documented proxy-headers behaviour, not tested here). With Forge calling in, the per-installation id should come from the Forge token, not from the IP. |
| Health check | `server.py:86-89` | `{"ok", "live_available", "live_busy", "cases", "replays"}` | Yes, minus the replay and case fields. VERIFIED. |
| `--json-output` capability probe | `core.py:382-390` | Runs `cli.py --help` once and caches whether `--json-output` exists. | **Drop it.** VERIFIED. The backend ships with a `cli.py` that has the flag. |
| systemd hardening | `demo/deploy/vtga-demo.service` | Runs as user `vtga`. The key comes from `/etc/vtga-demo.env` (`root:root 0600`, `:13-19`). Sets `NoNewPrivileges`, `PrivateTmp`, `ProtectSystem=full`, `ProtectHome=read-only`, **`MemoryMax=2G`, `TasksMax=256`** (`:37-38`). | Yes. VERIFIED. |

**Stale comment found:** `core.py:296` says `kill_session` covers "the `timeout`/`prlimit`/`bwrap`
chain", but `git grep prlimit` finds no other occurrence, so nothing launches `prlimit`. Per-process
memory and CPU are capped only by the systemd unit (VERIFIED).

---

## b. The `--json-output` schema, with a real example

### Precondition: the seed repos (VERIFIED)

- `demo/seed_out/` is **not tracked on `demo-site`**. It is gitignored (`.gitignore:24`).
- It **is** tracked on `main`, in commit `a5284f5` ("Add missing files", 2026-10-28). There each
  case has a real `pr.diff` blob and `repo` is a gitlink (mode `160000`), with no `.gitmodules`.
- This clone (`Codegeist/Atlassian`) is a **file copy** of the old NVIDIA folder, not a fresh clone.
  Its reflog continues from the 2026-10-28 commits, and `.git` was created 2026-11-30 12:50 IST.
  So the on-disk `demo/seed_out/*/repo` folders are the nested repos `seed.py` built on 2026-10-27,
  copied along with everything else. Their HEADs match the allowlist SHAs. Example: billing-toy
  HEAD is `f37cf3f`, matching `demo/allowlist.json`.
- Switching from `main` to `codegeist-prep` **deleted the `pr.diff` files**, because they are
  tracked on `main` and not on `demo-site`. The nested `repo/` folders stayed, since git does not
  remove directories that hold their own `.git`. As a result, **every case is currently missing
  its `pr.diff`, and `case_files_ready` (`core.py:174-181`) would report them as not seeded.**
  Restore them with `python demo/seed.py` (billing-toy and the seeded cases need no network;
  boltons and sqlparse clone from GitHub) or with
  `git show main:demo/seed_out/<id>/pr.diff > demo/seed_out/<id>/pr.diff`.

### The run (0 model calls)

```bash
W=$HOME/codegeist-prep-4b            # fresh dir; seed.py rmtree's an existing case dir
$PY demo/seed.py --out "$W/seed" --only billing-toy
git hash-object "$W/seed/billing-toy/pr.diff"   # = 3b2502e..., identical to main's blob
$PY files-c/section-c/cli.py --generator stub \
  --repo-url "$W/seed/billing-toy/repo" --ref f37cf3fd6d84f3fb763bbc95ebf1b17a8635f225 \
  --diff-file "$W/seed/billing-toy/pr.diff" --changed-files billing.py --max-attempts 3 \
  --sandbox-cwd "$W/sbx" --output "$W/report.md" --json-output "$W/result.json"
# exit 0; 3 gaps, 3 verified, 1.69 s
```

Re-seeding gave the same `pr.diff` hash as the Oct 28 blob, and the pinned ref checked out, so
`seed.py` is deterministic for billing-toy (VERIFIED). The other four cases were not re-seeded.

### Schema (VERIFIED from `cli.py:93-123`)

```text
{
  repo: str                    # the --repo-url as given
  diff_summary: str
  counts: { gaps_found, tests_generated, verified, not_verified, errored }   # ints
  duration_seconds: float      # rounded to 2 dp
  records: [
    { gap: { file, start_line, end_line, function_context, reason, label },
      final_status: "verified_pass" | "exhausted" | "skipped_budget",
      covered_by: str | null   # str(Gap) of the gap whose test was reused
      attempts: [ { attempt: int, tier: str, code: str,
                    verdict: { status, coverage_hit, verified, message } | null } ] }
  ],
  report_markdown: str
}
```

Fields that `PipelineResult` has but the JSON **leaves out** (VERIFIED by comparing
`pipeline_models.py:45-58` and `:19-29` with `cli.py:104-123`):
- `Gap.missing_branches`, which a panel needs to say *which* branch was missing
- `PipelineResult.gaps_closed_by_earlier_test` and `gaps_skipped`
- `GapRecord.seconds`

Also, a reused record copies the earlier candidate as is, so its single attempt shows the
**original** attempt number (`"attempt": 2` in the example below), not 1 (`run_pipeline.py:146-150`).

### Example (verbatim output; `report_markdown` is the same text as `report.md`)

```json
{
  "repo": "/home/skanda/codegeist-prep-4b/seed/billing-toy/repo",
  "diff_summary": "1 file(s) changed: billing.py",
  "counts": {
    "gaps_found": 3,
    "tests_generated": 2,
    "verified": 3,
    "not_verified": 0,
    "errored": 0
  },
  "duration_seconds": 1.69,
  "records": [
    {
      "gap": {
        "file": "billing.py",
        "start_line": 5,
        "end_line": 5,
        "function_context": "calculate_discount",
        "reason": "partial_branch",
        "label": "billing.py:5 (in calculate_discount) [partial_branch]"
      },
      "final_status": "verified_pass",
      "covered_by": null,
      "attempts": [
        {
          "attempt": 1,
          "tier": "stub-deterministic",
          "code": "def test_calculate_discount_for_non_member_v1():\n    from nonexistent_module import this_does_not_exist\n    assert this_does_not_exist()\n",
          "verdict": {
            "status": "fail",
            "coverage_hit": false,
            "verified": false,
            "message": "F                                                                        [100%]\n=================================== FAILURES ===================================\n__________________ test_calculate_discount_for_non_member_v1 ___________________\n\n    def test_calculate_discount_for_non_member_v1():\n>       from nonexistent_module import this_does_not_exist\nE       ModuleNotFoundError: No module named 'nonexistent_module'\n\n_scratch_verify_test.py:2: ModuleNotFoundError\n=========================== short test summary info ============================\nFAILED _scratch_verify_test.py::test_calculate_discount_for_non_member_v1 - M...\n1 failed in 0.01s\n"
          }
        },
        {
          "attempt": 2,
          "tier": "stub-deterministic",
          "code": "def test_calculate_discount_for_non_member():\n    from billing import calculate_discount\n    result = calculate_discount(100.0, is_member=False)\n    assert result == 95.0\n",
          "verdict": {
            "status": "pass",
            "coverage_hit": true,
            "verified": true,
            "message": "passed and took previously missing branch(es): ['5:8']"
          }
        }
      ]
    },
    {
      "gap": {
        "file": "billing.py",
        "start_line": 8,
        "end_line": 9,
        "function_context": "calculate_discount",
        "reason": "uncovered",
        "label": "billing.py:8-9 (in calculate_discount) [uncovered]"
      },
      "final_status": "verified_pass",
      "covered_by": "billing.py:5 (in calculate_discount) [partial_branch]",
      "attempts": [
        {
          "attempt": 2,
          "tier": "stub-deterministic",
          "code": "def test_calculate_discount_for_non_member():\n    from billing import calculate_discount\n    result = calculate_discount(100.0, is_member=False)\n    assert result == 95.0\n",
          "verdict": {
            "status": "pass",
            "coverage_hit": true,
            "verified": true,
            "message": "passed and executed the target lines"
          }
        }
      ]
    },
    {
      "gap": {
        "file": "billing.py",
        "start_line": 14,
        "end_line": 14,
        "function_context": "log_non_member_purchase",
        "reason": "uncovered",
        "label": "billing.py:14 (in log_non_member_purchase) [uncovered]"
      },
      "final_status": "verified_pass",
      "covered_by": "billing.py:5 (in calculate_discount) [partial_branch]",
      "attempts": [
        {
          "attempt": 2,
          "tier": "stub-deterministic",
          "code": "def test_calculate_discount_for_non_member():\n    from billing import calculate_discount\n    result = calculate_discount(100.0, is_member=False)\n    assert result == 95.0\n",
          "verdict": {
            "status": "pass",
            "coverage_hit": true,
            "verified": true,
            "message": "passed and executed the target lines"
          }
        }
      ]
    }
  ],
  "report_markdown": "## Verified Test-Gap Report -- `/home/skanda/codegeist-prep-4b/seed/billing-toy/repo`\n\n... (same text as report.md; trimmed here)"
}
```

The stub's first attempt fails on purpose with an import error, to exercise the retry path
(`generator_stub.py`; VERIFIED from the output).

---

## c. Changes needed to accept `(workspace, repo_slug, pr_id)` and clone only from bitbucket.org

**Not changed today.** These are the functions to change, with what changes in each:

| # | Function / place | Today | Change | Tag |
|---|---|---|---|---|
| 1 | `server.py:31-36` `RunRequest` | `case_id` + `mode` | `workspace`, `repo_slug` and `pr_id` (int > 0), each with a strict regex (for example `^[a-z0-9][a-z0-9_.-]{0,61}$` for the slug; **check Bitbucket's real character rules**). Keep `extra="forbid"`. Drop `mode`, since there are no replays-as-live. | VERIFIED (today); regex INFERRED |
| 2 | `server.py:73-84` routes | `POST /api/run`, `GET /api/run/{id}` | `POST /jobs`, `GET /jobs/{id}`. Authenticate the caller (Forge Invocation Token or shared secret, per `CODEGEIST_PLAN.md` section 4) before anything else. | VERIFIED (today) |
| 3 | `core.py:59-126` `Case`, `_validate_case`, `load_allowlist`; `:174-181` `case_files_ready`; `:342-350` `case_summaries`; `:271-290` replays | Everything is keyed by a vetted case id | Remove, or keep only as a test fixture. The allowlist becomes a **host allowlist**: the clone URL is built by the server as `https://bitbucket.org/{workspace}/{repo_slug}.git` from validated parts, never taken from a request. | VERIFIED (today) |
| 4 | `core.py:100-101` | **Rejects** any `://` URL, because the sandbox has no network | Invert the rule for the host-side clone only: allow exactly the server-built bitbucket.org URL. Keep the sandbox offline. | VERIFIED |
| 5 | `core.py:409-414` (inside `execute_case`) | `git clone --quiet --local <seed repo>` on the host into `workdir/sbx/case_repo` | Replace with a **host-side** `git clone` from bitbucket.org, with depth, size and time caps. For private repos, pass the token as a one-shot header and never write it to `.git/config`. Then fetch the PR source commit. This keeps today's design: clone outside the sandbox, then hand `cli.py` a local path (`:188`), so **the sandbox stays network-free**. | VERIFIED (today); design INFERRED, high |
| 6 | New function, modelled on `cli.py:59-78` `_github_get` / `fetch_pr` | Only GitHub exists: `PR_URL` regex `cli.py:56`, `api.github.com` `cli.py:75` | `fetch_bitbucket_pr(workspace, slug, pr_id)` returns the head commit hash, the diff text and the source repository (a PR from a fork has a different source repo). Call it on the host. **Check the endpoints in the Bitbucket REST docs** (likely `/2.0/repositories/{ws}/{slug}/pullrequests/{id}` and `.../diff`). Alternatively, the Forge app fetches the diff with `requestBitbucket` and the backend fetches nothing from the API. | INFERRED (medium; endpoint names not checked) |
| 7 | `core.py:184-196` `build_argv` | Uses the allowlist's `--ref`, `--diff-file`, `--changed-files` and `--max-attempts` | Build from server-generated values: the staged clone path, the fetched head SHA (checked with `_REF_RE`-style validation), the diff written to `workdir/pr.diff`, and `--changed-files` left out (`cli.py:182-185` derives it from the diff). Add `--max-gaps` from the per-installation budget. | VERIFIED (today) |
| 8 | `core.py:226-266` `LiveLimiter`; `:240` `try_reserve(ip, ...)` | Keyed by IP, in memory | Key by installation id (from the Forge token), persist to SQLite, add the global daily spend cap. Decide whether "one job at a time" stays global or becomes per installation. | VERIFIED (today) |
| 9 | `core.py:325-339` `_new_job`, `get_job`; `:319` `self.jobs` | In-memory dict | SQLite job store. Store the installation id on the job and check it in `GET /jobs/{id}`, so one installation cannot read another's results (INFERRED, high: today's job ids are unguessable, `token_urlsafe(9)`, but nothing binds them to a caller). | VERIFIED (today) |
| 10 | `run_pipeline.py:51-65` `checkout_repo` | Clones inside the sandbox with `network=True` | **No change needed** if step 5 stages a local clone first (it is then a local clone, as today). It is already fully `shlex.quote`d (`:60-61`). | VERIFIED |
| 11 | `cli.py:170` `ro_paths` | Makes a local `--repo-url` visible read-only inside bwrap | No change; the staged clone is a local dir. | VERIFIED |

---

## d. Globals and state unsafe for a long-running server

| Global / state | Where | Problem | Matters today? | Tag |
|---|---|---|---|---|
| `generator.USAGE` | `files-c/section-b/generator.py:392`, appended at `:410` | A module-level list that grows by one tuple per model call, without limit. Read only by `eval/run_eval.py:66-71`. | **No, under the current design**: the server runs `cli.py` as a fresh subprocess per job (`core.py:416`), so the list dies with the process. **Yes** if the backend ever calls `run_pipeline` in-process. Then it leaks memory and mixes accounting across jobs. | VERIFIED (code); impact INFERRED, high |
| `generator._client()` with `@functools.lru_cache(maxsize=1)` | `generator.py:380-387` | Caches one OpenAI client built from the env at first use. A rotated key is not picked up until the process restarts. | Same as above: per subprocess today. | VERIFIED; INFERRED impact |
| `generator.load_env_file()` → `os.environ.setdefault` | `generator.py:100-111`; called by `cli.py:159` for `--generator llm` | Reads `TOKEN_FACTORY_*` from the repo-root `.env` into the **process env**. On a server, the key must come from `/etc/vtga-demo.env` (service file `:13-19`); a stray repo `.env` would silently fill in missing values. | Yes for a server; the unit file already warns against a repo `.env`. | VERIFIED |
| `Runtime.jobs` + `MAX_JOBS = 200` | `core.py:313`, `:319` | In memory, lost on restart, evicts finished jobs past 200. | Replace with SQLite. | VERIFIED |
| `LiveLimiter._ip`, `_all`, `_busy` | `core.py:232-234` | In memory: **a restart resets the daily total and per-IP windows**, so a crash loop (`Restart=on-failure`, service `:25`) defeats the daily cap. | Yes for a spend cap. | VERIFIED (code); crash-loop effect INFERRED, high |
| `Runtime._json_support` | `core.py:321`, `:382-390` | Cached once; harmless. | No. | VERIFIED |
| Fixed scratch names `_scratch_verify_test.py`, `_scratch_coverage.xml` | `verifier.py:32-33` | Two jobs sharing one sandbox dir would overwrite each other's files. `run_pipeline.py:191-201` refuses parallel gaps for this reason. | No, as long as each job gets its own `--sandbox-cwd` (`core.py:193` sets `workdir/sbx` per job). **Keep it that way.** | VERIFIED |
| `cli.py --sandbox-cwd` default `/tmp/_pipeline_sandbox` | `cli.py:142` | Shared between runs if not overridden. | No: the server always overrides it. | VERIFIED |
| `Config.runs_dir` default `/tmp/vtga-runs` | `core.py:155` | Under systemd `PrivateTmp=true` it is private to the service. | No. | VERIFIED (code); PrivateTmp effect INFERRED |

## Still unverified

- Bitbucket REST endpoint names and slug character rules (section c, rows 1 and 6).
- That uvicorn's `--proxy-headers` rewrites `request.client` (section a).
- Whether the other four demo cases re-seed deterministically today (only billing-toy was re-run).
