"""``Kernel``: the documents the CAD kernel reads, a STEP and a model's ``.xbf`` (``Model``)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from .engine import PRINTER, EngineFile

__all__ = ["Kernel", "Model"]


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

    def local_options(self, verb: str) -> Mapping[str, str]:
        return PRINTER if verb == "dfm" else {}


class Model(Kernel):
    """A model's ``.xbf``: the document a build of a script writes, which holds the record of what made it, and so
    the one type with a source."""

    def sourced(self) -> bool:
        return True

    def source(self, closure: Any, **roots: Any) -> tuple[Any, Any | None]:
        """Exactly what made the model, as the build record its ``.xbf`` holds names it
        (``cad._share.sharing.model_source``): its script, its modules, the files its build read, inside its
        project; None for an ``.xbf`` no script built."""
        from cad._share import sharing

        return sharing.model_source(closure, **roots)
