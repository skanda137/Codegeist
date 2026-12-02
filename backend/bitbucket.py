"""Bitbucket side of the backend: validate identifiers, build the clone URL, stage a clone.

The backend never accepts a URL from a caller. The Forge app sends the repository's
full name ("workspace/repo_slug"), the PR id, the PR head commit and the diff it read with
requestBitbucket. The clone URL is built here from the validated full name, and only for
bitbucket.org, so a caller cannot point the server at an internal host (SSRF).

Public repositories only, for now: the clone is anonymous HTTPS. The clone runs on the
host, outside the sandbox, so the sandbox keeps no network access (same design as
demo/core.py execute_case: clone on the host, hand cli.py a local path).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

CLONE_HOST = "https://bitbucket.org"
API_REPOS = "https://api.bitbucket.org/2.0/repositories"
API_TIMEOUT_SECONDS = 15

# Bitbucket workspace IDs and repo slugs: lowercase letters, digits, '-', '_', '.'.
# INFERRED from Bitbucket's UI rules; uppercase is allowed here too because the API
# returns full_name with the case the owner typed. Anything else is rejected.
FULL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,61}/[A-Za-z0-9][A-Za-z0-9_.-]{0,61}$")
SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")

CLONE_TIMEOUT_SECONDS = 120
MAX_REPO_BYTES = 200 * 1024 * 1024  # working tree plus .git, after checkout


class StageError(RuntimeError):
    """The repository could not be staged; the message is safe to show to the caller."""


def clone_url(full_name: str) -> str:
    if not FULL_NAME_RE.match(full_name) or ".." in full_name:
        raise ValueError(f"not a Bitbucket repository full name: {full_name!r}")
    return f"{CLONE_HOST}/{full_name}.git"


def _git(args: list, cwd: Path | None = None, timeout: int = CLONE_TIMEOUT_SECONDS) -> subprocess.CompletedProcess:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.path.expanduser("~"),
           "LANG": "C.UTF-8", "GIT_TERMINAL_PROMPT": "0"}  # never wait for a password prompt
    return subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)


def tree_bytes(path: Path) -> int:
    total = 0
    for root, dirs, files in os.walk(path):
        for name in files:
            p = Path(root, name)
            if not p.is_symlink():
                total += p.stat().st_size
    return total


def repo_size(full_name: str) -> int:
    """The repository's size in bytes from Bitbucket's anonymous API (its "size" field), so a
    huge repository is refused before anything is downloaded. Raises StageError."""
    clone_url(full_name)  # validates full_name; the API URL is built from it the same way
    req = urllib.request.Request(f"{API_REPOS}/{full_name}",
                                 headers={"Accept": "application/json", "User-Agent": "vtga-backend"})
    try:
        with urllib.request.urlopen(req, timeout=API_TIMEOUT_SECONDS) as resp:
            data = json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        raise StageError(f"repository {full_name} was not found or is not public "
                         f"(Bitbucket API answered HTTP {exc.code})") from None
    except (urllib.error.URLError, TimeoutError, ValueError):
        raise StageError("could not read the repository's details from the Bitbucket API") from None
    size = data.get("size") if isinstance(data, dict) else None
    if not isinstance(size, int):
        raise StageError("the Bitbucket API did not report the repository's size")
    return size


def stage_repo(full_name: str, head_sha: str, dest: Path) -> None:
    """Refuse an oversized repository using the API, then clone it. Raises StageError."""
    size = repo_size(full_name)
    if size > MAX_REPO_BYTES:
        raise StageError(f"repository is {size // (1024 * 1024)} MB according to Bitbucket; the limit is "
                         f"{MAX_REPO_BYTES // (1024 * 1024)} MB")
    stage_clone(clone_url(full_name), head_sha, dest)


def stage_clone(url: str, head_sha: str, dest: Path) -> None:
    """Clone `url` into `dest` and check out `head_sha`. Raises StageError."""
    if not SHA_RE.match(head_sha):
        raise ValueError(f"not a commit hash: {head_sha!r}")
    try:
        # Full clone, not partial or shallow: cli.py re-clones this directory inside the offline
        # sandbox, which fails on objects a partial clone would fetch lazily.
        r = _git(["clone", "--quiet", "--no-tags", "--no-checkout", "--", url, str(dest)])
        if r.returncode != 0:
            raise StageError("could not clone the repository (is it public?): " + r.stderr.strip()[-300:])
        r = _git(["checkout", "--quiet", head_sha], cwd=dest)
        if r.returncode != 0:
            raise StageError(f"commit {head_sha} is not in the repository's default clone "
                             "(pull requests from forks are not supported yet)")
    except subprocess.TimeoutExpired:
        raise StageError(f"cloning took longer than {CLONE_TIMEOUT_SECONDS} s") from None
    size = tree_bytes(dest)
    if size > MAX_REPO_BYTES:
        raise StageError(f"repository is {size // (1024 * 1024)} MB after checkout; the limit is "
                         f"{MAX_REPO_BYTES // (1024 * 1024)} MB")
