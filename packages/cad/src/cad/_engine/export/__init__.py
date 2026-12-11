"""Exports: a document translated to a file. One writer, one document, two triggers.

``translate(document, kind, path)`` writes one
file of ``kind`` (``KINDS``: ``xbf``, ``step``, ``glb``, ``stl``, ``threemf``, ``dxf``, ``mjcf``, ``urdf``) from a
document: a ``Source`` -- one read from an ``.xbf`` or a ``.step`` (``Source.read``), or from a document's
bytes held in memory, a build's or a shape's (``build.held_source``); or a mesh
file (``.glb``, ``.stl``, ``.3mf``), which libcad's core writes as another with no kernel
(``cad._libcad.convert``: ``prepare``). A
derived file a decorator declares and a file ``cad export`` asks for are the same
call, so the same document writes the same bytes.

A STEP, an STL, a 3MF or a GLB of a document at the engine's mesh is libcad's (``_by_libcad``:
``cad._libcad.Document.export`` of the document's bytes, its parts given the meshes below), as ``cad export``
writes one (``api._by_occt``), so a declared file and ``cad export`` of its xbf are the same bytes. The
kernel's writers of those kinds write an export at its own tolerance or angle, one of an ``xbf/9`` left as it
is (libcad reads it as it is, the kernel as its upgrade), and any where libcad does not load: placed as the
kernel reads the file, which can differ from libcad's canonical placements in last bits.

A GLB, an STL or a 3MF is meshed at the engine's one tolerance, the viewer's, from the one mesh
cache, unless the export gives its own (``tolerance``: a ceiling on the linear deflection in
millimetres, for a print whose fits are finer than a quarter per cent of the part, or a picture whose
curves are; ``angle``: a ceiling on the angular deflection in degrees): then each part is meshed
again, at the finer of its own and the ceiling (``engine/mesh.py``; by libcad on threads, ``export/mesh.py``), for
that file alone, never cached, and the file says it (``tolerance_of``, ``angle_of``, ``within``, ``export/mesh.py``); a face
the mesher leaves without triangles is told by name (``told``), since which faces it leaves changes
with the deflection. No other kind is meshed by the export, so no other takes either.

The file holds the document as its code built it: every part, placed where the document
places it, in its colours, with its motion. No translation selects a part or a state: a
posed or partial file is a function in the model's code. A mesh file is a source of the other
two mesh kinds, holding what its format carries (``README``, **Translation formats**), and of
nothing else: there is no B-rep in it, so no xbf, STEP, DXF, MJCF or URDF (a robot description's masses
are its solids'); nor is a mesh file written from one of its own kind. An xbf is written from a STEP
(read into a document first); an xbf is never written from another, which already is the document. A GLB carries every configuration sequence the document defines as a glTF
animation of the same name, baked by forward kinematics (``export/motion.py``), and every
``animation()`` its code made (``export/animation.py``), from a build's tree or from the record of
them the xbf carries, so a GLB exported from the xbf is the build's own. STEP, STL and 3MF ignore both. A
DXF is drawn from a planar document alone (``export/dxf.py``): a 3D one is refused. An MJCF
(``.xml``, ``.mjcf``) is the document's robot description (``describe``, ``description.py``) as MuJoCo
reads one, its meshes binary STLs in an ``assets`` folder beside it (``export/mjcf.py``); a URDF
(``.urdf``, ``export/urdf.py``) is the same description as ROS reads one, its meshes in a ``meshes``
folder beside it; describing loads the kernel, so it happens in the writer alone.

Every file is written to a temporary file beside its target and moved over it; a DXF only
when its bytes change, and an MJCF, a URDF and each of their meshes alike (each writer stages
them itself).

**Refused before anything is written.** ``translate`` is ``prepare`` then ``Prepared.land``: ``prepare``
checks a destination against the document -- its kind, its options, its source -- and, for a kind that
can refuse only once it has drawn the file (a DXF's 3D document, an edge off the plane, a bad layer
name or a failed drawing check; a GLB's motion that does not settle; a robot description that does
not describe), draws it then (``Kind.render``), holding its bytes, writing nothing; ``land`` writes it.
An export of several destinations prepares every one before it lands any (``worker._export``), so a
refusal leaves no file behind. What fails after that -- the disk, the kernel's STEP writer -- fails
once some files are written, and says which (``ExportIncomplete``).

What a writer must say about a file it writes -- a robot writer's renamed link or joint -- it says with
``note(text)``: a line ``translate`` hands its ``told`` (the build's and the export's log), or, written
outside a translation, an ``ExportWarning``. A robot writer says what the file holds too, with
``described(summary)`` (``Description.summary``): ``translate`` hands it, with every note the file was
written with (``notes``), to its ``summary``, which the export's row carries (``said.robot`` says it).

A robot description (an MJCF, a URDF) may be taken at a mechanism state of the document (``zero``: every
joint's zero at that state, ``describe``'s **The zero**): ``zero_of`` refuses one for any other kind, by
name, before anything is written.

Importing this package imports no kernel: a kind's writer loads on its first use.
"""

from __future__ import annotations

import contextlib
import contextvars
import importlib
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from cad._engine.atomic_replace import put

__all__ = ["KINDS", "LIBCAD", "MAX_ANGLE", "MIN_ANGLE", "MIN_TOLERANCE", "ROBOTS", "TOLERANT", "ExportIncomplete",
           "ExportRefused", "ExportWarning", "Held", "Kind", "Prepared", "Source", "View", "angle_of", "described",
           "kind_of", "note", "prepare", "refused", "told_meshed", "tolerance_of", "translate", "within", "zero_of"]


class ExportRefused(ValueError):
    """An export the engine will not write, said by name before anything is written."""


