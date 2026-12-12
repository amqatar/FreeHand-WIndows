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


def shell_defaults(env: dict) -> dict:
    """Windows-only settings for a bash that runs commands: stay in the working folder (Git Bash's login profile
    would cd to $HOME) and make native programs write UTF-8 (they use the ANSI code page into a file otherwise)."""
    if IS_WINDOWS:
        env.setdefault("CHERE_INVOKING", "1")
        env.setdefault("PYTHONUTF8", "1")
    return env


def group_kwargs() -> dict:
    """Popen kwargs that give the child its own process group, so the whole tree can be stopped."""
    if IS_WINDOWS:
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
    return {"start_new_session": True}


def detach_kwargs() -> dict:
    """Popen kwargs for a background server that outlives the app that started it."""
    if IS_WINDOWS:
        # No console at all, rather than DETACHED_PROCESS: a detached parent makes every child open its own window.
        return {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
                "close_fds": True}
    return {"start_new_session": True}


_JOBS: dict = {}          # pid -> job handle (Windows)


def adopt(proc: "subprocess.Popen") -> None:
    """Windows: put a command into a job, so kill_group() can stop everything it started. Git Bash starts children
    through a process that exits, which leaves them without a parent to follow, so taskkill /T cannot find them.
    Call right after Popen. No-op elsewhere, and if the job cannot be made kill_group() falls back to taskkill."""
    if not IS_WINDOWS:
        return
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        job = k32.CreateJobObjectW(None, None)
        if not job:
            return
        if not k32.AssignProcessToJobObject(job, wintypes.HANDLE(int(proc._handle))):   # type: ignore[attr-defined]
            k32.CloseHandle(wintypes.HANDLE(job))
            return
        _JOBS[proc.pid] = job
    except Exception:  # noqa: BLE001
        pass


def popen_group(*args, **kwargs) -> "subprocess.Popen":
    """Popen for a command that may start children: its own group (POSIX session), and on Windows a job it starts
    inside, assigned before it runs a single instruction so that no child can get out first."""
    if not IS_WINDOWS:
        return subprocess.Popen(*args, **group_kwargs(), **kwargs)
    kwargs["creationflags"] = kwargs.get("creationflags", 0) | group_kwargs()["creationflags"] | 0x00000004  # SUSPENDED
    proc = subprocess.Popen(*args, **kwargs)
    adopt(proc)
    import ctypes
    from ctypes import wintypes
    ctypes.WinDLL("ntdll").NtResumeProcess(wintypes.HANDLE(int(proc._handle)))   # type: ignore[attr-defined]
    return proc


def release(proc: "subprocess.Popen") -> None:
    """Let go of the job once the command is over. What it left running keeps running, as on POSIX."""
    job = _JOBS.pop(proc.pid, None)
    if job:
        import ctypes
        from ctypes import wintypes
        ctypes.WinDLL("kernel32").CloseHandle(wintypes.HANDLE(job))


def kill_group(proc: "subprocess.Popen", sig: "int | None" = None) -> None:
    """Stop `proc` and everything it started. Quiet if it has already gone."""
    if IS_WINDOWS:
        job = _JOBS.pop(proc.pid, None)
        if job:
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.WinDLL("kernel32")
            k32.TerminateJobObject(wintypes.HANDLE(job), 1)
            k32.CloseHandle(wintypes.HANDLE(job))
            return
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False, creationflags=subprocess.CREATE_NO_WINDOW)
        return
    try:
        os.killpg(proc.pid, sig if sig is not None else signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


class _WindowsFlock:
    """The part of `fcntl` that Freehand uses, on Windows: flock on a file object or a bare fd. Windows has no shared
    byte-range lock here, so LOCK_SH is taken as exclusive: a probe with LOCK_NB still tells whether another process
    holds the lock."""
    LOCK_SH, LOCK_EX, LOCK_NB, LOCK_UN = 1, 2, 4, 8

    @staticmethod
    def _fd(f) -> int:
        return f if isinstance(f, int) else f.fileno()

    def flock(self, f, op: int) -> None:
        import msvcrt
        fd = self._fd(f)
        pos = os.lseek(fd, 0, os.SEEK_CUR)
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            if op & self.LOCK_UN:
                try:
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
                return
            while True:
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    return
                except OSError:
                    if op & self.LOCK_NB:
                        raise BlockingIOError(11, "lock held by another process") from None
                    time.sleep(0.05)
                    os.lseek(fd, 0, os.SEEK_SET)
        finally:
            os.lseek(fd, pos, os.SEEK_SET)


def _flock_module():
    if IS_WINDOWS:
        return _WindowsFlock()
    import fcntl
    return fcntl


flock_module = _flock_module()   # `fcntl` on POSIX; a stand-in with the same flock/LOCK_* names on Windows


def file_lock(fileobj, exclusive: bool = True) -> None:
    """Block until the lock is held."""
    flock_module.flock(fileobj, flock_module.LOCK_EX if exclusive else flock_module.LOCK_SH)


def file_unlock(fileobj) -> None:
    flock_module.flock(fileobj, flock_module.LOCK_UN)
