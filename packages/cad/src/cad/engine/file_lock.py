"""An exclusive lock between processes, held on a file of its own beside what it guards: the one every lock file of
cad's is held by, the engine's record's and the state folder's alike. The standard library alone."""

from __future__ import annotations

import contextlib
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

# How often Windows asks again for a lock another process holds. Its own wait (``msvcrt.LK_LOCK``) asks once a second,
# so a lock held for a moment would cost each process that meets it a second.
_WINDOWS_ASKS_AGAIN = 0.02


@contextlib.contextmanager
def exclusive(lock_path: Path, *, waiting: Callable[[], None] | None = None) -> Iterator[None]:
    """Hold ``lock_path`` exclusively, waiting for any other holder, however long it holds it.
    ``waiting`` is called once, before that wait, when another process holds the lock. The file
    stays: deleting it while another process waits on it would hand that process a lock nobody
    else can see."""
    with open(lock_path, "a+b") as handle:
        if sys.platform == "win32":
            import msvcrt

            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                if waiting is not None:
                    waiting()
                while True:  # for good, as flock below waits
                    time.sleep(_WINDOWS_ASKS_AGAIN)
                    try:
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except PermissionError:  # held still; any other refusal is raised
                        pass
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                if waiting is not None:
                    waiting()
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextlib.contextmanager
def attempt(lock_path: Path) -> Iterator[bool]:
    """``lock_path`` held exclusively if no one else holds it now, never waited for: yields whether it is held
    (``exclusive``'s lock, on the same file)."""
    with open(lock_path, "a+b") as handle:
        if sys.platform == "win32":
            import msvcrt

            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                yield False
                return
            try:
                yield True
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                yield False
                return
            try:
                yield True
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
