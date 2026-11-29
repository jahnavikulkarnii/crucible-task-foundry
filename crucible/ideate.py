"""Stage 1: grounded ideation -> executable novelty proof -> diversity selection."""

from __future__ import annotations

import re
import textwrap
from pathlib import Path
from string import Template

from .config import Profile
from .llm import LLM, extract_json
from .repo import Repo
from .sandbox import Sandbox
from .util import PKG_DIR, StageLog, run

STOP = set("""a an and are as at be by can for from in into is it its of on or
that the their then this to via when with without which while will each any all
not no only so than user users value values option options command commands click
""".split())


def load_prompt(name: str, **kw) -> str:
    return Template((PKG_DIR / "prompts" / f"{name}.md").read_text()).substitute(**kw)


def _keywords(c: dict) -> set[str]:
    text = " ".join([c.get("title", ""), c.get("summary", ""), c.get("axis", ""),
                     " ".join(c.get("behaviours", []))]).lower()
    words = {w for w in re.findall(r"[a-z_][a-z_]{3,}", text) if w not in STOP}
    ids = {i.lower() for i in c.get("new_identifiers", [])}
    mods = {m.lower() for m in c.get("touched_modules", [])}
    return words | ids | {f"mod:{m}" for m in mods}


def similarity(a: dict, b: dict) -> float:
    ka, kb = _keywords(a), _keywords(b)
    return len(ka & kb) / max(1, len(ka | kb))


def novelty_check(c: dict, repo: Repo, sandbox: Sandbox, upstream: str | None,
                  profile: Profile, log: StageLog) -> tuple[bool, str]:
    """A candidate is novel only if (1) none of its new identifiers exist at the
    base commit or upstream HEAD and (2) its executable probe FAILS at base."""
    for ident in c.get("new_identifiers", []):
        token = re.split(r"[^A-Za-z0-9_]", ident.strip())[-1] or ident
        if len(token) < 4:
            continue
        for rev in [profile.base_commit] + ([upstream] if upstream else []):
            if repo.grep_count(rev, token, profile.source_dirs):
                return False, f"identifier {token!r} already present at {rev[:10]}"
    probe = c.get("probe")
    if probe:
        script = repo.root / ".crucible_probe.py"
        script.write_text(textwrap.dedent(probe))
        proc = run([str(sandbox.python), str(script)], cwd=repo.root,
                   env={"PYTHONPATH": str((repo.root / profile.source_dirs[0]).parent)}, timeout=120)
        script.unlink()
        if proc.returncode == 0:
            return False, "behaviour probe already passes at base commit (feature exists)"
    return True, "novel"


def select_diverse(cands: list[dict], k: int, max_sim: float) -> list[dict]:
    pool = sorted(cands, key=lambda c: -len(c.get("behaviours", [])))
    chosen: list[dict] = []
    while pool and len(chosen) < k:
        best, best_key = None, None
        for c in pool:
            worst = max((similarity(c, s) for s in chosen), default=0.0)
            axis_dup = any(c.get("axis") == s.get("axis") for s in chosen)
            # Prefer rich, fully specifiable features, discounted by overlap.
            richness = len(c.get("behaviours", [])) * (1.0 - worst)
            key = (worst > max_sim, axis_dup, -richness)
            if best_key is None or key < best_key:
                best, best_key = c, key
        if best_key[0]:
            break  # nothing left that is different enough
        chosen.append(best)
        pool.remove(best)
    return chosen


def ideate(profile: Profile, repo: Repo, sandbox: Sandbox, llm: LLM, repo_map: str,
           log: StageLog) -> dict:
    n = int(profile.gen.get("candidates", 10))
    k = int(profile.gen.get("tasks", 5))
    system = load_prompt("system", repo_name=profile.repo_name)
    prompt = load_prompt("ideate", n=n, repo_name=profile.repo_name,
                         base_commit=profile.base_commit, ref=profile.ref,
                         test_framework=profile.test_framework, repo_map=repo_map)
    raw = llm.complete("ideate", profile.slug, system, prompt)
    cands = extract_json(raw)
    log.event("ideate", "candidates proposed", n=len(cands))

    upstream = repo.upstream_head()
    novel, rejected = [], []
    for c in cands:
        ok, why = novelty_check(c, repo, sandbox, upstream, profile, log)
        (novel if ok else rejected).append({**c, "novelty": why})
        log.event("novelty", f"{c['slug']}: {why}", accepted=ok)

    chosen = select_diverse(novel, k, float(profile.gen.get("max_pairwise_similarity", 0.35)))
    matrix = {a["slug"]: {b["slug"]: round(similarity(a, b), 3) for b in chosen} for a in chosen}
    log.event("diversity", "selected", chosen=[c["slug"] for c in chosen])
    return {"candidates": cands, "rejected": rejected, "novel": novel, "selected": chosen,
            "similarity_matrix": matrix, "upstream_head": upstream}


def cassette_dir(cassette_root: Path, profile: Profile) -> Path:
    """Cassettes for one repository live in <cassette_root>/<repo slug>/."""
    return cassette_root / profile.slug
