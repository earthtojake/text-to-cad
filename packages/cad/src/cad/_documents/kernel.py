"""``Kernel``: the documents the CAD kernel reads, a STEP and a model's ``.xbf`` (``Model``)."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Mapping
from typing import Any

from .base import PIECE_BYTES, Artifact
from .engine import PRINTER, EngineFile

__all__ = ["Kernel", "Model"]


class Kernel(EngineFile):
    """An ``.xbf`` or a STEP: one file, which a page reads through the pieces its reader makes of it, pictured by a
    still, counted from its structure, and exported as a STEP, each mesh kind and an ``.xbf`` -- the one of those it
    already is, its file as it is."""

    def artifacts(self) -> tuple[Artifact, ...]:
        """Its structure, each part's mesh, and each part's whole element table (what a page measures in it)."""
        return (Artifact("structure", PIECE_BYTES), Artifact("mesh", PIECE_BYTES), Artifact("elements", PIECE_BYTES))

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

    def operation(self, name: str) -> Callable[..., Any]:
        """A B-rep's own checks beside the engine's verbs: which parts share volume, its stress study, and where
        each joint of its mechanism stops, each made for the type."""
        if name == "interference":
            from cad._internal.interference import interference_for

            return interference_for(self.entry.id)
        if name == "solve":
            from cad._internal.fea.operation import solve_for

            return solve_for(self.entry.id)
        if name == "ranges":
            from cad._internal.ranges import ranges_for

            return ranges_for(self.entry.id)
        return super().operation(name)

    def runner(self, name: str) -> Callable[[list[str], str], int]:
        from cad._cli import document_types as commands

        made = {"interference": commands.interference_runner, "solve": commands.solve_runner,
                "ranges": commands.ranges_runner}.get(name)
        return made(self.entry.id) if made is not None else super().runner(name)

    def parser(self, name: str, prog: str) -> argparse.ArgumentParser:
        if name == "interference":  # a list of pairs (``--fit A B``), which no signature derives
            from cad._cli import document_types as commands

            return commands.linked_source(commands.interference_parser(self.entry.id, prog), remote=True)
        return super().parser(name, prog)

    def apps(self) -> tuple[str, ...]:
        """The CAD tools that import a STEP, then the slicers that take one. SolidWorks imports it as a part or an
        assembly a person saves as its own (FeatureWorks recovers the features): cad writes no SLDPRT, a closed
        format."""
        return ("fusion", "solidworks", "solidedge", "rhino", "plasticity", "freecad", "bambu", "orca", "prusa")

    def usage(self, verb: str) -> tuple[str, ...]:
        """``cad inspect``'s two modes, a B-rep's alone."""
        return ("cad inspect FILE --interference [--pose POSE]... [--fit A B]... [--min-volume MM3] [--json]",
                "cad inspect FILE --ranges [--step STEP] [--clearance MM] [--joint NAME]... [--verbose] [--json]"
                ) if verb == "inspect" else ()


class Model(Kernel):
    """A model's ``.xbf``: the document a build of a script writes, which holds the record of what made it, and so
    the one type with a source."""

    def sourced(self) -> bool:
        return True

    def apps(self) -> tuple[str, ...]:
        """None: an ``.xbf`` is cad's own document, which no other app reads."""
        return ()

    def source(self, closure: Any, **roots: Any) -> tuple[Any, Any | None]:
        """Exactly what made the model, as the build record its ``.xbf`` holds names it
        (``cad._share.sharing.model_source``): its script, its modules, the files its build read, inside its
        project; None for an ``.xbf`` no script built."""
        from cad._share import sharing

        return sharing.model_source(closure, **roots)
