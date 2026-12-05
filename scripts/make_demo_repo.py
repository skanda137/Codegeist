"""Build the billing demo repository to push to Bitbucket as the public demo PR.

    python scripts/make_demo_repo.py <empty target dir>

Produces a git repo with two branches: `main` (base: placeholder billing module and test)
and `feature/discount` (head: adds calculate_discount() with only the member path tested).
Opening a PR feature/discount -> main gives the panel 3 gaps (an uncovered branch body, a
partial branch, an uncovered helper). These are the same files the pipeline tests and the
stub generator use (files-c/section-c/demo_pipeline.py), so the backend in stub mode
verifies all 3 without model calls.

Makes no network calls and does not push. Prints the push commands to run yourself.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "files-c" / "section-c"))
from demo_pipeline import build_fixture_repo  # noqa: E402

BASE, HEAD = "main", "feature/discount"


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def make(target: Path) -> Path:
    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"{target} is not empty")
    with tempfile.TemporaryDirectory() as tmp:
        built, _diff, _sha = build_fixture_repo(Path(tmp))
        shutil.copytree(built, target, dirs_exist_ok=True)
    # On WSL's /mnt/c every file looks executable, so git would see mode changes and refuse the checkout.
    git(target, "config", "core.fileMode", "false")
    git(target, "branch", "-M", HEAD)
    git(target, "branch", BASE, f"{HEAD}~1")
    git(target, "checkout", "-q", BASE)
    return target


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    repo = make(Path(sys.argv[1]).resolve())
    print(f"built {repo}")
    print(git(repo, "log", "--oneline", "--all", "--graph"))
    print(f"""
Next (you run these; nothing is pushed by this script):
  1. Bitbucket: create a PUBLIC repository named billing-demo in your team workspace, empty (no README).
  2. cd "{repo}"
     git remote add origin https://bitbucket.org/<workspace>/billing-demo.git
     git push -u origin {BASE} {HEAD}
  3. Bitbucket: open a pull request {HEAD} -> {BASE}.""")
    return 0


if __name__ == "__main__":
    sys.exit(main())
