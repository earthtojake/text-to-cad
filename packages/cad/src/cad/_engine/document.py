"""The document: a model's result as an XCAF document, the file it is saved as, and
the document read back.

A result becomes **prototypes** and **instances**. A prototype is a part -- one
``TShape`` in one orientation, with the face colours a model painted on it -- or an
assembly: its components, each a prototype placed at a location under a name, with
a colour where its instance's differs from its prototype's. Two nodes of the result
that hold the same geometry are one prototype placed twice -- the same TShape, as every
placement of a shape shares it, or once named the same geometry key named alike
(``merge``) -- so a part used ten times is one prototype with ten components above it. The result's tree (build123d's
compound children) gives names and colours; its geometry and placements are read
from the TopoDS compounds themselves, child by child, so a placed copy of an
assembly is placed as the kernel holds it. A part with a face that has no surface -- a
mesh's triangles alone, as build123d's ``import_stl`` makes -- is refused by its
occurrence's path before anything is made of it (``mesh_faces``): a document holds B-rep,
and the kernel's face modifier (``direct``) crashes the process on such a face.

The XCAF document: units millimetres; a name on every prototype and component; a
colour per part and per painted face; a material per part and per face given one
(``materials``), as an ``XCAFDoc_Material`` (name, description, density) and an
``XCAFDoc_VisMaterial`` (PBR: base colour, metallic, roughness, emissive, alpha), its
base colour the part's colour too so a reader of colours alone agrees; on each part's face and edge sub-shape labels
the element names the memo's history gave them (``kernel.trace``), so a face's name
survives into the file and into a STEP; and on each part the key of its geometry
(``KEY_GUID``), which a reader caches the part's tessellation by only once the part it
read makes that key again (``Loaded``); and on a part that declares them, its
named frames, its body, its joints' drive limits, the masses it is
declared part of, its point masses, the nodes declared free above it and
the link names declared above it (``declarations``:
``DECLARATIONS_GUID``), what a robot description is made of beside the material; and on a part a
build named, what made its elements (``PROVENANCE_GUID``: ``provenance.record``), which ``made_by``
reads back from the file. libcad makes and saves it, as BinXCAF (``.xbf``), of what this
module says of the tree (``describe``, ``saved_bytes``): written atomically, and only when its
bytes changed. Its parts are the canonical forms libcad keeps of them, keyed by it
(``part_key``), so a cold build and a warm one of the same sources write the same bytes.

An assembly whose parts carry build123d joints carries its mechanism too: links,
pairs, the ground, the as-built configuration and the named ones, as a subtree of
standard attributes beside the XCAF tools (``mechanism``).

libcad keeps a model's document between builds and patches it to the next description of
the model rather than making every prototype again (packages/libcad/README.md,
``cad_xbf_parts``): the patched document saves to the bytes of the one made whole.

Read back (``Loaded``), a document is its prototypes, its instances with their world
placements, what each prototype's elements are named, and its mechanism; a STEP the
engine did not write reads the same way, with the XCAF reader. A document of the format before
(``previous.EARLIER``) is read as libcad saves the document it describes (``upgraded``), and its file is rewritten
so on its first read, where it can be written (``opened``); where it cannot, it is upgraded in memory on each read.
"""

from __future__ import annotations

import functools
import json
import math
import hashlib
import os
import re
import sys
import threading
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

from cad._engine.atomic_replace import put
from cad._engine.said import plain
from nanocct.NCollection import (
    NCollection_IndexedMap,
    NCollection_Sequence,
)
from nanocct.TopTools import TopTools_ShapeMapHasher
from nanocct.TopoDS import TopoDS_Shape

__all__ = ["Assembly", "Component", "Loaded", "Part", "Tree", "collect", "describe", "load", "merge", "mesh_faces",
           "part_key", "read_step_shape", "read_xbf_shape", "save", "saved_bytes"]

# The GUID of the attribute that holds a part's geometry key on its label.
KEY_GUID = "c8f2d4a6-1b3e-4f5a-9c7d-2e8b6a4f0d13"
# A document upgraded from the format before (``upgraded``), on its main label: the format it was written in
# (``from``), the one it was made (``to``), the writer record that wrote it (``writer``, by its grammar alone; null
# where that is unreadable) and the one that upgraded it (``by``), and an earlier conversion's record (``previous``).
MIGRATION_GUID = "7406c53e-8344-4cf2-8b65-6f8708871215"
# What wrote a document, on its main label: the engine's xbf format and cadgen's release.
WRITER_GUID = "c49e4620-5730-422f-808f-c1e84d7bd163"
WRITER = "cadgen.engine {format} (cadgen {release})"
# The model's build closure, on its main label beside the writer (``previous``): its engine,
# libraries, source, modules and inputs as pointers and digests, and the key over them.
CLOSURE_GUID = "2f6c9d1e-8a43-4b7e-b5d0-7e1a3c9f4b62"
# The build's animations, a build record on its main label after the closure (``animations.record``):
# the compiled tracks a GLB of the document bakes; every other reader ignores them.
ANIMATIONS_GUID = "196117b9-7763-467d-8c37-7f838602e8a5"
# What a part declares for a robot description (``declarations``), on its label: its named frames and
# the rest (``DECLARED``), as ``declarations_key`` writes them; none on a part that declares nothing.
DECLARATIONS_GUID = "8d3b6f2a-4c71-4e9b-a5d8-1f0c7e2b9a64"
# The parameters the model's script declares, on its main label after the animations (``parameters.record``):
# what each is and holds (name, value, kind, min, max, step, unit), never where the code keeps it; none on
# a document whose script declares none, so such a document's bytes are what they were before the record.
PARAMETERS_GUID = "5b0e7c93-2f4d-4a68-9d31-c6a8e04f7b25"
# What made a model's part's elements (``provenance.record``), on the part's label after its declarations: the
# features its names hold, each its operation, function and file, and its names' fold table; none on a part no
# feature named, or one a build did not make (a file read, a preview), so such a part's bytes are what they were.
PROVENANCE_GUID = "0e4b9a7c-6d21-4f83-b5c0-93a1d8e2f647"
_XCAF_LOCK = threading.RLock()
# Per path, the tree last saved there (``write_bytes``, ``saved``).
_SAVED: dict[Path, "Tree"] = {}
# Per path, the file this process last left there holding a document's bytes (``write_bytes``, ``landed``): its
# inode, size and modification time (``_file_state``).
_LANDED: dict[Path, tuple[int, int, int]] = {}


@dataclass
class Part:
    """A part prototype: its geometry at the identity (orientation kept), its name, the
    colour of its first instance, the face colours painted on it by ordinal, its
    material and its faces' by ordinal, and, once named, its element names
    (``faces``/``edges`` lists by ordinal). A part's colour is its base colour: its own
    colour, which always wins, else its own material's colour, else the material it
    inherits' colour, else the colour it inherits; a part with a material and no colour at all is drawn
    in ``DEFAULT_COLOR``. A face given a material is coloured as the material, or as
    the part where the material has no colour."""

    shape: Any
    name: str
    color: tuple | None
    face_colors: dict[int, tuple]
    key: str = ""
    names: dict[str, Any] | None = None
    origin: Any = None  # the result's object it was first seen as
    material: Any = None
    face_materials: dict[int, Any] = field(default_factory=dict)
    # What it declares for a robot description (``declarations``): its named frames, each 16 floats,
    # column-major, millimetres, in its own frame.
    frames: dict[str, tuple[float, ...]] = field(default_factory=dict)
    # And the rest of it, as JSON holds it (``DECLARED``): its body, its joints' drives, its masses.
    declared: dict[str, Any] = field(default_factory=dict)
    # What made its elements, as its label holds it (``provenance.record``), or None.
    provenance: str | None = None


# The base colour of a part with a material and no colour: the exports' default grey.
DEFAULT_COLOR = (0.8, 0.8, 0.8, 1.0)


@dataclass
class Component:
    prototype: "Part | Assembly"
    location: Any
    name: str
    color: tuple | None


@dataclass
class Assembly:
    name: str
    components: list[Component] = field(default_factory=list)


@dataclass
class Tree:
    """A result as prototypes: ``order`` lists every prototype once, each after the ones
    it places; ``root`` is what the document's one free shape is; ``mechanism`` what its
    joints make of it (``mechanism.harvest``), or None."""

    root: "Part | Assembly"
    order: list
    parts: list[Part]
    signature: tuple
    mechanism: Any = None
    # Its animations (``animations.harvest``), by name, or None: baked into its GLB, and kept on the
    # document's main label as a build record (``ANIMATIONS_GUID``).
    animations: Any = None
    # The model's build closure (``previous.manifest``, as text), written on the main label;
    # None for none.
    closure: str | None = None
    # The parameters its script declares (``parameters.record``, as text), written on the main label;
    # None for none.
    parameters: str | None = None
    # What ``collect`` made of the result's joints, sequences and animations (``Harvest``), and
    # whether it was handed back rather than made (``collect``'s ``harvested``).
    harvest: "Harvest | None" = None
    reused: bool = False


@dataclass(frozen=True)
class Harvest:
    """A result's harvest: its mechanism (``mechanism.harvest``: the pairs, the states and the
    configuration sequences, a function's sampled), its animations (``animations.harvest``) and
    what of the tree's signature they are. Plain values, read and never changed by what writes
    the document or bakes the GLB, so one harvest serves every build of the same result."""

    mechanism: Any
    animations: Any
    signature: tuple


def _identity() -> Any:
    from nanocct.TopLoc import TopLoc_Location

    return TopLoc_Location()


def _location_key(location: Any) -> tuple:
    if location.IsIdentity():
        return ()
    value = location.Transformation().Value
    return tuple(round(value(row, column), 12) for row in (1, 2, 3) for column in (1, 2, 3, 4))


def _rgba(color: Any) -> tuple | None:
    """A shape's colour as the document holds it, linear RGBA: build123d keeps ``shape.color``
    as a ``Color``, whose channels are sRGB, and ``colors.linear`` reads it linear, as it reads a
    hex string ``paint`` is given (the engine README's **Materials**)."""
    if color is None:
        return None
    from cad._engine.colors import linear

    return tuple(linear(color, "a shape's color"))


def _material(value: Any) -> Any:
    """The native build123d material, or no material."""
    from bd_materials import FinishedMaterial

    if value is None or isinstance(value, FinishedMaterial):
        return value
    raise TypeError(f"a shape's material must be a bd_materials.FinishedMaterial, got {type(value).__name__}")


def material_color(material: Any) -> tuple:
    """The native PBR base colour as the document's linear RGBA, its alpha the look's PBR ``opacity`` (1
    where it has none). A transmissive look's too: its alpha is what a GLB writes (``export/glb.py``'s
    ``_alpha``), and what draws no transmission previews it (``formats/gltf.py``'s ``drawn_alpha``)."""
    from cad._engine.colors import srgb_to_linear

    values = material.pbr.values
    return (*[round(srgb_to_linear(c), 6) for c in (values.color or (0.8, 0.8, 0.8))],
            values.opacity if values.opacity is not None else 1.0)


def _children(topods: Any) -> list[Any]:
    from nanocct.TopoDS import TopoDS_Iterator

    found = []
    iterator = TopoDS_Iterator(topods, False, False)
    while iterator.More():
        found.append(iterator.Value())
        iterator.Next()
    return found


# Per part's TShape, the ordinals of its faces with no surface (``mesh_faces``): each part walked
# once, as the parts a build keeps (``build._PARTS``) are named once.
_MESH_FACES: "OrderedDict[Any, tuple[int, ...]]" = OrderedDict()
_MESH_FACES_HELD = 1 << 16

# A document's assembly as the engine reads it: a sub-assembly shared by several components is
# walked once for each of them, so a few kilobytes can name an exponential tree, and a component
# that refers to its own assembly names an endless one. A read refuses either.
MAX_OCCURRENCES = 250_000
MAX_ASSEMBLY_DEPTH = 64


def mesh_faces(shape: Any) -> tuple[int, ...]:
    """The ordinals (``TopExp.MapShapes``) of ``shape``'s faces that have no surface: a mesh's
    triangles alone, what build123d's ``import_stl`` makes. No document holds one, and the
    kernel's face modifier (``direct``) crashes the process on one."""
    key = shape.TShape()
    found = _MESH_FACES.get(key)
    if found is not None:
        _MESH_FACES.move_to_end(key)
        return found
    from nanocct.BRep import BRep_Tool
    from nanocct.TopAbs import TopAbs_FACE
    from nanocct.TopExp import TopExp
    import nanocct.TopoDS as TopoDS
    from nanocct.NCollection import NCollection_IndexedMap
    from nanocct.TopTools import TopTools_ShapeMapHasher
    from nanocct.TopoDS import TopoDS_Shape

    faces = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
    TopExp.MapShapes_s(shape, TopAbs_FACE, faces)
    found = _MESH_FACES[key] = tuple(ordinal for ordinal in range(1, faces.Extent() + 1)
                                     if not BRep_Tool.IsGeometric_s(TopoDS.Face(faces.FindKey(ordinal))))
    while len(_MESH_FACES) > _MESH_FACES_HELD:
        _MESH_FACES.popitem(last=False)
    return found


def _mesh_refused(path: str, ordinals: tuple[int, ...]) -> str:
    """Why a part holding mesh faces is refused, by its occurrence's path, and what to do."""
    shown = ", ".join(str(ordinal) for ordinal in ordinals[:6]) + (
        f" and {len(ordinals) - 6} more" if len(ordinals) > 6 else "")
    faces = f"face {shown} is a triangulation" if len(ordinals) == 1 else f"faces {shown} are triangulations"
    return (f"{path} is a mesh, not B-rep: {faces} with no surface (as build123d's import_stl makes), and a "
            "document holds B-rep alone. Read the mesh as data with stl.read(path) -- its vertices, triangles "
            "and bounding_box() -- and build B-rep from those")


