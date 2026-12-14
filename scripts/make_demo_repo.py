"""Build a demo repository to push to Bitbucket as the public demo PR.

    python scripts/make_demo_repo.py <empty target dir> [--demo billing|inventory|textkit]

Produces a git repo with two branches: `main` (the base) and a feature branch (the head). Opening a pull
request feature branch -> main gives the panel its untested changes.

  billing    (default) feature/discount: 3 gaps, small. The same files the pipeline tests and the stub
             generator use (files-c/section-c/demo_pipeline.py), so the backend in stub mode verifies all 3
             with no model calls.
  inventory  feature/stock-tools: 6 gaps (the eval's seeded repo; exceptions, stateful methods, a loop).
  textkit    feature/text-tools: 8 gaps (the eval's seeded repo; loops, an exception, an exit arc).
  The two seeded repos need the real model (VTGA_GENERATOR=llm): the stub only knows the billing tests.
  Gap counts were measured with the real gap finder, offline, on 2026-12-14.

Every commit is authored and committed by the git identity configured on this machine (`git config user.name`
and `user.email`), never by the fixture's built-in "Test" or "Eval" identity.

Makes no network calls and does not push. Prints the push commands to run yourself.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "files-c" / "section-c"))
sys.path.insert(0, str(ROOT / "eval"))
from demo_pipeline import build_fixture_repo  # noqa: E402
from build_repos import build_repo  # noqa: E402

BASE = "main"
HEADS = {"billing": "feature/discount", "inventory": "feature/stock-tools", "textkit": "feature/text-tools"}


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def configured_identity() -> tuple[str, str]:
    """The person running this: git's own user.name and user.email, looked up outside any repository."""
    values = []
    for key in ("user.name", "user.email"):
        r = subprocess.run(["git", "config", "--get", key], cwd=tempfile.gettempdir(), capture_output=True, text=True)
        values.append(r.stdout.strip())
    if not all(values):
        raise SystemExit("set your git identity first: git config --global user.name ... ; git config --global user.email ...")
    return values[0], values[1]


def build_source(demo: str, tmp: Path) -> Path:
    """A repo whose last commit is the PR and whose first commit is the base."""
    if demo == "billing":
        built, _diff, _sha = build_fixture_repo(tmp)
        return built
    return Path(build_repo(tmp, demo).path)


def make(target: Path, demo: str = "billing") -> Path:
    if demo not in HEADS:
        raise SystemExit(f"unknown demo {demo!r}; choose from {', '.join(HEADS)}")
    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"{target} is not empty")
    name, email = configured_identity()
    head = HEADS[demo]
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree(build_source(demo, Path(tmp)), target, dirs_exist_ok=True)
    # On WSL's /mnt/c every file looks executable, so git would see mode changes and refuse the checkout.
    git(target, "config", "core.fileMode", "false")
    # The fixture repos carry their own identity in .git/config; remove it so the real one is used.
    for key in ("user.name", "user.email"):
        subprocess.run(["git", "config", "--unset", key], cwd=target, capture_output=True)
    git(target, "branch", "-M", head)
    git(target, "-c", f"user.name={name}", "-c", f"user.email={email}", "rebase", "-q", "--root",
        "--exec", "git commit -q --amend --no-edit --reset-author")
    git(target, "branch", BASE, f"{head}~1")
    git(target, "checkout", "-q", BASE)
    return target


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", type=Path, help="an empty directory to build the repository in")
    ap.add_argument("--demo", choices=sorted(HEADS), default="billing")
    args = ap.parse_args()
    repo = make(args.target.resolve(), args.demo)
    head = HEADS[args.demo]
    slug = f"{args.demo}-demo"
    print(f"built {repo}")
    print(git(repo, "log", "--oneline", "--all", "--graph"))
    print(f"""
Next (you run these; nothing is pushed by this script):
  1. Bitbucket: create a PUBLIC repository named {slug} in your team workspace, empty (no README).
  2. cd "{repo}"
     git remote add origin https://bitbucket.org/<workspace>/{slug}.git
     git push -u origin {BASE} {head}
  3. Bitbucket: open a pull request {head} -> {BASE}.""")
    return 0


if __name__ == "__main__":
    sys.exit(main())
