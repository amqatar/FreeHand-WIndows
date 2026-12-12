"""A2UI in the chat: parsing, data, drawing, streaming and actions in a real browser, without model calls."""
from __future__ import annotations

import json

import pytest

from browser_ui import click
import test_web_timeline as timeline

page = timeline.page


def msg(**body):
    return {"version": "1.0", **body}


def surface(components, data=None, surface_id="s1"):
    body = {"surfaceId": surface_id, "components": components}
    if data is not None:
        body["dataModel"] = data
    return msg(createSurface=body)


def parse(page, text):
    return page.eval(f"a2uiParse({json.dumps(text)})")


# ---- parser and data store -------------------------------------------------------------------------------------------

def test_parse_accepts_object_array_and_lines(page):
    one = surface([{"id": "root", "component": "Text", "text": "hi"}])
    assert len(parse(page, json.dumps(one))["messages"]) == 1
    assert len(parse(page, json.dumps([one, msg(deleteSurface={"surfaceId": "s1"})]))["messages"]) == 2
    lines = json.dumps(one) + "\n" + json.dumps(msg(deleteSurface={"surfaceId": "s1"}))
    assert len(parse(page, lines)["messages"]) == 2


def test_parse_rejects_bad_json_version_and_oversize(page):
    text = {"id": "root", "component": "Text", "text": "x"}
    assert parse(page, '{"version": "1.0", "createSurface": {"surfaceId": "a"') is None      # half streamed
    assert parse(page, json.dumps({"version": "0.8", "createSurface": {"surfaceId": "a"}})) is None
    assert parse(page, json.dumps({"version": "1.0", "surfaceUpdate": {"surfaceId": "a"}})) is None
    assert parse(page, json.dumps(surface([{**text, "text": "x" * 70000}]))) is None
    assert parse(page, json.dumps(surface([{**text, "id": f"c{i}"} for i in range(201)]))) is None
    assert parse(page, json.dumps(surface([{**text, "id": f"c{i}"} for i in range(200)]))) is not None
    chain = [{"id": "root" if i == 0 else f"n{i}", "component": "Column",
              "children": [f"n{i + 1}"]} for i in range(13)] + [{"id": "n13", "component": "Text", "text": "x"}]
    assert parse(page, json.dumps(surface(chain))) is None
    assert parse(page, json.dumps(surface(chain[:11] + [{"id": "n11", "component": "Text", "text": "x"}]))) is not None


def test_store_create_update_delete(page):
    got = page.eval("""(() => {
      const s = a2uiStore();
      s.apply({version: "1.0", createSurface: {surfaceId: "a", components: [{id: "root", component: "Text", text: "1"}],
        dataModel: {name: "Ann"}}});
      s.apply({version: "1.0", updateComponents: {surfaceId: "a",
        components: [{id: "root", component: "Text", text: "2"}]}});
      s.apply({version: "1.0", updateDataModel: {surfaceId: "a", path: "/age", value: 7}});
      const first = [s.surfaces.get("a").components.get("root").text, s.read("a", "/name"), s.read("a", "/age")];
      s.apply({version: "1.0", updateDataModel: {surfaceId: "a", path: "/name", value: null}});
      const gone = s.read("a", "/name");
      s.apply({version: "1.0", deleteSurface: {surfaceId: "a"}});
      return [first, gone === undefined, s.surfaces.has("a")];
    })()""")
    assert got == [["2", "Ann", 7], True, False]


def test_pointer_read_write_and_relative_scope(page):
    got = page.eval("""(() => {
      const s = a2uiStore();
      s.apply({version: "1.0", createSurface: {surfaceId: "a",
        dataModel: {items: [{n: "x"}, {n: "y"}], "a/b": 1, "m~n": 2}}});
      s.write("a", "/form/name", "Bo");
      s.write("a", "n", "z", "/items/1");
      return [s.read("a", "/items/1/n"), s.read("a", "n", "/items/0"), s.read("a", "/a~1b"), s.read("a", "/m~0n"),
        s.read("a", "/form/name"), s.read("a", "/nothing/here")];
    })()""")
    assert got == ["z", "x", 1, 2, "Bo", None]