def collect(result: Any, name: str, harvested: Callable[[tuple], "Harvest | None"] | None = None) -> Tree:
    """The prototypes and instances of a model's result (see the module docstring). A part
    holding a face with no surface -- a mesh's triangles -- is refused by its occurrence's path
    (``mesh_faces``), before anything is made of it. ``harvested``, given the tree's signature
    (its structure: every prototype's TShape, label, colour and placement), answers the harvest
    made of this very result before, or None, and the joints, sequences and animations are
    harvested again (``build``: kept beside the model body's run)."""
    from nanocct.TopAbs import TopAbs_COMPOUND

    from cad._engine.kernel.memo import FACE_COLORS, FACE_MATERIALS

    prototypes: dict[tuple, Part | Assembly] = {}
    signatures: dict[int, tuple] = {}
    order: list = []
    parts: list[Part] = []

    def visit(obj: Any, topods: Any, inherited: tuple | None, inherited_material: Any,
              path: str, inherited_masses: tuple[tuple[int, float], ...] = (),
              inherited_nodes: tuple[tuple[int, str, Any], ...] = (),
              inherited_drives: dict[str, tuple[int, Any]] | None = None) -> tuple[Part | Assembly, tuple, tuple | None]:
        state = obj.__dict__ if obj is not None else {}
        own_color = _rgba(state.get("_color"))
        color = own_color or inherited
        own_material = _material(state.get("_material"))
        material = own_material or inherited_material
        # Each mass declared at or above the node, as (how many levels above it, grams): the outermost first.
        own_mass = state.get(declarations.MASS)
        masses = inherited_masses + (((0, _grams(own_mass, path)),) if own_mass is not None else ())
        # And each ``free`` and ``link`` declared at or above it, as (levels above it, key, value), the outermost first.
        nodes = inherited_nodes + _nodes(state, path)
        # And each joint's drive limits declared at or above it, by the joint's label: (levels above it, bounds), the
        # nearest declaration of a label the one kept (``declarations.limits`` keeps them on the node holding the joint).
        drives = {**(inherited_drives or {}), **{label: (0, bounds) for label, bounds in
                                                 (state.get(declarations.DRIVES) or {}).items()}}
        children = state.get("_NodeMixin__children") or ()
        label = state.get("label") or ""
        held = _children(topods) if children and int(topods.ShapeType()) == int(TopAbs_COMPOUND) else []
        if children and len(held) == len(children):
            components = []
            parts_signature = []
            own = path.rpartition("/")[2]
            for at, (child, child_topods) in enumerate(zip(children, held), 1):
                child_label = child.__dict__.get("label") or ""
                prototype, signature, child_color = visit(child, child_topods.Located(_identity()), color, material,
                                                          path + "/" + (child_label or f"{own}.{at}"),
                                                          tuple((up + 1, grams) for up, grams in masses),
                                                          tuple((up + 1, key, value) for up, key, value in nodes),
                                                          {label: (up + 1, bounds) for label, (up, bounds) in drives.items()})
                components.append((prototype, child_topods.Location(), child_label, child_color))
                parts_signature.append((signature, _location_key(child_topods.Location()), child_label, child_color))
            # An assembly is its components: the compound holding them is no content of its
            # own, so one made again around the same parts is the same assembly.
            signature = ("assembly", int(topods.Orientation()), label, tuple(parts_signature))
            found = prototypes.get(signature)
            if found is None:
                found = Assembly(label or f"assembly{len(order) + 1}")
                for prototype, location, child_label, child_color in components:
                    found.components.append(Component(prototype, location, child_label or prototype.name, child_color))
                prototypes[signature] = found
                order.append(found)
            return found, signature, color
        # build123d sets colour when material is assigned; a subsequent explicit
        # colour wins. An inherited material supplies colour only where none is owned.
        if color is None and material is not None:
            color = material_color(material)
        face_materials = {int(ordinal): given for ordinal, given in (state.get(FACE_MATERIALS) or {}).items()}
        face_colors = {int(ordinal): tuple(rgba) for ordinal, rgba in (state.get(FACE_COLORS) or {}).items()
                       if int(ordinal) not in face_materials}
        for ordinal, given in face_materials.items():
            face_color = material_color(given)
            face_colors[ordinal] = face_color
        painted = tuple(sorted(face_colors.items()))
        frames = _frames(state.get(declarations.FRAMES), path)
        declared = _declared(state, path, masses, nodes, drives)
        signature = ("part", topods.TShape(), int(topods.Orientation()), painted, material_key(material),
                     tuple((o, material_key(m)) for o, m in sorted(face_materials.items())),
                     declarations_key(frames, declared))
        found = prototypes.get(signature)
        if found is None:
            meshes = mesh_faces(topods)
            if meshes:
                raise ValueError(_mesh_refused(path, meshes))
            found = Part(topods, label or f"part{len(parts) + 1}", color, dict(painted), origin=obj,
                         material=material, face_materials=face_materials, frames=frames, declared=declared)
            prototypes[signature] = found
            order.append(found)
            parts.append(found)
        return found, signature, color

    from cad._engine import declarations, mechanism

    wrapped = result.wrapped
    root_name = result.__dict__.get("label") or name
    root, signature, color = visit(result, wrapped.Located(_identity()), None, None, root_name)
    location = wrapped.Location()
    held = not location.IsIdentity()
    if not held:
        root.name = root_name
    else:
        holder = Assembly(root_name, [Component(root, location, root.name, color)])
        order.append(holder)
        root = holder
    tree = Tree(root, order, parts, (signature, _location_key(location), root_name))
    found = harvested(tree.signature) if harvested is not None else None
    if found is None:
        # The result's joints, harvested: the result is the holder's one component where it has one.
        kinematics = mechanism.harvest(result, tree, (0,) if held else ())
        # And its animations, a GLB's: a change of one rewrites the GLB and the document's record, never its tree.
        from cad._engine.animations import harvest

        animated = harvest(result, tree, (0,) if held else (), kinematics)
        found = Harvest(kinematics, animated, (kinematics.signature() if kinematics else None,
                                               tuple(sorted(animated.items())) if animated else None))
    else:
        tree.reused = True
    tree.harvest, tree.mechanism, tree.animations = found, found.mechanism, found.animations
    tree.signature = (*tree.signature, *found.signature)
    return tree


def merge(tree: Tree) -> None:
    """Parts of one geometry made apart -- a helper building the same screw for each place
    it goes, each call its own kernel construction and so its own TShape -- made one
    prototype, placed wherever either was: parts of one geometry key (``part_key``), whose elements are named alike and which
    hold the same colour, paints and materials. Parts named, coloured, painted or given
    materials apart stay apart. Once the parts are named and keyed (``build``); the first
    in the tree's order stands for the others, its name the prototype's, each placement's
    own name and colour on its component."""
    first: dict[tuple, Part] = {}
    replaced: dict[int, Part] = {}
    for part in tree.parts:
        names = part.names or {}
        signature = (part.key, *(tuple(names.get(kind) or ()) for kind in ("faces", "edges", "vertices")),
                     part.color, tuple(sorted(part.face_colors.items())), material_key(part.material),
                     tuple((o, material_key(m)) for o, m in sorted(part.face_materials.items())),
                     declarations_key(part.frames, part.declared))
        found = first.setdefault(signature, part)
        if found is not part:
            replaced[id(part)] = found
    if not replaced:
        return
    for prototype in tree.order:
        if isinstance(prototype, Assembly):
            for component in prototype.components:
                component.prototype = replaced.get(id(component.prototype), component.prototype)
    tree.order = [prototype for prototype in tree.order if id(prototype) not in replaced]
    tree.parts = [part for part in tree.parts if id(part) not in replaced]


# --- geometry keys ----------------------------------------------------------------------


def direct(shape: Any) -> Any:
    """``shape`` as the document holds it: every face on a direct (right-handed)
    surface. A STEP writer makes faces direct before it writes them, and a face it
    remakes loses its sub-shape label's name; made direct here, the writer remakes
    none and every face keeps its name. Face and edge ordinals are unchanged: the
    kernel's modifier rebuilds the shape in the order it walks it. The modifier
    clears the ``Checked`` flag of the faces it visits; the model's shape keeps its
    own (``mesh._settled``)."""
    from nanocct.ShapeCustom import ShapeCustom

    from cad._engine.mesh import _settled

    with _settled(shape):
        found = ShapeCustom.DirectFaces_s(shape)
    return shape if found is None or found.IsNull() else found




def _libcad() -> Any:
    """libcad (``cad._libcad``), which keys every part a build names and saves its ``.xbf``: refused, where this install
    has no native library, in the words a read is refused in (``serve.no_native_reader``), of the install and never of
    the model."""
    import cad._libcad

    if cad._libcad.unavailable() is not None:
        from cad._engine.serve import NoNativeReader, no_native_reader

        raise NoNativeReader(no_native_reader())
    return cad._libcad


# The canonical key of each shape keyed in this process (``part_key``), by its topology and orientation, the most recent
# last: a shape a build or an export names again is neither written nor given again.
_PART_KEYS: OrderedDict = OrderedDict()
_PART_KEYS_HELD = 1 << 12
# Where a process notes them (``note_fresh``: a script's worker), the bytes each part given to libcad since the last
# ``fresh()`` was written in, by its key: the parts new to the process since then, which its worker hands on once the
# run is answered (``giving``). None: not noted.
_FRESH: dict[str, bytes] | None = None


def part_key(shape: Any) -> str:
    """A part's geometry key, libcad's (packages/libcad/README.md, "Two rules for a part's key": the canonical rule):
    the shape at the identity written and given to libcad, which reads it, keeps the part for the document saved of it
    (``saved_bytes``) and answers the digest of its canonical form. Kept by the shape's topology and orientation, so a
    shape is written and given once; nothing here computes a key."""
    found = _PART_KEYS.get(key := (shape.TShape(), shape.Orientation()))
    if found is not None:
        _PART_KEYS.move_to_end(key)
        return found[1]
    from cad._engine.mesh import _write

    written = _write(shape)
    made = _libcad().part_give(written, canonical=True)
    _PART_KEYS[key] = (shape, made)
    if _FRESH is not None:
        _FRESH.setdefault(made, written)
    while len(_PART_KEYS) > _PART_KEYS_HELD:
        _PART_KEYS.popitem(last=False)
    return made


def note_fresh() -> None:
    """The parts given to libcad here noted from now on, with the bytes each was written in (``fresh``)."""
    global _FRESH
    if _FRESH is None:
        _FRESH = {}


def fresh() -> dict[str, bytes]:
    """The parts given to libcad here since the last call, where they are noted (``note_fresh``): the bytes each was
    written in, by its key, the caller's from now on. Empty where none are noted."""
    global _FRESH
    if _FRESH is None:
        return {}
    found, _FRESH = _FRESH, {}
    return found


def keep_parts(keys: Iterable[str]) -> None:
    """libcad keeps the parts of ``keys`` and lets go of every other it was given (``part_key``), the keys this process
    names still kept (``_PART_KEYS``): a part given again is a shape written again."""
    import cad._libcad

    if cad._libcad.unavailable() is None:
        cad._libcad.parts_keep(sorted({*keys, *(made for _shape, made in _PART_KEYS.values())}), canonical=True)


def let_go() -> None:
    """Every part libcad was given here let go of, and every model's document it kept with them (``keep_parts`` of
    none): this process then holds what a fresh one does."""
    _PART_KEYS.clear()
    keep_parts(())


def given(tree: Tree, stem: str) -> dict[str, Any]:
    """A tree's description (``describe``), every part it names given to libcad where libcad does not keep it."""
    lib = _libcad()
    description, givers = describe(tree, stem)
    for key in lib.parts_lacking([entry["part"] for entry in description["order"] if "part" in entry], canonical=True):
        if lib.part_give(givers[key](), canonical=True) != key:
            raise RuntimeError("a part given again is keyed otherwise than it was")
    return description


def saved_bytes(tree: Tree, stem: str, remade: list[int] | None = None,
                described: list[tuple[bytes, list[str]]] | None = None) -> bytes:
    """The ``.xbf`` of a tree whose parts are named, as libcad saves it of the tree's description and its parts
    (``given``, ``cad._libcad.xbf_parts``). libcad keeps the document a description of ``stem`` made, and patches it to
    the next description of it; ``remade``, where given, is told how many prototypes' labels the save made (every one
    where it made it whole); ``described``, where given, the description's JSON as libcad took it (what a document's
    reader opens the same document of, ``cad._libcad.open_parts``) and the keys of the parts it names, once each."""
    description = given(tree, stem)
    text = json.dumps(description, separators=(",", ":"), allow_nan=False).encode("utf-8")
    if described is not None:
        described.append((text, list(dict.fromkeys(entry["part"] for entry in description["order"] if "part" in entry))))
    return _libcad().xbf_parts(text, remade)


def part_bytes(shape: Any, writer: str | None) -> bytes:
    """The bytes a part is keyed and meshed from, by the rule ``writer`` (a writer record) says, as libcad answers
    them: under this engine's (``previous.FORMAT``: a build's own part, ``_writer()``, or one of a document it wrote),
    libcad's canonical form of the bytes its shape is written in, which is the same whatever read it before; of
    another program's document, those bytes themselves, as read (``mesh.shape_bytes``)."""
    from cad._engine.mesh import shape_bytes
    from cad._engine.previous import FORMAT

    data = shape_bytes(shape)
    return _libcad().canonical(data) if written_format(writer) == FORMAT else data


def _read_key(shape: Any, writer: str | None) -> str:
    """The key of a part a document read, by the rule its writer record says, as libcad keys it: the digest of the
    bytes it is keyed by (``part_bytes``)."""
    return hashlib.blake2b(part_bytes(shape, writer), digest_size=16).hexdigest()


