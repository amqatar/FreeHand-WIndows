"""Saved local environments: a name, folders and KEY=value variables, kept in a private file."""
from __future__ import annotations

import os
import stat

import pytest

from freehand import environments


def test_parse_variables_keeps_equals_and_strips_carriage_return():
    text = "# a comment\r\nTOKEN=a=b c\r\n\r\nEMPTY=\r\nQUOTED=\"x y\"\r\n"
    assert environments.parse_variables(text) == {"TOKEN": "a=b c", "EMPTY": "", "QUOTED": '"x y"'}


def test_parse_variables_names_the_bad_line():
    with pytest.raises(environments.EnvironmentError, match="line 2"):
        environments.parse_variables("GOOD=1\n1BAD=2\n")
    with pytest.raises(environments.EnvironmentError, match="line 3"):
        environments.parse_variables("A=1\n\nno equals sign\n")


def test_format_variables_round_trips():
    variables = {"A": "1", "B": "two words", "C": "x=y"}
    assert environments.parse_variables(environments.format_variables(variables)) == variables


def test_save_load_delete_round_trip(tmp_path):
    made = environments.save("Work", [str(tmp_path)], {"A": "1"})
    assert environments.load() == [made]
    assert environments.get(made["id"])["variables"] == {"A": "1"}
    changed = environments.save("Work 2", [str(tmp_path)], {"A": "2"}, env_id=made["id"])
    assert changed["id"] == made["id"]
    assert [e["name"] for e in environments.load()] == ["Work 2"]
    environments.delete(made["id"])
    assert environments.load() == []


def test_save_refuses_a_duplicate_name_in_any_case(tmp_path):
    environments.save("Work", [str(tmp_path)], {})
    with pytest.raises(environments.EnvironmentError, match="already"):
        environments.save("work", [str(tmp_path)], {})


def test_save_refuses_an_empty_name_and_unknown_id(tmp_path):
    with pytest.raises(environments.EnvironmentError):
        environments.save("  ", [str(tmp_path)], {})
    with pytest.raises(environments.EnvironmentError, match="No such"):
        environments.get("nope")
    with pytest.raises(environments.EnvironmentError, match="No such"):
        environments.save("X", [], {}, env_id="nope")


@pytest.mark.skipif(not hasattr(os, "getuid"), reason="file modes are a POSIX notion")
def test_file_is_private_on_posix(tmp_path):
    environments.save("Work", [str(tmp_path)], {"A": "1"})
    assert stat.S_IMODE(environments.path().stat().st_mode) == 0o600


def test_a_damaged_file_reads_as_no_environments():
    environments.path().parent.mkdir(parents=True, exist_ok=True)
    environments.path().write_text("{not json", encoding="utf-8")
    assert environments.load() == []


def test_session_overrides_adds_to_the_global_set_and_keeps_other_keys():
    env = {"variables": {"A": "2", "B": "3"}}
    out = environments.session_overrides(env, {"inherit": "core", "set": {"A": "1", "Z": "9"}})
    assert out == {"shell_environment_policy": {"inherit": "core", "set": {"A": "2", "B": "3", "Z": "9"}}}


def test_session_overrides_without_a_global_policy_or_variables():
    assert environments.session_overrides({"variables": {"A": "1"}}, None) == {
        "shell_environment_policy": {"set": {"A": "1"}}}
    assert environments.session_overrides({"variables": {}}, None) == {}
