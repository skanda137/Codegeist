"""Build every allowlisted demo case as a local git repo plus a diff file, deterministically.

    python demo/seed.py [--out DIR] [--only ID,ID]   (default: demo/seed_out, or $VTGA_SEED_DIR)

Why local repos: the sandbox has no network, so a live run clones from a local path. Commit
dates, names and messages are fixed, so the commit SHA is the same on every machine and can be
pinned in demo/allowlist.json.

  billing-toy                 the toy PR from files-c (constructed)
  seeded-inventory, -textkit  eval/build_repos.py repos with no third-party dependency
  boltons-453-dropped-tests   boltons PR #453 with the PR's own test changes reverted, as in
                              eval/run_real.py --drop-pr-tests (constructed)
  sqlparse-865                sqlparse PR #865 as merged: 0 gaps

The two real PRs are fetched from GitHub here, on the host (this script needs network for
them; the sandbox never does). Their diffs come from docs/evidence/pr_cache.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PR_CACHE = ROOT / "docs" / "evidence" / "pr_cache"
NO_USER_GIT_CONFIG = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}

FIXED = {
    "GIT_AUTHOR_NAME": "vtga-seed", "GIT_AUTHOR_EMAIL": "seed@example.invalid",
    "GIT_COMMITTER_NAME": "vtga-seed", "GIT_COMMITTER_EMAIL": "seed@example.invalid",
    "GIT_AUTHOR_DATE": "2026-01-01T00:00:00+0000", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00+0000",
}

BASE_BILLING = '"""Billing helpers."""\n'
BASE_TEST = "def test_placeholder():\n    assert True\n"
PR_BILLING = (
    '"""Billing helpers."""\n\n\n'
    "def calculate_discount(amount: float, is_member: bool) -> float:\n"
    "    if is_member:\n"
    "        discount = amount * 0.20\n"
    "    else:\n"
    "        discount = amount * 0.05\n"
    "        log_non_member_purchase(amount)\n"
    "    return amount - discount\n\n\n"
    "def log_non_member_purchase(amount: float) -> None:\n"
    '    print(f"non-member purchase: {amount}")\n'
)
PR_TEST = (
    "from billing import calculate_discount\n\n\n"
    "def test_calculate_discount_for_member():\n"
    "    assert calculate_discount(100.0, is_member=True) == 80.0\n"
)


def _git(repo: Path, *args: str) -> str:
    env = {**os.environ, **FIXED, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True, env=env).stdout


def billing_toy(out: Path) -> dict:
    case_dir = out / "billing-toy"
    if case_dir.exists():
        shutil.rmtree(case_dir)
    repo = case_dir / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    (repo / "billing.py").write_text(BASE_BILLING)
    (repo / "test_billing.py").write_text(BASE_TEST)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    (repo / "billing.py").write_text(PR_BILLING)
    (repo / "test_billing.py").write_text(PR_TEST)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "add calculate_discount, only the member path is tested")
    diff = _git(repo, "diff", "HEAD~1", "HEAD")
    (case_dir / "pr.diff").write_text(diff)
    return {"id": "billing-toy", "ref": _git(repo, "rev-parse", "HEAD").strip(), "repo": str(repo), "diff": str(case_dir / "pr.diff")}


def _fresh(case_dir: Path) -> Path:
    if case_dir.exists():
        shutil.rmtree(case_dir)
    case_dir.mkdir(parents=True)
    return case_dir


@contextlib.contextmanager
def _no_user_git_config():
    """build_repos.py runs git with os.environ; keep the user's git config out of the SHAs."""
    saved = {k: os.environ.get(k) for k in NO_USER_GIT_CONFIG}
    os.environ.update(NO_USER_GIT_CONFIG)
    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def seeded(out: Path, name: str) -> dict:
    """One of eval/build_repos.py's repos (fixed dates there too), moved to <id>/repo."""
    sys.path.insert(0, str(ROOT / "eval"))
    from build_repos import build_repo
    case_id = f"seeded-{name}"
    case_dir = _fresh(out / case_id)
    with _no_user_git_config():
        spec = build_repo(case_dir, name)
    Path(spec.path).rename(case_dir / "repo")
    (case_dir / "pr.diff").write_text(spec.diff)
    return {"id": case_id, "ref": spec.pr_sha, "repo": str(case_dir / "repo"), "diff": str(case_dir / "pr.diff")}


def _is_test_file(path: str) -> bool:  # same rule as files-c/section-c/cli.py is_test_file
    name = os.path.basename(path)
    return name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"


def _test_sections(diff: str) -> str:
    """The parts of a unified diff that touch test files (as eval/run_real.py pr_test_hunks)."""
    sections = ["diff --git " + s for s in diff.split("diff --git ")[1:]]
    return "".join(s for s in sections if _is_test_file(s.split("\n", 1)[0].split(" b/")[-1]))


def real_pr(out: Path, case_id: str, stem: str, drop_tests: bool) -> dict:
    """A cached public PR (docs/evidence/pr_cache/<stem>.json/.diff) at its head SHA, fetched
    here on the host. drop_tests: revert the PR's own test changes in one fixed-date commit."""
    meta = json.loads((PR_CACHE / f"{stem}.json").read_text())
    diff = (PR_CACHE / f"{stem}.diff").read_text()
    case_dir = _fresh(out / case_id)
    repo = case_dir / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "fetch", "-q", meta["clone_url"], meta["fetch_ref"])
    head = _git(repo, "rev-parse", "FETCH_HEAD").strip()
    if head != meta["head_sha"]:
        raise RuntimeError(f"{case_id}: {meta['fetch_ref']} is now {head}, cached head is {meta['head_sha']}")
    _git(repo, "checkout", "-q", "-b", "pr", head)
    if drop_tests:
        tests = _test_sections(diff)
        if not tests:
            raise RuntimeError(f"{case_id}: the PR changes no test files")
        (case_dir / "pr_tests.diff").write_text(tests)
        _git(repo, "apply", "-R", str(case_dir / "pr_tests.diff"))
        _git(repo, "commit", "-q", "-am", "demo: drop the PR's own test changes")
    (case_dir / "pr.diff").write_text(diff)
    return {"id": case_id, "ref": _git(repo, "rev-parse", "HEAD").strip(), "repo": str(repo),
            "diff": str(case_dir / "pr.diff")}


BUILDERS = {
    "billing-toy": billing_toy,
    "seeded-inventory": lambda out: seeded(out, "inventory"),
    "seeded-textkit": lambda out: seeded(out, "textkit"),
    "boltons-453-dropped-tests": lambda out: real_pr(out, "boltons-453-dropped-tests", "mahmoud__boltons__453", True),
    "sqlparse-865": lambda out: real_pr(out, "sqlparse-865", "andialbrecht__sqlparse__865", False),
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.environ.get("VTGA_SEED_DIR") or str(Path(__file__).resolve().parent / "seed_out"))
    ap.add_argument("--only", help="comma-separated case ids; default: all")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for cid in (args.only.split(",") if args.only else BUILDERS):
        info = BUILDERS[cid](out)
        print(f"seeded {info['id']}: ref {info['ref']}\n  repo {info['repo']}\n  diff {info['diff']}")


if __name__ == "__main__":
    main()
