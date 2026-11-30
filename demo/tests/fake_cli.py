"""Stand-in for files-c/section-c/cli.py used ONLY by the tests. Behaviour is chosen with
TOKEN_FACTORY_FAKE_MODE (those variables are the only ones the server passes through):
  ok     write --output and --json-output, exit 0
  fail   print the API key to stderr, exit 1 (tests that the server redacts it)
  sleep  start a grandchild `timeout 60 sleep 60` in its own process group, then sleep (timeout test)
  hold   wait until the file named by TOKEN_FACTORY_FAKE_RELEASE exists, then behave like ok
Every non-help call appends its argv to TOKEN_FACTORY_FAKE_ARGV_LOG."""
import json
import os
import subprocess
import sys
import time

argv = sys.argv[1:]
if "--help" in argv:
    print("usage: fake_cli [--output OUTPUT]" + ("" if os.environ.get("FAKE_CLI_NO_JSON") else " [--json-output JSON_OUTPUT]"))
    sys.exit(0)

log = os.environ.get("TOKEN_FACTORY_FAKE_ARGV_LOG")
if log:
    with open(log, "a") as f:
        f.write(json.dumps(sys.argv) + "\n")

mode = os.environ.get("TOKEN_FACTORY_FAKE_MODE", "ok")
if mode == "fail":
    print("boom: the generator call failed; key was " + os.environ.get("TOKEN_FACTORY_API_KEY", "<none>"), file=sys.stderr)
    sys.exit(1)
if mode == "sleep":
    child = subprocess.Popen(["timeout", "60", "sleep", "60"])
    with open(os.environ["TOKEN_FACTORY_FAKE_PID_LOG"], "w") as f:
        f.write(str(child.pid))
    time.sleep(60)
    sys.exit(0)
if mode == "hold":
    release = os.environ["TOKEN_FACTORY_FAKE_RELEASE"]
    for _ in range(300):
        if os.path.exists(release):
            break
        time.sleep(0.1)


def arg(flag):
    return argv[argv.index(flag) + 1] if flag in argv else None


result = {
    "repo": "fake", "diff_summary": "1 file(s) changed: billing.py", "duration_seconds": 0.1,
    "counts": {"gaps_found": 1, "tests_generated": 1, "verified": 1, "not_verified": 0, "errored": 0},
    "records": [{"gap": {"file": "billing.py", "start_line": 5, "end_line": 5, "function_context": "f",
                         "reason": "partial_branch", "label": "billing.py:5 (in f) [partial_branch]"},
                 "final_status": "verified_pass",
                 "attempts": [{"attempt": 1, "tier": "fake-tier", "code": "def test_x():\n    assert 1 == 2 - 1",
                               "verdict": {"status": "pass", "coverage_hit": True, "verified": True,
                                           "message": "passed and hit target lines"}}]}],
    "report_markdown": "# fake report",
}
if arg("--json-output"):
    with open(arg("--json-output"), "w") as f:
        json.dump(result, f)
if arg("--output"):
    with open(arg("--output"), "w") as f:
        f.write(result["report_markdown"])
