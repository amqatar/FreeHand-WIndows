"""`freehand --env NAME` starts the terminal session in a saved environment's folder with its variables."""
from __future__ import annotations

from freehand import cli, environments


def test_env_flag_unknown_name_lists_saved_names(tmp_path, capsys):
    environments.save("Work", [str(tmp_path)], {})
    environments.save("Home", [str(tmp_path)], {})
    assert cli.main(["--env", "nope"]) == 2
    err = capsys.readouterr().err
    assert 'No environment named "nope".' in err and "Work" in err and "Home" in err


def test_env_flag_with_no_saved_environments_says_so(capsys):
    assert cli.main(["--env", "nope"]) == 2
    assert "none saved" in capsys.readouterr().err.lower()


def test_env_flag_passes_folder_and_variables_to_the_new_session(tmp_path, monkeypatch):
    folder = tmp_path / "work"
    folder.mkdir()
    environments.save("Work", [str(folder)], {"MYVAR": "hello world"})
    seen = {}
    monkeypatch.setattr(cli, "run_interactive",
                        lambda cwd, args, overrides: seen.update(cwd=cwd, overrides=overrides) or 0)
    assert cli.main(["--env", "work"]) == 0                 # the name is matched without regard to case
    assert seen["cwd"] == folder.resolve()
    assert seen["overrides"]["shell_environment_policy"] == {"set": {"MYVAR": "hello world"}}


def test_env_flag_with_a_missing_folder_stops_with_a_plain_message(tmp_path, monkeypatch, capsys):
    environments.save("Work", [str(tmp_path / "gone")], {"A": "1"})
    monkeypatch.setattr(cli, "run_interactive", lambda *a: 0)
    assert cli.main(["--env", "Work"]) == 2
    assert "does not exist" in capsys.readouterr().err


def test_env_flag_also_applies_to_a_print_run(tmp_path, monkeypatch):
    environments.save("Work", [str(tmp_path)], {"A": "1"})
    seen = {}
    monkeypatch.setattr(cli, "run_print", lambda task, cwd, overrides, *a, **k: seen.update(cwd=cwd, o=overrides) or 0)
    assert cli.main(["--env", "Work", "-p", "hi"]) == 0
    assert seen["cwd"] == tmp_path.resolve() and seen["o"]["shell_environment_policy"] == {"set": {"A": "1"}}


def test_env_flag_with_a_subcommand_is_refused_not_ignored(tmp_path, capsys):
    environments.save("Work", [str(tmp_path)], {})
    assert cli.main(["--env", "Work", "sessions"]) == 2
    assert "--env" in capsys.readouterr().err


def test_mcp_add_keeps_its_own_env_option(tmp_path, capsys):
    assert cli.main(["mcp", "add", "x", "--env", "A=1", "--", "echo", "hi"]) == 0


def test_env_flag_with_a_damaged_file_says_why(tmp_path, capsys):
    environments.path().parent.mkdir(parents=True, exist_ok=True)
    environments.path().write_text("{oops", encoding="utf-8")
    assert cli.main(["--env", "Work"]) == 2
    assert "not valid JSON" in capsys.readouterr().err


def test_the_environment_name_is_not_taken_for_the_first_message():
    assert cli.first_message(["--env", "Work", "fix the bug"], {"web"}) == (["--env", "Work"], "fix the bug")
