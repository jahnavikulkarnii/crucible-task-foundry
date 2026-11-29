Propose ${n} candidate FEATURES for ${repo_name} at commit ${base_commit} (release ${ref}).

Each feature becomes a benchmark task: an AI agent receives only a written specification and must implement the feature in the real repository; hidden tests grade it.

Hard requirements for every candidate:
1. New, user-visible feature development. Bug fixes, refactors, docs, performance-only or typing-only changes are not allowed.
2. It must not already exist at this commit or upstream. List the new public identifiers (classes, functions, keyword arguments, attributes) the feature introduces in "new_identifiers" so novelty can be checked mechanically.
3. It is realistic: something real users of ${repo_name} ask for, implementable in 60-300 changed lines of library code, testable offline and deterministically with ${test_framework}, with no network, credentials, new dependencies or platform-specific behaviour.
4. Its behaviour can be specified completely and unambiguously in prose (exact names, exact error messages, precedence rules, edge cases).
5. Candidates must differ in behaviour, rules or interactions, not just names. Spread them across different interaction axes, for example: value conversion, cross-parameter rules, help rendering, command resolution, argv pre-processing, testing utilities, terminal UI, shell completion.

Repository map:
${repo_map}

Answer with ONLY a JSON array. Each element:
{"slug": "kebab-case-id", "title": "...", "axis": "one short phrase", "summary": "2-3 sentences of behaviour", "touched_modules": ["src/..."], "new_identifiers": ["..."], "behaviours": ["edge case or rule", "..."], "user_value": "one sentence"}
