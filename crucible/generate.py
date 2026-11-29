"""Stage 2: spec-first generation with independent test authoring + repair loop.

Order matters and is deliberate:
  1. spec      written first; becomes the single source of truth
  2. solution  written from the spec (SEARCH/REPLACE edits, applied exactly)
  3. tests     written from the spec ONLY - the test author never sees the
               solution, so tests cannot overfit implementation details
  4. classify  measured in the sandbox (validate.classify)
  5. repair    failures are shown to the model with the spec as arbiter; it
               fixes the solution, the tests, or (rarely) the spec
"""

from __future__ import annotations

import json
from pathlib import Path

from .config import Profile
from .ideate import load_prompt
from .llm import LLM, LLMError, extract_block, parse_edits
from .sandbox import Sandbox, git_diff, reset_tree
from .util import StageLog
from .validate import Classification, classify, feature_test_relpath


def _context(tree: Path, files: list[str], limit: int = 160_000) -> str:
    parts, total = [], 0
    for rel in files:
        p = tree / rel
        if not p.exists():
            continue
        text = p.read_text(encoding="utf-8")
        chunk = f"=== {rel} ===\n{text}\n"
        if total + len(chunk) > limit:
            chunk = chunk[: max(0, limit - total)] + "\n...[truncated]\n"
        parts.append(chunk)
        total += len(chunk)
        if total >= limit:
            break
    return "".join(parts)


def generate_task(idea: dict, profile: Profile, tree: Path, sandbox: Sandbox, llm: LLM,
                  base_outcomes: dict[str, str], log: StageLog) -> dict:
    slug = idea["slug"]
    system = load_prompt("system", repo_name=profile.repo_name)
    files = list(dict.fromkeys(idea.get("touched_modules", []) +
                               [f"{profile.source_dirs[0]}/__init__.py"]))
    ctx = _context(tree, files)

    instruction = extract_block(llm.complete("spec", slug, system, load_prompt(
        "spec", repo_name=profile.repo_name, base_commit=profile.base_commit,
        workdir=profile.workdir, idea_json=json.dumps(idea, indent=2), context=ctx)),
        "instruction")
    edits = parse_edits(llm.complete("implement", slug, system, load_prompt(
        "implement", repo_name=profile.repo_name, base_commit=profile.base_commit,
        instruction=instruction, context=ctx)))
    conftest = (tree / profile.test_dir / "conftest.py")
    test_code = extract_block(llm.complete("tests", slug, system, load_prompt(
        "tests", repo_name=profile.repo_name, test_framework=profile.test_framework,
        instruction=instruction, min_tests=profile.gen.get("min_feature_tests", 8),
        conftest=conftest.read_text() if conftest.exists() else "")), "tests")

    attempts = int(profile.gen.get("repair_attempts", 3))
    history = []
    cls: Classification | None = None
    for attempt in range(attempts + 1):
        cls = classify(profile, sandbox, tree, slug, edits, test_code, base_outcomes, log,
                       reruns=int(profile.gen.get("flake_reruns", 3)))
        history.append({"attempt": attempt, **cls.summary()})
        if cls.ok:
            break
        if attempt == attempts:
            break
        failures = {"edit_error": cls.edit_error, "broken_feature_tests": cls.broken,
                    "regressions": dict(list(cls.regressions.items())[:30]),
                    "flaky": cls.flaky}
        tail = "\n".join(v[-3000:] for v in cls.logs.values())
        try:
            fix = llm.complete(f"repair{attempt + 1}", slug, system, load_prompt(
                "repair", slug=slug, instruction=instruction,
                failures=json.dumps(failures, indent=2) + "\n\n" + tail))
        except LLMError as exc:
            log.event("repair", f"{slug}: no repair available ({exc})")
            break
        try:
            edits = parse_edits(fix)
        except LLMError:
            pass
        for tag, setter in (("tests", "test_code"), ("instruction", "instruction")):
            try:
                value = extract_block(fix, tag)
            except LLMError:
                continue
            if setter == "test_code":
                test_code = value
            else:
                instruction = value
        log.event("repair", f"{slug}: attempt {attempt + 1} applied")

    patch = git_diff(tree, profile.source_dirs) if cls and cls.edit_error is None else ""
    return {"idea": idea, "slug": slug, "instruction": instruction, "edits": edits,
            "test_code": test_code, "patch": patch, "classification": cls,
            "feature_rel": feature_test_relpath(profile, slug), "history": history}


def restore(tree: Path) -> None:
    reset_tree(tree)
