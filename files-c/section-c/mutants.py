"""
Mutation operators and the per-test mutation score.

sites() and mutate() are the operators eval/mutation_check.py measured run C with (moved here
unchanged so the pipeline and the eval use one implementation): == <-> !=, < <-> <=,
> <-> >=, + <-> -, True <-> False, a returned value -> None and -> 0, `if c` -> `if not c`.

mutation_score() runs one verified test against at most N mutants of its gap's lines, inside
the same sandbox, and restores the module afterwards. Killed = the test fails or errors on the
mutant. A mutant that hits its timeout is counted as timed_out and left out of total: it changed
the behaviour (often an endless loop), but that says nothing about the test's assertions.
Survivors include equivalent mutants, so the score is a lower bound.

score_records() scores every verified record within one time budget per job; records it cannot
finish get mutation None and mutation_skipped "budget".
"""

from __future__ import annotations

import ast
import copy
import shlex
import time
from typing import Callable, Optional

from sandbox_client import TIMEOUT_RETURNCODE, SandboxClient
from verifier import PYTHON

TEST_FILE = "_mutation_test.py"
MUTANT_TIMEOUT = 20            # seconds per sandbox run (baseline and each mutant); tests are already verified
MUTATION_BUDGET_SECONDS = 180  # per job, all verified tests together


class BudgetSpent(Exception):
    """The job's mutation budget ran out before this test's score was complete."""
FLIP = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt}
BINFLIP = {ast.Add: ast.Sub, ast.Sub: ast.Add}


def sites(tree: ast.AST, lines: set[int]) -> list[tuple[int, str]]:
    """(node index in ast.walk order, operator) for every mutation on the gap lines."""
    out = []
    for i, n in enumerate(ast.walk(tree)):
        if getattr(n, "lineno", None) not in lines:
            continue
        if isinstance(n, ast.Compare):
            out += [(i, f"cmp{k}") for k, op in enumerate(n.ops) if type(op) in FLIP]
        elif isinstance(n, ast.BinOp) and type(n.op) in BINFLIP:
            out.append((i, "binop"))
        elif isinstance(n, ast.Constant) and isinstance(n.value, bool):
            out.append((i, "bool"))
        elif isinstance(n, ast.Return) and n.value is not None:
            out += [(i, "return-None"), (i, "return-0")]
        elif isinstance(n, ast.If):
            out.append((i, "negate-if"))
    return out


def mutate(tree: ast.AST, index: int, kind: str) -> tuple[str, str]:
    """(mutated source, description) with exactly one change at node `index`."""
    t = copy.deepcopy(tree)
    n = list(ast.walk(t))[index]
    before = ast.unparse(n).splitlines()[0]
    if kind.startswith("cmp"):
        k = int(kind[3:])
        n.ops[k] = FLIP[type(n.ops[k])]()
    elif kind == "binop":
        n.op = BINFLIP[type(n.op)]()
    elif kind == "bool":
        n.value = not n.value
    elif kind == "return-None":
        n.value = ast.Constant(None)
    elif kind == "return-0":
        n.value = ast.Constant(0)
    elif kind == "negate-if":
        n.test = ast.UnaryOp(ast.Not(), n.test)
    after = ast.unparse(n).splitlines()[0]
    return ast.unparse(ast.fix_missing_locations(t)) + "\n", f"line {n.lineno}: `{before}` -> `{after}`"


def mutation_score(sandbox: SandboxClient, repo_path: str, file: str, start_line: int, end_line: int,
                   test_code: str, max_mutants: int, mutant_timeout: int = MUTANT_TIMEOUT,
                   deadline: Optional[float] = None,
                   clock: Callable[[], float] = time.monotonic) -> Optional[dict]:
    """{"killed": k, "total": n, "timed_out": t} for the first `max_mutants` mutation sites on
    lines start_line..end_line of `file` (ast.walk order), or None if the test does not pass on
    the unmutated code within `mutant_timeout`. No run goes past `deadline` (a `clock()` value):
    BudgetSpent instead. The module and the test file are restored/removed in every case."""
    repo = shlex.quote(repo_path)
    run_cmd = (f"cd {repo} && find . -name __pycache__ -prune -exec rm -rf {{}} + ; "
               f"PYTHONDONTWRITEBYTECODE=1 {PYTHON} -m pytest -q -x -p no:cacheprovider {TEST_FILE}")

    def run():
        timeout = mutant_timeout
        if deadline is not None:
            left = int(deadline - clock())
            if left <= 0:
                raise BudgetSpent
            timeout = min(timeout, left)
        r = sandbox.run(run_cmd, timeout=timeout)
        if timeout < mutant_timeout and r.returncode == TIMEOUT_RETURNCODE:
            raise BudgetSpent  # cut short by the budget, not a mutant's own timeout
        return r

    module = f"{repo_path}/{file}"
    original = sandbox.read_file(module)
    tree = ast.parse(original)
    sandbox.write_file(f"{repo_path}/{TEST_FILE}", test_code)
    try:
        if not run().ok:
            return None
        killed = total = timed_out = 0
        for index, kind in sites(tree, set(range(start_line, end_line + 1)))[:max_mutants]:
            src, _ = mutate(tree, index, kind)
            sandbox.write_file(module, src)
            r = run()
            if r.returncode == TIMEOUT_RETURNCODE:
                timed_out += 1
            else:
                total += 1
                killed += not r.ok
        return {"killed": killed, "total": total, "timed_out": timed_out}
    finally:
        sandbox.write_file(module, original)
        sandbox.run(f"cd {repo} && rm -f {TEST_FILE}")


def score_records(records: list, sandbox: SandboxClient, repo_path: str, mutants_per_gap: int,
                  mutant_timeout: int = MUTANT_TIMEOUT, budget_seconds: float = MUTATION_BUDGET_SECONDS,
                  clock: Callable[[], float] = time.monotonic) -> None:
    """Set record.mutation for each verified record, all within `budget_seconds`. A record the
    budget cannot finish gets mutation None and mutation_skipped "budget" (a partial score would
    look like a full one). Adds the time spent to record.seconds."""
    deadline = clock() + budget_seconds
    for record in records:
        if record.final_status != "verified_pass":
            continue
        start = clock()
        g = record.gap
        try:
            record.mutation = mutation_score(sandbox, repo_path, g.file, g.start_line, g.end_line,
                                             record.best_candidate.code, mutants_per_gap,
                                             mutant_timeout=mutant_timeout, deadline=deadline, clock=clock)
        except BudgetSpent:
            record.mutation, record.mutation_skipped = None, "budget"
        record.seconds += clock() - start
