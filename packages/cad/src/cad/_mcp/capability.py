"""The capability a CAD view's own calls carry (``server.Server._app_only``): the user's, kept in their state folder.

A launch hands its page the capability in the result's UI-only metadata, and the page sends it back with each of its
calls (``cad_sync``, ``cad_http``). A chat app keeps a launch's result with its conversation and hands it to the view
again whenever it draws that conversation: after it was quit, after its ``cad mcp`` ended (Codex starts one a
thread), days later. So the capability is no process's: it is one key of the user's, ``<state>/mcp/capability``
(``CAPABILITY``), made by the first ``cad mcp`` that finds none, whole and with this user's alone to read from its first
byte (``Folder.create``: of two made at once, one is kept and both read it), and read by every one after it, whatever
its release. Any ``cad mcp`` of this user on this computer takes a view any earlier one launched. It is never printed,
never logged, and never kept in a project's folder.

What it guards, and from whom. The page's tools reach everything the viewer does for a person (their library, their
settings, Reveal and Open in, cad's update), and MCP Apps hosts are asked to keep such app-only tools from the model.
The capability is what holds where one does not: the model, or text it was given, cannot call them without a key it
is never shown, as a result's UI-only metadata is never put in its context. It guards nothing from another program
of this user's, which reads the state folder and the page token as cad does; nor is it a sandbox: the person's own
host is trusted with what it holds. What changes now that it outlives a process: a key a host once leaked to its model,
or wrote where its model reads, is good for every later ``cad mcp`` too, not until its own ended, and a key handed to
one host connection is taken from any other of the same user. It ends when the file is removed: the next ``cad mcp``
makes another, and a view of the old one asks for its launch again (``cad_resume``).
"""

from __future__ import annotations

import logging
import os
import re
import secrets
import stat

LOG = logging.getLogger("cad._mcp")

# The key's place in the state folder (``places.state_dir``): the CAD app's own, beside nothing of the engine's.
CAPABILITY = "mcp/capability"
# A key as ``secrets.token_urlsafe`` makes one.
_KEY = re.compile(r"[A-Za-z0-9_-]{32,256}")


def users() -> str | None:
    """The user's capability: the key in their state folder, made there where none is. None where it cannot be made or
    read as theirs alone (a state folder this process may not write, a file another user owns or others may read):
    the session then makes one of its own, which ends with it, and says why in its log, never the key."""
    from cad._state.folder import Folder
    from cad._state.places import state_dir

    try:
        folder = Folder(state_dir())
        key = _read(folder)
        if key is None:
            folder.create(CAPABILITY, (secrets.token_urlsafe(32) + "\n").encode("ascii"), mode=0o600)
            key = _read(folder)
        if key is None:
            raise ValueError(f"{folder.path(CAPABILITY)} was made and is not there")
        return key
    except (OSError, ValueError) as error:
        LOG.warning("CAD views are this session's own, and end with it: %s", error)
        return None


def _read(folder) -> str | None:
    """The key in ``folder``; None where there is none. ``ValueError`` for a file this user alone could not have
    written and read, or that holds no key; ``OSError`` for one that does not read."""
    path = folder.path(CAPABILITY)
    data = folder.read(CAPABILITY)
    if data is None:
        if path.exists():
            raise ValueError(f"{path} cannot be read")
        return None
    if os.name != "nt":
        found = os.stat(path)
        if found.st_uid != os.getuid() or found.st_mode & 0o077:
            raise ValueError(f"{path} is not this user's alone (mode {stat.S_IMODE(found.st_mode):04o})")
    key = data.decode("ascii", "replace").strip()
    if not _KEY.fullmatch(key):
        raise ValueError(f"{path} holds no key")
    return key
