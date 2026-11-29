# Add a `click.Duration` parameter type

The repository at `/app/click` is the source tree of **Click**, the Python command line toolkit. Command line tools often take durations ("wait 90s", "retry every 1h30m", "expire after 2w"). Today every Click user has to hand-roll that parsing. Add a built-in parameter type that converts human-friendly duration strings into `datetime.timedelta` objects.

## Public API

Add a new parameter type class `Duration` to `click.types` and export it from the top-level package so that `click.Duration` works.

```python
click.Duration(min=None, max=None, default_unit="s")
```

| Argument | Meaning |
|---|---|
| `min` | `datetime.timedelta` or `None`. Smallest allowed value, **inclusive**. |
| `max` | `datetime.timedelta` or `None`. Largest allowed value, **inclusive**. |
| `default_unit` | Unit used for a bare number with no unit. Default `"s"`. |

Converted values are always `datetime.timedelta` instances.

## Accepted syntax

1. A duration is one or more components of the form `<number><unit>`.
   - `<number>` is a non-negative integer or a decimal with digits on both sides of the dot (`5`, `1.5`, `0.25`). Signs (`-`, `+`) are not allowed.
   - `<unit>` is one of `w` (weeks), `d` (days), `h` (hours), `m` (minutes), `s` (seconds), `ms` (milliseconds). Units are lowercase.
2. Components must appear from the largest unit to the smallest, and each unit may appear at most once. `1h30m` is valid. `30m1h` and `1h1h` are invalid.
3. Whitespace is allowed between components and around the whole value (`"1h 30m"`, `"  45s  "`). It is also allowed between a number and its unit.
4. A bare number with no unit (`"90"`) is valid only when it is the entire value. It is interpreted in `default_unit`. `"1h30"` is invalid.
5. The value is the sum of all components, e.g. `"1.5h"` is 90 minutes and `"2w3d4h5m6s7ms"` is 1,483,506.007 seconds. `"0s"` is valid and equals zero.
6. Empty or whitespace-only strings, unknown units (`"5x"`), and anything else that does not match this grammar are invalid.

## Non-string inputs

- A `datetime.timedelta` value is returned unchanged (the same object), subject to the bounds check.
- A Python `int` or `float` (not `bool`) is interpreted in `default_unit`. Negative numbers are invalid.

## Errors

Conversion failures must go through the normal parameter failure mechanism (`self.fail(...)`, i.e. `click.BadParameter`), so a CLI exits with status 2 and prints a usage error. The messages must be:

- invalid input: `{value!r} is not a valid duration.`
- below `min`: `{value!r} is shorter than the minimum duration {min}.`
- above `max`: `{value!r} is longer than the maximum duration {max}.`

`{value!r}` is the original input and `{min}`/`{max}` are formatted with `str()` of the timedelta (e.g. `0:00:10`).

Constructor validation (raise immediately, plain Python exceptions):

- `default_unit` not one of the six units → `ValueError`.
- both bounds given and `min > max` → `ValueError`.

## Integration with the rest of Click

- `name` is `"duration"`. `repr(click.Duration())` is `"Duration"`.
- The help metavar is `DURATION`, so an option renders as `--wait DURATION`.
- `to_info_dict()` returns the base keys (`param_type`, `name`) plus `min` and `max` as **float seconds** or `None`, and `default_unit`.
- Defaults, environment variables and `default_map` values are converted like any other parameter type.

## Constraints

- Do not add third-party dependencies. `import click` must not import any new standard-library modules beyond those Click already uses at import time (`re` and `datetime` are fine).
- All existing tests must keep passing.
