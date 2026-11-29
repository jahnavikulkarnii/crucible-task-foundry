"""End-to-end orchestration: profile -> 5 validated Harbor tasks + evidence."""

from __future__ import annotations

import json
import time
from pathlib import Path

from . import __version__
from .config import Profile
from .gates import run_gates
from .generate import generate_task
from .ideate import cassette_dir, ideate
from .index import build_index, render_for_prompt, save_index
from .llm import LLM
from .mutate import run_mutation
from .package import write_task
from .repo import Repo
from .sandbox import Sandbox, outcome_table, reset_tree
from .util import StageLog, write_json


def harden(profile, sandbox, tree, llm, g, cls, mutation, base_outcomes, log, cap):
    """Mutation-guided test hardening: survivors go back to the test author.
    The hardened module is kept only if it still classifies cleanly AND kills
    at least as many mutants as before."""
    from .generate import load_prompt
    from .llm import LLMError, extract_block
    from .validate import classify

    try:
        resp = llm.complete("harden", g["slug"], load_prompt("system", repo_name=profile.repo_name),
                            load_prompt("harden", slug=g["slug"], instruction=g["instruction"],
                                        survivors=json.dumps(mutation["survivors"], indent=1),
                                        tests=g["test_code"]))
        new_tests = extract_block(resp, "tests")
    except LLMError as exc:
        log.event("harden", f"{g['slug']}: skipped ({exc})")
        return g, cls, mutation
    new_cls = classify(profile, sandbox, tree, g["slug"], g["edits"], new_tests, base_outcomes,
                       log, reruns=int(profile.gen.get("flake_reruns", 3)))
    if not new_cls.ok:
        log.event("harden", f"{g['slug']}: hardened tests rejected (classification failed)")
        classify(profile, sandbox, tree, g["slug"], g["edits"], g["test_code"], base_outcomes, log)
        return g, cls, mutation
    new_mut = run_mutation(profile, sandbox, tree, g["patch"], g["feature_rel"], new_cls.f2p,
                           log, cap, g["instruction"])
    if new_mut["killed"] < mutation["killed"]:
        log.event("harden", f"{g['slug']}: no improvement, keeping original tests")
        classify(profile, sandbox, tree, g["slug"], g["edits"], g["test_code"], base_outcomes, log)
        return g, cls, mutation
    log.event("harden", f"{g['slug']}: mutation {mutation['score']} -> {new_mut['score']}",
              f2p_before=len(cls.f2p), f2p_after=len(new_cls.f2p))
    new_mut["before_hardening"] = {k: mutation[k] for k in ("total", "killed", "score")}
    new_mut["survivors_before_hardening"] = mutation["survivors"]
    g = {**g, "test_code": new_tests,
         "history": g["history"] + [{"attempt": "harden", **new_cls.summary()}]}
    return g, new_cls, new_mut


def difficulty(patch_added: int, files: int, f2p: int) -> str:
    score = patch_added / 60 + files + f2p / 15
    return "easy" if score < 3 else "medium" if score < 5.5 else "hard"


