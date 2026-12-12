"""What is supported, answered in one place: ``supported(surface, backend, document_type, operation)``.

Four things decide it, each said once in the code and read here:

1. the **document type** implements the operation (``cad._documents``: a verb's operation of the type, the kinds a
   page saves it as, the apps it opens in, whether it has a source);
2. the **backend** has the feature the operation needs there (``wire.FEATURES``: the members a backend's class does
   not fix as none, ``MAY_HAVE``; a service passes the ones it has for whoever asks);
3. the backend keeps documents of the type (``cad.registry.KEPT``);
4. the **surface** offers the operation on that backend (``OPERATIONS``, the catalogue of what each surface offers).

A **surface** is where something is asked: the command line, the MCP tools, the CAD app (the page in an agent app's
thread) and the viewer (the page in a browser). A **backend** is what answers: a computer's own (``local``) or the
hosted service (``hosted``). The answer is yes, or the sentence that refuses it and which of the four it fails by
(``Support``).

What reads it: the verbs a link is run by on the remote (``cad._cli.remote.VERBS``) and the refusal of one that is
not (``cad._cli.verbs``); the refusal of a push of a file the remote keeps none of (``cad._cli.push``); the tools a
server lists and which server lists each (``cad._mcp.catalog``: ``VERBS``, ``LOCAL_ONLY``, ``servers``). The page asks
nothing here: it offers what ``GET /api/server``'s ``features`` and a document's read say, which are the backend's
members and the type's methods this reads too.

``docs/design/support-matrix.generated.md`` is this function written out (``as_markdown``; ``scripts/generated/regenerate.py``
writes it, and ``tests/python/packages/cad/test_support.py`` holds it current).
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterable, Mapping
from types import MappingProxyType
from typing import Any, NamedTuple

from cad.registry import BACKENDS, DOCUMENT_TYPES, KEPT, keeps, operation_for

from . import wire

__all__ = ["BACKENDS", "HERE", "MAY_HAVE", "OPERATIONS", "SURFACES", "Operation", "Support", "as_markdown",
           "offered", "supported"]

#: The surfaces, each by what a page of the documentation calls it.
SURFACES: Mapping[str, str] = MappingProxyType({"cli": "CLI", "mcp": "MCP tools", "app": "CAD app",
                                                "viewer": "viewer"})
# A backend, in a refusal's words.
_BACKEND_SAID = {"local": "a computer's own service", "hosted": "the hosted service"}
# The features the hosted service's backend may have: its own, which a computer's has none of, and those both may
# have; a computer's own may have every other (``wire.FEATURES``). Each backend's class says the same by the members it
# fixes as none, which ``tests/python/hosted/test_conformance.py`` holds this to.
_HOSTED_ONLY = ("account", "tasks")
_HOSTED = (*_HOSTED_ONLY, "feedback")
#: The features each backend may have, by its members' names (``wire.FEATURES``'s keys).
MAY_HAVE: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "local": tuple(name for name in wire.FEATURES if name not in _HOSTED_ONLY), "hosted": _HOSTED})
if set(MAY_HAVE) != set(BACKENDS) or not set(_HOSTED) <= set(wire.FEATURES):
    raise RuntimeError("MAY_HAVE names each backend, and features alone")

_BOTH = BACKENDS
_PAGES = {"app": _BOTH, "viewer": _BOTH}
_NOTHING = MappingProxyType({"local": None, "hosted": None})


class Operation(NamedTuple):
    """One thing cad does, as the catalogue lists it."""

    #: Its name: a command's (``cad <name>``), or a page's word for it.
    name: str
    #: What it is, in a line.
    said: str
    #: Which document types implement it (``cad._documents.Type``), or None for one that is of no one type: it
    #: makes a document, or reads or changes what a backend holds.
    implemented: Callable[[Any], bool] | None
    #: The feature it needs of each backend, by the backend's member (``wire.FEATURES``); None where it needs none.
    needs: Mapping[str, str | None]
    #: The backends each surface offers it on; a surface not named offers none of it.
    offers: Mapping[str, tuple[str, ...]]
    #: What it takes, where a surface offers it on one backend and a person may ask it of the other's document: the
    #: refusal's words. None where no one can ask that (a push is of a computer's file, to an account).
    alone: str | None = None

    @property
    def command(self) -> str | None:
        """The command it is, ``cad <name>``, where the command line offers it under its name."""
        return f"cad {self.name}" if "cli" in self.offers and " " not in self.name and self.name != "view" else None


def _verb(name: str) -> Callable[[Any], bool]:
    return lambda kind: operation_for(name, kind.entry.id) is not None


_TASK = MappingProxyType({"local": None, "hosted": "tasks"})
_ACCOUNT = MappingProxyType({"local": "account", "hosted": "account"})
_READ = dict(needs=_TASK, offers={"cli": _BOTH, "mcp": _BOTH})
#: Every operation, in the order the tools are listed in (``cad._mcp.catalog.VERBS``), the pages' own last.
OPERATIONS: Mapping[str, Operation] = MappingProxyType({each.name: each for each in (
    Operation("view", "a document shown in the page", lambda kind: True, _NOTHING,
              {"cli": _BOTH, "mcp": _BOTH, **_PAGES}),
    Operation("build", "a model's script run, and its document made", None, _TASK, {"cli": _BOTH, "mcp": _BOTH}),
    Operation("inspect", "a document's facts and checks", _verb("inspect"), **_READ),
    Operation("snapshot", "a document's pictures", _verb("snapshot"), **_READ),
    Operation("export", "a document written as another kind of file", _verb("export"), **_READ),
    Operation("dfm", "a part checked for a way of making it", _verb("dfm"), **_READ),
    Operation("fea", "a stress study solved", _verb("fea"), _NOTHING, {"cli": ("local",)},
              "a file of this computer's, which it solves here"),
    Operation("list", "the documents a backend holds, listed", None, {"local": None, "hosted": "account"},
              {"cli": _BOTH, "mcp": _BOTH, **_PAGES}),
    Operation("delete", "a document deleted", None, _NOTHING, {"cli": _BOTH, "mcp": _BOTH, **_PAGES}),
    Operation("push", "a computer's file put in an account", lambda kind: True, _ACCOUNT,
              {"cli": ("hosted",), "mcp": ("hosted",)}),
    Operation("clone", "an account's document written to a computer", lambda kind: True, _ACCOUNT,
              {"cli": ("hosted",), "mcp": ("hosted",)}),
    Operation("save as", "a document saved as another kind of file, from the page", lambda kind: bool(kind.exports()),
              _NOTHING, _PAGES),
    Operation("preview", "a model shown at other values of its parameters", lambda kind: kind.sourced(),
              {"local": "previews", "hosted": "previews"}, _PAGES),
    Operation("open in", "a document's file opened in another app", lambda kind: bool(kind.apps()),
              {"local": "open_in", "hosted": "open_in"}, _PAGES),
)})


#: The options of a verb that say where it writes on the computer that asks (``cad snapshot``'s ``--out``), or the
#: kind of the file written there (``cad export``'s ``--as``): the asking side's, which no backend but the
#: computer's own is sent. A tool offers them locally alone, and a run on the remote keeps them here.
HERE: Mapping[str, tuple[str, ...]] = MappingProxyType({"snapshot": ("--out",), "export": ("--as",)})


class Support(NamedTuple):
    """Whether something is supported: true where it is. Where it is not, the sentence that refuses it
    (``refusal``), the same without its subject, for a line that names a file (``clause``: ``part.urdf is a URDF,
    which <clause>``), and which of the four it fails by (``rule``: ``offers``, ``keeps``, ``implements``,
    ``feature``)."""

    refusal: str | None = None
    clause: str | None = None
    rule: str | None = None

    def __bool__(self) -> bool:
        return self.refusal is None


_YES = Support()


def _kept_said(backend: str, last: str = "and") -> str:
    from cad._documents import kept, said

    return said([f"{each.entry.noun} ({', '.join(each.entry.extensions)})" for each in kept(backend)], last)


def _named(operation: Operation) -> str:
    return operation.command or operation.name


def supported(surface: str, backend: str, document_type: str | None, operation: str, *,
              has: Iterable[str] | None = None) -> Support:
    """Whether ``surface`` (``SURFACES``) does ``operation`` (``OPERATIONS``) of a document of ``document_type`` (its
    id, an alias of it, or the kind the API names it by; None: of whichever type) on ``backend`` (``BACKENDS``): the
    module's four, each read where the code says it. ``has``: the features the backend has for whoever asks, where a
    service knows (a deployment with no CAD functions has no tasks); else the ones its kind may have (``MAY_HAVE``).
    A ``ValueError`` for a surface, a backend, a type or an operation that is none."""
    from cad._documents import of, said

    if surface not in SURFACES:
        raise ValueError(f"{surface!r} is no surface: one of {', '.join(SURFACES)}")
    if backend not in BACKENDS:
        raise ValueError(f"{backend!r} is no backend: one of {', '.join(BACKENDS)}")
    if operation not in OPERATIONS:
        raise ValueError(f"{operation!r} is no operation: one of {', '.join(OPERATIONS)}")
    found = OPERATIONS[operation]
    kind = of(document_type) if document_type is not None else None
    offered_on = found.offers.get(surface, ())
    if not offered_on:
        others = said([SURFACES[each] for each in SURFACES if each in found.offers], "and")
        clause = f"is not offered by the {SURFACES[surface]}: the {others} " \
                 f"{'has' if len(found.offers) == 1 else 'have'} it"
        return Support(f"{_named(found)} {clause}", clause, "offers")
    if backend not in offered_on:
        clause = f"takes {found.alone}" if found.alone else f"is {_BACKEND_SAID[offered_on[0]]}'s alone"
        return Support(f"{_named(found)} {clause}", clause, "offers")
    if kind is not None and found.implemented is not None:
        entry = kind.entry
        if not keeps(backend, entry.id):
            clause = f"stays on this computer: the remote keeps {_kept_said(backend)}"
            return Support(f"{entry.noun} {clause}", clause, "keeps")
        if not found.implemented(kind):
            takes = said([DOCUMENT_TYPES[each].noun for each in KEPT[backend] if found.implemented(of(each))], "or")
            clause = f"has no {found.name}: {_named(found)} takes {takes}"
            return Support(f"{entry.noun} {clause}", clause, "implements")
    feature = found.needs[backend]
    if feature is not None and feature not in (MAY_HAVE[backend] if has is None else tuple(has)):
        clause = f"needs {wire.FEATURES[feature][1]}, which {_BACKEND_SAID[backend]} has none of"
        return Support(f"{_named(found)} {clause}", clause, "feature")
    return _YES


def offered(surface: str, backend: str) -> tuple[str, ...]:
    """The operations ``surface`` does on ``backend`` of some document type, or of none, in the catalogue's order."""
    return tuple(name for name in OPERATIONS if supported(surface, backend, None, name))


