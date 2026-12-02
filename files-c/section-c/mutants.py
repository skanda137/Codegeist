"""
Mutation operators and the per-test mutation score.

sites() and mutate() are the operators eval/mutation_check.py measured run C with (moved here
unchanged so the pipeline and the eval use one implementation): == <-> !=, < <-> <=,
> <-> >=, + <-> -, True <-> False, a returned value -> None and -> 0, `if c` -> `if not c`.

mutation_score() runs one verified test against at most N mutants of its gap's lines, inside
the same sandbox, and restores the module afterwards. Killed = the test fails, errors or times
out on the mutant. Survivors include equivalent mutants, so the score is a lower bound.
"""

from __future__ import annotations

import ast
import copy
import shlex
from typing import Optional

from sandbox_client import SandboxClient
from verifier import CANDIDATE_TIMEOUT, PYTHON

TEST_FILE = "_mutation_test.py"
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
                   test_code: str, max_mutants: int) -> Optional[dict]:
    """{"killed": k, "total": n} for the first `max_mutants` mutation sites on lines
    start_line..end_line of `file` (ast.walk order), or None if the test does not pass on the
    unmutated code. The module and the test file are restored/removed in every case."""
    repo = shlex.quote(repo_path)
    run_cmd = (f"cd {repo} && find . -name __pycache__ -prune -exec rm -rf {{}} + ; "
               f"PYTHONDONTWRITEBYTECODE=1 {PYTHON} -m pytest -q -x -p no:cacheprovider {TEST_FILE}")
    module = f"{repo_path}/{file}"
    original = sandbox.read_file(module)
    tree = ast.parse(original)
    sandbox.write_file(f"{repo_path}/{TEST_FILE}", test_code)
    try:
        if not sandbox.run(run_cmd, timeout=CANDIDATE_TIMEOUT).ok:
            return None
        killed = total = 0
        for index, kind in sites(tree, set(range(start_line, end_line + 1)))[:max_mutants]:
            src, _ = mutate(tree, index, kind)
            sandbox.write_file(module, src)
            total += 1
            if not sandbox.run(run_cmd, timeout=CANDIDATE_TIMEOUT).ok:
                killed += 1
        return {"killed": killed, "total": total}
    finally:
        sandbox.write_file(module, original)
        sandbox.run(f"cd {repo} && rm -f {TEST_FILE}")
