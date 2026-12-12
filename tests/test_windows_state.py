"""State, locks and permissions that must not need POSIX-only calls."""
import os

from freehand.runtime import auth


def test_home_works_without_getuid(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path / "fh"))
    monkeypatch.delattr(os, "getuid", raising=False)
    auth._PRIVATE_HOMES.clear()
    assert auth.home() == tmp_path / "fh"
    assert (tmp_path / "fh").is_dir()
