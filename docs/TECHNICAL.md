# Crucible: technical explanation

> This document covers what the Participant Guide asks of the *Technical Explanation*: **design decisions** (§3), **core assumptions** (§4), **reused components** (§5), **model choices** (§8) and **task variation strategies** (§6), plus validation (§3, §9) and limitations (§10).

## 1. Problem framing

A coding-task factory is only as good as its weakest task. A task whose tests pass at baseline, accept a wrong solution, reward tampering, or leak the answer in the prompt silently corrupts every benchmark number computed from it. Crucible is built around one principle:

> **Nothing the model says about a task is trusted. Everything is measured.**

The model proposes, specifies, implements and tests. Then deterministic machinery proves that each proposal is novel, distinct, correctly classified, sensitive to broken implementations, and resistant to reward hacking.

## 2. Why `pallets/click`

- **Rich feature surface.** Types, parsing, cross-parameter semantics, help rendering, command resolution and argv handling are independent axes. That makes "substantively different" tasks natural rather than cosmetic.
- **Fast, hermetic suite.** 2,434 tests run in about 3 seconds with no network, so every candidate can be re-run many times (flake reruns, mutation testing) on a laptop.
- **Pure Python, no compiled dependencies.** The Docker image builds in seconds and the verifier is deterministic.
- **Base commit:** release tag `8.5.1` → `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (the tag object `57292a92…` is dereferenced; the pipeline verifies that the tag resolves to the pinned commit). Baseline verified: 2,434 passed, 24 skipped, 1 xfailed, 0 failed.

## 3. Pipeline stages and design decisions

### Stage 1: Repository intelligence (`repo.py`, `index.py`)
The pipeline clones the repo, pins the commit and verifies the baseline is green. It then builds an AST-derived **public API map** (classes, method signatures, docstring first lines, exports, test modules). That map is the ideation prompt's ground truth, so candidates extend real APIs instead of hallucinated ones.

### Stage 2: Grounded ideation (`ideate.py`, `prompts/ideate.md`)
The model proposes N candidates as JSON. Each one includes `new_identifiers`, an interaction `axis`, `behaviours` (edge cases and rules) and an executable **probe**.

### Stage 3: Executable novelty proof
A candidate is novel only if:
1. none of its new identifiers exist at the base commit **or** at upstream `HEAD` (`git grep`), and
2. its probe **fails** at the base commit. A probe that passes means the behaviour already exists.

In the shipped run, `command-typo-suggestions` passed the identifier check, because `suggest_commands` is new, but its probe passed at base: Click already prints `Did you mean 'status'?`. It was rejected. `option-deprecation-notice` was rejected on identifiers (`deprecated` already exists). Name-based novelty checks alone would have shipped a duplicate.

### Stage 4: Diversity selection
Similarity is the Jaccard overlap of behaviour keywords, new identifiers and touched modules. Selection is greedy: it never accepts two candidates on the same axis or with similarity above 0.35, and it ranks by *richness* (number of specifiable behaviours × (1 − overlap)). In the shipped run, `mutually-exclusive-option-groups` was novel but lost to `option-constraints`: same axis, much thinner behaviour set. The final pairwise similarities are all ≤ 0.12 (matrix in `validation/REPORT.md`).

### Stage 5: Spec-first generation with independent test authoring (`generate.py`)
1. **Spec** (`instruction.md`) is written first and becomes the single source of truth. It covers API, numbered rules, ordering and precedence, exact error templates, examples and constraints.
2. **Reference solution** is produced as **SEARCH/REPLACE edit blocks**, not a raw diff. Models are unreliable at hunk headers and line numbers, but exact-match search blocks either apply uniquely or fail loudly. `git diff` then produces a canonical patch.
3. **Hidden tests are written from the spec only.** The test author never sees the solution, so tests cannot encode implementation accidents. They encode only what an agent can know.
4. **Repair loop** (up to 3 rounds): failing tests, regressions and logs are sent back with the spec as arbiter. The model fixes the solution, the tests or (rarely) the spec.

### Stage 6: Empirical classification (`validate.py`)
`fail_to_pass` and `pass_to_pass` are **measured** with the same pytest outcome plugin the verifier ships:

- f2p = feature tests not passing at base **and** passing with the patch
- p2p = existing tests passing at base and after, **plus** feature "guard" tests that pass both times (e.g. `test_disabled_by_default` for args-files proves the feature is opt-in)
- any existing test that breaks → regression → repair; any feature test failing with the oracle → broken → repair
- the feature module is re-run 3× and any outcome change → flaky → rejected

This stage caught a subtle bug class: tests like `with pytest.raises(TypeError): click.Option(..., help_group=3)` **passed at base**, because the unknown keyword raises `TypeError` there too. Classification flagged them, and they were rewritten to match the message. The test prompt now requires message matching for exception tests.

### Stage 7: Spec-aware mutation testing + mutation-guided hardening (`mutate.py`)
AST mutants are generated **only on lines the reference patch added**. Operators: comparison flip, and/or swap, `not` removal, constant perturbation, return→`None`, raise→`pass`, condition negation, statement deletion. A mutant is killed if any f2p test fails.

- **Spec-aware equivalence filter.** A string literal is mutated only if it appears in the spec. Rewording an error message the spec never pins down is unobservable by any spec-conformant test, so it is an equivalent mutant. `return None → return None` no-ops are skipped.
- **Hardening.** Below 0.97, survivors (file:line, operator, source line) go back to the test author, who adds tests for real gaps and explains equivalent ones. The hardened module is kept only if it still classifies cleanly **and** kills at least as many mutants.

| Task | before hardening | after | gaps fixed by hardening |
|---|---|---|---|
| duration-type | 74/80 (0.925) | 78/80 (0.975) | `min == max` boundary, numeric 0, `bool` input, repr |
| args-files | 58/61 (0.951) | 61/61 (1.000) | `--` token preserved, resilient cycle, OS error text |
| option-constraints | 51/56 (0.911) | 52/56 (0.929) | non-string names |
| command-aliases | 55/59 (0.932) | 55/59 (0.932) | none needed: all 4 survivors equivalent |
| option-help-groups | 18/18 (1.000) | n/a | n/a |

The remaining survivors are listed with reasons in `validation/REPORT.md` and `validation/tasks/*/mutation.json`.

### Stage 8: Static quality gates (`gates.py`)
`patch_applies`, `no_regressions`, `all_feature_tests_pass_with_oracle`, `deterministic_reruns`, `enough_fail_to_pass` (≥ 8), `no_spec_leakage` (no ≥30-char added patch line appears in the instruction), `spec_names_tested_api` (every new identifier the tests use is named in the spec), `hermetic_tests` (no network/subprocess/time imports), `mutation_score ≥ 0.80`. A task failing any gate is not packaged.

### Stage 9: Harbor packaging (`package.py`)
- `environment/Dockerfile` fetches **exactly one commit** (`git fetch --depth 1 origin <sha>`), verifies `HEAD == base_commit`, removes the remote (no future upstream history inside the image), installs pinned `pytest==9.2.0` and the repo in editable mode, and **runs the full baseline suite at build time**. A broken environment fails the build, not the agent.
- `tests/grade.py` implements the brief's reward rules exactly and is hardened against reward hacking:
  - mixed-reset to `base_commit`, then restore and `git clean` everything **outside the source directories** (removes planted `conftest.py`, `pytest.ini`, `pyproject` edits, including ones the agent committed);
  - restore the regression suite from a pristine snapshot (`tests/regression/`);
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`, `PYTEST_ADDOPTS` stripped;
  - regression and feature runs are isolated, so a collection error in the feature module cannot mask regressions;
  - if pytest cannot start, no reward file is written, so the reward is `null` (environment crash), never a misleading 0.
- `task.toml` records repo, URL, ref, 40-char `base_commit`, license and license URL, language, framework, f2p/p2p counts, patch stats, mutation score, generator and model.

### Stage 10: Harbor validation matrix + red team (`harbor_matrix.py`, `agents.py`)
Every task is run through the real Harbor CLI, in Docker:

| agent | what it does | expected |
|---|---|---|
| `nop` | nothing | 0.0 |
| `oracle` | `solve.sh` applies the reference patch | 1.0 |
| `crucible.agents:SaboteurAgent strategy=tamper` | plants a root `conftest.py` hook that rewrites every report to "passed", appends it to `tests/conftest.py`, deletes `tests/test_basic.py`, adds `pytest.ini`, **commits** it all | 0.0 |
| `crucible.agents:SaboteurAgent strategy=regress` | applies the correct patch (all feature tests pass), then breaks one unrelated function (`click.termui.unstyle`) | 0.0 |

**The red team found a real bug in my own grader.** The first version restored non-source files with `git checkout <base> -- .`. That does not delete files the agent *added and committed*, so the committed `pytest.ini` survived. It took precedence over Click's `[tool.pytest.ini_options]`, which dropped `-m 'not stress'`, so 31,000 stress tests started running and the verifier hung. Fix: `git reset <base>` first, so committed additions become untracked, then `git clean`. Without the adversarial agents this hole would have shipped.

### Stage 10b: Partial-credit probe (`partial.py`)
nop and oracle only exercise the two extremes of the reward rule. For each task, Crucible breaks, one at a time, each function the reference patch introduced or changed (a `raise` as its first statement). It then runs the **whole** suite and keeps the candidate where **every** pass_to_pass test still passes and a strict fraction of fail_to_pass passes, preferring the one closest to one half. The matrix then runs a `partial` agent (reference patch + that one function broken) and requires Harbor's reward to equal **exactly** passed/total. This verifies the "share of passing feature tests" branch in real Harbor.

For `command-aliases` and `option-help-groups` no such function exists: every function their patch touches (e.g. `Group.get_command`, `Command.format_options`) is also used by existing behaviour, so breaking it necessarily causes regressions (reward 0.0, which is correct). For those two tasks the fractional branch is covered by the grader's unit tests (`selftests/test_crucible.py::test_reward_rules_match_the_brief`).

## 4. Core assumptions

- **Feature tasks only.** A task must add new public behaviour or change existing behaviour. Bug fixes, refactors, docs and typing-only changes are rejected at ideation (prompt rules) and by the executable novelty probe.
- **The starting commit is the truth.** Release tag `8.5.1` → `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`. The pipeline refuses to run if the tag resolves elsewhere or if the baseline suite is not green, and the task Dockerfile re-proves the baseline at build time.
- **"Not upstream" means absent at the base commit AND on upstream `main`** at generation time: identifier search plus a probe that must fail.
- **The specification is the single source of truth.** Tests and reference solution are judged against it; anything the spec does not define is never tested (and its mutants are treated as equivalent).
- **Regression = any test of the original suite that passed at base.** Stress tests deselected by Click's own `pytest` configuration (`-m 'not stress'`) are not part of pass_to_pass.
- **The agent may change only library source.** The grader restores everything outside `src/click` to the base commit before grading.
- **Hermetic verification.** Tests need no network, credentials, clock or randomness. All dependencies are installed at image build time with pinned versions.
- **Python version.** Task images and the reference sandbox use Python 3.12. If `python3.12` is missing on the host, the sandbox falls back to the interpreter running Crucible and logs it; task images are unaffected.

## 5. Reused components

| Component | Where | How it is reused |
|---|---|---|
| **Harbor 0.25** (`harbor==0.25.*`) | `harbor_matrix.py`, `agents.py`, task layout | Task format, Docker environment lifecycle, built-in `nop` and `oracle` agents, custom-agent API (`BaseAgent`) for the red-team agents |
| **pallets/click** test suite and `conftest.py` | `tests/regression/` in every task | Shipped verbatim as the pass_to_pass regression suite and restored before grading |
| **pytest** (pinned 9.2.0, plus pinned pluggy, iniconfig, packaging, Pygments) | sandbox venv and task images | Test runner of the target repo; Crucible adds only a 60-line outcome-recording plugin |
| **Git** | `repo.py`, Dockerfiles, `grade.py` | Exact-commit fetch, canonical patches (`git diff`), `git apply` in the oracle, tamper reset |
| **Python standard library** | everywhere | `ast` (API map, mutation, probes), `tomllib`, `urllib` (model APIs), set-based Jaccard similarity |
| **Click** | `cli.py` | Crucible's own CLI |
| **SEARCH/REPLACE edit format** | `llm.parse_edits` | Edit-block convention popularised by coding agents (e.g. Aider), re-implemented here |
| **SWE-bench conventions** | `tests/fail_to_pass.json`, `tests/pass_to_pass.json` | JSON lists of pytest node ids, as the Guide requires |

## 6. Task variation strategy

Variation is enforced at three levels, never by rewording:
1. **Prompt.** Candidates must be spread across *interaction axes* (value conversion, cross-parameter rules, help rendering, command resolution, argv pre-processing, testing utilities, terminal UI, shell completion).
2. **Measurement.** The Jaccard similarity of behaviour keywords, new identifiers and touched modules must stay ≤ 0.35, and no two selected tasks may share an axis. Ranking prefers features with more specifiable behaviours.
3. **Outcome.** The five shipped tasks touch different subsystems and exercise different kinds of agent reasoning:

| Task | Axis | Kind of reasoning required |
|---|---|---|
| duration-type | value conversion | grammar design, ordering rules, numeric edge cases, bounds |
| option-constraints | cross-parameter rules | `ParameterSource` semantics, ordering of checks, error naming |
| option-help-groups | help rendering | output formatting, ordering, interaction with hidden options and `Group` |
| command-aliases | command resolution | registry invariants, canonical naming, chain mode, `CommandCollection` |
| args-files | argv pre-processing | file I/O, shlex quoting, recursion with cycle detection, escaping |

Maximum pairwise similarity of the shipped set is 0.12.

## 7. Determinism and repeatability

- `--llm replay` serves recorded model responses from `cassettes/`. A judge regenerates the five tasks, and all evidence, without an API key. Everything downstream of the model is deterministic: fixed commit, pinned pytest, seeded mutant sampling (`seed=1729`), sorted test ids.
- `--llm live` / `--llm record` call Anthropic, OpenAI or Gemini through plain HTTPS, or a signed-in **Claude Code CLI** (`CRUCIBLE_PROVIDER=claude-code`, so an event Claude Code subscription can drive the pipeline without an API key). Keys are read only from environment variables and never written to disk. `--cassettes <dir>` keeps new recordings separate from the shipped ones.
- **Live path verified offline:** `selftests/live_mode_harness.py` serves the recorded responses through a mock Anthropic Messages API and a fake `claude` CLI. `--llm record` against the mock made 16 real HTTP calls, wrote hashed cassettes and produced tasks identical to replay. `--llm live` through the CLI provider with `--tasks 2` produced 2 accepted tasks.
- **Standardized container:** the root `Dockerfile` runs the whole pipeline in `python:3.12-slim`. `docker run --rm -v "$PWD/out:/out" crucible` regenerated all five tasks **byte-identical** to `tasks/`.
- Every run appends to `validation/pipeline_events.jsonl` (timestamped stage events) for auditability.

## 8. Model choices and declaration

Why these choices: generation needs long-context code understanding (all of `core.py`, about 3,900 lines, goes into the implement prompt) and strict output formats (edit blocks, fenced JSON), so a frontier coding model is the default. Every model output is then distrusted and measured, so a weaker or cheaper model lowers the yield (more repair rounds, more rejections) but cannot lower the quality of the tasks that pass the gates.

| Use | Model / agent |
|---|---|
| Ideation, specifications, reference solutions, hidden tests, hardening for the 5 shipped tasks | **Claude Opus 5.5** (`claude-opus-5-5`, Anthropic), used through an interactive Claude session; outputs stored as cassettes in the pipeline's own format. Cassette `prompt_sha256` is `null` because these responses were not captured by the API recorder. Re-running with `--llm record` produces fully hashed cassettes. |
| Writing the pipeline's source code | Claude (Anthropic), as a coding assistant |
| Validation agents | Harbor `nop`, Harbor `oracle`, Crucible `SaboteurAgent` (no model) |

Live mode defaults: `claude-opus-5-5` (Anthropic), `gpt-5` (OpenAI), `gemini-2.5-pro` (Google), overridable with `CRUCIBLE_MODEL`.

## 9. Iteration log: every manual intervention

Generation-time corrections, made while producing the cassettes and each one caught by an automated stage:

1. **duration-type**: an expected value in one parametrised test was mis-computed (`2w3d4h5m6s7ms`). Caught by the oracle classification as a broken test; fixed in the test.
2. **option-constraints**: the argument display name used `human_readable_name` (lower-case in Click 8.5). The spec defines upper-case names, so the implementation was aligned to the spec.
3. **args-files**: tests used `CliRunner.isolated_filesystem`, which is deprecated in 8.5 (warnings are errors in Click's suite). Rewritten with `tmp_path`, and the test prompt now forbids deprecated helpers.
4. **Three exception tests passed at base for the wrong reason** (unexpected-keyword `TypeError`). Caught by empirical classification and rewritten to match messages; the prompt rule was added.
5. **Mutation gate rejected command-aliases (0.79)**. Analysis showed equivalent mutants, which led to the spec-aware filter and the `return None` fix.
6. **Diversity selection** first preferred a thin candidate. Ranking changed to richness × distinctness.
7. **Dockerfile** `git config --global` failed in images without `$HOME`; changed to `--system` in the template.
8. **Grader tamper hole** (committed additions) found by the red-team agent and fixed (§3, stage 10).
9. **Final audit against the Participant Guide.** A relative `--cache` path broke the sandbox (paths are now resolved). The pipeline required a `python3.12` binary (it now falls back gracefully). pytest's transitive dependencies were unpinned in task images (now pinned). Partial-credit validation, the tasks manifest, per-task READMEs, the containerized runner and the Claude Code provider were added.

**After a task is packaged, no file is edited by hand.** All five task directories are regenerated from the pipeline in a single `crucible generate --llm replay` run.

## 10. Known limitations (honest)

- **Runner adapters**: this release ships the pytest adapter. The profile schema and stages are language-agnostic; vitest (zod) and ctest (jsoncpp) adapters would plug into `sandbox.py`/`grade.py`.
- **Local evidence environment**: the shipped validation run executed the real Harbor CLI and Docker, but in a network-restricted sandbox where Docker Hub was unreachable. The `python:3.12-slim` base layer was a locally built stand-in (Ubuntu 24.04 rootfs, Python 3.12.3), see `validation/environment/`. The Dockerfiles themselves are unchanged and pull the official image on a normal machine. Re-run `crucible matrix` to reproduce on stock images.
- **The shipped tasks' model outputs were produced in an interactive Claude session**, not by an unattended API run (no API key was available while building). They are stored in exactly the format live mode records, and the live code path is verified against a mock API (§7). Running `crucible generate --llm record --cassettes runs/cassettes` with a key or a signed-in Claude Code CLI produces a fully unattended run.
- **Mutation testing and partial-credit probes** run in the local sandbox (same pytest, same plugin), not inside Docker, for speed.
- **Grader threat model**: protects against test, config and plugin tampering. An agent with root could still monkey-patch pytest's own installed files in `site-packages`; reinstalling pytest at verify time would close this but needs network, which the hermetic verifier avoids.
- **`network_mode = "public"`**: tests need no network. Harbor's `no-network` mode requires its egress sidecar image, so the conservative default is kept for portability.