class ExportIncomplete(RuntimeError):
    """An export that failed once it had written some of its destinations: which it wrote, which
    failed, and why (its ``__cause__``). No refusal: what it wrote stays, and it says so."""

    def __init__(self, written: list[str], failed: str, rest: list[str], error: BaseException) -> None:
        def named(names: list[str]) -> str:
            listed = " and ".join(names) if len(names) < 3 else f"{', '.join(names[:-1])} and {names[-1]}"
            return f"{listed} {'was' if len(names) == 1 else 'were'}"

        super().__init__(f"{failed}: {error} ({named(written)} written before it"
                         + (f"; {named(rest)} not" if rest else "") + ")")
        self.written, self.failed, self.rest = list(written), failed, list(rest)

    def failed_type(self) -> dict[str, str]:
        """The type it is told by (``frames.failed_type``'s ``{"type"}``): its cause's, a write that
        failed (an ``OSError``, the kernel's); its own where its cause is a refusal, which this is not."""
        cause = self.__cause__
        kind = type(self if cause is None or isinstance(cause, ValueError) else cause)
        return {"type": kind.__qualname__ if kind.__module__ == "builtins" else f"{kind.__module__}.{kind.__qualname__}"}


class ExportWarning(UserWarning):
    """What a writer says of a file it wrote, outside a translation (``note``)."""


# The lines the translation running in this context hears (``note``), or None outside one.
_NOTES: "contextvars.ContextVar[list[str] | None]" = contextvars.ContextVar("cad_export_notes", default=None)
# What the robot file the translation running in this context writes holds (``described``), or None outside one.
_SUMMARY: "contextvars.ContextVar[list[dict[str, Any]] | None]" = contextvars.ContextVar("cad_export_summary",
                                                                                        default=None)


def note(text: str) -> None:
    """Say ``text`` of the file being written: to the translation's ``told``, else as an ``ExportWarning``."""
    heard = _NOTES.get()
    if heard is None:
        import warnings

        warnings.warn(text, ExportWarning, stacklevel=2)
    elif text not in heard:
        heard.append(text)


def described(summary: dict[str, Any]) -> None:
    """Say what the robot file being written holds (``Description.summary``): to the translation's
    ``summary``; outside one, nowhere."""
    heard = _SUMMARY.get()
    if heard is not None:
        heard.append(summary)


@dataclass(frozen=True)
class Kind:
    """One file kind: its name, the suffixes its files end in (the first is its own), the
    writer (``module:function``, loaded on first use: ``write(view, path)``), whether
    the kind is written atomically here (an xbf saves itself atomically), and, for a kind that
    can refuse a document only once it has drawn its file, the drawing (``render``,
    ``module:function``: ``render(view)``, every check made and the file's bytes held, nothing
    written, answering what writes them at a path)."""

    name: str
    suffixes: tuple[str, ...]
    writer: str
    atomic: bool = True
    render: str | None = None

    @property
    def suffix(self) -> str:
        return self.suffixes[0]

    def write(self, view: "View", path: Path) -> None:
        module, _sep, function = self.writer.partition(":")
        getattr(importlib.import_module(module), function)(view, path)

    def rendered(self, view: "View") -> Callable[[Path], None] | None:
        """The kind's drawing of ``view`` (``render``), or None for a kind that draws as it writes."""
        if self.render is None:
            return None
        module, _sep, function = self.render.partition(":")
        return getattr(importlib.import_module(module), function)(view)


KINDS: dict[str, Kind] = {
    "xbf": Kind("xbf", (".xbf",), "cad._engine.export.tree:write_xbf", atomic=False),
    "step": Kind("step", (".step", ".stp"), "cad._engine.export.step:write"),
    "glb": Kind("glb", (".glb",), "cad._engine.export.glb:write", render="cad._engine.export.glb:rendered"),
    "stl": Kind("stl", (".stl",), "cad._engine.export.stl:write"),
    "threemf": Kind("threemf", (".3mf",), "cad._engine.export.threemf:write"),
    # A drawing replaces its file itself, and only when its bytes change.
    "dxf": Kind("dxf", (".dxf",), "cad._engine.export.dxf:write", atomic=False, render="cad._engine.export.dxf:rendered"),
    # A MuJoCo model and its mesh folder, staged and moved into place by its writer.
    "mjcf": Kind("mjcf", (".xml", ".mjcf"), "cad._engine.export.mjcf:write", atomic=False,
                 render="cad._engine.export.mjcf:rendered_view"),
    # A ROS robot and its mesh folder, staged likewise.
    "urdf": Kind("urdf", (".urdf",), "cad._engine.export.urdf:write", atomic=False,
                 render="cad._engine.export.urdf:rendered_view"),
}
# What a source file is read as: a document, or a mesh file's triangles.
SOURCES = (".xbf", ".step", ".stp")
MESHES = (".glb", ".stl", ".3mf")
# A kind's name in a sentence.
LABELS = {"xbf": "xbf", "step": "STEP", "glb": "GLB", "stl": "STL", "threemf": "3MF", "dxf": "DXF", "mjcf": "MJCF",
          "urdf": "URDF"}
# The date of every entry of a zip the package writes (a 3MF): a file is a function of
# what it holds, never of the clock it was written by (zipfile stamps each entry with the time).
ZIP_DATE = (1980, 1, 1, 0, 0, 0)
# The kinds an export's own tolerance or angle meshes, and the finest tolerance it takes, in
# millimetres: a micron, finer than any printer resolves, past which a part's triangles run to millions.
TOLERANT = ("glb", "stl", "threemf")
MIN_TOLERANCE = 0.001
# The kinds a robot description is written as, which alone take a ``zero`` state.
ROBOTS = ("mjcf", "urdf")
# The kinds that write each part's look (its PBR factors), so say the texture maps they leave out.
LOOKS = ("glb", "threemf")
# The angles an export takes, in degrees: at most the viewer's own (``mesh_format.ANGULAR``, which this
# module does not import: a test holds them equal), so a file is never coarser than the viewer's mesh,
# and at least one, past which a small round part's triangles run to millions.
MAX_ANGLE = 28.5
MIN_ANGLE = 1.0


