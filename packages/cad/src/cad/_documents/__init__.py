"""What cad does of each document type: one interface (``Type``, in ``base``), implemented once for each family of
types that behave alike.

The registry (``cad.registry``) says what a type is, as data every layer reads: its id, its extensions, its view, its
operations' names. What cad does of a file of the type -- the files a page reads of it, its picture, what it is
exported as, and the rest of ``Type`` -- is a method of the type's implementation, which its registry entry names
(``implementation``) and ``of`` finds. The viewer service, the commands and the hosted service ask the type; none of
them asks what kind a file is to decide what to do of it.

| Family | Types | Module |
|---|---|---|
| ``Kernel`` | ``xbf``, ``step`` | ``kernel`` |
| ``MeshFile``, ``Glb`` | ``stl``, ``threemf``; ``glb`` | ``mesh`` |
| ``Drawing`` | ``dxf`` | ``drawing`` |
| ``Robot`` | ``urdf``, ``srdf`` | ``robot`` |
| ``Kicad`` | ``kicad_pcb``, ``kicad_sch`` | ``kicad`` |
| ``Gsl`` | ``gsl`` | ``gsl`` |

``Kernel``, ``MeshFile``, ``Drawing`` and ``Robot`` are files the engine's reader reads (``engine``:
``EngineFile``), which pictures each with a still and writes the first two as other files.

The commands' side, private: the library imports none of it (law 3), and ``cad.<type>._type`` finds a type's
implementation by the name its entry gives, on first use. Importing this package imports every family's module, so a
program that carries what it imports (the hosted service's function) carries each; a family's module imports what
its methods run only as they run, and no CAD kernel.
"""

from __future__ import annotations

from pkgutil import resolve_name

from cad.registry import DOCUMENT_TYPES

from . import drawing, engine, gsl, kernel, kicad, mesh, robot  # noqa: F401 - every family, carried with the package
from .base import BACKEND, PAGE, PICTURE_SIZE, Artifact, Ask, Listing, Made, Refused, Source, Type

__all__ = ["BACKEND", "PAGE", "PICTURE_SIZE", "Artifact", "Ask", "Listing", "Made", "Refused", "Source", "Type", "of"]

# A type's id by the kind the API names it by (``wire``: ``3mf`` is ``threemf``).
_BY_WIRE = {entry.wire: entry.id for entry in DOCUMENT_TYPES.values()}
_TYPES: dict[str, Type] = {}


def of(kind: str) -> Type:
    """The implementation of the document type ``kind`` names: its id, an alias of it (``model``), or the kind the
    API names it by (``3mf``). One object a type; a ``ValueError`` for what names none."""
    entry = DOCUMENT_TYPES.get(_BY_WIRE.get(kind, kind)) if isinstance(kind, str) else None
    if entry is None:
        raise ValueError(f"{kind} is no kind of document")
    found = _TYPES.get(entry.id)
    if found is None:
        found = _TYPES[entry.id] = resolve_name(entry.implementation)(entry)
    return found