def run_pipeline(profile_path: Path, out: Path, llm_mode: str, cache: Path,
                 cassette_root: Path, skip_mutation: bool = False,
                 overrides: dict | None = None) -> dict:
    t0 = time.time()
    profile = Profile.load(profile_path)
    profile.gen.update(overrides or {})
    evidence = out / "validation"
    log = StageLog(evidence / "pipeline_events.jsonl")
    log.event("start", f"crucible {__version__} on {profile.repo_name}@{profile.ref}",
              llm=llm_mode)

    repo = Repo(profile, cache, log)
    root = repo.ensure()
    sandbox = Sandbox(profile, cache, log)
    sandbox.ensure()

    # Repository intelligence + baseline health.
    index = build_index(root, profile.source_dirs, profile.test_dir)
    save_index(index, evidence / "repo_index.json")
    tree = repo.export_tree(cache / "work" / profile.slug)
    sandbox.install(tree)
    base = sandbox.pytest(tree, [profile.test_dir])
    table = outcome_table(base["outcomes"])
    log.event("baseline", "existing suite at base commit", **table)
    if table.get("failed") or table.get("error") or not table.get("passed"):
        raise RuntimeError("baseline suite is not green; choose another commit")
    write_json(evidence / "baseline_outcomes.json", {"commit": profile.base_commit,
                                                     "summary": table})

    llm = LLM(llm_mode, cassette_dir(cassette_root, profile), log)
    ideas = ideate(profile, repo, sandbox, llm, render_for_prompt(index), log)
    write_json(evidence / "ideation.json", ideas)

    tasks_dir = out / "tasks"
    tasks_dir.mkdir(parents=True, exist_ok=True)
    report = {"profile": str(profile_path), "repo": profile.repo_name, "ref": profile.ref,
              "base_commit": profile.base_commit, "crucible": __version__,
              "llm_mode": llm_mode, "model": llm.model, "tasks": []}

    for idea in ideas["selected"]:
        reset_tree(tree)
        g = generate_task(idea, profile, tree, sandbox, llm, base["outcomes"], log)
        cls = g["classification"]
        mutation = None
        cap = int(profile.gen.get("max_mutants_per_task", 80))
        if cls.ok and not skip_mutation:
            mutation = run_mutation(profile, sandbox, tree, g["patch"], g["feature_rel"],
                                    cls.f2p, log, cap, g["instruction"])
            target = float(profile.gen.get("hardening_target", 0.95))
            if mutation["score"] < target and mutation["survivors"]:
                g, cls, mutation = harden(profile, sandbox, tree, llm, g, cls, mutation,
                                          base["outcomes"], log, cap)
        gates = run_gates(instruction=g["instruction"], patch=g["patch"],
                          test_code=g["test_code"],
                          new_identifiers=idea.get("new_identifiers", []),
                          classification=cls, mutation=mutation,
                          min_tests=int(profile.gen.get("min_feature_tests", 8)),
                          mutation_threshold=float(profile.gen.get("mutation_threshold", 0.8)))
        entry = {"slug": g["slug"], "title": idea["title"], "axis": idea["axis"],
                 "classification": cls.summary(), "history": g["history"],
                 "mutation": mutation, "gates": gates}
        task_evidence = evidence / "tasks" / g["slug"]
        write_json(task_evidence / "gates.json", gates)
        write_json(task_evidence / "classification.json", {
            **cls.summary(), "fail_to_pass": cls.f2p,
            "feature_guards": cls.p2p_feature_guards, "broken": cls.broken,
            "regressions": cls.regressions, "flaky": cls.flaky,
            "base_feature_outcomes": cls.base_feature,
            "oracle_feature_outcomes": cls.after_feature})
        if mutation:
            write_json(task_evidence / "mutation.json", mutation)
        for name, text in cls.logs.items():
            (task_evidence / f"{name}.log").write_text(text)

        if gates["all_pass"] and not skip_mutation:
            from .partial import find_partial_target
            target = find_partial_target(sandbox, tree, g["patch"], g["feature_rel"], cls.f2p,
                                         cls.p2p, profile.test_dir, log)
            entry["partial_credit_probe"] = target
            if target:
                write_json(task_evidence / "partial.json", target)
        if gates["all_pass"]:
            diff_level = difficulty(gates["patch"]["added"], len(gates["patch"]["files"]),
                                    len(cls.f2p))
            task_dir = write_task(tasks_dir, profile, tree, {
                "slug": g["slug"], "title": idea["title"], "axis": idea["axis"],
                "instruction": g["instruction"], "patch": g["patch"],
                "test_code": g["test_code"], "f2p": cls.f2p, "p2p": cls.p2p,
                "feature_rel": g["feature_rel"], "difficulty": diff_level,
                "tags": sorted(set(idea.get("tags", []) + [profile.language, "feature",
                                                            idea["axis"].split()[0].lower()])),
                "metrics": {"patch": gates["patch"],
                            "mutation_score": (mutation or {}).get("score", 0.0)},
                "provenance": {"model": llm.model, "mode": llm_mode}})
            entry["task_dir"] = str(task_dir.relative_to(out))
            entry["difficulty"] = diff_level
            log.event("package", f"wrote {task_dir.name}", difficulty=diff_level)
        else:
            failed = [k for k, v in gates["gates"].items() if not v["pass"]]
            log.event("package", f"REJECTED {g['slug']}", failed=",".join(failed))
        report["tasks"].append(entry)
    reset_tree(tree)

    report["accepted"] = sum(1 for t in report["tasks"] if "task_dir" in t)
    write_json(tasks_dir / "manifest.json", {
        "generator": f"crucible {__version__}", "repo": profile.repo_name,
        "repo_url": profile.url.removesuffix(".git"), "base_ref": profile.ref,
        "base_commit": profile.base_commit, "license": profile.license,
        "tasks": [{"id": Path(t["task_dir"]).name, "title": t["title"], "axis": t["axis"],
                   "difficulty": t["difficulty"], "base_commit": profile.base_commit,
                   "fail_to_pass": t["classification"]["f2p"],
                   "pass_to_pass": t["classification"]["p2p"],
                   "mutation_score": (t.get("mutation") or {}).get("score")}
                  for t in report["tasks"] if "task_dir" in t]})
    report["seconds"] = round(time.time() - t0, 1)
    report["similarity_matrix"] = ideas["similarity_matrix"]
    report["llm_calls_live"] = llm.calls
    write_json(evidence / "pipeline_report.json", report)
    log.event("done", f"{report['accepted']} tasks accepted", seconds=report["seconds"])
    return report


def load_report(out: Path) -> dict:
    return json.loads((out / "validation" / "pipeline_report.json").read_text())
