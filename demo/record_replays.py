"""Phase 1: run every allowlisted case ONCE for real and save demo/replays/<id>.json.

    export TOKEN_FACTORY_API_KEY=...        # in your shell only; this script never reads or writes .env
    python demo/seed.py                      # build the constructed case(s) first
    python demo/record_replays.py --check    # no model calls: validates allowlist, seeds, cli, key presence
    python demo/record_replays.py            # real runs, writes demo/replays/<id>.json

Budget: at most --budget (default 40) Token Factory calls. The generator makes 1 call per attempt
plus at most 1 repair call, so calls <= 2 x tests_generated. That is an UPPER BOUND computed after
each case (INFERRED from generator.py's design; the script cannot see the real count). New cases stop
being started once the bound reaches the budget; a single case can still overshoot by its own size,
so keep --max-attempts at 3 or less in the allowlist.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from demo.core import KEY_ENV, Config, Runtime, case_files_ready  # noqa: E402


def git(cfg: Config, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cfg.repo_root, check=True, capture_output=True, text=True).stdout.strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", help="comma-separated case ids")
    ap.add_argument("--budget", type=int, default=40, help="max Token Factory calls (upper-bound estimate)")
    ap.add_argument("--check", action="store_true", help="validate everything, make no model calls")
    ap.add_argument("--allow-dirty", action="store_true", help="record even if the working tree has uncommitted changes")
    args = ap.parse_args()

    cfg = Config.from_env()
    rt = Runtime(cfg)
    wanted = [c for c in (args.only.split(",") if args.only else rt.cases) if c]
    unknown = [c for c in wanted if c not in rt.cases]
    if unknown:
        print(f"unknown case id(s): {unknown}", file=sys.stderr)
        return 2

    problems = []
    for cid in wanted:
        why = case_files_ready(rt.cases[cid], cfg)
        print(f"  {cid}: {'ready' if why is None else 'NOT READY - ' + why}")
        if why:
            problems.append(cid)
    json_ok = rt.json_supported()
    print(f"  cli.py supports --json-output: {json_ok}")
    print(f"  {KEY_ENV} set: {bool(cfg.api_key)}")
    dirty = bool(git(cfg, "status", "--porcelain"))
    print(f"  repo commit: {git(cfg, 'rev-parse', 'HEAD')[:12]}{' (DIRTY working tree)' if dirty else ''}")
    if problems or not json_ok:
        print("fix the items above first (run demo/seed.py; apply the cli.py --json-output change)", file=sys.stderr)
        return 1
    if args.check:
        print("check passed; no model calls were made")
        return 0
    if not cfg.api_key:
        print(f"{KEY_ENV} is not set in this shell; refusing to record", file=sys.stderr)
        return 1
    if dirty and not args.allow_dirty:
        print("working tree has uncommitted changes, so the replay's commit sha would be misleading; commit or pass --allow-dirty", file=sys.stderr)
        return 1

    commit = git(cfg, "rev-parse", "HEAD")
    cfg.replays_dir.mkdir(parents=True, exist_ok=True)
    calls_upper_bound, failed = 0, []
    for cid in wanted:
        if calls_upper_bound >= args.budget:
            print(f"budget reached ({calls_upper_bound} >= {args.budget} calls, upper bound); not starting {cid}")
            failed.append(cid)
            continue
        case = rt.cases[cid]
        print(f"recording {cid} ...", flush=True)
        status, result, error = rt.execute_case(case, f"record-{cid}")
        if status != "done" or not result or "records" not in result:
            print(f"  {cid}: {status}: {error or 'no structured result'}", file=sys.stderr)
            failed.append(cid)
            continue
        calls_upper_bound += 2 * result["counts"]["tests_generated"]
        replay = {
            "case_id": cid, "label": case.label, "kind": case.kind,
            "recorded_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "commit_sha": commit, "provenance": "real_run",
            "model_calls_upper_bound": 2 * result["counts"]["tests_generated"],
            "result": result,
        }
        (cfg.replays_dir / f"{cid}.json").write_text(json.dumps(replay, indent=2))
        c = result["counts"]
        print(f"  saved: {c['gaps_found']} gaps, {c['verified']} verified, {c['tests_generated']} tests generated")
    print(f"model calls used: at most {calls_upper_bound} of {args.budget} (upper bound)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