def refused(source: Any, destination: Any) -> str | None:
    """Why the file at ``source`` (a path) is never translated to ``destination``, by their
    suffixes alone, or None: a mesh holds no B-rep, so no xbf, STEP, DXF, MJCF or URDF is made from one, and
    a mesh file is not written from one of its own kind."""
    source, kind = Path(source), kind_of(destination)
    if source.suffix.lower() == ".xbf" and kind == "xbf" and source.resolve() == Path(destination).resolve():
        return "export to a different XBF path; the original document is preserved"
    if source.suffix.lower() not in MESHES:
        return None
    if kind in ("xbf", "step", "dxf", "mjcf", "urdf"):
        return f"{source.resolve()} is a mesh: it has no B-rep, and no {LABELS[kind]} export is made from one"
    if kind == kind_of(source):
        from cad.registry import DOCUMENT_TYPES

        return f"{DOCUMENT_TYPES[kind].noun} is not written from another {LABELS[kind]}: the file already is one"
    return None


def tolerance_of(tolerance: Any, destinations: Any = ()) -> float | None:
    """An export's own tolerance checked, in millimetres, or None for the engine's: a finite number of at
    least ``MIN_TOLERANCE``, and every destination a GLB, an STL or a 3MF, refused by name before anything
    is written. It is a ceiling: what a file says it was meshed within is what its parts were (``mesh.meshes``)."""
    if tolerance is None:
        return None
    if isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)):
        raise ExportRefused(f"tolerance is a number of millimetres, not {tolerance!r}")
    value = float(tolerance)
    if not value >= MIN_TOLERANCE or value == float("inf"):
        raise ExportRefused(f"tolerance is a finite number of at least {MIN_TOLERANCE:g} mm, not {tolerance!r}")
    _meshed(destinations, "a tolerance")
    return value


def angle_of(angle: Any, destinations: Any = ()) -> float | None:
    """An export's own angle checked, in degrees, or None for the engine's: a number from ``MIN_ANGLE`` to
    ``MAX_ANGLE``, and every destination a GLB, an STL or a 3MF, refused by name before anything is
    written."""
    if angle is None:
        return None
    if isinstance(angle, bool) or not isinstance(angle, (int, float)):
        raise ExportRefused(f"angle is a number of degrees, not {angle!r}")
    value = float(angle)
    if not MIN_ANGLE <= value <= MAX_ANGLE:
        raise ExportRefused(f"angle is from {MIN_ANGLE:g} to {MAX_ANGLE:g} degrees (the viewer's own: a file is never "
                            f"coarser than its mesh), not {angle!r}")
    _meshed(destinations, "an angle")
    return value


def _meshed(destinations: Any, option: str) -> None:
    for destination in destinations:
        if kind_of(destination) not in TOLERANT:
            raise ExportRefused(f"{Path(destination).name}: {option} meshes a GLB, an STL or a 3MF; export the "
                                f"{LABELS[kind_of(destination)]} without one")


def within(tolerance: float | None, angle: float | None) -> str:
    """What an export's own tolerance and angle meshed a file to within, as the file and its told lines
    say it: ``0.01 mm``, ``5 degrees``, ``0.01 mm and 5 degrees``."""
    return " and ".join(([] if tolerance is None else [f"{tolerance:g} mm"])
                        + ([] if angle is None else [f"{angle:g} degree{'' if angle == 1 else 's'}"]))


def left_unmeshed(target: str, faces: int, name: Any, tolerance: float | None, angle: float | None) -> str:
    """The line an export says of a part's ``faces`` its mesher left without triangles in the file ``target``: meshing
    to within the export's own tolerance and angle (``within``), or, at neither, at the viewer's tolerance."""
    to = within(tolerance, angle)
    return (f"{target}: {faces} face{'s' if faces != 1 else ''} of {name} left without triangles meshing "
            + (f"to within {to}" if to else "at the viewer's tolerance"))


def zero_of(zero: Any, destinations: Any = ()) -> str | None:
    """An export's ``zero`` state checked, or None: a mechanism state's name, and every destination a
    robot description (an MJCF or a URDF), refused by name before anything is written. Whether the
    document has the state is ``describe``'s to say."""
    if zero is None:
        return None
    if not isinstance(zero, str) or not zero:
        raise ExportRefused(f"zero is a mechanism state's name, not {zero!r}")
    for destination in destinations:
        if kind_of(destination) not in ROBOTS:
            raise ExportRefused(f"{Path(destination).name}: a zero state poses a robot description (.xml, .urdf); "
                                f"export the {LABELS[kind_of(destination)]} without one")
    return zero


def kind_of(path: Any) -> str:
    """The kind a destination's suffix names; an unknown suffix is refused by name."""
    suffix = Path(path).suffix.lower()
    for kind in KINDS.values():
        if suffix in kind.suffixes:
            return kind.name
    known = ", ".join(suffix for kind in KINDS.values() for suffix in kind.suffixes)
    raise ExportRefused(f"{Path(path).name}: an export is one of {known}")


# --- a document to translate ---------------------------------------------------------------


