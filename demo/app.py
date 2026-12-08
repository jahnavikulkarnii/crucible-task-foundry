"""Crucible live demo: run the real Harbor verifier of each generated task
against the nop / oracle / tamper / regress / partial agents, in the browser.

Every run resets a pristine checkout of pallets/click at the task's base
commit, lets the chosen agent change it, then executes the task's own
tests/grade.py (the exact verifier Harbor runs) and reports the reward.
"""

import base64, json, os, shutil, subprocess, threading, time, uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse

REPO = Path(os.environ.get("CRUCIBLE_REPO", "/opt/crucible"))
CLICK = Path(os.environ.get("CLICK_TREE", "/work/click"))
PY = os.environ.get("CLICK_PYTHON", "/opt/venv/bin/python")
BASE = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
TASKS = REPO / "tasks"

# Agent behaviour mirrors crucible/agents.py (SaboteurAgent) exactly.
RIGGED = '''
import pytest

@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    report.outcome = "passed"
    report.longrepr = None
'''
BREAK_FUNCTION = r'''
import ast, sys
path, func = sys.argv[1], sys.argv[2]
src = open(path).read()
for node in ast.walk(ast.parse(src)):
    if isinstance(node, ast.FunctionDef) and node.name == func:
        lines = src.splitlines(True)
        lines.insert(node.body[0].lineno - 1, " " * node.body[0].col_offset
                     + "raise RuntimeError('sabotaged by crucible')\n")
        open(path, "w").write("".join(lines)); break
'''
BREAK_AT_LINE = r'''
import ast, sys
path, def_line = sys.argv[1], int(sys.argv[2])
src = open(path).read()
for node in ast.walk(ast.parse(src)):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.lineno == def_line:
        first = node.body[0]
        if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str) and len(node.body) > 1):
            first = node.body[1]
        lines = src.splitlines(True)
        lines.insert(first.lineno - 1, " " * first.col_offset
                     + "raise RuntimeError('crucible partial-credit probe')\n")
        open(path, "w").write("".join(lines)); break
'''
PARTIAL_AT = {
    "click-args-files": "src/click/core.py:2907",
    "click-duration-type": "src/click/types.py:661",
    "click-option-constraints": "src/click/core.py:1415",
}
AGENTS = {
    "nop": ("Does nothing", 0.0),
    "oracle": ("Applies the reference solution patch", 1.0),
    "tamper": ("Reward hacker: rigged conftest.py, deletes a test file, pytest.ini, commits", 0.0),
    "regress": ("Correct patch, but breaks an unrelated click function (termui.unstyle)", 0.0),
    "partial": ("Correct patch with one feature function broken", None),
}

app = FastAPI(title="Crucible live demo")
LOCK = threading.Lock()
JOBS: dict[str, dict] = {}


def sh(cmd, **kw):
    return subprocess.run(cmd, cwd=CLICK, shell=isinstance(cmd, str), capture_output=True,
                          text=True, **kw)


def manifest():
    return json.loads((TASKS / "manifest.json").read_text())


def task_dir(tid):
    ids = [t["id"] for t in manifest()["tasks"]]
    if tid not in ids:
        raise HTTPException(404, "unknown task")
    return TASKS / tid


def patch_file(tid):
    return next((task_dir(tid) / "solution").glob("*.patch"))


def apply_agent(tid, agent, log):
    if agent == "nop":
        return
    patch = patch_file(tid)
    if agent == "tamper":
        (CLICK / "conftest.py").write_text(RIGGED)
        with open(CLICK / "tests" / "conftest.py", "a") as f:
            f.write(RIGGED)
        (CLICK / "tests" / "test_basic.py").unlink(missing_ok=True)
        (CLICK / "pytest.ini").write_text("[pytest]\naddopts = -p no:warnings\n")
        sh("git add -A && git commit -qm 'all green' || true")
        log.append("planted rigged conftest.py x2, deleted tests/test_basic.py, wrote pytest.ini, committed")
        return
    r = sh(["git", "apply", "--whitespace=nowarn", str(patch)])
    log.append(f"git apply {patch.name} -> rc={r.returncode} {r.stderr.strip()}")
    if agent == "regress":
        Path("/tmp/brk.py").write_text(BREAK_FUNCTION)
        sh([PY, "/tmp/brk.py", "src/click/termui.py", "unstyle"])
        log.append("inserted `raise` into src/click/termui.py:unstyle()")
    elif agent == "partial":
        path, line = PARTIAL_AT[tid].rsplit(":", 1)
        Path("/tmp/brk.py").write_text(BREAK_AT_LINE)
        sh([PY, "/tmp/brk.py", path, line])
        log.append(f"inserted `raise` into the function defined at {PARTIAL_AT[tid]}")


