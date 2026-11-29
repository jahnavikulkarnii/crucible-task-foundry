Implement this specification in ${repo_name} at commit ${base_commit}. This is the reference solution used to validate the task, so it must satisfy every requirement exactly and must not break existing tests.

<instruction>
${instruction}
</instruction>

Current contents of the files you may edit:
${context}

Output one or more edit blocks. SEARCH text must match the current file exactly (including indentation) and be unique in the file; keep SEARCH sections short but unambiguous.

<edit file="relative/path.py">
<<<<<<< SEARCH
exact existing lines
=======
replacement lines
>>>>>>> REPLACE
</edit>
