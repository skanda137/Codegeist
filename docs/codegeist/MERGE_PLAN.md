# Merge plan: one pull request into `main`

State on 2026-12-21: `origin/main` (`b563ccb`) is an ancestor of `chore/final-pass`, so the merge cannot conflict.
`feat/judge-polish` is behind `chore/final-pass` by the commits of the last two days; CI passed on its tip.

## Order

1. Push the final pass onto the same branch, so one pull request carries everything:
   `git push origin chore/final-pass:feat/judge-polish`
2. On GitHub, **Actions**: wait for all four jobs on that commit to pass: `python (3.12)`, `python (3.14)`,
   `forge-app` (includes the tunnel-host check), `shell`.
3. Open a pull request `feat/judge-polish` -> `main`. Wait for the checks on the pull request too.
4. Merge with **Create a merge commit**. Do not squash or rebase: the README's Provenance section relies on the git
   history. The merge commit uses your GitHub account's commit email; check **Settings, Emails** first if that should be a
   particular address.
5. Check that the run on `main` passes.
6. Open the repository logged out, on `main`: the README shows the architecture diagram, the Status table has the live run,
   and `docs/submission/architecture.svg` opens.

## After the merge

- Check that `origin/main` contains every commit (`git log origin/main --oneline -5`) and that
  `backend/deploy/setup_vm.sh` on `main` is the fixed one (it contains the line "bwrap sandbox under the unit's settings").
- The running VM was set up from `feat/judge-polish`; it does not need to change. If you ever rebuild it, use `main`.
- Do not open separate pull requests for `feat/vm-caddy` or `feat/submission-kit`; they are contained in this one.
- `origin/docs/kill-test-workspace-b` is not contained in this merge. Leave it.

## Stop if

- A check fails. Do not merge; fix on the branch first.
- `forge-app/manifest.yml` shows anything but `codegeist.eastasia.cloudapp.azure.com` under `address:`.
