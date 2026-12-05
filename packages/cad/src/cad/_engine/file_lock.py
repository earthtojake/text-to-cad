"""An exclusive lock between processes, held on a file of its own beside what it guards: the one every lock file of
cad's is held by, the engine's record's and the state folder's alike. The standard library alone."""

from __future__ import annotations

import contextlib
import errno
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

# What msvcrt.locking raises when LK_LOCK gives up: it tries ten times, a second apart. That second is not free to
# shorten: asked for again every 20 ms, the state folder's lock let two processes started together each begin an
# update (``auto_update._claim``), where the second joins the first's.
_WINDOWS_GAVE_UP = {getattr(errno, "EDEADLOCK", errno.EDEADLK), errno.EDEADLK, errno.EACCES}
# Where a holder's words start in its lock's file (``exclusive``'s ``holder``): after the one byte a lock covers,
# which on Windows no other process may read while it is held. How much of them is read.
_HOLDER_AT = 1
_HOLDER_MOST = 512


class Busy(TimeoutError):
    """A wait for a lock that another process held past its bound (``exclusive``'s ``seconds``): ``said``, what that
    process keeps in the file as it holds it (``exclusive``'s ``holder``), None where it keeps nothing."""

    def __init__(self, lock_path: Path, said: str | None) -> None:
        super().__init__(f"{lock_path} is held by another process")
        self.said = said


@contextlib.contextmanager
def exclusive(lock_path: Path, *, waiting: Callable[[], None] | None = None, seconds: float | None = None,
              holder: bytes | None = None) -> Iterator[None]:
    """Hold ``lock_path`` exclusively, waiting for any other holder, however long it holds it -- or, given
    ``seconds``, that long at most: ``Busy`` then (``_within``). ``waiting`` is called once, before that wait, when
    another process holds the lock. ``holder``: words this process keeps in the file while it holds it (after
    ``_HOLDER_AT``), taken out as it lets go: who holds it, for a wait that ends in ``Busy`` to say. The file
    stays: deleting it while another process waits on it would hand that process a lock nobody
    else can see."""
    with open(lock_path, "a+b") as handle:
        if seconds is not None:
            _within(handle, lock_path, seconds, waiting)
        elif sys.platform == "win32":
            import msvcrt

            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                if waiting is not None:
                    waiting()
                while True:
                    try:
                        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
                        break
                    except OSError as error:
                        # LK_LOCK gives up after ten seconds; flock below waits for good, so this does too.
                        if error.errno not in _WINDOWS_GAVE_UP:
                            raise
        else:
            import fcntl

            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                if waiting is not None:
                    waiting()
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        if holder is not None:
            _keep(handle, holder)
        try:
            yield
        finally:
            if holder is not None:
                _keep(handle, b"")
            if sys.platform == "win32":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _taken(handle: Any) -> bool:
    """Whether the lock on ``handle``'s file is taken, now: False where another process holds it. Never waits."""
    if sys.platform == "win32":
        import msvcrt

        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            if error.errno not in _WINDOWS_GAVE_UP:
                raise
            return False
        return True
    import fcntl

    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _within(handle: Any, lock_path: Path, seconds: float, waiting: Callable[[], None] | None) -> None:
    """The lock on ``handle``'s file taken within ``seconds``, asked for again every few milliseconds, never more
    than 50 ms apart: ``Busy`` past them, with what its holder keeps in it (``_said``). Sooner than Windows' own
    wait asks again (``_WINDOWS_GAVE_UP``): a bounded lock's holders (the engine's record's) each look and change
    whole within one hold, so the next to take it finds it done."""
    deadline = time.monotonic() + seconds
    if _taken(handle):
        return
    if waiting is not None:
        waiting()
    pause = 0.002
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            raise Busy(lock_path, _said(handle))
        time.sleep(min(pause, left))
        pause = min(pause * 2, 0.05)
        if _taken(handle):
            return


def _keep(handle: Any, words: bytes) -> None:
    """``words`` kept in the lock's file after ``_HOLDER_AT``, in place of what was there; nothing where the file
    cannot be written: words alone, the lock is held all the same."""
    try:
        handle.truncate(_HOLDER_AT)
        if words:
            handle.write(words[:_HOLDER_MOST])  # at its end: the file is open to append
        handle.flush()
    except OSError:
        pass


def _said(handle: Any) -> str | None:
    """What the lock's holder keeps in its file (``_keep``), None where nothing."""
    try:
        handle.seek(_HOLDER_AT)
        found = handle.read(_HOLDER_MOST)
    except OSError:
        return None
    return found.decode("utf-8", "replace").strip() or None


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
