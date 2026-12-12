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


def test_a_damaged_file_is_reported_and_never_overwritten(tmp_path):
    environments.path().parent.mkdir(parents=True, exist_ok=True)
    environments.path().write_text('{"environments": [{"id": "a", "name": "Keep"},]}', encoding="utf-8")
    before = environments.path().read_text(encoding="utf-8")
    with pytest.raises(environments.EnvironmentError, match="not valid JSON"):
        environments.load()
    with pytest.raises(environments.EnvironmentError, match="not valid JSON"):
        environments.save("New", [str(tmp_path)], {})
    with pytest.raises(environments.EnvironmentError, match="not valid JSON"):
        environments.delete("a")
    assert environments.path().read_text(encoding="utf-8") == before


def test_no_file_yet_is_no_environments():
    assert environments.load() == []


def test_saves_at_the_same_moment_all_land():
    import threading
    errors = []

    def one(n):
        try:
            environments.save(f"Env {n}", [], {"N": str(n)})
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
    threads = [threading.Thread(target=one, args=(n,)) for n in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert sorted(e["name"] for e in environments.load()) == sorted(f"Env {n}" for n in range(20))


def test_an_entry_missing_keys_is_filled_in_not_a_crash():
    environments.path().parent.mkdir(parents=True, exist_ok=True)
    environments.path().write_text('{"environments": [{"id": "b2", "name": "Bare"}, {"id": "c", "name": "Odd", '
                                   '"folders": "x", "variables": ["A"]}]}', encoding="utf-8")
    assert environments.load() == [{"id": "b2", "name": "Bare", "folders": [], "variables": {}},
                                   {"id": "c", "name": "Odd", "folders": [], "variables": {}}]


def test_save_strips_quotes_pasted_around_a_folder():
    made = environments.save("W", ['"C:\\Projects\\x"', " 'D:/y' ", ""], {})
    assert made["folders"] == ["C:\\Projects\\x", "D:/y"]


def test_session_overrides_ignores_a_set_that_is_not_an_object():
    out = environments.session_overrides({"variables": {"A": "1"}}, {"inherit": "core", "set": ["A"]})
    assert out == {"shell_environment_policy": {"inherit": "core", "set": {"A": "1"}}}


def test_session_overrides_adds_to_the_global_set_and_keeps_other_keys():
    env = {"variables": {"A": "2", "B": "3"}}
    out = environments.session_overrides(env, {"inherit": "core", "set": {"A": "1", "Z": "9"}})
    assert out == {"shell_environment_policy": {"inherit": "core", "set": {"A": "2", "B": "3", "Z": "9"}}}


def test_session_overrides_without_a_global_policy_or_variables():
    assert environments.session_overrides({"variables": {"A": "1"}}, None) == {
        "shell_environment_policy": {"set": {"A": "1"}}}
    assert environments.session_overrides({"variables": {}}, None) == {}
