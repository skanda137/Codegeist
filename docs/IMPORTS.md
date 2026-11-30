# Import inventory

Written 2026-11-30 on branch `codegeist-prep` (base `demo-site` @ `95eef4e`). Covers every
tracked `.py` file under `files-c/`, `eval/`, `demo/` and `scripts/` (48 files).

Tags: **RECORDED** means a commit, docstring, comment or doc in this repo states the reason,
and the source is cited. **INFERRED** means reasoned from the code, and the basis is stated.

## How this was produced

1. The grep from `PROJECT_CONTEXT.md` section 14.5 was run first. **Its counts are not usable
   as is:** it walks `demo/seed_out/`, which is gitignored but present on disk and holds full
   clones of sqlparse, boltons and others. That is why `sqlparse` (71) and `boltons` (37) top
   its list, even though no file of ours imports them.
2. The inventory below comes from parsing `git ls-files -- 'files-c/*.py' 'eval/*.py'
   'demo/*.py' 'scripts/*.py'` with `ast`. It includes indented and lazy imports, and each
   module is classed as stdlib, third-party or ours using `sys.stdlib_module_names`
   (Python 3.14.4, venv `~/.venvs/vtga-demo`).
3. Packages that are run as commands (`python -m coverage`, `uvicorn ...`) and never imported
   were found by grepping for `-m <pkg>` and the systemd unit.

Installed versions (checked with `importlib.metadata` in `~/.venvs/vtga-demo`): pytest 9.1.1,
coverage 7.16.2, openai 3.31.0, httpx2 2.16.0, httpx 0.28.1, fastapi 0.162.0, uvicorn 0.54.0,
pydantic 2.14.1, starlette 1.10.0.

## Third-party packages we depend on

| Package | Pinned in | Where used | Role and why | Tag |
|---|---|---|---|---|
| **pytest** | `requirements.txt` (9.1.1) | Run as `-m pytest` inside the sandbox: `files-c/section-a/verifier.py:25`, `:40`. Imported by 12 test files, e.g. `files-c/section-b/test_generator.py:4`, `demo/tests/conftest.py:7` | (1) Runs the target repo's suite and each candidate test under coverage. (2) Our own test runner. The pinned version is the one the Oct 14 audit re-runs used. | Pin: **RECORDED** (commit `7406dc0`). Choice of pytest: **INFERRED** (the generator prompt and lint expect `def test_*` and `pytest.raises`, see `generator.py`; no doc says why pytest rather than unittest) |
| **coverage** (coverage.py) | `requirements.txt` (7.16.2) | Never imported. Run as `-m coverage run --branch --source=.` and `coverage xml` at `files-c/section-a/verifier.py:25-26`, `:40-41` | Produces the branch-mode XML with `missing-branches`, which gap finding (`coverage_diff.py`) and the closure rule (`verifier.py:86-113`) read. Branch data is needed because line hits cannot show whether the missing side of an `if` was taken. | Need for branch data: **RECORDED** (`verifier.py:86-92` docstring, audit E1). `--source=.`: **RECORDED** (`verifier.py:18-20`). Pin: **RECORDED** (`7406dc0`). Choice of coverage.py over other tools: **INFERRED** (it is the tool that emits `missing-branches` in XML; no doc compares alternatives) |
| **openai** | `requirements.txt` (3.31.0) | `files-c/section-b/generator.py:382` (lazy, inside the client factory, `OpenAI(base_url=..., max_retries=2)` at `:387`); `files-c/section-c/run_pipeline.py:36` (error classes `APITimeoutError`, `RateLimitError` at `:48`); `scripts/check_token_factory.py:23`; tests `section-b/conftest.py:5`, `section-b/test_generator.py:3`, `section-c/test_pipeline_integration.py:9` | Client for Nebius Token Factory, which exposes an OpenAI-compatible API. The lazy import keeps unit tests from needing the package (comment at `generator.py:382`). `run_pipeline.py` imports it only to treat timeouts and rate limits as a failed attempt rather than a crash. | **RECORDED** (`generator.py:7` docstring; `docs/submission/DESCRIPTION.md:41`; `run_pipeline.py:45-47` comment; pin `7406dc0`) |
| **fastapi** | `demo/requirements.txt` (0.162.0) | `demo/server.py:13-14`; `demo/tests/conftest.py:8` (`fastapi.testclient.TestClient`) | Web framework for the demo server (`GET /`, `/api/cases`, `POST /api/run`, `GET /api/run/<id>`, `/healthz`). | What: **RECORDED** (`demo/deploy/README.md:7`, `server.py:1`). Why FastAPI: **INFERRED** (not recorded; likely request validation via pydantic, see next row) |
| **pydantic** | not pinned directly (FastAPI pulls it in: `pydantic>=2.9.0`) | `demo/server.py:15`, `RunRequest` at `:31-36` | Request schema with `extra="forbid"`, so a request may carry only `case_id` and `mode`, and anything else is a 422. | **RECORDED** (`server.py:32-33` docstring: "Extra fields are rejected with 422, so nothing else can reach the server's logic, let alone argv") |
| **uvicorn** | `demo/requirements.txt` (0.54.0) | Never imported. `demo/deploy/vtga-demo.service:24` (`ExecStart=.../uvicorn demo.server:create_app --factory ... --proxy-headers --forwarded-allow-ips=127.0.0.1`); `demo/server.py:3` docstring | ASGI server that runs the FastAPI app. | What: **RECORDED** (service file, `server.py:3`). Why uvicorn: **INFERRED** (the standard ASGI server for FastAPI; not recorded) |
| **httpx2** | not pinned directly (openai 3.31.0 requires `httpx2<3,>=2.12.0`) | `files-c/section-c/test_pipeline_integration.py:8` (`import httpx2 as httpx`) | Builds fake `httpx.Request`/`Response` objects (`:56`, `:142`) so the test can raise real `openai` error types without network access. Also what Starlette's `TestClient` imports first (`starlette/testclient.py:28`). | Role: **RECORDED** (comment at `:8`: "the transport openai 3.x is built on"). **That comment's claim "(requirements.txt pins it)" is wrong** (VERIFIED: `requirements.txt` lists only pytest, coverage and openai; httpx2 arrives transitively through openai) |
| **httpx** | `demo/requirements-dev.txt` (0.28.1) | Not imported by any tracked file | Listed "for running demo/tests only" (`requirements-dev.txt:1`), presumably for `fastapi.testclient`. | Scope: **RECORDED** (`requirements-dev.txt:1`). Need: **INFERRED, possibly redundant**: Starlette 1.10's `TestClient` imports `httpx2` first and falls back to `httpx` only if `httpx2` is missing (`starlette/testclient.py:28-32`), and httpx2 is always present via openai. Untested whether demo/tests pass without httpx; see Unexplained |

