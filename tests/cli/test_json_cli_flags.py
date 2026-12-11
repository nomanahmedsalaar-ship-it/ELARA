"""Tests for boolean JSON output flags in the main CLI parser."""

import pytest

from elara.cli.main import create_parser


@pytest.mark.parametrize(
    "argv, expected_command",
    [
        (["status", "--json"], "status"),
        (["doctor", "--json"], "doctor"),
        (["tools", "list", "--json"], "tools"),
        (["agents", "list", "--json"], "agents"),
        (["config", "show", "--json"], "config"),
        (["rollback", "list", "--json"], "rollback"),
    ],
)
def test_json_flag_is_boolean_for_commands_and_subcommands(argv, expected_command):
    args = create_parser().parse_args(argv)

    assert args.command == expected_command
    assert args.json is True


@pytest.mark.parametrize("argv", [["status"], ["doctor"], ["tools", "list"], ["agents", "list"]])
def test_json_flag_defaults_to_false(argv):
    args = create_parser().parse_args(argv)

    assert args.json is False