# --- the matrix, written out --------------------------------------------------------------------------------------

_HEAD = """# Support matrix

<!-- GENERATED from `cad._service.support` (`as_markdown`): do not edit. `scripts/generated/regenerate.py` writes it,
and `tests/python/packages/cad/test_support.py` fails when this page and the function differ. -->

What cad does, of which document type, asked where and answered by what. One function decides every cell,
`supported(surface, backend, document_type, operation)` in `cad._service.support`, from four things the code says
once each:

1. the **document type** implements the operation (`cad._documents`);
2. the **backend** has the feature the operation needs there (its feature members, which `GET /api/server` names);
3. the backend keeps documents of the type (`cad.registry.KEPT`);
4. the **surface** offers the operation on that backend (`cad._service.support.OPERATIONS`).

A **surface** is where something is asked: the CLI, the MCP tools, the CAD app (the page in an agent app's thread)
and the viewer (the page in a browser). A **backend** is what answers: a computer's own (`local`) or the hosted
service (`hosted`). Where a cell is no, its note is the sentence a person is refused with.
"""


def _cell(found: Operation, surface: str | None, backend: str, answer: Support, notes: list[str]) -> str | None:
    """A cell of the matrix: yes, a no with its refusal's number, or None where no one can ask it (the surface has
    none of the operation, or has it of the other backend's documents alone and takes nothing else)."""
    if answer:
        return "yes"
    asked = found.offers.values() if surface is None else (found.offers.get(surface, ()),)
    if answer.rule == "offers" and not (found.alone and any(asked)) or not any(backend in on for on in
                                                                              found.offers.values()) and not found.alone:
        return None
    if answer.refusal not in notes:
        notes.append(answer.refusal)
    return f"no [{notes.index(answer.refusal) + 1}]"


