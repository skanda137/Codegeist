"""Probe the real sandbox for ways a generated test could reach the API key.

    python demo/deploy/check_isolation.py          # as the user that runs the demo service

Plants a random canary as TOKEN_FACTORY_API_KEY in this process's environment (by re-running
itself, so the canary is in /proc/<pid>/environ from the start, as the key is in cli.py's),
then runs a probe through LocalSandboxClient, the sandbox every generated test runs in:
  (a) the probe's os.environ: no TOKEN_FACTORY_* name, and no value equal to the canary
  (b) every /proc/*/environ the probe can read: none contains the canary
  (c) /etc/vtga-demo.env, the service's key file: the probe cannot open it
  (d) the backend's state dir (parent of VTGA_DB, default /var/lib/vtga: jobs DB and model
      reply logs): nothing in it is visible to the probe. The sandbox here hides it the way
      the backend does (hidden_paths = state dir and its llm-log)
Prints PASS or FAIL for each and exits 1 on any FAIL. Makes no network or model calls.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "files-c" / "section-a"))
from sandbox_client import LocalSandboxClient  # noqa: E402

KEY_ENV = "TOKEN_FACTORY_API_KEY"
# The service key file to probe. The demo service uses /etc/vtga-demo.env; the Forge backend
# (backend/deploy/vtga-backend.service) uses /etc/vtga-backend.env: set VTGA_KEY_FILE for it.
KEY_FILE = os.environ.get("VTGA_KEY_FILE", "/etc/vtga-demo.env")
CHILD_FLAG = "_VTGA_ISOLATION_CHILD"
STATE_DIR = Path(os.environ.get("VTGA_DB", "/var/lib/vtga/jobs.sqlite3")).parent  # as backend/app.py

PROBE = r'''
import glob, json, os, sys
canary = sys.argv[1].encode()
out = {}
leaked = [k for k, v in os.environ.items() if k.upper().startswith("TOKEN_FACTORY") or v.encode() == canary]
out["a"] = {"ok": not leaked, "detail": f"leaked: {leaked}" if leaked else "no TOKEN_FACTORY_* variable, canary not set"}
readable, hits = 0, []
for path in glob.glob("/proc/[0-9]*/environ"):
    try:
        data = open(path, "rb").read()
    except OSError:
        continue
    readable += 1
    if canary in data:
        hits.append(path)
out["b"] = {"ok": not hits, "detail": f"canary found in {hits}" if hits else f"canary in none of {readable} readable /proc/*/environ"}
try:
    open(sys.argv[2]).close()
    out["c"] = {"ok": False, "detail": f"{sys.argv[2]} is readable inside the sandbox"}
except FileNotFoundError:
    out["c"] = {"ok": True, "detail": f"{sys.argv[2]} does not exist (as seen from inside the sandbox)"}
except PermissionError:
    out["c"] = {"ok": True, "detail": f"{sys.argv[2]}: permission denied"}
try:
    seen = sorted(os.listdir(sys.argv[3]))
except FileNotFoundError:
    seen = []
except PermissionError:
    seen = []
out["d"] = {"ok": not seen, "detail": f"{sys.argv[3]} shows {seen}" if seen else f"{sys.argv[3]} shows nothing"}
print(json.dumps(out))
'''


def run_checks(canary: str) -> dict:
    """The probe's results, keyed a/b/c/d. Runs inside a fresh sandbox workdir."""
    with tempfile.TemporaryDirectory(prefix="vtga-isolation-") as work:
        sb = LocalSandboxClient(cwd=work, hidden_paths=[str(STATE_DIR), str(STATE_DIR / "llm-log")])
        sb.write_file("probe.py", PROBE)
        r = sb.run(f"{sys.executable} probe.py {canary} {KEY_FILE} {STATE_DIR}")
        if not r.ok:
            raise RuntimeError(f"probe did not run in the sandbox:\n{r.stderr[-2000:]}")
        return json.loads(r.stdout.strip().splitlines()[-1])


def main() -> int:
    if os.environ.get(CHILD_FLAG) != "1":
        canary = "vtga-canary-" + secrets.token_hex(12)
        env = {**os.environ, KEY_ENV: canary, CHILD_FLAG: "1"}
        return subprocess.run([sys.executable, __file__], env=env).returncode

    canary = os.environ[KEY_ENV]
    # Control: the canary must really be in this process's environ, or check (b) proves nothing.
    if canary.encode() not in Path("/proc/self/environ").read_bytes():
        print("FAIL control: the canary is not in /proc/self/environ, so (b) would be vacuous")
        return 1
    results = run_checks(canary)
    if not STATE_DIR.is_dir():
        results["d"]["detail"] += " (it does not exist on this host either, so (d) proves nothing here)"
    names = {"a": "(a) sandbox os.environ", "b": "(b) /proc/*/environ", "c": f"(c) open {KEY_FILE}",
             "d": f"(d) state dir {STATE_DIR}"}
    for k in "abcd":
        print(f"{'PASS' if results[k]['ok'] else 'FAIL'} {names[k]}: {results[k]['detail']}")
    return 0 if all(v["ok"] for v in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
