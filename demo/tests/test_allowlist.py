import json
from pathlib import Path

import pytest

from demo.core import MAX_CASES, AllowlistError, load_allowlist
from demo.seed import BUILDERS, billing_toy, seeded

REAL = Path(__file__).resolve().parents[1] / "allowlist.json"


def entry(**over):
    base = {"id": "c1", "label": "A case", "kind": "seeded",
            "cli_args": ["--repo-url", "{seed_dir}/c1/repo", "--ref", "abc1234", "--diff-file", "{seed_dir}/c1/pr.diff",
                         "--changed-files", "a.py"]}
    base.update(over)
    return base


def write(tmp_path, cases):
    p = tmp_path / "al.json"
    p.write_text(json.dumps({"cases": cases}))
    return p


def args_with(**swap):
    a = dict(zip(entry()["cli_args"][0::2], entry()["cli_args"][1::2]))
    a.update(swap)
    return [x for kv in a.items() for x in kv]


def test_real_allowlist_is_valid_and_within_the_cap():
    cases = load_allowlist(REAL)
    assert 1 <= len(cases) <= MAX_CASES
    assert len({c.id for c in cases.values()}) == len(cases)


def test_real_allowlist_pins_the_commit_the_seed_script_builds(tmp_path):
    ref = billing_toy(tmp_path)["ref"]
    args = load_allowlist(REAL)["billing-toy"].cli_args
    assert args[args.index("--ref") + 1] == ref


@pytest.mark.parametrize("name", ["inventory", "textkit"])
def test_real_allowlist_pins_the_seeded_eval_repos(tmp_path, name):
    """Offline: the two seeded cases. (The boltons and sqlparse cases need GitHub to build, so their
    pins are checked by running demo/seed.py, not here.)"""
    info = seeded(tmp_path, name)
    args = load_allowlist(REAL)[info["id"]].cli_args
    assert args[args.index("--ref") + 1] == info["ref"]


def test_every_real_case_has_a_seed_builder():
    assert set(load_allowlist(REAL)) == set(BUILDERS)


def test_more_than_six_cases_is_rejected(tmp_path):
    cases = [entry(id=f"c{i}") for i in range(MAX_CASES + 1)]
    with pytest.raises(AllowlistError, match="1 to 6"):
        load_allowlist(write(tmp_path, cases))


@pytest.mark.parametrize("bad", [
    entry(kind="mystery"),
    entry(id="Bad Id"),
    entry(id="../etc"),
    entry(label=""),
    entry(extra="x"),
    entry(cli_args=["--repo-url", "{seed_dir}/x"]),                                     # missing required flags
    entry(cli_args=args_with(**{"--repo-url": "https://example.com/r.git"})),            # sandbox has no network
    entry(cli_args=args_with(**{"--repo-url": "git@github.com:o/r.git"})),
    entry(cli_args=args_with(**{"--ref": "main; rm -rf /"})),                             # shell metacharacters
    entry(cli_args=args_with(**{"--ref": "-x"})),
    entry(cli_args=args_with(**{"--changed-files": "a.py b.py"})),
    entry(cli_args=args_with(**{"--diff-file": "$(whoami)"})),
    entry(cli_args=args_with(**{"--diff-file": "{nope}/x"})),                             # unknown placeholder
    entry(cli_args=args_with(**{"--max-attempts": "99"})),
    entry(cli_args=args_with(**{"--repo-path": "../up"})),
    entry(cli_args=entry()["cli_args"] + ["--sandbox", "local"]),                         # server decides the sandbox
    entry(cli_args=entry()["cli_args"] + ["--sandbox", "bwrap"]),
    entry(cli_args=entry()["cli_args"] + ["--output", "/tmp/x"]),
    entry(cli_args=entry()["cli_args"] + ["--sandbox-cwd", "/"]),
    entry(cli_args=entry()["cli_args"] + ["--json-output", "/tmp/x"]),
    entry(cli_args=entry()["cli_args"] + ["--evil", "1"]),
    entry(cli_args=entry()["cli_args"] + ["--sandbox-timeout", "30"]),                   # not a cli.py flag
    entry(cli_args=entry()["cli_args"] + ["--generator", "stub"]),                        # server never picks the generator
    entry(cli_args=entry()["cli_args"] + ["--ref", "abc1234"]),                           # duplicate flag
    entry(cli_args=entry()["cli_args"] + ["--max-attempts"]),                             # odd length
])
def test_bad_entries_are_rejected(tmp_path, bad):
    with pytest.raises(AllowlistError):
        load_allowlist(write(tmp_path, [bad]))


def test_duplicate_ids_are_rejected(tmp_path):
    with pytest.raises(AllowlistError, match="duplicate"):
        load_allowlist(write(tmp_path, [entry(), entry()]))


def test_empty_and_malformed_files_are_rejected(tmp_path):
    with pytest.raises(AllowlistError):
        load_allowlist(write(tmp_path, []))
    p = tmp_path / "x.json"
    p.write_text("not json")
    with pytest.raises(AllowlistError):
        load_allowlist(p)