def _checked_keys(prototypes: list, claims: dict[int, str]) -> None:
    """Each prototype keyed by what its file names (``claims``, by index) only where the
    file's word holds: a key every part naming it makes again from its own geometry
    (``_read_key``) is kept, and is shared with every document of that geometry. Where
    one part naming a key does not make it, the parts naming it are keyed together by one
    key made of the claim and their own geometry's keys (sorted): a file never lends its
    part the key of a good document's. A part's look kept apart from another of its
    geometry is a copy of its topology that libcad made, whose canonical bytes are the
    first's: the two make the key they claim and share one mesh and one set of facts. A
    crafted claim over other geometries is keyed by the key made of both: within its
    document the parts naming it are one part, drawn and measured as one of them. Across documents a reader keeps such a key's mesh and facts by the key and
    the digest of the bytes it holds for it (``serve._kept_by``; its open parts by
    their bytes), so two files with one such key are each answered of their own geometry.
    A part the file names no key for keeps its own geometry's."""
    named: dict[str, list] = {}
    for prototype in prototypes:
        claim = claims.get(prototype.index)
        if claim:
            named.setdefault(claim, []).append(prototype)
    for claim, group in named.items():
        if any(prototype.key != claim for prototype in group):
            made = "\0".join(["named", claim, *sorted(prototype.key for prototype in group)])
            claim = hashlib.blake2b(made.encode(), digest_size=16).hexdigest()
        for prototype in group:
            prototype.key = claim


# --- the XCAF document --------------------------------------------------------------------


def _application() -> Any:
    from nanocct.BinXCAFDrivers import BinXCAFDrivers
    from nanocct.XCAFApp import XCAFApp_Application

    app = XCAFApp_Application.GetApplication_s()
    if not getattr(_application, "defined", False):
        BinXCAFDrivers.DefineFormat_s(app)
        _application.defined = True  # type: ignore[attr-defined]
    return app


def _new_document() -> Any:
    from nanocct.TCollection import TCollection_ExtendedString
    from nanocct.TDocStd import TDocStd_Document

    # The document is made here and never handed to the application: OCP cannot hand back
    # the document ``NewDocument`` makes (it assigns a handle the binding copied), so that
    # call made a second, empty document the application kept open for the process's life,
    # one per document made. Saving and retrieval need only the format's drivers.
    _application()
    return TDocStd_Document(TCollection_ExtendedString("BinXCAF"))


def _quantity(rgba: tuple) -> Any:
    from nanocct.Quantity import Quantity_Color, Quantity_ColorRGBA, Quantity_TOC_RGB

    # Linear RGB, as build123d's Color holds it.
    return Quantity_ColorRGBA(Quantity_Color(rgba[0], rgba[1], rgba[2], Quantity_TOC_RGB), float(rgba[3]))




def _read_extra(label: Any) -> Any:
    """The whole native material a label's ``XCAFDoc_Material`` carries beside the standard subset XCAF has places
    for (its ``bd_materials`` record: every physical field and its PBR, textures embedded), or None."""
    from nanocct.TCollection import TCollection_ExtendedString
    from nanocct.TDataStd import TDataStd_NamedData

    data = TDataStd_NamedData()
    key = TCollection_ExtendedString("bd_materials")
    if _find(label, data, TDataStd_NamedData.GetID_s()) and data.HasString(key):
        return material_from_json(json.loads(data.GetString(key).ToExtString()))
    return None




def _component_color(component: Component) -> tuple | None:
    """The colour a component's label is given: its own where it differs from its part's."""
    held = component.prototype
    if component.color is None or (isinstance(held, Part) and held.color == component.color):
        return None
    return component.color




def _animations_record(tree: Tree) -> str | None:
    """The record of a tree's animations its document holds (``animations.record``), or None."""
    from cad._engine.animations import record

    return record(tree.animations)




def describe(tree: Tree, stem: str = "") -> tuple[dict[str, Any], dict[str, Callable[[], bytes]]]:
    """A tree as libcad opens it from parts, and saves it as its ``.xbf`` (``cad._libcad.open_parts``, ``xbf_parts``;
    packages/libcad/README.md, "A document from parts"): the description, plain values that ``json.dumps`` writes, its
    writer record this engine's (``previous.FORMAT``, the canonical rule's), and for each part it names a function that
    writes that part's shape for ``cad._libcad.part_give``, by the part's key. ``stem`` names the document where its
    root does not, as a file's stem does.

    A part is named by its canonical key (``part_key``), its label claiming that key where the tree's part has one,
    and carries what made its elements (``Part.provenance``). Two parts of one shape name one key: libcad makes the
    second's label hold the shape made again. A placement is the datums it is made of and their powers, each datum once
    for the document and as the kernel writes it, so a placement libcad composes is the one a reader of the file
    composes."""
    from cad._engine import mechanism
    from cad._engine.mesh import _write

    index = {id(prototype): at for at, prototype in enumerate(tree.order)}
    materials: dict[str, int] = {}
    datums: dict[int, tuple[int, Any]] = {}  # by the datum's identity, each kept while its number stands
    rows: list[list[float]] = []
    givers: dict[str, Callable[[], bytes]] = {}

    def material(found: Any) -> int | None:
        return None if found is None else materials.setdefault(material_key(found), len(materials))

    def placed(location: Any) -> list[list[int]]:
        chain = []
        while not location.IsIdentity():
            datum = location.FirstDatum()
            if id(datum) not in datums:
                trsf = datum.Trsf()
                moved, turned = trsf.TranslationPart(), trsf.VectorialPart()
                rows.append([value for row in (1, 2, 3)
                             for value in (*(turned.Value(row, column) for column in (1, 2, 3)), moved.Coord(row))])
                datums[id(datum)] = (len(datums), datum)
            chain.append([datums[id(datum)][0], location.FirstPower()])
            location = location.NextLocation()
        return chain

    order: list[dict[str, Any]] = []
    for prototype in tree.order:
        if isinstance(prototype, Part):
            shape = prototype.shape
            key = part_key(shape)
            givers.setdefault(key, lambda shape=shape: _write(shape))
            names = prototype.names or {}
            order.append({
                "part": key, "key": key if prototype.key else None, "name": prototype.name,
                "color": list(prototype.color) if prototype.color is not None else None,
                "material": material(prototype.material),
                "declarations": declarations_key(prototype.frames, prototype.declared),
                "faces": {"names": list(names.get("faces") or []),
                          "colors": [[ordinal, list(rgba)] for ordinal, rgba in sorted(prototype.face_colors.items())],
                          "materials": [[ordinal, material(given)]
                                        for ordinal, given in sorted(prototype.face_materials.items())]},
                "edges": list(names.get("edges") or []), "vertices": list(names.get("vertices") or []),
                "provenance": prototype.provenance})
        else:
            order.append({"assembly": prototype.name, "components": [
                {"of": index[id(component.prototype)], "at": placed(component.location), "name": component.name,
                 "color": list(color) if (color := _component_color(component)) is not None else None}
                for component in prototype.components]})
    description = {
        "description": 1, "stem": stem, "writer": _writer(), "closure": tree.closure,
        "animations": _animations_record(tree), "parameters": tree.parameters, "materials": list(materials),
        "datums": rows, "order": order, "root": index[id(tree.root)],
        "mechanism": mechanism.described(tree.mechanism) if tree.mechanism is not None else None}
    return description, givers




def write_bytes(path: Path, data: bytes, tree: "Tree | None" = None) -> tuple[bool, int]:
    """A document's xbf bytes (``saved_bytes``) at ``path``, landed whole
    and only where the file does not hold them already (``atomic_replace.put``). ``tree``, the tree
    the document was made from, is remembered as the one at ``path`` (``saved``), and the file left there
    holding the bytes -- the one moved into place, or the one found holding them -- as this process's own
    (``landed``). Returns whether the file was written, and its size. The file is compared with the bytes in
    memory, so a file that holds them already is read once and nothing is staged."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    where = path.resolve()
    if tree is not None:
        _SAVED[where] = tree
    _LANDED.pop(where, None)
    found = _holding(path, data)
    if found is not None:
        _LANDED[where] = _file_state(found)
        return False, len(data)
    made: list[os.stat_result] = []

    def staged(temporary: Path) -> None:
        temporary.write_bytes(data)
        made.append(os.stat(temporary))  # the file moved into place: a rename keeps its inode and its time

    written, _size = put(path, staged, compare=False)
    if written and made:
        _LANDED[where] = _file_state(made[0])
    return written, len(data)


def _holding(path: Path, data: bytes) -> os.stat_result | None:
    """The state of the file at ``path`` where it holds ``data``, read through one handle whose state is the same
    after the read as before; else None."""
    try:
        with open(path, "rb") as file:
            before = os.fstat(file.fileno())
            if before.st_size != len(data):
                return None
            at = 0
            while chunk := file.read(1 << 22):
                if data[at:at + len(chunk)] != chunk:
                    return None
                at += len(chunk)
            after = os.fstat(file.fileno())
    except OSError:
        return None
    return after if at == len(data) and _file_state(after) == _file_state(before) else None


def _file_state(found: os.stat_result) -> tuple[int, int, int]:
    """Which file of its name ``found`` is, in a state no other writer's is: its inode (on Windows its index on its
    volume, the same from a ``stat`` and an ``fstat``, as ``ids.stamp`` says), its size and its modification time --
    not its change time, which a rename moves."""
    return found.st_ino, found.st_size, found.st_mtime_ns


def landed(path: str | os.PathLike) -> str | None:
    """The state (``ids.stamp``) of the ``.xbf`` at ``path`` where it is still the file this process last left there
    holding a document's bytes (``write_bytes``): the same file, of the same size and time. None where it wrote none
    there, the file is gone, or another process has written it since -- moved another file over it, whatever its
    size, as another run of the script, a copy or a checkout does, or rewritten it where it lies: that file is the
    document, and nothing this process holds is its."""
    from cad._engine.ids import stamp

    where = Path(path).resolve()
    identity = _LANDED.get(where)
    if identity is None:
        return None
    try:
        found = os.stat(where)
    except OSError:
        return None
    return stamp(found) if _file_state(found) == identity else None


def save(doc: Any, path: Path, *, compare: bool) -> tuple[bool, int]:
    """Save a document the kernel read (``read_bytes``, ``Loaded``) to ``path`` atomically, as the kernel writes it: a
    temporary file beside it whose name ends in ``.xbf`` (BinXCAF appends the suffix to any other name), then replaced
    over the path, under the creation date ``WRITTEN_DATE``. With ``compare``, an existing file with the same bytes is
    left as it is (``atomic_replace.put``). Returns whether the file was written, and its size. Its parts' keys hold
    under the canonical rule however often the kernel read them, so the copy of a file it saves claims what the file
    did."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return put(path, lambda temporary: _saved_as(doc, temporary, path), compare=compare,
               staged=path.with_suffix(".xbf").name)


def _saved_as(doc: Any, temporary: Path, path: Path) -> None:
    """``doc`` saved at ``temporary`` (an ``.xbf``'s name), the file it will be moved over being ``path``, under the
    creation date ``WRITTEN_DATE`` (``save``)."""
    from nanocct.PCDM import PCDM_StoreStatus
    from nanocct.TCollection import TCollection_ExtendedString

    with _XCAF_LOCK:
        status = _application().SaveAs(doc, TCollection_ExtendedString(str(temporary), True))
    if status != PCDM_StoreStatus.PCDM_SS_OK or not temporary.exists():
        raise OSError(f"could not save {path}: {status}")
    _fix_date(temporary)


# The creation date the BinXCAF storage driver writes in the file's info section, the
# day of the save (``Storage_Schema::ICreationDate``, ``%m/%d/%Y``: always ten bytes,
# after its little-endian length), which no API sets. The file is a function of the code
# and the geometry alone, so the written date is this one, put over it in place.
WRITTEN_DATE = b"01/01/2000"
_HEADER_DATE = re.compile(rb"\x0a\x00\x00\x00(\d\d/\d\d/\d\d\d\d)")
_INFO_BYTES = 1024


def _fix_date(path: Path) -> None:
    """Put ``WRITTEN_DATE`` over the saved file's creation date, in place: the same
    length, so no other byte moves."""
    with open(path, "r+b") as handle:
        found = _HEADER_DATE.search(handle.read(_INFO_BYTES))
        if found is None:
            raise OSError(f"{path} has no BinXCAF creation date in its info section")
        if found.group(1) != WRITTEN_DATE:
            handle.seek(found.start(1))
            handle.write(WRITTEN_DATE)


# The BinOcaf file a document is saved as, as far as ``_whole`` reads it: its magic and the byte
# order mark after it, the header's integers (where its info and comment sections end), the one
# table of contents entry of a file that writes its shapes inline in their attributes (``:``, three
# placeholders), and the marker that ends a label.
_MAGIC = b"BINFILE"
_ORDER = 0x04030201
_TOC_END = b"\x04\x00\x00\x00:\x00\x00\x00" + bytes(24)
_END_LABEL = -2


class NoXbf(ValueError):
    """A file or bytes read as an ``.xbf`` that are no document cad wrote: cut short, or another file. Refused
    before OCCT's reader is handed them (``_whole``), which ends its process on such input rather than report it,
    and in place of what that reader raises or reports of a body it cannot read."""


class DocumentCompatibilityError(ValueError):
    """A document cad wrote in a format this engine neither reads (``previous.FORMAT``) nor upgrades
    (``previous.EARLIER``): refused in ``unsupported``'s words, by this reader and by libcad's alike. Its module is
    the standard library's alone, as ``NoXbf``'s is: a reader process raises it and imports no kernel."""


