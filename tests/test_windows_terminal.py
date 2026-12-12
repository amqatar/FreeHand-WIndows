"""The terminal pane on Windows: a real pseudo-terminal running Git Bash."""
import time

import pytest

from freehand.runtime import winplat

pytestmark = pytest.mark.skipif(not winplat.IS_WINDOWS, reason="Windows only")


def _wait_for(term, text, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        if text in term.read()["output"]:
            return True
        time.sleep(0.1)
    return False


def test_terminal_runs_command(tmp_path):
    from freehand.terminals import Terminal
    t = Terminal(tmp_path, "owner")
    try:
        t.write("echo marker-$((6*7))\r")
        assert _wait_for(t, "marker-42")
    finally:
        t.close()


def test_terminal_resize(tmp_path):
    from freehand.terminals import Terminal
    t = Terminal(tmp_path, "owner")
    try:
        t.resize(40, 120)
        t.write("echo cols-$COLUMNS-done\r")
        assert t.process.poll() is None
    finally:
        t.close()


def test_terminal_close_kills_tree(tmp_path):
    from freehand.terminals import Terminal
    t = Terminal(tmp_path, "owner")
    t.write("sleep 60\r")
    time.sleep(1)
    t.close()
    for _ in range(50):
        if t.process.poll() is not None:
            break
        time.sleep(0.1)
    assert t.process.poll() is not None
