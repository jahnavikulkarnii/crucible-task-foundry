"""Partial-credit probe: proves the fractional branch of the reward rule.

The brief: "otherwise, reward reflects the share of passing feature tests".
nop (0.0) and oracle (1.0) only exercise the two extremes. This stage finds,
automatically, one function introduced or changed by the reference patch
whose breakage makes *some but not all* fail_to_pass tests fail. The Harbor
matrix then runs a `partial` agent (reference patch + that one function
broken) and checks the verifier returns exactly passed/total.
"""

from __future__ import annotations

import ast
from pathlib import Path

from .mutate import added_lines
from .sandbox import Sandbox
from .util import StageLog

BREAK_LINE = "raise RuntimeError('crucible partial-credit probe')"


def break_function_source(src: str, def_line: int) -> str:
    """Insert a raise as the first statement of the function defined at def_line."""
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.lineno == def_line:
            first = node.body[0]
            # keep a docstring in place, insert after it
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str) and len(node.body) > 1):
                first = node.body[1]
            lines = src.splitlines(True)
            indent = " " * first.col_offset
            lines.insert(first.lineno - 1, f"{indent}{BREAK_LINE}\n")
            return "".join(lines)
    raise ValueError(f"no function defined at line {def_line}")


def candidate_functions(tree_root: Path, patch: str) -> list[tuple[str, int, str]]:
    out = []
    for rel, lines in sorted(added_lines(patch).items()):
        if not rel.endswith(".py"):
            continue
        tree = ast.parse((tree_root / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                span = set(range(node.lineno, (node.end_lineno or node.lineno) + 1))
                if span & lines:
                    out.append((rel, node.lineno, node.name))
    return out


def find_partial_target(sandbox: Sandbox, tree: Path, patch: str, feature_rel: str,
                        f2p: list[str], p2p: list[str], test_dir: str, log: StageLog,
                        max_tries: int = 25) -> dict | None:
    """Pick the candidate whose breakage keeps every pass_to_pass test green and
    passes a fraction of fail_to_pass closest to one half."""
    best = None
    for rel, line, name in candidate_functions(tree, patch)[:max_tries]:
        path = tree / rel
        original = path.read_text(encoding="utf-8")
        try:
            path.write_text(break_function_source(original, line), encoding="utf-8")
            outs = sandbox.pytest(tree, [test_dir], timeout=900)["outcomes"]
        finally:
            path.write_text(original, encoding="utf-8")
        passed = sum(1 for t in f2p if outs.get(t) == "passed")
        regressions = sum(1 for t in p2p if outs.get(t) != "passed")
        if regressions == 0 and 0 < passed < len(f2p):
            frac = round(passed / len(f2p), 6)
            cand = {"file": rel, "line": line, "function": name, "f2p_passed": passed,
                    "f2p_total": len(f2p), "expected_reward": frac}
            if best is None or abs(frac - 0.5) < abs(best["expected_reward"] - 0.5):
                best = cand
    if best:
        log.event("partial", f"{best['function']} -> expected reward {best['expected_reward']}",
                  passed=best["f2p_passed"], total=best["f2p_total"])
    else:
        log.event("partial", "no partial-credit target found")
    return best