def _whole(named: str, size: int, read: Callable[[int, int], bytes]) -> None:
    """Refuse (``NoXbf``) what is no ``.xbf`` cad wrote, from its header and its last bytes alone (``read(at,
    count)``, ``size`` bytes in all): no BinOcaf magic and byte order is another file; a header whose sections end
    past the file, or, in the layout cad writes (its shapes inline: ``_TOC_END``), a root label whose declared size
    ends past the file or on no label's end, is cut short. A file of another layout is left to the reader."""
    import struct

    head = read(0, 27)
    cut = NoXbf(f"{plain(named)} is no .xbf cad wrote: it is cut short")
    if len(head) < 11 and (_MAGIC + struct.pack("<i", _ORDER)).startswith(head):
        raise cut
    if head[:len(_MAGIC)] != _MAGIC or struct.unpack_from("<i", head, 7)[0] != _ORDER:
        raise NoXbf(f"{plain(named)} is no .xbf cad wrote: it is another file")
    if len(head) < 27:
        raise cut
    info, info_end, comments_end = (struct.unpack_from("<i", head, at)[0] for at in (11, 15, 23))
    root = comments_end + len(_TOC_END)
    if not 0 < info <= info_end <= comments_end or root + 12 + 4 > size:
        raise cut
    if read(comments_end, len(_TOC_END)) == _TOC_END:
        # Where the root label says it ends; bytes after it, which the reader never reads, are let be.
        label = read(root, 12)
        end = root + 4 + struct.unpack_from("<Q", label, 4)[0]
        if struct.unpack_from("<i", label)[0] != 0 or end > size \
                or struct.unpack_from("<i", read(end - 4, 4))[0] != _END_LABEL:
            raise cut


def refuse_unwhole(path: Path | str) -> None:
    """Refuse (``NoXbf``) the file at ``path`` where it is no ``.xbf`` cad wrote, from its header and its last bytes
    alone (``_whole``), as a read of it refuses it first: no kernel reads it."""
    with open(path, "rb") as handle:
        def read(at: int, count: int) -> bytes:
            handle.seek(at)
            return handle.read(count)

        _whole(str(path), os.fstat(handle.fileno()).st_size, read)


def unread_step(path: Path | str) -> str:
    """Why OCCT's STEP reader refused the file at ``path``, from its first and last bytes: no ISO-10303-21 header
    (no STEP at all), no END-ISO-10303-21 after its data (cut short), else damaged within."""
    return step_unreadable(path) or "the STEP reader refused it: it is damaged within"


def step_unreadable(path: Path | str) -> str | None:
    """Why no STEP reader reads the file at ``path``, from its first and last bytes alone, no kernel reading it: no
    ISO-10303-21 header (no STEP at all), or no END-ISO-10303-21 after its data (cut short); None where both are."""
    with open(path, "rb") as handle:
        head = handle.read(64)
        size = os.fstat(handle.fileno()).st_size
        handle.seek(max(0, size - 256))
        tail = handle.read()
    if not head.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"ISO-10303-21;"):
        return "it has no ISO-10303-21 header, so it is no STEP"
    if b"END-ISO-10303-21;" not in tail:
        return "it is cut short: no END-ISO-10303-21 ends it"
    return None


# --- reading ----------------------------------------------------------------------------


def read_step_shape(path: Any) -> Any:
    """A STEP file as a build123d compound tree, every node named as the file names that
    occurrence (its own name, else its product's), coloured and given its material:
    parsed in a reader process (``reader.read_step``), so the parse's working memory never
    stays in the worker."""
    from cad._engine.reader import read_step

    return read_step(path)


def read_xbf_shape(path: Any) -> Any:
    """An xbf as a build123d compound tree (``reader.read_xbf``)."""
    from cad._engine.reader import read_xbf

    return read_xbf(path)


@dataclass
class Prototype:
    """A part of a loaded document: its geometry at the identity, its name and colour,
    its key, and what its faces and edges are named and coloured, by ordinal."""

    index: int
    shape: Any
    name: str
    color: tuple | None
    key: str
    face_names: dict[int, str]
    edge_names: dict[int, str]
    face_colors: dict[int, tuple]
    entry: str
    material: Any = None
    face_materials: dict[int, Any] = field(default_factory=dict)
    vertex_names: dict[int, str] = field(default_factory=dict)
    frames: dict[str, tuple[float, ...]] = field(default_factory=dict)  # what it declares (``declarations``)
    declared: dict[str, Any] = field(default_factory=dict)  # and the rest of it (``DECLARED``)


@dataclass
class Instance:
    prototype: int
    path: list[str]
    matrix: list[float]  # 4x4, column-major, as WebGL reads it
    color: tuple | None


class Loaded:
    """A document read into memory: an ``.xbf`` through the BinXCAF retrieval driver, a
    ``.step``/``.stp`` through the XCAF reader. Its prototypes are its simple-shape labels,
    each once; its instances are every placement of one, through the assembly tree. An ``.xbf`` of the format
    before this engine's is read as its upgrade (``upgraded``), which is written over its file where it can be
    (``opened``); ``upgrade=False`` reads it as it is and keys no part, for that upgrade alone (``_described``)."""

    digest: str | None = None  # of the bytes it was read from, where its reader had it (``load``)
    # The state and size of the file of the format before that its read wrote over (``opened``); None for any other.
    converted: tuple[str, int] | None = None

    def __init__(self, path: Path, doc: Any = None, upgrade: bool = True) -> None:
        self.path = Path(path).resolve()
        if doc is None:
            # The file's state as it was read (``ids.stamp``), and its size: as written, where its read rewrote it.
            self.doc, self.version, self.converted = opened(self.path, upgrade)
        else:  # read already, from bytes (``read_bytes``): ``path`` names it, and no file is there
            self.version = ("0-0", 0)
            self.doc = upgraded(doc, self.path.name) if upgrade else doc
        self.keyed = upgrade
        self.writer = _label_text(self.doc.Main(), WRITER_GUID)  # None for a file this engine did not write
        self.prototypes: list[Prototype] = []
        self.instances: list[Instance] = []
        self.name = self.path.stem
        self.tree: dict[str, Any] = {}
        # Each instance's occurrence as component indices from the root; each occurrence's
        # placement by those, and its label entries (``/``-joined) to them.
        self.instance_paths: list[tuple[int, ...]] = []
        self.worlds: dict[tuple[int, ...], Any] = {}
        # And each occurrence's placement in its assembly's frame: its component's, a part's own
        # placement after it.
        self.locals: dict[tuple[int, ...], Any] = {}
        self.occurrences: dict[str, tuple[int, ...]] = {}
        self.step = self.path.suffix.lower() in (".step", ".stp")
        self._walk()
        self.mechanism = None
        if self.path.suffix.lower() == ".xbf":
            from cad._engine import mechanism

            self.mechanism = mechanism.read(self.doc, self.occurrences)

    def _walk(self) -> None:
        from nanocct.TDF import TDF_Label, TDF_Tool
        from nanocct.NCollection import NCollection_Sequence
        from nanocct.TCollection import TCollection_AsciiString
        from nanocct.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ShapeTool

        shapes = XCAFDoc_DocumentTool.ShapeTool_s(self.doc.Main())
        by_entry: dict[str, int] = {}
        # A STEP's names as the file means them (``step_name``); an xbf's as the engine wrote them.
        named = (lambda label: step_name(_label_name(label))) if self.step else _label_name

        def entry_of(label: Any) -> str:
            text = TCollection_AsciiString()
            TDF_Tool.Entry_s(label, text)
            return text.ToCString()

        counted = 0
        claims: dict[int, str] = {}

        def visit(label: Any, location: Any, path: list[str], inherited: tuple | None, name: str,
                  occurrence: tuple[int, ...], entries: list[str], ancestors: frozenset = frozenset()) -> dict[str, Any]:
            nonlocal counted
            counted += 1
            if counted > MAX_OCCURRENCES:
                raise ValueError(f"cannot read {plain(self.path.name)}: its assembly names more than "
                                 f"{MAX_OCCURRENCES} occurrences")
            if len(occurrence) > MAX_ASSEMBLY_DEPTH:
                raise ValueError(f"cannot read {plain(self.path.name)}: its assembly is deeper than "
                                 f"{MAX_ASSEMBLY_DEPTH} levels")
            color = _label_color(label) or inherited
            self.worlds[occurrence] = location
            self.occurrences["/".join(entries)] = occurrence
            if XCAFDoc_ShapeTool.IsAssembly_s(label):
                own = entry_of(label)
                if own in ancestors:
                    raise ValueError(f"cannot read {plain(self.path.name)}: an assembly contains itself")
                inner = ancestors | {own}
                node: dict[str, Any] = {"name": name, "children": []}
                components = NCollection_Sequence[TDF_Label]()
                XCAFDoc_ShapeTool.GetComponents_s(label, components, False)
                for at in range(1, components.Length() + 1):
                    component = components.Value(at)
                    referred = TDF_Label()
                    XCAFDoc_ShapeTool.GetReferredShape_s(component, referred)
                    own = XCAFDoc_ShapeTool.GetLocation_s(component)
                    self.locals[occurrence + (at - 1,)] = own
                    placed = location.Multiplied(own)
                    child_name = named(component) or named(referred) or f"{name}.{at}"
                    child_color = _label_color(component) or color
                    node["children"].append(visit(referred, placed, path + [child_name], child_color, child_name,
                                                  occurrence + (at - 1,), entries + [entry_of(component)], inner))
                return node
            shape = XCAFDoc_ShapeTool.GetShape_s(label)
            entry = entry_of(label)
            index = by_entry.get(entry)
            if index is None:
                index = by_entry[entry] = len(self.prototypes)
                self.prototypes.append(_prototype(index, label, shape, entry, self))
                claim = _label_text(label, KEY_GUID)
                if claim is not None:
                    claims[index] = claim
            placed = location.Multiplied(shape.Location())
            if occurrence in self.locals:
                self.locals[occurrence] = self.locals[occurrence].Multiplied(shape.Location())
            prototype = self.prototypes[index]
            self.instances.append(Instance(index, path, _matrix(placed),
                                           color if color != prototype.color else None))
            self.instance_paths.append(occurrence)
            return {"name": name, "prototype": index, "instance": len(self.instances) - 1}

        free = NCollection_Sequence[TDF_Label]()
        shapes.GetFreeShapes(free)
        roots = []
        for at in range(1, free.Length() + 1):
            label = free.Value(at)
            name = named(label) or f"{self.path.stem}{'' if free.Length() == 1 else at}"
            roots.append(visit(label, _identity(), [name], None, name, () if free.Length() == 1 else (at - 1,),
                               [entry_of(label)]))
        if len(roots) == 1:
            self.tree = roots[0]
            self.name = roots[0]["name"]
        else:
            self.tree = {"name": self.path.stem, "children": roots}
        if self.keyed:
            _checked_keys(self.prototypes, claims)

    @property
    def closure(self) -> dict[str, Any] | None:
        """The build closure an xbf this engine wrote holds (``previous``): its engine,
        libraries, source, modules, inputs and key; None for a document with none."""
        import json

        found = _label_text(self.doc.Main(), CLOSURE_GUID)
        return json.loads(found) if found else None

    @property
    def animations(self) -> Any:
        """The build's animations the document records (``animations.record``), by name, as the
        harvest made them: what a GLB of it bakes. None for a document with none."""
        from cad._engine.animations import from_record

        return from_record(_label_text(self.doc.Main(), ANIMATIONS_GUID))

    @property
    def parameters(self) -> list[dict[str, Any]]:
        """The parameters the document records (``parameters.record``): each its name, value, kind, min,
        max, step and unit, as the script that built it declared them; ``[]`` for a document with none."""
        from cad._engine.parameters import recorded

        return recorded(_label_text(self.doc.Main(), PARAMETERS_GUID))

    def structure(self) -> dict[str, Any]:
        """The document as the page reads it (``serve``): its prototypes, its instances
        and its tree, with every name and colour, and its mechanism (``kinematics``,
        where it has one); no geometry."""
        found = {
            "name": self.name,
            "path": str(self.path),
            "version": self.version[0],
            "units": "mm",
            "prototypes": [_with_untextured({
                "index": p.index, "key": p.key, "name": p.name, "color": p.color,
                "faceNames": {str(k): v for k, v in sorted(p.face_names.items())},
                "edgeNames": {str(k): v for k, v in sorted(p.edge_names.items())},
                "vertexNames": {str(k): v for k, v in sorted(p.vertex_names.items())},
                "faceColors": {str(k): v for k, v in sorted(p.face_colors.items())},
                "material": material_json(p.material),
                "faceMaterials": {str(k): material_json(v) for k, v in sorted(p.face_materials.items())},
                "frames": {name: list(values) for name, values in sorted(p.frames.items())},
                **p.declared,
            }) for p in self.prototypes],
            "instances": [{"prototype": i.prototype, "path": "/".join(i.path), "matrix": i.matrix, "color": i.color}
                          for i in self.instances],
            "tree": self.tree,
        }
        if self.mechanism is not None:
            from cad._engine import mechanism

            found["kinematics"] = mechanism.block(self.mechanism, self.instance_paths,
                                                  lambda path: _matrix(self.worlds[path]))
        animated = _animations_listed(self.animations)
        if animated:
            found["animations"] = animated
        declared = self.parameters
        if declared:
            found["parameters"] = declared
        return found


def saved(path: Path) -> "Tree | None":
    """The tree this process last saved at ``path`` (``save``), or None."""
    return _SAVED.get(Path(path).resolve())


