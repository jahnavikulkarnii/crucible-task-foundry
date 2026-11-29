A validation run of the task "${slug}" failed. The specification is the source of truth.

<instruction>
${instruction}
</instruction>

Failures (test id -> outcome, followed by the relevant log tail):
${failures}

Decide for each failure whether the REFERENCE IMPLEMENTATION or the TEST contradicts the specification (if the specification itself is ambiguous, fix the specification and say so).
Return any of: corrected edit blocks (same format as before) for the implementation, a full corrected test module inside <tests>...</tests>, and/or a corrected <instruction>...</instruction>. Begin with a one-paragraph <diagnosis>...</diagnosis>.
