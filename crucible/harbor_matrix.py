"""Stage 7: the Harbor validation matrix, run through the real Harbor CLI.

Required by the brief:            expected reward
  nop     (repository unchanged)      0.0
  oracle  (reference patch)           1.0
Crucible red-team extension:
  tamper  (rig pytest, delete tests)  0.0
  regress (patch + break old code)    0.0
  partial (patch + break one new fn)  exactly passed/total (from crucible.partial)
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from .util import StageLog, run, write_json

EXPECTED = {"nop": 0.0, "oracle": 1.0, "tamper": 0.0, "regress": 0.0}


def _partial_target(task_dir: Path, evidence: Path) -> dict | None:
    slug = task_dir.name.split("-", 1)[1]
    p = evidence / "tasks" / slug / "partial.json"
    return json.loads(p.read_text()) if p.exists() else None


def _agent_args(kind: str, task_dir: Path, evidence: Path) -> list[str]:
    if kind in ("nop", "oracle"):
        return ["-a", kind]
    args = ["-a", "crucible.agents:SaboteurAgent", "--ak", f"strategy={kind}"]
    if kind in ("regress", "partial"):
        patch = next((task_dir / "solution").glob("*.patch"))
        args += ["--ak", f"patch_file={patch.resolve()}"]
    if kind == "partial":
        t = _partial_target(task_dir, evidence)
        args += ["--ak", f"break_at={t['file']}:{t['line']}"]
    return args


def _trial_result(job_dir: Path) -> dict:
    for res in sorted(job_dir.glob("*/result.json")):
        data = json.loads(res.read_text())
        if "verifier_result" in data:
            return data
    return {}


def run_cell(task_dir: Path, kind: str, out_root: Path, log: StageLog,
             timeout: int = 3600) -> dict | None:
    evidence = out_root.parent
    expected = EXPECTED.get(kind)
    if kind == "partial":
        t = _partial_target(task_dir, evidence)
        if not t:
            log.event("harbor", f"{task_dir.name} partial skipped (no probe target)")
            return None
        expected = t["expected_reward"]
    out = out_root / task_dir.name / kind
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    cmd = ["harbor", "run", "-p", str(task_dir), *_agent_args(kind, task_dir, evidence),
           "-k", "1", "-o", str(out), "--no-delete", "-y"]
    t0 = time.time()
    proc = run(cmd, timeout=timeout)
    elapsed = round(time.time() - t0, 1)
    (out / "harbor_stdout.log").write_text(proc.stdout + "\n" + proc.stderr)
    job_dirs = [p for p in out.iterdir() if p.is_dir()]
    trial = _trial_result(job_dirs[0]) if job_dirs else {}
    vr = trial.get("verifier_result") or {}
    reward = (vr.get("rewards") or {}).get("reward")
    grading = None
    for g in out.rglob("verifier/grading.json"):
        grading = json.loads(g.read_text())
        break
    cell = {"task": task_dir.name, "agent": kind, "expected": expected, "reward": reward,
            "ok": reward is not None and abs(reward - expected) < 1e-6,
            "seconds": elapsed, "exception": (trial.get("exception_info") or {}).get("exception_type"),
            "grading": grading, "command": " ".join(cmd)}
    log.event("harbor", f"{task_dir.name} {kind}", reward=reward, expected=expected,
              ok=cell["ok"], seconds=elapsed)
    return cell


def run_matrix(tasks_root: Path, out_root: Path, log: StageLog,
               kinds: tuple[str, ...] = ("nop", "oracle", "tamper", "regress", "partial")) -> dict:
    cells = []
    for task_dir in sorted(p for p in tasks_root.iterdir() if (p / "task.toml").exists()):
        for kind in kinds:
            cell = run_cell(task_dir, kind, out_root, log)
            if cell is not None:
                cells.append(cell)
    summary = {"cells": cells, "all_ok": all(c["ok"] for c in cells),
               "n_ok": sum(c["ok"] for c in cells), "n": len(cells)}
    write_json(out_root / "matrix.json", summary)
    return summary