def tree_structure(tree: Tree, path: Path) -> dict[str, Any]:
    """The structure ``Loaded(path).structure()`` reads from the document ``tree`` was saved
    as -- the same prototypes in the same order, instances, names, colours as the file
    gives them back, and the file's version -- made from the tree in memory, without
    reading the file. It follows ``describe`` and ``Loaded._walk`` rule for rule: a part's
    own colour wins over the one its placement passes down, an assembly label has none, a
    colour reads back as the kernel stores it, and a name falls back to the referred
    prototype's, then to its parent's with the component's place."""
    from nanocct.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
    from nanocct.TopExp import TopExp
    from nanocct.NCollection import NCollection_IndexedMap
    from nanocct.TopTools import TopTools_ShapeMapHasher
    from nanocct.TopoDS import TopoDS_Shape

    # A document no file holds yet (code built with no --xbf) has the version "0-0".
    path = Path(path).resolve() if path is not None else None
    try:
        stat = path.stat() if path is not None else None
    except OSError:
        stat = None
    from cad._engine.ids import stamp

    version = stamp(stat) if stat is not None else "0-0"
    prototypes: list[dict[str, Any]] = []
    instances: list[dict[str, Any]] = []
    index_of: dict[int, int] = {}
    read_colors: dict[tuple, tuple] = {}

    def read(rgba: tuple | None) -> tuple | None:
        if rgba is None:
            return None
        found = read_colors.get(rgba)
        if found is None:
            quantity = _quantity(rgba)
            rgb = quantity.GetRGB()
            found = read_colors[rgba] = (round(rgb.Red(), 6), round(rgb.Green(), 6), round(rgb.Blue(), 6),
                                         round(quantity.Alpha(), 6))
        return found

    def entry(part: Part, index: int) -> dict[str, Any]:
        faces = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
        TopExp.MapShapes_s(part.shape, TopAbs_FACE, faces)
        names = part.names or {}
        face_names = {ordinal: text for ordinal, text in enumerate(names.get("faces") or [], 1)
                      if text and ordinal <= faces.Extent()}
        edge_names: dict[int, str] = {}
        if any(names.get("edges") or []):
            edges = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
            TopExp.MapShapes_s(part.shape, TopAbs_EDGE, edges)
            edge_names = {ordinal: text for ordinal, text in enumerate(names.get("edges") or [], 1)
                          if text and ordinal <= edges.Extent()}
        vertex_names: dict[int, str] = {}
        if any(names.get("vertices") or []):
            vertices = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
            TopExp.MapShapes_s(part.shape, TopAbs_VERTEX, vertices)
            vertex_names = {ordinal: text for ordinal, text in enumerate(names.get("vertices") or [], 1)
                            if text and ordinal <= vertices.Extent()}
        face_colors = {ordinal: read(rgba) for ordinal, rgba in part.face_colors.items()
                       if 1 <= ordinal <= faces.Extent()}
        material = part.material
        face_materials = {ordinal: given
                          for ordinal, given in part.face_materials.items() if 1 <= ordinal <= faces.Extent()}
        return _with_untextured({
                "index": index, "key": part.key, "name": part.name or f"part{index + 1}", "color": read(part.color),
                "faceNames": {str(k): v for k, v in sorted(face_names.items())},
                "edgeNames": {str(k): v for k, v in sorted(edge_names.items())},
                "vertexNames": {str(k): v for k, v in sorted(vertex_names.items())},
                "faceColors": {str(k): v for k, v in sorted(face_colors.items())},
                "material": material_json(material),
                "faceMaterials": {str(k): material_json(v) for k, v in sorted(face_materials.items())},
                "frames": {name: list(values) for name, values in sorted(part.frames.items())},
                **part.declared})

    paths: list[tuple[int, ...]] = []

    def visit(prototype: Any, location: Any, names: list[str], inherited: tuple | None, name: str,
              occurrence: tuple[int, ...] = ()) -> dict:
        if isinstance(prototype, Assembly):
            node: dict[str, Any] = {"name": name, "children": []}
            for at, component in enumerate(prototype.components, 1):
                held = component.prototype
                child_name = component.name or held.name or f"{name}.{at}"
                # A component colour equal to its part's is not written, and a part's own colour
                # wins over the one it inherits: either way the outcome is the same.
                child_color = read(component.color) or inherited
                node["children"].append(visit(held, location.Multiplied(component.location), names + [child_name],
                                              child_color, child_name, occurrence + (at - 1,)))
            return node
        own = read(prototype.color)
        color = own or inherited
        index = index_of.get(id(prototype))
        if index is None:
            index = index_of[id(prototype)] = len(prototypes)
            prototypes.append(entry(prototype, index))
        instances.append({"prototype": index, "path": "/".join(names),
                          "matrix": _matrix(location.Multiplied(prototype.shape.Location())),
                          "color": color if color != own else None})
        paths.append(occurrence)
        return {"name": name, "prototype": index, "instance": len(instances) - 1}

    root = visit(tree.root, _identity(), [tree.root.name], None, tree.root.name)
    found = {"name": root["name"], "path": str(path) if path is not None else "", "version": version, "units": "mm",
             "prototypes": prototypes, "instances": instances, "tree": root}
    if tree.mechanism is not None:
        from cad._engine import mechanism

        found["kinematics"] = mechanism.block(tree.mechanism, paths,
                                              lambda at: _matrix(mechanism._occurrence(tree, at)[0]))
    animated = _animations_listed(tree.animations)
    if animated:
        found["animations"] = animated
    if tree.parameters:
        from cad._engine.parameters import recorded

        found["parameters"] = recorded(tree.parameters)
    return found


def _animations_listed(resolved: Any) -> list[dict[str, Any]]:
    """A document's animations (``animations.harvest``, by name) as its structure lists them: each
    its name and duration, in the build's order; the tracks stay the GLB's."""
    return [{"name": item.name, "duration": item.duration} for item in (resolved or {}).values()]


def opened(path: Path, upgrade: bool = True) -> tuple[Any, tuple[str, int], tuple[str, int] | None]:
    """The document of the file at ``path`` (an ``.xbf`` or a STEP), ``upgraded`` where ``upgrade``; the file's state
    (``ids.stamp``) and size as it is once read; and, for an ``.xbf`` of the format before (``previous.EARLIER``)
    converted in place, the state and size it had before. Its upgrade -- its build closure the one it was built
    with, its conversion recorded (``_upgrade``) -- is written over the file (``_rewritten``), said in one line on
    standard error, so every later read opens a document of this engine's format; where the file cannot be written,
    it is left as it is and its upgrade held in memory alone, made again on its next read."""
    from cad._engine.ids import stamp
    from cad._engine.previous import EARLIER, FORMAT

    found = path.stat()
    version = (stamp(found), found.st_size)
    doc = _read(path)
    if not upgrade:
        return doc, version, None
    earlier = written_format(_label_text(doc.Main(), WRITER_GUID)) == EARLIER
    held = _file_digest(path) if earlier else None  # the bytes read, which a rewrite must still find there
    doc = upgraded(doc, path.name)
    if not earlier or not _rewritten(doc, path, version, held):
        return doc, version, None
    print(f"cad: converted {plain(path.name)} from {EARLIER} to {FORMAT} in place", file=sys.stderr, flush=True)
    try:
        now = path.stat()
    except OSError:
        return doc, version, version
    return doc, (stamp(now), now.st_size), version


def _rewritten(doc: Any, path: Path, version: tuple[str, int], held: str | None) -> bool:
    """Whether ``doc``, the upgrade of the ``.xbf`` at ``path``, was written over it (``opened``): saved beside it as
    the kernel saves a document (``_saved_as``, in ``atomic_replace.staging``), given the file's mode, and moved over
    it (``atomic_replace.replace_atomic``) only where the file is this user's and writable, and still the one read --
    its state and size ``version``, its bytes' digest ``held``. A file that is another user's or read-only, in a folder
    or on a volume that takes no new file, or changed since it was read, is left as it is: nothing that keeps it from
    being written fails its read."""
    import stat as modes

    from cad._engine.atomic_replace import replace_atomic, staging
    from cad._engine.ids import stamp

    try:
        found = path.stat()
        if (not found.st_mode & modes.S_IWRITE or not os.access(path, os.W_OK)
                or (hasattr(os, "getuid") and found.st_uid != os.getuid())):
            return False
        with staging(path) as temporary:
            _saved_as(doc, temporary, path)
            os.chmod(temporary, modes.S_IMODE(found.st_mode))
            now = path.stat()
            if held is None or (stamp(now), now.st_size) != version or _file_digest(path) != held:
                return False
            replace_atomic(temporary, path)
        return True
    except Exception:  # noqa: BLE001 - a file that cannot be written is read all the same, converted in memory
        return False


def _file_digest(path: Path) -> str | None:
    """The SHA-256 of the file at ``path``, read in blocks; None where it does not read."""
    found = hashlib.sha256()
    try:
        with open(path, "rb") as handle:
            for block in iter(lambda: handle.read(1 << 22), b""):
                found.update(block)
    except OSError:
        return None
    return found.hexdigest()


def upgraded(doc: Any, name: str) -> Any:
    """``doc`` in the format this engine reads (``previous.FORMAT``): as it is, where it is of that format or another
    program wrote it (no writer record); one of the format before (``previous.EARLIER``, which releases 0.8.1 to 0.11
    wrote) made that format in memory (``_upgrade``), which a read of its file writes over it (``opened``); one of any
    other format, earlier or later, refused (``DocumentCompatibilityError``, in ``unsupported``'s words). ``name`` is
    its file's."""
    from cad._engine.previous import EARLIER, FORMAT

    writer = _label_text(doc.Main(), WRITER_GUID)
    found = written_format(writer)
    if found in (None, FORMAT):
        return doc
    if found != EARLIER:
        raise DocumentCompatibilityError(unsupported(name, writer))
    return _upgrade(doc, name, writer)


def _upgrade(doc: Any, name: str, writer: str) -> Any:
    """A document of the format before this engine's (``previous.EARLIER``) as the one this engine reads, in memory:
    the document its build described (``_described``), saved by libcad of that description and its parts as a build's
    is (``given``, ``cad._libcad.open_parts``), and read. So each part is keyed by the canonical rule and holds its
    canonical form, and each placement is libcad's canonical one; every name, colour, material, element name,
    declaration, provenance, the mechanism, the animations and the parameters are the document's. Its build closure is
    the one it holds, which names the format it was built in, so running its model's script builds it again; its
    writer record is this engine's, and a record of the conversion (``MIGRATION_GUID``) says what wrote it. A read of
    its file writes it over that file where it can (``opened``); a document read from bytes, which no file holds, is
    upgraded in memory alone, on each read. A document that does not convert is refused
    (``DocumentCompatibilityError``), saying why."""
    import json

    from nanocct.Standard import Standard_GUID
    from nanocct.TCollection import TCollection_AsciiString
    from nanocct.TDataStd import TDataStd_AsciiString

    from cad._engine.previous import EARLIER, FORMAT

    lib = _libcad()
    tree = _described(Loaded(Path(name), doc, upgrade=False))
    try:
        with lib.open_parts(given(tree, Path(name).stem)) as made:
            data = made.xbf()
    except lib.Refused as error:  # libcad's refusal of what the document describes; an install without it is said so
        if isinstance(error, lib.Unavailable):
            raise
        raise DocumentCompatibilityError(f"cannot read {plain(name)} in {FORMAT}: {error}") from None
    finally:
        # Nothing of the document read is kept: its shapes were keyed for this save alone.
        for part in tree.parts:
            found = _PART_KEYS.pop((part.shape.TShape(), part.shape.Orientation()), None)
            if found is not None and _FRESH is not None:
                _FRESH.pop(found[1], None)
    done = read_bytes(data, name)
    found = _WRITTEN.match(writer)
    release = _RELEASE.match(writer, found.end()) if found else None
    record = {"from": EARLIER, "to": FORMAT, "by": _writer(),
              "writer": WRITER.format(format=EARLIER, release=release.group(1)) if release else None}
    before = _label_text(doc.Main(), MIGRATION_GUID)
    if before is not None:
        try:
            record["previous"] = json.loads(before)
        except ValueError:
            pass
    TDataStd_AsciiString.Set_s(done.Main(), Standard_GUID(MIGRATION_GUID), TCollection_AsciiString(
        json.dumps(record, sort_keys=True, separators=(",", ":"))))
    return done


def _described(loaded: Loaded) -> Tree:
    """The tree a document cad wrote was described from (``describe``), read back from the document as ``loaded``
    reads it: each part its shape, name, colours, materials, element names, declarations and provenance, and whether
    it claims a key; each assembly its components in their order, each placed as its label places it, named and
    coloured as its label is; the prototypes in their labels' order; and its mechanism, animations, parameters and
    build closure."""
    from nanocct.TDF import TDF_Label
    from nanocct.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ShapeTool
    from nanocct.NCollection import NCollection_Sequence

    doc = loaded.doc
    read = {prototype.entry: prototype for prototype in loaded.prototypes}
    made: dict[str, Part | Assembly] = {}

    def names(given: dict[int, str]) -> list[str | None]:
        return [given.get(ordinal) for ordinal in range(1, max(given, default=0) + 1)]

    def prototype(label: Any) -> Part | Assembly:
        entry = _entry(label)
        found = made.get(entry)
        if found is not None:
            return found
        if not XCAFDoc_ShapeTool.IsAssembly_s(label):
            part = read[entry]
            found = made[entry] = Part(
                part.shape, _label_name(label), part.color, part.face_colors,
                key="claimed" if _label_text(label, KEY_GUID) is not None else "",
                names={"faces": names(part.face_names), "edges": names(part.edge_names),
                       "vertices": names(part.vertex_names)},
                material=part.material, face_materials=part.face_materials, frames=part.frames,
                declared=part.declared, provenance=_label_text(label, PROVENANCE_GUID))
            return found
        found = made[entry] = Assembly(_label_name(label))
        components = NCollection_Sequence[TDF_Label]()
        XCAFDoc_ShapeTool.GetComponents_s(label, components, False)
        for at in range(1, components.Length() + 1):
            component = components.Value(at)
            referred = TDF_Label()
            XCAFDoc_ShapeTool.GetReferredShape_s(component, referred)
            held = prototype(referred)
            location = XCAFDoc_ShapeTool.GetLocation_s(component)
            if isinstance(held, Part):  # a part's label holds its shape where it is: at the identity, as cad writes it
                location = location.Multiplied(XCAFDoc_ShapeTool.GetShape_s(referred).Location())
            found.components.append(Component(held, location, _label_name(component), _label_color(component)))
        return found

    free = NCollection_Sequence[TDF_Label]()
    XCAFDoc_DocumentTool.ShapeTool_s(doc.Main()).GetFreeShapes(free)
    if free.Length() != 1:
        from cad._engine.previous import FORMAT

        raise DocumentCompatibilityError(f"cannot read {plain(loaded.path.name)} in {FORMAT}: it holds {free.Length()} "
                                         "roots, where cad writes one")
    root = prototype(free.Value(1))
    order = [made[entry] for entry in sorted(made, key=lambda entry: [int(tag) for tag in entry.split(":")])]
    tree = Tree(root, order, [found for found in order if isinstance(found, Part)], ("described", loaded.path.name))
    tree.mechanism, tree.animations = loaded.mechanism, loaded.animations
    tree.closure = _label_text(doc.Main(), CLOSURE_GUID)
    tree.parameters = _label_text(doc.Main(), PARAMETERS_GUID)
    return tree


