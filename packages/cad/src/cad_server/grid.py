"""Whether a 3D view shows its floor grid: Display's Show grid, in both CAD apps (the viewer's
``/api/v1/settings``, which ``cad-mcp``'s views reach through its tunnel). On by default. The choice is the
``grid`` section of the person's settings (``cad_server/settings.py``: ``settings.json`` in the state folder),
so it is one choice for every CAD view -- every tab, every file, both apps -- across reloads and restarts.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from cad_server.settings import read_section, update_section

LOG = logging.getLogger("cad_server.grid")

SECTION = "grid"  # this module's part of the settings file


def read(*, path: Path | None = None) -> dict[str, bool]:
    """The person's grid (``{"show": true}``). A settings file that cannot be read now, or anything but a
    boolean kept, reads as the default: the grid shown."""
    try:
        kept = read_section(SECTION, path=path)
    except OSError:
        LOG.debug("could not read the grid in %s", path, exc_info=True)
        kept = {}
    return {"show": kept.get("show") is not False}


def change(choice: Any, *, path: Path | None = None) -> dict[str, bool]:
    """Keep whether the person's 3D views show the grid (``{"show": true|false}``) under the state folder's one
    lock, beside every other setting, and answer it as it now is. Raises ``ValueError`` for anything else, and
    ``OSError`` when the settings cannot be written."""
    if not isinstance(choice, dict) or set(choice) != {"show"} or not isinstance(choice["show"], bool):
        raise ValueError("a grid is {\"show\": true or false}")
    show = choice["show"]
    update_section(SECTION, lambda kept: {**kept, "show": show}, path=path)
    return read(path=path)
