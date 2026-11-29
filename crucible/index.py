"""Repository intelligence: a compact, AST-derived map of the public surface.

The map grounds the ideation prompt in real symbols (so proposed features
extend the code that exists instead of hallucinating APIs) and is reused by
novelty and diversity checks.
"""

from __future__ import annotations

import ast
from pathlib import Path

from .util import write_json


def _sig(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    a = fn.args
    parts = [x.arg for x in a.posonlyargs + a.args]
    if a.vararg:
        parts.append("*" + a.vararg.arg)
    parts += [x.arg for x in a.kwonlyargs]
    if a.kwarg:
        parts.append("**" + a.kwarg.arg)
    return f"{fn.name}({', '.join(parts)})"


def _doc1(node: ast.AST) -> str:
    doc = ast.get_docstring(node) or ""
    return doc.strip().splitlines()[0][:110] if doc.strip() else ""


def build_index(root: Path, source_dirs: list[str], test_dir: str) -> dict:
    modules = []
    for sd in source_dirs:
        for path in sorted((root / sd).rglob("*.py")):
            rel = str(path.relative_to(root))
            tree = ast.parse(path.read_text(encoding="utf-8"))
            classes, functions = [], []
            for node in tree.body:
                if isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                    methods = [
                        _sig(m) for m in node.body
                        if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and (not m.name.startswith("_") or m.name == "__init__")
                    ]
                    classes.append({"name": node.name, "doc": _doc1(node), "methods": methods,
                                    "bases": [ast.unparse(b) for b in node.bases]})
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
                    functions.append({"sig": _sig(node), "doc": _doc1(node)})
            modules.append({"path": rel, "lines": len(path.read_text().splitlines()),
                            "classes": classes, "functions": functions})
    tests = sorted(str(p.relative_to(root)) for p in (root / test_dir).rglob("test_*.py"))
    exports = []
    init = root / source_dirs[0] / "__init__.py"
    if init.exists():
        for node in ast.parse(init.read_text()).body:
            if isinstance(node, ast.ImportFrom):
                exports += [a.asname or a.name for a in node.names]
    return {"modules": modules, "test_files": tests, "exports": sorted(set(exports))}


def render_for_prompt(index: dict, max_chars: int = 14000) -> str:
    out = ["# Public API map", "Top-level exports: " + ", ".join(index["exports"])]
    for m in index["modules"]:
        out.append(f"\n## {m['path']} ({m['lines']} lines)")
        for c in m["classes"]:
            meth = ", ".join(c["methods"][:14])
            out.append(f"- class {c['name']}({', '.join(c['bases'])}): {c['doc']}\n    methods: {meth}")
        for f in m["functions"]:
            out.append(f"- def {f['sig']}: {f['doc']}")
    out.append("\n# Existing test modules\n" + ", ".join(index["test_files"]))
    text = "\n".join(out)
    return text if len(text) <= max_chars else text[:max_chars] + "\n...[truncated]"


def save_index(index: dict, path: Path) -> None:
    write_json(path, index)
