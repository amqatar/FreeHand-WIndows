"""The a2ui skill that ships with Freehand: its front matter, and the command that installs it only on request."""
from __future__ import annotations

from freehand import cli, session


def test_bundled_skill_has_a_name_and_description():
    text = (session.bundled_skills() / "a2ui" / "SKILL.md").read_text(encoding="utf-8")
    meta = session.front_matter(text)
    assert meta["name"] == "a2ui" and len(meta["description"]) > 20
    assert "```a2ui" in text


def test_nothing_is_loaded_until_it_is_installed(isolated_home, tmp_path):
    assert not any(s["name"] == "a2ui" for s in session.skills(tmp_path, project=False))
    target = session.install_skill("a2ui")
    assert target == isolated_home / "skills" / "a2ui" / "SKILL.md" and target.is_file()
    assert [s["name"] for s in session.skills(tmp_path, project=False)] == ["a2ui"]


def test_install_keeps_an_existing_file_unless_forced(isolated_home):
    target = session.install_skill("a2ui")
    target.write_text("---\nname: a2ui\n---\nmine", encoding="utf-8")
    try:
        session.install_skill("a2ui")
    except FileExistsError:
        pass
    else:
        raise AssertionError("an existing skill was overwritten")
    assert target.read_text(encoding="utf-8").endswith("mine")
    session.install_skill("a2ui", force=True)
    assert "```a2ui" in target.read_text(encoding="utf-8")


def test_install_command_and_unknown_name(isolated_home, capsys):
    assert cli.main(["skills", "--install", "a2ui"]) == 0
    assert (isolated_home / "skills" / "a2ui" / "SKILL.md").is_file()
    assert cli.main(["skills", "--install", "a2ui"]) == 1
    assert cli.main(["skills", "--install", "../x"]) == 1
    assert "No bundled skill" in capsys.readouterr().err
