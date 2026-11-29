"""Repository profiles: the only repo-specific input to the pipeline."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Profile:
    path: Path
    repo_name: str
    url: str
    ref: str
    base_commit: str
    license: str
    license_url: str
    language: str
    source_dirs: list[str]
    test_dir: str
    base_image: str
    python: str
    test_framework: str
    test_deps: list[str]
    install: str
    workdir: str
    gen: dict = field(default_factory=dict)

    @property
    def slug(self) -> str:
        return self.repo_name.split("/")[-1]

    @classmethod
    def load(cls, path: str | Path) -> "Profile":
        path = Path(path)
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        r, rt = data["repo"], data["runtime"]
        commit = r["base_commit"]
        if len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit):
            raise ValueError("base_commit must be a full 40-character lowercase SHA-1")
        if rt.get("test_framework") != "pytest":
            raise NotImplementedError(
                "This release ships the pytest runner adapter; profiles for vitest "
                "(zod) and ctest (jsoncpp) plug into crucible.sandbox.RUNNERS."
            )
        return cls(
            path=path, repo_name=r["name"], url=r["url"], ref=r["ref"],
            base_commit=commit, license=r["license"], license_url=r["license_url"],
            language=r["language"], source_dirs=list(r["source_dirs"]),
            test_dir=r["test_dir"], base_image=rt["base_image"], python=rt["python"],
            test_framework=rt["test_framework"], test_deps=list(rt["test_deps"]),
            install=rt["install"], workdir=rt["workdir"], gen=dict(data.get("generation", {})),
        )
