# Windows baseline (before any port change)

Machine: Windows 11, Python 3.14, uv, Node, Git Bash present. Branch `windows-port`, upstream commit at clone time.
Method: `uv sync --extra dev`, then each `tests/test_*.py` on its own (90 s limit, `-m "not browser"`).
The full suite in one run hangs (>9 min), so one test hangs. Which one is not yet found.

## What works
- `freehand --version`, `freehand web --help`, `import freehand.terminals`.

## Root causes found (error counts from 14 failing test files)
| Cause | Where | Count |
|---|---|---|
| `os.getuid` missing | `src/freehand/runtime/auth.py:79` (runs whenever the home folder is first used) | 351 |
| Deliberate Windows block: "does not run natively on Windows yet" | `src/freehand/cli.py:1198` (`main()` refuses every command except help/version) | 8 + stops the whole CLI |
| `fcntl` missing | `tests/test_acp_mcp.py` via `src/freehand/acp_mcp.py:9`; others | 14 |
| `os.killpg` missing | agent, inputs, copilot, terminals | 2 seen (more hidden behind getuid) |
| Paths: `C:\` vs `/`, `/tmp/...` in tests, `\r`, `\\` separators | file index, images, drafts tests | about 60 |
| Proxy env text empty | shell environment test | 12 |
| Chinese filename wrongly decoded (cp1252 vs UTF-8) | file index test | 4 |

## Not yet known
- The hanging test.
- What fails once `getuid` is fixed (it hides many others).
- Which test failures are only test assumptions (Unix paths) and not product bugs.

## Not run
Browser tests (`-m browser`), Electron tests, real model calls.