def _read(path: Path) -> Any:
    from nanocct.BinXCAFDrivers import BinXCAFDrivers_DocumentRetrievalDriver
    from nanocct.Message import Message_ProgressRange
    from nanocct.TCollection import TCollection_ExtendedString

    suffix = path.suffix.lower()
    with _XCAF_LOCK:
        doc = _new_document()
        if suffix == ".xbf":
            # The application's Open and GetDocument leave the Python-side document empty:
            # the retrieval driver reads into the one handed to it. It ends the process on some input
            # that is no document (no header, a file cut short), so that is refused first (``_whole``);
            # a body it still cannot read it says so of, or raises: either is the same refusal.
            from nanocct.PCDM import PCDM_ReaderStatus

            refuse_unwhole(path)
            driver = BinXCAFDrivers_DocumentRetrievalDriver()
            try:
                driver.Read(TCollection_ExtendedString(str(path), True), doc, _application(), None,
                            Message_ProgressRange())
            except Exception as error:  # noqa: BLE001 - OCCT's own failures (Standard_Failure, Storage_*)
                raise NoXbf(f"{plain(path)} is no .xbf cad wrote: it is cut short or damaged "
                            f"({type(error).__name__})") from None
            status = driver.GetStatus()
            del driver
            if status != PCDM_ReaderStatus.PCDM_RS_OK:
                raise NoXbf(f"{plain(path)} is no .xbf cad wrote: it is cut short or damaged ({status.name})")
        elif suffix in (".step", ".stp"):
            from nanocct.IFSelect import IFSelect_RetDone
            from nanocct.Interface import Interface_Static
            from nanocct.STEPCAFControl import STEPCAFControl_Reader

            reader = STEPCAFControl_Reader()
            reader.SetNameMode(True)
            reader.SetColorMode(True)
            reader.SetMatMode(True)
            # The reader defines the translator's parameters: set them once it exists.
            Interface_Static.SetIVal_s("read.stepcaf.subshapes.name", 1)
            if reader.ReadFile(str(path)) != IFSelect_RetDone:
                raise ValueError(f"cannot read {plain(path)}: {unread_step(path)}")
            refuse_external_files(reader, path)
            if not reader.Transfer(doc):
                raise ValueError(f"cannot read {plain(path)}")
            correct_step_densities(doc, path)
            forget_step_attributes(doc, path)
            from cad._engine.step_style import read_visual_styles

            read_visual_styles(reader, doc)
        else:
            raise ValueError(f"not a document the engine reads: {plain(path.name)}")
    return doc


def correct_step_densities(doc: Any, path: Any) -> int:
    """A read STEP's material densities as the file says them, where OCCT's reader dropped the mass
    unit's prefix: returns how many it corrected.

    The XCAF document holds a density in g/cm^3 (libcad writes it so, and ``_label_material``
    reads it so). OCCT's STEP reader converts a density's length unit but not the prefix of its mass
    unit: a file declaring kg/m^3 (``SI_UNIT(.KILO.,.GRAM.)`` over ``SI_UNIT($,.METRE.)``, what Fusion
    360 and most CAD tools write) arrives 1000 times too small -- steel's 7850 kg/m^3 as 0.00785 g/cm^3
    -- while a STEP the engine wrote (grams over centimetres) reads back right. So each density the
    file declares is read here with its unit, what OCCT should have made of it and what it does make
    of it are worked out, and a material whose density is the second and not the first is set to the
    first. A file whose densities OCCT read right (a later OCCT, a file in grams) is left as it is.
    The file's text is scanned once, for its density measures and the units they name alone."""
    import re

    from nanocct.TCollection import TCollection_HAsciiString
    from nanocct.TDF import TDF_ChildIterator
    from nanocct.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_Material

    text = Path(path).read_bytes().decode("latin-1")
    measures = re.findall(r"MEASURE_REPRESENTATION_ITEM\s*\(\s*'density[^']*'\s*,\s*(?:[A-Z_]+\s*\(\s*)?"
                          r"([-+0-9.Ee]+)\s*\)?\s*,\s*#(\d+)\s*\)", text, re.IGNORECASE)
    if not measures:
        return 0
    entities: dict[str, str] = {}

    def entity(number: str) -> str:
        if number not in entities:
            found = re.search(rf"#{number}\s*=\s*([^;]*);", text)
            entities[number] = found.group(1) if found else ""
        return entities[number]

    prefixes = {"EXA": 1e18, "PETA": 1e15, "TERA": 1e12, "GIGA": 1e9, "MEGA": 1e6, "KILO": 1e3, "HECTO": 1e2,
                "DECA": 1e1, "DECI": 1e-1, "CENTI": 1e-2, "MILLI": 1e-3, "MICRO": 1e-6, "NANO": 1e-9}
    expected: list[tuple[float, float]] = []  # (what OCCT should give, what it gives dropping the mass prefix)
    for raw, unit in measures:
        mass = length = None
        for element in re.findall(r"#(\d+)", entity(unit)):  # DERIVED_UNIT((#element, ...))
            part = re.match(r"\s*DERIVED_UNIT_ELEMENT\s*\(\s*#(\d+)\s*,\s*([-+0-9.Ee]+)\s*\)", entity(element))
            si = re.search(r"SI_UNIT\s*\(\s*(?:\.([A-Z]+)\.|\$)\s*,\s*\.([A-Z]+)\.\s*\)", entity(part.group(1))) \
                if part else None
            if not si:
                continue
            factor, exponent = prefixes.get(si.group(1) or "", 1.0), float(part.group(2))
            if si.group(2) == "GRAM" and exponent == 1:
                mass = factor  # grams per the file's unit of mass
            elif si.group(2) == "METRE" and exponent == -3:
                length = factor * 100.0  # centimetres per the file's unit of length
        if mass is None or length is None or mass == 1.0:
            continue
        right = float(raw) * mass / length ** 3
        expected.append((right, right / mass))
    if not expected:
        return 0
    corrected = 0
    tool = XCAFDoc_DocumentTool.MaterialTool_s(doc.Main())
    children = TDF_ChildIterator(tool.Label())
    while children.More():
        material = XCAFDoc_Material()
        if children.Value().FindAttribute(XCAFDoc_Material.GetID_s(), material):
            density = material.GetDensity()
            close = lambda a, b: abs(a - b) <= 1e-9 * max(abs(a), abs(b), 1e-300)  # noqa: E731
            if density > 0 and not any(close(density, right) for right, _ in expected):
                fixed = next((right for right, dropped in expected if close(density, dropped)), None)
                if fixed is not None:
                    # On the label: ``FindAttribute`` fills a copy, and setting the copy changes nothing.
                    XCAFDoc_Material.Set_s(children.Value(), material.GetName() or TCollection_HAsciiString(""),
                                           material.GetDescription() or TCollection_HAsciiString(""), fixed,
                                           material.GetDensName() or TCollection_HAsciiString(""),
                                           material.GetDensValType() or TCollection_HAsciiString(""))
                    corrected += 1
        children.Next()
    return corrected


def forget_step_attributes(doc: Any, path: Any) -> int:
    """A read STEP's user-defined attributes that OCCT's reader took for materials, made no material: returns how
    many it forgot or named.

    A CAD tool writes a part's parameters as user-defined attributes (``GENERAL_PROPERTY('', 'QTY', 'user defined
    attribute')`` and a ``DESCRIPTIVE_REPRESENTATION_ITEM`` holding its value): a sheet-metal default, a quantity, the
    file the part came from. OCCT's reader reads a property's descriptive item as a material's name and description,
    so each arrived a material named for the parameter (``QTY``, ``PTC_COMMON_NAME``) with no density, and every part
    carrying one was listed under it. Such a material -- its name an attribute's, no density -- is made nameless
    here, which ``_label_material`` reads as none; one whose attribute names a material (``PTC_MATERIAL_NAME``) and
    holds a value is named for that value instead. A material the file declares (a density, a material
    designation) is left as it is."""
    import re

    from nanocct.TCollection import TCollection_HAsciiString
    from nanocct.TDF import TDF_ChildIterator
    from nanocct.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_Material

    data = Path(path).read_bytes()
    if b"user defined attribute" not in data:
        return 0
    attributes = set(re.findall(r"GENERAL_PROPERTY\s*\(\s*'[^']*'\s*,\s*'([^']*)'\s*,\s*'user defined attribute'",
                                data.decode("latin-1"), re.IGNORECASE))
    forgotten = 0
    tool = XCAFDoc_DocumentTool.MaterialTool_s(doc.Main())
    children = TDF_ChildIterator(tool.Label())
    while children.More():
        material = XCAFDoc_Material()
        if children.Value().FindAttribute(XCAFDoc_Material.GetID_s(), material):
            name = material.GetName().ToCString() if material.GetName() is not None else ""
            value = material.GetDescription().ToCString() if material.GetDescription() is not None else ""
            if name in attributes and not material.GetDensity() > 0:
                named = value if "MATERIAL" in name.upper() and value.strip() else ""
                # On the label: ``FindAttribute`` fills a copy, and setting the copy changes nothing.
                XCAFDoc_Material.Set_s(children.Value(), TCollection_HAsciiString(named),
                                       TCollection_HAsciiString(named), 0.0, TCollection_HAsciiString(""),
                                       TCollection_HAsciiString(""))
                forgotten += 1
        children.Next()
    return forgotten


def refuse_external_files(reader: Any, path: Any) -> None:
    """A STEP that names another file (an external document: ``DOCUMENT_FILE``) refused, after
    ``ReadFile`` and before ``Transfer``: the XCAF reader's transfer opens every file such a STEP
    names -- beside it, above it, or anywhere by an absolute path -- and adds what it reads to the
    document as the STEP's own parts. A STEP read is the file it is, so a reference to another is
    an error here, wherever the read is made (``_read``, ``reader._parse``). The model's entities
    are counted by kind in the kernel (``NbTyped``): fetched into Python one by one, each costs
    about 0.25 ms, four minutes for a 63 MB STEP of a million entities."""
    from nanocct.StepBasic import StepBasic_DocumentFile

    model = reader.ChangeReader().Model()
    if model.Entities().NbTyped(StepBasic_DocumentFile.get_type_descriptor_s()):
        raise ValueError(f"cannot read {plain(Path(path).name)}: it names another file to read (an external "
                         f"reference); the engine reads a STEP's own geometry only")


def read_bytes(data: bytes, named: str | None = None) -> Any:
    """An xbf's bytes read into a document, in memory: the application's stream read, overwriting
    into a document made here (``PCDM_ReaderFilter.AppendMode_e.AppendMode_Overwrite``), since the document a
    plain stream read makes is one OCP cannot hand back (``_new_document``). Bytes that are no document cad wrote
    are refused first, as a file's are (``_whole``), ``named`` as the refusal says them (an ``.xbf``'s path)."""
    import io

    from nanocct.PCDM import PCDM_ReaderFilter, PCDM_ReaderStatus

    named = named or "the document read"
    _whole(named, len(data), lambda at, count: data[at:at + count])
    with _XCAF_LOCK:
        doc = _new_document()
        try:
            status = _application().Open(io.BytesIO(data), doc,
                                         PCDM_ReaderFilter(PCDM_ReaderFilter.AppendMode_e.AppendMode_Overwrite))
        except Exception as error:  # noqa: BLE001 - OCCT's own failures (Standard_Failure, Storage_*)
            raise NoXbf(f"{plain(named)} is no .xbf cad wrote: it is cut short or damaged ({type(error).__name__})") from None
    if status != PCDM_ReaderStatus.PCDM_RS_OK:
        raise NoXbf(f"{plain(named)} is no .xbf cad wrote: it is cut short or damaged ({status.name})")
    return doc




@functools.cache
def _writer() -> str:
    from cad._engine.previous import FORMAT, version

    return WRITER.format(format=FORMAT, release=version())


# The writer record cad writes (``WRITER``), read by its grammar alone: a format of at most six digits and a release of
# at most 64 of ``[0-9A-Za-z.+-]``. Nothing else a record holds is ever said: a file's text in a refusal could end its
# line, move a terminal's cursor or run to megabytes. libcad's reader reads it by the same grammar
# (``refuse_other_format``).
_WRITTEN = re.compile(r"cadgen\.engine xbf/([0-9]+) \(cadgen ")
_RELEASE = re.compile(r"([0-9A-Za-z.+-]{1,64})\)")
_FORMAT_DIGITS = 6
# What ``written_format`` answers for a record of cad's whose format is past the grammar.
UNKNOWN_FORMAT = "an unknown format"


