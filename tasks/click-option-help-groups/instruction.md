# Group options under custom headings in `--help`

The repository at `/app/click` is the source tree of **Click**, the Python command line toolkit. Commands with many options produce a long, flat `Options:` list in their help page. Users want to organize options into named sections ("Network", "Authentication", ...) the way tools like `git`, `docker` and `kubectl` do. Add a `help_group` option attribute that controls which help section an option is listed under.

## Public API

`click.Option` (and therefore `@click.option`) accepts a new keyword argument `help_group: str | None = None`.

- `None` (the default) keeps today's behavior. The option is listed under `Options:`.
- A string names the help section. Leading and trailing whitespace is stripped and the stripped value is stored on `option.help_group`.
- A non-string, non-`None` value → `TypeError` with a message containing `must be a string`.
- An empty or whitespace-only string → `ValueError`.

## Help output

When a command's help page is rendered (`Command.format_options`):

1. The `Options:` section lists every visible option without a `help_group`, in declaration order, exactly as today. The automatically added `--help` option has no group, so it stays in `Options:`.
2. After it, there is one extra section per distinct `help_group`. Its heading is the group name followed by a colon (`Network:`), and it is rendered with the same section/definition-list formatting as `Options:`.
3. Group sections appear in order of the **first** option (in parameter order) that uses each group. Options inside a group keep their declaration order.
4. Each section is laid out on its own. Column widths are computed per section, the same way `Options:` is computed today.
5. Hidden options are never shown, and a group whose options are all hidden produces no section.
6. If no option is left for `Options:` (for example when `add_help_option=False` and every option is grouped), that section is omitted, just as it is omitted today when there are no options.
7. For a `click.Group`, all option sections come before the `Commands:` section.
8. Help extras (`[default: ...]`, `[env var: ...]`, `[required]`) behave identically inside group sections.

Example. Given options `--verbose`, `--host` (Network), `--token` (Authentication), `--port` (Network) and `--quiet`, declared in that order, the help shows:

```
Options:
  -v, --verbose  Be loud.
  --quiet        Be quiet.
  --help         Show this message and exit.

Network:
  --host TEXT     Server host.
  --port INTEGER  Server port.

Authentication:
  --token TEXT  API token.
```

## Constraints

- Parsing and invocation must be completely unaffected by `help_group`.
- Keep `Option.to_info_dict()` output unchanged. Do not add dependencies. All existing tests must keep passing.