def as_markdown() -> str:
    """``supported`` written out as ``docs/design/support-matrix.generated.md``: the document types each backend keeps, the
    operations each surface offers on each backend, and the operations of each document type on each backend, a
    refusal noted wherever a person is refused."""
    from cad._documents import of

    notes: list[str] = []
    view = OPERATIONS["view"]
    lines = [_HEAD, "## Document types by backend", "",
             "| Document type | Files | " + " | ".join(f"`{backend}`" for backend in BACKENDS) + " |",
             "|---|---|" + "---|" * len(BACKENDS)]
    for entry in DOCUMENT_TYPES.values():
        cells = [_cell(view, "viewer", backend, supported("viewer", backend, entry.id, "view"), notes)
                 for backend in BACKENDS]
        lines.append(f"| {entry.title} | {', '.join(f'`{suffix}`' for suffix in entry.extensions)} | "
                     + " | ".join(cells) + " |")
    pairs = [(surface, backend) for surface in SURFACES for backend in BACKENDS]
    lines += ["", "## Operations by surface and backend", "",
              "An operation of a document is of the types the next table gives it. What it needs is the feature a "
              "backend is refused without, by the key `GET /api/server`'s `features` names it by. A dash: the "
              "surface has none of it there, and no way to ask.", "",
              "| Operation | What it is | Needs | " + " | ".join(f"{SURFACES[surface]}, `{backend}`"
                                                                for surface, backend in pairs) + " |",
              "|---|---|---|" + "---|" * len(pairs)]
    for found in OPERATIONS.values():
        needed = {backend: feature for backend, feature in found.needs.items()
                  if feature is not None and any(backend in on for on in found.offers.values())}
        needs = (f"`{wire.FEATURES[next(iter(needed.values()))][0]}`" if len(needed) == len(BACKENDS)
                 and len(set(needed.values())) == 1 else
                 ", ".join(f"`{wire.FEATURES[feature][0]}` on `{backend}`" for backend, feature in needed.items()))
        cells = [_cell(found, surface, backend, supported(surface, backend, None, found.name), notes) or "-"
                 for surface, backend in pairs]
        lines.append(f"| `{_named(found)}` | {found.said} | {needs or 'nothing'} | " + " | ".join(cells) + " |")
    typed = [found for found in OPERATIONS.values() if found.implemented is not None]
    lines += ["", "## Operations by document type and backend", "",
              "Each cell is the backends an operation is done on of a document of the type, by a surface that has "
              "it there. A dash: the type has none of it.", "",
              "| Document type | " + " | ".join(f"`{_named(found)}`" for found in typed) + " |",
              "|---|" + "---|" * len(typed)]
    for entry in DOCUMENT_TYPES.values():
        cells = []
        for found in typed:
            said = []
            for backend in BACKENDS if found.implemented(of(entry.id)) else ():
                answers = [supported(surface, backend, entry.id, found.name) for surface in found.offers]
                answer = next((each for each in answers if each), answers[0])
                cell = _cell(found, None, backend, answer, notes)
                if cell is not None:
                    said.append(f"`{backend}`" if answer else f"`{backend}`: {cell}")
            cells.append(", ".join(said) or "-")
        lines.append(f"| {entry.title} | " + " | ".join(cells) + " |")
    lines += ["", "## Refusals", "", "The sentence each numbered no is refused with.", ""]
    lines += [f"{at}. \"{refusal}\"" for at, refusal in enumerate(notes, 1)]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["--docs"]:
        sys.stdout.write(as_markdown())
        return 0
    sys.stderr.write("usage: python -m cad._service.support --docs\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
