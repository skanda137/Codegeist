# Merge plan: one pull request into `main`

State on 2026-12-16: `origin/main` is an ancestor of `feat/judge-polish`, so the merge cannot conflict.
`feat/judge-polish` already contains `feat/vm-caddy` and `feat/submission-kit`. CI (python 3.12 and 3.14,
forge-app, shell) passed on `d781fa8`, the tip of `origin/feat/judge-polish`.

## Order

1. Push the final pass onto the same branch, so one pull request carries everything:
   `git push origin chore/final-pass:feat/judge-polish`
2. On GitHub, **Actions**: wait for all four jobs on that new commit to pass:
   `python (3.12)`, `python (3.14)`, `forge-app` (includes the tunnel-host check), `shell`.
3. Open a pull request `feat/judge-polish` -> `main`. Wait for the checks on the pull request too.
4. Merge with **Create a merge commit**. Do not squash or rebase: the README's Provenance section
   relies on the git history. The merge commit uses your GitHub account's commit email; check
   **Settings, Emails** first if that should be a particular address.
5. Check that the run on `main` passes.
6. Open the repository logged out: the README shows the Codegeist section and the Status table.

## After the merge

- Use `main` for the VM download link and as the branch argument of `setup_vm.sh`
  (`backend/deploy/VM_RUNBOOK.md`). If the VM was already set up from another branch, rerun the script with `main`.
- Do not open separate pull requests for `feat/vm-caddy` or `feat/submission-kit`; they are contained in this one.
- `origin/docs/kill-test-workspace-b` is not contained in this merge. Leave it unless you want its note.

## Stop if

- A check fails. Do not merge; fix on the branch first.
- `forge-app/manifest.yml` shows anything but `vtga-backend.example.com` (or the final VM host, once you choose
  to commit it) under `address:`.
