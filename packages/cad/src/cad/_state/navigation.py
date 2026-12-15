"""How a person turns the camera in the CAD views: Display's Navigation row, in both CAD apps (the viewer's
``/api/settings``, which ``cad-mcp``'s views reach through its tunnel). The axis balls (``"axes"``, the
default) or the view cube (``"cube"``) stand in every 3D view's corner. The choice is the ``navigation``
section of the person's settings (``cad/_state/settings.py``: ``settings.json`` in the state folder), so it
is one choice for every CAD view -- every tab, every file, both apps -- across reloads and restarts.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from cad._state.settings import read_section, update_section

LOG = logging.getLogger("cad._state.navigation")

SECTION = "navigation"  # this module's part of the settings file
# The corner's two controls, the default first (`@cad/ui`'s `NAVIGATION_GIZMOS`).
GIZMOS: tuple[str, ...] = ("axes", "cube")


def read(*, path: Path | None = None) -> dict[str, str]:
    """The person's navigation (``{"gizmo": "cube"}``). A settings file that cannot be read now, or a
    gizmo this cad does not draw, reads as the default, the axis balls."""
    try:
        kept = read_section(SECTION, path=path)
    except OSError:
        LOG.debug("could not read the navigation in %s", path, exc_info=True)
        kept = {}
    gizmo = kept.get("gizmo")
    return {"gizmo": gizmo if gizmo in GIZMOS else GIZMOS[0]}


def check(choice: Any) -> None:
    """``ValueError`` for anything ``change`` does not take, which it says: checked before any setting is written."""
    if not isinstance(choice, dict) or set(choice) != {"gizmo"} or choice["gizmo"] not in GIZMOS:
        raise ValueError(f"a navigation is {{\"gizmo\": one of {', '.join(GIZMOS)}}}")


def change(choice: Any, *, path: Path | None = None) -> dict[str, str]:
    """Keep the person's navigation (``{"gizmo": "<one of GIZMOS>"}``) under the state folder's one lock,
    beside every other setting, and answer it as it now is. Raises ``ValueError`` for anything else, and
    ``OSError`` when the settings cannot be written."""
    check(choice)
    gizmo = choice["gizmo"]
    update_section(SECTION, lambda kept: {**kept, "gizmo": gizmo}, path=path)
    return read(path=path)
