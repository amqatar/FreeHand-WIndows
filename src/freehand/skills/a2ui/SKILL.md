---
name: a2ui
description: Show a card, list, form or buttons in the chat instead of plain text, using A2UI. Use when the answer is easier to read or answer as a small interface: a summary card, a choice between options, a short form.
---
The chat window draws a fenced block tagged `a2ui` as a real interface. Write A2UI version 1.0 as JSON inside that
fence, one message per line or an array. Use it only when a small interface helps more than text; say in plain
words what it shows, because a terminal shows the JSON as code.

## Rules
- Every message is `{"version": "1.0", ...}` with exactly one of `createSurface`, `updateComponents`,
  `updateDataModel`, `deleteSurface`. Each names a `surfaceId`.
- `createSurface` carries `components` (a flat list; the entry is the component with id `root`) and an optional
  `dataModel`. A later block with the same `surfaceId` updates that surface.
- Only these components are drawn: Text, Row, Column, List, Card, Tabs, Divider, Button, TextField, CheckBox,
  ChoicePicker, Slider, Image (inline `data:` images only), Icon. Anything else shows as a gray name.
- Children are ids: `"children": ["a", "b"]`, `"child": "a"`; a list from data is
  `"children": {"path": "/items", "componentId": "row"}` and inside it `{"@path": "name"}` is the item's field.
- Text is `"text": "plain"` or `{"@path": "/x"}`; a leading `# ` or `## ` makes a heading. No HTML, no Markdown.
- Inputs bind to the data model: `"value": {"@path": "/name"}`. A ChoicePicker value is a list of strings.
- A Button needs a `child` (a Text) and an `action`:
  `{"event": {"name": "...", "userMessage": "optional words", "context": {"who": {"@path": "/name"}}}}`.
  When it is clicked, the person's next message to you holds `userMessage` and a json block
  `{"a2ui_action": {"name", "surfaceId", "sourceComponentId", "context"}}` with the values filled in. Answer it.
  A surface can be answered once; to ask again, write a new one.
- A link is a Button with `"action": {"functionCall": {"@call": "openUrl", "args": {"url": "https://..."}}}`.
- Keep it small: at most 200 components and 64 KB. A block that is not valid shows as code.

## A card
```a2ui
{"version": "1.0", "createSurface": {"surfaceId": "build", "components": [
  {"id": "root", "component": "Card", "child": "col"},
  {"id": "col", "component": "Column", "children": ["title", "line", "ok"]},
  {"id": "title", "component": "Text", "text": "## Build finished"},
  {"id": "line", "component": "Text", "variant": "caption", "text": "12 tests passed, 0 failed"},
  {"id": "ok", "component": "Icon", "name": "check"}]}}
```

## A choice with a button
```a2ui
{"version": "1.0", "createSurface": {"surfaceId": "next", "components": [
  {"id": "root", "component": "Card", "child": "col"},
  {"id": "col", "component": "Column", "children": ["ask", "pick", "go"]},
  {"id": "ask", "component": "Text", "text": "Which one first?"},
  {"id": "pick", "component": "ChoicePicker", "variant": "mutuallyExclusive",
   "options": [{"label": "Fix the tests", "value": "tests"}, {"label": "Write the docs", "value": "docs"}],
   "value": {"@path": "/choice"}},
  {"id": "go", "component": "Button", "variant": "primary", "child": "gt",
   "action": {"event": {"name": "chosen", "userMessage": "Go with my choice",
                        "context": {"choice": {"@path": "/choice"}}}}},
  {"id": "gt", "component": "Text", "text": "Go"}],
 "dataModel": {"choice": ["tests"]}}}
```