class Source:
    """A document to translate: its structure (``document.Loaded.structure``'s shape: the
    prototypes with names, colours, materials and element names, the instances with world
    matrices, the tree, the mechanism as ``kinematics``), each part's shape by its key, the
    XCAF document when one is held, each assembly occurrence's placement, and the
    mechanism itself. Its shapes were read from a document's bytes, a file's or a build's held in memory, and
    are meshed from their bytes as read, by the rule its writer record says (``shape_data``). A mesh file's
    source (``mesh``: its kind) has no
    shapes: each part's mesh is held as the file has it (``meshes``, by key)."""

    def __init__(self, structure: dict[str, Any], shapes: dict[str, Any], *, xcaf: Any = None,
                 world: Callable[[tuple[int, ...]], Any] | None = None, mechanism: Any = None,
                 foreign: bool = False, path: Path | None = None, animations: Any = None,
                 meshes: dict[str, Any] | None = None, mesh: str | None = None,
                 local: Callable[[tuple[int, ...]], Any] | None = None,
                 local_placements: dict[tuple[int, ...], Any] | None = None, loaded: Any = None,
                 data: bytes | None = None) -> None:
        self.structure = structure
        # The bytes the document was read from where they are held in memory (``build.held_source``): what libcad
        # reads to write it (``_by_libcad``); a file's are its file's.
        self.data = data
        # The document as its reader read it (``document.Loaded``), where it was read -- a file's, a held
        # document's bytes -- which a manufacturing check measures as it is (``_dfm_brep.of_source``);
        # None for a build's own document, measured from its shapes.
        self.loaded = loaded
        # Each occurrence's placement in its assembly's frame (``local``), and the same as a table of
        # column-major 4x4s where the document is not in this process to ask (``local_placements``,
        # what a document's ``result`` carries): what ``shape`` places each node of the tree by.
        self._local = local
        self.local_placements = local_placements
        self.shapes = shapes
        self.xcaf = xcaf
        self._world = world
        self.mechanism = mechanism
        # The animations the build's code made (``animations.harvest``): a built source's from its
        # tree, a read one's from the document's record of them (``document.Loaded.animations``). A
        # GLB bakes them (``export/animation.py``); no other export reads them.
        self.animations = animations
        # A document this engine did not write (a foreign STEP): its keys are its reader's,
        # made again from the geometry before an xbf holds them.
        self.foreign = foreign
        self.path = path
        self.meshes = meshes
        self.mesh = mesh
        self._bytes: dict[str, bytes] = {}
        self._lock = threading.Lock()

    @property
    def name(self) -> str:
        return self.structure["name"]

    @classmethod
    def read(cls, path: Any) -> "Source":
        """A document read from its file (``document.load``: held while the file stays as it
        was): an ``.xbf``, or a ``.step``/``.stp`` read into a document first; or a mesh file,
        named and not read (``mesh``: its kind), which ``prepare`` hands to libcad's core whole."""
        path = Path(path)
        suffix = path.suffix.lower()
        if suffix in MESHES:
            if not path.is_file():
                raise ExportRefused(f"no mesh {path}")
            from cad._engine.ids import stamp

            kind = {".glb": "glb", ".stl": "stl", ".3mf": "threemf"}[suffix]
            structure = {"name": path.stem, "path": str(path), "version": stamp(path.stat()), "units": "mm",
                         "kind": kind, "prototypes": [], "instances": [], "tree": {"name": path.stem, "children": []}}
            return cls(structure, {}, path=path, mesh=kind)
        if suffix not in SOURCES:
            raise ExportRefused(f"{path} is no document: an export reads an .xbf, a .step or a mesh "
                                f"({', '.join(MESHES)})")
        from cad._engine import document

        if not path.is_file():
            raise ExportRefused(f"no document {path}")
        return cls.from_loaded(document.load(path))

    @classmethod
    def from_loaded(cls, loaded: Any) -> "Source":
        """A document its reader read (``document.Loaded``), as a source."""
        return cls(loaded.structure(), {p.key: p.shape for p in loaded.prototypes}, xcaf=loaded.doc,
                   world=lambda occurrence: loaded.worlds.get(occurrence),
                   local=lambda occurrence: loaded.locals.get(occurrence), mechanism=loaded.mechanism,
                   foreign=loaded.writer is None, path=loaded.path, animations=loaded.animations, loaded=loaded)

    def world(self, occurrence: tuple[int, ...]) -> Any:
        """An occurrence's placement as built, a 4x4 matrix (numpy), or None."""
        import numpy as np

        from cad._engine.mechanism import _numpy

        if self._world is None:
            return None
        found = self._world(tuple(occurrence))
        return None if found is None else np.asarray(_numpy(found), dtype=float)

    def shape_data(self, key: str) -> bytes:
        """A part's shape bytes, the ones it is keyed and meshed from (``document.part_bytes``), by the rule its
        document's writer record says."""
        with self._lock:
            found = self._bytes.get(key)
        if found is None:
            shape = self.shapes[key]
            if isinstance(shape, (bytes, bytearray)):
                found = bytes(shape)
            else:
                from cad._engine import document

                writer = self.loaded.writer if self.loaded is not None else None
                found = document.part_bytes(shape, writer)
            with self._lock:
                self._bytes[key] = found
        return found

    def view(self) -> "View":
        return View.of(self)

    def locals(self) -> dict[tuple[int, ...], list[float]]:
        """Each occurrence's placement in its assembly's frame, by its path of component indices,
        a column-major 4x4 as an instance's ``matrix`` is: what ``shape`` places each node by, and
        what a document's ``result`` hands the process it is transferred into (``local_placements``)."""
        if self.local_placements is not None:
            return self.local_placements
        found: dict[tuple[int, ...], list[float]] = {}
        if self._local is None:
            return found
        from cad._engine.mechanism import _numpy

        def visit(tree: dict[str, Any], path: tuple[int, ...]) -> None:
            if path:
                placed = self._local(path)
                if placed is not None:
                    found[path] = [float(value) for value in _numpy(placed).T.reshape(-1)]
            for at, child in enumerate(tree.get("children") or ()):
                visit(child, path + (at,))

        visit(self.structure["tree"], ())
        return found

    def shape(self) -> Any:
        """The document as a build123d compound tree, the tree its model's body returned: an
        assembly node a ``Compound`` of its components, placed in its parent's frame where the
        document places it, and a part a shape of its own on the prototype's geometry, placed in
        its assembly's frame, labelled, coloured and given its material. So every node stands where
        it stood in the body: a sub-assembly keeps its own placement, never pushed into its leaves."""
        import numpy as np
        from build123d import Compound, Location
        from build123d.importers import topods_lut
        from build123d.topology.shape_core import downcast
        from nanocct.gp import gp_Trsf
        from nanocct.TopLoc import TopLoc_Location

        from cad._engine.colors import color as as_color
        from cad._engine.export.tree import _material
        from cad._engine.mesh import read_shape

        instances = self.structure["instances"]
        placements = self.locals()

        def matrix_of(column_major: Any) -> Any:
            return np.array(column_major, dtype=float).reshape(4, 4).T

        def located(made: Any, matrix: Any) -> Any:
            if not np.allclose(matrix, np.eye(4), rtol=0.0, atol=0.0):
                trsf = gp_Trsf()
                trsf.SetValues(*(float(matrix[row, column]) for row in range(3) for column in range(4)))
                made.move(Location(TopLoc_Location(trsf)))
            return made

        def node(tree: dict[str, Any], path: tuple[int, ...], parent: Any) -> Any:
            given = placements.get(path)
            local = np.eye(4) if given is None else matrix_of(given)
            if "children" in tree:
                world = parent @ local
                made = Compound(children=[node(child, path + (at,), world) for at, child in enumerate(tree["children"])],
                                label=tree["name"])
                return located(made, local)
            prototype = self.structure["prototypes"][tree["prototype"]]
            instance = instances[tree["instance"]]
            shape = self.shapes[prototype["key"]]
            topods = downcast(read_shape(shape) if isinstance(shape, (bytes, bytearray)) else shape)
            made = topods_lut[type(topods)](topods)
            made.label = tree["name"]
            rgba = instance.get("color") or prototype.get("color")
            made.color = as_color(rgba) if rgba else None
            material = _material(prototype.get("material"))
            if material is not None:
                made.material = material
            # What the part declares for a robot description travels with it (``declarations``): each frame
            # as the Location the model gave, read back from its 16 floats.
            if prototype.get("frames"):
                frames = {}
                for frame_name, values in prototype["frames"].items():
                    rows = matrix_of(values)
                    trsf = gp_Trsf()
                    trsf.SetValues(*(float(value) for value in rows[:3, :].reshape(-1)))
                    frames[frame_name] = Location(TopLoc_Location(trsf))
                made.__dict__["_frames"] = frames
            if prototype.get("body") is not None:
                made.__dict__["_body"] = prototype["body"]
            if prototype.get("drives"):
                # A joint's limits back on the node holding it, ``up`` levels above the part (``declare``).
                own = {label: {key: value for key, value in bounds.items() if key != "up"}
                       for label, bounds in prototype["drives"].items() if not bounds.get("up")}
                if own:
                    made.__dict__["_drives"] = own
                above = [(int(bounds["up"]), label, {key: value for key, value in bounds.items() if key != "up"})
                         for label, bounds in prototype["drives"].items() if bounds.get("up")]
                if above:
                    made.__dict__[_DRIVES] = above
            if prototype.get("pointMasses"):
                points = {}
                for point_name, point in prototype["pointMasses"].items():
                    rows = matrix_of(point["at"])
                    trsf = gp_Trsf()
                    trsf.SetValues(*(float(value) for value in rows[:3, :].reshape(-1)))
                    inertia = point.get("inertia")
                    points[point_name] = (float(point["grams"]), Location(TopLoc_Location(trsf)),
                                          None if inertia is None else tuple(float(value) for value in inertia))
                made.__dict__["_points"] = points
            if prototype.get("mass"):
                # Each mass back on the node that declared it, ``up`` levels above the part (``declare``).
                made.__dict__[_MASSES] = [(int(up), float(grams)) for up, grams in prototype["mass"]]
            # Each ``free`` and ``link`` likewise.
            nodes = [(int(up), "_free", True) for up in prototype.get("free") or ()]
            nodes += [(int(up), "_link", str(name)) for up, name in prototype.get("link") or ()]
            if nodes:
                made.__dict__[_NODES] = nodes
            # A part stands where its instance does: at its own placement in its assembly, unless the
            # document places it elsewhere (a posed structure), where it stands in its assembly's frame.
            world = matrix_of(instance["matrix"])
            if given is None or not np.allclose(parent @ local, world, rtol=0.0, atol=1e-9):
                local = np.linalg.inv(parent) @ world
            return located(made, local)

        def declare(made: Any, above: list[Any]) -> None:
            chain = [*above, made]
            for up, grams in made.__dict__.pop(_MASSES, ()):
                if up < len(chain):
                    chain[-1 - up].__dict__["_mass"] = grams
            for up, key, value in made.__dict__.pop(_NODES, ()):
                if up < len(chain):
                    chain[-1 - up].__dict__[key] = value
            for up, label, bounds in made.__dict__.pop(_DRIVES, ()):
                if up < len(chain):
                    held = chain[-1 - up].__dict__
                    held["_drives"] = {**(held.get("_drives") or {}), label: bounds}
            for child in made.__dict__.get("_NodeMixin__children") or ():
                declare(child, chain)

        made = node(self.structure["tree"], (), np.eye(4))
        declare(made, [])
        return made


