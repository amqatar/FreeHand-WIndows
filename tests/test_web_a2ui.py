"""A2UI in the chat: parsing, data, drawing, streaming and actions in a real browser, without model calls."""
from __future__ import annotations

import json

import pytest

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


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
