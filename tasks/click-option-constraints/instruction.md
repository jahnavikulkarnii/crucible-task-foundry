# Declarative option constraints: `conflicts_with` and `requires`

The repository at `/app/click` is the source tree of **Click**, the Python command line toolkit. Many CLIs have options that must not be combined (`--json` vs `--csv`) or that only make sense together (`--output` only with `--json`). Click users currently enforce these rules by hand inside callbacks, with inconsistent error messages. Add first-class, declarative cross-option constraints to `click.Option`.

## Public API

`click.Option` (and therefore `@click.option`) accepts two new keyword arguments:

```python
click.Option(param_decls, ..., conflicts_with=None, requires=None)
```

- Each accepts `None`, a single parameter **name** as a string, or a sequence of names. Names are the Python identifiers that parameters are stored under in `ctx.params` (for example `as_json` for `@click.option("--json", "as_json")`, or `path` for `@click.argument("path")`).
- After construction the values are available as `option.conflicts_with` and `option.requires`, always normalized to a `tuple` of strings (empty tuple when not given).

Constructor validation (raise immediately):

- An option that lists **its own name** in either argument → `TypeError` whose message contains the word `itself`.
- A name that appears in **both** `conflicts_with` and `requires` → `TypeError` whose message contains the word `both`.
- Non-string entries → `TypeError`.

## Semantics

A parameter counts as **provided** when its value came from the command line, an environment variable, or an interactive prompt. Values that come from a parameter default or from `default_map` do **not** count. (See `click.core.ParameterSource`.) A flag given in its negative form (`--no-color`) counts as provided.

After all of a command's parameters have been parsed, and before the command callback runs:

1. For every option that is provided, and for each name in its `conflicts_with`, if that other parameter is also provided, fail with a usage error:
   `{option} cannot be used together with {other}.`
2. For every option that is provided, and for each name in its `requires`, if that other parameter is **not** provided, fail with a usage error:
   `{option} requires {other}.`

Details:

- `requires` is directional. `conflicts_with` only needs to be declared on one side, but the error is triggered whatever order the user typed the options in.
- Options are checked in the command's parameter order. For each option, all of its conflicts are checked before its requirements, and names are checked in the order they were declared. Only the first violation is reported.
- `{option}` and `{other}` are quoted display names. For an option, use its **first** declared flag in single quotes (`'--json'`, `'--color'` for `--color/--no-color`, `'--output'` for `"--output", "-o"`). For an argument, use the upper-cased parameter name in single quotes (`'PATH'`).
- Errors are `click.UsageError`s, so the program exits with status 2 and shows the usual usage/help hint.
- If a constraint references a name that is not a parameter of the command, raise `TypeError` (mentioning the unknown name) when the command parses its arguments.
- When the context uses `resilient_parsing` (used for shell completion), constraints are not enforced.
- Constraints work the same for commands inside groups.

## Constraints

- Keep `Option.to_info_dict()` output unchanged.
- Do not add dependencies. All existing tests must keep passing.