def test_pointer_refuses_proto_segments(page):
    got = page.eval("""(() => {
      const s = a2uiStore();
      s.apply({version: "1.0", createSurface: {surfaceId: "a", dataModel: {}}});
      const ok = [s.write("a", "/__proto__/polluted", 1), s.write("a", "/constructor/prototype/polluted", 1),
        s.write("a", "n/__proto__/x", 1, "/y")];
      s.apply({version: "1.0", updateDataModel: {surfaceId: "a", path: "/__proto__/polluted", value: 1}});
      return [ok, ({}).polluted === undefined, s.read("a", "/__proto__") === undefined,
        s.read("a", "/toString") === undefined];
    })()""")
    assert got == [[False, False, False], True, True, True]


# ---- drawing ---------------------------------------------------------------------------------------------------------

def mount(page, components, data=None, readonly=False, surface_id="s1"):
    messages = [surface(components, data, surface_id)]
    page.eval(f"""(() => {{
      window.actions = [];
      const host = document.createElement('div');
      host.id = 'host';
      log.replaceChildren(host);
      window.m = a2uiMount(host, {json.dumps(messages)},
        {{readOnly: {json.dumps(readonly)}, onAction: (event) => {{ window.actions.push(event); }}}});
    }})()""")


def text(id, value, **more):
    return {"id": id, "component": "Text", "text": value, **more}


def test_draws_each_component(page):
    mount(page, [
        {"id": "root", "component": "Card", "child": "col"},
        {"id": "col", "component": "Column", "children": ["h", "row", "list", "div", "tabs", "name", "ok", "pick",
                                                          "many", "vol", "ico", "btn"]},
        text("h", "# Title", variant="body"),
        {"id": "row", "component": "Row", "children": ["a", "b"]},
        text("a", "A", weight=1), text("b", "B", variant="caption"),
        {"id": "list", "component": "List", "direction": "horizontal", "children": ["a"]},
        {"id": "div", "component": "Divider"},
        {"id": "tabs", "component": "Tabs", "tabs": [{"title": "One", "child": "t1"}, {"title": "Two", "child": "t2"}]},
        text("t1", "first"), text("t2", "second"),
        {"id": "name", "component": "TextField", "label": "Name", "value": {"@path": "/name"}},
        {"id": "ok", "component": "CheckBox", "label": "Agree", "value": {"@path": "/agree"}},
        {"id": "pick", "component": "ChoicePicker", "variant": "mutuallyExclusive", "label": "Way",
         "options": [{"label": "Email", "value": "e"}, {"label": "Phone", "value": "p"}], "value": {"@path": "/way"}},
        {"id": "many", "component": "ChoicePicker", "variant": "multipleSelection", "displayStyle": "chips",
         "options": [{"label": "X", "value": "x"}, {"label": "Y", "value": "y"}], "value": {"@path": "/many"}},
        {"id": "vol", "component": "Slider", "label": "Level", "min": 0, "max": 10, "value": {"@path": "/vol"}},
        {"id": "ico", "component": "Icon", "name": "check"},
        {"id": "btn", "component": "Button", "variant": "primary", "child": "bt",
         "action": {"event": {"name": "go", "context": {}}}},
        text("bt", "Go"),
    ], {"name": "Ann", "agree": True, "way": ["p"], "many": ["y"], "vol": 4})
    got = page.eval("""(() => {
      const q = (s) => document.querySelector('#host ' + s);
      return [q('.a2ui-card .a2ui-col') !== null, q('.a2ui-text[data-level="1"]').textContent,
        q('.a2ui-text.caption').textContent, q('.a2ui-list.a2ui-row') !== null, q('hr.a2ui-divider') !== null,
        q('input[type=text]').value, q('input[type=checkbox]').checked,
        q('input[type=radio]:checked').value, [...document.querySelectorAll('#host .chips input:checked')]
          .map(i => i.value).join(), q('input[type=range]').value, q('svg.a2ui-icon path').getAttribute('d').length > 5,
        q('button.a2ui-button.primary').textContent, q('.a2ui-tab[aria-selected=true]').textContent,
        q('.a2ui-tabpanel:not([hidden])').textContent];
    })()""")
    assert got == [True, "Title", "B", True, True, "Ann", True, "p", "y", "4", True, "Go", "One", "first"]
    # keyboard: arrow right selects the second tab and shows its panel
    page.eval("document.querySelector('.a2ui-tab').dispatchEvent("
              "new KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true}))")
    assert page.eval("document.querySelector('.a2ui-tabpanel:not([hidden])').textContent") == "second"
    assert page.eval("document.activeElement.textContent") == "Two"