_STRUCTURES: dict[int, tuple[Any, Any, dict[str, Any]]] = {}
# A rebuilt part's masses, its ``free`` and ``link`` declarations and the drive limits of the joints its
# assemblies hold, until ``Source.shape`` puts each on the node that declared it.
_MASSES = "_cad_masses"
_NODES = "_cad_nodes"
_DRIVES = "_cad_drives"  # and the joints' limits an assembly above it holds


@dataclass
class Held:
    """A document's bytes, named as the document is: held in memory (a build's, a shape's handed over), or a file's
    (``path``, an ``.xbf``'s or a STEP's, read once). The kernel reads them (``source``: ``build.held_source``, or
    ``Source.read`` of the file) only for an export libcad does not write (``_by_libcad``)."""

    data: bytes = field(repr=False)  # megabytes: compared, never printed
    name: str
    origin: dict[str, Any] | None = None
    path: Path | None = None
    # What is read of the bytes, once: neither printed nor compared.
    _source: Source | None = field(default=None, repr=False, compare=False)
    _opened: Any = field(default=None, repr=False, compare=False)  # libcad's document of the bytes and its structure

    @classmethod
    def file(cls, path: Any) -> "Held":
        """The bytes of the document at ``path`` (an ``.xbf`` or a STEP)."""
        path = Path(path)
        if not path.is_file():
            raise ExportRefused(f"no document {path}")
        return cls(path.read_bytes(), path.stem, path=path)

    def source(self) -> Source:
        """The document read by the kernel, as a ``Source``, once: a file's as a file is read (``Source.read``, an
        ``.xbf`` of the format before converted in place), bytes held in memory as such (``build.held_source``)."""
        if self._source is None:
            if self.path is not None:
                self._source = Source.read(self.path)
            else:
                from cad._engine.build import held_source

                self._source = held_source(self.data, self.name, origin=self.origin)
        return self._source


