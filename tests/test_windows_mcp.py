"""MCP and ACP modules load and pick the right client where Unix sockets and fcntl do not exist."""
import socket
import sys

from freehand import mcp


def test_acp_mcp_imports_on_windows():
    import importlib
    importlib.import_module("freehand.acp_mcp")   # used to fail with: No module named 'fcntl'


def test_persistent_mcp_falls_back_without_af_unix(monkeypatch):
    monkeypatch.delattr(socket, "AF_UNIX", raising=False)
    monkeypatch.setattr(mcp, "Client", lambda *a, **k: "plain")
    monkeypatch.setattr(mcp, "PersistentClient", lambda *a, **k: "persistent")
    spec = {"command": sys.executable, "persistent": True}
    assert mcp.open_client("x", spec) == "plain"
