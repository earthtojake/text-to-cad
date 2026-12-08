"""cad's commands in use, and cad's own update held off them: one lock the operating system holds, on a file in the
record folder (``places.engine_dir``, ``FILE``), which a command in an agent's sandbox can open as it opens the
viewer's door there.

Every ``cad`` command holds it shared for as long as it runs (``hold``, taken by ``cad._cli`` before the
command's work), and cad's own update takes it exclusively for its switch, the moment uv replaces the installed cad's
files (``held_off``: ``auto_update_helper``), so the switch begins once no command runs, and a command that starts
during it waits for it to end. The system lets the lock go with the process that held it, however it ended: no
record of who runs, no time, nothing a command says of itself. Where the file cannot be opened or the lock cannot be
taken (a sandbox that refuses the folder), the command runs all the same and says nothing.

``cad run`` holds it while it makes its environment. On Windows, which has no exec, ``cad run`` waits on the program
it runs as a child, and holds the lock for that program's whole run: the parent runs from the installed cad's
environment, and its files are what the switch replaces. On macOS and Linux ``cad run`` replaces itself with the
program (``execv``): the file the lock is held on is closed by the exec, as every file Python opens is, and the
program, which runs from an environment of its own, holds nothing of the installed cad's, so the switch does not wait
for it.

A verb tool's command the CAD app runs (``cad._cli.main``'s ``app``) waits for a switch ``APP_WAIT_SECONDS`` at most
(``hold``'s ``seconds``), then answers that cad is switching (``Switching``): its answer is a tool's result, which its
agent's app waits for a minute at most.

Not held by the commands a switch must never wait on (``cad._cli``: ``mcp``, which agent apps start from an
environment of their own and which runs as long as the app does; ``update``, which waits on the update itself;
``server``, whose ``start --foreground`` serves for as long as it runs and whose ``start`` the update runs to check
the release it installed; ``setup``, the bridge's), nor by any command the update's worker runs (``WORKER_ENV``).
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

FILE = "commands.lock"  # in the record folder
WINDOWS = os.name == "nt"
# The commands that never hold it (see the module).
UNHELD = frozenset({"mcp", "update", "server", "setup"})
# How long a verb tool's command the CAD app runs waits for a switch to end, in seconds (see the module): a switch
# replaces cad's files, which takes seconds, and the wait for the base after it (``cad._envs.base.APP_WAIT_SECONDS``)
# must fit in the minute an agent app gives a tool call too.
APP_WAIT_SECONDS = 15.0


class Switching(TimeoutError):
    """The update's switch held the lock past the seconds a command waits for it (``hold``'s ``seconds``)."""


def path() -> Path:
    """The lock's file: ``FILE`` in the record folder (``places.engine_dir``)."""
    from cad._state.places import engine_dir

    return engine_dir() / FILE


def _open(lock: Path, *, make: bool) -> int:
    """The lock's file opened: made where it is not (``make``), else read only where it cannot be written, which a
    shared lock needs no more than. ``OSError`` where it cannot be opened."""
    if make:
        from cad._state.places import folder_refusal, make_engine_dir

        make_engine_dir()
        refusal = folder_refusal(lock.parent)
        if refusal is not None:
            raise PermissionError(refusal)
    try:
        return os.open(lock, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
    except PermissionError:
        if make:
            raise
        return os.open(lock, os.O_RDONLY | getattr(os, "O_BINARY", 0))


class _Windows:
    """``LockFileEx`` and ``UnlockFileEx`` on the file's first byte: Windows' shared and exclusive locks, which the C
    runtime's ``msvcrt.locking`` (exclusive alone) cannot take."""

    SHARED, EXCLUSIVE, NOW = 0, 0x2, 0x1  # LOCKFILE_EXCLUSIVE_LOCK, LOCKFILE_FAIL_IMMEDIATELY

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        class Overlapped(ctypes.Structure):
            _fields_ = [("Internal", ctypes.c_void_p), ("InternalHigh", ctypes.c_void_p), ("Offset", wintypes.DWORD),
                        ("OffsetHigh", wintypes.DWORD), ("hEvent", wintypes.HANDLE)]

        self.ctypes, self.Overlapped = ctypes, Overlapped
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.lock_file = kernel.LockFileEx
        self.lock_file.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                   ctypes.POINTER(Overlapped)]
        self.lock_file.restype = wintypes.BOOL
        self.unlock_file = kernel.UnlockFileEx
        self.unlock_file.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                     ctypes.POINTER(Overlapped)]
        self.unlock_file.restype = wintypes.BOOL

    def take(self, fd: int, flags: int) -> bool:
        import msvcrt

        overlapped = self.Overlapped()
        if self.lock_file(msvcrt.get_osfhandle(fd), flags, 0, 1, 0, self.ctypes.byref(overlapped)):
            return True
        error = self.ctypes.get_last_error()
        if flags & self.NOW and error == 33:  # ERROR_LOCK_VIOLATION: another holds it
            return False
        raise self.ctypes.WinError(error)

    def let_go(self, fd: int) -> None:
        import msvcrt

        self.unlock_file(msvcrt.get_osfhandle(fd), 0, 1, 0, self.ctypes.byref(self.Overlapped()))