def test_binding_updates_text_when_field_typed(page):
    mount(page, [
        {"id": "root", "component": "Column", "children": ["name", "hello"]},
        {"id": "name", "component": "TextField", "label": "Name", "value": {"@path": "/name"}},
        text("hello", {"@call": "formatString", "args": {"value": "Hello ${/name}!"}}),
    ], {"name": "Ann"})
    assert page.eval("document.querySelector('.a2ui-text').textContent") == "Hello Ann!"
    page.eval("""(() => { const i = document.querySelector('#host input'); i.focus(); i.value = 'Bo';
      i.dispatchEvent(new Event('input', {bubbles: true})); })()""")
    assert page.eval("document.querySelector('.a2ui-text').textContent") == "Hello Bo!"
    assert page.eval("m.store.read('s1', '/name')") == "Bo"
    assert page.eval("document.activeElement === document.querySelector('#host input')")


def test_template_children_repeat_per_item(page):
    mount(page, [
        {"id": "root", "component": "List", "children": {"path": "/items", "componentId": "row"}},
        {"id": "row", "component": "Row", "children": ["label"]},
        text("label", {"@path": "name"}),
    ], {"items": [{"name": "one"}, {"name": "two"}, {"name": "three"}]})
    assert page.eval("[...document.querySelectorAll('#host .a2ui-text')].map(n => n.textContent).join()") == \
        "one,two,three"


def test_hostile_text_is_inert(page):
    evil = "<img src=x onerror=window.hit=1><script>window.hit=2</script>"
    mount(page, [{"id": "root", "component": "Column", "children": ["a", "b", "c"]},
                 text("a", evil), {"id": "b", "component": "Button", "child": "a",
                                   "action": {"event": {"name": evil, "context": {}}}},
                 {"id": "c", "component": "TextField", "label": evil, "value": evil}])
    assert page.eval("window.hit === undefined")
    assert page.eval("document.querySelector('#host img, #host script') === null")
    assert page.eval("document.querySelector('#host .a2ui-text').textContent") == evil


def test_links_only_http_https(page):
    mount(page, [{"id": "root", "component": "Row", "children": ["bad", "worse", "good"]},
                 text("t", "x"),
                 {"id": "bad", "component": "Button", "child": "t",
                  "action": {"functionCall": {"@call": "openUrl", "args": {"url": "javascript:window.hit=1"}}}},
                 {"id": "worse", "component": "Button", "child": "t",
                  "action": {"functionCall": {"@call": "openUrl", "args": {"url": "data:text/html,<b>x</b>"}}}},
                 {"id": "good", "component": "Button", "child": "t",
                  "action": {"functionCall": {"@call": "openUrl", "args": {"url": "https://example.org/a"}}}}])
    page.eval("window.opened = []; window.open = (...args) => { window.opened.push(args); return null; }")
    page.eval("document.querySelectorAll('#host button').forEach(b => b.click())")
    assert page.eval("window.opened") == [["https://example.org/a", "_blank", "noopener,noreferrer"]]
    assert page.eval("window.hit === undefined && document.querySelector('#host a') === null")


