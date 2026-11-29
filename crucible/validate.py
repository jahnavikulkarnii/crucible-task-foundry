"""Stage 3: empirical classification of tests (never trust the model's labels).

fail_to_pass and pass_to_pass are *measured*, not declared:

    base  = repository at base_commit + hidden feature tests
    after = base + reference patch

    fail_to_pass = feature tests      not passing at base AND passing after
    pass_to_pass = existing tests     passing at base AND after
                 + feature "guard" tests passing at base AND after
    broken       = feature tests not passing after          -> repair loop
    regressions  = existing tests passing at base, not after -> repair loop
    flaky        = any test whose outcome changes across reruns -> rejected
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .config import Profile
from .sandbox import Sandbox, apply_edits, reset_tree
from .util import StageLog


@dataclass
class Classification:
    f2p: list[str] = field(default_factory=list)
    p2p: list[str] = field(default_factory=list)
    p2p_feature_guards: list[str] = field(default_factory=list)
    broken: dict[str, str] = field(default_factory=dict)
    regressions: dict[str, str] = field(default_factory=dict)
    flaky: list[str] = field(default_factory=list)
    base_feature: dict[str, str] = field(default_factory=dict)
    after_feature: dict[str, str] = field(default_factory=dict)
    logs: dict[str, str] = field(default_factory=dict)
    edit_error: str | None = None

    @property
    def ok(self) -> bool:
        return (not self.edit_error and bool(self.f2p) and not self.broken
                and not self.regressions and not self.flaky)

    def summary(self) -> dict:
        return {"f2p": len(self.f2p), "p2p": len(self.p2p),
                "p2p_feature_guards": len(self.p2p_feature_guards),
                "broken": len(self.broken), "regressions": len(self.regressions),
                "flaky": len(self.flaky), "edit_error": self.edit_error}


def feature_test_relpath(profile: Profile, slug: str) -> str:
    return f"{profile.test_dir}/test_crucible_{slug.replace('-', '_')}.py"


def classify(profile: Profile, sandbox: Sandbox, tree: Path, slug: str, edits: list[dict],
             test_code: str, base_outcomes: dict[str, str], log: StageLog,
             reruns: int = 3) -> Classification:
    c = Classification()
    feat_rel = feature_test_relpath(profile, slug)
    reset_tree(tree)
    (tree / feat_rel).write_text(test_code, encoding="utf-8")

    base_feat = sandbox.pytest(tree, [feat_rel])
    c.base_feature = base_feat["outcomes"]

    try:
        apply_edits(tree, edits)
    except Exception as exc:  # EditError and friends
        c.edit_error = str(exc)
        return c

    reg = sandbox.pytest(tree, [profile.test_dir, "--ignore", feat_rel])
    feats = [sandbox.pytest(tree, [feat_rel]) for _ in range(max(1, reruns))]
    c.after_feature = feats[0]["outcomes"]
    c.logs = {"regression": reg["log"], "feature": feats[0]["log"],
              "feature_base": base_feat["log"]}

    # Flakiness: identical outcomes across reruns of the feature module.
    for other in feats[1:]:
        for nid, out in other["outcomes"].items():
            if c.after_feature.get(nid) != out and nid not in c.flaky:
                c.flaky.append(nid)

    for nid, out in c.after_feature.items():
        if out == "collection_error" or nid.endswith(".py"):
            c.broken[nid] = out
            continue
        if out != "passed":
            c.broken[nid] = out
        elif c.base_feature.get(nid) == "passed":
            c.p2p_feature_guards.append(nid)
        else:
            c.f2p.append(nid)

    after_reg = reg["outcomes"]
    for nid, out in base_outcomes.items():
        if out != "passed":
            continue
        if after_reg.get(nid) == "passed":
            c.p2p.append(nid)
        else:
            c.regressions[nid] = after_reg.get(nid, "missing")

    c.p2p = sorted(c.p2p) + sorted(c.p2p_feature_guards)
    c.f2p = sorted(c.f2p)
    log.event("classify", slug, **c.summary())
    return c
