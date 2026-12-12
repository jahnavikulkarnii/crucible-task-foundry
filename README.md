# Crucible: a self-validating feature-task foundry for Harbor

**Innodata AI Hackathon · Track 1: Coding Task Factory · Team Interstellar (solo: Jahnavi Suraj Kulkarni)**

Crucible turns one pinned commit of a real repository into **realistic feature-development tasks** in the **Harbor 0.25** format. Each task ships with **measured**, not declared, `fail_to_pass`/`pass_to_pass` lists. Every task also has to survive three checks before it is packaged: mutation testing, an anti-reward-hacking red team, and the Harbor validation matrix.

| | |
|---|---|
| Repository | [`pallets/click`](https://github.com/pallets/click) (Python, pytest) |
| Base commit | release `8.5.1` → `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` |
| Tasks | 5 feature tasks, one per interaction axis (see below) |
| Hidden feature tests | 127 fail→pass, plus 2,434 pass→pass regression tests per task |
| Harbor matrix | nop = 0.0 and oracle = 1.0 for all 5 tasks · red-team tamper/regress = 0.0 · partial-credit cells = exact expected share (23/23 cells, see `validation/REPORT.md`) |
| Mutation score | mean 0.967 over 274 spec-aware mutants |
| Generation time | ~10 min end-to-end on a laptop (replay mode, incl. mutation testing) |

## The five tasks

| Task | Axis | What the agent must build | f2p | Mutation |
|---|---|---|---|---|
| `click-duration-type` | value conversion | `click.Duration`: `"1h30m"`, `"1.5d"`, `"250ms"` → `timedelta`, ordered units, bounds, exact errors | 42 | 0.975 |
| `click-option-constraints` | cross-parameter rules | `conflicts_with=` / `requires=` on options, driven by `ParameterSource` (defaults never trigger) | 21 | 0.929 |
| `click-option-help-groups` | help rendering | `help_group=` → named `--help` sections, ordered by first appearance, before `Commands:` | 15 | 1.000 |
| `click-command-aliases` | command resolution | `aliases=` on commands: canonical `info_name`, help label `list (ls, l)`, collision rules, chain mode | 26 | 0.932 |
| `click-args-files` | argv pre-processing | opt-in `@file` expansion: shlex quoting, comments, nesting with cycle detection, `@@` escape, `--` | 23 | 1.000 |

Each feature was checked to be absent at the base commit **and** on upstream `main` (`git grep` on its identifiers, plus an executable behaviour probe that must fail at base).

## Quick start (clean machine)

Requirements: Docker running, Python ≥ 3.11, Git, internet access for the Docker build.

```bash
git clone https://github.com/jahnavikulkarnii/crucible-task-foundry crucible && cd crucible
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e . "harbor==0.25.*"

# 1. Regenerate all 5 tasks + evidence deterministically (no API key needed)
crucible generate --llm replay

# 2. Run the Harbor validation matrix (nop, oracle, tamper, regress) on every task
crucible matrix
#    or just the two required cells for one task:
harbor run -p tasks/click-duration-type -a nop    -k 1 -o runs --no-delete -y   # expect 0.0
harbor run -p tasks/click-duration-type -a oracle -k 1 -o runs --no-delete -y   # expect 1.0

# 3. Generate NEW tasks with a live model (keys only via environment variables)
export ANTHROPIC_API_KEY=...            # or CRUCIBLE_PROVIDER=openai|gemini + its key
# or, with no API key, a signed-in Claude Code CLI:  export CRUCIBLE_PROVIDER=claude-code
crucible generate --llm record --out runs/live --cassettes runs/live/cassettes [--tasks 5]
```

**Standardized container** (pipeline only; the Harbor matrix uses the host's Docker):

```bash
docker build -t crucible .
docker run --rm -v "$PWD/out:/out" crucible      # regenerates the 5 tasks into ./out (byte-identical to tasks/)
```

Windows: use WSL2 (Ubuntu) with Docker Desktop's WSL integration.

`scripts/validate_all.sh` runs steps 1 and 2 and prints the report. `pytest selftests` runs Crucible's own unit tests (11 tests).

## How it works

```
profile.toml ─► 1 Repo intelligence ─► 2 Ideation ─► 3 Novelty proof ─► 4 Diversity selection
                 pin commit, AST API      grounded       identifiers absent    greedy max-min over
                 map, green baseline      candidates     at base + upstream,   behaviour/identifier/
                                                         probe FAILS at base   module overlap
        ┌───────────────────────────────────────────────────────────────────────────┘
        ▼
  5 Spec-first generation ─► 6 Empirical classification ─► 7 Mutation testing ─► 8 Quality gates
    spec → solution (exact      f2p/p2p measured in a          spec-aware AST mutants   leakage, API coverage,
    SEARCH/REPLACE edits) →     sandbox; flake reruns;         on patched lines; weak   hermeticity, f2p ≥ 8,
    tests from SPEC ONLY        repair loop on failures        tests auto-hardened      mutation ≥ 0.80
        ┌───────────────────────────────────────────────────────────────────────────┘
        ▼
  9 Harbor packaging ─► 10 Harbor matrix: nop 0.0 · oracle 1.0 · tamper 0.0 · regress 0.0 · partial = share ─► REPORT.md
```

Full design rationale, model declaration and failure analysis: [`docs/TECHNICAL.md`](docs/TECHNICAL.md).

## Task package layout (Harbor 0.25)

`tasks/manifest.json` lists every task with its starting commit. Each task folder also has a `README.md`.

```
tasks/click-duration-type/
├── instruction.md              # the only thing the agent sees
├── README.md                   # summary: starting commit, axis, counts, how to validate
├── task.toml                   # repo, base_commit (40 chars), license, provenance, metrics
├── environment/Dockerfile      # fetches exactly base_commit, installs, proves baseline green
├── solution/solve.sh           # oracle: git apply
├── solution/duration-type.patch
└── tests/
    ├── test.sh                 # verifier → /logs/verifier/reward.txt
    ├── grade.py                # reward rules + anti-tamper restore
    ├── fail_to_pass.json       # measured
    ├── pass_to_pass.json       # measured
    ├── grading.json
    ├── feature/test_crucible_duration_type.py   # hidden feature tests
    ├── regression/             # pristine copy of click's own test suite
    └── runtime/crucible_outcomes.py             # same outcome plugin the pipeline used
```

**Reward**: any regression → `0.0`; all feature tests pass → `1.0`; otherwise the fraction of feature tests that pass; environment crash → no reward file, so the reward is `null`.

## Repository map

| Path | Contents |
|---|---|
| `crucible/` | pipeline source (`cli`, `repo`, `index`, `ideate`, `generate`, `validate`, `mutate`, `partial`, `gates`, `package`, `harbor_matrix`, `agents`, `report`) |
| `Dockerfile` | standardized container that runs the pipeline |
| `selftests/` | unit tests (reward rules, mutation, gates, packaging) + live-mode harness (mock API / fake CLI) |
| `crucible/prompts/` | every prompt the model receives |
| `profiles/click.toml` | the only repo-specific input |
| `cassettes/click/` | recorded model responses for deterministic replay |
| `tasks/` | the 5 generated Harbor task packages (sample outputs) |
| `validation/` | evidence: `REPORT.md`, `metrics.json`, Harbor run logs, mutation reports, gate results, event log |
| `docs/` | technical write-up |

## Models and agents used (declaration)

- **Generation model:** Claude Opus 5.5 (`claude-opus-5-5`, Anthropic). It wrote the ideation candidates, specifications, reference solutions, hidden tests and hardening responses for the five shipped tasks. It was used through an interactive Claude session, and its outputs are stored as cassettes (`cassettes/click/`). `--llm replay` reproduces the shipped tasks from them. `--llm live|record` sends the same prompts to Anthropic, OpenAI or Gemini APIs, or to the Claude Code CLI.
- **Coding assistant:** Claude (Anthropic) was also used as a coding assistant to help write the pipeline source code.
- No other models or agents were used. Harbor's built-in `nop`/`oracle` agents and Crucible's own `SaboteurAgent` are used for validation only.

## License

Crucible: MIT. Generated tasks embed code and tests from `pallets/click` (BSD-3-Clause, recorded in every `task.toml`).
