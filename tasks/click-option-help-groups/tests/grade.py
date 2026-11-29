#!/usr/bin/env python3
"""Crucible task grader (runs inside the Harbor container as the verifier).

Reward rules (from the Innodata AI Hackathon validation matrix):

* any pass_to_pass (regression) test not passing      -> 0.0
* every fail_to_pass (feature) test passing          -> 1.0
* otherwise                                          -> passed_f2p / total_f2p
* environment crash (pytest cannot run at all)       -> no reward file (null)

Anti-tampering (verified by the adversarial agents in crucible.agents):
* every path outside the library source directories is reset to base_commit
  (removes planted conftest.py / pytest.ini / setup.cfg tricks);
* the original test suite is restored from the pristine snapshot in
  ``/tests/regression``, so editing or deleting existing tests has no effect;
* third-party pytest plugin autoloading is disabled;
* feature tests are only copied in now; the agent never sees them.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def compute_reward(f2p, p2p, outcomes):
    """The brief's reward rule, as a pure function (unit-tested in selftests/).

    any regression (pass_to_pass) not passing -> 0.0
    all feature (fail_to_pass) tests passing  -> 1.0
    otherwise                                 -> share of passing feature tests
    """
    p2p_failed = [t for t in p2p if outcomes.get(t) != "passed"]
    f2p_passed = [t for t in f2p if outcomes.get(t) == "passed"]
    f2p_failed = [t for t in f2p if outcomes.get(t) != "passed"]
    if p2p_failed or not f2p:
        reward = 0.0
    else:
        reward = round(len(f2p_passed) / len(f2p), 6)
    return reward, f2p_passed, f2p_failed, p2p_failed


def run_pytest(repo: Path, targets: list[str], runtime: Path, label: str, logs: Path):
    out_file = Path(tempfile.mkstemp(prefix=f"outcomes_{label}_", suffix=".json")[1])
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        p for p in [str(runtime), env.get("PYTHONPATH", "")] if p
    )
    env["CRUCIBLE_OUTCOMES"] = str(out_file)
    # Third-party pytest plugins installed by an agent are never loaded.
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_PLUGINS", None)
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    cmd = [
        sys.executable, "-m", "pytest", "-p", "crucible_outcomes",
        "-p", "no:cacheprovider", "-q", "-rN", "--color=no", *targets,
    ]
    with open(logs / f"pytest_{label}.log", "w", encoding="utf-8") as log:
        log.write("$ " + " ".join(cmd) + "\n")
        log.flush()
        proc = subprocess.run(cmd, cwd=repo, env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        data = json.loads(out_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    return proc.returncode, data


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tests-dir", default="/tests")
    ap.add_argument("--repo", default="/app/click")
    ap.add_argument("--logs", default="/logs/verifier")
    ns = ap.parse_args()

    tests_dir = Path(ns.tests_dir)
    repo = Path(ns.repo)
    logs = Path(ns.logs)
    logs.mkdir(parents=True, exist_ok=True)
    runtime = tests_dir / "runtime"
    meta = json.loads((tests_dir / "grading.json").read_text(encoding="utf-8"))
    f2p: list[str] = json.loads((tests_dir / "fail_to_pass.json").read_text())
    p2p: list[str] = json.loads((tests_dir / "pass_to_pass.json").read_text())

    repo_test_dir = repo / meta["repo_test_dir"]

    # 0. Undo any change outside the library source directories (root-level
    #    conftest.py, pytest.ini, setup.cfg, tox.ini, plugins...). Only the
    #    source tree is the agent's to change.
    base = meta.get("base_commit")
    keep = [f":(exclude){d}" for d in meta.get("source_dirs", [])]
    if base and (repo / ".git").exists():
        # Mixed reset first: anything the agent *committed* becomes untracked
        # relative to base, so `git clean` can remove it (a plain checkout of
        # base would leave committed additions such as conftest.py in place).
        subprocess.run(["git", "reset", "-q", base], cwd=repo)
        subprocess.run(["git", "checkout", "-q", "--", ".", *keep], cwd=repo)
        subprocess.run(["git", "clean", "-qfdx", "--", ".", *keep], cwd=repo)

    # 1. Restore the pristine regression suite (defeats test tampering).
    if repo_test_dir.exists():
        shutil.rmtree(repo_test_dir)
    shutil.copytree(tests_dir / "regression", repo_test_dir)

    # 2. Install the hidden feature tests.
    feature_name = meta["feature_test_file"]
    shutil.copy2(tests_dir / "feature" / feature_name, repo_test_dir / feature_name)

    # 3. Regression run (whole original suite) and feature run, isolated so a
    #    collection error in the feature module cannot mask regressions.
    rc_reg, reg = run_pytest(
        repo, [meta["repo_test_dir"],
               "--ignore", f"{meta['repo_test_dir']}/{feature_name}"],
        runtime, "regression", logs,
    )
    rc_feat, feat = run_pytest(
        repo, [f"{meta['repo_test_dir']}/{feature_name}"], runtime, "feature", logs
    )

    if reg is None or feat is None:
        # pytest itself could not start: environment crash -> null reward.
        (logs / "grading.json").write_text(json.dumps({
            "status": "environment_error", "rc_regression": rc_reg, "rc_feature": rc_feat,
        }, indent=2))
        print("ENVIRONMENT ERROR: pytest did not produce outcomes", file=sys.stderr)
        return 1

    outcomes = {**reg["outcomes"], **feat["outcomes"]}
    reward, f2p_passed, f2p_failed, p2p_failed = compute_reward(f2p, p2p, outcomes)

    (logs / "reward.txt").write_text(f"{reward}\n")
    (logs / "grading.json").write_text(json.dumps({
        "status": "ok",
        "reward": reward,
        "fail_to_pass": {"total": len(f2p), "passed": len(f2p_passed),
                         "failed": f2p_failed},
        "pass_to_pass": {"total": len(p2p), "failed": p2p_failed[:200],
                         "n_failed": len(p2p_failed)},
    }, indent=2))
    print(f"reward={reward} f2p={len(f2p_passed)}/{len(f2p)} "
          f"p2p_failed={len(p2p_failed)}/{len(p2p)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
