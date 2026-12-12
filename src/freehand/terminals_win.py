"""The terminal pane on Windows: Git Bash in a ConPTY (through pywinpty). Same surface as terminals.Terminal."""
from __future__ import annotations

import os
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from freehand.runtime import winplat


class _Process:
    """What the rest of Freehand reads from `terminal.process`: a pid and poll()."""

    def __init__(self, pty: Any) -> None:
        self._pty = pty
        self.pid = pty.pid

    def poll(self) -> int | None:
        if self._pty.isalive():
            return None
        return self._pty.exitstatus or 0


class WindowsTerminal:
    def __init__(self, cwd: Path, owner: str) -> None:
        from winpty import PtyProcess
        self.id, self.owner, self.cwd, self.name = uuid.uuid4().hex, owner, str(cwd), ""
        self.lock = threading.Lock()
        self.output, self.offset = "", 0
        self.started = time.time()
        env = winplat.shell_defaults({**os.environ, "TERM": "xterm-256color", "COLORTERM": "truecolor"})
        try:
            bash = winplat.find_bash()
        except winplat.BashNotFound as e:
            raise ValueError(str(e)) from None
        pty = PtyProcess.spawn([bash, "--login", "-i"], cwd=str(cwd), env=env, dimensions=(30, 100))
        self._pty = pty
        self.process = _Process(pty)
        threading.Thread(target=self._read, daemon=True, name="freehand-terminal").start()

    def _read(self) -> None:
        try:
            while True:
                data = self._pty.read(16384)
                if not data:
                    if not self._pty.isalive():
                        break
                    continue
                with self.lock:
                    self.output += data
                    cut = max(0, len(self.output) - 1_000_000)
                    self.output = self.output[cut:]
                    self.offset += cut
        except (EOFError, OSError):
            pass

    def read(self, after: int = 0) -> dict[str, Any]:
        with self.lock:
            return {"id": self.id, "cwd": self.cwd, "owner": self.owner, "started": self.started, "name": self.name,
                    "output": self.output[max(0, after - self.offset):], "reset": after < self.offset,
                    "cursor": self.offset + len(self.output), "exit": self.process.poll()}

    def write(self, text: str) -> None:
        if self.process.poll() is not None:
            raise ValueError("This terminal has exited. Start a new terminal.")
        if len(text.encode()) > 65536:
            raise ValueError("Terminal input is limited to 64 KB.")
        try:
            self._pty.write(text)
        except (OSError, EOFError):
            raise ValueError("This terminal has closed.") from None

    def resize(self, rows: int, cols: int) -> None:
        if self.process.poll() is None:
            self._pty.setwinsize(max(2, min(rows, 200)), max(10, min(cols, 500)))

    def close(self) -> None:
        if self.process.poll() is not None:
            return
        subprocess.run(["taskkill", "/PID", str(self.process.pid), "/T", "/F"], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False)
        try:
            self._pty.close(force=True)
        except Exception:  # noqa: BLE001
            pass
