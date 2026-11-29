# Command aliases for groups

The repository at `/app/click` is the source tree of **Click**, the Python command line toolkit. Users of multi-command CLIs expect short aliases such as `ls` for `list` or `rm` for `remove`. Click only documents a "recipe" that requires subclassing `Group`. Add native alias support.

## Public API

`click.Command` (and therefore `@group.command(...)`, `@click.command(...)` and `click.Group`) accepts a new keyword argument `aliases`:

```python
@cli.command(aliases=["ls", "l"])
def list(): ...
```

- `aliases` is `None` or a sequence of strings. It is stored on `command.aliases` as a `tuple` (`()` when not given).
- Passing a single string (e.g. `aliases="ls"`) → `TypeError` whose message contains `sequence of strings`.
- An empty or whitespace-only alias, a non-string alias, or duplicate aliases → `ValueError`.

## Registration rules (`Group.add_command`)

When a command is registered under a name, raise `ValueError` if:

1. one of the command's aliases equals the name it is being registered under;
2. one of its aliases equals the registered name **or** an alias of a different command already in the group;
3. the name it is being registered under is an alias of a different command already in the group.

Re-registering a command under a name that is already registered keeps today's behavior: it replaces the old command, and no error is raised for aliases shared with the command being replaced.

Commands passed through the `commands=` argument of the `Group` constructor must also resolve by their aliases.

## Resolution and invocation

- `Group.get_command(ctx, name)` returns the command for a registered name **or** for an alias. It returns `None` otherwise.
- `Group.list_commands(ctx)` is unchanged. It returns registered names only, never aliases.
- Invoking a subcommand through an alias behaves exactly like using its registered name. The subcommand context's `info_name`, the usage line in its `--help` (`Usage: cli list [OPTIONS]`) and the parent's `ctx.invoked_subcommand` all use the **registered name**, not the alias.
- Aliases work in chained groups (`chain=True`) and through `click.CommandCollection`.
- Hidden commands can still be invoked through their aliases.
- When an unknown command is typed, the existing "No such command" error's suggestions (`Did you mean ...?`) consider aliases as well as registered names.

## Help output

In a group's `Commands:` section, a command with aliases is listed as its registered name followed by its aliases in declaration order, comma-separated in parentheses: `list (ls, l)`. Aliases are not listed as separate rows, and the column alignment accounts for the longer label. Example:

```
Commands:
  list (ls, l)  List items.
  remove (rm)   Remove an item.
  status        Show status.
```

## Constraints

- Keep `to_info_dict()` output unchanged. Do not add dependencies. All existing tests must keep passing.
