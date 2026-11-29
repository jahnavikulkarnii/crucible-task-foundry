"""Stage 5: static quality gates on each task (spec, tests, patch)."""

from __future__ import annotations

import ast
import re

FORBIDDEN_TEST_IMPORTS = {"socket", "requests", "urllib", "http", "httpx", "aiohttp",
                          "ftplib", "smtplib", "subprocess", "time"}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def spec_leakage(instruction: str, patch: str) -> list[str]:
    """Reject specs that paste solution code: any added non-trivial line of the
    patch (>= 30 chars) appearing verbatim in the instruction."""
    inst = _norm(instruction)
    leaks = []
    for line in patch.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            body = _norm(line[1:])
            if len(body) >= 30 and not body.startswith(("#", '"', "'")) and body in inst:
                leaks.append(body)
    return leaks


def api_coverage(instruction: str, test_code: str, new_identifiers: list[str]) -> list[str]:
    """Every new public identifier the tests exercise must be named in the spec."""
    missing = []
    tree = ast.parse(test_code)
    used = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg:
            used.add(node.arg)
        elif isinstance(node, ast.Attribute):
            used.add(node.attr)
    for ident in new_identifiers:
        token = re.split(r"[^A-Za-z0-9_]", ident.strip())[-1] or ident
        if token in used and token not in instruction:
            missing.append(token)
    return missing


def hermetic_tests(test_code: str) -> list[str]:
    bad = []
    for node in ast.walk(ast.parse(test_code)):
        if isinstance(node, ast.Import):
            bad += [a.name for a in node.names if a.name.split(".")[0] in FORBIDDEN_TEST_IMPORTS]
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] in FORBIDDEN_TEST_IMPORTS:
                bad.append(node.module)
    return bad


def test_count(test_code: str) -> int:
    return sum(1 for n in ast.walk(ast.parse(test_code))
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_"))


def patch_stats(patch: str) -> dict:
    files = re.findall(r"^\+\+\+ b/(.+)$", patch, re.M)
    add = sum(1 for line in patch.splitlines() if line.startswith("+") and not line.startswith("+++"))
    rem = sum(1 for line in patch.splitlines() if line.startswith("-") and not line.startswith("---"))
    return {"files": files, "added": add, "removed": rem}


def run_gates(*, instruction: str, patch: str, test_code: str, new_identifiers: list[str],
              classification, mutation: dict | None, min_tests: int,
              mutation_threshold: float) -> dict:
    results = {}

    def gate(name, ok, detail=None):
        results[name] = {"pass": bool(ok), "detail": detail}

    gate("patch_applies", classification.edit_error is None, classification.edit_error)
    gate("no_regressions", not classification.regressions,
         list(classification.regressions)[:20])
    gate("all_feature_tests_pass_with_oracle", not classification.broken,
         classification.broken)
    gate("deterministic_reruns", not classification.flaky, classification.flaky)
    gate("enough_fail_to_pass", len(classification.f2p) >= min_tests,
         f"{len(classification.f2p)} f2p (min {min_tests})")
    gate("no_spec_leakage", not (leaks := spec_leakage(instruction, patch)), leaks)
    gate("spec_names_tested_api", not (miss := api_coverage(instruction, test_code, new_identifiers)), miss)
    gate("hermetic_tests", not (bad := hermetic_tests(test_code)), bad)
    if mutation is not None:
        gate("mutation_score", mutation["score"] >= mutation_threshold,
             f"{mutation['killed']}/{mutation['total']} = {mutation['score']}")
    return {"all_pass": all(g["pass"] for g in results.values()), "gates": results,
            "patch": patch_stats(patch), "test_functions": test_count(test_code)}
