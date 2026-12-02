"""Display's Background in the viewer and CAD tabs, kept beside the language in settings.json."""

from __future__ import annotations

import logging

from cad_server.settings import read_section, write_section

MODES = ("light", "dark", "system")


def read() -> dict[str, str]:
    try:
        mode = read_section("background").get("mode")
    except OSError:
        logging.getLogger(__name__).debug("could not read the viewport background", exc_info=True)
        mode = None
    return {"mode": mode if mode in MODES else "system"}


def change(choice: object) -> None:
    if not isinstance(choice, dict) or set(choice) != {"mode"} or choice["mode"] not in MODES:
        raise ValueError('a background is {"mode": "light", "dark" or "system"}')
    write_section("background", {"mode": choice["mode"]})
