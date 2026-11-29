"""Model access with deterministic record/replay ("cassettes").

Modes
-----
live    call the provider API (keys come only from environment variables)
record  live, and store every response as a cassette
replay  never touch the network; serve stored cassettes (used by judges to
        reproduce the shipped tasks byte-for-byte without API keys)

Providers are plain HTTPS calls via ``urllib`` so the pipeline has no SDK
dependencies. Select with ``CRUCIBLE_PROVIDER`` and ``CRUCIBLE_MODEL``:

  anthropic    ANTHROPIC_API_KEY  (CRUCIBLE_BASE_URL overrides the endpoint)
  openai       OPENAI_API_KEY     (CRUCIBLE_BASE_URL for compatible gateways)
  gemini       GEMINI_API_KEY
  claude-code  no key: shells out to a signed-in Claude Code CLI (`claude -p`),
               so a Claude subscription can drive the pipeline
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from .util import StageLog, sha256_text

DEFAULT_MODELS = {
    "anthropic": "claude-opus-5-5",
    "openai": "gpt-5",
    "gemini": "gemini-2.5-pro",
    "claude-code": "claude-opus-5-5",
}
PROVIDERS = tuple(DEFAULT_MODELS)


class LLMError(RuntimeError):
    pass


class LLM:
    def __init__(self, mode: str, cassette_dir: Path, log: StageLog):
        if mode not in {"live", "record", "replay"}:
            raise ValueError(mode)
        self.mode = mode
        self.dir = cassette_dir
        self.log = log
        self.provider = os.environ.get("CRUCIBLE_PROVIDER", "anthropic")
        if self.provider not in PROVIDERS:
            raise LLMError(f"CRUCIBLE_PROVIDER must be one of {', '.join(PROVIDERS)}")
        self.model = os.environ.get("CRUCIBLE_MODEL", DEFAULT_MODELS[self.provider])
        self.calls = 0

    # ------------------------------------------------------------------ public
    def complete(self, stage: str, key: str, system: str, prompt: str,
                 max_tokens: int = 16000) -> str:
        path = self.dir / f"{stage}__{key}.json"
        prompt_hash = sha256_text(system + "\n\n" + prompt)
        if self.mode == "replay":
            if not path.exists():
                raise LLMError(f"no cassette for {stage}/{key} at {path}")
            data = json.loads(path.read_text(encoding="utf-8"))
            self.log.event("llm", f"replay {stage}/{key}", model=data.get("model"),
                           prompt_match=data.get("prompt_sha256") == prompt_hash)
            return data["response"]

        text = self._call_with_retry(system, prompt, max_tokens)
        self.calls += 1
        if self.mode == "record":
            self.dir.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({
                "stage": stage, "key": key, "provider": self.provider, "model": self.model,
                "prompt_sha256": prompt_hash,
                "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "response": text,
            }, indent=2), encoding="utf-8")
        return text

    # --------------------------------------------------------------- providers
    def _call_with_retry(self, system: str, prompt: str, max_tokens: int) -> str:
        delay = 4.0
        for attempt in range(5):
            try:
                return getattr(self, f"_call_{self.provider.replace('-', '_')}")(
                    system, prompt, max_tokens)
            except LLMError:
                raise
            except Exception as exc:  # network / 429 / 5xx
                self.log.event("llm", "retrying after error", attempt=attempt, error=str(exc)[:200])
                time.sleep(delay)
                delay *= 2
        raise LLMError("model call failed after retries")

    @staticmethod
    def _post(url: str, headers: dict, body: dict) -> dict:
        req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={
            "content-type": "application/json", **headers}, method="POST")
        with urllib.request.urlopen(req, timeout=600) as resp:
            return json.loads(resp.read())

    def _key(self, var: str) -> str:
        val = os.environ.get(var)
        if not val:
            raise LLMError(f"{var} is not set (use --llm replay to run without a key)")
        return val

    def _call_anthropic(self, system, prompt, max_tokens):
        base = os.environ.get("CRUCIBLE_BASE_URL", "https://api.anthropic.com").rstrip("/")
        data = self._post(f"{base}/v1/messages", {
            "x-api-key": self._key("ANTHROPIC_API_KEY"), "anthropic-version": "2023-06-01",
        }, {"model": self.model, "max_tokens": max_tokens, "system": system,
            "messages": [{"role": "user", "content": prompt}]})
        return "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")

    def _call_openai(self, system, prompt, max_tokens):
        base = os.environ.get("CRUCIBLE_BASE_URL", "https://api.openai.com").rstrip("/")
        data = self._post(f"{base}/v1/chat/completions", {
            "authorization": f"Bearer {self._key('OPENAI_API_KEY')}",
        }, {"model": self.model, "max_completion_tokens": max_tokens, "messages": [
            {"role": "system", "content": system}, {"role": "user", "content": prompt}]})
        return data["choices"][0]["message"]["content"]

    def _call_gemini(self, system, prompt, max_tokens):
        key = self._key("GEMINI_API_KEY")
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}"
               f":generateContent?key={key}")
        data = self._post(url, {}, {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": max_tokens}})
        return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])

    def _call_claude_code(self, system, prompt, max_tokens):
        """Non-interactive Claude Code: prompt on stdin, plain text on stdout.
        Tools are disabled so the model only writes text (the pipeline applies
        and validates everything itself)."""
        import shutil
        import subprocess

        exe = os.environ.get("CRUCIBLE_CLAUDE_BIN") or shutil.which("claude")
        if not exe:
            raise LLMError("claude CLI not found on PATH (install Claude Code and sign in)")
        cmd = [exe, "-p", "--output-format", "text", "--model", self.model,
               "--append-system-prompt", system, "--disallowedTools",
               "Bash,Edit,Write,MultiEdit,NotebookEdit,WebFetch,WebSearch"]
        proc = subprocess.run(cmd, input=prompt, text=True, capture_output=True, timeout=1800)
        if proc.returncode != 0 or not proc.stdout.strip():
            raise RuntimeError(f"claude CLI failed ({proc.returncode}): {proc.stderr[-500:]}")
        return proc.stdout


# ------------------------------------------------------------------ parsing
def extract_json(text: str):
    """Return the first JSON object/array in a model response (fenced or bare)."""
    m = re.search(r"```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```", text, re.S)
    candidate = m.group(1) if m else text[text.find("{") if "{" in text else 0:]
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        dec = json.JSONDecoder()
        for i, ch in enumerate(text):
            if ch in "[{":
                try:
                    return dec.raw_decode(text[i:])[0]
                except json.JSONDecodeError:
                    continue
    raise LLMError("model response did not contain valid JSON")


def extract_block(text: str, tag: str) -> str:
    """Return the content of <tag>...</tag> in a model response."""
    m = re.search(rf"<{tag}>\n?(.*?)\n?</{tag}>", text, re.S)
    if not m:
        raise LLMError(f"model response missing <{tag}> block")
    return m.group(1).strip("\n") + "\n"


def parse_edits(text: str) -> list[dict]:
    """Parse SEARCH/REPLACE edit blocks:

    <edit file="src/pkg/mod.py">
    <<<<<<< SEARCH
    exact old lines
    =======
    new lines
    >>>>>>> REPLACE
    </edit>
    """
    edits = []
    for m in re.finditer(r'<edit file="([^"]+)">\n(.*?)\n</edit>', text, re.S):
        path, body = m.group(1), m.group(2)
        for b in re.finditer(r"<<<<<<< SEARCH\n(.*?)=======\n(.*?)>>>>>>> REPLACE", body, re.S):
            edits.append({"file": path, "search": b.group(1), "replace": b.group(2)})
    if not edits:
        raise LLMError("model response contained no edit blocks")
    return edits
