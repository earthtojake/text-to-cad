"""The library's two verbs, ``cad.export`` and ``cad.save``, and the one lookup of the function that does an
operation (``operation``).

``cad.export(source, dst)`` writes what a program holds to a file: a build123d shape, written in this process, or the
handle a model's call returns, the document the engine holds. ``cad.save(shape, "part.xbf")`` saves a shape as a
model's document. What is done to a file -- its export, ``inspect``, ``snapshot``, ``dfm``, ``fea`` -- is the ``cad``
command's alone (``cad export SRC DST``, ``cad inspect FILE``, ...), and a file given to ``cad.export`` is refused in
one line that names it.

``operation(owner, name)`` is the function that does an operation of a document type (``("step", "dfm")``) or of an
integration on its tool's own files (``("kicad", "drc")``): what the command's parser of it is made from
(``cad._cli.from_function``) and what the command runs, here or in the integration's environment
(``cad._internal.operation``). The library gives these no public name.

Kernel-free: each imports what it runs when it runs.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

__all__ = ["MODEL_KINDS", "export", "one_file", "operation", "save"]

# A shape's files, by suffix: what ``cad.export`` of a shape writes (an .xbf hands it over as a model).
_SHAPE_KINDS = {".step": "step", ".stp": "step", ".glb": "glb", ".stl": "stl", ".3mf": "threemf", ".dxf": "dxf"}
_MESHED = ("glb", "stl", "threemf")
#: What ``as_`` names of a document's, a mesh's or a shape's export (the engine's kinds, a 3MF by its suffix's word):
#: one file, whose suffix says the same.
MODEL_KINDS = {"step": "step", "glb": "glb", "stl": "stl", "3mf": "threemf", "dxf": "dxf", "xbf": "xbf", "mjcf": "mjcf",
               "urdf": "urdf"}

#: An integration's operations on its tool's own files (``cad.registry``: an integration's ``operations``), each the
#: function that does it: what ``cad <integration> <operation>`` is made from and runs.
_OF_INTEGRATIONS = {("kicad", "drc"): ("cad.kicad._check", "check"), ("kicad", "erc"): ("cad.kicad._schematic", "check"),
                    ("mujoco", "check"): ("cad.mujoco._check", "check")}
#: A type's export and snapshot that are its own code's, not the engine's verbs: a GSL model's, its checked mesh
#: (``cad.gsl._check``, the omega integration's).
_OF_TYPES = {("gsl", "export"): ("cad.gsl._check", "export"), ("gsl", "snapshot"): ("cad.gsl._check", "snapshot")}

_MADE: dict[tuple[str, str], Callable[..., Any]] = {}


# --- what a source is --------------------------------------------------------------------------------------

def _handle(source: Any) -> bool:
    """Whether ``source`` is the handle a model's call returns (``cad._engine.api.Document``), told without
    importing it."""
    kind = type(source)
    return (kind.__module__, kind.__name__) == ("cad._engine.api", "Document")


def _model(source: Any) -> bool:
    """Whether ``source`` is a model itself (``cad._engine.model.Model``), not yet called."""
    kind = type(source)
    return (kind.__module__, kind.__name__) == ("cad._engine.model", "Model")


def _named(source: Any) -> str:
    if isinstance(source, (str, os.PathLike)):
        return os.fspath(source)
    name = getattr(source, "name", None) or getattr(source, "id", None)
    return f"{type(source).__name__} {name!r}" if name else type(source).__name__


def article(word: str) -> str:
    """``word`` (a type's id) with its article as it is said: an xbf, an stl, an srdf; a step."""
    return f"{'an' if word in ('xbf', 'stl', 'srdf') else 'a'} {word}"


# --- the function that does each operation ------------------------------------------------------------------

def operation(owner: str, name: str) -> Callable[..., Any]:
    """The function that does operation ``name`` of ``owner``: a document type's, for a file of that type, or an
    integration's on its tool's own files (``kicad``'s ``drc``, ``mujoco``'s ``check``). The one lookup of it: its
    signature and words are what the ``cad`` command's parser of it is made from (``cad._cli.from_function``), and
    it is what the command runs, here or in another environment (``cad._internal.operation``). The command hands it
    a file of the owner's alone (``cad._cli.document_types``, ``cad._cli.integrations``: a file of another type is
    refused there, by name, before anything runs). Made once a pair."""
    key = (owner, name)
    if key not in _MADE:
        _MADE[key] = _make(owner, name)
    return _MADE[key]


def _make(owner: str, name: str) -> Callable[..., Any]:
    import importlib

    from cad.registry import DOCUMENT_TYPES

    if (owner, name) in _OF_INTEGRATIONS or (owner, name) in _OF_TYPES:
        module, attribute = {**_OF_INTEGRATIONS, **_OF_TYPES}[(owner, name)]
        return getattr(importlib.import_module(module), attribute)
    if owner not in DOCUMENT_TYPES:
        raise AttributeError(f"no document type or integration {owner!r} has an operation {name!r}")
    entry = DOCUMENT_TYPES[owner]
    if name not in entry.operation_names:
        raise AttributeError(f"{entry.id} has no operation {name!r}")
    if entry.id in ("kicad_pcb", "kicad_sch") and name == "export":
        return _kicad(entry.id, name)
    if name in ("export", "snapshot", "inspect"):  # the engine's own verbs, which take any file
        from cad._engine import api

        return getattr(api, name)
    if name == "dfm":
        from cad._internal.manufacturing import dfm_for

        return dfm_for(entry.id)
    if name == "interference":
        from cad._internal.interference import interference_for

        return interference_for(entry.id)
    if name == "solve":
        from cad._internal.fea.operation import solve_for

        return solve_for(entry.id)
    if name == "ranges":
        from cad._internal.ranges import ranges_for

        return ranges_for(entry.id)
    if name == "validate":
        return importlib.import_module(f"cad.{entry.id}._check").validate
    raise AttributeError(f"{entry.id} has no operation {name!r}")  # pragma: no cover - the closed set


def _kicad(document_type: str, name: str) -> Callable[..., Any]:
    """A KiCad file's export (``name``, the one operation of a KiCad type's own): KiCad's outputs of it, into a
    folder."""
    from cad.results import ExportResult

    board = document_type == "kicad_pcb"
    noun = "board" if board else "schematic"

    if board:  # an ODB++ uncompressed too, its tree (``compressed``): a board's alone
        def export(path: Path | str, to: str, out: Path | str, *, compressed: bool = True) -> ExportResult:
            from cad.kicad._export import export as run

            source = Path(path).expanduser()
            said: list[str] = []
            written = run(source, str(to), Path(out).expanduser(), warn=said.append, compressed=compressed)
            return ExportResult(path=source.resolve(), to=str(to), written=tuple(written), warnings=tuple(said))
    else:
        def export(path: Path | str, to: str, out: Path | str) -> ExportResult:  # type: ignore[misc]
            from cad.kicad._schematic import export as run

            source = Path(path).expanduser()
            written = run(source, str(to), Path(out).expanduser())
            return ExportResult(path=source.resolve(), to=str(to), written=tuple(written))

    export.__doc__ = (f"KiCad's ``to`` export of the saved {noun} into the folder ``out``, as KiCad names its "
                      "files: what ``cad export`` writes from, then puts where its destination says "
                      "(``cad.kicad._destination``). ``to`` is one of "
                      + ("``gerbers``, ``drill``, ``pos``, ``bom``, ``step``, ``glb``, ``odb``, ``ipc2581``, "
                         "``pdf`` and ``dxf`` (``cad.kicad._export``'s table says what each writes; ``compressed`` "
                         "false, an ODB++ as its uncompressed tree)" if board else
                         "``pdf`` (every sheet), ``svg`` (one a sheet), ``netlist`` (the one a board imports) and "
                         "``bom``")
                      + ". The result says the files written and any warning. ``RuntimeError`` in KiCad's words "
                        "when it fails.")
    done: Callable[..., Any] = export
    done.__module__ = f"cad.{document_type}"
    return done


# --- the verbs ------------------------------------------------------------------------------------------------

def export(source: Any, dst: Any = None, as_: str | None = None, *, tolerance: float | None = None,
           angle: float | None = None, zero: str | None = None, **options: Any) -> Any:
    """Write what a program holds to the file ``dst``, its format by its suffix: no name is made up, and ``as_`` names
    the kind only where ``dst`` cannot (the two must agree).

    ``source`` is a shape a program holds (a build123d shape) or the handle a model's call returns (the document the
    engine holds, never built again), and nothing else: a file is the ``cad`` command's (``cad export SRC DST``),
    and is refused in one line that says so. A shape writes a ``.step``, ``.glb``, ``.stl``, ``.3mf`` or ``.dxf``
    now, in this process, relative to the calling script's folder; its model's document, an ``.xbf``, is
    ``cad.save``'s. A handle writes one file, relative to the working folder: a ``.step`` (``.stp``), ``.glb``,
    ``.stl``, ``.3mf``, ``.dxf`` (of a planar document), ``.xml`` (an MJCF, its meshes in ``assets/`` beside it),
    ``.urdf`` (its meshes in ``meshes/`` beside it) or a copy of itself, an ``.xbf``.

    ``tolerance`` (mm) and ``angle`` (degrees) mesh a ``.glb``, an ``.stl`` or a ``.3mf`` finer; ``zero`` takes a
    handle's MJCF or URDF at a mechanism state. The engine's own options (``log``, ``progress``, ``daemon``) pass
    on to a handle's export. Returns what was written: a handle's rows (``cad._engine.api.Written``), a shape's
    file's path. A source with no destination, a destination that fits none, a kind it does not agree with, and an
    option the source does not take are refused by name before anything is written.
    """
    if dst is None:
        raise TypeError("cad.export(source, dst): give where to write it -- a file, its format by its suffix "
                        "(part.step, part.glb, ...)")
    if isinstance(dst, (list, tuple, set)):
        raise TypeError("cad.export writes to one destination: call it once for each")
    if isinstance(source, (str, os.PathLike)):
        raise TypeError(f"cad.export writes a shape or the handle a model's call returns, not a file "
                        f"({os.fspath(source)}): what is done to a file is the cad command's, `cad export SRC DST`")
    if _model(source):
        raise TypeError(f"cad.export writes a shape or the handle a model's call returns, not the model itself "
                        f"({_named(source)}): call it, and export the handle it returns")
    if _handle(source):
        one_file(dst, as_, flag="as_=")
        from cad._engine import api

        given = {name: value for name, value in (("tolerance", tolerance), ("angle", angle), ("zero", zero))
                 if value is not None}
        return api.export(source, dst, **given, **options)
    given = [name for name, value in (("zero", zero),) if value is not None] + sorted(options)
    if given:
        raise TypeError(f"cad.export of a shape takes as_, tolerance and angle; not {', '.join(given)}")
    one_file(dst, as_, kinds=_SHAPE_KINDS, flag="as_=")
    return _shape(source, dst, tolerance=tolerance, angle=angle, frame=sys._getframe(1))


def one_file(dst: Any, as_: str | None = None, *, kinds: dict[str, str] | None = None, flag: str = "--as ") -> None:
    """A one-file export's destination and the kind named (``as_``, one of ``MODEL_KINDS``) checked before anything
    is written: a folder (a path that ends in a separator, or a folder that is there) is refused, the export being one
    file with no name made up for it; so is an ``as_`` that is no such kind, or that names another kind than ``dst``'s
    suffix says (``kinds``: by suffix, the engine's export kinds unless given), naming both. ``flag`` is how a refusal
    spells the kind named: the command's ``--as KIND``, the library's ``as_=KIND``."""
    from cad._internal.refused import ArgumentRefused

    text = os.fspath(dst) if isinstance(dst, (str, os.PathLike)) else ""
    if text and (text.endswith(("/", os.sep)) or os.path.isdir(os.path.expanduser(text))):
        raise ArgumentRefused(f"{text} is a folder, and the export is one file: name the file (its format by its "
                              "suffix: part.step, part.glb, ...)")
    if as_ is None:
        return
    if as_ not in MODEL_KINDS:
        raise ArgumentRefused(f"{flag}{as_}: the export is one of {', '.join(MODEL_KINDS)}")
    from cad._engine.export import KINDS, LABELS

    if kinds is None:
        kinds = {suffix: kind.name for kind in KINDS.values() for suffix in kind.suffixes}
    said = kinds.get(Path(text).suffix.lower())
    if said is not None and said != MODEL_KINDS[as_]:
        raise ArgumentRefused(f"{text}'s suffix says {LABELS[said]}, and {flag}{as_} says {LABELS[MODEL_KINDS[as_]]}: "
                              "they must agree")


def _shape(shape: Any, destination: Any, *, tolerance: float | None, angle: float | None, frame: Any) -> Any:
    """``cad.export(shape, DST)``: a file of a shape, written now (``api.write_shape``, as ``step(shape, path)``
    wrote one); its model's ``.xbf`` is ``save``'s."""
    from cad._engine import api

    if not isinstance(destination, (str, os.PathLike)) or not os.fspath(destination):
        raise TypeError("cad.export(shape, destination) takes the file's path")
    suffix = Path(os.fspath(destination)).suffix.lower()
    if suffix == ".xbf":
        raise ValueError(f"cad.export writes a shape's other files; its model's document, "
                         f"{os.fspath(destination)!r}, is cad.save(shape, {os.fspath(destination)!r})")
    kind = _SHAPE_KINDS.get(suffix)
    if kind is None:
        raise ValueError(f"cad.export writes a shape to a .step, a .glb, an .stl, a .3mf or a .dxf, not "
                         f"{os.fspath(destination)!r}: save it as a model first (cad.save) for anything else")
    if kind not in _MESHED and (tolerance is not None or angle is not None):
        raise TypeError(f"cad.export of a shape to a {suffix} takes no tolerance or angle: only a .glb, an .stl and a "
                        ".3mf are meshed")
    return api.write_shape(shape, kind, destination, None, frame, tolerance, angle)


def save(shape: Any, path: Any = None, *, animations: Any = None) -> Any:
    """Save a shape a program holds as a model's document, its ``.xbf`` at ``path`` (relative to the calling
    script's folder, or the working folder where there is none): handed to the engine, which names the model for
    the file, records the calling script as its build closure, writes the ``.xbf`` (only where it differs or is
    missing) and serves its page. ``animations``: its clips, ``animation()`` builders on the shape or a part of it.
    Returns the model's handle, which ``cad.export`` takes. A file of another kind is ``cad.export``'s; a model's
    handle or a file is its document already (``cad.export(handle, "copy.xbf")`` writes a copy)."""
    if path is None:
        raise TypeError("cad.save(shape, path): give the model's .xbf, the file it is saved as (part.xbf)")
    if not isinstance(path, (str, os.PathLike)) or not os.fspath(path):
        raise TypeError("cad.save(shape, path) takes the .xbf's path")
    if Path(os.fspath(path)).suffix.lower() != ".xbf":
        raise ValueError(f"cad.save writes a model's .xbf, not {os.fspath(path)!r}: a shape's other files are "
                         f"cad.export(shape, {os.fspath(path)!r})")
    if isinstance(shape, (str, os.PathLike)) or _handle(shape) or _model(shape):
        raise TypeError(f"cad.save takes a shape a program holds, not {_named(shape)}: a model's document is its .xbf "
                        "already, and cad.export(handle, 'copy.xbf') writes a copy of a model's")
    from cad._engine import api

    return api.hand_over(shape, None, animations=animations, frame=sys._getframe(1), out=path)
