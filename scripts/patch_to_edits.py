"""Dev tool: convert a unified diff into Crucible SEARCH/REPLACE edit blocks.

Used to store reference solutions in the same format the live `implement`
stage emits, and verified by re-applying the edits to the base tree.
"""
import re
import sys
from pathlib import Path


def hunks(patch: str):
    file = None
    cur = None
    for line in patch.splitlines(keepends=True):
        if line.startswith("+++ "):
            file = line[4:].strip()[2:]
        elif line.startswith("--- ") or line.startswith("diff ") or line.startswith("index "):
            continue
        elif line.startswith("@@"):
            if cur:
                yield cur
            cur = {"file": file, "old": [], "new": []}
        elif cur is not None:
            tag, body = line[:1], line[1:]
            if tag == " ":
                cur["old"].append(body); cur["new"].append(body)
            elif tag == "-":
                cur["old"].append(body)
            elif tag == "+":
                cur["new"].append(body)
    if cur:
        yield cur


def to_blocks(patch: str) -> str:
    by_file = {}
    for h in hunks(patch):
        by_file.setdefault(h["file"], []).append(h)
    out = []
    for f, hs in by_file.items():
        out.append(f'<edit file="{f}">')
        for h in hs:
            out.append("<<<<<<< SEARCH\n" + "".join(h["old"]) + "=======\n" + "".join(h["new"]) + ">>>>>>> REPLACE")
        out.append("</edit>")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    sys.stdout.write(to_blocks(Path(sys.argv[1]).read_text()))
