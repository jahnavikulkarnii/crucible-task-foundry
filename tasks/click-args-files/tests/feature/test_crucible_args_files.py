import os

import pytest

import click


def _cmd(prefix="@"):
    @click.command(context_settings={"args_file_prefix": prefix})
    @click.option("--name", default="world")
    @click.option("--count", type=int, default=1)
    @click.option("--tag", multiple=True)
    @click.argument("files", nargs=-1)
    def cli(name, count, tag, files):
        click.echo(f"name={name} count={count} tag={list(tag)} files={list(files)}")

    return cli


@pytest.fixture(autouse=True)
def _work_in_tmp_dir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def test_disabled_by_default(runner):
    @click.command()
    @click.argument("files", nargs=-1)
    def cli(files):
        click.echo(repr(list(files)))

    _write("args.txt", "--oops\n")
    result = runner.invoke(cli, ["@args.txt"])
    assert result.exit_code == 0
    assert result.output.strip() == "['@args.txt']"


def test_basic_expansion(runner):
    _write("args.txt", "--name alice\n--count 3\n")
    result = runner.invoke(_cmd(), ["@args.txt"])
    assert result.exit_code == 0, result.output
    assert "name=alice count=3" in result.output


def test_expansion_position_preserved(runner):
    _write("tags.txt", "--tag b\n--tag c\n")
    result = runner.invoke(_cmd(), ["--tag", "a", "@tags.txt", "--tag", "d"])
    assert "tag=['a', 'b', 'c', 'd']" in result.output


def test_later_command_line_values_override(runner):
    _write("args.txt", "--name alice\n")
    result = runner.invoke(_cmd(), ["@args.txt", "--name", "bob"])
    assert "name=bob" in result.output


def test_comments_blank_lines_and_quoting(runner):
    _write(
        "args.txt",
        "# leading comment\n\n   \n--name 'Ada Lovelace'\n  # indented comment\n"
        'file one.txt "file two.txt"\n',
    )
    result = runner.invoke(_cmd(), ["@args.txt"])
    assert result.exit_code == 0, result.output
    assert "name=Ada Lovelace" in result.output
    assert "files=['file', 'one.txt', 'file two.txt']" in result.output


def test_nested_files(runner):
    _write("inner.txt", "--count 7\n")
    _write("outer.txt", "--name nested\n@inner.txt\n")
    result = runner.invoke(_cmd(), ["@outer.txt"])
    assert "name=nested count=7" in result.output


def test_recursive_file_is_error(runner):
    _write("a.txt", "@b.txt\n")
    _write("b.txt", "@a.txt\n")
    result = runner.invoke(_cmd(), ["@a.txt"])
    assert result.exit_code == 2
    assert "Recursive argument file 'a.txt'." in result.output


def test_self_including_file_is_error(runner):
    _write("self.txt", "--count 1\n@self.txt\n")
    result = runner.invoke(_cmd(), ["@self.txt"])
    assert result.exit_code == 2
    assert "Recursive argument file 'self.txt'." in result.output


def test_same_file_twice_is_allowed(runner):
    _write("t.txt", "--tag x\n")
    result = runner.invoke(_cmd(), ["@t.txt", "@t.txt"])
    assert result.exit_code == 0, result.output
    assert "tag=['x', 'x']" in result.output


def test_missing_file_is_usage_error(runner):
    result = runner.invoke(_cmd(), ["@missing.txt"])
    assert result.exit_code == 2
    assert "Could not read argument file 'missing.txt'" in result.output


def test_bad_quoting_is_usage_error(runner):
    _write("bad.txt", "--name 'unterminated\n")
    result = runner.invoke(_cmd(), ["@bad.txt"])
    assert result.exit_code == 2
    assert "Invalid argument file 'bad.txt'" in result.output


def test_double_prefix_escapes(runner):
    result = runner.invoke(_cmd(), ["@@handle"])
    assert result.exit_code == 0, result.output
    assert "files=['@handle']" in result.output


def test_bare_prefix_passes_through(runner):
    result = runner.invoke(_cmd(), ["@"])
    assert "files=['@']" in result.output


def test_no_expansion_after_double_dash(runner):
    _write("args.txt", "--name alice\n")
    result = runner.invoke(_cmd(), ["--", "@args.txt"])
    assert result.exit_code == 0, result.output
    assert "files=['@args.txt']" in result.output
    assert "name=world" in result.output


def test_custom_prefix(runner):
    _write("args.txt", "--name plus\n")
    result = runner.invoke(_cmd(prefix="+"), ["+args.txt", "@args.txt"])
    assert result.exit_code == 0, result.output
    assert "name=plus" in result.output
    assert "files=['@args.txt']" in result.output


def test_expansion_reaches_subcommands(runner):
    @click.group(context_settings={"args_file_prefix": "@"})
    @click.option("--verbose", is_flag=True)
    def cli(verbose):
        click.echo(f"verbose={verbose}")

    @cli.command()
    @click.option("--level", type=int)
    @click.pass_context
    def run(ctx, level):
        click.echo(f"level={level} prefix={ctx.args_file_prefix}")

    _write("args.txt", "--verbose\nrun\n--level 5\n")
    result = runner.invoke(cli, ["@args.txt"])
    assert result.exit_code == 0, result.output
    assert result.output == "verbose=True\nlevel=5 prefix=@\n"


def test_tokens_are_not_expanded_twice(runner):
    @click.group(context_settings={"args_file_prefix": "@"})
    def cli():
        pass

    @cli.command()
    @click.argument("value")
    def show(value):
        click.echo(value)

    _write("args.txt", "show @@literal\n")
    result = runner.invoke(cli, ["@args.txt"])
    assert result.exit_code == 0, result.output
    assert result.output == "@literal\n"


def test_main_keyword_enables_expansion(runner):
    @click.command()
    @click.option("--name")
    def cli(name):
        click.echo(name)

    _write("args.txt", "--name viaextra\n")
    result = runner.invoke(cli, ["@args.txt"], args_file_prefix="@")
    assert result.output == "viaextra\n"


def test_context_attribute_and_validation():
    cmd = click.Command("x")
    assert click.Context(cmd).args_file_prefix is None
    parent = click.Context(cmd, args_file_prefix="@")
    assert click.Context(cmd, parent=parent).args_file_prefix == "@"
    with pytest.raises(ValueError):
        click.Context(cmd, args_file_prefix="")


def test_resilient_parsing_ignores_missing_file():
    cli = _cmd()
    ctx = cli.make_context("cli", ["@nope.txt"], resilient_parsing=True)
    assert ctx.params["files"] == ("@nope.txt",)


def test_absolute_path(runner, tmp_path):
    path = tmp_path / "abs.txt"
    path.write_text("--count 9\n", encoding="utf-8")
    result = runner.invoke(_cmd(), [f"@{os.fspath(path)}"])
    assert "count=9" in result.output


def test_double_dash_token_is_preserved(runner):
    result = runner.invoke(_cmd(), ["--", "--name"])
    assert result.exit_code == 0, result.output
    assert "files=['--name']" in result.output
    assert "name=world" in result.output


def test_resilient_parsing_keeps_recursive_token():
    _write("a.txt", "@b.txt\n")
    _write("b.txt", "@a.txt\n")
    ctx = _cmd().make_context("cli", ["@a.txt"], resilient_parsing=True)
    assert ctx.params["files"] == ("@a.txt",)


def test_missing_file_reason_is_os_error_text(runner):
    result = runner.invoke(_cmd(), ["@missing.txt"])
    assert "Could not read argument file 'missing.txt': No such file or directory\n" in (
        result.output
    )
