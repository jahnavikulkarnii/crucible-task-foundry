"""pytest plugin that records the final outcome of every test node.

Loaded with ``-p crucible_outcomes`` (the directory containing this file must be
on ``PYTHONPATH``). The output path is read from ``CRUCIBLE_OUTCOMES``.

The plugin is shipped unchanged inside every generated task (``tests/runtime``)
and is also used by the pipeline's local sandbox, so the outcome semantics used
to *derive* ``fail_to_pass``/``pass_to_pass`` are byte-identical to the ones used
to *grade* an agent.

Outcomes: ``passed``, ``failed``, ``skipped``, ``xfailed``, ``xpassed``,
``error``. A collection error is recorded under the module path with the
outcome ``collection_error``; tests that were never collected simply do not
appear, which the grader treats as "not passed".
"""

from __future__ import annotations

import json
import os

_RESULTS: dict[str, str] = {}


def _record(nodeid: str, outcome: str) -> None:
    previous = _RESULTS.get(nodeid)
    # A failure in setup/teardown dominates a passing call phase.
    if previous in ("failed", "error") and outcome == "passed":
        return
    _RESULTS[nodeid] = outcome


def pytest_runtest_logreport(report):  # noqa: D401 - pytest hook
    if report.when == "call":
        if hasattr(report, "wasxfail"):
            outcome = "xpassed" if report.passed else "xfailed"
        elif report.passed:
            outcome = "passed"
        elif report.skipped:
            outcome = "skipped"
        else:
            outcome = "failed"
        _record(report.nodeid, outcome)
    elif report.failed:
        _record(report.nodeid, "error")
    elif report.skipped and report.when == "setup":
        outcome = "xfailed" if hasattr(report, "wasxfail") else "skipped"
        _record(report.nodeid, outcome)


def pytest_collectreport(report):
    if report.failed:
        _RESULTS[report.nodeid or "<collection>"] = "collection_error"


def pytest_sessionfinish(session, exitstatus):
    path = os.environ.get("CRUCIBLE_OUTCOMES")
    if not path:
        return
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"exitstatus": int(exitstatus), "outcomes": _RESULTS}, fh, indent=0)
