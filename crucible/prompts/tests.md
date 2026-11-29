Write the hidden ${test_framework} test module that grades solutions to this specification of ${repo_name}. You have NOT seen any implementation: test the specification, through public APIs only.

<instruction>
${instruction}
</instruction>

Conventions of the existing suite (fixtures in conftest.py, style):
${conftest}

Rules:
- ${min_tests}+ independent tests; every numbered requirement and every error message in the specification is covered by at least one test; boundary values on both sides of each rule.
- Deterministic and offline: no network, no sleeps, no reliance on test order; use tmp_path / monkeypatch for files and cwd. Do not use deprecated helpers.
- Assert behaviour that a wrong implementation would get wrong (exact messages, ordering, types), not just "no exception".
- When asserting that an exception is raised, also match part of the message so the test cannot pass for an unrelated reason (e.g. an unexpected-keyword TypeError).
- Only standard library + ${test_framework} + the package under test.

Return the module inside <tests> ... </tests>.
