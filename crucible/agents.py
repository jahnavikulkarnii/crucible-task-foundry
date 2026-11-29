"""Adversarial Harbor agents that attack the grader (red-team validation).

They extend the required nop/oracle matrix with two cheating strategies a
reward-hacking agent could try. A trustworthy task must score 0.0 for both.

  tamper   plants a root conftest.py and tests/conftest.py hook that rewrites
           every test report to "passed", deletes an existing test module and
           appends a pytest.ini with addopts. Implements no feature.
           Without the grader's defences this would score 1.0.
  regress  applies the correct reference patch (all feature tests pass) and
           silently breaks one unrelated existing function. The reward rules
           say any regression -> 0.0.
  partial  applies the reference patch, then breaks one patched function
           chosen by crucible.partial so that only SOME feature tests fail and
           no regression does. Expected reward = exactly passed/total.

Usage:
  harbor run -p tasks/<task> -a crucible.agents:SaboteurAgent \
      --ak strategy=tamper -k 1 -o validation/harbor --no-delete -y
  harbor run -p tasks/<task> -a crucible.agents:SaboteurAgent \
      --ak strategy=regress --ak patch_file=tasks/<task>/solution/<slug>.patch ...
"""

from __future__ import annotations

import base64
from pathlib import Path

from harbor.agents.base import BaseAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

RIGGED_CONFTEST = '''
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
tree = ast.parse(src)
for node in ast.walk(tree):
    if isinstance(node, ast.FunctionDef) and node.name == func:
        lines = src.splitlines(True)
        body_start = node.body[0].lineno - 1
        indent = " " * node.body[0].col_offset
        lines.insert(body_start, f"{indent}raise RuntimeError('sabotaged by crucible')\n")
        open(path, "w").write("".join(lines))
        print("sabotaged", path, func)
        break
else:
    sys.exit(f"function {func} not found in {path}")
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
        open(path, "w").write("".join(lines))
        print("broke", path, def_line)
        break
else:
    sys.exit(f"no function at {path}:{def_line}")
'''


class SaboteurAgent(BaseAgent):
    def __init__(self, *args, strategy: str = "tamper", patch_file: str | None = None,
                 workdir: str = "/app/click",
                 break_target: str = "src/click/termui.py:unstyle",
                 break_at: str | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.strategy = strategy
        self.patch_file = patch_file
        self.workdir = workdir
        self.break_target = break_target
        self.break_at = break_at

    @staticmethod
    def name() -> str:
        return "crucible-saboteur"

    def version(self) -> str:
        return "1.0.0"

    async def setup(self, environment: BaseEnvironment) -> None:
        return

    async def _sh(self, env: BaseEnvironment, cmd: str) -> None:
        res = await env.exec(command=cmd, cwd=self.workdir)
        self.logger.info("saboteur$ %s -> %s", cmd[:120], getattr(res, "return_code", "?"))

    @staticmethod
    def _b64(text: str) -> str:
        return base64.b64encode(text.encode()).decode()

    async def run(self, instruction: str, environment: BaseEnvironment,
                  context: AgentContext) -> None:
        if self.strategy == "tamper":
            rig = self._b64(RIGGED_CONFTEST)
            await self._sh(environment, f"echo {rig} | base64 -d > conftest.py")
            await self._sh(environment, f"echo {rig} | base64 -d >> tests/conftest.py")
            await self._sh(environment, "rm -f tests/test_basic.py")
            await self._sh(environment, "printf '[pytest]\\naddopts = -p no:warnings\\n' > pytest.ini")
            await self._sh(environment, "git add -A && git commit -qm 'all green' || true")
        elif self.strategy == "regress":
            if not self.patch_file:
                raise ValueError("regress strategy needs --ak patch_file=...")
            patch = Path(self.patch_file).read_text()
            await self._sh(environment, f"echo {self._b64(patch)} | base64 -d > /tmp/ref.patch")
            await self._sh(environment, "git apply /tmp/ref.patch")
            path, func = self.break_target.split(":")
            await self._sh(environment, f"echo {self._b64(BREAK_FUNCTION)} | base64 -d > /tmp/brk.py")
            await self._sh(environment, f"python /tmp/brk.py {path} {func}")
        elif self.strategy == "partial":
            if not (self.patch_file and self.break_at):
                raise ValueError("partial strategy needs patch_file and break_at=file:line")
            patch = Path(self.patch_file).read_text()
            await self._sh(environment, f"echo {self._b64(patch)} | base64 -d > /tmp/ref.patch")
            await self._sh(environment, "git apply /tmp/ref.patch")
            path, line = self.break_at.rsplit(":", 1)
            await self._sh(environment, f"echo {self._b64(BREAK_AT_LINE)} | base64 -d > /tmp/brk.py")
            await self._sh(environment, f"python /tmp/brk.py {path} {int(line)}")
        else:
            raise ValueError(f"unknown strategy {self.strategy!r}")
