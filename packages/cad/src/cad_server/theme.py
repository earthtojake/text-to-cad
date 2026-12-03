"""The CAD views' theme: Settings' Theme row, in both CAD apps (the viewer's ``/api/settings``, which ``cad-mcp``'s
views reach through its tunnel). System (the operating system's colour scheme on the web, the host app's in its
frame), Light or Dark. The choice is the ``theme`` section of the person's settings (``cad_server/settings.py``:
``settings.json`` in the state folder), so it is one choice for every CAD view -- every tab, both apps -- across
reloads and restarts. Until a person chooses, there is none (``{"mode": null}``): the views follow the system, and a
page may carry over the choice an earlier release kept in its tab.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from cad_server.settings import read_section, update_section

LOG = logging.getLogger("cad_server.theme")

SECTION = "theme"  # this module's part of the settings file
# The choices, as Display's Background names the same three (`background.MODES`).
MODES: tuple[str, ...] = ("system", "light", "dark")


def read(*, path: Path | None = None) -> dict[str, str | None]:
    """The person's theme (``{"mode": "dark"}``), or ``{"mode": None}`` where they have chosen none. A settings file
    that cannot be read now, or a mode this cad does not know, reads as none chosen."""
    try:
        kept = read_section(SECTION, path=path)
    except OSError:
        LOG.debug("could not read the theme in %s", path, exc_info=True)
        kept = {}
    mode = kept.get("mode")
    return {"mode": mode if mode in MODES else None}


def change(choice: Any, *, path: Path | None = None) -> dict[str, str | None]:
    """Keep the person's theme (``{"mode": "<one of MODES>"}``) under the state folder's one lock, beside every other
    setting, and answer it as it now is. System is kept as a choice too. Raises ``ValueError`` for anything else, and
    ``OSError`` when the settings cannot be written."""
    if not isinstance(choice, dict) or set(choice) != {"mode"} or choice["mode"] not in MODES:
        raise ValueError(f"a theme is {{\"mode\": one of {', '.join(MODES)}}}")
    mode = choice["mode"]
    update_section(SECTION, lambda kept: {**kept, "mode": mode}, path=path)
    return read(path=path)