def structure_of(tree: Any, path: Path | None) -> dict[str, Any]:
    """The structure of a build's tree (``document.tree_structure``), made once per tree and path."""
    from cad._engine import document

    held = _STRUCTURES.get(id(tree))
    if held is not None and held[0] is tree and held[1] == path:
        return held[2]
    found = document.tree_structure(tree, Path(path) if path is not None else None)
    _STRUCTURES.clear()  # one build's tree at a time
    _STRUCTURES[id(tree)] = (tree, path, found)
    return found


# --- what a translation writes ---------------------------------------------------------------


@dataclass
class Placed:
    """One placed part: the prototype's index in the structure, its world matrix (4x4,
    numpy, row-major), its names from the root down, its instance's own colour, and its
    instance's index in the structure."""

    prototype: int
    matrix: Any
    path: list[str]
    color: tuple | None
    instance: int = -1


@dataclass
class View:
    """A document as one translation writes it: as it is. ``tree`` is the structure's tree
    (its nodes' ``instance`` indices the structure's)."""

    source: Source
    name: str
    placements: list[Placed]
    tree: dict[str, Any]
    matrices: list[Any]  # every instance's world matrix, by instance index
    tolerance: float | None = None  # the export's own, in mm; None meshes at the engine's (``export/mesh.py``)
    angle: float | None = None  # the export's own, in degrees; None meshes at the engine's
    zero: str | None = None  # the mechanism state a robot description is taken at (``zero_of``); None as built
    unmeshed: dict[str, int] | None = None  # at the export's own mesh: faces left without triangles, by part

    @property
    def prototypes(self) -> list[dict[str, Any]]:
        return self.source.structure["prototypes"]

    def used(self) -> list[int]:
        """The prototypes the view places, each once, in the order first placed."""
        found: dict[int, None] = {}
        for placed in self.placements:
            found.setdefault(placed.prototype, None)
        return list(found)

    @classmethod
    def of(cls, source: Source) -> "View":
        import numpy as np

        structure = source.structure
        instances = structure["instances"]
        matrices = [np.array(instance["matrix"], dtype=float).reshape(4, 4).T for instance in instances]
        tree = structure["tree"]
        placements = []
        for index in _instances(tree):
            instance = instances[index]
            placements.append(Placed(instance["prototype"], matrices[index], instance["path"].split("/"),
                                     tuple(instance["color"]) if instance.get("color") else None, index))
        return cls(source, structure["name"], placements, tree, matrices)


def _instances(node: dict[str, Any]) -> list[int]:
    if "children" not in node:
        return [node["instance"]]
    return [index for child in node["children"] for index in _instances(child)]


# --- the one call ------------------------------------------------------------------------------


@contextlib.contextmanager
def _hearing(heard: list[str], summaries: list[dict[str, Any]]) -> Any:
    """What a writer says (``note``, ``described``) heard into ``heard`` and ``summaries`` meanwhile."""
    token, summarized = _NOTES.set(heard), _SUMMARY.set(summaries)
    try:
        yield
    finally:
        _NOTES.reset(token)
        _SUMMARY.reset(summarized)


