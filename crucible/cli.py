"""Command line interface (built with Click itself)."""

from __future__ import annotations

from pathlib import Path

import click

from . import __version__

ROOT = Path(__file__).resolve().parent.parent


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="crucible")
def main():
    """Crucible - a self-validating feature-task foundry for Harbor 0.25."""


@main.command()
@click.option("--profile", "profile_path", type=click.Path(exists=True, path_type=Path),
              default=ROOT / "profiles" / "click.toml", show_default=True)
@click.option("--out", type=click.Path(path_type=Path), default=ROOT, show_default=True,
              help="Writes <out>/tasks and <out>/validation.")
@click.option("--llm", "llm_mode", type=click.Choice(["replay", "live", "record"]),
              default="replay", show_default=True,
              help="replay = recorded model responses (no API key needed).")
@click.option("--cache", type=click.Path(path_type=Path), default=ROOT / ".crucible_cache",
              show_default=True)
@click.option("--skip-mutation", is_flag=True, help="Skip mutation testing (faster).")
@click.option("--tasks", "n_tasks", type=click.IntRange(1, 50), default=None,
              help="Override the profile's number of tasks to produce.")
@click.option("--candidates", type=click.IntRange(1, 200), default=None,
              help="Override the profile's number of ideation candidates.")
@click.option("--cassettes", type=click.Path(path_type=Path), default=None,
              help="Cassette root directory (default: <repo>/cassettes). Use a new directory "
                   "with --llm record to keep the shipped recordings untouched.")
def generate(profile_path, out, llm_mode, cache, skip_mutation, n_tasks, candidates, cassettes):
    """Ideate, generate, validate and package tasks into <out>/tasks."""
    from .pipeline import run_pipeline
    from .report import build_report

    overrides = {k: v for k, v in (("tasks", n_tasks), ("candidates", candidates)) if v}
    out, cache = out.resolve(), cache.resolve()
    rep = run_pipeline(profile_path.resolve(), out, llm_mode, cache,
                       (cassettes.resolve() if cassettes else ROOT / "cassettes"), skip_mutation,
                       overrides)
    path = build_report(out)
    click.secho(f"{rep['accepted']} task(s) accepted. Report: {path}", fg="green")


@main.command()
@click.option("--tasks", type=click.Path(exists=True, path_type=Path), default=ROOT / "tasks",
              show_default=True)
@click.option("--out", type=click.Path(path_type=Path), default=ROOT / "validation" / "harbor",
              show_default=True)
@click.option("--agents", default="nop,oracle,tamper,regress,partial", show_default=True,
              help="Comma-separated subset of nop, oracle, tamper, regress, partial.")
def matrix(tasks, out, agents):
    """Run the Harbor validation matrix on every task (needs Docker + harbor)."""
    from .harbor_matrix import run_matrix
    from .report import build_report
    from .util import StageLog

    tasks, out = tasks.resolve(), out.resolve()
    log = StageLog(out.parent / "pipeline_events.jsonl")
    summary = run_matrix(tasks, out, log, tuple(a.strip() for a in agents.split(",")))
    build_report(out.parent.parent)
    color = "green" if summary["all_ok"] else "red"
    click.secho(f"{summary['n_ok']}/{summary['n']} matrix cells as expected", fg=color)
    raise SystemExit(0 if summary["all_ok"] else 1)


@main.command()
@click.option("--out", type=click.Path(path_type=Path), default=ROOT, show_default=True)
def report(out):
    """Rebuild validation/REPORT.md and metrics.json from stage outputs."""
    from .report import build_report

    click.echo(build_report(out))


if __name__ == "__main__":
    main()
