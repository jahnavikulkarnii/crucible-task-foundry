import pytest

import click


def _app():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["ls", "l"])
    @click.option("--all", "all_", is_flag=True)
    @click.pass_context
    def list(ctx, all_):
        """List items."""
        click.echo(f"list info_name={ctx.info_name} all={all_}")

    @cli.command(aliases=("rm",))
    @click.argument("item")
    def remove(item):
        """Remove an item."""
        click.echo(f"removed {item}")

    @cli.command()
    def status():
        """Show status."""
        click.echo("status ok")

    return cli


def test_canonical_name_still_works(runner):
    result = runner.invoke(_app(), ["list"])
    assert result.exit_code == 0, result.output
    assert "info_name=list" in result.output


@pytest.mark.parametrize("alias", ["ls", "l"])
def test_alias_invokes_command(runner, alias):
    result = runner.invoke(_app(), [alias, "--all"])
    assert result.exit_code == 0, result.output
    assert "all=True" in result.output


def test_alias_resolves_to_canonical_info_name(runner):
    result = runner.invoke(_app(), ["ls"])
    assert "info_name=list" in result.output


def test_alias_with_arguments(runner):
    result = runner.invoke(_app(), ["rm", "apple"])
    assert result.exit_code == 0, result.output
    assert result.output == "removed apple\n"


def test_invoked_subcommand_is_canonical(runner):
    seen = {}

    @click.group()
    @click.pass_context
    def cli(ctx):
        seen["sub"] = ctx.invoked_subcommand

    @cli.command(aliases=["st"])
    def status():
        pass

    runner.invoke(cli, ["st"])
    assert seen["sub"] == "status"


def test_subcommand_help_uses_canonical_name(runner):
    result = runner.invoke(_app(), ["ls", "--help"])
    assert result.exit_code == 0
    assert "Usage: cli list [OPTIONS]" in result.output


def test_group_help_lists_aliases(runner):
    out = runner.invoke(_app(), ["--help"]).output
    assert "list (ls, l)  List items." in out
    assert "remove (rm)   Remove an item." in out
    assert "status        Show status." in out


def test_aliases_not_listed_as_separate_commands(runner):
    out = runner.invoke(_app(), ["--help"]).output
    commands_section = out.split("Commands:")[1]
    lines = [line.strip() for line in commands_section.strip().splitlines()]
    assert len(lines) == 3
    assert _app().list_commands(click.Context(_app())) == ["list", "remove", "status"]


def test_get_command_resolves_alias():
    cli = _app()
    ctx = click.Context(cli)
    assert cli.get_command(ctx, "ls") is cli.commands["list"]
    assert cli.get_command(ctx, "nope") is None


def test_unknown_command_suggests_alias(runner):
    result = runner.invoke(_app(), ["rmm"])
    assert result.exit_code == 2
    assert "No such command 'rmm'." in result.output
    assert "'rm'" in result.output


def test_aliases_attribute_defaults_and_normalisation():
    assert click.Command("x").aliases == ()
    assert click.Command("x", aliases=["a", "b"]).aliases == ("a", "b")


def test_aliases_string_rejected():
    with pytest.raises(TypeError, match="sequence of strings"):
        click.Command("x", aliases="ls")


@pytest.mark.parametrize("aliases", [[""], ["  "], ["a", "a"]])
def test_invalid_aliases_rejected(aliases):
    with pytest.raises(ValueError):
        click.Command("x", aliases=aliases)


def test_alias_equal_to_own_name_rejected():
    grp = click.Group()
    with pytest.raises(ValueError):
        grp.add_command(click.Command("list", aliases=["list"]))


def test_alias_colliding_with_existing_command_rejected():
    grp = click.Group()
    grp.add_command(click.Command("status"))
    with pytest.raises(ValueError):
        grp.add_command(click.Command("stat", aliases=["status"]))


def test_alias_colliding_with_existing_alias_rejected():
    grp = click.Group()
    grp.add_command(click.Command("list", aliases=["ls"]))
    with pytest.raises(ValueError):
        grp.add_command(click.Command("lsblk", aliases=["ls"]))


def test_command_name_colliding_with_existing_alias_rejected():
    grp = click.Group()
    grp.add_command(click.Command("list", aliases=["ls"]))
    with pytest.raises(ValueError):
        grp.add_command(click.Command("ls"))


def test_reregistering_same_name_still_allowed():
    grp = click.Group()
    grp.add_command(click.Command("list", aliases=["ls"]))
    replacement = click.Command("list", aliases=["ls"])
    grp.add_command(replacement)
    assert grp.commands["list"] is replacement


def test_aliases_from_group_constructor(runner):
    sub = click.Command("build", aliases=["b"], callback=lambda: click.echo("built"))
    grp = click.Group("cli", commands=[sub])
    result = runner.invoke(grp, ["b"])
    assert result.exit_code == 0, result.output
    assert result.output == "built\n"


def test_aliases_in_chained_group(runner):
    @click.group(chain=True)
    def cli():
        pass

    @cli.command(aliases=["a"])
    def alpha():
        click.echo("alpha")

    @cli.command(aliases=["b"])
    def beta():
        click.echo("beta")

    result = runner.invoke(cli, ["a", "b", "alpha"])
    assert result.exit_code == 0, result.output
    assert result.output == "alpha\nbeta\nalpha\n"


def test_aliases_in_command_collection(runner):
    @click.group()
    def g1():
        pass

    @g1.command(aliases=["dl"])
    def download():
        click.echo("downloading")

    collection = click.CommandCollection(sources=[g1])
    result = runner.invoke(collection, ["dl"])
    assert result.exit_code == 0, result.output
    assert result.output == "downloading\n"


def test_hidden_command_alias_still_resolves(runner):
    @click.group()
    def cli():
        pass

    @cli.command(hidden=True, aliases=["dbg"])
    def debug():
        click.echo("debug")

    assert "dbg" not in runner.invoke(cli, ["--help"]).output
    assert runner.invoke(cli, ["dbg"]).output == "debug\n"


def test_non_string_alias_rejected():
    assert click.Command("x", aliases=["a"]).aliases == ("a",)
    with pytest.raises(ValueError):
        click.Command("x", aliases=["a", 3])