Transitive packages that are imported nowhere in our code (anyio, jiter, starlette as a module,
typing-extensions and so on) are left out.

## Third-party packages that only the seeded eval repos use (not our runtime)

These appear inside **string literals** that `eval/build_repos.py` and
`eval/heldout/build_heldout.py` write out as repos under test. Each generated repo lists them in
its own `requirements.txt`, and `prepare_env` installs them into the sandbox. Our code never
imports them.

| Package | Where | Why | Tag |
|---|---|---|---|
| requests 2.32.3 | `eval/build_repos.py:235`, `:255`; `eval/heldout/build_heldout.py:192` | The "third_party" gap category | **RECORDED** (`eval/build_repos.py:14-15` docstring: "third_party (calls requests / python-dateutil, listed in requirements.txt)") |
| python-dateutil 2.9.0.post0 | `eval/build_repos.py:312`, `:333`; `eval/heldout/build_heldout.py:78` | Same category; the held-out `ledger` repo | **RECORDED** (same docstring; `build_heldout.py:24`) |
| PyYAML | `eval/heldout/build_heldout.py` (cfgload) | A probe: the dependency is declared only in `pyproject.toml` | **RECORDED** (`build_heldout.py:8`) |

## Standard library modules used

`__future__ argparse ast builtins collections contextlib copy csv dataclasses datetime functools
glob hashlib html json os pathlib random re secrets shlex shutil signal subprocess sys tempfile
threading time typing unittest urllib xml`

Not given a "why" line, since they need no install. The ones that matter for security review are
`subprocess` (`sandbox_client.py`), `shlex` (`verifier.py`, `run_pipeline.py`), `secrets` and
`threading` (`demo/core.py`), and `signal` (process-group kill).

## Our own modules

`_paths build_repos check_isolation cli conftest coverage_diff demo demo_pipeline generator
generator_stub models pipeline_models render run_eval run_pipeline sandbox_client verifier`.
`_paths` is the `sys.path` shim that lets section-c import section-a and section-b, because
`files-c/section-*` are not packages.

## Unexplained (study list)

1. **Why both `httpx` and `httpx2`?** Is `demo/requirements-dev.txt`'s `httpx==0.28.1` still
   needed now that openai 3.x brings in httpx2 and Starlette prefers it? Not tested. To check,
   create a throwaway venv without httpx and run `demo/tests`.
2. **Why pytest over unittest** for target repos, and **why FastAPI and uvicorn** for the demo:
   no recorded reason.
3. **pydantic and httpx2 are imported directly but not pinned directly.** Their versions follow
   whatever fastapi and openai resolve to. No reason is recorded for leaving them unpinned.
