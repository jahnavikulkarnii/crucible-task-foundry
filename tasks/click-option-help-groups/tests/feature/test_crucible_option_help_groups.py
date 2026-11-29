import pytest

import click


def _sections(output):
    """Return a list of (heading, [lines]) for each help section."""
    sections = []
    for line in output.splitlines():
        if line and not line.startswith(" ") and line.endswith(":"):
            sections.append((line[:-1], []))
        elif sections and line.startswith("  "):
            sections[-1][1].append(line.strip())
    return sections


def _server_cmd():
    @click.command()
    @click.option("--verbose", "-v", is_flag=True, help="Be loud.")
    @click.option("--host", help_group="Network", help="Server host.")
    @click.option("--token", help_group="Authentication", help="API token.")
    @click.option("--port", type=int, help_group="Network", help="Server port.")
    @click.option("--quiet", is_flag=True, help="Be quiet.")
    def cli(**kwargs):
        click.echo("ran")

    return cli


def test_grouped_options_get_their_own_section(runner):
    out = runner.invoke(_server_cmd(), ["--help"]).output
    names = [name for name, _ in _sections(out)]
    assert names == ["Options", "Network", "Authentication"]


def test_ungrouped_options_stay_in_options_section(runner):
    sections = dict(_sections(runner.invoke(_server_cmd(), ["--help"]).output))
    options = " ".join(sections["Options"])
    assert "--verbose" in options
    assert "--quiet" in options
    assert "--help" in options
    assert "--host" not in options
    assert "--token" not in options


def test_order_within_group_follows_declaration(runner):
    sections = dict(_sections(runner.invoke(_server_cmd(), ["--help"]).output))
    network = sections["Network"]
    assert network[0].startswith("--host TEXT")
    assert network[1].startswith("--port INTEGER")
    assert "Server host." in network[0]
    assert sections["Authentication"][0].startswith("--token TEXT")


def test_group_order_is_first_appearance(runner):
    @click.command()
    @click.option("--b1", help_group="Beta")
    @click.option("--a1", help_group="Alpha")
    @click.option("--b2", help_group="Beta")
    def cli(**kwargs):
        pass

    names = [n for n, _ in _sections(runner.invoke(cli, ["--help"]).output)]
    assert names == ["Options", "Beta", "Alpha"]


def test_section_layout_is_exact(runner):
    out = runner.invoke(_server_cmd(), ["--help"]).output
    assert (
        "Network:\n"
        "  --host TEXT     Server host.\n"
        "  --port INTEGER  Server port.\n"
    ) in out
    assert "\n\nAuthentication:\n  --token TEXT  API token.\n" in out


def test_options_section_omitted_only_if_empty(runner):
    @click.command(add_help_option=False)
    @click.option("--host", help_group="Network")
    def cli(host):
        pass

    help_text = cli.get_help(click.Context(cli, info_name="cli"))
    names = [n for n, _ in _sections(help_text)]
    assert names == ["Network"]


def test_hidden_option_does_not_create_group(runner):
    @click.command()
    @click.option("--debug-dump", hidden=True, help_group="Debugging")
    @click.option("--name")
    def cli(**kwargs):
        pass

    out = runner.invoke(cli, ["--help"]).output
    assert "Debugging" not in out
    assert "--debug-dump" not in out


def test_group_with_some_hidden_members(runner):
    @click.command()
    @click.option("--a", help_group="Extra")
    @click.option("--b", hidden=True, help_group="Extra")
    def cli(**kwargs):
        pass

    sections = dict(_sections(runner.invoke(cli, ["--help"]).output))
    assert len(sections["Extra"]) == 1
    assert sections["Extra"][0].startswith("--a TEXT")


def test_groups_appear_before_commands_section(runner):
    @click.group()
    @click.option("--profile", help_group="Configuration", help="Profile name.")
    def grp(profile):
        pass

    @grp.command()
    def sync():
        """Synchronise."""

    names = [n for n, _ in _sections(runner.invoke(grp, ["--help"]).output)]
    assert names == ["Options", "Configuration", "Commands"]


def test_parsing_unaffected(runner):
    result = runner.invoke(_server_cmd(), ["--host", "h", "--port", "1", "-v"])
    assert result.exit_code == 0
    assert result.output == "ran\n"


def test_help_group_attribute():
    assert click.Option(["--x"]).help_group is None
    assert click.Option(["--x"], help_group="Network").help_group == "Network"
    assert click.Option(["--x"], help_group="  Network  ").help_group == "Network"


@pytest.mark.parametrize("value", ["", "   "])
def test_empty_group_name_rejected(value):
    with pytest.raises(ValueError):
        click.Option(["--x"], help_group=value)


def test_non_string_group_rejected():
    with pytest.raises(TypeError, match="must be a string"):
        click.Option(["--x"], help_group=3)


def test_group_with_envvar_and_default_extras(runner):
    @click.command()
    @click.option(
        "--port",
        default=8080,
        show_default=True,
        envvar="PORT",
        show_envvar=True,
        help="Port.",
        help_group="Network",
    )
    def cli(port):
        pass

    sections = dict(_sections(runner.invoke(cli, ["--help"]).output))
    line = " ".join(sections["Network"])
    assert "env var: PORT" in line
    assert "default: 8080" in line