@dataclass
class Prepared:
    """One destination of an export, checked against its document and drawn where its kind draws
    before it writes (``Kind.render``), nothing written yet (``prepare``); ``land`` writes it."""

    path: Path
    kind: str
    view: View | None  # None for a mesh file's, which the core converted (``drawn`` writes its bytes)
    tolerance: float | None
    angle: float | None
    drawn: Callable[[Path], None] | None
    heard: list[str]
    summaries: list[dict[str, Any]]
    said: list[str] = field(default_factory=list)  # lines told as they are (libcad's file: ``_by_libcad``)

    def land(self, told: Callable[[str], None] | None = None,
             summary: Callable[[dict[str, Any]], None] | None = None) -> int:
        """The file written (``translate``'s), and what was said of it handed on; its size."""
        path, kind, view = self.path, self.kind, self.view
        path.parent.mkdir(parents=True, exist_ok=True)
        spec = KINDS[kind]
        write = self.drawn or (lambda target: spec.write(view, target))
        with _hearing(self.heard, self.summaries):
            if not spec.atomic:
                write(path)
                size = path.stat().st_size
            else:
                _written, size = put(path, write)
        if summary is not None:
            for found in self.summaries:
                summary({**found, "notes": list(self.heard)})
        for text in self.heard:
            if told is not None:
                told(f"{path}: {text}")
            else:
                import warnings

                warnings.warn(f"{path}: {text}", ExportWarning, stacklevel=3)
        for line in self.said:
            if told is not None:
                told(line)
        if told is not None and view is not None:
            for name, faces in (view.unmeshed or {}).items():
                told(left_unmeshed(str(path), faces, name, view.tolerance, self.angle))
            if kind in LOOKS:  # a file of looks writes each part's scalar look, its texture maps left out
                from cad._engine.document import untextured_said

                for index in view.used():
                    prototype = view.prototypes[index]
                    if prototype.get("untextured"):
                        told(f"{path}: " + untextured_said(prototype.get("name") or prototype["key"],
                                                                prototype["untextured"], "written"))
        return size


def prepare(document: Any, kind: str | None, path: Any, tolerance: float | None = None,
            angle: float | None = None, zero: str | None = None) -> Prepared:
    """``translate``'s first half: ``path`` checked as a destination of ``document`` -- refused by name
    as ``translate`` refuses it -- and drawn where its kind draws before it writes, nothing written."""
    path = Path(path)
    kind = kind or kind_of(path)
    if kind not in KINDS:
        raise ExportRefused(f"no export {kind!r}; the kinds are {', '.join(KINDS)}")
    if path.suffix.lower() not in KINDS[kind].suffixes:
        raise ExportRefused(f"{path.resolve()}: a {kind} export ends in {' or '.join(KINDS[kind].suffixes)}")
    tolerance = tolerance_of(tolerance, [path])
    angle = angle_of(angle, [path])
    zero = zero_of(zero, [path])
    if not isinstance(document, (Source, Held)):
        why = refused(document, path)
        if why:
            raise ExportRefused(why)
    if kind in LIBCAD and tolerance is None and angle is None:
        written = _by_libcad(document, kind, path)
        if written is not None:
            return written
    source = document if isinstance(document, Source) else document.source() if isinstance(document, Held) \
        else Source.read(document)
    if kind in LIBCAD and tolerance is None and angle is None and not isinstance(document, Source):
        # A file of the format before, converted in place by its read where it can be (``document.upgraded``), is
        # libcad's to write now; one that could not be, and such bytes held in memory (no file to write over), stay
        # of that format and are the kernel's writers' (``_libcad_document``).
        written = _by_libcad(source, kind, path)
        if written is not None:
            return written
    why = refused(source.path, path) if source.mesh and source.path is not None else None
    if why:
        raise ExportRefused(why)
    # A file read: an .xbf to another .xbf is a copy of its document (``cad export a.xbf b.xbf``), never over its
    # own file.
    if (tolerance is not None or angle is not None) and source.mesh:
        raise ExportRefused(f"{source.path or source.name} is a mesh: its triangles are the file's, and no tolerance or angle "
                            "meshes it again")
    if source.mesh and source.meshes is None and source.path is not None:
        return Prepared(path, kind, None, None, None, _converted(source.path, kind), [], [])
    view = source.view()
    view.tolerance, view.angle = tolerance, angle
    view.zero = zero
    heard: list[str] = []
    summaries: list[dict[str, Any]] = []
    with _hearing(heard, summaries):
        drawn = KINDS[kind].rendered(view)
    return Prepared(path, kind, view, tolerance, angle, drawn, heard, summaries)


# What libcad writes of a document it reads (``cad._libcad.Document.export``), by the export's kind: its own name for
# each. Every export of these kinds at the engine's mesh is libcad's (``_by_libcad``).
LIBCAD = {"step": "step", "stl": "stl", "threemf": "3mf", "glb": "glb"}


def _by_libcad(document: Any, kind: str, path: Path) -> Prepared | None:
    """``document`` written as ``kind`` at the engine's mesh by libcad (``cad._libcad.Document.export``), as ``cad
    export`` writes a file (``api._by_occt``), so a declared file, a shape's export and a file's are the same bytes:
    its bytes made now, a refusal said before anything is written. Its parts are meshed as the kernel's writers mesh
    them (``mesh.meshes``: this process's mesh cache, libcad's meshes on threads) and given to the document; what
    the kernel's export says of the file (faces left without triangles, texture maps left out) is said of it. None
    where libcad does not write it: a mesh file's source, bytes of a format libcad reads otherwise than the kernel
    (``_libcad_document``), a library that does not load -- the kernel's writers'."""
    import cad._libcad

    found = _libcad_document(document)
    if found is None:
        return None
    opened, structure = found
    if kind != "step":
        _give_meshes(opened, structure)
    try:
        made = opened.export(LIBCAD[kind])
    except cad._libcad.Unavailable:
        return None
    except cad._libcad.Refused as error:  # a motion that does not settle, in libcad's words
        raise ExportRefused(str(error)) from None
    said: list[str] = []
    if kind != "step":
        told_meshed(opened, structure, path, kind in LOOKS, said.append)
    return Prepared(path, kind, None, None, None, lambda target: Path(target).write_bytes(made), [], [], said)


