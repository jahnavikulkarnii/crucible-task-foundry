"""Self-tests for Crucible's deterministic machinery (run: pytest selftests)."""

import json
import subprocess
import sys
from pathlib import Path

from crucible.gates import api_coverage, hermetic_tests, spec_leakage
from crucible.ideate import select_diverse, similarity
from crucible.llm import extract_json, parse_edits
from crucible.mutate import added_lines, generate_mutants
from crucible.sandbox import apply_edits

ROOT = Path(__file__).resolve().parent.parent
PATCH = """diff --git a/m.py b/m.py
--- a/m.py
+++ b/m.py
@@ -1,2 +1,4 @@
 def f(x):
-    return x
+    if x < 0:
+        raise ValueError("negative")
+    return x
"""


def test_added_lines():
    assert added_lines(PATCH) == {"m.py": {2, 3, 4}}


def test_mutants_only_on_added_lines_and_spec_aware(tmp_path):
    (tmp_path / "m.py").write_text("def f(x):\n    if x < 0:\n        raise ValueError('negative')\n    return x\n")
    ops = {m.op for m in generate_mutants(tmp_path, PATCH, cap=50, spec="")}
    assert "cmp:0" in ops and "raise_pass" in ops and "return_none" in ops
    # 'negative' is not in the (empty) spec -> no string mutant
    assert not [m for m in generate_mutants(tmp_path, PATCH, cap=50, spec="")
                if m.op == "const" and m.line == 3]
    # ...but it is mutated once the spec pins the message down
    assert [m for m in generate_mutants(tmp_path, PATCH, cap=50, spec="raises 'negative'")
            if m.op == "const" and m.line == 3]


def test_edit_blocks_roundtrip(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\ny = 2\n")
    edits = parse_edits('<edit file="a.py">\n<<<<<<< SEARCH\ny = 2\n=======\ny = 3\n>>>>>>> REPLACE\n</edit>')
    apply_edits(tmp_path, edits)
    assert (tmp_path / "a.py").read_text() == "x = 1\ny = 3\n"


def test_extract_json_fenced():
    assert extract_json('blah ```json\n[{"a": 1}]\n``` tail') == [{"a": 1}]


def test_diversity_rejects_same_axis_and_prefers_rich():
    a = {"slug": "a", "axis": "x", "summary": "alpha beta", "behaviours": ["1", "2", "3"]}
    b = {"slug": "b", "axis": "x", "summary": "gamma", "behaviours": ["1"]}
    c = {"slug": "c", "axis": "y", "summary": "delta", "behaviours": ["1", "2"]}
    chosen = [s["slug"] for s in select_diverse([a, b, c], 2, 0.35)]
    assert chosen == ["a", "c"]
    assert similarity(a, a) == 1.0


def test_gates():
    patch = "+        return self._really_long_private_helper_call(value)\n"
    assert spec_leakage("Use return self._really_long_private_helper_call(value)", patch)
    assert not spec_leakage("Implement the behaviour.", patch)
    assert hermetic_tests("import socket\nimport pytest\n") == ["socket"]
    assert api_coverage("no names here", "click.Option(help_group='x')", ["help_group"]) == ["help_group"]


def test_cassettes_are_complete():
    cas = ROOT / "cassettes" / "click"
    ideas = extract_json(json.loads((cas / "ideate__click.json").read_text())["response"])
    assert len(ideas) >= 5
    for stage in ("spec", "implement", "tests"):
        for idea in ideas[:5]:
            assert (cas / f"{stage}__{idea['slug']}.json").exists()


def test_task_packages_are_harbor_shaped():
    tasks = sorted(p for p in (ROOT / "tasks").iterdir() if p.is_dir())
    assert len(tasks) == 5
    manifest = json.loads((ROOT / "tasks" / "manifest.json").read_text())
    assert {t["id"] for t in manifest["tasks"]} == {p.name for p in tasks}
    for t in tasks:
        for rel in ("instruction.md", "task.toml", "environment/Dockerfile", "solution/solve.sh",
                    "tests/test.sh", "tests/fail_to_pass.json", "tests/pass_to_pass.json"):
            assert (t / rel).exists(), (t, rel)
        toml = (t / "task.toml").read_text()
        assert 'base_commit = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"' in toml
        f2p = json.loads((t / "tests/fail_to_pass.json").read_text())
        p2p = json.loads((t / "tests/pass_to_pass.json").read_text())
        assert f2p and p2p and not set(f2p) & set(p2p)


def test_cli_help():
    out = subprocess.run([sys.executable, "-m", "crucible.cli", "--help"], capture_output=True,
                         text=True, cwd=ROOT)
    assert "generate" in out.stdout and "matrix" in out.stdout


def _grade():
    import importlib.util
    spec = importlib.util.spec_from_file_location("grade", ROOT / "crucible/runtime/grade.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_reward_rules_match_the_brief():
    reward = _grade().compute_reward
    f2p, p2p = ["f1", "f2", "f3", "f4"], ["r1", "r2"]
    ok = {"r1": "passed", "r2": "passed"}
    # nop: feature tests fail, regressions pass -> 0.0
    assert reward(f2p, p2p, {**ok, "f1": "failed"})[0] == 0.0
    # oracle: everything passes -> 1.0
    assert reward(f2p, p2p, {**ok, **{f: "passed" for f in f2p}})[0] == 1.0
    # partial: share of passing feature tests
    assert reward(f2p, p2p, {**ok, "f1": "passed", "f2": "passed", "f3": "failed"})[0] == 0.5
    assert reward(f2p, p2p, {**ok, "f1": "passed", "f2": "passed", "f3": "passed"})[0] == 0.75
    # any regression failure -> 0.0 even if every feature test passes
    assert reward(f2p, p2p, {"r1": "passed", "r2": "failed", **{f: "passed" for f in f2p}})[0] == 0.0
    # a regression that silently disappears (deleted / skipped) also counts as failed
    assert reward(f2p, p2p, {"r1": "passed", "r2": "skipped", **{f: "passed" for f in f2p}})[0] == 0.0
    assert reward(f2p, p2p, {"r1": "passed", **{f: "passed" for f in f2p}})[0] == 0.0


def test_container_break_script_matches_pipeline_probe(tmp_path):
    """The partial agent's in-container script must break exactly what the
    pipeline's probe broke when it measured the expected reward."""
    pytest = __import__("pytest")
    pytest.importorskip("harbor")
    from crucible.agents import BREAK_AT_LINE
    from crucible.partial import break_function_source
    src = 'def f(x):\n    """doc"""\n    return x\n\n\ndef g():\n    pass\n'
    (tmp_path / "m.py").write_text(src)
    (tmp_path / "brk.py").write_text(BREAK_AT_LINE)
    subprocess.run([sys.executable, str(tmp_path / "brk.py"), str(tmp_path / "m.py"), "1"], check=True,
                   capture_output=True)
    assert (tmp_path / "m.py").read_text() == break_function_source(src, 1)