def _take(fd: int, *, exclusive: bool, wait: bool) -> bool:
    """The lock on ``fd`` taken, shared or ``exclusive``; with ``wait``, waited for however long another holds it.
    Whether it was taken."""
    if WINDOWS:
        system = _Windows()
        return system.take(fd, (system.EXCLUSIVE if exclusive else system.SHARED) | (0 if wait else system.NOW))
    import fcntl

    try:
        fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | (0 if wait else fcntl.LOCK_NB))
    except BlockingIOError:
        return False
    return True


class Held:
    """The lock held shared by this process (``hold``) until ``release``, or until the process ends."""

    def __init__(self, fd: int) -> None:
        self.fd: int | None = fd

    def release(self) -> None:
        fd, self.fd = self.fd, None
        if fd is not None:
            with contextlib.suppress(OSError):
                os.close(fd)  # closing the file lets the lock go, on every system


def hold(*, waiting: Callable[[], None] | None = None, seconds: float | None = None) -> Held | None:
    """The lock taken shared for this command (see the module): at once where the update's switch does not hold it,
    else once the switch ends (``waiting`` is called first, once) -- or, given ``seconds``, where it ends within them:
    ``Switching`` past them, nothing held. None where nothing is held: the file cannot be opened, or the lock cannot be
    taken (a sandbox that refuses either); never raises but ``Switching``, and never says anything. The file is opened
    as every file Python opens is, never inherited: a program ``cad run`` execs, and every process a command starts,
    holds nothing of it."""
    import time

    try:
        lock = path()
        fd = _open(lock, make=not lock.exists())
    except Exception:  # noqa: BLE001 - a command runs all the same
        return None
    try:
        if not _take(fd, exclusive=False, wait=False):
            if waiting is not None:
                with contextlib.suppress(Exception):
                    waiting()
            if seconds is None:
                _take(fd, exclusive=False, wait=True)
            else:
                deadline, pause = time.monotonic() + seconds, 0.01
                while not _take(fd, exclusive=False, wait=False):
                    left = deadline - time.monotonic()
                    if left <= 0:
                        raise Switching(f"{lock} is held by cad's update")
                    time.sleep(min(pause, left))
                    pause = min(pause * 2, 0.2)
    except Switching:
        with contextlib.suppress(OSError):
            os.close(fd)
        raise
    except Exception:  # noqa: BLE001 - see above
        with contextlib.suppress(OSError):
            os.close(fd)
        return None
    return Held(fd)


@contextlib.contextmanager
def held_off(*, waiting: Callable[[], None] | None = None) -> Iterator[Any]:
    """The lock held exclusively for the update's switch (see the module): taken once no command holds it, however
    long that is (``waiting`` is called first, once, where one does), and let go as the context ends. A command that
    starts meanwhile waits for it to end. ``OSError`` where the file cannot be opened or the lock taken: the update's
    worker then switches without it (``auto_update_helper.quiet``)."""
    fd = _open(path(), make=True)
    try:
        if not _take(fd, exclusive=True, wait=False):
            if waiting is not None:
                waiting()
            _take(fd, exclusive=True, wait=True)
        try:
            yield fd
        finally:
            if WINDOWS:
                with contextlib.suppress(OSError):
                    _Windows().let_go(fd)
    finally:
        os.close(fd)
