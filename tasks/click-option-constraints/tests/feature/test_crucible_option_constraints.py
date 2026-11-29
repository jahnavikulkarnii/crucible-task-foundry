import pytest

import click
from click.testing import CliRunner


def _export_cmd():
    @click.command()
    @click.option("--json", "as_json", is_flag=True, conflicts_with="as_csv")
    @click.option("--csv", "as_csv", is_flag=True)
    @click.option("--output", "-o", requires=("as_json",))
    @click.option("--user", envvar="APP_USER")
    @click.option("--password", requires="user", envvar="APP_PASSWORD")
    def cli(as_json, as_csv, output, user, password):
        click.echo(f"json={as_json} csv={as_csv} output={output} user={user}")

    return cli


def test_no_constraints_triggered(runner):
    result = runner.invoke(_export_cmd(), [])
    assert result.exit_code == 0, result.output
    assert "json=False csv=False" in result.output


def test_single_side_of_conflict_is_fine(runner):
    assert runner.invoke(_export_cmd(), ["--json"]).exit_code == 0
    assert runner.invoke(_export_cmd(), ["--csv"]).exit_code == 0


def test_conflict_detected(runner):
    result = runner.invoke(_export_cmd(), ["--json", "--csv"])
    assert result.exit_code == 2
    assert "'--json' cannot be used together with '--csv'." in result.output


def test_conflict_is_symmetric_regardless_of_order(runner):
    result = runner.invoke(_export_cmd(), ["--csv", "--json"])
    assert result.exit_code == 2
    assert "'--json' cannot be used together with '--csv'." in result.output


def test_requires_satisfied(runner):
    result = runner.invoke(_export_cmd(), ["--json", "-o", "out.json"])
    assert result.exit_code == 0, result.output
    assert "output=out.json" in result.output


def test_requires_missing(runner):
    result = runner.invoke(_export_cmd(), ["-o", "out.json"])
    assert result.exit_code == 2
    assert "'--output' requires '--json'." in result.output


def test_requires_is_directional(runner):
    # --json does not require --output.
    assert runner.invoke(_export_cmd(), ["--json"]).exit_code == 0


def test_environment_counts_as_provided(runner):
    result = runner.invoke(_export_cmd(), ["--password", "pw"], env={"APP_USER": "bob"})
    assert result.exit_code == 0, result.output
    result = runner.invoke(_export_cmd(), [], env={"APP_PASSWORD": "pw"})
    assert result.exit_code == 2
    assert "'--password' requires '--user'." in result.output


def test_defaults_do_not_count_as_provided(runner):
    @click.command()
    @click.option("--fast", is_flag=True, default=True, conflicts_with="safe")
    @click.option("--safe", is_flag=True)
    def cli(fast, safe):
        click.echo(f"{fast} {safe}")

    result = runner.invoke(cli, ["--safe"])
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "True True"


def test_default_map_does_not_count_as_provided(runner):
    @click.command()
    @click.option("--a", conflicts_with="b")
    @click.option("--b")
    def cli(a, b):
        click.echo(f"{a} {b}")

    result = runner.invoke(cli, ["--b", "2"], default_map={"a": "1"})
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "1 2"


def test_negative_flag_counts_as_provided(runner):
    @click.command()
    @click.option("--color/--no-color", default=True, conflicts_with="plain")
    @click.option("--plain", is_flag=True)
    def cli(color, plain):
        click.echo("ok")

    result = runner.invoke(cli, ["--no-color", "--plain"])
    assert result.exit_code == 2
    assert "'--color' cannot be used together with '--plain'." in result.output


def test_requires_an_argument(runner):
    @click.command()
    @click.option("--recursive", is_flag=True, requires="path")
    @click.argument("path", required=False)
    def cli(recursive, path):
        click.echo(f"{recursive} {path}")

    assert runner.invoke(cli, ["--recursive", "src"]).exit_code == 0
    result = runner.invoke(cli, ["--recursive"])
    assert result.exit_code == 2
    assert "'--recursive' requires 'PATH'." in result.output


def test_multiple_names_and_first_violation_reported(runner):
    @click.command()
    @click.option("--all", "all_", is_flag=True, conflicts_with=["include", "exclude"])
    @click.option("--include")
    @click.option("--exclude")
    def cli(all_, include, exclude):
        click.echo("ok")

    result = runner.invoke(cli, ["--all", "--exclude", "x"])
    assert result.exit_code == 2
    assert "'--all' cannot be used together with '--exclude'." in result.output
    result = runner.invoke(cli, ["--all", "--include", "a", "--exclude", "x"])
    assert "'--all' cannot be used together with '--include'." in result.output


def test_conflicts_checked_before_requires(runner):
    @click.command()
    @click.option("--a", conflicts_with="b", requires="c")
    @click.option("--b")
    @click.option("--c")
    def cli(a, b, c):
        click.echo("ok")

    result = runner.invoke(cli, ["--a", "1", "--b", "2"])
    assert "cannot be used together with" in result.output


def test_attributes_normalized_to_tuples():
    opt = click.Option(["--a"], conflicts_with="b", requires=["c", "d"])
    assert opt.conflicts_with == ("b",)
    assert opt.requires == ("c", "d")
    plain = click.Option(["--x"])
    assert plain.conflicts_with == ()
    assert plain.requires == ()


def test_self_reference_rejected():
    with pytest.raises(TypeError, match="itself"):
        click.Option(["--a"], conflicts_with="a")
    with pytest.raises(TypeError, match="itself"):
        click.Option(["--a"], requires=["a"])


def test_same_name_in_both_lists_rejected():
    with pytest.raises(TypeError, match="both"):
        click.Option(["--a"], conflicts_with="b", requires="b")


def test_unknown_parameter_raises_type_error():
    @click.command()
    @click.option("--a", conflicts_with="missing")
    def cli(a):
        pass

    result = CliRunner().invoke(cli, [])
    assert isinstance(result.exception, TypeError)
    assert "missing" in str(result.exception)


def test_resilient_parsing_skips_constraints():
    @click.command()
    @click.option("--a", is_flag=True, conflicts_with="b")
    @click.option("--b", is_flag=True)
    def cli(a, b):
        pass

    ctx = cli.make_context("cli", ["--a", "--b"], resilient_parsing=True)
    assert ctx.params == {"a": True, "b": True}


def test_constraints_in_group_subcommand(runner):
    @click.group()
    def grp():
        pass

    @grp.command()
    @click.option("--dry-run", is_flag=True, conflicts_with="force")
    @click.option("--force", is_flag=True)
    def deploy(dry_run, force):
        click.echo("deployed")

    result = runner.invoke(grp, ["deploy", "--force", "--dry-run"])
    assert result.exit_code == 2
    assert "'--dry-run' cannot be used together with '--force'." in result.output
    assert runner.invoke(grp, ["deploy", "--force"]).output.strip() == "deployed"


def test_non_string_names_rejected():
    assert click.Option(["--a"], conflicts_with=["b"]).conflicts_with == ("b",)
    with pytest.raises(TypeError):
        click.Option(["--a"], conflicts_with=["b", 1])
    with pytest.raises(TypeError):
        click.Option(["--a"], requires=[None])
