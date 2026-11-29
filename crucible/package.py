"""Stage 6: write a Harbor 0.25 task package.

<task>/
  instruction.md                  the only file the agent sees
  task.toml                       metadata (repo, base_commit, license, provenance)
  environment/Dockerfile          repo at base_commit, deps installed, baseline proven
  solution/solve.sh               oracle: git apply
  solution/<slug>.patch           reference implementation
  tests/test.sh                   verifier entrypoint -> /logs/verifier/reward.txt
  tests/grade.py                  reward rules + anti-tamper restore
  tests/runtime/crucible_outcomes.py   pytest outcome plugin (same as sandbox)
  tests/feature/<test module>     hidden feature tests
  tests/regression/               pristine copy of the original test suite
  tests/fail_to_pass.json         measured, not declared
  tests/pass_to_pass.json         measured, not declared
  tests/grading.json              grader configuration
"""

from __future__ import annotations

import shutil
from pathlib import Path
from string import Template

from . import __version__
from .config import Profile
from .util import PKG_DIR, write_json


def _toml_str(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_str(x) for x in v) + "]"
    s = str(v).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{s}"'


def render(name: str, **kw) -> str:
    return Template((PKG_DIR / "templates" / name).read_text()).substitute(**kw)


def write_task(out_dir: Path, profile: Profile, base_tree: Path, task: dict) -> Path:
    """``task`` keys: slug, title, axis, instruction, patch, test_code, f2p, p2p,
    feature_rel, difficulty, tags, metrics (dict), provenance (dict)."""
    tid = f"{profile.slug}-{task['slug']}" if not task["slug"].startswith(profile.slug) else task["slug"]
    d = out_dir / tid
    if d.exists():
        shutil.rmtree(d)
    (d / "environment").mkdir(parents=True)
    (d / "solution").mkdir()
    (d / "tests" / "feature").mkdir(parents=True)
    (d / "tests" / "runtime").mkdir()

    (d / "instruction.md").write_text(task["instruction"], encoding="utf-8")

    common = dict(crucible_version=__version__, task_id=tid, workdir=profile.workdir)
    (d / "environment" / "Dockerfile").write_text(render(
        "Dockerfile.tmpl", **common, base_image=profile.base_image, repo_name=profile.repo_name,
        repo_url=profile.url, base_commit=profile.base_commit,
        test_deps=" ".join(profile.test_deps), install=profile.install,
        test_dir=profile.test_dir))

    patch_name = f"{task['slug']}.patch"
    (d / "solution" / patch_name).write_text(task["patch"], encoding="utf-8")
    solve = d / "solution" / "solve.sh"
    solve.write_text(render("solve.sh.tmpl", **common, patch_name=patch_name))
    solve.chmod(0o755)

    test_sh = d / "tests" / "test.sh"
    test_sh.write_text(render("test.sh.tmpl", **common))
    test_sh.chmod(0o755)
    shutil.copy2(PKG_DIR / "runtime" / "grade.py", d / "tests" / "grade.py")
    shutil.copy2(PKG_DIR / "runtime" / "crucible_outcomes.py",
                 d / "tests" / "runtime" / "crucible_outcomes.py")
    feature_name = Path(task["feature_rel"]).name
    (d / "tests" / "feature" / feature_name).write_text(task["test_code"], encoding="utf-8")
    shutil.copytree(base_tree / profile.test_dir, d / "tests" / "regression",
                    ignore=shutil.ignore_patterns("__pycache__", "test_crucible_*.py"))
    write_json(d / "tests" / "fail_to_pass.json", task["f2p"])
    write_json(d / "tests" / "pass_to_pass.json", task["p2p"])
    write_json(d / "tests" / "grading.json", {
        "repo_test_dir": profile.test_dir, "feature_test_file": feature_name,
        "base_commit": profile.base_commit, "source_dirs": profile.source_dirs,
        "reward_rules": {
            "any_regression_failure": 0.0, "all_feature_tests_pass": 1.0,
            "otherwise": "passed_fail_to_pass / total_fail_to_pass",
            "environment_crash": "null (no reward file written)"}})

    m = task["metrics"]
    meta = {
        "name": tid,
        "title": task["title"],
        "category": "feature-development",
        "feature_axis": task["axis"],
        "difficulty": task["difficulty"],
        "tags": task["tags"],
        "repo_name": profile.repo_name,
        "repo_url": profile.url.removesuffix(".git"),
        "base_ref": profile.ref,
        "base_commit": profile.base_commit,
        "language": profile.language,
        "test_framework": profile.test_framework,
        "license": profile.license,
        "license_url": profile.license_url,
        "fail_to_pass_count": len(task["f2p"]),
        "pass_to_pass_count": len(task["p2p"]),
        "patch_files": m["patch"]["files"],
        "patch_lines_added": m["patch"]["added"],
        "patch_lines_removed": m["patch"]["removed"],
        "mutation_score": m.get("mutation_score", 0.0),
        "generator": f"crucible {__version__}",
        "generator_model": task["provenance"].get("model", "unknown"),
        "author_name": "Jahnavi Suraj Kulkarni",
    }
    lines = ['schema_version = "1.4"', "artifacts = []", "", "[metadata]"]
    lines += [f"{k} = {_toml_str(v)}" for k, v in meta.items()]
    lines += ["", "[verifier]", "timeout_sec = 900.0", 'environment_mode = "shared"',
              "collect = []", "", "[verifier.env]", "", "[agent]", "timeout_sec = 2400.0", "",
              "[environment]", 'network_mode = "public"', "build_timeout_sec = 1200.0",
              'os = "linux"', "cpus = 2", "memory_mb = 4096", "mcp_servers = []", "",
              "[environment.env]", "", "[solution.env]", ""]
    (d / "task.toml").write_text("\n".join(lines), encoding="utf-8")

    first_line = next((ln.strip("# ").strip() for ln in task["instruction"].splitlines()
                       if ln.strip()), task["title"])
    (d / "README.md").write_text(
        f"# {tid}\n\n"
        f"**{first_line}**. Feature-development task generated by Crucible {__version__}.\n\n"
        f"| | |\n|---|---|\n"
        f"| Repository | [{profile.repo_name}]({profile.url.removesuffix('.git')}) |\n"
        f"| Starting commit | `{profile.base_commit}` (tag `{profile.ref}`) |\n"
        f"| Interaction axis | {task['axis']} |\n"
        f"| Difficulty | {task['difficulty']} |\n"
        f"| fail_to_pass / pass_to_pass | {len(task['f2p'])} / {len(task['p2p'])} |\n"
        f"| Reference patch | {', '.join(m['patch']['files'])} (+{m['patch']['added']} / -{m['patch']['removed']}) |\n"
        f"| Mutation score | {m.get('mutation_score', 0.0)} |\n"
        f"| License | {profile.license} (upstream code and tests) |\n\n"
        "The agent sees only `instruction.md`. Validate:\n\n"
        "```bash\n"
        f"harbor run -p tasks/{tid} -a nop    -k 1 -o runs --no-delete -y   # expect 0.0\n"
        f"harbor run -p tasks/{tid} -a oracle -k 1 -o runs --no-delete -y   # expect 1.0\n"
        "```\n", encoding="utf-8")
    return d
