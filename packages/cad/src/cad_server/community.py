"""Whether the CAD views' navbar shows its Donate and Discord buttons: Settings' Community, in both CAD apps (the
viewer's ``/api/v1/settings``, which ``cad-mcp``'s views reach through its tunnel). Both are shown by default; a
button's X, or its switch in Settings, hides it. The choice is the ``community`` section of the person's settings
(``cad_server/settings.py``: ``settings.json`` in the state folder), so it is one choice for every CAD view -- every
tab, both apps -- across reloads and restarts.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from cad_server.settings import read_section, update_section

LOG = logging.getLogger("cad_server.community")

SECTION = "community"  # this module's part of the settings file
# The navbar's buttons, each shown unless the person hid it.
BUTTONS: tuple[str, ...] = ("donate", "discord")


def read(*, path: Path | None = None) -> dict[str, bool]:
    """Whether each button is shown (``{"donate": true, "discord": true}``). A settings file that cannot be read
    now, or anything but a boolean kept, reads as the default: shown."""
    try:
        kept = read_section(SECTION, path=path)
    except OSError:
        LOG.debug("could not read the community buttons in %s", path, exc_info=True)
        kept = {}
    return {button: kept.get(button) is not False for button in BUTTONS}


def change(choice: Any, *, path: Path | None = None) -> dict[str, bool]:
    """Keep whether one button or both are shown (``{"donate"?: true|false, "discord"?: true|false}``) under the
    state folder's one lock, beside every other setting, the other button as it was, and answer both as they now
    are. Raises ``ValueError`` for anything else, and ``OSError`` when the settings cannot be written."""
    if not isinstance(choice, dict) or not choice or not set(choice) <= set(BUTTONS) \
            or not all(isinstance(shown, bool) for shown in choice.values()):
        raise ValueError(f"a community change is {{{', '.join(f'{button!r}?: true or false' for button in BUTTONS)}}}")
    update_section(SECTION, lambda kept: {**kept, **choice}, path=path)
    return read(path=path)
