"""State, locks and permissions that must not need POSIX-only calls."""
import os

from freehand.runtime import auth


def test_home_works_without_getuid(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path / "fh"))
    monkeypatch.delattr(os, "getuid", raising=False)
    auth._PRIVATE_HOMES.clear()
    assert auth.home() == tmp_path / "fh"
    assert (tmp_path / "fh").is_dir()


def test_background_server_starts_serves_and_stops(tmp_path, monkeypatch):
    import subprocess
    import urllib.request
    from freehand import daemon
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path / "home"))
    auth._PRIVATE_HOMES.clear()
    (tmp_path / "proj").mkdir()
    state = daemon.ensure(tmp_path / "proj")
    pid = daemon.read_state()["pid"]
    try:
        assert pid != os.getpid()
        with urllib.request.urlopen(state["url"], timeout=10) as r:
            assert r.status == 200
    finally:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        else:
            import signal
            os.kill(pid, signal.SIGTERM)


def test_trash_moves_a_session_without_leaving_a_copy(tmp_path, monkeypatch):
    from freehand import session
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path / "home"))
    auth._PRIVATE_HOMES.clear()
    d = tmp_path / "sess"
    (d / ".state").mkdir(parents=True)
    (d / "session.json").write_text("{}")
    target = session.trash(d)
    assert (target / "session.json").exists()
    assert not d.exists()
    assert len(list((tmp_path / "home" / "trash").iterdir())) == 1


def test_child_of_a_background_server_gets_no_console_window():
    import subprocess
    import sys
    if os.name != "nt":
        return
    code = ("import subprocess,sys;from freehand.runtime import winplat;"
            "r=subprocess.run([sys.executable,'-c','import ctypes;print(ctypes.windll.kernel32.GetConsoleWindow())'],"
            "capture_output=True,text=True,**winplat.group_kwargs());print(r.stdout.strip())")
    from freehand.runtime import winplat
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, **winplat.detach_kwargs())
    assert out.stdout.strip() == "0", out.stdout + out.stderr
