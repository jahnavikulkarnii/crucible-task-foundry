"""Record the reference generation run as Crucible cassettes.

The five sample tasks were generated with Claude Opus 5.5 acting as the
generation model inside an interactive Claude session (not through the API
loop). This script stores those model outputs in exactly the format
`crucible.llm.LLM` records in `--llm record` mode, so `--llm replay`
reproduces the run deterministically without API keys. Live mode
(`--llm live`) regenerates everything through the provider API.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from patch_to_edits import to_blocks  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
OUT = ROOT / "cassettes" / "click"
MODEL = "claude-opus-5-5"
PROV = "Claude Opus 5.5, interactive Claude session; stored in cassette format (see docs/TECHNICAL.md#model-declaration)"

IDEAS = [
    {"slug": "duration-type", "title": "click.Duration parameter type", "axis": "value conversion",
     "summary": "A built-in ParamType that parses human durations such as 90s, 1h30m, 1.5d or 250ms into datetime.timedelta, with inclusive min/max bounds and a configurable unit for bare numbers.",
     "touched_modules": ["src/click/types.py", "src/click/__init__.py"],
     "new_identifiers": ["Duration", "DurationInfoDict", "default_unit"],
     "behaviours": ["components ordered largest to smallest, each unit once", "bare number only when it is the whole value", "whitespace tolerant", "timedelta passthrough", "numeric python values use default_unit", "inclusive bounds with exact messages", "metavar DURATION", "info dict with float seconds"],
     "user_value": "Every CLI that takes a timeout or interval stops hand-rolling duration parsing.",
     "probe": "import click\nassert click.Duration().convert('1h30m', None, None).total_seconds() == 5400\n"},
    {"slug": "option-constraints", "title": "Declarative conflicts_with / requires option constraints", "axis": "cross-parameter rules",
     "summary": "Options declare conflicts_with and requires relationships by parameter name. After parsing, Click enforces them using parameter sources, so defaults and default_map never trigger a rule while command line, environment and prompt values do.",
     "touched_modules": ["src/click/core.py"],
     "new_identifiers": ["conflicts_with", "_check_option_constraints"],
     "behaviours": ["provided means COMMANDLINE, ENVIRONMENT or PROMPT source", "conflict symmetric regardless of order", "requires directional", "conflicts checked before requires", "first violation reported", "display names first flag or upper-cased argument name", "unknown names raise TypeError at parse time", "self-reference and overlap rejected at construction", "resilient parsing skips checks"],
     "user_value": "Removes hand-written validation callbacks and gives consistent errors.",
     "probe": "import click\nfrom click.testing import CliRunner\n@click.command()\n@click.option('--a', is_flag=True, conflicts_with='b')\n@click.option('--b', is_flag=True)\ndef cli(a, b): pass\nr = CliRunner().invoke(cli, ['--a', '--b'])\nassert 'cannot be used together' in r.output\n"},
    {"slug": "option-help-groups", "title": "Group options under custom headings in --help", "axis": "help rendering",
     "summary": "A help_group attribute on options moves them out of the flat Options section into named help sections ordered by first appearance, keeping per-section layout, hidden-option rules and placing all sections before Commands.",
     "touched_modules": ["src/click/core.py"],
     "new_identifiers": ["help_group"],
     "behaviours": ["ungrouped options and --help stay in Options", "group order by first appearance", "declaration order inside a group", "hidden-only groups omitted", "Options omitted only when empty", "sections before Commands", "name stripped, empty rejected, non-string rejected"],
     "user_value": "Large CLIs get readable, git/docker-style help pages.",
     "probe": "import click\n@click.command()\n@click.option('--host', help_group='Network')\ndef cli(host): pass\nassert 'Network:' in cli.get_help(click.Context(cli, info_name='cli'))\n"},
    {"slug": "command-aliases", "title": "Native command aliases for groups", "axis": "command resolution",
     "summary": "Commands accept aliases; groups resolve them in get_command, invoke them under the canonical name, list them as 'name (a, b)' in help, include them in typo suggestions, and reject any alias collision at registration.",
     "touched_modules": ["src/click/core.py"],
     "new_identifiers": ["aliases", "_canonical_command_name"],
     "behaviours": ["canonical info_name and invoked_subcommand", "help label with aliases", "list_commands unchanged", "collision rules on add_command", "constructor commands resolve aliases", "chain mode and CommandCollection", "hidden commands still resolve"],
     "user_value": "ls/rm-style shortcuts without subclassing Group.",
     "probe": "import click\nfrom click.testing import CliRunner\n@click.group()\ndef cli(): pass\n@cli.command(aliases=['ls'])\ndef list_(): click.echo('ok')\nassert CliRunner().invoke(cli, ['ls']).output == 'ok\\n'\n"},
    {"slug": "args-files", "title": "Argument files (@file expansion)", "axis": "argv pre-processing",
     "summary": "An opt-in args_file_prefix context setting expands @path tokens into arguments read from files (comments, blank lines, shlex quoting), recursively with cycle detection, with @@ escaping and -- passthrough, before the root command parses.",
     "touched_modules": ["src/click/core.py"],
     "new_identifiers": ["args_file_prefix", "_expand_args_files"],
     "behaviours": ["disabled by default", "in-place expansion preserves order", "comments and blank lines", "shlex quoting", "nested files and cycle error", "double prefix escape", "bare prefix passthrough", "no expansion after --", "root-only expansion, inherited setting", "usage errors for missing file and bad quoting", "resilient parsing never errors"],
     "user_value": "Long reproducible command lines and Windows length limits, like argparse fromfile_prefix_chars.",
     "probe": "import click, os, tempfile\n@click.command(context_settings={'args_file_prefix': '@'})\n@click.option('--name')\ndef cli(name): print(name)\nd = tempfile.mkdtemp(); p = os.path.join(d, 'a.txt'); open(p, 'w').write('--name x\\n')\nctx = cli.make_context('cli', ['@' + p])\nassert ctx.params['name'] == 'x'\n"},
    {"slug": "command-typo-suggestions", "title": "Suggest the closest subcommand on typos", "axis": "error messages",
     "summary": "When an unknown subcommand is typed, suggest the closest registered command names in the error message.",
     "touched_modules": ["src/click/exceptions.py", "src/click/core.py"],
     "new_identifiers": ["suggest_commands"],
     "behaviours": ["difflib close matches", "multiple suggestions"],
     "user_value": "Friendlier errors.",
     "probe": "import click\nfrom click.testing import CliRunner\n@click.group()\ndef cli(): pass\n@cli.command()\ndef status(): pass\nr = CliRunner().invoke(cli, ['stauts'])\nassert \"Did you mean 'status'\" in r.output\n"},
    {"slug": "option-deprecation-notice", "title": "Deprecation notices for options", "axis": "deprecation",
     "summary": "Options can be marked deprecated with a custom message that is printed when used and shown in help.",
     "touched_modules": ["src/click/core.py"],
     "new_identifiers": ["deprecated"],
     "behaviours": ["warning when used", "help marker"],
     "user_value": "Smooth CLI evolution.",
     "probe": "import click\nclick.Option(['--x'], deprecated='use --y')\n"},
    {"slug": "mutually-exclusive-option-groups", "title": "Mutually exclusive option group decorator", "axis": "cross-parameter rules",
     "summary": "A click.option_group decorator declares that at most one of several options may be provided, reporting a usage error that names the conflicting options.",
     "touched_modules": ["src/click/core.py", "src/click/decorators.py"],
     "new_identifiers": ["option_group", "MutuallyExclusiveGroup"],
     "behaviours": ["at most one provided", "conflict error names options"],
     "user_value": "Simpler exclusive choices.",
     "probe": "import click\nassert hasattr(click, 'option_group')\n"},
]


HARDEN = {
    "duration-type": "Real gaps: min == max boundary (cmp flip at the min/max check), numeric 0 (the < 0 check), bool inputs (must be invalid, spec says int/float not bool), the message for negative numbers and repr(). Equivalent: get_metavar returning None falls back to the upper-cased type name DURATION; last_rank -1 -> -2 changes no ordering decision.",
    "option-constraints": "Real gap: non-string names must raise TypeError. Equivalent: the attribute-name strings only feed internal error text, and the 'Option ' f-string fragments of unspecified TypeError messages.",
    "args-files": "Real gaps: the literal -- token must be kept (it changes how later tokens parse), resilient parsing must keep a recursive token unchanged, and the reason must be the OS error text (strerror), not the exception repr.",
    "command-aliases": "All survivors are equivalent under the specification: registration ValueError wording is unspecified; _canonical_command_name's direct-name branch and the and/or swap in resolve_command never change the resolved name because aliases cannot collide with registered names. Added coverage for non-string aliases only.",
}


def save(stage, key, response, prompt_note=""):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{stage}__{key}.json").write_text(json.dumps({
        "stage": stage, "key": key, "provider": "anthropic", "model": MODEL,
        "prompt_sha256": None, "recorded_at": "2026-11-29T00:00:00+00:00",
        "provenance": PROV, "response": response}, indent=2))


def main():
    save("ideate", "click", "```json\n" + json.dumps(IDEAS, indent=2) + "\n```\n")
    for idea in IDEAS[:5]:
        w = WORK / f"click-{idea['slug']}"
        save("spec", idea["slug"], "<instruction>\n" + (w / "instruction.md").read_text() + "</instruction>\n")
        save("implement", idea["slug"], to_blocks((w / "feature.patch").read_text()))
        save("tests", idea["slug"], "<tests>\n" + (w / "test_feature.py").read_text() + "</tests>\n")
    for slug, diag in HARDEN.items():
        w = WORK / f"click-{slug}"
        save("harden", slug, f"<diagnosis>\n{diag}\n</diagnosis>\n<tests>\n"
             + (w / "test_feature_hardened.py").read_text() + "</tests>\n")
    print("cassettes:", len(list(OUT.glob("*.json"))))


if __name__ == "__main__":
    main()
