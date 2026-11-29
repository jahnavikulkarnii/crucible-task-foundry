"""Repository acquisition, commit pinning and upstream novelty lookups."""

from __future__ import annotations

import shutil
from pathlib import Path

from .config import Profile
from .util import StageLog, run


class Repo:
    """A pinned clone of the target repository at ``profile.base_commit``."""

    def __init__(self, profile: Profile, cache: Path, log: StageLog):
        self.p = profile
        self.root = cache / profile.slug
        self.log = log

    def ensure(self) -> Path:
        if not (self.root / ".git").exists():
            self.root.parent.mkdir(parents=True, exist_ok=True)
            self.log.event("repo", f"cloning {self.p.url}")
            run(["git", "clone", "-q", self.p.url, str(self.root)], check=True)
        run(["git", "fetch", "-q", "--tags", "origin"], cwd=self.root)
        tag_commit = run(["git", "rev-parse", f"{self.p.ref}^{{commit}}"], cwd=self.root).stdout.strip()
        if tag_commit and tag_commit != self.p.base_commit:
            raise RuntimeError(
                f"ref {self.p.ref} resolves to {tag_commit}, profile pins {self.p.base_commit}"
            )
        run(["git", "checkout", "-q", "--detach", self.p.base_commit], cwd=self.root, check=True)
        run(["git", "reset", "-q", "--hard"], cwd=self.root, check=True)
        run(["git", "clean", "-qfdx"], cwd=self.root, check=True)
        head = run(["git", "rev-parse", "HEAD"], cwd=self.root, check=True).stdout.strip()
        assert head == self.p.base_commit, head
        self.log.event("repo", "pinned base commit", commit=head, ref=self.p.ref)
        return self.root

    def upstream_head(self) -> str | None:
        """Latest commit on the default branch, used for 'not already upstream' checks."""
        proc = run(["git", "fetch", "-q", "origin", "HEAD"], cwd=self.root)
        if proc.returncode != 0:
            return None
        return run(["git", "rev-parse", "FETCH_HEAD"], cwd=self.root).stdout.strip() or None

    def grep_count(self, rev: str, pattern: str, paths: list[str]) -> int:
        proc = run(["git", "grep", "-l", "-F", "-e", pattern, rev, "--", *paths], cwd=self.root)
        return len([line for line in proc.stdout.splitlines() if line.strip()])

    def export_tree(self, dest: Path) -> Path:
        """Copy the working tree (without .git) into ``dest`` for sandboxed edits."""
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(self.root, dest, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.egg-info"))
        run(["git", "init", "-q"], cwd=dest, check=True)
        run(["git", "add", "-A"], cwd=dest, check=True)
        run(["git", "-c", "user.email=c@c", "-c", "user.name=crucible", "commit", "-qm", "base"],
            cwd=dest, check=True)
        return dest