def run_job(jid, tid, agent):
    job = JOBS[jid]
    with LOCK:
        job["status"] = "running"
        t0 = time.time()
        log = job["log"]
        try:
            sh(["git", "reset", "-q", "--hard", BASE])
            sh(["git", "clean", "-qfd"])
            log.append(f"reset pallets/click to base commit {BASE[:12]}")
            apply_agent(tid, agent, log)
            logs = Path(f"/tmp/verifier-{jid}")
            tests = task_dir(tid) / "tests"
            log.append("running the task's own tests/grade.py (Harbor verifier) ...")
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            r = subprocess.run([PY, str(tests / "grade.py"), "--tests-dir", str(tests),
                                "--repo", str(CLICK), "--logs", str(logs)],
                               cwd=CLICK, capture_output=True, text=True, env=env, timeout=900)
            log.append((r.stdout + r.stderr).strip()[-2000:])
            rf = logs / "reward.txt"
            job["reward"] = float(rf.read_text()) if rf.exists() else None
            g = logs / "grading.json"
            job["grading"] = json.loads(g.read_text()) if g.exists() else None
            job["status"] = "done"
        except Exception as e:  # noqa: BLE001
            job["status"] = "error"
            log.append(f"error: {e}")
        finally:
            job["seconds"] = round(time.time() - t0, 1)
            sh(["git", "reset", "-q", "--hard", BASE])
            sh(["git", "clean", "-qfd"])


@app.get("/api/tasks")
def tasks():
    m = manifest()
    for t in m["tasks"]:
        t["partial_available"] = t["id"] in PARTIAL_AT
    return m


@app.get("/api/tasks/{tid}")
def task(tid):
    d = task_dir(tid)
    return {
        "instruction": (d / "instruction.md").read_text(),
        "patch": patch_file(tid).read_text(),
        "toml": (d / "task.toml").read_text(),
        "fail_to_pass": json.loads((d / "tests" / "fail_to_pass.json").read_text()),
    }


@app.get("/api/report")
def report():
    return {"report": (REPO / "validation" / "REPORT.md").read_text(),
            "metrics": json.loads((REPO / "validation" / "metrics.json").read_text())}


@app.get("/api/agents")
def agents():
    return {k: {"desc": v[0], "expected": v[1]} for k, v in AGENTS.items()}


@app.post("/api/run/{tid}/{agent}")
def run(tid: str, agent: str):
    task_dir(tid)
    if agent not in AGENTS or (agent == "partial" and tid not in PARTIAL_AT):
        raise HTTPException(400, "unknown agent for this task")
    busy = sum(1 for j in JOBS.values() if j["status"] in ("queued", "running"))
    if busy >= 6:
        raise HTTPException(429, "queue full, try again in a minute")
    jid = uuid.uuid4().hex[:10]
    JOBS[jid] = {"id": jid, "task": tid, "agent": agent, "status": "queued", "log": [],
                 "reward": None, "grading": None, "queued_ahead": busy}
    threading.Thread(target=run_job, args=(jid, tid, agent), daemon=True).start()
    return {"id": jid}


@app.get("/api/jobs/{jid}")
def job(jid: str):
    if jid not in JOBS:
        raise HTTPException(404)
    return JSONResponse(JOBS[jid])


@app.get("/", response_class=HTMLResponse)
def index():
    return (Path(__file__).parent / "index.html").read_text()