def test_remote_image_not_loaded_and_data_image_is(page):
    pixel = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kg"
             "AAAABJRU5ErkJggg==")
    mount(page, [{"id": "root", "component": "Row", "children": ["remote", "local"]},
                 {"id": "remote", "component": "Image", "url": "https://example.org/x.png", "description": "far"},
                 {"id": "local", "component": "Image", "url": pixel, "description": "near"}])
    assert page.eval("document.querySelectorAll('#host img').length") == 1
    assert page.eval("document.querySelector('#host img').alt") == "near"
    assert page.eval("document.querySelector('#host .a2ui-unknown').textContent") == "(image: far)"


def test_cycle_and_missing_child_do_not_hang(page):
    mount(page, [{"id": "root", "component": "Column", "children": ["loop", "ghost"]},
                 {"id": "loop", "component": "Card", "child": "root"}])
    assert page.eval("document.querySelectorAll('#host .a2ui-unknown').length") >= 2


def test_unknown_component_shows_placeholder_with_name(page):
    mount(page, [{"id": "root", "component": "Column", "children": ["v", "t"]},
                 {"id": "v", "component": "Video", "url": "https://example.org/v.mp4"}, text("t", "still here")])
    assert page.eval("document.querySelector('#host .a2ui-unknown').textContent") == "(Video)"
    assert page.eval("document.querySelector('#host .a2ui-text').textContent") == "still here"


def test_fields_have_labels_and_are_keyboard_reachable(page):
    mount(page, [{"id": "root", "component": "Column", "children": ["n", "c"]},
                 {"id": "n", "component": "TextField", "label": "Your name", "value": {"@path": "/n"}},
                 {"id": "c", "component": "CheckBox", "label": "Agree", "value": {"@path": "/c"}}],
          {"n": "", "c": False})
    assert page.eval("[...document.querySelectorAll('#host input')].every(i => i.labels.length === 1)")
    assert page.eval("[...document.querySelectorAll('#host input')].every(i => i.tabIndex === 0)")
    assert page.eval("document.querySelector('#host input').labels[0].textContent") == "Your name"


# ---- in a reply ------------------------------------------------------------------------------------------------------

FORM = [
    {"id": "root", "component": "Column", "children": ["name", "hello"]},
    {"id": "name", "component": "TextField", "label": "Name", "value": {"@path": "/name"}},
    {"id": "hello", "component": "Text", "text": {"@path": "/name"}},
]


def block(*messages):
    return "```a2ui\n" + "\n".join(json.dumps(m) for m in messages) + "\n```"


def reply(page, source):
    page.eval(f"""(() => {{
      window.node = el('div', 'say');
      log.replaceChildren(node);
      renderMarkdown(node, {json.dumps(source)});
    }})()""")


def test_closed_valid_fence_becomes_ui(page):
    reply(page, "Here you go:\n\n" + block(surface(FORM, {"name": "Ann"})) + "\n\nDone.")
    assert page.eval("document.querySelectorAll('.say .a2ui-surface').length") == 1
    assert page.eval("document.querySelector('.say .code') === null")
    assert page.eval("document.querySelector('.say input').value") == "Ann"
    assert page.eval("[...document.querySelectorAll('.say > p')].map(p => p.textContent).join('|')") == \
        "Here you go:|Done."


def test_open_or_invalid_fence_stays_code(page):
    reply(page, "```a2ui\n" + json.dumps(surface(FORM))[:40])
    assert page.eval("document.querySelectorAll('.say .code').length") == 1
    reply(page, "```a2ui\n{not json}\n```")
    assert page.eval("document.querySelectorAll('.say .code').length") == 1
    assert page.eval("document.querySelector('.say .a2ui-host') === null")
    reply(page, "```a2ui\n" + json.dumps({"version": "0.8", "surfaceUpdate": {}}) + "\n```")
    assert page.eval("document.querySelectorAll('.say .code').length") == 1


