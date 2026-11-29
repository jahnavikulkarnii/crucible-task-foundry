# Argument files (`@file` expansion)

The repository at `/app/click` is the source tree of **Click**, the Python command line toolkit. Long command lines (CI jobs, reproducible experiments, Windows' command-length limit) are commonly handled with *argument files*: `tool @build.args` reads further arguments from `build.args`. `argparse` offers this through `fromfile_prefix_chars`. Click has nothing equivalent. Add opt-in argument-file expansion.

## Public API

`click.Context` accepts a new keyword argument `args_file_prefix: str | None = None`, stored as `ctx.args_file_prefix`.

- `None` (the default) disables the feature. Behavior is unchanged.
- When it is not passed, a child context inherits the parent's value.
- An empty string or a non-string → `ValueError`.

Because it is a context setting, users enable it with `context_settings={"args_file_prefix": "@"}` on a command or group, or by passing `args_file_prefix="@"` as an extra keyword to `Command.main()` / `CliRunner.invoke()`.

## Expansion rules

Expansion happens once, on the **top-level** argument list, when the root context is created (`Command.make_context` with no parent), before any parsing. Subcommands therefore receive already-expanded arguments, and tokens are never expanded a second time by a subcommand. With prefix `P`:

1. A token `P<path>` (prefix followed by at least one character) is replaced, in place, by the arguments read from the file at `<path>`. Relative paths are resolved against the current working directory.
2. File format: UTF-8 text. Each line is stripped. Blank lines and lines whose first non-blank character is `#` are ignored. Every other line is split into arguments with POSIX shell rules (`shlex.split`), so quoting works: `--name 'Ada Lovelace'`.
3. Arguments read from a file are expanded again (nested argument files). Expanding a file that is already being expanded higher up the chain (a cycle, including a file that references itself) is an error. The same file may be referenced several times at the same level.
4. A token that starts with the prefix twice (`PP...`) is an escape. It becomes the token with one prefix removed (`@@handle` → `@handle`) and is not expanded.
5. A token equal to the bare prefix (`@`) is left unchanged.
6. Tokens after a literal `--` on the command line are left unchanged.
7. Non-string tokens are left unchanged.

## Errors

All errors are `click.UsageError`s (exit status 2) with these messages, where `{path!r}` is the path exactly as written after the prefix:

- unreadable or missing file: `Could not read argument file {path!r}: {reason}` (reason is the OS error text)
- quoting error on a line: `Invalid argument file {path!r}: {reason}`
- cycle: `Recursive argument file {path!r}.`

When the context uses `resilient_parsing` (shell completion), no error is raised. Problematic tokens are left unchanged (lines with quoting errors are skipped).

## Constraints

- `import click` must not import any additional modules at import time (`tests/test_imports.py` enforces this), so import helpers like `shlex` lazily.
- Do not add dependencies. All existing tests must keep passing.
