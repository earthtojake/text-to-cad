"""The person's settings: one file, ``settings.json``, in the state folder (``places.state_dir``) beside the
model library, so both CAD apps (``cad mcp`` and ``cad viewer``) and every process of every release read the same
answers -- nothing cad's code holds them, and an update keeps them. Deleting the state folder forgets them.

The file is one JSON object with a section per feature, each owned by the module that uses it
(``telemetry``: whether usage stats and crash reports are sent, and the install's random id,
``cad/_telemetry/recorder.py``; ``language``: the language a person chose for the CAD views,
``cad/_state/language.py``; ``theme``: the CAD views' theme, ``{"mode": "system"|"light"|"dark"}``, none until
chosen, ``cad/_state/theme.py``; ``background``: the model area's Background, ``{"mode": "light"|"dark"|"system"}``,
``cad/_state/background.py``; ``navigation``: the control a 3D view's corner turns the camera with,
``{"gizmo": "axes"|"cube"}``, ``cad/_state/navigation.py``; ``grid``: whether its 3D views show the floor grid,
``{"show": true|false}``, ``cad/_state/grid.py``; ``community``: whether the CAD views' navbar shows its Donate and
Discord buttons, ``{"donate": true|false, "discord": true|false}``, ``cad/_state/community.py``; ``whats_new``: the
releases whose What's new dialog the person has seen,
``{"seen": ["0.11"]}``, ``cad/_viewer/whats_new.py``; ``notices``: the project's notices the person dismissed in a
CAD view, ``{"dismissed": ["<id>", ...]}``, ``cad/_update/notices.py``; ``auto_update``: whether cad updates itself,
``{"on": true|false}``, on where it is absent unless the ``updates`` section 0.10.0 to 0.11.11 kept holds
``{"automatic": false}``, which is read and never written, ``cad/_update/auto.py``; ``plugin``:
whether the
server runs the install command once where cad is newer than the release it is up to date for,
``{"auto_update": true|false}``, off where it is absent, the same module and ``plugin_catch_up.py``, which keeps that
release in a record of its own; ``share``: the person's agreement to sharing and whether it is off,
``{"agreed": "<ISO time>", "on": false}``, on where ``on`` is absent, ``cad/_share/sharing.py``, which keeps each share's
record in a file of its own; ``remote``: the remote ``cad login URL`` chose, ``{"url": "<origin>"}``,
``https://cad.fun`` where it is absent, ``cad/_state/remote.py``). A change reads,
changes and writes its own section under the state folder's one lock (``update_section``,
``file_lock.state``), so two apps changing settings at once never undo each other, whichever
sections they touch. What a release does not know stays as it was read, which every release's processes write
at once: a section it has no module for, and a field of a section it does know that its change does not name
(a change is made on the section as it is, never on a fresh one). The fields above are frozen: adding one is
free, renaming, removing or retyping one is not (``test_state_formats.py`` holds them).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from cad._internal.atomic_replace import read_text_atomic, write_bytes_atomic
from cad._state.file_lock import state

FILE = "settings.json"


def settings_path() -> Path:
    """``settings.json`` in the state folder (``places.state_dir``)."""
    from cad._state.places import state_dir

    return state_dir() / FILE


def _load(path: Path) -> dict[str, Any]:
    """The settings in ``path``: ``{}`` when there is no file yet, or a broken one (the next write
    mends it). Raises ``OSError`` when the file is there but cannot be read now: a caller must not
    take that for "no settings", or what it writes next would wipe the person's answers. Read as
    every file written by rename is (``read_text_atomic``): on Windows a read that meets another
    process replacing the file is refused for that moment, and is made again rather than taken for
    a file that cannot be read."""
    try:
        text = read_text_atomic(path)
    except FileNotFoundError:
        return {}
    try:
        settings = json.loads(text)
    except ValueError:
        return {}
    return settings if isinstance(settings, dict) else {}


def read_section(name: str, *, path: Path | None = None) -> dict[str, Any]:
    """One feature's settings (``{}`` when there are none). Raises ``OSError`` when the file is
    there but cannot be read."""
    section = _load(path or settings_path()).get(name)
    return dict(section) if isinstance(section, dict) else {}


def update_section(name: str, change: Callable[[dict[str, Any]], dict[str, Any] | None], *,
                   path: Path | None = None) -> dict[str, Any] | None:
    """Read one feature's settings, change them and write them back, all under the lock, so no
    other app's write lands in between. ``change`` gets a copy of the section (``{}`` when there
    is none) and returns the section to keep (``None`` removes it); nothing is written when that
    is what the file already holds. Returns what is kept. Raises ``OSError`` when the file cannot
    be read or written."""
    path = path or settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with state(path.parent):
        settings = _load(path)
        current = settings.get(name)
        before = dict(current) if isinstance(current, dict) else None
        after = change(dict(before or {}))
        if after == before:
            return after
        if after is None:
            settings.pop(name, None)
        else:
            settings[name] = after
        write_bytes_atomic(path, (json.dumps(settings, indent=2, sort_keys=True) + "\n").encode("utf-8"))
        return after


def write_section(name: str, section: dict[str, Any] | None, *, path: Path | None = None) -> None:
    """Replace one feature's settings (``None`` removes them), keeping every other section as the
    file has it now. Raises ``OSError`` when the file cannot be written."""
    update_section(name, lambda _: section, path=path)