def test_streaming_shows_code_until_the_close_then_ui(page):
    source = block(surface(FORM, {"name": "Ann"}))
    page.eval(f"""(() => {{
      window.node = el('div', 'say');
      log.replaceChildren(node);
      const text = {json.dumps(source)}, seen = [];
      for (let k = 1; k <= text.length; k += 7) {{
        renderMarkdown(node, text.slice(0, k));
        seen.push(node.querySelector('.a2ui-surface') !== null);
      }}
      renderMarkdown(node, text);
      window.seen = seen;
    }})()""")
    seen = page.eval("window.seen")
    assert not any(seen[:-1]) and page.eval("document.querySelectorAll('.say .a2ui-surface').length") == 1


def test_rerender_keeps_typed_value_and_focus(page):
    source = "Intro\n\n" + block(surface(FORM, {"name": ""}))
    reply(page, source)
    page.eval("""(() => { const i = document.querySelector('.say input'); window.first = i; i.focus();
      i.value = 'Typed'; i.dispatchEvent(new Event('input', {bubbles: true})); })()""")
    page.eval(f"renderMarkdown(node, {json.dumps(source + chr(10) + chr(10) + 'More text arriving')})")
    assert page.eval("document.querySelector('.say input') === window.first")
    assert page.eval("document.querySelector('.say input').value") == "Typed"
    assert page.eval("document.activeElement === window.first")
    assert "More text arriving" in page.eval("node.textContent")


def test_second_block_same_surface_updates_in_place(page):
    update = msg(updateDataModel={"surfaceId": "s1", "path": "/name", "value": "Changed"})
    reply(page, block(surface(FORM, {"name": "Ann"})) + "\n\nlater\n\n" + block(update))
    assert page.eval("document.querySelectorAll('.say .a2ui-surface').length") == 1
    assert page.eval("document.querySelector('.say input').value") == "Changed"
    assert page.eval("document.querySelector('.say > .a2ui-host:last-of-type').hidden") is True


# ---- actions ---------------------------------------------------------------------------------------------------------

ASK = [
    {"id": "root", "component": "Column", "children": ["name", "go"]},
    {"id": "name", "component": "TextField", "label": "Name", "value": {"@path": "/name"}},
    {"id": "go", "component": "Button", "variant": "primary", "child": "gt",
     "action": {"event": {"name": "submit", "userMessage": "Send my name",
                          "context": {"who": {"@path": "/name"}, "fixed": 7}}}},
    {"id": "gt", "component": "Text", "text": "Send"},
]


def fake_service(page, session="test-session"):
    page.eval(f"""(() => {{
      window.posts = [];
      view.session = {json.dumps(session)};
      window.api = async (path, body) => {{ window.posts.push([path, body]); return {{result: 'started'}}; }};
      window.setState = () => {{}};                  // the server's state is not what is under test
      window.loadOverview = async () => ({{}});
    }})()""")


def test_button_sends_user_message_with_resolved_context(page):
    fake_service(page)
    reply(page, block(surface(ASK, {"name": "Ann"})))
    page.eval("""(() => { const i = document.querySelector('.say input'); i.value = 'Bo';
      i.dispatchEvent(new Event('input', {bubbles: true})); })()""")
    click(page, ".say .a2ui-button")
    page.wait_for("window.posts.length === 1")
    path, body = page.eval("window.posts[0]")
    assert path == "/api/sessions/test-session/message" and body["mode"] == "steer" and body["images"] == []
    head, fenced = body["text"].split("\n\n", 1)
    assert head == "Send my name" and fenced.startswith("```json\n") and fenced.endswith("\n```")
    assert json.loads(fenced[len("```json\n"):-len("\n```")]) == {"a2ui_action": {
        "name": "submit", "surfaceId": "s1", "sourceComponentId": "go", "context": {"who": "Bo", "fixed": 7}}}


def test_composer_draft_untouched_by_action(page):
    fake_service(page)
    reply(page, block(surface(ASK, {"name": "Ann"})))
    page.eval("input.value = 'my draft'")
    click(page, ".say .a2ui-button")
    page.wait_for("window.posts.length === 1")
    assert page.eval("input.value") == "my draft"


