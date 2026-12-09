"""``Kernel``: the documents the CAD kernel reads, a model's ``.xbf`` and a STEP."""

from __future__ import annotations

import json

from .engine import EngineFile

__all__ = ["Kernel"]


class Kernel(EngineFile):
    """An ``.xbf`` or a STEP: one file, which a page reads through the pieces its reader makes of it, pictured by a
    still, counted from its structure, and exported as a STEP, each mesh kind and an ``.xbf`` -- the one of those it
    already is, its file as it is."""

    def count(self, structure: bytes | None) -> int | None:
        """How many part occurrences ``structure`` holds (its ``instances``), the bytes its reader made for a
        page; None where they say none."""
        try:
            instances = json.loads(structure or b"null").get("instances")
        except (ValueError, AttributeError):
            return None
        return len(instances) if isinstance(instances, list) else None

    def exports(self) -> tuple[str, ...]:
        return ("step", "stl", "threemf", "glb", "xbf")

    def own(self, format: str) -> bool:  # noqa: A002 - the route's word
        return format == self.entry.id
