"""Saved local environments: a name, folders and KEY=value variables, picked when a web session starts.

Kept in ~/.freehand/environments.json, written the way auth.json is (only the account can read it), because
variable values are often keys. Freehand does not sandbox commands, so this is a convenience, not a boundary.
"""
from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

from freehand.runtime import auth

NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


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


def load() -> list[dict[str, Any]]:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    items = data.get("environments") if isinstance(data, dict) else None
    return [e for e in items or [] if isinstance(e, dict) and e.get("id") and e.get("name")]


def get(env_id: str) -> dict[str, Any]:
    for env in load():
        if env["id"] == env_id:
            return env
    raise EnvironmentError("No such environment.")


def _write(items: list[dict[str, Any]]) -> None:
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps({"environments": items}, indent=1) + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, target)
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass


def save(name: str, folders: list[str], variables: dict[str, str], env_id: str | None = None) -> dict[str, Any]:
    name = str(name or "").strip()
    if not name:
        raise EnvironmentError("Give the environment a name.")
    items = load()
    if env_id is not None and not any(e["id"] == env_id for e in items):
        raise EnvironmentError("No such environment.")
    if any(e["name"].lower() == name.lower() and e["id"] != env_id for e in items):
        raise EnvironmentError(f"An environment named {name} already exists.")
    made = {"id": env_id or uuid.uuid4().hex[:8], "name": name,
            "folders": [str(f).strip() for f in folders if str(f).strip()],
            "variables": {str(k): str(v) for k, v in variables.items()}}
    _write([made if e["id"] == made["id"] else e for e in items] if env_id else items + [made])
    return made


def delete(env_id: str) -> None:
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
    policy["set"] = {**(policy.get("set") or {}), **variables}
    return {"shell_environment_policy": policy}