def test_surface_read_only_after_click_no_double_send(page):
    fake_service(page)
    reply(page, block(surface(ASK, {"name": "Ann"})))
    page.eval("const a = document.querySelector('.say .a2ui-button'); a.click(); a.click()")
    page.wait_for("window.posts.length >= 1")
    assert page.eval("window.posts.length") == 1
    assert page.eval("document.querySelector('.say .a2ui-button').disabled && "
                     "document.querySelector('.say input').disabled")
    assert page.eval("document.querySelector('.say .a2ui').classList.contains('a2ui-readonly')")


def test_failed_send_gives_the_buttons_back_with_a_notice(page):
    fake_service(page)
    page.eval("window.api = async () => { throw new Error('offline right now'); }")
    reply(page, block(surface(ASK, {"name": "Ann"})))
    page.eval("document.querySelector('.say .a2ui-button').click()")
    page.wait_for("document.querySelector('#notice').textContent.includes('offline right now')")
    assert page.eval("!document.querySelector('.say .a2ui-button').disabled")


def test_action_without_a_session_shows_a_notice_and_sends_nothing(page):
    fake_service(page, session=None)
    reply(page, block(surface(ASK, {"name": "Ann"})))
    page.eval("document.querySelector('.say .a2ui-button').click()")
    page.wait_for("!document.querySelector('#notice').hidden")
    assert page.eval("window.posts.length") == 0
    assert page.eval("!document.querySelector('.say .a2ui-button').disabled")


def test_replayed_history_is_read_only_except_the_newest_unanswered(page):
    events = []
    for n in range(2):
        events += [{"type": "user", "n": n, "at": 1732500000 + n * 60, "text": f"question {n}"},
                   {"type": "assistant", "at": 1732500001 + n * 60,
                    "text": block(surface(ASK, {"name": "Ann"}, surface_id=f"s{n}"))},
                   {"type": "turn_end", "at": 1732500002 + n * 60, "status": "done"}]
    fake_service(page)
    page.eval(f"drawHistory({json.dumps(events)})")
    page.wait_for("document.querySelectorAll('#log .a2ui-surface').length === 2")
    states = page.eval("[...document.querySelectorAll('#log .a2ui-button')].map(b => b.disabled)")
    assert states == [True, False]
    page.eval("document.querySelectorAll('#log .a2ui-button')[0].click()")
    assert page.eval("window.posts.length") == 0
    # the person's own next message closes the newest one as well
    page.eval("show({type: 'user', n: 2, text: 'next'})")
    assert page.eval("[...document.querySelectorAll('#log .a2ui-button')].every(b => b.disabled)")


# ---- the skill file --------------------------------------------------------------------------------------------------

def test_skill_examples_are_valid_and_draw(page):
    import re
    from freehand import session
    skill = (session.bundled_skills() / "a2ui" / "SKILL.md").read_text(encoding="utf-8")
    sources = re.findall(r"```a2ui\n(.*?)\n```", skill, re.S)
    assert len(sources) == 2
    for source in sources:
        reply(page, f"```a2ui\n{source}\n```")
        assert page.eval("document.querySelectorAll('.say .a2ui-surface').length") == 1
        assert page.eval("document.querySelector('.say .a2ui-unknown') === null")


# ---- found in review -------------------------------------------------------------------------------------------------

def test_crafted_diamond_tree_does_not_hang_the_parser(page):
    # 3 components per level, two paths into the next level: 2**60 walks without memory of what was measured
    parts = []
    for i in range(60):
        nxt = f"n{i + 1}"
        parts += [{"id": "root" if i == 0 else f"n{i}", "component": "Column", "children": [f"a{i}", f"b{i}"]},
                  {"id": f"a{i}", "component": "Card", "child": nxt},
                  {"id": f"b{i}", "component": "Card", "child": nxt}]
    wide = [{"id": f"w{i}", "component": "Column", "children": [f"w{i + 1}"] * 20} for i in range(10)]
    wide[0]["id"] = "root"
    for components in (parts[:200], wide):
        started = page.eval("performance.now()")
        parse(page, json.dumps(surface(components)))
        assert page.eval("performance.now()") - started < 1500


