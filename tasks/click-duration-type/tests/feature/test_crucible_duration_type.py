from datetime import timedelta

import pytest

import click
from click.testing import CliRunner


def _cmd(**type_kwargs):
    @click.command()
    @click.option("--wait", type=click.Duration(**type_kwargs))
    def cli(wait):
        click.echo(repr(wait.total_seconds()) if wait is not None else "none")

    return cli


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("90s", 90.0),
        ("90", 90.0),
        ("5m", 300.0),
        ("2h", 7200.0),
        ("1d", 86400.0),
        ("1w", 604800.0),
        ("250ms", 0.25),
        ("1h30m", 5400.0),
        ("1h 30m", 5400.0),
        ("2w3d4h5m6s7ms", 1483506.007),
        ("1.5h", 5400.0),
        ("  45s  ", 45.0),
        ("0s", 0.0),
    ],
)
def test_valid_durations(runner, value, expected):
    result = runner.invoke(_cmd(), ["--wait", value])
    assert result.exit_code == 0, result.output
    assert float(result.output.strip()) == pytest.approx(expected)


def test_returns_timedelta():
    assert click.Duration().convert("1h30m", None, None) == timedelta(
        hours=1, minutes=30
    )


def test_timedelta_passthrough():
    value = timedelta(minutes=7)
    assert click.Duration().convert(value, None, None) is value


@pytest.mark.parametrize(
    "value",
    ["", "   ", "abc", "5x", "-5s", "-5", "1m1h", "30s2m", "1h1h", "1h30", "h", "1.h"],
)
def test_invalid_durations(runner, value):
    result = runner.invoke(_cmd(), ["--wait", value])
    assert result.exit_code == 2
    assert "is not a valid duration" in result.output


def test_default_unit_applies_to_bare_numbers(runner):
    result = runner.invoke(_cmd(default_unit="m"), ["--wait", "3"])
    assert result.exit_code == 0, result.output
    assert float(result.output) == 180.0
    result = runner.invoke(_cmd(default_unit="m"), ["--wait", "3s"])
    assert float(result.output) == 3.0


def test_invalid_default_unit_rejected():
    with pytest.raises(ValueError):
        click.Duration(default_unit="years")


def test_min_greater_than_max_rejected():
    with pytest.raises(ValueError):
        click.Duration(min=timedelta(hours=2), max=timedelta(hours=1))


def test_bounds_are_inclusive(runner):
    cli = _cmd(min=timedelta(seconds=10), max=timedelta(minutes=1))
    assert runner.invoke(cli, ["--wait", "10s"]).exit_code == 0
    assert runner.invoke(cli, ["--wait", "1m"]).exit_code == 0


def test_below_minimum(runner):
    cli = _cmd(min=timedelta(seconds=10))
    result = runner.invoke(cli, ["--wait", "9s"])
    assert result.exit_code == 2
    assert "shorter than the minimum duration" in result.output
    assert "0:00:10" in result.output


def test_above_maximum(runner):
    cli = _cmd(max=timedelta(minutes=1))
    result = runner.invoke(cli, ["--wait", "61s"])
    assert result.exit_code == 2
    assert "longer than the maximum duration" in result.output
    assert "0:01:00" in result.output


def test_default_value_is_converted(runner):
    @click.command()
    @click.option("--wait", type=click.Duration(), default="2m", show_default=True)
    def cli(wait):
        click.echo(wait.total_seconds())

    assert runner.invoke(cli, []).output.strip() == "120.0"
    help_text = runner.invoke(cli, ["--help"]).output
    assert "--wait DURATION" in help_text


def test_numeric_python_values():
    d = click.Duration(default_unit="m")
    assert d.convert(2, None, None) == timedelta(minutes=2)
    assert d.convert(0.5, None, None) == timedelta(seconds=30)
    with pytest.raises(click.BadParameter):
        d.convert(-1, None, None)


def test_info_dict():
    info = click.Duration(min=timedelta(seconds=1), default_unit="ms").to_info_dict()
    assert info == {
        "param_type": "Duration",
        "name": "duration",
        "min": 1.0,
        "max": None,
        "default_unit": "ms",
    }


def test_envvar_source(runner):
    result = runner.invoke(_cmd(), [], env={"WAIT": "1m"}, auto_envvar_prefix=None)
    # Without an envvar configured, the option stays None.
    assert result.output.strip() == "none"

    @click.command()
    @click.option("--wait", type=click.Duration(), envvar="APP_WAIT")
    def cli(wait):
        click.echo(wait.total_seconds())

    result = CliRunner().invoke(cli, [], env={"APP_WAIT": "1m30s"})
    assert result.output.strip() == "90.0"


def test_equal_min_and_max_allowed(runner):
    d = click.Duration(min=timedelta(minutes=1), max=timedelta(minutes=1))
    assert d.convert("60s", None, None) == timedelta(minutes=1)


def test_zero_python_number_is_valid():
    assert click.Duration().convert(0, None, None) == timedelta(0)
    assert click.Duration().convert(0.0, None, None) == timedelta(0)


def test_negative_python_number_message():
    with pytest.raises(click.BadParameter, match="is not a valid duration"):
        click.Duration().convert(-3, None, None)


def test_bool_is_not_a_number():
    with pytest.raises(click.BadParameter, match="is not a valid duration"):
        click.Duration().convert(True, None, None)


def test_repr():
    assert repr(click.Duration()) == "Duration"
