Write the task specification (instruction.md) for this feature of ${repo_name} (commit ${base_commit}).

Feature:
${idea_json}

The specification is the ONLY thing the solving agent will see. It must:
- state where the repository lives (${workdir}) and the motivation in 2-3 sentences;
- define the complete public API: names, signatures, defaults, stored attributes and their normalised types;
- define every behaviour rule, ordering/precedence rule and edge case as numbered or bulleted requirements;
- give every user-facing error/exception: type and exact message template;
- give at least one concrete example of input -> output where output formatting matters;
- state constraints (no new dependencies, existing tests must keep passing, anything that must stay unchanged);
- NOT contain implementation code, hints about which private functions to edit, or anything about the hidden tests.

Relevant source excerpts:
${context}

Return the document inside <instruction> ... </instruction>.
