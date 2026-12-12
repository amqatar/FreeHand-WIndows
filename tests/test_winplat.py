"""Windows platform helper: Git Bash lookup, paths, process-tree kill, file locks."""
import subprocess
import sys
import threading
import time

import pytest

from freehand.runtime import winplat

win = pytest.mark.skipif(not winplat.IS_WINDOWS, reason="Windows only")


@win
def test_to_posix_drive_and_spaces():
    assert winplat.to_posix(r"C:\Users\a b\x") == "/c/Users/a b/x"


@win
def test_roundtrip_paths():
    p = r"C:\Users\a b\x.txt"
    assert winplat.to_native(winplat.to_posix(p)) == p


def test_paths_unchanged_off_windows_or_posix_input():
    assert winplat.to_posix("/tmp/x") == "/tmp/x"
    assert winplat.to_native("/tmp/x") == "/tmp/x" or winplat.IS_WINDOWS


def test_find_bash_env_override(tmp_path, monkeypatch):
    fake = tmp_path / "bash.exe"
    fake.write_text("")
    monkeypatch.setenv("FREEHAND_BASH", str(fake))
    assert winplat.find_bash() == str(fake)


@win
def test_find_bash_missing_message(monkeypatch):
    monkeypatch.delenv("FREEHAND_BASH", raising=False)
    monkeypatch.setattr(winplat.shutil, "which", lambda *_a, **_k: None)
    monkeypatch.setattr(winplat.os.path, "isfile", lambda _p: False)
    with pytest.raises(winplat.BashNotFound) as e:
        winplat.find_bash()
    assert str(e.value) == ("Git Bash not found. Install Git for Windows (https://git-scm.com/download/win) "
                            "or set FREEHAND_BASH.")


@win
def test_find_bash_skips_wsl_stub(monkeypatch):
    monkeypatch.delenv("FREEHAND_BASH", raising=False)
    stub = r"C:\Windows\System32\bash.exe"
    monkeypatch.setattr(winplat.shutil, "which", lambda *_a, **_k: stub)
    monkeypatch.setattr(winplat.os.path, "isfile", lambda p: p != stub and p.endswith(r"Git\bin\bash.exe"))
    assert winplat.find_bash() != stub


_CHILD = (
    "import subprocess,sys,time;"
    "c=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']);"
    "print(c.pid,flush=True);time.sleep(60)"
)


def _alive(pid: int) -> bool:
    if winplat.IS_WINDOWS:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    import os
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def test_kill_group_kills_children():
    p = subprocess.Popen([sys.executable, "-c", _CHILD], stdout=subprocess.PIPE, text=True, **winplat.group_kwargs())
    child = int(p.stdout.readline())
    winplat.kill_group(p)
    p.wait(timeout=5)
    for _ in range(30):
        if not _alive(child):
            break
        time.sleep(0.1)
    assert not _alive(child)


def test_kill_group_dead_process_is_quiet():
    p = subprocess.Popen([sys.executable, "-c", "pass"], **winplat.group_kwargs())
    p.wait()
    winplat.kill_group(p)  # must not raise


def test_file_lock_blocks_second_holder(tmp_path):
    f1 = open(tmp_path / "l", "a+")
    f2 = open(tmp_path / "l", "a+")
    winplat.file_lock(f1)
    got = []

    def second():
        winplat.file_lock(f2)
        got.append(time.time())
        winplat.file_unlock(f2)

    t = threading.Thread(target=second)
    t0 = time.time()
    t.start()
    time.sleep(0.4)
    assert not got  # still blocked while f1 holds it
    winplat.file_unlock(f1)
    t.join(5)
    assert got and got[0] - t0 >= 0.4
    f1.close()
    f2.close()


def test_flock_module_nonblocking_raises_blockingioerror(tmp_path):
    fl = winplat.flock_module
    a = open(tmp_path / "n", "a+")
    b = open(tmp_path / "n", "a+")
    fl.flock(a, fl.LOCK_EX | fl.LOCK_NB)
    with pytest.raises(BlockingIOError):
        fl.flock(b, fl.LOCK_EX | fl.LOCK_NB)
    fl.flock(a, fl.LOCK_UN)
    fl.flock(b, fl.LOCK_EX | fl.LOCK_NB)  # free now
    fl.flock(b, fl.LOCK_UN)
    a.close()
    b.close()


def test_flock_module_takes_a_bare_fd(tmp_path):
    import os
    fl = winplat.flock_module
    p = tmp_path / "fd"
    p.write_text("x")
    fd = os.open(p, os.O_RDONLY if not winplat.IS_WINDOWS else os.O_RDWR)
    try:
        fl.flock(fd, fl.LOCK_SH | fl.LOCK_NB)
        fl.flock(fd, fl.LOCK_UN)
    finally:
        os.close(fd)


@win
def test_kill_group_kills_git_bash_background_children():
    """Git Bash starts children through a process that exits, so a parent-chain kill misses them."""
    import json
    marker = 'sleep.exe" 46'
    p = winplat.popen_group([winplat.find_bash(), "-lc", "sleep 46 & sleep 46"], stdout=subprocess.DEVNULL,
                            stdin=subprocess.DEVNULL)

    def live():
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "Get-CimInstance Win32_Process | Select ProcessId,CommandLine | ConvertTo-Json -Compress"],
                             capture_output=True, text=True).stdout
        return [x["ProcessId"] for x in json.loads(out) if x["CommandLine"] and marker in x["CommandLine"]]
    try:
        for _ in range(40):
            if len(live()) >= 2:
                break
            time.sleep(0.25)
        assert len(live()) >= 2          # the test really started the children
        winplat.kill_group(p)
        time.sleep(1.5)
        assert live() == []
    finally:
        for pid in live():
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
