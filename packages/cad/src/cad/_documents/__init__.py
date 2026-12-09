"""What cad does of each document type: one interface (``Type``, in ``base``), implemented once for each family of
types that behave alike.

The registry (``cad.registry``) says what a type is, as data every layer reads: its id, its extensions, its view, its
operations' names. What cad does of a file of the type -- the files a page reads of it, its picture, what it is
exported as, and the rest of ``Type`` -- is a method of the type's implementation, which its registry entry names
(``implementation``) and ``of`` finds. The viewer service, the commands and the hosted service ask the type; none of
them asks what kind a file is to decide what to do of it.

| Family | Types | Module |
|---|---|---|
| ``Kernel``, ``Model`` | ``step``; ``xbf`` | ``kernel`` |
| ``MeshFile``, ``Glb`` | ``stl``, ``threemf``; ``glb`` | ``mesh`` |
| ``Drawing`` | ``dxf`` | ``drawing`` |
| ``Robot`` | ``urdf``, ``srdf`` | ``robot`` |
| ``Kicad``: ``Board``, ``Schematic`` | ``kicad_pcb``; ``kicad_sch`` | ``kicad`` |
| ``Gsl`` | ``gsl`` | ``gsl`` |

``Kernel``, ``MeshFile``, ``Drawing`` and ``Robot`` are files the engine's reader reads (``engine``:
``EngineFile``), which pictures each with a still and writes the first two as other files. Where one type of a family
does what the others do not, it is a class of its own over the family's, never a test of the type's id in a method.

Which backend keeps documents of which type is the registry's one table (``cad.registry.KEPT``); ``kept`` reads it
as the implementations, and ``local_options`` says which of a verb's options a backend takes none of, from that
table and each type.

The commands' side, private: the library imports none of it (law 3), and ``cad.<type>._type`` finds a type's
implementation by the name its entry gives, on first use. Importing this package imports every family's module, so a
program that carries what it imports (the hosted service's function) carries each; a family's module imports what
its methods run only as they run, and no CAD kernel.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from pkgutil import resolve_name
from typing import Any

from cad.registry import DOCUMENT_TYPES, KEPT, MODES, VERBS, keeps, operation_for

from . import drawing, engine, gsl, kernel, kicad, mesh, robot  # noqa: F401 - every family, carried with the package
from .base import BACKEND, PAGE, PICTURE_SIZE, Artifact, Ask, Listing, Made, Refused, Source, Type

__all__ = ["BACKEND", "PAGE", "PICTURE_SIZE", "Artifact", "Ask", "Listing", "Made", "Refused", "Source", "Table",
           "Type", "kept", "local_options", "of", "said"]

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


def kept(backend: str) -> tuple[Type, ...]:
    """The implementations of the document types ``backend`` keeps (``cad.registry.KEPT``), in its row's order."""
    if backend not in KEPT:
        raise ValueError(f"{backend!r} is no backend: one of {', '.join(KEPT)}")
    return tuple(of(each) for each in KEPT[backend])


def said(nouns: list[str], last: str = "and") -> str:
    """``nouns`` in a line's words: ``a STEP, an STL and a GLB`` (``last``: ``and``, ``or``)."""
    return f"{', '.join(nouns[:-1])} {last} {nouns[-1]}" if len(nouns) > 1 else "".join(nouns)


def local_options(verb: str, backend: str = "hosted") -> dict[str, str]:
    """Of the options ``cad <verb>`` takes (every type's), the ones a run on ``backend`` takes none of, each with why
    in a refusal's words, in the order the types' parsers name them:

    - one a type says no remote run takes (``Type.local_options``: a path of this computer's, a check only a run
      here makes), unless a type the backend keeps takes it and does not say so: in that type's words;
    - one that only types the backend keeps none of take: theirs, and they stay on this computer.

    Every other option is the backend's argument of its name. None for a verb no type has an operation for."""
    takes: dict[str, list[Type]] = {}
    for entry in DOCUMENT_TYPES.values() if verb in VERBS else ():
        for mode in (None, *(MODES if verb == "inspect" else ())):
            operation = operation_for(verb, entry.id, mode)
            if operation is None or (mode is not None and operation != MODES[mode]):
                continue
            for action in _parser(entry.id, operation, f"cad {verb}")._actions:  # noqa: SLF001 - argparse has no view
                for flag in action.option_strings:
                    if flag.startswith("--") and flag not in ("--help", "--json") and of(entry.id) not in \
                            takes.setdefault(flag, []):
                        takes[flag].append(of(entry.id))
    found: dict[str, str] = {}
    for flag, types in takes.items():
        remote = [each for each in types if keeps(backend, each.entry.id)]
        told = [each.local_options(verb)[flag] for each in types if flag in each.local_options(verb)]
        if told and all(flag in each.local_options(verb) for each in remote):
            found[flag] = told[0]
        elif not remote:
            theirs = said([each.entry.noun for each in types])
            found[flag] = f"{theirs}'s own, and {theirs} {'stays' if len(types) == 1 else 'stay'} on this computer"
    return found


def _parser(document_type: str, operation: str, prog: str) -> Any:
    from cad._cli.document_types import build_parser

    return build_parser(document_type, operation, prog)


class Table(Mapping):
    """A table whose rows are made when they are first read: ``make(key)`` once for each of ``keys``. For a module's
    table that is read from the types (``local_options``), which importing the module must not do."""

    def __init__(self, keys: tuple[str, ...], make: Callable[[str], Any]) -> None:
        self._keys, self._make, self._made = tuple(keys), make, {}

    def __getitem__(self, key: str) -> Any:
        if key not in self._keys:
            raise KeyError(key)
        if key not in self._made:
            self._made[key] = self._make(key)
        return self._made[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._keys)

    def __len__(self) -> int:
        return len(self._keys)
