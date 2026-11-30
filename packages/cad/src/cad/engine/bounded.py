"""A file's text as a refusal or a log line may carry it: one line, bounded, no control character.

The standard library alone (``re``): every reader says a file's text through these, the robot readers among them
(``mesh_uri``, ``robot_model``), which import nothing heavier. ``cad.engine.said`` hands them on by name.
"""
from __future__ import annotations

import re
from typing import Any

__all__ = ["plain", "quoted"]

# What no line shows as itself: C0 and C1 controls, DEL, the line and paragraph separators, the bidirectional controls
# that reorder what follows them, a byte order mark, and the lone surrogates a file name of no UTF-8 decodes to.
_CONTROL = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff\ud800-\udfff]")


def plain(text: Any, most: int = 1024) -> str:
    """Text a file holds, or a file's name, as a refusal or a log line may carry it: one line of at most ``most``
    characters, each control character a ``?``, and a text cut short ending ``...``. A refusal is one line, bounded,
    and never carries a control character, whatever a file held (cad-occt's core says its own the same way, its
    ``one_line``)."""
    text = _CONTROL.sub("?", str(text))
    return text if len(text) <= most else text[:most] + "..."


def quoted(text: Any, most: int = 64) -> str:
    """A name a file gives (a joint's, a part's, an entry's), quoted as ``repr`` quotes it, at most ``most``
    characters of it and ``...`` past them."""
    text = str(text)
    return repr(text if len(text) <= most else text[:most] + "...")
