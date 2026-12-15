"""What a process holds that says who it is, kept out of the children it forks.

A member of the record is known by descriptors it alone holds: its entry's lock (alive while held,
``record.Held``), its door (``door.Door``) and the pipes of each connection (``door.answer``, ``door.dial``). A child
made by ``fork`` with no ``exec`` after it -- a model's ``multiprocessing`` pool started by fork, its ``os.fork()`` --
is handed a copy of every one, close-on-exec or not, and a copy holds what the original holds: the lock stays held
and the pipes stay open after the member itself is gone, so its entry reads as alive and a caller waiting on its
answer never sees the end of file.

``alone(fd)`` names a descriptor this process holds for itself; ``shared(fd)`` forgets it, before it is closed. In a
forked child each one named is the null device from the child's first instruction (``os.register_at_fork``): the
number stays taken, so no object that holds it closes another file's descriptor later, and the child holds nothing
of its parent's. A descriptor is named with the file it is of, so a number closed without a word and given to
another file since is left as it is. A process started by ``exec`` (``subprocess``, ``multiprocessing``'s spawn and fork server) inherits
none of them: each is close-on-exec, as every descriptor Python opens is. Where the system has no ``fork`` (Windows)
nothing is copied -- a lock there is its process's own and no handle but the standard ones is inherited -- and both
functions only keep the list.

``in_child(hook)`` runs ``hook`` in every child this process forks, after the descriptors are let go: what a member
does there beyond them (``worker.Serving``: a child is no worker).

The standard library alone.
"""

from __future__ import annotations

import os
from typing import Callable

__all__ = ["alone", "in_child", "shared"]

_ALONE: dict[int, tuple[int, int]] = {}  # by descriptor, the file it is of (its device and inode)
_HOOKS: list[Callable[[], None]] = []


def alone(fd: int) -> int:
    """``fd`` is this process's alone from now on (the module's docstring): returned as it is."""
    try:
        found = os.fstat(fd)
    except OSError:
        return fd
    _ALONE[fd] = (found.st_dev, found.st_ino)
    return fd


def shared(fd: int) -> None:
    """``fd`` is no longer kept from a forked child: said before it is closed, so its number, given to another file,
    is not taken from a child."""
    _ALONE.pop(fd, None)


def in_child(hook: Callable[[], None]) -> None:
    """``hook`` called in every child this process forks from now on, once its descriptors are let go."""
    _HOOKS.append(hook)


def _let_go() -> None:
    """In a forked child: every descriptor named is the null device, and each hook is told. Nothing here takes a
    lock: a thread of the parent's that held one is not in the child to give it back."""
    held, hooks = tuple(_ALONE.items()), tuple(_HOOKS)
    _ALONE.clear()
    if held:
        try:
            null = os.open(os.devnull, os.O_RDWR | getattr(os, "O_CLOEXEC", 0))
        except OSError:
            null = -1
        for fd, file in held:
            try:
                found = os.fstat(fd)
                if (found.st_dev, found.st_ino) != file:
                    continue  # closed since, its number another file's now
                if null >= 0:
                    os.dup2(null, fd, inheritable=False)
                else:
                    os.close(fd)  # no null device to stand there: the copy let go all the same
            except OSError:
                pass
        if null >= 0:
            os.close(null)
    for hook in hooks:
        try:
            hook()
        except Exception:  # noqa: BLE001 - a child goes on as the program that forked it meant
            pass


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_let_go)
