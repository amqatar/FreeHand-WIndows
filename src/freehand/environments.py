"""Saved local environments: a name, folders and KEY=value variables, picked when a web session starts.

Kept in ~/.freehand/environments.json, written the way auth.json is (only the account can read it), because
variable values are often keys. Freehand does not sandbox commands, so this is a convenience, not a boundary.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from freehand.runtime import auth

NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_lock = threading.Lock()      # the web server answers each request on a thread: read, change and write as one


class EnvironmentError(ValueError):  # noqa: A001 - the module's own name for it; OSError's alias is not wanted here
    """An environment that cannot be saved or found; the message is shown to the person."""


def path() -> Path:
    return auth.home() / "environments.json"


def parse_variables(text: str) -> dict[str, str]:
    """One KEY=value per line. Blank lines and lines starting with # are skipped; the value is everything after the
    first '=', kept as typed (a pasted Windows line ending is not part of it)."""
    out: dict[str, str] = {}
    for number, raw in enumerate(str(text or "").split("\n"), 1):
        line = raw.rstrip("\r")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep:
            raise EnvironmentError(f"line {number}: write it as KEY=value.")
        if not NAME.match(key):
            raise EnvironmentError(f"line {number}: {key or 'the name'} is not a variable name "
                                   "(letters, digits and _, not starting with a digit).")
        out[key] = value
    return out


def format_variables(variables: dict[str, str]) -> str:
    return "".join(f"{k}={v}\n" for k, v in variables.items())


def _clean(entry: dict[str, Any]) -> dict[str, Any]:
    """An entry as the rest of the code reads it, whatever a hand-edited file left out."""
    folders, variables = entry.get("folders"), entry.get("variables")
    return {"id": str(entry["id"]), "name": str(entry["name"]),
            "folders": [str(f) for f in folders] if isinstance(folders, list) else [],
            "variables": {str(k): str(v) for k, v in variables.items()} if isinstance(variables, dict) else {}}


def load() -> list[dict[str, Any]]:
    """The saved environments. No file yet is none saved; a file that cannot be read is an error, never "none",
    because saving after that would write over it."""
    target = path()
    text = None
    for attempt in range(6):
        try:
            text = target.read_text(encoding="utf-8")
            break
        except FileNotFoundError:
            return []
        except PermissionError:                    # Windows: a save is replacing the file at this moment
            time.sleep(0.02 * (attempt + 1))
        except OSError as exc:
            raise EnvironmentError(f"{target} cannot be read ({exc.strerror or exc}); nothing was changed.") from None
    if text is None:
        raise EnvironmentError(f"{target} is in use; try again.")
    try:
        data = json.loads(text)
    except ValueError:
        raise EnvironmentError(f"{target} is not valid JSON; fix or remove it. Nothing was changed.") from None
    items = data.get("environments") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise EnvironmentError(f"{target} has no list of environments; fix or remove it. Nothing was changed.")
    return [_clean(e) for e in items if isinstance(e, dict) and e.get("id") and e.get("name")]


def get(env_id: str) -> dict[str, Any]:
    for env in load():
        if env["id"] == env_id:
            return env
    raise EnvironmentError("No such environment.")


def _write(items: list[dict[str, Any]]) -> None:
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps({"environments": items}, indent=1) + "\n")
        f.flush()
        os.fsync(f.fileno())
    for attempt in range(10):
        try:
            os.replace(tmp, target)
            break
        except PermissionError:                    # Windows: another process has the file open for a moment
            time.sleep(0.02 * (attempt + 1))
    else:
        tmp.unlink(missing_ok=True)
        raise EnvironmentError(f"{target} is in use; try again.")
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass


def _folder(raw: Any) -> str:
    """A folder as typed: Explorer's "Copy as path" puts quotes around it, which are not part of the name."""
    text = str(raw).strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1].strip()
    return text


def save(name: str, folders: list[str], variables: dict[str, str], env_id: str | None = None) -> dict[str, Any]:
    name = str(name or "").strip()
    if not name:
        raise EnvironmentError("Give the environment a name.")
    with _lock:
        items = load()
        if env_id is not None and not any(e["id"] == env_id for e in items):
            raise EnvironmentError("No such environment.")
        if any(e["name"].lower() == name.lower() and e["id"] != env_id for e in items):
            raise EnvironmentError(f"An environment named {name} already exists.")
        made = {"id": env_id or uuid.uuid4().hex[:8], "name": name,
                "folders": [f for f in map(_folder, folders) if f],
                "variables": {str(k): str(v) for k, v in variables.items()}}
        _write([made if e["id"] == made["id"] else e for e in items] if env_id else items + [made])
    return made


def delete(env_id: str) -> None:
    with _lock:
        items = load()
        if not any(e["id"] == env_id for e in items):
            raise EnvironmentError("No such environment.")
        _write([e for e in items if e["id"] != env_id])


def session_overrides(env: dict[str, Any], global_policy: dict[str, Any] | None) -> dict[str, Any]:
    """The session settings an environment adds: its variables join the global shell environment policy's `set`
    (they win on a name clash) and the rest of that policy is kept."""
    variables = env.get("variables") or {}
    if not variables:
        return {}
    policy = dict(global_policy) if isinstance(global_policy, dict) else {}
    kept = policy.get("set")
    policy["set"] = {**(kept if isinstance(kept, dict) else {}), **variables}
    return {"shell_environment_policy": policy}
