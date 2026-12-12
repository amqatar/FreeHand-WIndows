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
