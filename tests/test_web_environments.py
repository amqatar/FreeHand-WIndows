"""The welcome page's environment chip: create one in the dialog, pick it, and the conversation starts there."""
from __future__ import annotations

import json

import pytest

from freehand import server, session
import test_web_e2e as e2e
import test_workbench as wb

client = wb.client
chrome_page = e2e.chrome_page


@pytest.fixture(autouse=True)
def connected(monkeypatch):
    """The welcome page offers a folder and an environment only once a model is connected."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-not-used-no-request-is-made")


CLICK_BY_TEXT = ("(text) => { const b = [...document.querySelectorAll('dialog[open] button')]"
                 ".find((x) => x.textContent.startsWith(text)); if (!b) return false; b.click(); return true; }")


def press(page, text):
    page.wait_for(f"({CLICK_BY_TEXT})({json.dumps(text)})")


def open_new_environment_dialog(page, client):
    page.navigate(server.address(client.httpd, client.hub))
    page.wait_for("Boolean(document.querySelector('.welcome .env'))")
    page.eval("document.querySelector('.welcome .env').click()")
    press(page, "New environment")
    page.wait_for("Boolean(document.querySelector('dialog[open] .env-form'))")


def fill(page, name, folders, variables):
    page.eval("""(() => {
      const f = document.querySelector('dialog[open] .env-form');
      const set = (el, v) => { el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); };
      set(f.querySelector('input[type=text]'), %s);
      set(f.querySelector('textarea[aria-label=Folders]'), %s);
      set(f.querySelector('textarea[aria-label="Environment variables"]'), %s);
    })()""" % (json.dumps(name), json.dumps(folders), json.dumps(variables)))


def test_picking_an_environment_starts_the_session_in_its_folder(client, chrome_page):
    folder = client.hub.cwd / "work"
    folder.mkdir()
    session.set_trust(folder, True)
    open_new_environment_dialog(chrome_page, client)
    fill(chrome_page, "Work", str(folder), "MYVAR=hello world\n")
    chrome_page.eval("document.querySelector('dialog[open] .env-form').requestSubmit()")
    chrome_page.wait_for("view.environment && view.environment.name === 'Work' && view.cwd !== null")
    assert chrome_page.eval("document.querySelector('.welcome .env b').textContent") == "Work"
    sid = chrome_page.eval("createSession()")
    assert sid
    d = session.sessions_dir() / sid
    assert json.loads((d / "session.json").read_text())["cwd"] == str(folder.resolve())
    assert json.loads((d / "config.json").read_text())["shell_environment_policy"] == {
        "set": {"MYVAR": "hello world"}}


def test_environment_dialog_refuses_a_bad_variable_line_and_names_it(client, chrome_page):
    open_new_environment_dialog(chrome_page, client)
    fill(chrome_page, "Broken", str(client.hub.cwd), "A=1\n9X=2\n")
    chrome_page.eval("document.querySelector('dialog[open] .env-form').requestSubmit()")
    chrome_page.wait_for("document.querySelector('dialog[open] .env-error').textContent.includes('line 2')")
    assert chrome_page.eval("Boolean(document.querySelector('dialog[open] .env-form'))")   # still open to fix it
    assert client.request("/api/environments")[1]["environments"] == []


def test_choosing_another_project_clears_the_environment(client, chrome_page):
    _, made = client.request("/api/environments", {"name": "Work", "folders": [str(client.hub.cwd)],
                                                   "variables_text": "A=1"})
    chrome_page.navigate(server.address(client.httpd, client.hub))
    chrome_page.wait_for("Boolean(document.querySelector('.welcome .env'))")
    chrome_page.eval("document.querySelector('.welcome .env').click()")
    press(chrome_page, "Work")
    chrome_page.wait_for("view.environment && view.environment.id === %s" % json.dumps(made["id"]))
    chrome_page.eval("openFolder(null)")
    chrome_page.wait_for("view.environment === null")
