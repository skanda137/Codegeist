# Status check (written 2026-12-20, laptop 11:43; the VM clock read 06:13 UTC)

Evidence only. Each line comes from a command run on the day.

## Repository
- Branch `chore/final-pass`, clean, equal to `origin/feat/judge-polish` at `6868a1a`. `origin/main` is still `b563ccb`.
- CI on `6868a1a` (GitHub check runs): python 3.12 success, python 3.14 success, forge-app success, shell success.

## VM (`codegeist.eastasia.cloudapp.azure.com`)
- `vtga-backend` active, `caddy` active, up 3 days 18 hours (no reboot since Dec 16).
- `/healthz` from the laptop: 200, `generator: llm`, `jobs_today: 0`, `global_per_day: 40`, `queued_or_running: 0`.
- `VTGA_PER_INSTALLATION_PER_DAY=15`, `VTGA_MAX_GAPS=8`, `VTGA_GENERATOR=llm`.

## Jobs in the VM store (all of them)

| Job | Created (UTC) | Repository, PR | Status | Note |
|---|---|---|---|---|
| `xQv6p9jL` | 12-16 13:04 | `does-not-exist-smoke`, 1 | error | the zero-model smoke test: repository not found, 0.4 s |
| `4Hg4qb1M` | 12-17 06:54 | `billing-demo`, 1 | error | `bwrap: Can't mount proc on /newroot/proc: Operation not permitted`, 2.8 s, before any model call. Fixed in `6868a1a` |

**No job has run since the fix. No real-model job has finished.**

## Bitbucket (anonymous API)
- `codegeist936/inventory-demo`: public, branches `main` and `feature/stock-tools` pushed, **no pull request**.
- `codegeist936/billing-demo`: public, PR #1 open (from `feature/discount`, created 2026-12-05).

## Path
B: no successful real-model job exists. Next is the first real-model run on `inventory-demo`, which first needs its pull request.