def written_format(writer: str | None) -> str | None:
    """The xbf format a document's writer names (``xbf/8``), ``UNKNOWN_FORMAT`` where cad's record names one past its
    grammar, or None for another program's."""
    found = _WRITTEN.match(writer or "")
    if not found:
        return None
    return f"xbf/{found.group(1)}" if len(found.group(1)) <= _FORMAT_DIGITS else UNKNOWN_FORMAT


def unsupported(name: str, writer: str | None) -> str:
    """The one line a document cad wrote in another format is refused in, ``name`` its file's: the format found,
    the release that wrote it, the format read, and what the person can do. libcad's reader says it in the same
    words (its ``src/occt/document.cpp``, ``refuse_other_format``), which ``serve._unread`` puts after the same name,
    for every format but ``xbf/9``, the one before this, which libcad reads by its rule of one read and this engine
    upgrades (``upgraded``). An earlier format is written anew by its model's script; ``xbf/8`` is also converted
    without its script by cad 0.11's ``cad xbf export``, the last release that read it. A later format
    is a later release's. A format or a release past the record's grammar is said to be unreadable, never quoted."""
    from cad._engine.previous import FORMAT as current

    name = plain(name)
    version = written_format(writer) or "another format"
    tail = f", and this cad reads {current} alone: "
    again = f"run its model's script again to write it in {current}"
    if version == UNKNOWN_FORMAT:
        return f"{name} was written in {UNKNOWN_FORMAT} (an unreadable writer record){tail}{again}"
    found = _WRITTEN.match(writer or "")
    release = _RELEASE.match(writer, found.end()) if found else None
    by = (f" by cadgen {release.group(1)}" if release
          else " by an unnamed release (an unreadable writer record)" if found else "")
    if version != "another format" and int(version.split("/")[1]) > int(current.split("/")[1]):
        remedy = "update cad (`cad update`) to read it"
    else:
        remedy = again
        if version == "xbf/8":
            remedy += ", or convert the file with cad 0.11 (`cad xbf export OLD.xbf NEW.xbf`)"
    return f"{name} was written in {version}{by}{tail}{remedy}"


def _label_text(label: Any, guid: str) -> str | None:
    from nanocct.Standard import Standard_GUID
    from nanocct.TDataStd import TDataStd_AsciiString

    found = TDataStd_AsciiString()
    return found.Get().ToCString() if _find(label, found, Standard_GUID(guid)) else None


def _find(label: Any, attribute: Any, guid: Any) -> bool:
    # FindAttribute faults on a label without the attribute: ask IsAttribute first.
    return label.IsAttribute(guid) and label.FindAttribute(guid, attribute)


def _entry(label: Any) -> str:
    from nanocct.TCollection import TCollection_AsciiString
    from nanocct.TDF import TDF_Tool

    text = TCollection_AsciiString()
    TDF_Tool.Entry_s(label, text)
    return text.ToCString()


def _label_name(label: Any) -> str:
    from nanocct.TDataStd import TDataStd_Name

    found = TDataStd_Name()
    if _find(label, found, TDataStd_Name.GetID_s()):
        return found.Get().ToExtString()
    return ""


# OCCT's name for an occurrence its file left unnamed: the label it got (`=>[0:1:1:2]`).
_PLACEHOLDER = re.compile(r"^=>\[[0-9:]*\]$")
# ISO 10303-21's string escapes as a name can still hold them: a file that escaped its
# backslashes once too often leaves them for the reader to undo (`\\X2\\51F8\\X0\\`).
_ESCAPE = re.compile(r"\\{1,2}X2\\{1,2}((?:[0-9A-Fa-f]{4})+)\\{1,2}X0\\{1,2}|\\{1,2}X4\\{1,2}((?:[0-9A-Fa-f]{8})+)"
                     r"\\{1,2}X0\\{1,2}|\\{1,2}X\\{1,2}([0-9A-Fa-f]{2})|\\{1,2}S\\{1,2}(.)")


def step_name(text: str) -> str:
    """A name as a STEP file means it: its ``\\X2\\``/``\\X4\\`` (UTF-16, UTF-32), ``\\X\\``
    (ISO 8859-1) and ``\\S\\`` escapes decoded, and OCCT's placeholder for an unnamed
    occurrence (``=>[0:1:1:2]``) no name at all, so the product's name stands."""
    if _PLACEHOLDER.match(text):
        return ""
    if "\\" not in text:
        return text

    def decode(match: Any) -> str:
        wide, widest, byte, shifted = match.groups()
        if wide:
            return bytes.fromhex(wide).decode("utf-16-be", errors="replace")
        if widest:
            return bytes.fromhex(widest).decode("utf-32-be", errors="replace")
        if byte:
            return bytes.fromhex(byte).decode("latin-1")
        return chr(ord(shifted) + 128)

    return _ESCAPE.sub(decode, text)


def _label_color(label: Any) -> tuple | None:
    from nanocct.Quantity import Quantity_ColorRGBA
    from nanocct.XCAFDoc import XCAFDoc_ColorGen, XCAFDoc_ColorSurf, XCAFDoc_ColorTool

    # Linear RGB and alpha, as build123d's Color holds a colour.
    rgba = Quantity_ColorRGBA()
    for kind in (XCAFDoc_ColorSurf, XCAFDoc_ColorGen):
        if XCAFDoc_ColorTool.GetColor_s(label, kind, rgba):
            rgb = rgba.GetRGB()
            return (round(rgb.Red(), 6), round(rgb.Green(), 6), round(rgb.Blue(), 6), round(rgba.Alpha(), 6))
    return None


def _f32(value: float) -> float:
    """A value as the document keeps it, a 32-bit float, rounded as colours read back."""
    import struct

    return round(struct.unpack("<f", struct.pack("<f", float(value)))[0], 6)


def material_json(material: Any) -> dict[str, Any] | None:
    """Serialize native physics and native PBR data; no cadgen material model."""
    from dataclasses import fields
    from bd_materials.core import Range

    if material is None:
        return None
    physics = {}
    for field in fields(material.material):
        value = getattr(material.material, field.name)
        if isinstance(value, Range):
            value = {"min": None if math.isnan(value.min) else value.min,
                     "max": None if math.isnan(value.max) else value.max}
        physics[field.name] = value
    found = {"type": type(material.material).__name__, "material": physics, "pbr": material.pbr.to_dict()}
    process = process_json(getattr(material, "process", None))
    if process is not None:  # absent, not null, without one: a material's content key is unchanged
        found["process"] = process
    return found


def process_json(process: Any) -> dict[str, Any] | None:
    """A part's declared manufacturing process (``bd_materials.processes.AppliedProcess``): the
    route as its enum's value, and the per-part fields the dataclass holds."""
    from dataclasses import fields
    from bd_materials.processes import AppliedProcess, Process

    if process is None:
        return None
    if isinstance(process, Process):  # the deprecated bare route, assigned after construction
        process = AppliedProcess(process)
    found: dict[str, Any] = {}
    for field in fields(process):
        value = getattr(process, field.name)
        found[field.name] = value.value if isinstance(value, Process) else list(value) if isinstance(value, tuple) else value
    return found


def process_from_json(value: dict[str, Any] | None) -> Any:
    """The ``AppliedProcess`` ``process_json`` wrote, or None; only that dataclass and its enum."""
    from bd_materials.processes import AppliedProcess, Process

    if value is None:
        return None
    given = dict(value)
    route = Process(given.pop("process"))
    return AppliedProcess(route, **{key: tuple(item) if isinstance(item, list) else item for key, item in given.items()})


# A material's texture maps and their transforms: what no renderer draws yet (a part's mesh has no
# UVs), so each draws the scalar look in their place. The document keeps them whole.
TEXTURE_FIELDS = ("textures", "textureRepeat", "textureRotation", "normalizeUvs")


def scalar_pbr(pbr: dict[str, Any]) -> dict[str, Any]:
    """A structure material's ``pbr`` (``PbrProperties.to_dict``) without its texture maps and
    their transforms: the scalar look the viewer's scene, a still and a GLB draw."""
    return {key: value for key, value in pbr.items() if key not in TEXTURE_FIELDS}


def untextured(material: dict[str, Any] | None, face_materials: dict[str, Any]) -> dict[str, list[str]]:
    """The texture maps a part's materials carry (``material_json``), its own and its faces',
    by material name: what is left out where it is drawn or exported (``TEXTURE_FIELDS``)."""
    found: dict[str, set[str]] = {}
    for given in (material, *face_materials.values()):
        maps = ((given or {}).get("pbr") or {}).get("textures") or {}
        if maps:
            found.setdefault(str(given["material"].get("name") or given["pbr"].get("name") or "material"),
                             set()).update(maps)
    return {name: sorted(maps) for name, maps in sorted(found.items())}


def untextured_maps(materials: dict[str, list[str]]) -> str:
    """A part's texture maps left out (``untextured``) in words: ``ash's color and normal maps``."""
    rows = []
    for name, maps in materials.items():
        listed = maps[0] if len(maps) == 1 else f"{', '.join(maps[:-1])} and {maps[-1]}"
        rows.append(f"{name}'s {listed} map{'s' if len(maps) > 1 else ''}")
    return "; ".join(rows)


def untextured_said(part: str, materials: dict[str, list[str]], verb: str = "drawn") -> str:
    """The warning for a part's texture maps left out (``untextured``), ``verb`` what was not done."""
    return (f"{part}: {untextured_maps(materials)} not {verb}: textures are not drawn yet, so the part "
            "wears its material's scalar look")


def _with_untextured(entry: dict[str, Any]) -> dict[str, Any]:
    """A structure prototype with its texture maps left out (``untextured``) where it has any."""
    found = untextured(entry["material"], entry["faceMaterials"])
    return {**entry, "untextured": found} if found else entry


def material_key(material: Any) -> str | None:
    """A content key: FinishedMaterial and PbrProperties are mutable native objects."""
    return None if material is None else json.dumps(material_json(material), sort_keys=True, separators=(",", ":"),
                                                   allow_nan=False)


def pbr_from_json(value: dict[str, Any]) -> Any:
    """Read PbrProperties.to_dict's wire representation (rotations there are radians)."""
    from threejs_materials import PbrProperties

    found = PbrProperties.from_dict(value)
    found.texture_repeat = tuple(value["textureRepeat"]) if "textureRepeat" in value else None
    found.texture_rotation = math.degrees(value["textureRotation"]) if "textureRotation" in value else None
    found.normalize_uvs = value.get("normalizeUvs", True)
    return found


def material_from_json(value: dict[str, Any] | None) -> Any:
    """Reconstruct only known bd_materials dataclasses, never a type named by executable code."""
    if value is None:
        return None
    from bd_materials import FinishedMaterial, metals, plastics, glass, wood, paper, textile, resins
    from bd_materials.core import Range, RangeMaterial, SolidMaterial, PolymerMaterial, ArealMaterial

    classes = (RangeMaterial, SolidMaterial, PolymerMaterial, ArealMaterial, metals.MetalMaterial,
               plastics.PlasticMaterial, glass.GlassMaterial, wood.WoodMaterial, paper.PaperMaterial,
               textile.TextileMaterial, resins.ResinMaterial)
    cls = {kind.__name__: kind for kind in classes}[value["type"]]
    fields = {key: Range(math.nan if item["min"] is None else item["min"],
                         math.nan if item["max"] is None else item["max"]) if isinstance(item, dict) else item
              for key, item in value["material"].items()}
    found = FinishedMaterial(cls(**fields), pbr=pbr_from_json(value["pbr"]))
    # Provenance beside the resolved look, as the ``pbr`` setter keeps it: the look is ``pbr``'s.
    found.process = process_from_json(value.get("process"))
    return found


def _frames(value: Any, path: str) -> dict[str, tuple[float, ...]]:
    """A part's named frames (``declarations.frame``), each as 16 floats, column-major, millimetres,
    in the part's own frame."""
    if not value:
        return {}
    from cad._engine.mechanism import _numpy

    found = {}
    for name, location in sorted(value.items()):
        if not isinstance(name, str) or not hasattr(location, "wrapped"):
            raise ValueError(f"{path}: frame {name!r} is no build123d Location")
        found[name] = tuple(float(item) for item in _numpy(location).T.reshape(-1))
    return found


#: What a part declares beside its frames, by the key the structure and the label hold it under: its body's
#: name ("" for the part's own), its joints' drive limits (``{label: {"effort"?, "velocity"?, "up"?}}``, the
#: keys declared, and ``up``, how many levels above the part the node holding the joint is, where an assembly
#: holds it), the masses declared on it or above it (``[[levels above the part, grams], ...]``, the outermost
#: first: 0 is the part's own), its point masses (``{name: {"grams", "at": 16 floats column-major mm,
#: "inertia"?}}``), the nodes declared free at or above it (``[levels above the part, ...]``, the outermost
#: first) and the link names declared at or above it (``[[levels above the part, name], ...]``, the outermost
#: first).
DECLARED = ("body", "drives", "mass", "pointMasses", "free", "link")


def _nodes(state: dict[str, Any], path: str) -> tuple[tuple[int, str, Any], ...]:
    """A node's own ``free`` and ``link`` declarations (``declarations.free``, ``declarations.link``), checked,
    as (0, key, value)."""
    from cad._engine import declarations

    found: list[tuple[int, str, Any]] = []
    if state.get(declarations.FREE) is not None:
        if state[declarations.FREE] is not True:
            raise ValueError(f"{path}: free is declared True, not {state[declarations.FREE]!r}")
        found.append((0, "free", True))
    name = state.get(declarations.LINK)
    if name is not None:
        if not isinstance(name, str) or not name:
            raise ValueError(f"{path}: a link's name is a non-empty string, not {name!r}")
        found.append((0, "link", name))
    return tuple(found)


