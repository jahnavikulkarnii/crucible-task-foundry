Mutation testing found implementation changes that the hidden tests for "${slug}" do NOT detect. Each surviving mutant below is a small deliberate break of the reference solution (file:line, operator, original line). Specification:

<instruction>
${instruction}
</instruction>

Surviving mutants:
${survivors}

Current hidden test module:
<tests>
${tests}
</tests>

For every survivor that changes behaviour the specification defines, add or strengthen a test that would fail on that mutant (exact messages, boundaries such as 0 and equality, ordering, token preservation). Ignore survivors that are behaviourally equivalent under the specification and say why in a short <diagnosis>...</diagnosis>. Never test anything the specification does not define. Return the complete improved module inside <tests>...</tests>.