def _libcad_document(document: Any) -> tuple[Any, dict[str, Any]] | None:
    """libcad's read of ``document`` (a ``Held``, a ``Source``, or the path of an ``.xbf`` or a STEP) and its structure,
    a held document's read once; None for a document of no such bytes, or of an ``.xbf`` of the format before
    (``previous.EARLIER``), which libcad reads as it is and the kernel as its upgrade (``document.upgraded``), or where
    libcad does not read it here."""
    import json

    import cad._libcad

    if isinstance(document, Held) and document._opened is not None:
        return document._opened
    if cad._libcad.unavailable() is not None:
        return None
    if isinstance(document, Held):
        from cad._engine.build import held_stem

        data, stem = document.data, document.path.stem if document.path is not None else held_stem(document.name)
        form = "step" if document.path is not None and document.path.suffix.lower() != ".xbf" else "xbf"
    elif isinstance(document, Source) and document.data is not None:
        data, form, stem = document.data, "xbf", document.loaded.path.stem if document.loaded else document.name
    else:
        path = document.path if isinstance(document, Source) else Path(document)
        if (isinstance(document, Source) and document.mesh) or path is None or path.suffix.lower() not in SOURCES:
            return None
        try:
            data = path.read_bytes()
        except OSError:
            return None
        form, stem = "xbf" if path.suffix.lower() == ".xbf" else "step", path.stem
    if form == "xbf":
        from cad._engine import previous
        from cad._engine.document import written_format

        if written_format(previous._head(data[:previous._HEAD_BYTES])[0]) not in (None, previous.FORMAT):
            return None
    try:
        opened = cad._libcad.open(data, format=form, stem=stem)
        found = opened, json.loads(opened.structure())
    except cad._libcad.Refused:  # bytes libcad refuses: the kernel reads them, and says what of them
        return None
    if isinstance(document, Held):
        document._opened = found
    return found


def _give_meshes(opened: Any, structure: dict[str, Any]) -> None:
    """Each part of libcad's document given its mesh at the engine's tolerance as the kernel's writers mesh it
    (``mesh.meshes``): from this process's mesh cache, else meshed by libcad on threads and kept there."""
    import json

    from cad._engine.render.stills import mesh_parts
    from cad._engine.serve import MESHES

    prototypes = structure.get("prototypes") or []
    keys = {prototype["index"]: prototype["key"] for prototype in prototypes}
    held: dict[str, tuple[bytes, dict[str, str]]] = {}
    lacking: dict[str, int] = {}
    for index, key in keys.items():
        data = MESHES.get(key)
        if data is not None:
            held[key] = (data, {str(ordinal): said for ordinal, said in (MESHES.unmeshed(key) or {}).items()})
        else:
            lacking.setdefault(key, index)
    meshed = mesh_parts(None, {key: opened.shape_bytes(index) for key, index in lacking.items()})
    for key, (data, unmeshed) in meshed.items():
        MESHES.put(key, data, {int(ordinal): said for ordinal, said in unmeshed.items()})
        held[key] = (data, unmeshed)
    for index, key in keys.items():
        data, unmeshed = held[key]
        opened.give_mesh(index, data, json.dumps(unmeshed))


def told_meshed(document: Any, structure: dict[str, Any], target: Path, looks: bool,
                told: Callable[[str], None]) -> None:
    """What the kernel's export says of a meshed file libcad wrote (``Prepared.land``): each part's faces left without
    triangles, and, of a file of looks, each part whose texture maps are left out."""
    import json

    for prototype in structure.get("prototypes") or []:
        faces = len(json.loads(document.unmeshed(prototype["index"])) or {})
        if faces:
            told(left_unmeshed(str(target), faces, prototype.get("name"), None, None))
    if looks:
        from cad._engine.document import untextured_said

        for prototype in structure.get("prototypes") or []:
            if prototype.get("untextured"):
                told(f"{target}: " + untextured_said(prototype.get("name") or prototype["key"],
                                                          prototype["untextured"], "written"))


def _converted(source: Path, kind: str) -> Callable[[Path], None]:
    """A mesh file written as ``kind`` by libcad's core (``cad._libcad.convert``: its parts, names, placements, units,
    colours and display materials, no kernel), its bytes made now, so a file the core refuses is refused before any
    file of the export is written; what writes them at a path."""
    import cad._libcad

    try:
        data = source.read_bytes()
    except OSError as error:
        raise ExportRefused(f"{source.name} does not read: {error.strerror or error}") from None
    to = {"threemf": "3mf"}.get(kind, kind)
    try:
        made = cad._libcad.convert(data, {".3mf": "3mf"}.get(source.suffix.lower(), source.suffix.lower()[1:]), to,
                                name=source.name)
    except cad._libcad.Refused as error:  # the file's own refusal, or an install with no native core to convert with
        raise ExportRefused(str(error)) from None
    return lambda target: Path(target).write_bytes(made)


def translate(document: Any, kind: str | None, path: Any, tolerance: float | None = None,
              told: Callable[[str], None] | None = None, angle: float | None = None, zero: str | None = None,
              summary: Callable[[dict[str, Any]], None] | None = None) -> int:
    """Write ``document`` (a ``Source``, or the path of an ``.xbf``/``.step`` or a mesh file) to ``path``
    as ``kind`` (from the suffix when None), a GLB, an STL or a 3MF meshed to within ``tolerance`` (mm)
    and ``angle`` (degrees) when either is given (``told`` hears each part it left faces of without
    triangles), a robot description taken at the mechanism state ``zero`` when one is given (``summary``
    hears what it holds, with the notes it was written with: ``described``); returns the file's size. The
    translation lands only where the file does not hold its bytes already (``put``): a file written
    again the same is left as it is. Every declared file is written this way too, after the build or
    the take-up that made its document (``build``). ``prepare`` then ``Prepared.land``."""
    return prepare(document, kind, path, tolerance, angle, zero).land(told, summary)
