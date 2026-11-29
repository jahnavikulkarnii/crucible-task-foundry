"""Evidence report: one Markdown page + metrics.json from all stage outputs."""

from __future__ import annotations

import json
from pathlib import Path

from .util import write_json


def _load(path: Path):
    return json.loads(path.read_text()) if path.exists() else None


def build_report(out: Path) -> Path:
    ev = out / "validation"
    rep = _load(ev / "pipeline_report.json") or {}
    matrix = _load(ev / "harbor" / "matrix.json")
    ideation = _load(ev / "ideation.json") or {}
    base = _load(ev / "baseline_outcomes.json") or {}

    lines = ["# Crucible validation report", "",
             f"Repository **{rep.get('repo')}** at `{rep.get('ref')}`, commit "
             f"`{rep.get('base_commit')}`. Crucible {rep.get('crucible')}, model mode "
             f"`{rep.get('llm_mode')}` ({rep.get('model')}).", "",
             f"Baseline suite at base commit: `{base.get('summary')}`", ""]

    lines += ["## 1. Ideation, novelty and diversity", "",
              f"{len(ideation.get('candidates', []))} candidates proposed, "
              f"{len(ideation.get('rejected', []))} rejected by the novelty gate, "
              f"{len(ideation.get('selected', []))} selected for maximal diversity.", "",
              "| candidate | axis | novelty verdict |", "|---|---|---|"]
    for c in ideation.get("candidates", []):
        verdict = next((r["novelty"] for r in ideation.get("rejected", []) if r["slug"] == c["slug"]),
                       "novel" + (" - **selected**" if any(s["slug"] == c["slug"]
                                                         for s in ideation.get("selected", [])) else " - not selected (diversity)"))
        lines.append(f"| `{c['slug']}` | {c.get('axis')} | {verdict} |")
    sim = rep.get("similarity_matrix") or {}
    if sim:
        names = list(sim)
        lines += ["", "Pairwise similarity of selected tasks (Jaccard over behaviour keywords, "
                  "identifiers and touched modules; lower = more distinct):", "",
                  "| | " + " | ".join(n.split("-", 1)[-1] for n in names) + " |",
                  "|---" * (len(names) + 1) + "|"]
        for a in names:
            lines.append(f"| {a.split('-', 1)[-1]} | " + " | ".join(
                "-" if a == b else f"{sim[a][b]:.2f}" for b in names) + " |")

    lines += ["", "## 2. Per-task quality gates (local sandbox)", "",
              "| task | f2p | p2p | guards | regressions | flaky | mutation score | gates |",
              "|---|---|---|---|---|---|---|---|"]
    for t in rep.get("tasks", []):
        c, m, g = t["classification"], t.get("mutation") or {}, t["gates"]
        passed = sum(v["pass"] for v in g["gates"].values())
        lines.append(f"| `{t['slug']}` | {c['f2p']} | {c['p2p']} | {c['p2p_feature_guards']} | "
                     f"{c['regressions']} | {c['flaky']} | "
                     f"{m.get('killed', '-')}/{m.get('total', '-')} = {m.get('score', '-')} | "
                     f"{passed}/{len(g['gates'])} |")

    if matrix:
        lines += ["", "## 3. Harbor validation matrix (Docker, Harbor CLI 0.25)", "",
                  "Required by the brief: `nop` -> 0.0 and `oracle` -> 1.0. Crucible adds `tamper` and "
                  "`regress` (reward-hacking red team, expected 0.0) and `partial` (one patched function "
                  "broken, expected exactly the measured share of passing feature tests).", "",
                  "| task | nop (exp 0.0) | oracle (exp 1.0) | tamper (exp 0.0) | regress (exp 0.0) | partial (exp share) |",
                  "|---|---|---|---|---|---|"]
        by_task: dict[str, dict] = {}
        for cell in matrix["cells"]:
            by_task.setdefault(cell["task"], {})[cell["agent"]] = cell
        for task, cells in by_task.items():
            row = []
            for kind in ("nop", "oracle", "tamper", "regress", "partial"):
                cell = cells.get(kind)
                if not cell:
                    row.append("-")
                elif kind == "partial":
                    row.append(f"{cell['reward']} (exp {cell['expected']}) "
                               f"{'PASS' if cell['ok'] else 'FAIL'}")
                else:
                    row.append(f"{cell['reward']} {'PASS' if cell['ok'] else 'FAIL'}")
            lines.append(f"| `{task}` | " + " | ".join(row) + " |")
        lines += ["", f"**{matrix['n_ok']}/{matrix['n']} cells match the expected reward.**"]

    probes = [(t["slug"], t.get("partial_credit_probe")) for t in rep.get("tasks", [])]
    if any(p for _, p in probes):
        lines += ["", "## 4. Partial-credit probes", "",
                  "| task | broken function | feature tests still passing | expected reward |",
                  "|---|---|---|---|"]
        for slug, p in probes:
            if p:
                lines.append(f"| `{slug}` | `{p['file']}:{p['line']}` `{p['function']}()` | "
                             f"{p['f2p_passed']}/{p['f2p_total']} | {p['expected_reward']} |")
            else:
                lines.append(f"| `{slug}` | none found | - | - |")

    lines += ["", "## 5. Surviving mutants (honest failure cases)", ""]
    for t in rep.get("tasks", []):
        surv = (t.get("mutation") or {}).get("survivors", [])
        lines.append(f"- `{t['slug']}`: {len(surv)} survivor(s)" + (": " + ", ".join(
            f"{s['file'].split('/')[-1]}:{s['line']} {s['operator']}" for s in surv[:8]) if surv else ""))

    path = ev / "REPORT.md"
    path.write_text("\n".join(lines) + "\n")
    write_json(ev / "metrics.json", {
        "tasks_accepted": rep.get("accepted"),
        "total_fail_to_pass": sum(t["classification"]["f2p"] for t in rep.get("tasks", [])),
        "mean_mutation_score": round(sum((t.get("mutation") or {}).get("score", 0)
                                         for t in rep.get("tasks", [])) / max(1, len(rep.get("tasks", []))), 4),
        "harbor_cells_ok": (matrix or {}).get("n_ok"), "harbor_cells": (matrix or {}).get("n"),
        "pipeline_seconds": rep.get("seconds")})
    return path
