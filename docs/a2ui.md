# A2UI: cards, lists and forms in the chat

[A2UI](https://a2ui.org) is an open format in which a model describes a small interface as JSON and the client
draws it. The Freehand browser window and the desktop app draw it; the terminal shows the JSON as a code block.

Freehand follows version 1.0 and draws a safe part of the basic catalog. Nothing in the JSON is run.

## How the model uses it

The model writes a fenced block tagged `a2ui` in its reply:

````markdown
```a2ui
{"version": "1.0", "createSurface": {"surfaceId": "done", "components": [
  {"id": "root", "component": "Card", "child": "t"},
  {"id": "t", "component": "Text", "text": "## All tests passed"}]}}
```
````

While the block is still being written it shows as code. Once it is complete and valid it becomes the interface.
A block that is not valid A2UI, or is over the limits (64 KB, 200 components, 12 levels), stays a code block.

A later block with the same `surfaceId` updates that surface instead of drawing a second one.

## Teaching the model

Freehand does not add anything to the system prompt for this. The model has to know the format. A skill file that
ships with Freehand tells it. It is not loaded by itself; install it when you want it:

```powershell
freehand skills --install a2ui
```

That copies it to `~/.freehand/skills/a2ui/SKILL.md` (`--force` replaces a copy you already have). From then on the
first message of a session lists it, and the model reads it when a small interface would help. You can also just
paste the rules into a message.

## What is drawn

Text, Row, Column, List, Card, Tabs, Divider, Button, TextField, CheckBox, ChoicePicker, Slider, Icon, and Image
(inline `data:` images only). Video, AudioPlayer, Modal and DateTimeInput are not drawn: they show as a small gray
name, and the rest of the surface still draws. Text is plain; a leading `# `, `## ` or `### ` makes a heading.
`formatString` is the only function supported in values (`"Hello ${/name}"`); `openUrl` is supported on a button.

## Buttons

A button's click comes back as your next message: the button's `userMessage` if it has one, then a `json` block

```json
{"a2ui_action": {"name": "chosen", "surfaceId": "next", "sourceComponentId": "go", "context": {"choice": ["docs"]}}}
```

with the values of the fields at the moment of the click. The model answers it as it would any message. Your draft
in the message box is left alone.

A surface can be answered once. After a click, or once you have sent anything else, its fields and buttons are
greyed out and cannot send again. Reopening an old conversation draws old surfaces the same way.

## Safety

- Text from the model is put on the page as text, never as HTML. No script, style or class comes from the model.
- Only the components above are drawn.
- A button can open an `http` or `https` address in your browser. No other kind of address opens.
- Images load only if they are inline (`data:`); a remote image is not fetched.
- Paths such as `/__proto__/x` in the data are refused.

## Not supported

Remote catalogs, custom components, function calls other than the two above, validation rules (`@checks`) and
sending the whole data model with every action. The older v0.8 message names (`surfaceUpdate`, `beginRendering`)
are not accepted.
