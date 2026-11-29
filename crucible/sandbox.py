"""Fast local execution sandbox (pre-Harbor inner loop).

Every candidate is iterated here first: edits are applied to a throw-away git
working tree and tests run in a dedicated virtualenv with the same pytest
version and the same outcome plugin that the Harbor verifier uses. Only tasks
that pass every gate here are packaged and sent through the (slower) Docker
validation matrix.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from .config import Profile
from .util import PKG_DIR, StageLog, run

RUNTIME_DIR = PKG_DIR / "runtime"


class EditError(RuntimeError):
    pass


def apply_edits(tree: Path, edits: list[dict]) -> None:
    for e in edits:
        path = tree / e["file"]
        if not path.exists():
            if e["search"].strip():
                raise EditError(f"{e['file']}: file does not exist")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(e["replace"], encoding="utf-8")
            continue
        text = path.read_text(encoding="utf-8")
        count = text.count(e["search"])
        if count != 1:
            raise EditError(f"{e['file']}: SEARCH block matched {count} times:\n{e['search'][:300]}")
        path.write_text(text.replace(e["search"], e["replace"], 1), encoding="utf-8")


def git_diff(tree: Path, paths: list[str]) -> str:
    return run(["git", "diff", "--no-color", "--", *paths], cwd=tree, check=True).stdout


def reset_tree(tree: Path) -> None:
    run(["git", "checkout", "-q", "--", "."], cwd=tree, check=True)
    run(["git", "clean", "-qfd"], cwd=tree, check=True)


class Sandbox:
    def __init__(self, profile: Profile, cache: Path, log: StageLog):
        self.p = profile
        self.log = log
        self.venv = cache / f"venv-{profile.slug}-py{profile.python}"

    @property
    def python(self) -> Path:
        if os.name == "nt":
            return self.venv / "Scripts" / "python.exe"
        return self.venv / "bin" / "python"

    def _interpreter(self) -> str:
        """Prefer the profile's Python (matches the task image); fall back to the
        interpreter running Crucible so a judge's machine never hard-fails."""
        explicit = os.environ.get("CRUCIBLE_PYTHON")
        if explicit:
            return explicit
        wanted = shutil.which(f"python{self.p.python}")
        if wanted:
            return wanted
        here = f"{sys.version_info.major}.{sys.version_info.minor}"
        self.log.event("sandbox", f"python{self.p.python} not found; using this interpreter "
                       f"(Python {here}). Task images still use Python {self.p.python}.")
        return sys.executable

    def ensure(self) -> None:
        if self.python.exists():
            return
        interp = self._interpreter()
        self.log.event("sandbox", f"creating venv with {interp}")
        run([interp, "-m", "venv", str(self.venv)], check=True)
        run([str(self.python), "-m", "pip", "install", "-q", *self.p.test_deps, "flit_core"],
            check=True)

    def install(self, tree: Path) -> None:
        """Editable install so package metadata (importlib.metadata) resolves."""
        run([str(self.python), "-m", "pip", "install", "-q", "--no-build-isolation",
             "--no-deps", "-e", str(tree)], check=True)

    def pytest(self, tree: Path, targets: list[str], timeout: int = 900,
               extra: list[str] | None = None) -> dict:
        """Run pytest in ``tree`` and return {"exitstatus", "outcomes", "log"}."""
        fd, out = tempfile.mkstemp(prefix="outcomes_", suffix=".json")
        os.close(fd)
        # The package under test is imported from the sandbox tree itself
        # (src-layout parent directory), so many trees can share one venv.
        import_roots = sorted({str((tree / s).parent) for s in self.p.source_dirs})
        env = {
            "PYTHONPATH": os.pathsep.join([str(RUNTIME_DIR), *import_roots]),
            "CRUCIBLE_OUTCOMES": out,
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        proc = run([str(self.python), "-m", "pytest", "-p", "crucible_outcomes",
                    "-p", "no:cacheprovider", "-q", "-rN", "--color=no",
                    *(extra or []), *targets], cwd=tree, env=env, timeout=timeout)
        try:
            data = json.loads(Path(out).read_text())
        except (OSError, ValueError):
            data = {"exitstatus": None, "outcomes": {}}
        finally:
            Path(out).unlink(missing_ok=True)
        data["log"] = (proc.stdout + proc.stderr)[-6000:]
        return data


def outcome_table(outcomes: dict[str, str]) -> dict[str, int]:
    table: dict[str, int] = {}
    for v in outcomes.values():
        table[v] = table.get(v, 0) + 1
    return table

