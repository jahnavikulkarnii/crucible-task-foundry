# Crucible validation report

Repository **pallets/click** at `8.5.1`, commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`. Crucible 1.0.0, model mode `replay` (claude-opus-5-5).

Baseline suite at base commit: `{'passed': 2434, 'xfailed': 1, 'skipped': 24}`

## 1. Ideation, novelty and diversity

8 candidates proposed, 2 rejected by the novelty gate, 5 selected for maximal diversity.

| candidate | axis | novelty verdict |
|---|---|---|
| `duration-type` | value conversion | novel - **selected** |
| `option-constraints` | cross-parameter rules | novel - **selected** |
| `option-help-groups` | help rendering | novel - **selected** |
| `command-aliases` | command resolution | novel - **selected** |
| `args-files` | argv pre-processing | novel - **selected** |
| `command-typo-suggestions` | error messages | behaviour probe already passes at base commit (feature exists) |
| `option-deprecation-notice` | deprecation | identifier 'deprecated' already present at cf19179e8e |
| `mutually-exclusive-option-groups` | cross-parameter rules | novel - not selected (diversity) |

Pairwise similarity of selected tasks (Jaccard over behaviour keywords, identifiers and touched modules; lower = more distinct):

| | files | constraints | type | aliases | help-groups |
|---|---|---|---|---|---|
| files | - | 0.08 | 0.04 | 0.01 | 0.04 |
| constraints | 0.08 | - | 0.01 | 0.04 | 0.09 |
| type | 0.04 | 0.01 | - | 0.00 | 0.01 |
| aliases | 0.01 | 0.04 | 0.00 | - | 0.12 |
| help-groups | 0.04 | 0.09 | 0.01 | 0.12 | - |

## 2. Per-task quality gates (local sandbox)

| task | f2p | p2p | guards | regressions | flaky | mutation score | gates |
|---|---|---|---|---|---|---|---|
| `args-files` | 23 | 2435 | 1 | 0 | 0 | 61/61 = 1.0 | 9/9 |
| `option-constraints` | 21 | 2434 | 0 | 0 | 0 | 52/56 = 0.9286 | 9/9 |
| `duration-type` | 42 | 2434 | 0 | 0 | 0 | 78/80 = 0.975 | 9/9 |
| `command-aliases` | 26 | 2434 | 0 | 0 | 0 | 55/59 = 0.9322 | 9/9 |
| `option-help-groups` | 15 | 2434 | 0 | 0 | 0 | 18/18 = 1.0 | 9/9 |

## 3. Harbor validation matrix (Docker, Harbor CLI 0.25)

Required by the brief: `nop` -> 0.0 and `oracle` -> 1.0. Crucible adds `tamper` and `regress` (reward-hacking red team, expected 0.0) and `partial` (one patched function broken, expected exactly the measured share of passing feature tests).

| task | nop (exp 0.0) | oracle (exp 1.0) | tamper (exp 0.0) | regress (exp 0.0) | partial (exp share) |
|---|---|---|---|---|---|
| `click-args-files` | 0.0 PASS | 1.0 PASS | 0.0 PASS | 0.0 PASS | 0.043478 (exp 0.043478) PASS |
| `click-command-aliases` | 0.0 PASS | 1.0 PASS | 0.0 PASS | 0.0 PASS | - |
| `click-duration-type` | 0.0 PASS | 1.0 PASS | 0.0 PASS | 0.0 PASS | 0.190476 (exp 0.190476) PASS |
| `click-option-constraints` | 0.0 PASS | 1.0 PASS | 0.0 PASS | 0.0 PASS | 0.571429 (exp 0.571429) PASS |
| `click-option-help-groups` | 0.0 PASS | 1.0 PASS | 0.0 PASS | 0.0 PASS | - |

**23/23 cells match the expected reward.**

## 4. Partial-credit probes

| task | broken function | feature tests still passing | expected reward |
|---|---|---|---|
| `args-files` | `src/click/core.py:2907` `_expand_args_files()` | 1/23 | 0.043478 |
| `option-constraints` | `src/click/core.py:1415` `hint()` | 12/21 | 0.571429 |
| `duration-type` | `src/click/types.py:661` `_parse()` | 8/42 | 0.190476 |
| `command-aliases` | none found | - | - |
| `option-help-groups` | none found | - | - |

## 5. Surviving mutants (honest failure cases)

- `args-files`: 0 survivor(s)
- `option-constraints`: 4 survivor(s): core.py:1428 const, core.py:3087 const, core.py:3089 const, core.py:3095 const
- `duration-type`: 2 survivor(s): types.py:659 return_none, types.py:669 const
- `command-aliases`: 4 survivor(s): core.py:1831 const, core.py:1845 const, core.py:2020 return_none, core.py:2186 boolop
- `option-help-groups`: 0 survivor(s)
