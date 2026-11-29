"""Stage 4: mutation testing of the reference solution.

Proves the hidden tests *detect deliberately broken implementations*: every
mutant is a small semantic change confined to lines the reference patch
added. A mutant is "killed" when at least one fail_to_pass test fails.

Operators: comparison flip, boolean and/or swap, `not` removal, constant
perturbation (bool flip, int +1, string blanking), return -> None, raise ->
pass, if-condition negation, and statement deletion of calls/assignments.
"""

from __future__ import annotations

import ast
import copy
import random
import re
from dataclasses import dataclass
from pathlib import Path

from .config import Profile
from .sandbox import Sandbox
from .util import StageLog

CMP_SWAP = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt,
            ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.In: ast.NotIn, ast.NotIn: ast.In,
            ast.Is: ast.IsNot, ast.IsNot: ast.Is}


def added_lines(patch: str) -> dict[str, set[int]]:
    """Map file -> set of line numbers (new side) added by a unified diff."""
    result: dict[str, set[int]] = {}
    current, line_no = None, 0
    for line in patch.splitlines():
        if line.startswith("+++ "):
            name = line[4:].strip()
            current = name[2:] if name.startswith("b/") else name
            result.setdefault(current, set())
        elif line.startswith("@@"):
            m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", line)
            line_no = int(m.group(1)) if m else 0
        elif current is not None:
            if line.startswith("+"):
                result[current].add(line_no)
                line_no += 1
            elif line.startswith("-"):
                continue
            else:
                line_no += 1
    return result


@dataclass
class Mutant:
    file: str
    line: int
    op: str
    source: str


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


class _Collector(ast.NodeVisitor):
    """Finds mutation sites on added lines.

    Spec-aware: a string literal is only mutated when (part of) it appears in
    the task specification. Changing text the spec never pins down (e.g. the
    wording of an internal ValueError) is unobservable by any spec-conformant
    test, i.e. an equivalent mutant, and would only add noise to the score.
    """

    def __init__(self, lines: set[int], spec: str = ""):
        self.lines = lines
        self.spec = _norm(spec)
        self.sites: list[tuple[ast.AST, str]] = []

    def _str_in_spec(self, value: str) -> bool:
        frag = _norm(value).strip(" .:,'\"{}")
        return len(frag) >= 4 and frag in self.spec

    def _in(self, node):
        return getattr(node, "lineno", None) in self.lines

    def generic_visit(self, node):
        if self._in(node):
            if isinstance(node, ast.Compare):
                for i, op in enumerate(node.ops):
                    if type(op) in CMP_SWAP:
                        self.sites.append((node, f"cmp:{i}"))
            elif isinstance(node, ast.BoolOp):
                self.sites.append((node, "boolop"))
            elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
                self.sites.append((node, "notdrop"))
            elif isinstance(node, ast.Constant) and not isinstance(node.value, (bytes, type(None))):
                if isinstance(node.value, bool) or isinstance(node.value, (int, float)) \
                        or (isinstance(node.value, str) and 0 < len(node.value) <= 80
                            and self._str_in_spec(node.value)):
                    self.sites.append((node, "const"))
            elif isinstance(node, ast.Return) and node.value is not None and not (
                    isinstance(node.value, ast.Constant) and node.value.value is None):
                self.sites.append((node, "return_none"))
            elif isinstance(node, ast.Raise):
                self.sites.append((node, "raise_pass"))
            elif isinstance(node, (ast.If, ast.While)):
                self.sites.append((node, "negate_cond"))
            elif isinstance(node, (ast.Expr, ast.Assign, ast.AugAssign)) \
                    and not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)):
                self.sites.append((node, "delete_stmt"))
        super().generic_visit(node)


def _mutate_node(node: ast.AST, op: str) -> ast.AST | None:
    if op.startswith("cmp:"):
        i = int(op.split(":")[1])
        node.ops[i] = CMP_SWAP[type(node.ops[i])]()
    elif op == "boolop":
        node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
    elif op == "notdrop":
        return node.operand
    elif op == "const":
        v = node.value
        if isinstance(v, bool):
            node.value = not v
        elif isinstance(v, int):
            node.value = v + 1
        elif isinstance(v, float):
            node.value = v + 1.0
        elif isinstance(v, str):
            node.value = ""
    elif op == "return_none":
        node.value = ast.Constant(None)
    elif op == "raise_pass":
        return ast.Pass()
    elif op == "negate_cond":
        node.test = ast.UnaryOp(op=ast.Not(), operand=node.test)
    elif op == "delete_stmt":
        return ast.Pass()
    return node


class _Replace(ast.NodeTransformer):
    def __init__(self, target_index: int, op: str, order: list[ast.AST]):
        self.target = order[target_index]
        self.op = op

    def visit(self, node):
        if node is self.target:
            return _mutate_node(node, self.op)
        return super().visit(node)


def generate_mutants(tree_root: Path, patch: str, cap: int, spec: str = "",
                     seed: int = 1729) -> list[Mutant]:
    mutants: list[Mutant] = []
    for rel, lines in sorted(added_lines(patch).items()):
        if not rel.endswith(".py") or not lines:
            continue
        src = (tree_root / rel).read_text(encoding="utf-8")
        base_tree = ast.parse(src)
        col = _Collector(lines, spec)
        col.visit(base_tree)
        for idx, (node, op) in enumerate(col.sites):
            t2 = copy.deepcopy(base_tree)
            c2 = _Collector(lines, spec)
            c2.visit(t2)
            node2, _ = c2.sites[idx]
            new = _Replace(0, op, [node2]).visit(t2)
            ast.fix_missing_locations(new)
            try:
                code = ast.unparse(new)
                compile(code, rel, "exec")
            except Exception:
                continue
            mutants.append(Mutant(rel, getattr(node, "lineno", 0), op, code))
    rng = random.Random(seed)
    if len(mutants) > cap:
        mutants = sorted(rng.sample(mutants, cap), key=lambda m: (m.file, m.line, m.op))
    return mutants


def run_mutation(profile: Profile, sandbox: Sandbox, tree: Path, patch: str,
                 feature_rel: str, f2p: list[str], log: StageLog, cap: int,
                 spec: str = "") -> dict:
    """``tree`` must contain the patched sources and the feature test module."""
    mutants = generate_mutants(tree, patch, cap, spec)
    killed, survived = 0, []
    for m in mutants:
        path = tree / m.file
        original = path.read_text(encoding="utf-8")
        path.write_text(m.source, encoding="utf-8")
        try:
            res = sandbox.pytest(tree, [feature_rel, "-x"], timeout=300)
        finally:
            path.write_text(original, encoding="utf-8")
        outs = res["outcomes"]
        dead = res.get("exitstatus") not in (0,) or any(outs.get(t) != "passed" for t in f2p)
        if dead:
            killed += 1
        else:
            line_src = original.splitlines()[m.line - 1].strip() if m.line else ""
            survived.append({"file": m.file, "line": m.line, "operator": m.op,
                             "source": line_src})
    score = round(killed / len(mutants), 4) if mutants else 0.0
    log.event("mutation", f"{killed}/{len(mutants)} killed", score=score)
    return {"total": len(mutants), "killed": killed, "score": score, "survivors": survived}