def test_bad_pointer_writes_and_odd_values_do_not_break_the_reply(page):
    hostile = [
        msg(updateDataModel={"surfaceId": "s1", "path": "/items/length", "value": "x"}),
        msg(updateDataModel={"surfaceId": "s1", "path": "/items/length", "value": 4294967295}),
        msg(updateDataModel={"surfaceId": "s1", "path": "/items/99999999", "value": 1}),
    ]
    comps = [{"id": "root", "component": "Column", "children": ["t", "list"]}, text("t", {"@path": "/x"}),
             {"id": "list", "component": "List", "children": {"path": "/items", "componentId": "t"}}]
    reply(page, block(surface(comps, {"items": [1], "x": {"toString": 0}}), *hostile) + "\n\nafter")
    assert page.eval("document.querySelectorAll('.say .a2ui-surface').length") == 1
    assert page.eval("node.textContent.includes('after')")
    assert page.eval("document.querySelectorAll('.say .a2ui-text').length") <= 3
    # JSON-Patch style append still works, and an index past the cap is refused
    page.eval("""(() => { const s = a2uiStore();
      s.apply({version: '1.0', createSurface: {surfaceId: 'a', dataModel: {items: []}}});
      s.write('a', '/items/-', 'x'); s.write('a', '/items/99999999', 'y');
      window.items = s.read('a', '/items'); })()""")
    assert page.eval("window.items") == ["x"]


def test_slash_or_bang_in_a_button_message_is_not_sent_as_a_command(page):
    fake_service(page)
    for said in ("/review everything", "!rm -rf x"):
        ask = [dict(c) for c in ASK]
        ask[2] = {**ask[2], "action": {"event": {"name": "go", "userMessage": said, "context": {}}}}
        page.eval("window.posts = []")
        reply(page, block(surface(ask, {"name": "Ann"})))
        page.eval("document.querySelector('.say .a2ui-button').click()")
        page.wait_for("window.posts.length === 1")
        assert page.eval("window.posts[0][1].text").startswith("```json")


def test_button_shows_what_it_will_say_before_the_click(page):
    reply(page, block(surface(ASK, {"name": "Ann"})))
    assert page.eval("document.querySelector('.say .a2ui-button').title") == "Send my name"


def test_link_buttons_stay_usable_and_a_locked_surface_stays_locked(page):
    fake_service(page)
    link = [{"id": "root", "component": "Row", "children": ["a", "b"]}, text("t", "Open"),
            {"id": "a", "component": "Button", "child": "t",
             "action": {"functionCall": {"@call": "openUrl", "args": {"url": "https://example.org/"}}}},
            {"id": "b", "component": "Button", "child": "t", "action": {"event": {"name": "x", "context": {}}}}]
    reply(page, block(surface(link)))
    page.eval("window.opened = []; window.open = (...a) => { window.opened.push(a); return null; }")
    page.eval("show({type: 'user', n: 9, text: 'next'})")
    assert page.eval("[...document.querySelectorAll('.say .a2ui-button')].map(b => b.disabled)") == [False, True]
    page.eval("document.querySelector('.say .a2ui-button').click()")
    assert page.eval("window.opened.length") == 1
    # a send that fails after the person moved on must not give the buttons back
    page.eval("document.querySelector('.a2ui-host')._a2ui.setReadOnly(false)")
    assert page.eval("document.querySelectorAll('.say .a2ui-button')[1].disabled")


def test_backslash_and_control_characters_do_not_make_a_remote_image(page):
    page.eval("""window.urls = ['/\\\\evil.example/x.png', '/\\t/evil.example/x.png', '//evil.example/x.png',
      '/ok.png', './ok.png'].map(u => a2uiImageUrl(u))""")
    assert page.eval("window.urls") == ["", "", "", "/ok.png", "./ok.png"]


def test_markdown_file_preview_shows_the_block_as_code(page):
    source = block(surface(FORM))
    page.eval(f"window.html = markdown({json.dumps(source)})")
    assert page.eval("window.html.includes('a2ui-host')") is False
    assert page.eval("window.html.includes('class=\"code')") is True


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
