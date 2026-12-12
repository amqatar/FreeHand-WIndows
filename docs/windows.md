# Freehand on Windows (port, runs from source)

Status: working preview on Windows 11. Not signed, no installer, no auto-update.

## Needs
- Git for Windows (Git Bash). Set `FREEHAND_BASH` to a `bash.exe` if it is somewhere unusual.
- [uv](https://docs.astral.sh/uv/) and Node 22.12 or later.

## Run
```powershell
uv sync --extra dev
uv run freehand login         # sign in yourself
uv run freehand               # terminal session
cd desktop; npm install; npm start   # desktop window
```
`npm run smoke` loads the page in a hidden window and prints one JSON line.

## What the port changes
- The model's `bash` tool and `!command` run through Git Bash (`runtime/winplat.py`).
- File locks, background server and process-tree stop use Windows calls.
- The terminal pane uses a Windows pseudo-terminal (`pywinpty`, `terminals_win.py`).
- The "does not run natively on Windows" block in `cli.py` is removed.

## What works (seen on this PC)
Bash tool (exit codes, timeout kills the whole tree, UTF-8, folder names with spaces), background server, terminal
pane tests, desktop window smoke check, desktop update/release script tests.

Environments (`freehand --env`, the web dialog) are the same on Windows; the variables reach Git Bash commands through the session's environment policy. Their Windows check is listed below.

## What does not, or is not proven
- ACP editor integration (`acp`, `acp_mcp`): needs Unix sockets and `/tmp`. Windows Python has no `AF_UNIX`.
- Persistent MCP servers fall back to normal per-call servers.
- Several upstream tests assume Unix (file modes `0o600`, `/tmp`, `python3`, `/repo/...` paths, closing stdout in a
  child). They fail on Windows without a product bug behind them. See `docs/windows-baseline.md`.
- The full test suite does not finish in one run; one test hangs. Run files one at a time.
- Not proven: a real model turn in the window, the window's look (the smoke screenshot came out blank).
- `npm run app` / `npm run dist` use shell scripts and are not ported.
