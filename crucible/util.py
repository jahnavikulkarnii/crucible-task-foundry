"""Small shared helpers: logging, subprocess, hashing, JSON IO."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

PKG_DIR = Path(__file__).resolve().parent


class StageLog:
    """Append-only JSONL event log so every run leaves an auditable trail."""

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def event(self, stage: str, msg: str, **data: Any) -> None:
        rec = {"t": round(time.time(), 3), "stage": stage, "msg": msg, **data}
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, default=str) + "\n")
        extra = ""
        if data:
            short = {k: v for k, v in data.items() if not isinstance(v, (list, dict))}
            if short:
                extra = "  " + " ".join(f"{k}={v}" for k, v in short.items())
        print(f"[{stage:>9}] {msg}{extra}", file=sys.stderr, flush=True)


def run(cmd: list[str] | str, cwd: Path | None = None, env: dict | None = None,
        timeout: int | None = None, check: bool = False) -> subprocess.CompletedProcess:
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    proc = subprocess.run(
        cmd, cwd=cwd, env=full_env, timeout=timeout, text=True,
        capture_output=True, shell=isinstance(cmd, str),
    )
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"command failed ({proc.returncode}): {cmd}\n{proc.stdout[-4000:]}\n{proc.stderr[-4000:]}"
        )
    return proc


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=False) + "\n", encoding="utf-8")
