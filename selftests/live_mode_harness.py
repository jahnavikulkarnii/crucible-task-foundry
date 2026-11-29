"""Exercise the LIVE/RECORD code path without network or keys.

Serves the recorded model responses through (a) a local HTTP server that
speaks the Anthropic Messages API, and (b) a fake `claude` CLI, choosing the
response by inspecting the prompt the pipeline actually built. This proves the
provider adapters, prompt rendering, response parsing and cassette recording
work end to end.

  python selftests/live_mode_harness.py serve 8765      # mock Anthropic API
  python selftests/live_mode_harness.py cli < prompt     # fake `claude -p`
"""

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

CAS = Path(__file__).resolve().parent.parent / "cassettes" / "click"


def _load():
    out = {}
    for p in CAS.glob("*.json"):
        d = json.loads(p.read_text())
        out[(d["stage"], d["key"])] = d["response"]
    return out


def _first_heading(text):
    m = re.search(r"^# (.+)$", text, re.M)
    return m.group(1).strip() if m else None


def answer(prompt: str) -> str:
    cas = _load()
    if prompt.startswith("Propose "):
        return cas[("ideate", "click")]
    if prompt.startswith("Write the task specification"):
        slug = re.search(r'"slug": "([^"]+)"', prompt).group(1)
        return cas[("spec", slug)]
    m = re.search(r'tests for "([^"]+)" do NOT detect', prompt)
    if m:
        return cas[("harden", m.group(1))]
    heading = _first_heading(prompt.split("<instruction>", 1)[1]) if "<instruction>" in prompt else None
    for (stage, key), resp in cas.items():
        if stage == "spec" and _first_heading(resp.split("<instruction>", 1)[1]) == heading:
            stage_needed = "implement" if prompt.startswith("Implement this") else "tests"
            return cas[(stage_needed, key)]
    raise KeyError("no recorded answer for this prompt")


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        assert self.headers.get("x-api-key"), "missing API key header"
        prompt = body["messages"][0]["content"]
        text = answer(prompt)
        payload = json.dumps({"content": [{"type": "text", "text": text}]}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    if sys.argv[1] == "serve":
        HTTPServer(("127.0.0.1", int(sys.argv[2])), Handler).serve_forever()
    else:  # fake `claude -p ... ` : prompt on stdin
        args = sys.argv[1:]
        assert "-p" in args and "--append-system-prompt" in args and "--disallowedTools" in args
        sys.stdout.write(answer(sys.stdin.read()))