def _grams(value: Any, path: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{path}: a mass is a positive number of grams, not {value!r}")
    return float(value)


def _declared(state: dict[str, Any], path: str, masses: tuple[tuple[int, float], ...] = (),
              nodes: tuple[tuple[int, str, Any], ...] = (),
              drives: dict[str, tuple[int, Any]] | None = None) -> dict[str, Any]:
    """A part's ``DECLARED`` (``declarations.body``, ``limits``, ``mass``, ``point_mass``, ``free``, ``link``)
    as JSON holds them: a key only where it declares one.
    ``drives`` are the joints' limits declared at or above the part (``{label: (levels above it, bounds)}``),
    the part's own where None."""
    from cad._engine import declarations
    from cad._engine.mechanism import _numpy

    found: dict[str, Any] = {}
    body = state.get(declarations.BODY)
    if body is not None:
        if not isinstance(body, str):
            raise ValueError(f"{path}: a body's name is a string, not {body!r}")
        found["body"] = body
    if drives is None:
        drives = {label: (0, bounds) for label, bounds in (state.get(declarations.DRIVES) or {}).items()}
    if drives:
        # A node's limits, ``up`` levels above the part, say how far up (a part's own say nothing more).
        found["drives"] = {str(label): {**{key: float(bounds[key]) for key in declarations.DRIVE if key in bounds},
                                        **({"up": int(up)} if up else {})}
                           for label, (up, bounds) in sorted(drives.items())}
    if masses:
        found["mass"] = [[up, grams] for up, grams in masses]
    points = state.get(declarations.POINTS)
    if points:
        held: dict[str, Any] = {}
        for name, (grams, at, inertia) in sorted(points.items()):
            if not hasattr(at, "wrapped"):
                raise ValueError(f"{path}: point mass {name!r} is at no build123d Location")
            held[str(name)] = {"grams": _grams(grams, path), "at": [float(item) for item in _numpy(at).T.reshape(-1)],
                               **({"inertia": [float(item) for item in inertia]} if inertia is not None else {})}
        found["pointMasses"] = held
    floating = [up for up, key, _value in nodes if key == "free"]
    if floating:
        found["free"] = floating
    named = [[up, value] for up, key, value in nodes if key == "link"]
    if named:
        found["link"] = named
    return found


def declarations_key(frames: dict[str, Any], declared: dict[str, Any] | None = None) -> str | None:
    """What a part declares for a robot description as its label holds it (``DECLARATIONS_GUID``): JSON,
    ASCII alone, keys sorted; None for a part that declares nothing."""
    if not frames and not declared:
        return None
    return json.dumps({"frames": {name: list(values) for name, values in frames.items()},
                       **(declared or {})}, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=True)


def declarations_from(text: str | None) -> tuple[dict[str, tuple[float, ...]], dict[str, Any]]:
    """``declarations_key`` read back: the frames and the rest (``DECLARED``)."""
    if not text:
        return {}, {}
    value = json.loads(text)
    return ({name: tuple(float(item) for item in values) for name, values in (value.get("frames") or {}).items()},
            {key: value[key] for key in DECLARED if key in value})


def _label_material(label: Any) -> Any:
    """The native material a label was given, or None: its
    ``XCAFDoc_Material`` (name, description, density, and the rest of the material's record beside
    it, ``_read_extra``) and its ``XCAFDoc_VisMaterial`` (PBR), either alone too -- a STEP the engine did
    not write has no PBR, and is drawn in the label's colour."""
    from nanocct.TDataStd import TDataStd_TreeNode
    from nanocct.XCAFDoc import XCAFDoc, XCAFDoc_Material, XCAFDoc_VisMaterialTool

    from cad._engine.colors import Linear
    from bd_materials import FinishedMaterial
    from bd_materials.core import RangeMaterial
    from threejs_materials import PbrProperties

    name = description = ""
    density = None
    extra = None
    node = TDataStd_TreeNode()
    if _find(label, node, XCAFDoc.MaterialRefGUID_s()) and node.HasFather():
        physical = XCAFDoc_Material()
        held = node.Father().Label()
        if _find(held, physical, XCAFDoc_Material.GetID_s()):
            name = physical.GetName().ToCString() if physical.GetName() is not None else ""
            description = physical.GetDescription().ToCString() if physical.GetDescription() is not None else ""
            density = round(physical.GetDensity() * 1000.0, 6) or None
            extra = _read_extra(held)
    visual = XCAFDoc_VisMaterialTool.GetShapeMaterial_s(label)
    pbr = visual.PbrMaterial() if visual is not None and visual.HasPbrMaterial() else None
    ior = 1.5
    if pbr is not None:
        if not name:
            raw = visual.RawName()
            name = raw.ToCString() if raw is not None else ""
        base = pbr.BaseColor
        rgb = base.GetRGB()
        rgba = (round(rgb.Red(), 6), round(rgb.Green(), 6), round(rgb.Blue(), 6), round(base.Alpha(), 6))
        glow = visual.ConvertToCommonMaterial().EmissiveColor
        emissive = (_f32(glow.Red()), _f32(glow.Green()), _f32(glow.Blue()))
        metallic, roughness, ior = _f32(pbr.Metallic), _f32(pbr.Roughness), _f32(pbr.RefractionIndex)
    elif name:
        rgba, emissive, metallic, roughness = _label_color(label), (0.0, 0.0, 0.0), 0.0, 0.5
    else:
        return None
    if extra is not None:
        return extra
    from cad._engine.colors import linear_to_srgb

    return FinishedMaterial(RangeMaterial(name=name or "material", density=density),
                            pbr=PbrProperties.create(name or "material",
                                color=tuple(linear_to_srgb(c) for c in (rgba or DEFAULT_COLOR)[:3]),
                                opacity=(rgba or DEFAULT_COLOR)[3], metalness=metallic,
                                roughness=roughness, ior=ior, emissive=emissive))


def _prototype(index: int, label: Any, shape: Any, entry: str, loaded: Loaded) -> Prototype:
    from nanocct.NCollection import NCollection_Sequence
    from nanocct.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
    from nanocct.TopExp import TopExp
    from nanocct.NCollection import NCollection_IndexedMap
    from nanocct.TopTools import TopTools_ShapeMapHasher
    from nanocct.TopoDS import TopoDS_Shape
    from nanocct.XCAFDoc import XCAFDoc_ShapeTool

    local = shape.Located(_identity())
    # The file's key is checked against it (``_checked_keys``).
    found_key = _read_key(local, loaded.writer) if loaded.keyed else ""
    face_names: dict[int, str] = {}
    edge_names: dict[int, str] = {}
    vertex_names: dict[int, str] = {}
    vertices = None
    face_colors: dict[int, tuple] = {}
    face_materials: dict[int, Any] = {}
    part_color = _label_color(label)
    part_material = _label_material(label)
    subs = NCollection_Sequence[TDF_Label]()
    XCAFDoc_ShapeTool.GetSubShapes_s(label, subs)
    if subs.Length():
        faces = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
        TopExp.MapShapes_s(shape, TopAbs_FACE, faces)
        edges = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
        TopExp.MapShapes_s(shape, TopAbs_EDGE, edges)
        holding: list[tuple[Any, tuple]] = []  # coloured sub-shapes that hold faces: solids, shells
        held_materials: list[tuple[Any, Any]] = []
        for at in range(1, subs.Length() + 1):
            sub = subs.Value(at)
            held = XCAFDoc_ShapeTool.GetShape_s(sub)
            if held.IsNull():
                continue
            kind = held.ShapeType()
            if kind not in (TopAbs_FACE, TopAbs_EDGE, TopAbs_VERTEX):
                rgba = _label_color(sub)
                if rgba is not None:
                    holding.append((held, rgba))
                material = _label_material(sub)
                if material is not None:
                    held_materials.append((held, material))
            elif kind == TopAbs_FACE:
                ordinal = faces.FindIndex(held)
                if ordinal:
                    name = _label_name(sub)
                    if name:
                        face_names[ordinal] = name
                    color = _label_color(sub)
                    if color is not None:
                        face_colors[ordinal] = color
                    given = _label_material(sub)
                    if given is not None:
                        face_materials[ordinal] = given
            elif kind == TopAbs_EDGE:
                ordinal = edges.FindIndex(held)
                name = _label_name(sub) if ordinal else ""
                if name:
                    edge_names[ordinal] = name
            elif kind == TopAbs_VERTEX:
                if vertices is None:
                    vertices = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
                    TopExp.MapShapes_s(shape, TopAbs_VERTEX, vertices)
                ordinal = vertices.FindIndex(held)
                name = _label_name(sub) if ordinal else ""
                if name:
                    vertex_names[ordinal] = name
        if holding:
            part_color = _held_colors(faces, holding, part_color, face_colors)
        if held_materials:
            part_material = _held_materials(faces, held_materials, part_material, face_materials)
    name = step_name(_label_name(label)) if loaded.step else _label_name(label)
    frames, declared = declarations_from(_label_text(label, DECLARATIONS_GUID))
    return Prototype(index, local, name or f"part{index + 1}", part_color, found_key,
                     face_names, edge_names, face_colors, entry, part_material, face_materials,
                     vertex_names=vertex_names, frames=frames, declared=declared)



def _held_materials(faces: Any, holding: list[tuple[Any, Any]], material: Any,
                    face_materials: dict[int, Any]) -> Any:
    """Apply solid/shell material styles to faces; explicit face styles take precedence."""
    from nanocct.TopAbs import TopAbs_FACE
    from nanocct.TopExp import TopExp
    from nanocct.NCollection import NCollection_IndexedMap
    from nanocct.TopTools import TopTools_ShapeMapHasher
    from nanocct.TopoDS import TopoDS_Shape

    held = []
    for shape, given in holding:
        inner = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
        TopExp.MapShapes_s(shape, TopAbs_FACE, inner)
        held.append((inner, int(shape.ShapeType()), given))
    by_face: dict[int, Any] = {}
    for inner, _kind, given in sorted(held, key=lambda item: (-item[0].Extent(), item[1])):
        for at in range(1, inner.Extent() + 1):
            ordinal = faces.FindIndex(inner.FindKey(at))
            if ordinal:
                by_face[ordinal] = given
    if len(by_face) == faces.Extent() and len({material_key(value) for value in by_face.values()}) == 1:
        appearance = next(iter(by_face.values()))
        if material is not None:
            from bd_materials import FinishedMaterial
            return FinishedMaterial(material.material, pbr=appearance.pbr)
        return appearance
    key = material_key(material)
    for ordinal, given in by_face.items():
        if ordinal not in face_materials and material_key(given) != key:
            face_materials[ordinal] = given
    return material

def _held_colors(faces: Any, holding: list[tuple[Any, tuple]], color: tuple | None,
                 face_colors: dict[int, tuple]) -> tuple | None:
    """A part's colour, and its faces' (into ``face_colors``), where its file colours the solids or
    shells that hold its faces: a STEP styles a representation item (``STYLED_ITEM``), and a part of
    several solids is one ``MANIFOLD_SOLID_BREP`` each, styled each, which the XCAF reader puts on
    sub-shape labels of the part and none on the part. Each face takes the colour of the innermost
    coloured shape holding it, under its own. One colour over every face is the part's colour;
    else each face so coloured, and not the part's colour, is a painted face."""
    from nanocct.TopAbs import TopAbs_FACE
    from nanocct.TopExp import TopExp
    from nanocct.NCollection import NCollection_IndexedMap
    from nanocct.TopTools import TopTools_ShapeMapHasher
    from nanocct.TopoDS import TopoDS_Shape

    held = []
    for shape, rgba in holding:
        inner = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
        TopExp.MapShapes_s(shape, TopAbs_FACE, inner)
        held.append((inner, int(shape.ShapeType()), rgba))
    given: dict[int, tuple] = {}
    # The outermost first, so an inner shape's colour is the one a face keeps (a shell inside its
    # solid holds as many faces: a shell comes after a solid in the kernel's order of kinds).
    for inner, _kind, rgba in sorted(held, key=lambda item: (-item[0].Extent(), item[1])):
        for at in range(1, inner.Extent() + 1):
            ordinal = faces.FindIndex(inner.FindKey(at))
            if ordinal:
                given[ordinal] = rgba
    if len(given) == faces.Extent() and len(set(given.values())) == 1:
        return next(iter(given.values()))
    for ordinal, rgba in given.items():
        if ordinal not in face_colors and rgba != color:
            face_colors[ordinal] = rgba
    return color


def _matrix(location: Any) -> list[float]:
    transform = location.Transformation()
    value = transform.Value
    rows = [[value(row, column) for column in (1, 2, 3, 4)] for row in (1, 2, 3)] + [[0.0, 0.0, 0.0, 1.0]]
    return [rows[row][column] for column in range(4) for row in range(4)]


_LOADED: dict[Path, Loaded] = {}


def load(path: Path, digest: str | None = None) -> Loaded:
    """The document at ``path``, read once and held while its file stays as it was: a changed file (its state as a
    ``stat`` finds it, ``ids.stamp``, or its size) is read again. So is one whose bytes' ``digest``, where the caller
    has it, is not the one the held document was read under: a file rewritten in place at its size and time, which on
    Windows no ``stat`` shows."""
    path = Path(path).resolve()
    stat = path.stat()
    found = _LOADED.get(path)
    from cad._engine.ids import stamp

    if (found is not None and found.version == (stamp(stat), stat.st_size)
            and (digest is None or digest == found.digest)):
        return found
    found = _LOADED[path] = Loaded(path)
    found.digest = digest
    return found
