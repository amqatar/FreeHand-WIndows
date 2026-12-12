"""Where Windows differs from POSIX: Git Bash, paths, process trees, file locks. Standard library only.

runtime/agent.py also runs as a script inside containers, so this file imports nothing from the freehand package.
"""
import os
import re
import shutil
import signal
import subprocess
import sys
import time

IS_WINDOWS = sys.platform == "win32"

NOT_FOUND_MESSAGE = ("Git Bash not found. Install Git for Windows (https://git-scm.com/download/win) "
                     "or set FREEHAND_BASH.")


class BashNotFound(RuntimeError):
    pass


def _is_wsl_stub(path: str) -> bool:
    p = os.path.normcase(os.path.normpath(path))
    return p.endswith(os.path.normcase(r"\windows\system32\bash.exe")) or "windowsapps" in p


def find_bash() -> str:
    """The bash that runs the model's commands: Git Bash on Windows, `bash` (or `sh`) elsewhere."""
    if not IS_WINDOWS:
        return shutil.which("bash") or shutil.which("sh") or "bash"
    override = os.environ.get("FREEHAND_BASH")
    if override and os.path.isfile(override):
        return override
    found = shutil.which("bash")
    if found and not _is_wsl_stub(found):
        return found
    for var, tail in (("ProgramFiles", r"Git\bin\bash.exe"), ("ProgramFiles(x86)", r"Git\bin\bash.exe"),
                      ("LocalAppData", r"Programs\Git\bin\bash.exe")):
        base = os.environ.get(var)
        if base:
            cand = os.path.join(base, tail)
            if os.path.isfile(cand):
                return cand
    raise BashNotFound(NOT_FOUND_MESSAGE)


_DRIVE = re.compile(r"^([A-Za-z]):(?:[\\/]+(.*))?$")
_POSIX_DRIVE = re.compile(r"^/([A-Za-z])(?:/(.*))?$")


def to_posix(path: str) -> str:
    """`C:\\Users\\a b` to `/c/Users/a b` for Git Bash. Unchanged off Windows and for paths without a drive."""
    if not IS_WINDOWS:
        return path
    m = _DRIVE.match(path)
    if not m:
        return path.replace("\\", "/")
    rest = (m.group(2) or "").replace("\\", "/")
    return f"/{m.group(1).lower()}/{rest}".rstrip("/") or f"/{m.group(1).lower()}"


def to_native(path: str) -> str:
    """`/c/Users/a b` to `C:\\Users\\a b`. Unchanged off Windows and for paths that are not under a drive letter."""
    if not IS_WINDOWS:
        return path
    m = _POSIX_DRIVE.match(path)
    if not m:
        return path
    return f"{m.group(1).upper()}:\\" + (m.group(2) or "").replace("/", "\\")


def group_kwargs() -> dict:
    """Popen kwargs that give the child its own process group, so the whole tree can be stopped."""
    if IS_WINDOWS:
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def detach_kwargs() -> dict:
    """Popen kwargs for a background server that outlives the app that started it."""
    if IS_WINDOWS:
        return {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                "close_fds": True}
    return {"start_new_session": True}


def kill_group(proc: "subprocess.Popen", sig: "int | None" = None) -> None:
    """Stop `proc` and everything it started. Quiet if it has already gone."""
    if IS_WINDOWS:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False)
        return
    try:
        os.killpg(proc.pid, sig if sig is not None else signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def file_lock(fileobj, exclusive: bool = True) -> None:
    """Block until the lock is held. POSIX: flock. Windows: a lock on the first byte (always exclusive)."""
    if IS_WINDOWS:
        import msvcrt
        while True:
            pos = fileobj.tell()
            try:
                fileobj.seek(0)
                msvcrt.locking(fileobj.fileno(), msvcrt.LK_NBLCK, 1)
                return
            except OSError:
                time.sleep(0.05)
            finally:
                fileobj.seek(pos)
    import fcntl
    fcntl.flock(fileobj, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)


def file_unlock(fileobj) -> None:
    if IS_WINDOWS:
        import msvcrt
        pos = fileobj.tell()
        try:
            fileobj.seek(0)
            msvcrt.locking(fileobj.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        finally:
            fileobj.seek(pos)
        return
    import fcntl
    fcntl.flock(fileobj, fcntl.LOCK_UN)
