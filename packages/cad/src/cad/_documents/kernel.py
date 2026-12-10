"""``Kernel``: the documents the CAD kernel reads, a STEP and a model's ``.xbf`` (``Model``)."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Iterator, Mapping
from typing import Any

from .base import PIECE_BYTES, Artifact, Ask, Made, Source
from .engine import PRINTER, EngineFile, job

__all__ = ["Kernel", "Model"]


def _part(ident: str) -> str | None:
    """The key of the part whose mesh, or element table, a page names ``ident`` (``<key>@<tessellation>``); None for
    what names none at cad's tessellation. A name with a ``~`` is the reader's own for a claimed key's mesh, never
    a page's, and one with a ``/`` a piece of another kind kept beside it, never a part's key."""
    from cad._engine.mesh_format import TESSELLATION

    key, mark, tessellation = ident.rpartition("@")
    return key if mark and key and tessellation == TESSELLATION and "/" not in key and "~" not in key else None


class Kernel(EngineFile):
    """An ``.xbf`` or a STEP: one file, which a page reads through the pieces its reader makes of it, pictured by a
    still, counted from its structure, and exported as a STEP, each mesh kind and an ``.xbf`` -- the one of those it
    already is, its file as it is."""

    def artifacts(self) -> tuple[Artifact, ...]:
        """Its structure, each part's mesh, and each part's whole element table (what a page measures in it)."""
        return (Artifact("structure", PIECE_BYTES, shows=True, counted=True), Artifact("mesh", PIECE_BYTES),
                Artifact("elements", PIECE_BYTES, asked=True))

    def make(self, source: Source, what: str, ask: Ask, told: Callable[[dict[str, Any]], None]) -> Made:
        """Its reader's ``pieces``: the structure, then every part's mesh; of ``elements``, every part's table."""
        wanted = {"structure": True, "meshes": True} if what == "draw" else {what: True}
        return job(source, {"op": "pieces", "version": source.version, **wanted}, ask, told)

    def make_asked(self, source: Source, kind: str, idents: list[str], ask: Ask,
                   told: Callable[[dict[str, Any]], None]) -> None:
        """The element tables of the parts ``idents`` name, asked of its reader together."""
        keys = sorted({key for key in map(_part, idents) if key is not None})
        job(source, {"op": "pieces", "version": source.version, kind: keys}, ask, told)

    def later(self, source: Source, made: Made | None, kind: str, ident: str) -> bool:
        """A structure by the name its file's version and stem give it; a part's mesh or its element table at
        cad's tessellation, of a part the version holds."""
        from cad._engine.giving import structure_id

        if kind == "structure":
            return ident == structure_id(source.path, source.version)
        key = _part(ident) if kind in ("mesh", "elements") else None
        return key is not None and (made is None or made.keys is None or key in made.keys)

    def kept(self, kind: str, ident: str, made: Made | None, parts: Any) -> bytes | None:
        """A structure by what decides its bytes (``giving.kept_structure``); a part's mesh by its geometry's key,
        or by what the job says a key a file's claims made of several geometries is kept by (``claimed``); its
        element table by what its mesh is kept by and the rules facts are made by (``giving.kept_elements``)."""
        from cad._engine.giving import kept_elements, kept_structure

        if parts is None:
            return None
        if kind == "structure":
            found = parts.get(kept_structure(ident))
        else:
            key = _part(ident)
            if key is None:
                return None
            kept_by = (made.claimed if made is not None else {}).get(key, key)
            found = parts.get(kept_elements(kept_by) if kind == "elements" else kept_by)
        return None if found is None else found[0]

    def pieces(self, source: Source, version: str, made: Made, what: str,
               store: Any) -> Iterator[tuple[str, str, bytes | None]]:
        """Of ``draw``, the structure, then each part's mesh, in the order a page asks for them, so that one read
        of a pack answers one of its reads; of ``elements``, each part's table."""
        from cad._engine.giving import mesh_id, structure_id
        from cad._engine.mesh_format import TESSELLATION

        held = made.keys or frozenset()
        keys = sorted(held)
        if what == "draw":
            structure = store.get("structure", structure_id(source.path, source.version))
            yield "structure", structure_id(source.path, version), structure
            try:
                listed = [str(each["key"]) for each in json.loads(structure or b"{}").get("prototypes") or []]
            except (ValueError, TypeError, KeyError, AttributeError):
                listed = []
            keys = [*dict.fromkeys(key for key in listed if key in held), *(key for key in keys if key not in listed)]
        kind = "mesh" if what == "draw" else what
        for key in keys:
            name = mesh_id(key, TESSELLATION)
            yield kind, name, store.get(kind, name, made.claimed)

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
