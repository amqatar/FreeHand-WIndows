"""The agent's bash tool through Git Bash on Windows (and plain bash elsewhere)."""
import sys
import time

import pytest

from fakes import load_runtime, make_session
from freehand.runtime import winplat

runtime = None


def _agent(tmp_path, workdir=None):
    global runtime
    h = make_session(tmp_path, "http://127.0.0.1:1", **({"workdir": str(workdir)} if workdir else {}))
    runtime = load_runtime(h)
    agent = runtime.Agent(h)
    agent.start()
    return agent


def test_bash_echo_exit_code(tmp_path):
    out = _agent(tmp_path).tool_bash({"command": "echo hi"}, 1)
    assert "hi" in out and "exit" not in out.lower().replace("exit 0", "")


def test_bash_cwd_with_spaces(tmp_path):
    wd = tmp_path / "a b"
    wd.mkdir()
    out = _agent(tmp_path, wd).tool_bash({"command": "pwd"}, 1)
    assert "a b" in out


def test_bash_timeout_kills_tree(tmp_path):
    agent = _agent(tmp_path)
    t0 = time.time()
    out = agent.tool_bash({"command": "sleep 30 & sleep 30", "timeout_s": 2}, 1)
    assert time.time() - t0 < 15
    assert "killed" in out.lower() or "timed out" in out.lower() or "timeout" in out.lower()


def test_bash_utf8_output(tmp_path):
    out = _agent(tmp_path).tool_bash({"command": r"printf 'caf\xc3\xa9'"}, 1)
    assert "café" in out


def test_bash_missing_gives_clear_error(tmp_path, monkeypatch):
    agent = _agent(tmp_path)

    def boom():
        raise runtime._win.BashNotFound(winplat.NOT_FOUND_MESSAGE)

    monkeypatch.setattr(runtime._win, "find_bash", boom)
    out = agent.tool_bash({"command": "echo hi"}, 1)
    assert "Git Bash not found" in out and "Traceback" not in out


def test_run_shell_and_stop_shell(tmp_path):
    from freehand import inputs
    code, text = inputs.run_shell("echo hi", tmp_path)
    assert code == 0 and "hi" in text
    seen = []
    import threading
    t = threading.Thread(target=lambda: inputs.run_shell("sleep 30", tmp_path, started=seen.append))
    t.start()
    for _ in range(50):
        if seen:
            break
        time.sleep(0.1)
    t0 = time.time()
    inputs.stop_shell(seen[0])
    t.join(10)
    assert not t.is_alive() and time.time() - t0 < 10


def test_cli_does_not_refuse_windows(monkeypatch, capsys):
    from freehand import cli
    monkeypatch.setattr(sys, "platform", "win32")
    with pytest.raises(SystemExit):
        cli.main(["--no-such-flag"])
    assert "does not run natively" not in capsys.readouterr().err


# ---- final review fixes -------------------------------------------------------------------------------------------- #
win_only = pytest.mark.skipif(not winplat.IS_WINDOWS, reason="Windows only")


@win_only
def test_native_program_gets_converted_drive_path(tmp_path):
    out = _agent(tmp_path).tool_bash({"command": "cmd //c echo /c/Windows"}, 1)
    assert "C:/Windows" in out


@win_only
def test_native_program_output_is_utf8(tmp_path):
    exe = winplat.to_posix(sys.executable)
    out = _agent(tmp_path).tool_bash({"command": f'"{exe}" -c "print(chr(233))"'}, 1)
    assert "é" in out


def _live(marker: str) -> list[int]:
    """Pids of processes whose command line contains *marker* (so only this test's own processes are looked at)."""
    import json
    import subprocess
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "Get-CimInstance Win32_Process | Select ProcessId,CommandLine | ConvertTo-Json -Compress"],
                         capture_output=True, text=True).stdout
    return [p["ProcessId"] for p in json.loads(out) if p["CommandLine"] and marker in p["CommandLine"]]


@win_only
def test_timeout_leaves_no_child_process(tmp_path):
    marker = 'sleep.exe" 47'
    agent = _agent(tmp_path)
    try:
        agent.tool_bash({"command": "sleep 47 & sleep 47", "timeout_s": 2}, 1)
        time.sleep(1.5)
        assert _live(marker) == []
    finally:
        import subprocess
        for pid in _live(marker):
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)


def test_run_shell_without_bash_returns_the_clear_message(tmp_path, monkeypatch):
    from freehand import inputs
    monkeypatch.setattr(winplat, "find_bash", lambda: (_ for _ in ()).throw(winplat.BashNotFound(winplat.NOT_FOUND_MESSAGE)))
    code, text = inputs.run_shell("echo hi", tmp_path)
    assert code != 0 and "Git Bash not found" in text


@win_only
def test_terminal_without_bash_raises_the_clear_message(tmp_path, monkeypatch):
    from freehand.terminals import Terminal
    monkeypatch.setattr(winplat, "find_bash", lambda: (_ for _ in ()).throw(winplat.BashNotFound(winplat.NOT_FOUND_MESSAGE)))
    with pytest.raises(ValueError, match="Git Bash not found"):
        Terminal(tmp_path, "owner")
