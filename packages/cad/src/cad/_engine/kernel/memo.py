"""The kernel memo: one interception layer at build123d's topology layer, and what
it remembers, in the worker's memory for the worker's life.

Installed in the worker before a model runs, idempotently, the layer
patches every kernel construction build123d's topology modules offer -- primitives,
booleans, fillets and chamfers, sweeps and lofts, faces and wires, copies and moves,
``clean``, ``split``, ``project_faces``, the constructors that build a
face from wires, a wire from edges, a shell from faces, a solid from a shell and a
compound from shapes, a sheet metal reference shell sewn or cut and its unfold (the flat
pattern and its face map, ``_Unfolding``), a bend's strip of the blank rolled onto its cylinder
(``_FUNCTION_TARGETS``), a face's development and a flat shape written onto a surface through a
flat frame (``uv_face``, ``UVFrame``), and the file importers -- so that every call made from a
model's own code inside a run (``run()``) is seen once, at the boundary.
Builder-mode wrappers are not patched: their inner topology calls are the ones seen.
Each call seen is a **feature** for naming (``trace``), whatever the memo does with
it. The OCCT makers a model may run itself past build123d -- a shape fix, a unify, a
fillet, a transform, a copy (``_MAKER_TARGETS``) -- are handed to it as this layer's
subclasses, each run of one an operation (``_maker_class``) and a feature
(``_MAKER_FEATURES``), and a
file the engine reads for a model (``wrap_function``: ``read_step``, ``read_xbf``,
``read_mesh``) is an operation keyed by the file's bytes.

build123d's importers (``import_step``, ``import_brep``, ``import_stl``) are operations keyed by
the file's bytes as the engine's readers are: the body that calls one holds the file to its bytes
(its ``checks``), and is kept and replayed while they are the same.

**Reads past the engine.** The readers a model may drive itself (``_READER_TARGETS``: OCCT's,
patched in place on their classes, and build123d's ``Mesher.read``) read their file in C or C++,
where the audit hook on Python's ``open`` hears nothing, and make what no key names. A body that
calls one is not kept (``_bypassed``): it runs on every build, and the build names the call and
the file (``_Run.bypassed``). The file is one of its inputs all the same, held to its bytes as a
file it opened itself is, so its closure keeps a key: a restart with nothing changed takes its
document, and one after the file changed builds it.

**Keys.** A call is keyed by its operation, every setting it runs with, its
canonical parameters and the keys of the shapes it was given. The settings are what
the parameters do not say: what a boolean's OCC operation object was set to before
the call (its fuzzy value and glue mode by build123d, the non-destructive mode by
this layer, below), the class-wide ``SkipClean``, and the font file a text reads, by
its bytes as an imported file is. A shape's key is where it came from: the memo key
of the operation that made its ``TShape`` (the registry, pointer to key) and its
position among the shapes that call returned, or, for a sub-shape, its ancestor's
key with its kind and its index in the ancestor's ``TopExp`` map; with the shape's
own location and orientation, the attributes an operation may copy from it (label,
colour, ``for_construction``, its material, the face colours and materials a model
painted; a compound's constructor leaves the materials out, which it does not hold)
and the keys of its children; and with the effects (below) every operation so far has had on it. A shape cast
afresh from a compound -- what iterating one hands back, as build123d's intersection
and ``unwrap`` do -- has no ancestor to name it by; when a root holds its TShape
(``_SUBS``) it is keyed as that root's sub-shape, by its kind and its ordinal among the
root's sub-shapes of that kind (``_held``). A shape no operation of this process made
has no key, and a call given one runs uncached. An empty shape (``bd.Sketch()``, what
build123d's ``+`` sums onto) holds no geometry: it is keyed by its class, and is no input. The n-th call with one key in a
model's body is its own entry (``scope``), so two identical constructions in one body
are two objects, as in plain Python; and the body's ordinals are its own, the same
whether it runs as a build's root or as a child and whatever the build ran before it
-- another model reading the same file or making the same box. The model's name is
part of the entry's key, so two bodies never share an object.

**Hits.** A hit requires the key and, for every shape input, the very ``TShape``
the entry was computed with, and returns the SAME Python objects the first run made,
restored to a snapshot taken when the operation returned: ``label``, ``_color``,
``topo_parent``, ``joints`` and each joint's own state (what it is connected to, the values it
was connected at), anytree parent and children, every other object field,
and ``wrapped``'s TShape, location and orientation. Nothing is reconstructed and
nothing is copied: pointer identity holds along every chain of hits, and every miss
makes its downstream miss, since a fresh result is a new TShape. A constructor cannot
return another object, so its hit hands the first run's ``TopoDS`` to the kernel
helper the constructor calls, and the object the model just made wraps that TShape.

**Effects.** The kernel modifies its INPUTS: an extrusion clears its profile's
``Free`` flag and appends curve representations to the profile's edges. A boolean
does not: the layer sets every boolean it sees non-destructive (``BOPAlgo_Options``),
so the kernel copies the sub-shapes it would change and shares the rest, and what it
left alone keeps its identity in the result. A destructive boolean writes into the
edges it leaves on a plane their curve on that plane (a p-curve); a non-destructive
one writes none, so every later query (a fillet makes thousands) would project it
again: each boolean writes it into the edges it made, and no other
(``_store_pcurves``), as it returns. What an operation does is captured as each
sub-shape's state -- kind, tolerance, the seven flags, how many representations it
holds, an edge's parametric flags -- read after the operation and compared with the
state before it. A compound's constructor changes nothing of an input but its own
``Free`` flag: its capture reads each input's own state alone (``_capture``'s
``top``), and its hit, as any hit, costs the rows later operations left on what it
made (``_reset``), so an assembly's compound costs its children's count, not their
sub-shapes'. A change is a sparse delta per sub-shape,
noted in a ledger, and the ledger indexes each row at the roots whose reset may undo
it (``_rowed``): a hit replays the delta on the input as it was given, and a hit of a
shape's maker undoes every delta applied to it since it returned, reading that index,
so a hit costs the rows later operations left on its result, not the result's size --
a moved copy of an imported assembly is handed back without walking its sub-shapes. A
change no delta expresses makes the input's maker forget its entry. A call that fails is
accounted for alike (``_failing``): a fillet the kernel cannot make may already have raised
the tolerances of the solid it was asked of, and a hit of that solid's maker undoes it.

**Placements.** build123d places a shape without copying it -- ``moved``, ``located`` and
``copy.copy`` are a new object on the SAME TShape (``Shape._placed``, noted here:
``_noting_placement``) -- and its deep copy is this layer's (``_sharing``): new objects of
the same classes, each a new handle on the same TShape, never ``BRepBuilderAPI_Copy``. So a
placement registers nothing of its own, its key is its source's with its location, and a part
placed ten times is one B-rep. A maker that changes what it is given in place (``_IN_PLACE``) is handed a
copy of a placed shape (``_unshared``, ``copied_on_write``); a unify that fails on a shape holding
one TShape at two places is made again on a copy, each place its own (``_one_place``,
``copied_apart``). A file read again in one build
from the same site shares the first read's decode (``_read_again``, ``shared_reads``).

**Registration.** A result's shapes are registered under the entry that made them, and
every sub-shape below a root names the first root registered holding it (``_SUBS``):
what a foreign wrapper embeds, and where a ledger row is indexed. The walk stops at a
shape a root already holds, so registering a container of registered parts costs its
direct children, not the parts' sub-shapes.

**Queries.** A query answers a question of shapes and makes nothing of them: a bounding
box, a validity check, a volume, an area, a length, a centre, inertia, a distance, a point
test (build123d's: ``_QUERY_TARGETS``), and the OCCT analyses a model may run itself past
build123d -- ``BRepAlgoAPI_Check``, ``BRepCheck_Analyzer``, ``BRepExtrema_DistShapeShape``
(``_ANALYSES``, each the layer's subclass, ``_analysis_class``). It is no operation and no
feature, but a model asks it of the same unchanged shapes on every build, and one BOP check
of a big casting costs seconds. Its answer is a plain value -- a bool, a number, a point, a
box's corners, a tuple or list of them (``_kept``) -- and a function of the shapes it reads
and its settings alone (each target says why). So a query is keyed by its name, the class it
is asked of, the memo key of every shape it reads -- the operation that made its TShape and
the effects applied to it since, its location and orientation, never its label or colour
(``_query_shape``, ``_query_handle``) -- and every argument and setting that can change its
answer; its answer is kept on the first shape's record (``_Made.answers``), for as long as
the memo holds that shape, and handed back, as a new object, when the same key is asked of
the very same TShapes (``_ask``, ``_analyse``). A query of a shape no operation made, or
with an argument no key names, runs and keeps nothing; with the memo off every query runs.
Its own kernel calls are cad's, so a run's trace is the same whether it was answered or
ran. An OCCT analysis the memo answered has not run: anything asked of it but the answers
kept runs it first, as it was given then (``_materialize``).

**Bodies.** A model's body is one coarse entry above its calls (``body``): keyed by the
bytes it is made of -- the source its caller names, the files it read, by their bytes -- it
is not called when they are what they were in its last run in this process. Its run is
replayed instead (``_replay``): every entry it hit or made reset and bound to this run as a
hit binds it, every feature it recorded recorded again in the same order with what it was
given and returned then, every body it called replayed in turn, and its result handed back
as it returned it -- the same live objects. The trace is the one a run of the body would
leave, so the names of what a caller makes of it compose as if it had run, and a skipped
body makes no call, so its caller's ordinals are what they would be. A body that ran a call
plain, or whose entries are gone, runs.

**Motions.** A function motion's function is sampled after its body returned (``listened``):
the files it opens are heard as a body's are, held to their bytes, and are the model's inputs
(``MotionReads``), so a document is not taken while one of them changed.

**Warnings.** build123d warns with a ``stacklevel`` that names its caller, which, for a call
this layer wraps, is this layer's frame. Its modules' ``warnings`` is ``_Warnings``: a warning
that would name a frame of the engine's names the model's line instead (``warn_explicit`` with
the first model frame's file, line and module), and every other passes on as it would.

**History.** While a call from the model's code runs, the OCCT makers it runs record
what they were given and what they made (``history``), and right after it the call's
history is composed from them. The feature carries it, and so does the entry: a hit
hands the feature the miss's history too, and runs no maker; the names the trace
gives are the same either way.

The memo lives in this process's memory for the life of the process and holds what
the last ``RUNS_KEPT`` builds used (``_sweep``): a build is a scan of every call the
model makes, so a bound by count would evict, on a model larger than the bound, each
entry just before the next build asks for it. A build is one program's pass over the
models it builds (``_mark``): a script building more models than ``RUNS_KEPT`` (a robot
and its links) is one build, so each model's next run finds what this one used, and a
program building a model again in one pass begins another. Nothing of it is ever written anywhere,
and a new process computes everything. ``CAD_ENGINE_MEMO=0`` turns hits off and nothing else.
"""

from __future__ import annotations

import array
import contextlib
import enum
import functools
import hashlib
import importlib
import inspect
import itertools
import json
import numbers
import os
import struct
import sys
import threading
import time
import types
import warnings
import weakref
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Iterator

from nanocct.BRep import BRep_TEdge, BRep_TFace, BRep_TVertex
from nanocct.TopAbs import TopAbs_COMPOUND, TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
from nanocct.TopExp import TopExp
from nanocct.TopoDS import TopoDS_Compound
from nanocct.NCollection import NCollection_IndexedMap
from nanocct.TopTools import TopTools_ShapeMapHasher

from cad._engine.build import BuildError
from cad._engine.kernel.bounds import box_limits

from cad._engine.kernel import history as kernel_history
from cad._engine.kernel import trace as kernel_trace
from cad._engine.kernel.trace import Trace

__all__ = ["BUILD123D", "CAPACITY", "RUNS_KEPT", "UnsupportedBuild123d", "clear", "enabled", "install", "listened",
           "motion_reads", "run", "stats", "uninstall", "wrap_function"]

# The build123d line this layer's tables are written for: what it patches and reads by position are that
# line's, and a minor release is free to rename or reorder them (``cad[build123d]`` pins it, a test holds
# the two together). Any other line is refused before anything is patched (``_supported``). Before a line is
# released, build123d's main says the version after the last release (``0.14.1.dev94`` before 0.15.0): a
# development build of a patch past the line before is this line's.
BUILD123D = (0, 15)


class UnsupportedBuild123d(BuildError):
    """The environment a model runs in holds a build123d of another line than ``BUILD123D``: one installed
    beside cad by hand, which its pin did not decide. Its message says which, and the command that puts
    the pinned one back: a build that cannot run, answered in that line by its type (``worker.main``)."""

# What a build keeps: every entry and key the last RUNS_KEPT outermost runs used, so an
# edit, its revert and a second edit in between all find the first run's steps. The
# counts below are a safety far past any model's size, never the working bound.
RUNS_KEPT = 4
CAPACITY = 1 << 21
_SUB_MAPS = 1024
_KEYS = 1 << 24

_LOCK = threading.RLock()
_LOCAL = threading.local()
_MEMO: "OrderedDict[tuple[int, int], _Entry]" = OrderedDict()
_REGISTRY: dict[Any, "_Made"] = {}
_LEDGER: dict[Any, list["_Row"]] = {}
_KEY_IDS: "OrderedDict[tuple, int]" = OrderedDict()
_KEY_IDS_NEXT = itertools.count(1)
# The outermost runs so far; each leaves a marker in the LRU order of the memo and of the
# key table, behind which everything it touched is moved (``_sweep``).
_GENERATIONS = itertools.count(1)
_MARKS: list[int] = []
# The pass the last marker began: its program's run and the models it has built so far.
_PASS: dict[str, Any] = {"program": None, "models": set()}
_MAPS: "OrderedDict[tuple[int, int], tuple[Any, Any]]" = OrderedDict()
# A root's sub-shapes of one kind, TShape to its first ordinal (``_held``), for the roots a
# model keeps casting shapes out of.
_ORDINALS: "OrderedDict[tuple[Any, int], dict]" = OrderedDict()
_STATS = {"hits": 0, "misses": 0, "unkeyable": 0, "unreplayable": 0, "errors": 0, "tainted": 0,
          "bodies_run": 0, "bodies_skipped": 0, "copied_on_write": 0, "copied_apart": 0, "shared_reads": 0, "queries_answered": 0,
          "queries_run": 0}
_RUN_IDS = itertools.count(1)
_EFFECT_IDS = itertools.count(1)
# Every row applied takes the next stamp: a maker's reset undoes the rows applied
# after it returned (its ``born`` stamp) by runs before this one.
_SEQUENCE = itertools.count(1)
_installed = False
_EDGE, _VERTEX, _FACE, _COMPOUND = int(TopAbs_EDGE), int(TopAbs_VERTEX), int(TopAbs_FACE), int(TopAbs_COMPOUND)
# The attribute a model's painted face colours live in (``cad._engine.paint``).
FACE_COLORS = "xbf_face_colors"
FACE_MATERIALS = "xbf_face_materials"
CONFIGURATIONS = "xbf_configurations"  # an assembly's mechanism states by name (``mechanism.mechanism_state``)
COUPLINGS = "xbf_couplings"  # and its couplings by name (``mechanism.gear_pair`` and its two siblings)
ANIMATIONS = "xbf_animations"  # and its animations by name (``animations.animation``): plain values


class _Unkeyable(Exception):
    """This call cannot be keyed or its result cannot be kept: it runs plain."""


def enabled() -> bool:
    return os.environ.get("CAD_ENGINE_MEMO", "1").strip() != "0"


# --- what is patched ----------------------------------------------------------------------
#
# (class, attribute, op label), enumerated from build123d 0.15.0's topology modules.
# A classmethod's label is prefixed with the class it is called on; ``_bool_op``'s
# label is the boolean it runs (cut, fuse, common, section, split), as is that of
# ``_bool_op_list``, the boolean an intersection runs, which hands back its pieces; a
# constructor's is its class.

_INSTANCE_TARGETS = (
    ("Shape", "_bool_op", "bool_op"),
    ("Shape", "_bool_op_list", "bool_op_list"),
    ("Shape", "clean", "clean"),
    ("Shape", "located", "located"),
    ("Shape", "moved", "moved"),
    ("Shape", "mirror", "mirror"),
    ("Shape", "rotate", "rotate"),
    ("Shape", "scale", "scale"),
    ("Shape", "translate", "translate"),
    ("Shape", "transform_shape", "transform_shape"),
    ("Shape", "transform_geometry", "transform_geometry"),
    ("Shape", "transformed", "transformed"),
    ("Shape", "project_faces", "project_faces"),
    ("Shape", "split", "split"),
    ("Shape", "__copy__", "copy"),
    ("Shape", "__deepcopy__", "deepcopy"),
    ("Mixin3D", "chamfer", "chamfer"),
    ("Mixin3D", "fillet", "fillet"),
    ("Mixin3D", "hollow", "hollow"),
    ("Mixin3D", "offset_3d", "offset_3d"),
    ("Mixin3D", "dprism", "dprism"),
    ("Mixin3D", "max_fillet", "max_fillet"),
    ("Solid", "draft", "draft"),
    ("Mixin2D", "offset", "offset"),
    ("Mixin2D", "split_by_perimeter", "split_by_perimeter"),
    ("Face", "chamfer_2d", "chamfer_2d"),
    ("Face", "fillet_2d", "fillet_2d"),
    ("Face", "make_holes", "make_holes"),
    ("Face", "offset_2d", "offset_2d"),
    ("Face", "uv_face", "uv_face"),  # a property: the face's outline in its surface's parameters, a planar face
    ("Face", "uv_face_with_map", "uv_face_with_map"),  # the same, with each edge of the face beside its image
    ("Face", "project_to_shape", "project_to_shape"),
    ("Face", "without_holes", "without_holes"),
    ("Solid", "without_holes", "without_holes"),
    ("Mixin1D", "offset_2d", "offset_2d"),
    ("Mixin1D", "perpendicular_line", "perpendicular_line"),
    ("Mixin1D", "project", "project"),
    ("Wire", "chamfer_2d", "chamfer_2d"),
    ("Wire", "fillet_2d", "fillet_2d"),
    ("Wire", "fix_degenerate_edges", "fix_degenerate_edges"),
    ("Wire", "project_to_shape", "project_to_shape"),
    ("Wire", "stitch", "stitch"),
    ("Wire", "trim", "trim"),
    ("Edge", "trim", "trim"),
    ("Edge", "trim_to_length", "trim_to_length"),
    ("Edge", "project_to_shape", "project_to_shape"),
    ("Edge", "reversed", "reversed"),
    ("Edge", "close", "close"),
    # A sheet's: a reference shell trimmed by cutters, and developed into its flat pattern (``_Unfolding``).
    ("Shell", "_cut_sheet", "cut_sheet"),
    ("Shell", "unfold", "unfold"),
    # A flat face written onto a face's surface through a flat frame (``UVFrame``: a miter's or a relief's cut
    # put back on a bend), keyed by the frame's face, its map and tolerance (``_normalize``).
    ("UVFrame", "write_face", "write_face"),
    ("UVFrame", "write_wire", "write_wire"),
    ("UVFrame", "write_edge", "write_edge"),
    ("UVFrame", "punch", "punch"),
    ("UVFrame", "lift", "lift"),
)
_CLASSMETHOD_TARGETS = tuple(
    (cls, name, name)
    for cls, names in (
        ("Solid", ("extrude", "extrude_linear_with_rotation", "extrude_taper", "extrude_until",
                   "from_bounding_box", "loft", "make_box", "make_cone", "make_cylinder", "make_loft",
                   "make_sphere", "make_torus", "make_wedge", "revolve", "sweep", "sweep_multi", "thicken")),
        ("Face", ("extrude", "make_bezier_surface", "make_gordon_surface", "make_rect",
                  "make_surface", "make_surface_from_array_of_points", "make_surface_from_curves",
                  "make_surface_patch", "revolve", "sew_faces", "sweep", "sweep_multi")),
        ("Shell", ("extrude", "loft", "make_loft", "revolve", "sweep", "sweep_multi")),
        ("Wire", ("combine", "extrude", "make_circle", "make_convex_hull", "make_ellipse", "make_polygon", "make_rect")),
        ("Edge", ("extrude", "make_bezier", "make_circle", "make_ellipse", "make_helix", "make_hyperbola",
                  "make_line", "make_mid_way", "make_parabola", "make_spline", "make_bspline",
                  "make_spline_approx", "make_tangent_arc", "make_three_point_arc")),
        ("Compound", ("extrude", "make_text", "make_triad")),
    )
    for name in names
) + (
    # Where every sheet operation (``flange``, ``hem``, ``bend``, a ``BuildSheet``'s material) sews its faces
    # into the reference shell, past build123d's own sewing helper.
    ("Shell", "_make_sheet", "make_sheet"),
)
# A constructor and the kernel helper it calls for the shape it builds: on a
# hit the helper hands back the first run's TopoDS instead of building one.
# ``Compound`` builds its container on every attachment of children, so its hit
# lets the constructor run and then takes the first run's container; so does a
# ``Vertex`` made from coordinates, which calls no helper -- keyed, so what a model
# makes of a point (a placed vertex) is keyed too.
_CONSTRUCTOR_TARGETS = (("Face", "face"), ("Wire", "wire"), ("Shell", "shell"), ("Solid", "solid"), ("Compound", None),
                        ("Vertex", None))
_HELPER_TARGETS = (
    ("two_d", "_make_topods_face_from_wires", "face"),
    ("two_d", "_sew_topods_faces", "shell"),
    ("two_d", "_make_topods_shell", "shell"),
    ("two_d", "_make_topods_face_on_surface", "face"),
)
_HELPER_CLASSMETHODS = (("Wire", "_make_wire", "wire"), ("Solid", "_make_solid", "solid"))
# Functions of build123d's operations that make a shape from no topology call, patched in their modules: a
# bend's strip of the blank rolled onto the bend's cylinder, a surface built in OCCT (``bend``, ``jog``, and a
# ``flange`` set back from its edge), keyed by the strip and every value that places and sizes the roll.
_FUNCTION_TARGETS = (("build123d.operations_sheet", "_wrap_strip", "wrap_strip"),)
_IMPORTER_TARGETS = ("import_step", "import_brep", "import_stl")
# Operations whose first argument is a file, keyed by the file's bytes: the importers,
# and the engine's own readers (``wrap_function``: ``read_step``, ``read_xbf``, ``read_mesh``).
_FILE_OPS = {"import_step", "import_brep", "import_stl", "read_step", "read_xbf", "read_mesh"}
# Readers past the engine's (see the module), patched in place on their classes: (module,
# class, method, whether it is static). XSControl_Reader's is IGES's readers' too, and
# RWMesh_CafReader's glTF's and OBJ's; ``Mesher.read`` is build123d's 3MF and STL reader (lib3mf).
_READER_TARGETS = (
    ("nanocct.STEPControl", "STEPControl_Reader", "ReadFile", False),
    ("nanocct.STEPCAFControl", "STEPCAFControl_Reader", "ReadFile", False),
    ("nanocct.STEPCAFControl", "STEPCAFControl_Reader", "Perform", False),
    ("nanocct.XSControl", "XSControl_Reader", "ReadFile", False),
    ("nanocct.IGESCAFControl", "IGESCAFControl_Reader", "Perform", False),
    ("nanocct.RWStl", "RWStl", "ReadFile_s", True),
    ("nanocct.RWStl", "RWStl", "ReadAscii_s", True),
    ("nanocct.RWStl", "RWStl", "ReadBinary_s", True),
    ("nanocct.StlAPI", "StlAPI", "Read_s", True),
    ("nanocct.StlAPI", "StlAPI_Reader", "Read", False),
    ("nanocct.BRepTools", "BRepTools", "Read_s", True),
    ("nanocct.BinTools", "BinTools", "Read_s", True),
    ("nanocct.RWMesh", "RWMesh_CafReader", "Perform", False),
    ("build123d.mesher", "Mesher", "read", False),
)
_BOOLEAN_LABELS = ("bool_op", "bool_op_list")
_BOOLEANS = {"BRepAlgoAPI_Cut": "cut", "BRepAlgoAPI_Fuse": "fuse", "BRepAlgoAPI_Common": "common",
             "BRepAlgoAPI_Section": "section", "BRepAlgoAPI_Splitter": "split"}
# OCCT makers a model may run itself, past build123d (``_maker_class``): (module, class,
# the method that runs it -- None where its constructor does --, the constructor
# arguments that make one that has not run, by position, where its constructor runs it,
# whether ``Shape()`` runs it when it has not run, and the setters whose arguments its
# key names).
_MAKER_TARGETS = (
    ("nanocct.ShapeFix", "ShapeFix_Shape", "Perform", (), False, ("SetPrecision", "SetMinTolerance", "SetMaxTolerance")),
    ("nanocct.ShapeUpgrade", "ShapeUpgrade_UnifySameDomain", "Build", (), False,
     ("SetLinearTolerance", "SetAngularTolerance", "AllowInternalEdges", "SetSafeInputMode", "KeepShape")),
    # The kernel's add-on of OCCT's unify, which build123d runs (and its conversion hands models):
    # OCCT's, with two of its defects worked around, and no setter but ``AllowInternalEdges``.
    ("nanocct.AddOns.ShapeClean", "ShapeUpgrade_UnifySameDomain", "Build", (), False, ("AllowInternalEdges",)),
    ("nanocct.BRepFilletAPI", "BRepFilletAPI_MakeFillet", "Build", (), True, ("Add", "SetParams", "SetContinuity")),
    ("nanocct.BRepBuilderAPI", "BRepBuilderAPI_Transform", None, (1,), True, ()),
    ("nanocct.BRepBuilderAPI", "BRepBuilderAPI_GTransform", None, (1,), True, ()),
    ("nanocct.BRepBuilderAPI", "BRepBuilderAPI_Copy", None, (), True, ()),
)
# Every one of them is a feature when the model runs it, as a build123d call is, by the operation
# its name spells: a shape placed, copied, fixed, unified or filleted past build123d is named.
_MAKER_FEATURES = {"BRepBuilderAPI_Transform": "transform", "BRepBuilderAPI_GTransform": "gtransform",
                   "BRepBuilderAPI_Copy": "copy", "ShapeFix_Shape": "fix", "ShapeUpgrade_UnifySameDomain": "unify",
                   "BRepFilletAPI_MakeFillet": "fillet"}


def _supported(build123d: Any) -> None:
    """``UnsupportedBuild123d`` where ``build123d`` is of another line than ``BUILD123D``, in one line that
    names it and the command that installs cad's pin in this environment (``sys.prefix``: uv takes an
    environment's folder); nothing where its version is not said."""
    import re

    found = str(getattr(build123d, "__version__", "") or "")
    line = re.match(r"(\d+)\.(\d+)(?:\.(\d+)\.dev)?", found)
    major, minor = BUILD123D
    if line is None or (int(line[1]), int(line[2])) == BUILD123D:
        return
    if line[3] is not None and int(line[3]) > 0 and (int(line[1]), int(line[2]) + 1) == BUILD123D:
        return  # main, ahead of the line before: the line not yet released
    raise UnsupportedBuild123d(
        f"build123d {found} is installed where this model runs ({sys.prefix}), and cad runs models on "
        f"build123d {major}.{minor} alone: run `uv pip install --python \"{sys.prefix}\" "
        f"\"build123d>={major}.{minor},<{major}.{minor + 1}\"` to put back the build123d cad pins")


def install() -> bool:
    """Patch the topology layer, once per process. Returns installed-now. A build123d of
    another line than ``BUILD123D`` is refused first (``_supported``), and a target the
    line no longer has is an error: the table is this version's."""
    global _installed
    with _LOCK:
        if _installed:
            return False
        import build123d

        _supported(build123d)
        from build123d import importers, topology
        from build123d.topology import two_d

        for cls_name, attr, label in _INSTANCE_TARGETS:
            _patch(getattr(topology, cls_name), attr, label, "instance")
        for cls_name, attr, label in _CLASSMETHOD_TARGETS:
            _patch(getattr(topology, cls_name), attr, label, "classmethod")
        if not getattr(topology.Shape._placed, "__kernel_memo__", False):
            topology.Shape._placed = _noting_placement(topology.Shape._placed)
        for cls_name, _slot in _CONSTRUCTOR_TARGETS:
            _patch(getattr(topology, cls_name), "__init__", cls_name, "constructor")
        for module_name, attr, slot in _HELPER_TARGETS:
            module = {"two_d": two_d}[module_name]
            function = getattr(module, attr)
            if not getattr(function, "__kernel_memo__", False):
                setattr(module, attr, _helper(slot, function))
        for cls_name, attr, slot in _HELPER_CLASSMETHODS:
            cls = getattr(topology, cls_name)
            static = inspect.getattr_static(cls, attr)
            if not getattr(static.__func__, "__kernel_memo__", False):
                setattr(cls, attr, classmethod(_helper(slot, static.__func__)))
        for module_name, attr, label in _FUNCTION_TARGETS:
            module = importlib.import_module(module_name)
            function = getattr(module, attr)
            if not getattr(function, "__kernel_memo__", False):
                setattr(module, attr, _wrap(label, function, "function"))
        for name in _IMPORTER_TARGETS:
            original = getattr(importers, name)
            if getattr(original, "__kernel_memo__", False):
                continue
            wrapped = _wrap(name, original, "function")
            setattr(importers, name, wrapped)
            if getattr(build123d, name, None) is original:
                setattr(build123d, name, wrapped)
        for cls_name, attr in _QUERY_TARGETS:
            cls = getattr(topology, cls_name)
            if attr not in cls.__dict__:
                raise TypeError(f"{cls_name}.{attr} is not {cls_name}'s own")
            static = cls.__dict__[attr]
            if isinstance(static, property):
                if not getattr(static.fget, "__kernel_memo__", False):
                    setattr(cls, attr, property(_query(f"{cls_name}.{attr}", static.fget), static.fset, static.fdel))
            elif not inspect.isfunction(static):
                raise TypeError(f"{cls_name}.{attr} is neither a property nor a plain method")
            elif not getattr(static, "__kernel_memo__", False):
                setattr(cls, attr, _query(f"{cls_name}.{attr}", static))
        kernel_history.install()
        # What each attach does to the part it moves, for the harvest's check that a child stands where it
        # was built at its joint's zero, and whether a joint's part was mirrored (``mechanism.watch``):
        # installed, as the memo is, before a body runs.
        from cad._engine import mechanism

        mechanism.watch()
        # build123d's booleans and ``clean`` unify through the class its topology module imported:
        # the one-place class (``_one_place``), as a model's own unify is.
        from build123d.topology import shape_core

        unify = shape_core.ShapeUpgrade_UnifySameDomain
        if not getattr(unify, "__kernel_one_place__", False):
            shape_core.ShapeUpgrade_UnifySameDomain = _one_place(unify)
        # After the history's classes are placed, which these subclass: build123d keeps the
        # (history's) classes it imported, and a model importing one now is handed the memo's.
        for module_name, class_name, perform, idle, builds, setters in _MAKER_TARGETS:
            module = importlib.import_module(module_name)
            original = getattr(module, class_name)
            if not getattr(original, "__kernel_memo__", False):
                made = _one_place(original) if class_name == "ShapeUpgrade_UnifySameDomain" else original
                setattr(module, class_name, _maker_class(made, perform, idle, builds, setters))
        for spec in _ANALYSES:
            module = importlib.import_module(spec.module)
            if not getattr(getattr(module, spec.name), "__kernel_memo__", False):
                setattr(module, spec.name, _analysis_class(spec))
        for module_name, class_name, method, static in _READER_TARGETS:
            cls = getattr(importlib.import_module(module_name), class_name)
            if method not in cls.__dict__:
                raise TypeError(f"{class_name}.{method} is not {class_name}'s own")
            found = inspect.getattr_static(cls, method)
            # A static method in OCP's class dict was a staticmethod; nanocct's is the bound function itself.
            original = found.__func__ if static and isinstance(found, staticmethod) else found
            if not getattr(original, "__kernel_memo__", False):
                owner = "OCCT's" if module_name.startswith("nanocct.") else "build123d's"
                hooked = _reader(f"{owner} {class_name}.{method}", original, static)
                setattr(cls, method, staticmethod(hooked) if static else hooked)
        for module in list(sys.modules.values()):
            if getattr(module, "__name__", "").startswith("build123d") and getattr(module, "warnings", None) is warnings:
                module.warnings = _WARNINGS
        _audit_reads()
        _installed = True
        return True


class _Warnings:
    """``warnings`` as build123d's modules see it: ``warn`` attributes a warning whose
    ``stacklevel`` lands in an engine frame (a call this layer wraps) to the first frame of the
    model's code outside it, by its file and line; the rest is the ``warnings`` module."""

    def __getattr__(self, name: str) -> Any:
        return getattr(warnings, name)

    def warn(self, message: Any, category: Any = None, stacklevel: int = 1, source: Any = None, **options: Any) -> None:
        frame = sys._getframe(1)
        for _level in range(stacklevel - 1):
            if frame.f_back is None:
                break
            frame = frame.f_back
        model = frame if _engine_file(frame.f_code.co_filename) else None
        while model is not None and kernel_trace._classify(model.f_code.co_filename) != "model":
            model = model.f_back
        if model is None:
            warnings.warn(message, category, stacklevel + 1, source, **options)
            return
        if isinstance(message, Warning):
            category = type(message)
        named = model.f_globals
        warnings.warn_explicit(message, category or UserWarning, model.f_code.co_filename, model.f_lineno,
                               module=named.get("__name__"), registry=named.setdefault("__warningregistry__", {}),
                               module_globals=named, source=source)


_WARNINGS = _Warnings()


@functools.lru_cache(maxsize=4096)
def _engine_file(filename: str) -> bool:
    try:
        return kernel_trace._ENGINE in Path(filename).resolve().parents
    except (OSError, RuntimeError, ValueError):
        return False


# --- files a body opens itself --------------------------------------------------------------

_AUDITING = False
# What a file that reads no more answers, equal to no digest (``_hold_reads``).
_MOVED = object()


def _audit_reads() -> None:
    """Hear every file a model body opens, the working folder it reads (``_hear_working_folder``), the programs
    it starts (``_hear_starts``) and the threads (``_hear_threads``), once per process (an audit hook stays)."""
    global _AUDITING
    if not _AUDITING:
        import sys

        sys.addaudithook(_audited)
        _hear_working_folder()
        _hear_starts()
        _hear_threads()
        _AUDITING = True


# ``os.getcwd`` as Python made it, which the engine asks (``_working_folder``): its reading is not a model's.
_GETCWD = os.getcwd


def _hear_working_folder() -> None:
    """Hear the working folder read (``_cwd_read``), which no audit event says: ``os.getcwd`` and ``os.getcwdb``, and
    on Windows the call ``os.path.abspath`` makes a relative path absolute by, each called through a function that
    says so first. ``os.path.abspath`` and ``realpath``, and ``pathlib``'s ``cwd``, ``absolute`` and ``resolve``, ask
    them as they run, of a relative path; on Windows before Python 3.13 ``realpath`` (and so ``resolve``) asks
    ``os.getcwd`` first, whatever the path, which is no reading of the folder where the path is anchored
    (``_path_asked``)."""
    def heard(ask: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(ask)
        def asked() -> Any:
            _cwd_read()
            return ask()
        return asked

    os.getcwd, os.getcwdb = heard(os.getcwd), heard(os.getcwdb)
    full = getattr(os.path, "_getfullpathname", None)
    if full is not None:
        @functools.wraps(full)
        def resolved(path: Any) -> Any:
            try:
                relative = not _anchored(os.fsdecode(path))
            except (TypeError, ValueError):
                relative = False
            if relative:
                _cwd_read()
            return full(path)

        setattr(os.path, "_getfullpathname", resolved)


@functools.lru_cache(maxsize=4096)
def _whose(filename: str) -> str | None:
    """Whose code a frame of ``filename`` runs, for a read of the working folder (``_cwd_read``): ``"model"`` for
    first-party source, ``"engine"`` for the engine's own -- not the functions a model calls
    (``kernel_trace._API``), which count as a library does --, None for the rest: a library's, Python's, code
    with no file."""
    if kernel_trace.first_party_file(filename):
        return "model"
    if not filename or filename.startswith("<"):
        return None
    try:
        path = Path(filename).resolve()
    except (OSError, RuntimeError, ValueError):
        return None
    return "engine" if kernel_trace._ENGINE in path.parents and path not in kernel_trace._API else None


def _cwd_read() -> None:
    """The working folder read, heard: by a body's code, or a library's it called, while the body runs, the body is
    held to it as one that opened a file by a relative path is (``_relative_named``); by the script's load, the
    load (``_load_relative``). A name made absolute against the working folder before it is opened
    (``Path("cfg.json").resolve()``, ``Path.cwd() / "cfg.json"``, ``os.path.abspath("cfg.json")``) names that
    folder's file as the relative name does. The engine's own reading is not the model's: the innermost frame of
    first-party code or the engine's (``_whose``) says whose it is. Nor is a library module's as it loads, under the
    import system (``multiprocessing.process`` keeps the folder it began in): the process keeps the module, so only
    the first build to import it reads the folder, and no build after it could be held to it alike. On a
    thread the model's code started, it is read for what the thread works for (``_working_for``): the body running
    in its run, or its load; on any other while something builds, where the model's code asked (``_borrowed``), for
    whatever builds."""
    if getattr(_LOCAL, "hashing", False) or getattr(_LOCAL, "cwd", False):
        return
    log = getattr(_LOCAL, "sampling", None)
    state = getattr(_LOCAL, "run", None)
    held: list | None = None  # what a thread other than a build's own works for
    own = True  # whether a library's code asking is the model's: not on a thread no model code started
    if log is None and state is None:
        lent = _lent() if _THREADS else None
        if lent is None:
            lent, own = _ANY_BUILD, False
        held = _working_for(lent)
        if not held:
            return
    elif log is None:
        if state is None or state.depth:
            return
        if state.bodies:
            log = state.bodies[-1]
        elif state.loaded_in is not None:
            return
    if log is not None and log.relative:
        return
    _LOCAL.cwd = True
    try:
        frame = sys._getframe(2)  # what asked: past this function and the one it was asked through
        if _path_asked(frame):
            return
        while frame is not None:
            if str(frame.f_globals.get("__name__", "")).partition(".")[0] in ("importlib", "zipimport"):
                return  # a library's module as it loads
            whose = _whose(frame.f_code.co_filename)
            if whose == "engine":
                return
            if whose == "model":
                break
            frame = frame.f_back
        if frame is None and not own:
            return
        if held is not None:
            for found in held:
                body = _innermost(found)
                if body is not None:
                    _relative_named(body)
                elif isinstance(found, _Run):
                    _load_relative(found)
        elif log is None:
            _load_relative(state)
        else:
            _relative_named(log)
    except Exception:  # noqa: BLE001 - hearing the working folder read never fails the read
        return
    finally:
        _LOCAL.cwd = False


def _path_asked(frame: Any) -> bool:
    """Whether the working folder was asked by a function of ``os.path`` on its way to a path it was given that the
    folder does not change: its ``path``, as it stands, anchored (``_anchored``). Those functions ask it to make that
    path absolute, mostly only where it is relative; Windows' ``realpath`` before Python 3.13 asks first, whatever
    the path, so ``Path(__file__).resolve()`` reads no folder."""
    if frame.f_globals.get("__name__") not in ("ntpath", "posixpath"):
        return False
    path = frame.f_locals.get("path")
    try:
        return path is not None and _anchored(os.fsdecode(path))
    except (TypeError, ValueError):
        return False


# The bits of an ``os.open`` flag that say how it opens its file: ``O_ACCMODE`` where the system names it (POSIX),
# the three modes' own where it does not (Windows, whose ``os`` has none).
_ACCESS = getattr(os, "O_ACCMODE", os.O_RDONLY | os.O_WRONLY | os.O_RDWR)


def _audited(event: str, args: tuple) -> None:
    """What a body takes in while it runs, heard: a file it opens for reading, a folder it lists
    (``_listing_heard``), and code it executes.

    An ``open`` for reading of a file none of the engine's readers keys -- not one a patched
    call reads (those run deeper than the body), not Python's own (a ``.pyc``, a file of the
    standard library or an installed package): the body read it itself, so the file is one of
    its inputs. A regular file is noted with the digest of its bytes as it was opened, or as
    missing (a body may try a file and go on without it), and is held to its bytes when the
    body returns (``_ReadInput``); anything else -- a pipe, a socket, a device -- has no bytes
    to hold, and the body is no longer retained: it always runs, and the build reports why
    (``unread``). An open for writing is an output: not heard. A first-party ``.py`` is heard
    the same where the model's own code asked for it (``_model_asked``: ``runpy.run_path``, an
    ``exec`` of its text), and is code the body loads (``_BodyLog.code``).

    An ``exec`` of a code object compiled from a first-party file -- an import that runs a
    module, ``runpy``, a loader driven by hand -- is code the body loads too (``_exec_heard``).

    A program started, or another process connected to, leaves the body with no key (``_start_heard``).

    A file named by a relative path holds the body to the working folder it began in as well
    (``_relative_named``): run from another folder, the same name is another file.

    A thread the model's code started (``_thread_heard``) is heard too, and the model's code on any other thread while
    something builds (``_borrowed``): what it takes in leaves the body it works for, or the load, with no key
    (``_thread_took``).

    A file opened to write, by whatever code, while a build runs: the build hashes it at every ask from then on
    (``_unhold``)."""
    if event in _THREAD_STARTS:
        _thread_heard(args)
        return
    if event == "socket.connect" and _paired():
        return
    if event == "_winapi.CreateProcess" and _popened():
        return
    if (event in _THREAD_HEARD and (_THREADS or _BUILDING) and getattr(_LOCAL, "run", None) is None
            and getattr(_LOCAL, "sampling", None) is None and not getattr(_LOCAL, "hashing", False)):
        _borrowed(event, args)
    if event == "exec":
        _exec_heard(args)
        return
    if event in ("os.listdir", "os.scandir"):
        _listing_heard(args)
        return
    if event in _STARTS:
        _start_heard(event, args)
        return
    if event != "open" or getattr(_LOCAL, "hashing", False):
        return
    if _DIGESTS:
        _unhold(args)
    # A motion's function being sampled (``listened``) reads for its samples, whatever runs.
    log = getattr(_LOCAL, "sampling", None)
    state = getattr(_LOCAL, "run", None)
    if log is None and (state is None or state.depth or not state.bodies):
        return
    code = False
    try:
        path, mode = args[0], args[1]
        if isinstance(path, int):
            return
        if mode is None:
            flags = args[2] if len(args) > 2 and isinstance(args[2], int) else 0
            if flags & _ACCESS == os.O_WRONLY:
                return
        elif "r" not in mode and "+" not in mode:
            return
        name = os.fsdecode(path)
        if name.endswith(".pyc") or _library_file(name):
            return
        if name.endswith(".py"):
            if not _model_asked():
                return
            code = True
    except Exception:  # noqa: BLE001 - an audit hook never fails the open it hears
        return
    path = os.path.abspath(name)
    if log is None:
        log = state.bodies[-1]
    if not _anchored(name):
        _relative_named(log)
    if code:
        log.code[path] = None
    if path in log.reads:
        return
    _note_read(log, path)


_VERDICTS = functools.lru_cache(maxsize=4096)(kernel_trace._classify)


def _model_asked(otherwise: bool = False) -> bool:
    """Whether the open being heard is the model's own: the innermost frame on the stack that is
    neither a library's nor Python's is first-party, with none of ``linecache`` on the way. The
    engine reads a model's sources to key them, and a traceback, a warning or ``inspect.getsource``
    reads one to show a line of it: neither is the model loading code. With no such frame,
    ``otherwise``: on a thread the model started, its own (``_thread_took``)."""
    frame = sys._getframe(2)
    while frame is not None:
        filename = frame.f_code.co_filename
        if filename.endswith("linecache.py"):
            return False
        verdict = _VERDICTS(filename)
        if verdict != "other":
            return verdict == "model"
        frame = frame.f_back
    return otherwise


def _exec_heard(args: tuple) -> None:
    """Code of a first-party file executed while a body runs (an ``exec`` audit event: the import
    system's, ``runpy``'s, the model's own): the file is code the body loads (``_BodyLog.code``)."""
    log = getattr(_LOCAL, "sampling", None)
    if log is None:
        state = getattr(_LOCAL, "run", None)
        if state is None or not state.bodies:
            return
        log = state.bodies[-1]
    try:
        code = args[0]
        if isinstance(code, types.CodeType) and kernel_trace.first_party_file(code.co_filename):
            log.code[os.path.abspath(code.co_filename)] = None
    except Exception:  # noqa: BLE001 - an audit hook never fails what it hears
        return


def _listing_heard(args: tuple) -> None:
    """A folder listed (an ``os.listdir`` or ``os.scandir`` audit event: ``glob``, ``Path.glob``, ``Path.iterdir`` and
    ``os.walk`` list through them), heard. By a body's code, or a library's it called, while the body runs (or a
    motion's function as it is sampled): the folder is one of the body's inputs, noted by what a listing of it shows
    now (``_listing``) and held to that when the body returns (``_hold_reads``), so a file added to it, removed or
    renamed runs the body. By the script's load: one of the load's (``_Run.listing``), which a body held to the files
    the load read is held to as well (``model.BuildContext.loads``). Not a library's folder, not one listed by a
    descriptor (a folder opened is heard as its open), and not one the engine or the import system lists
    (``_listed_by_model``). Named by a relative path, it holds the body, or the load, to the working folder as a
    relative open does."""
    if getattr(_LOCAL, "hashing", False):
        return
    log = getattr(_LOCAL, "sampling", None)
    state = getattr(_LOCAL, "run", None)
    if log is None and (state is None or state.depth):
        return
    try:
        path = "." if not args or args[0] is None else args[0]
        if isinstance(path, int) or not _listed_by_model():
            return
        name = os.fsdecode(path)
        if _library_file(name):
            return
    except Exception:  # noqa: BLE001 - an audit hook never fails the listing it hears
        return
    folder = os.path.abspath(name)
    if log is None and state.bodies:
        log = state.bodies[-1]
    if log is None:
        if not _anchored(name):
            _load_relative(state)
        if folder not in state.listing:
            state.listing[folder] = _listing(folder)
        return
    if not _anchored(name):
        _relative_named(log)
    if folder not in log.listed:
        log.listed[folder] = _listing(folder)


def _listed_by_model(otherwise: bool = False) -> bool:
    """Whether the folder listing being heard is the model's: the innermost frame of first-party code or the engine's
    (``_whose``) is first-party, with no frame of the import system before it. Python's finders list a folder of the
    module search path to find a module, when they choose to, and ``importlib.metadata`` lists them for what is
    installed: a module a body imports is code it loads (``_BodyLog.code``), never a folder it read. With no such
    frame, ``otherwise``: on a thread the model started, its own (``_thread_took``)."""
    frame = sys._getframe(1)
    while frame is not None and frame.f_globals.get("__name__") == __name__:  # what listed: past the hearing
        frame = frame.f_back
    while frame is not None:
        if str(frame.f_globals.get("__name__", "")).partition(".")[0] in ("importlib", "zipimport"):
            return False
        whose = _whose(frame.f_code.co_filename)
        if whose is not None:
            return whose == "model"
        frame = frame.f_back
    return otherwise


# The audit events that say another process is started -- by ``subprocess`` (``os.popen`` too), ``os.system``,
# ``os.posix_spawn``, ``os.spawn*`` (a fork, outside Windows), a fork (``multiprocessing``'s, ``pty``'s),
# ``multiprocessing``'s spawn and fork server (``_posixsubprocess.fork_exec``, ``_hear_starts``), Windows'
# ``CreateProcess`` and ``os.startfile`` -- or connected to (``socket.connect``: a server, and the fork server
# ``multiprocessing`` starts each child by once it runs).
_STARTS = frozenset({"subprocess.Popen", "_posixsubprocess.fork_exec", "os.system", "os.posix_spawn", "os.spawn",
                     "os.fork", "os.forkpty", "os.startfile", "os.startfile/2", "_winapi.CreateProcess",
                     "socket.connect"})


def _hear_starts() -> None:
    """Hear the processes ``multiprocessing`` starts by spawn and its fork server where no audit event says so:
    before Python 3.14 ``_posixsubprocess.fork_exec`` raises none, so its call says so first, as 3.14's own does
    (``subprocess`` says each of its own, ``subprocess.Popen``)."""
    if sys.version_info >= (3, 14):
        return
    try:
        import _posixsubprocess
    except ImportError:  # Windows: ``_winapi.CreateProcess`` says each
        return
    start = _posixsubprocess.fork_exec

    @functools.wraps(start)
    def started(*args: Any, **kwargs: Any) -> Any:
        if len(args) > 1:
            _start_heard("_posixsubprocess.fork_exec", (args[1], args[0]))  # the event's: executables, arguments
        return start(*args, **kwargs)

    _posixsubprocess.fork_exec = started


def _start_heard(event: str, args: tuple) -> None:
    """Another process started or connected to (``_STARTS``), heard. By a body's code, or a library's it called,
    while the body runs (or a motion's function as it is sampled): what the body takes from it -- what a program
    read, what it answered, a file it wrote -- is in no file the body's key holds, so the body is neither retained
    nor keyed: it runs on every build, and the build says why (``_BodyLog.started``). By the script's load: the
    load's (``_Run.starting``), which leaves a body held to what the load read with no key (``model.BuildContext
    .loads``). Not the engine's own: one a patched call starts (the process the STEP reader parses a file in, keyed by
    the file, runs deeper than the body), nor one its code starts (``_started_by_model``)."""
    if getattr(_LOCAL, "hashing", False):
        return
    log = getattr(_LOCAL, "sampling", None)
    state = getattr(_LOCAL, "run", None)
    if log is None and (state is None or state.depth):
        return
    try:
        if not _started_by_model():
            return
    except Exception:  # noqa: BLE001 - an audit hook never fails what it hears
        return
    said = _start_told(event, args)
    if log is None and state.bodies:
        log = state.bodies[-1]
    if log is None:
        state.starting.append(said)
        return
    log.retainable = log.keyed = False
    log.started.append(said)


def _paired() -> bool:
    """Whether the ``socket.connect`` being heard is ``socket.socketpair``'s own: where the system makes no socket pair
    (Windows), Python makes one by connecting a socket to one it listens on, in this process (``asyncio``'s event loop
    makes one to wake itself), which is no other process. Any other connect, ``socket.create_connection``'s among them,
    is one (``_STARTS``)."""
    try:
        frame = sys._getframe(1)
        while frame is not None and frame.f_globals.get("__name__") == __name__:  # past the hearing
            frame = frame.f_back
        return (frame is not None and frame.f_globals.get("__name__") == "socket"
                and frame.f_code.co_name in ("_fallback_socketpair", "socketpair"))
    except Exception:  # noqa: BLE001 - an audit hook never fails what it hears
        return False


def _popened() -> bool:
    """Whether the ``_winapi.CreateProcess`` being heard is ``subprocess``'s own call (Windows), whose
    ``subprocess.Popen`` said the program first, and by its name: one start, said once. Any other caller's
    (``multiprocessing``'s) is said by this event alone (``_start_said``)."""
    try:
        frame = sys._getframe(1)
        while frame is not None and frame.f_globals.get("__name__") == __name__:  # past the hearing
            frame = frame.f_back
        return frame is not None and frame.f_globals.get("__name__") == "subprocess"
    except Exception:  # noqa: BLE001 - an audit hook never fails what it hears
        return False


def _started_by_model(otherwise: bool = False) -> bool:
    """Whether what is being heard -- a process started or connected to, a thread started, a file read through a
    reader -- is the model's doing: the innermost frame of first-party code or the engine's (``_whose``) is
    first-party. With no such frame, ``otherwise``: on a thread the model started (a pool's handed a library's
    function), its own."""
    frame = sys._getframe(1)
    while frame is not None and frame.f_globals.get("__name__") == __name__:  # past the hearing, and a call said here
        frame = frame.f_back
    while frame is not None:
        whose = _whose(frame.f_code.co_filename)
        if whose is not None:
            return whose == "model"
        frame = frame.f_back
    return otherwise


def _start_said(event: str, args: tuple) -> str:
    """A start (``_STARTS``) as the build says it (``build``): the program by its name, or what was connected to.
    ``_winapi.CreateProcess`` by its application alone: the Pythons released so far hand its event the command
    line's object where its text is expected, which reads as no program's name."""
    if event == "socket.connect":
        address = args[1]
        if isinstance(address, tuple):  # (host, port, ...)
            address = ":".join(str(part) for part in address[:2])
        return f"connects to {os.fsdecode(address) if isinstance(address, bytes) else address}"
    if event in ("os.fork", "os.forkpty"):
        return "forks its process"
    if event == "os.system" or (event == "subprocess.Popen" and not args[0]
                                and isinstance(args[1], (str, bytes))):  # a command line
        line = os.fsdecode(args[0] if event == "os.system" else args[1]).strip()
        program = line[1:].partition('"')[0] if line.startswith('"') else line.partition(" ")[0]
    elif event == "_winapi.CreateProcess":
        program = args[0] or ""
    else:
        program = args[1] if event == "os.spawn" else args[0] or args[1]
        if isinstance(program, (list, tuple)):
            program = program[0] if program else ""
        program = os.fsdecode(program)
    return f"starts {os.path.basename(program.rstrip('/' + os.sep)) or 'a program'}"


# Why no key holds what a body took in from another process, or on another thread, said after what it did (the build
# ends each: "so it runs on every build").
_FROM_A_PROCESS = ": what another process gives it is in no file its key holds"
_NO_KEY_HOLDS = ": no key holds what another thread takes in"
_ON_A_THREAD = " on another thread" + _NO_KEY_HOLDS


def _start_told(event: str, args: tuple) -> str:
    """A start (``_STARTS``) as the build says it, with why it leaves a body no key."""
    try:
        said = _start_said(event, args)
    except Exception:  # noqa: BLE001 - said plainly where its arguments say no more
        said = "connects to another process" if event == "socket.connect" else "starts a program"
    return said + _FROM_A_PROCESS


# The audit events that say a thread is started: ``threading``'s (``_thread.start_joinable_thread`` from Python 3.13,
# ``_thread.start_new_thread`` before), and ``_thread.start_new_thread`` called itself. Python raises the latter only
# from 3.12: before that the call says so itself (``_hear_threads``).
_THREAD_STARTS = frozenset({"_thread.start_new_thread", "_thread.start_joinable_thread"})
# What a thread the model started is heard taking in (``_thread_took``).
_THREAD_HEARD = frozenset({"open", "exec", "os.listdir", "os.scandir"}) | _STARTS
# The threads the model's code started (``_thread_heard``), each with what it was started for: the run it was started
# in, by a weak reference (a pool's threads may outlive it), the log of the motion's function being sampled, or
# ``_ANY_BUILD`` (started while nothing built). What it works for as it takes something in: ``_working_for``.
_THREADS: "weakref.WeakKeyDictionary[threading.Thread, Any]" = weakref.WeakKeyDictionary()
# What builds in this process now, by id: each run (``run``), nested ones too, and each motion's function being
# sampled (``listened``).
_BUILDING: dict[int, Any] = {}
# What a thread started while nothing built works for: whatever builds as it takes something in (``_working_for``).
_ANY_BUILD = object()


def _hear_threads() -> None:
    """Hear a thread started where no audit event says so: before Python 3.12 ``_thread.start_new_thread`` raises
    none, so its call says so first, as 3.12's own does -- by ``threading``'s name for it too, which it bound as it
    loaded and starts every ``Thread`` by."""
    if sys.version_info >= (3, 12):
        return
    import _thread

    start = _thread.start_new_thread

    @functools.wraps(start)
    def started(*args: Any, **kwargs: Any) -> Any:
        if args:
            try:
                _thread_heard(args)
            except Exception:  # noqa: BLE001 - hearing a thread started never fails its start
                pass
        return start(*args, **kwargs)

    for module, name in ((_thread, "start_new_thread"), (_thread, "start_new"), (threading, "_start_new_thread")):
        if getattr(module, name, None) is start:
            setattr(module, name, started)


def _thread_heard(args: tuple) -> None:
    """A thread started (``_THREAD_STARTS``), heard. By the model's code, or a library's it called
    (``_started_by_model``) -- while a body runs, as the script loads, as a motion's function is sampled, on a thread
    the model started, or while nothing builds (a program's own code, between its builds) --, the thread is the
    model's (``_THREADS``), and what it takes in is heard (``_thread_took``) for what it works for then
    (``_working_for``). The engine's own threads are no model's: what they read is never a body's input. A thread
    started past ``threading``, by ``_thread.start_new_thread`` itself, is known by no name to hear it by: the body
    that started it, or the load, has no key."""
    if getattr(_LOCAL, "hashing", False):
        return
    lent: Any = getattr(_LOCAL, "sampling", None)
    borrowed = False  # started on a thread the model started
    if lent is None:
        state = getattr(_LOCAL, "run", None)
        if state is not None:
            if state.depth:
                return
            lent = weakref.ref(state)
        elif (lent := _lent()) is not None:
            borrowed = True
        else:
            lent = _ANY_BUILD
    try:
        if not _started_by_model(otherwise=borrowed):
            return
    except Exception:  # noqa: BLE001 - an audit hook never fails what it hears
        return
    try:
        thread = getattr(args[0], "__self__", None) if args else None
        if isinstance(thread, threading.Thread):
            _THREADS[thread] = lent
            return
    except Exception:  # noqa: BLE001 - a thread that cannot be told apart is heard by no name either
        pass
    _took(lent, "starts a thread past threading" + _NO_KEY_HOLDS)


def _lent() -> Any:
    """What this thread was started for (``_THREADS``), where the model's code started it; None for any other
    thread."""
    try:
        return _THREADS.get(threading.current_thread())
    except Exception:  # noqa: BLE001 - asked as an audit hook hears, which never fails what it hears
        return None


def _working_for(lent: Any) -> list:
    """What a thread the model's code started (``lent``, what it was started for: ``_THREADS``), or the model's code
    on any other thread (``_ANY_BUILD``: ``_borrowed``), works for as it takes something in: the run, or the motion's
    function being sampled, it was started in while that still builds, with the runs nested in it; else everything
    building in the process now (``_BUILDING``). A thread a library keeps -- a pool its module made once, which a
    worker keeps with the module from one build to the next -- outlives the build that started it, and the next build
    hands it its work; one build runs at a time in a worker, but a nested run, or a program's builds on threads of
    their own, build beside it, and each is held. While nothing builds, nothing: what such a thread takes in then
    is no body's (**Body retention**)."""
    found = lent() if isinstance(lent, weakref.ref) else lent
    building = list(_BUILDING.values())
    if found is None or _BUILDING.get(id(found)) is not found:
        return building
    held = []
    for each in building:
        outer = each
        while outer is not None and outer is not found:
            outer = getattr(outer, "previous", None)
        if outer is found:
            held.append(each)
    return held


def _innermost(found: Any) -> "_BodyLog | None":
    """The log a thread working for ``found`` (``_working_for``) takes in for: the motion's function being sampled, or
    the innermost body running in the run; None while no body runs, as the script loads."""
    if not isinstance(found, _Run):
        return found
    try:
        return found.bodies[-1]
    except IndexError:
        return None


def _took(lent: Any, took: str) -> None:
    """What a thread the model started took in (``took``, as the build says it), which no key holds: the engine cannot
    tell which body's result it went to. For each it works for (``_working_for``): the body running innermost as it
    took it in has no key, and its callers with it; while no body runs, as the script loads, the load
    (``_Run.starting``), which leaves a body held to it no key (``_hold_code``); or the motion's function being
    sampled."""
    for found in _working_for(lent):
        log = _innermost(found)
        if log is None:
            if took not in found.starting:
                found.starting.append(took)
            continue
        log.retainable = log.keyed = False
        if took not in log.started:  # a thread may read one file many times
            log.started.append(took)


def _borrowed(event: str, args: tuple) -> None:
    """What a thread other than a build's own took in (``_audited``): on a thread the model's code started, heard
    (``_thread_took``); on any other while something builds, where the model's code asked for it (``_started_by_model``:
    a body's own function handed to a library's pool whose thread no model code started), heard for whatever builds
    now. A library's own code on such a thread is none of the model's: the engine cannot tell it from a thread of its
    own, or of a library's, that reads for itself (**Body retention**)."""
    lent = _lent()
    if lent is not None:
        _thread_took(lent, event, args)
        return
    if not _BUILDING:
        return
    try:
        if not _started_by_model():
            return
    except Exception:  # noqa: BLE001 - an audit hook never fails what it hears
        return
    _thread_took(_ANY_BUILD, event, args, otherwise=False)


def _thread_took(lent: Any, event: str, args: tuple, otherwise: bool = True) -> None:
    """What a thread the model's code started took in (``_THREADS``), heard as a body's own taking would be
    (``_audited``): a file it opened to read -- not Python's own, not a library's --, a folder it listed -- not the
    import system's, nor the engine's (``_listed_by_model``) --, a program it started or a process it connected to,
    each leaves what the thread works for (``_working_for``) with no key (``_took``); code of a first-party file it ran
    is code that body loads (``_BodyLog.code``), as a body's own is. Within a patched call too, which runs plain on
    such a thread. ``otherwise``: whether a library's code on it is the model's, as on a thread the model started
    (``_borrowed``)."""
    try:
        if event == "exec":
            code = args[0]
            if isinstance(code, types.CodeType) and kernel_trace.first_party_file(code.co_filename):
                for found in _working_for(lent):
                    log = _innermost(found)
                    if log is not None:
                        log.code[os.path.abspath(code.co_filename)] = None
            return
        if event in _STARTS:
            if _started_by_model(otherwise=otherwise):
                _took(lent, _start_told(event, args))
            return
        path = "." if not args or args[0] is None else args[0]
        if isinstance(path, int):
            return
        name = os.fsdecode(path)
        if event != "open":
            if _listed_by_model(otherwise=otherwise) and not _library_file(name):
                _took(lent, f"lists {os.path.abspath(name)}" + _ON_A_THREAD)
            return
        mode = args[1]
        if mode is None:
            flags = args[2] if len(args) > 2 and isinstance(args[2], int) else 0
            if flags & _ACCESS == os.O_WRONLY:
                return
        elif "r" not in mode and "+" not in mode:
            return
        if name.endswith(".pyc") or _library_file(name):
            return
        if name.endswith(".py"):
            if _model_asked(otherwise=otherwise):
                for found in _working_for(lent):
                    log = _innermost(found)
                    if log is not None:
                        log.code[os.path.abspath(name)] = None
            return
        _took(lent, f"reads {os.path.abspath(name)}" + _ON_A_THREAD)
    except Exception:  # noqa: BLE001 - an audit hook never fails what it hears
        return


def _thread_read(values: tuple, kwargs: dict) -> None:
    """A file read through a reader given ``values`` and ``kwargs`` -- the engine's, build123d's importers, one past
    them (``_READER_TARGETS``) -- on a thread the model's code started, or by the model's code on any other while
    something builds (``_borrowed``), where the reader runs plain: no key holds it (``_took``)."""
    lent = _lent()
    otherwise = lent is not None
    if lent is None:
        if not _BUILDING:
            return
        lent = _ANY_BUILD
    try:
        if not _started_by_model(otherwise=otherwise):
            return
        path = _named_path(values, kwargs)
    except Exception:  # noqa: BLE001 - a reader never fails for what it is heard as
        path = None
    _took(lent, f"reads {os.path.abspath(path) if path else 'a file'}" + _ON_A_THREAD)


def loaded_code(path: str) -> None:
    """A first-party module compiled from its source (``build``'s loader): while a body runs, code
    it loads."""
    log = getattr(_LOCAL, "sampling", None)
    if log is None:
        state = getattr(_LOCAL, "run", None)
        if state is None or not state.bodies:
            return
        log = state.bodies[-1]
    log.code[os.path.abspath(path)] = None


def _hold_code(log: "_BodyLog", closing: Callable[[list[str]], list] | None) -> None:
    """When a body returns: the code it is made of beyond what its key says, asked of its caller
    (``closing``, given the first-party files whose code it loaded while it ran: ``model.BuildContext.loads``)
    -- each file with the digest of the bytes its code was compiled from, held as a file the body
    read is; a file whose code ran from bytes nobody read here (``None``) leaves the body with no
    key: it always runs, and the build says why (``unsourced``). And where it is held to what the
    script's load read: each file of it so, each folder the load listed (a ``_ListInput``) as one the
    body listed, and the working folder the load's relative names resolved in (no path); a process the
    load started or connected to, or what a thread it started took in (a ``_LoadStarted``), leaves it no key, as
    one the body started does."""
    if closing is None:
        return
    try:
        held = closing(list(log.code))
    except Exception:  # noqa: BLE001 - what cannot be closed over is not keyed
        log.retainable = log.keyed = False
        return
    for path, digest in held:
        if path is None:  # the working folder the load's relative paths resolved against (``BuildContext.loads``)
            _hold(log, [(_FOLDER, digest)])
            continue
        if isinstance(path, _ListInput):  # a folder the load listed, held as one the body listed is
            log.listed.setdefault(path.path, digest)
            continue
        if isinstance(path, _LoadStarted):  # what the load took from another process, or thread, no key holds
            log.retainable = log.keyed = False
            log.started.append(f"is held to its script's load, which {path.said}")
            continue
        if path in log.reads:
            continue
        if digest is None:
            log.retainable = log.keyed = False
            log.unsourced.append(path)
        else:
            log.reads[path] = digest


def _note_read(log: "_BodyLog", path: str) -> None:
    """A file a body is about to read, noted in its log as it is now: the digest of its bytes,
    ``None`` for one that is missing; what is no regular file, or cannot be read, has no bytes to
    hold (``unread``)."""
    import stat as stat_module

    try:
        found = os.stat(path)
    except FileNotFoundError:
        log.reads[path] = None
        return
    except OSError:
        found = None
    if found is not None and stat_module.S_ISREG(found.st_mode):
        try:
            log.reads[path] = _digest(path, found)
            return
        except _Unkeyable:
            pass
    log.retainable = log.keyed = False
    log.unread.append(path)


class _ReadInput:
    """A file a body read itself (``_audited``), held to its bytes: the SHA-256 of the bytes it
    had while the body ran, or ``None`` for a file the body found missing. Called on the next
    build (``_replayable``) it answers the digest of the file's bytes now, hashed again each build
    (``_digest``): a file's size and times say nothing of its bytes from one build to the next (two
    saves of one length inside one tick of a coarse filesystem clock, a copy that keeps its times),
    and the closure hashes it each build too (``previous.again``), so the two never answer one
    question differently."""

    __slots__ = ("path", "digest")

    def __init__(self, path: str, digest: str | None) -> None:
        self.path, self.digest = path, digest

    def __call__(self) -> str | None:
        import stat as stat_module

        try:
            found = os.stat(self.path)
        except FileNotFoundError:
            return None
        if not stat_module.S_ISREG(found.st_mode):
            raise _Unkeyable(f"{self.path} is no longer a regular file")
        return _digest(self.path, found)


class _ListInput:
    """A folder a body listed itself (``_listing_heard``), or the script's load did, held to what a listing of it
    shows (``_listing``). Called on the next build, a listing of it now: a file added to it, removed or renamed, or one
    become a folder, runs the body."""

    __slots__ = ("path",)

    def __init__(self, path: str) -> None:
        self.path = path

    def __call__(self) -> str | None:
        return _listing(self.path)


ListInput = _ListInput


class _LoadStarted:
    """A process the script's load started or connected to (``_start_heard``), or what a thread it started took in
    (``_took``), as the build says it: a row of what a body held to the load is made of
    (``model.BuildContext.loads``), which leaves it no key (``_hold_code``)."""

    __slots__ = ("said",)

    def __init__(self, said: str) -> None:
        self.said = said


LoadStarted = _LoadStarted


def _listing(path: str) -> str | None:
    """What a listing of a folder shows, as the SHA-256 of its names, sorted, each with what it names: a folder, a file
    or anything else, through a link or not (``os.walk``, a glob's ``**`` and ``Path.is_file`` tell them apart). None
    for a path that is not there; one there that lists no names (a file) by why. The engine's own listing, never a
    body's (``_listing_heard``)."""
    previous = getattr(_LOCAL, "hashing", False)
    _LOCAL.hashing = True
    try:
        with os.scandir(path) as entries:
            found: list = sorted((entry.name, _kind(entry)) for entry in entries)
    except FileNotFoundError:
        return None
    except OSError as error:  # a body that listed it was refused alike
        found = [type(error).__name__]
    finally:
        _LOCAL.hashing = previous
    return hashlib.sha256(json.dumps(found, ensure_ascii=True).encode()).hexdigest()


def _kind(entry: os.DirEntry) -> str:
    """What a folder's entry names, as its listing holds it (``_listing``)."""
    try:
        kind = "folder" if entry.is_dir() else "file" if entry.is_file() else "other"
        return f"{kind} link" if entry.is_symlink() else kind
    except OSError:
        return "other"


def _working_folder() -> str | None:
    """The process's working folder now, or None where it has none (removed under it): the engine's own question,
    never heard as a model's (``_cwd_read``)."""
    try:
        return _GETCWD()
    except OSError:
        return None


def _anchored(name: str) -> bool:
    """Whether a path names one file from any working folder: absolute, and on Windows with its drive or share too
    (``\\x`` names a file on the working folder's drive, as ``C:x`` one in that drive's working folder does)."""
    return os.path.isabs(name) and (os.sep == "/" or bool(os.path.splitdrive(name)[0]))


class _FolderInput:
    """The working folder a relative path a body named resolved against (``_relative_named``), held as one of its
    checks: called on the next build, the working folder then. From another folder the same name is another file,
    whatever the bytes of the one it named before."""

    __slots__ = ()

    def __call__(self) -> str | None:
        return _working_folder()


_FOLDER = _FolderInput()


def _relative_named(log: "_BodyLog") -> None:
    """The body ``log`` is of named a file by a relative path: held, once, to the working folder it began in, which
    that path resolved against (``_FolderInput``). One that began in no working folder has no key."""
    if log.relative:
        return
    log.relative = True
    if log.folder is None:
        log.retainable = log.keyed = False
        return
    _hold(log, [(_FOLDER, log.folder)])


def _load_relative(state: "_Run") -> None:
    """The script's load named a file by a relative path (``build._heard``, a reader as it loads): the working
    folder that path resolved against, which each body held to the load's files is held to too
    (``model.BuildContext.loads``)."""
    if state.loaded_in is None:
        state.loaded_in = _working_folder() or ""


def load_relative() -> None:
    """``_load_relative`` for the run of this thread, if one is loading."""
    state = getattr(_LOCAL, "run", None)
    if state is not None and not state.bodies:
        _load_relative(state)


def _read_digest(path: str) -> str:
    """The SHA-256 of a file's bytes, read now; the read is the engine's own, not a body's
    (``_audited`` hears none of it)."""
    hasher = hashlib.sha256()
    previous = getattr(_LOCAL, "hashing", False)
    _LOCAL.hashing = True
    try:
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 22), b""):
                hasher.update(chunk)
    except OSError as exc:
        raise _Unkeyable(str(exc)) from exc
    finally:
        _LOCAL.hashing = previous
    return hasher.hexdigest()


# The coarsest grain a file system keeps a file's times to, in nanoseconds (FAT's two seconds; most keep a few
# milliseconds): a file changed less than this before it was hashed may change again with its times as they were.
_GRAIN_NS = 2_000_000_000


class _Digests:
    """The digests of the files one build hashed (``_digest``): per file, by its absolute path, what the file was when
    it was hashed (``_identity``) and the digest of its bytes then; and the files opened to write while the build
    runs (``_unhold``), hashed at every ask."""

    __slots__ = ("held", "written")

    def __init__(self) -> None:
        self.held: dict[str, tuple[tuple, str]] = {}
        self.written: set[str] = set()


# The digests of each build running in this process, by the build (``run``).
_DIGESTS: dict[int, _Digests] = {}


def _identity(found: os.stat_result) -> tuple:
    """What a file is, by a ``stat`` of its name: its device and inode, its size, its modification and change
    times. A rewrite moves its times, a replacement is another inode."""
    return (found.st_dev, found.st_ino, found.st_size, found.st_mtime_ns, found.st_ctime_ns)


def _digest(path: str, found: os.stat_result | None = None) -> str:
    """The SHA-256 of a file's bytes (``_read_digest``), hashed at most once a build: in a build (``run``), a file
    hashed is noted with what it was then (``_identity``), and every later ask of the build -- a body's at its open
    and at its return, a replay's check, its callers', an importer's key -- answers that digest while the file is
    still what it was. A file changed within the grain of a file system's clock before it was hashed
    (``_GRAIN_NS``) may change again with its times as they were, and one opened to write while the build runs
    (``_unhold``) may be written through that handle with nothing else heard: each is hashed at every ask. No digest
    outlives its build, and none is kept outside one. ``found`` is a ``stat`` of the file just made, where the caller
    has one."""
    digests = getattr(_LOCAL, "digests", None)
    if digests is None:
        return _read_digest(path)
    name = os.path.abspath(os.fsdecode(path))
    if name in digests.written:
        return _read_digest(path)
    try:
        state = os.stat(name) if found is None else found
    except OSError:
        return _read_digest(path)
    before = _identity(state)
    known = digests.held.get(name)
    if known is not None and known[0] == before:
        return known[1]
    started = time.time_ns()
    digest = _read_digest(path)
    try:
        after = _identity(os.stat(name))
    except OSError:
        after = None
    if after == before and max(state.st_mtime_ns, state.st_ctime_ns) <= started - _GRAIN_NS:
        digests.held[name] = (before, digest)
        if name in digests.written:  # opened to write, in another thread, as it was hashed
            digests.held.pop(name, None)
    else:
        digests.held.pop(name, None)
    return digest


def _unhold(args: tuple) -> None:
    """A file opened to write, by whatever code, heard while a build runs (``_audited``): no digest any build holds
    of it stands, and each build hashes it at every ask from now on (``_digest``), whatever its times say."""
    try:
        path, mode = args[0], args[1]
        if isinstance(path, int):
            return
        if mode is None:
            flags = args[2] if len(args) > 2 and isinstance(args[2], int) else 0
            if flags & _ACCESS == os.O_RDONLY and not flags & getattr(os, "O_TRUNC", 0):
                return
        elif not any(letter in mode for letter in "wax+"):
            return
        name = os.path.abspath(os.fsdecode(path))
    except Exception:  # noqa: BLE001 - an audit hook never fails the open it hears
        return
    for digests in list(_DIGESTS.values()):
        digests.written.add(name)
        digests.held.pop(name, None)


def _hold(log: Any, checks: Any) -> None:
    """Each of ``checks`` (a callable and what it answered) among those of ``log`` -- a body's log, a motion's reads
    (``MotionReads``) -- once: a check alike in what it reads and what it answered is the same check, so a file a body
    read and each body it called read too is one check of its key, asked once a replay."""
    for check, expected in checks:
        if isinstance(check, (_ReadInput, _ListInput)):
            same: Any = (type(check), check.path)
        elif isinstance(check, functools.partial) and not check.keywords:
            same = (check.func, check.args)
        else:
            same = check
        try:
            if (same, expected) in log.held:
                continue
            log.held.add((same, expected))
        except TypeError:  # what cannot be told apart is held as it is
            pass
        log.checks.append((check, expected))


def _hold_reads(log: "_BodyLog", state: "_Run") -> None:
    """When a body returns: each regular file it read held to its bytes (``_ReadInput``), and
    each folder it listed to what a listing of it showed (``_ListInput``), each one of its checks.
    A file whose bytes are not what they were when the body opened it, or a folder whose listing is
    not, may have been read in two states: the body is not retained. The file is asked again here as each
    check is (``_digest``): its digest at the open stands only while the file is what it was then,
    and nothing opened it to write since. The engine's own reads here are not the body's (a
    sampling's ``state`` is None: its log is no longer listening)."""
    if state is not None:
        state.depth += 1
    try:
        for path, opened in log.reads.items():
            try:
                now = _ReadInput(path, opened)()
            except _Unkeyable:
                now = _MOVED
            if now != opened:
                log.retainable = log.keyed = False  # changed, gone or come while the body ran
                continue
            _hold(log, [(_ReadInput(path, opened), opened)])
        for folder, listed in log.listed.items():
            if _listing(folder) != listed:
                log.retainable = log.keyed = False  # a name added, removed or renamed while the body ran
                continue
            _hold(log, [(_ListInput(folder), listed)])
    finally:
        if state is not None:
            state.depth -= 1


def _library_file(name: str) -> bool:
    """Whether a path is a library's: in one of the library folders (``kernel_trace._library_roots``), or one of
    them itself (a folder listed)."""
    from cad._engine.kernel.trace import _library_roots

    try:
        path = Path(name).resolve()
    except (OSError, RuntimeError, ValueError):
        return False
    return any(root == path or root in path.parents for root in _library_roots())


# --- files read past the engine ---------------------------------------------------------------


def _bypassed(state: "_Run", call: str, path: str | None) -> None:
    """The running body read ``path`` through ``call``, a reader past the engine's (see the
    module): it is not kept, so it runs on every build, and the build names the call and the
    file. A regular file it read is one of its inputs as a file it opened itself is
    (``_audited``): held to its bytes when it returns, so its closure keeps a key and a restart
    with nothing changed takes its document; a file read again after it changed builds again.
    A read of what is no regular file leaves the body with no key (``keyed`` false)."""
    if not state.bodies:
        return
    import stat as stat_module

    log = state.bodies[-1]
    log.retainable = False
    absolute = os.path.abspath(path) if path is not None else None
    try:
        regular = absolute is not None and stat_module.S_ISREG(os.stat(absolute).st_mode)
    except OSError:
        regular = False
    if not regular:
        log.keyed = False
    elif absolute not in log.reads:
        try:
            log.reads[absolute] = _digest(absolute)
        except _Unkeyable:
            log.keyed = False
    if (call, path) not in log.bypassed:
        log.bypassed.append((call, path))


def _named_path(values: tuple, kwargs: dict) -> str | None:
    """The file a reader is handed, as it is named: its first argument that names one (a ``str``, a
    path, OCCT's ``TCollection_AsciiString`` or ``OSD_Path``); None for a read of a stream."""
    for value in (*values, *kwargs.values()):
        if isinstance(value, (str, bytes, os.PathLike)):
            return os.fsdecode(value)
        kind = type(value).__name__
        if kind == "TCollection_AsciiString":
            return value.ToCString()
        if kind == "OSD_Path":
            from nanocct.TCollection import TCollection_AsciiString

            text = TCollection_AsciiString()
            value.SystemName(text)
            return text.ToCString()
    return None


def _path_argument(values: tuple, kwargs: dict) -> str | None:
    """The file a reader is handed, absolute (``_named_path``); None for a read of a stream."""
    named = _named_path(values, kwargs)
    return None if named is None else os.path.abspath(named)


def _reader(call: str, original: Any, static: bool) -> Any:
    """``original``, a reader past the engine's (``_READER_TARGETS``), as a model meets it: a
    file it reads from a model's body -- the body's own call, not the engine's, nor one inside
    another patched call -- marks the body (``_bypassed``); a read of a stream is the stream's
    reader's, and is not marked."""
    @functools.wraps(original)
    def hooked(*args: Any, **kwargs: Any) -> Any:
        sampling = getattr(_LOCAL, "sampling", None)
        if sampling is not None:
            # A motion's function reads past the engine's readers: its samples are not kept.
            sampling.bypassed.append((call, _path_argument(args if static else args[1:], kwargs)))
            return original(*args, **kwargs)
        state = getattr(_LOCAL, "run", None)
        if state is None and (_THREADS or _BUILDING):  # a thread the model started reads a file
            _thread_read(args if static else args[1:], kwargs)
        elif state is not None and not state.depth:
            named = _named_path(args if static else args[1:], kwargs)
            if named is not None and state.trace.called_by_model():
                path = os.path.abspath(named)
                if state.bodies:
                    _bypassed(state, call, path)
                    if not _anchored(named):
                        _relative_named(state.bodies[-1])
                else:
                    if not _anchored(named):
                        _load_relative(state)
                    try:  # read as the script loads: an input of each body that holds what was made of it
                        if path not in state.loading:
                            state.loading[path] = _digest(path)
                    except _Unkeyable:
                        pass
        return original(*args, **kwargs)

    hooked.__kernel_memo__ = True
    return hooked


def uninstall() -> bool:
    """Restore every attribute ``install`` replaced. Returns uninstalled-now;
    the memo's entries stay (``clear`` drops them)."""
    global _installed
    with _LOCK:
        if not _installed:
            return False
        import build123d
        from build123d import importers, topology
        from build123d.topology import two_d

        targets = (_INSTANCE_TARGETS + _CLASSMETHOD_TARGETS
                   + tuple((cls_name, "__init__", cls_name) for cls_name, _slot in _CONSTRUCTOR_TARGETS)
                   + tuple((cls_name, attr, slot) for cls_name, attr, slot in _HELPER_CLASSMETHODS))
        for cls_name, attr, _label in targets:
            cls = getattr(topology, cls_name)
            static = inspect.getattr_static(cls, attr)
            if isinstance(static, classmethod):
                if getattr(static.__func__, "__kernel_memo__", False):
                    setattr(cls, attr, classmethod(static.__func__.__wrapped__))
            elif isinstance(static, property):
                if getattr(static.fget, "__kernel_memo__", False):
                    setattr(cls, attr, property(static.fget.__wrapped__, static.fset, static.fdel))
            elif getattr(static, "__kernel_memo__", False):
                setattr(cls, attr, _original(static.__wrapped__))
        if getattr(topology.Shape._placed, "__kernel_memo__", False):
            topology.Shape._placed = topology.Shape._placed.__wrapped__
        for module_name, attr, _slot in _HELPER_TARGETS:
            module = {"two_d": two_d}[module_name]
            function = getattr(module, attr)
            if getattr(function, "__kernel_memo__", False):
                setattr(module, attr, function.__wrapped__)
        for module_name, attr, _label in _FUNCTION_TARGETS:
            module = importlib.import_module(module_name)
            function = getattr(module, attr)
            if getattr(function, "__kernel_memo__", False):
                setattr(module, attr, function.__wrapped__)
        for name in _IMPORTER_TARGETS:
            wrapped = getattr(importers, name)
            if getattr(wrapped, "__kernel_memo__", False):
                setattr(importers, name, wrapped.__wrapped__)
                if getattr(build123d, name, None) is wrapped:
                    setattr(build123d, name, wrapped.__wrapped__)
        for module_name, class_name, *_spec in _MAKER_TARGETS:
            module = importlib.import_module(module_name)
            maker = getattr(module, class_name)
            if getattr(maker, "__kernel_memo__", False):
                made = maker.__kernel_memo_class__
                setattr(module, class_name, made.__mro__[1] if getattr(made, "__kernel_one_place__", False) else made)
        for spec in _ANALYSES:
            module = importlib.import_module(spec.module)
            analysis = getattr(module, spec.name)
            if getattr(analysis, "__kernel_memo__", False):
                setattr(module, spec.name, analysis.__kernel_memo_class__)
        for module_name, class_name, method, static in _READER_TARGETS:
            cls = getattr(importlib.import_module(module_name), class_name)
            found = inspect.getattr_static(cls, method)
            hooked = found.__func__ if static else found
            if getattr(hooked, "__kernel_memo__", False):
                setattr(cls, method, staticmethod(hooked.__wrapped__) if static else hooked.__wrapped__)
        for cls_name, attr in _QUERY_TARGETS:
            cls = getattr(topology, cls_name)
            static = cls.__dict__[attr]
            if isinstance(static, property):
                if getattr(static.fget, "__kernel_memo__", False):
                    setattr(cls, attr, property(static.fget.__wrapped__, static.fset, static.fdel))
            elif getattr(static, "__kernel_memo__", False):
                setattr(cls, attr, static.__wrapped__)
        from build123d.topology import shape_core

        unify = shape_core.ShapeUpgrade_UnifySameDomain
        if getattr(unify, "__kernel_one_place__", False):
            shape_core.ShapeUpgrade_UnifySameDomain = unify.__mro__[1]
        kernel_history.uninstall()
        from cad._engine import mechanism

        mechanism.unwatch()
        _installed = False
        return True


# --- queries ------------------------------------------------------------------------------
#
# A query answers a question of the shapes it is given and makes nothing of them (see
# **Queries**): build123d's (``_QUERY_TARGETS``: the class that defines it, the attribute)
# and the OCCT analyses a model may run itself (``_ANALYSES``). Its answer is kept on the
# record of the first shape it reads (``_Made.answers``), so it lives as long as the memo
# holds that shape, and it is no feature and no entry: a query makes nothing to name or to
# replay.

_QUERY_TARGETS: tuple[tuple[str, str], ...] = (
    ("Shape", "bounding_box"),
    ("Shape", "is_valid"), ("Shape", "is_manifold"),
    # Mass properties (``BRepGProp``, of the bare B-rep: no triangulation read): a solid's
    # volume, a shape's area, an edge's or a wire's length, centres, inertia and moments.
    ("Solid", "volume"), ("Shape", "area"), ("Mixin1D", "length"),
    ("Mixin3D", "center"), ("Compound", "center"), ("Shell", "center"), ("Face", "center"), ("Mixin1D", "center"),
    ("Shape", "matrix_of_inertia"), ("Shape", "principal_properties"), ("Shape", "static_moments"),
    ("Shape", "radius_of_gyration"),
    # Clearances (``BRepExtrema_DistShapeShape``'s minimum distance alone, no points): to a
    # shape or a point.
    ("Shape", "distance"), ("Shape", "distance_to"),
    # Point tests (``BRepClass3d_SolidClassifier``): whether a point is inside a solid or on a face.
    ("Mixin3D", "is_inside"), ("Face", "is_inside"),
)
# The answers one shape's record keeps, the oldest dropped past them: a model asking one
# shape about many points keeps the last of them.
_ANSWERS_HELD = 1 << 10
# The queries build123d weighs by the density of each part's material, its own or the nearest
# ancestor's (``Shape._mass_properties``): a material is no part of the geometry a query is keyed
# by, and a model may set one after the shape is made, so where any part of the shape has one they
# run as asked (``_weighed``). Without one they answer by geometry alone, as the others do.
_BY_DENSITY = frozenset({"Shape.matrix_of_inertia", "Shape.principal_properties", "Shape.static_moments",
                         "Shape.radius_of_gyration", "Compound.center"})


def _weighed(shape: Any) -> bool:
    """Whether a material weighs any part of ``shape``: its own, an ancestor's or a descendant's.
    Reads ``_material`` (``material`` would store an ancestor's on the shape it is asked of)."""
    node = shape
    while node is not None:
        if getattr(node, "_material", None) is not None:
            return True
        node = getattr(node, "parent", None)
    return any(getattr(each, "_material", None) is not None for each in getattr(shape, "descendants", ()))


def _query(label: str, function: Any) -> Any:
    """build123d's ``label`` (``Class.attribute``) as a query: inside a run, keyed by the class
    it is asked of, the memo keys of the shapes it reads and its other arguments (``_ask``)."""
    by_density = label in _BY_DENSITY

    @functools.wraps(function)
    def query(self: Any, *args: Any, **kwargs: Any) -> Any:
        state = getattr(_LOCAL, "run", None)
        if state is None:
            return function(self, *args, **kwargs)
        if by_density and _weighed(self):
            return _queried(state, lambda: function(self, *args, **kwargs))
        return _ask(state, (label, type(self).__qualname__), (self, *args), kwargs,
                    lambda: function(self, *args, **kwargs))

    query.__kernel_memo__ = True
    return query


def _ask(state: "_Run", name: tuple, given: tuple, kwargs: dict, compute: Callable[[], Any]) -> Any:
    """A query's answer: the one kept on the first shape's record for this key, when it was
    asked of these very shapes (each later shape's TShape too, as a hit requires); else
    ``compute()``, its answer kept as a plain value (``_kept``). A query of a shape no
    operation of this process made, or with an argument no key names, is computed and keeps
    nothing; so is one whose answer is no plain value."""
    read: list[_Made] = []
    try:
        parts = _query_parts(given, kwargs, state, read)
    except _Unkeyable:
        return _queried(state, compute)
    except Exception:  # noqa: BLE001 - the memo is never the reason a query fails
        _STATS["errors"] += 1
        return _queried(state, compute)
    made, others = read[0], tuple(found.tshape for found in read[1:])
    key = (name, parts)
    if enabled():
        with _LOCK:
            found = None if made.answers is None else made.answers.get(key)
        if found is not None and found[0] == others:
            _STATS["queries_answered"] += 1
            state.tally["queries_answered"] += 1
            return _revived(found[1])
    value = _queried(state, compute)
    try:
        kept = _kept(value)
    except Exception:  # noqa: BLE001 - an answer that cannot be kept is handed on, and asked again
        return value
    _answer(made, key, others, kept)
    return value


def _answer(made: _Made, key: tuple, others: tuple, kept: Any) -> None:
    """Keep ``kept`` on ``made``'s record as the answer to ``key``, newest last."""
    with _LOCK:
        answers = made.answers
        if answers is None:
            answers = made.answers = {}
        answers.pop(key, None)
        answers[key] = (others, kept)
        if len(answers) > _ANSWERS_HELD:
            del answers[next(iter(answers))]


def _queried(state: "_Run", compute: Callable[[], Any]) -> Any:
    """``compute()``, a query run: its own kernel calls are cad's, no feature and no
    entry (``_decoding``), so a run's trace is the same whether its queries ran or were
    answered."""
    _STATS["queries_run"] += 1
    state.tally["queries_run"] += 1
    return _decoding(compute, state)


def _query_parts(given: tuple, kwargs: dict, state: "_Run", read: list) -> tuple:
    """A query's arguments as key parts: each shape by its memo key, geometry alone
    (``_query_shape``; its record appended to ``read``), each other argument as an
    operation's (``_normalize``)."""
    from nanocct.TopoDS import TopoDS_Shape

    shape_type = _build123d().Shape

    def part(value: Any) -> Any:
        if isinstance(value, shape_type):
            made, placed = _query_shape(value, state)
        elif isinstance(value, TopoDS_Shape):
            made, placed = _query_handle(value, state)
        else:
            return _normalize(value, state)
        read.append(made)
        return placed

    parts = (tuple(part(value) for value in given),
             tuple((name, part(value)) for name, value in sorted(kwargs.items())))
    if not read:
        raise _Unkeyable("a query of no shape")
    return parts


def _query_shape(shape: Any, state: "_Run") -> tuple["_Made", tuple]:
    """A shape a query reads: its record and its memo key as an operation's input has it
    (``_placed_key``) -- where its geometry came from, the effects applied to it, its location
    and orientation -- without the attributes an operation copies (a label, a colour): what a
    question of its geometry is asked of."""
    wrapped = _wrapped(shape)
    if wrapped is None:
        raise _Unkeyable("an empty shape")
    tshape = wrapped.TShape()
    made = _made_of(tshape, state)
    if made is None:
        made = _register_sub(shape, wrapped, tshape, state)
    return made, ("shape", made.base(shape, state), _location_key(wrapped), int(wrapped.Orientation()))


def _query_handle(handle: Any, state: "_Run") -> tuple["_Made", tuple]:
    """A ``TopoDS_Shape`` an OCCT analysis reads, as ``_query_shape`` reads a shape: a TShape
    an operation made, by its key, or one a root the memo holds holds, by that root
    (``_held``), since a bare handle names no ancestor."""
    if handle.IsNull():
        raise _Unkeyable("an empty shape")
    tshape, kind = handle.TShape(), int(handle.ShapeType())
    made = _made_of(tshape, state)
    if made is None:
        made = _held(tshape, kind, state)
    if made.parent is None or made.held:
        head = made.base(None, state)
    else:
        head = ("held", *_held_head(tshape, kind), tuple(effect.id for effect in made.effects))
    return made, ("shape", head, _location_key(handle), int(handle.Orientation()))


def _kept(value: Any) -> Any:
    """A query's answer as its record keeps it: a bool, a number or None as it is; a list or
    tuple of answers, a build123d ``Vector`` by its coordinates, a ``BoundBox`` by its
    corners. Anything else cannot be kept (``_Unkeyable``)."""
    kind = type(value)
    if value is None or kind is bool or kind is int or kind is float:
        return value
    if kind is list or kind is tuple:
        return ("seq", kind, tuple(_kept(item) for item in value))
    if (kind.__module__ or "").startswith("build123d"):
        if kind.__name__ == "Vector":
            return ("vector", (value.X, value.Y, value.Z))
        if kind.__name__ == "BoundBox":
            return ("box", None if value.wrapped is None else box_limits(value.wrapped))
    raise _Unkeyable(f"an answer that is no plain value: {kind.__name__}")


def _revived(kept: Any) -> Any:
    """A kept answer as the query returns it: a new list, vector or box each time, so a model
    changing what it was handed changes nothing kept."""
    if type(kept) is not tuple:
        return kept
    if kept[0] == "seq":
        return kept[1](_revived(item) for item in kept[2])
    if kept[0] == "vector":
        from build123d.geometry import Vector

        return Vector(*kept[1])
    from build123d.geometry import BoundBox
    from nanocct.Bnd import Bnd_Box

    bnd = Bnd_Box()
    if kept[1]:
        bnd.Update(*kept[1])
    return BoundBox(bnd)


# The OCCT analyses a model may run itself, past build123d (``_analysis_class``), each by
# its spec: where it lives, the answers a run of it records, how its inputs are given and
# run, and the settings its key names.


class _Spec:
    """One OCCT analysis class as the memo meets it. ``answers``: the methods, asked with no
    argument, whose results a run records; ``perform``: the method that runs it on the
    inputs it holds, or None; ``runs``: the methods that take inputs and run it; ``loads``:
    those that take inputs and do not; ``settings``: (getter or None, setter, default) for
    every setting its answer may depend on."""

    module = name = ""
    answers: tuple[str, ...] = ()
    perform: str | None = None
    runs: tuple[str, ...] = ()
    loads: tuple[str, ...] = ()
    # (getter or None, setter, the default where no getter reads it: a function, called when asked)
    settings: tuple[tuple[str | None, str, Callable[[], Any] | None], ...] = ()

    def parse(self, args: tuple) -> tuple[tuple | None, dict]:
        """A constructor's arguments: the inputs it runs on (None for one that does not run)
        and the settings it sets. ``_Unkeyable`` for one no key names."""
        raise NotImplementedError

    def idle(self, cls: type, instance: Any, settings: dict) -> None:
        """Construct ``instance`` as one that has not run, with ``settings``."""
        cls.__init__(instance)
        self.apply(cls, instance, settings)

    def data(self, method: str, args: tuple, current: tuple | None) -> tuple:
        """The inputs a ``loads`` or ``runs`` method is given, as ``current`` stands."""
        raise NotImplementedError

    def load(self, cls: type, instance: Any, data: tuple) -> None:
        """Give ``instance`` these inputs, without running it."""

    def run(self, cls: type, instance: Any, data: tuple) -> None:
        """Run ``instance`` on these inputs, as OCCT runs it."""
        raise NotImplementedError

    def read(self, cls: type, instance: Any) -> dict:
        """What a run answered, by method."""
        return {name: getattr(cls, name)(instance) for name in self.answers}

    def performed(self, cls: type, instance: Any, answers: dict | None) -> Any:
        """What ``perform`` returns: of the answers the memo gave, or asked of the object, which ran."""
        return None

    def apply(self, cls: type, instance: Any, settings: dict) -> None:
        for setter, args in settings.items():
            getattr(cls, setter)(instance, *args)

    def current(self, cls: type, instance: Any, given: dict) -> dict:
        """Every setting ``instance`` holds: what a getter reads, else what was given, else
        the default."""
        found = {}
        for getter, setter, default in self.settings:
            if getter is not None:
                found[setter] = (getattr(cls, getter)(instance),)
            elif setter in given:
                found[setter] = given[setter]
            elif default is not None:
                found[setter] = (default(),)
        return found


def _occt(module: str, name: str) -> Any:
    return getattr(importlib.import_module(module), name)


class _Analysis:
    """One OCCT analysis a model's code constructed inside a run (``_analysis_class``): the
    inputs and settings it holds now, those its last run was given (``ran``), and, while
    that run was answered by the memo rather than made, its answers (``answers``): then the
    OCCT object itself has not run, and anything asked of it but those answers runs it first,
    as it was given then (``_materialize``)."""

    __slots__ = ("spec", "data", "settings", "ran", "answers")

    def __init__(self, spec: _Spec, data: tuple | None, settings: dict) -> None:
        self.spec = spec
        self.data = data
        self.settings = settings
        self.ran: tuple | None = None
        self.answers: dict | None = None


def _analysis_class(spec: _Spec) -> type:
    """``spec``'s OCCT class as a model's code meets it: a subclass whose instances are the
    class's own outside a run, and a query inside it: each run of one keyed by the memo keys
    of the shapes it reads and every setting it runs with, and answered, where it was asked
    of the very same shapes before, without running (``_analyse``)."""
    cls = getattr(importlib.import_module(spec.module), spec.name)
    setters = {setter for _getter, setter, _default in spec.settings}
    own = frozenset((*spec.answers, *spec.runs, *spec.loads, *setters,
                     *(getter for getter, _setter, _default in spec.settings if getter is not None),
                     *((spec.perform,) if spec.perform else ())))

    def record_of(instance: Any) -> _Analysis | None:
        return object.__getattribute__(instance, "__dict__").get("_kernel_analysis")

    def plain(instance: Any) -> None:
        """From now on OCCT's own: run first, where the memo answered its last run."""
        record = record_of(instance)
        if record is not None and record.answers is not None:
            _materialize(record, cls, instance)
        instance.__dict__["_kernel_analysis"] = None

    def __init__(self: Any, *args: Any, **kwargs: Any) -> None:
        self.__dict__["_kernel_analysis"] = None
        if getattr(_LOCAL, "run", None) is None or kwargs:
            cls.__init__(self, *args, **kwargs)
            return
        try:
            data, given = spec.parse(args)
        except _Unkeyable:
            cls.__init__(self, *args)
            return
        spec.idle(cls, self, given)
        record = _Analysis(spec, data, spec.current(cls, self, given))
        self.__dict__["_kernel_analysis"] = record
        if data is not None:
            _analyse(record, cls, self, data)

    def answer(name: str) -> Any:
        def call(self: Any, *args: Any, **kwargs: Any) -> Any:
            record = record_of(self)
            if record is not None and record.answers is not None:
                if not args and not kwargs and name in record.answers:
                    return record.answers[name]
                _materialize(record, cls, self)
            return getattr(cls, name)(self, *args, **kwargs)

        call.__name__ = name
        return call

    def setter(name: str) -> Any:
        def call(self: Any, *args: Any, **kwargs: Any) -> Any:
            record = record_of(self)
            if record is not None:
                if kwargs:
                    plain(self)
                else:
                    record.settings[name] = args
            return getattr(cls, name)(self, *args, **kwargs)

        call.__name__ = name
        return call

    def loader(name: str, runs: bool) -> Any:
        def call(self: Any, *args: Any, **kwargs: Any) -> Any:
            record = record_of(self)
            data = None
            if record is not None and not kwargs:
                try:
                    data = spec.data(name, args, record.data)
                except _Unkeyable:
                    data = None
            if data is None:
                if record is not None:
                    plain(self)
                return getattr(cls, name)(self, *args, **kwargs)
            record.data = data
            if not runs:
                return getattr(cls, name)(self, *args)
            _analyse(record, cls, self, data)
            return None

        call.__name__ = name
        return call

    def perform(self: Any, *args: Any, **kwargs: Any) -> Any:
        record = record_of(self)
        if record is None or args or kwargs or record.data is None:
            if record is not None:
                plain(self)
            return getattr(cls, spec.perform)(self, *args, **kwargs)
        _analyse(record, cls, self, record.data)
        return spec.performed(cls, self, record.answers)

    def __getattribute__(self: Any, name: str) -> Any:
        if name not in own and not name.startswith("_"):
            record = record_of(self)
            if record is not None and record.answers is not None:
                _materialize(record, cls, self)
        return object.__getattribute__(self, name)

    namespace: dict[str, Any] = {name: answer(name) for name in spec.answers}
    namespace.update({name: setter(name) for name in setters})
    namespace.update({name: loader(name, False) for name in spec.loads})
    namespace.update({name: loader(name, True) for name in spec.runs})
    if spec.perform:
        namespace[spec.perform] = perform
    namespace.update(__init__=__init__, __getattribute__=__getattribute__, __kernel_memo__=True,
                     __kernel_memo_class__=cls, __doc__=cls.__doc__, __module__=cls.__module__,
                     __qualname__=cls.__qualname__)
    return type(cls.__name__, (cls,), namespace)


def _analyse(record: _Analysis, cls: type, instance: Any, data: tuple) -> None:
    """A run of an analysis on ``data``, with the settings it holds: answered by the memo
    where the same key was asked of the very same TShapes before -- the OCCT object then has
    not run -- else run, and what it answered kept (``_answer``). One whose inputs no key
    names runs and keeps nothing."""
    spec = record.spec
    record.ran, record.answers = (data, dict(record.settings)), None
    state = getattr(_LOCAL, "run", None)
    if state is None:
        spec.run(cls, instance, data)
        return
    read: list[_Made] = []
    try:
        parts = tuple(_analysis_part(value, state, read) for value in data)
        settings = tuple(sorted((setter, tuple(_analysis_part(value, state, None) for value in args))
                                for setter, args in record.settings.items()))
        if not read:
            raise _Unkeyable("an analysis of no shape")
    except _Unkeyable:
        _queried(state, lambda: spec.run(cls, instance, data))
        return
    except Exception:  # noqa: BLE001 - the memo is never the reason an analysis fails
        _STATS["errors"] += 1
        _queried(state, lambda: spec.run(cls, instance, data))
        return
    made, others = read[0], tuple(found.tshape for found in read[1:])
    key = (("analysis", spec.name), parts, settings)
    if enabled():
        with _LOCK:
            found = None if made.answers is None else made.answers.get(key)
        if found is not None and found[0] == others:
            _STATS["queries_answered"] += 1
            state.tally["queries_answered"] += 1
            record.answers = dict(found[1])
            return
    _queried(state, lambda: spec.run(cls, instance, data))
    try:
        answers = spec.read(cls, instance)
        if not all(value is None or type(value) in (bool, int, float) for value in answers.values()):
            return
    except Exception:  # noqa: BLE001 - what cannot be read is asked of the OCCT object, which ran
        return
    _answer(made, key, others, answers)


def _materialize(record: _Analysis, cls: type, instance: Any) -> None:
    """Run an analysis the memo answered, as its last run was given -- those inputs, those
    settings -- for what its answers do not hold, then give it back the settings and inputs
    it holds now."""
    spec = record.spec
    data, settings = record.ran
    record.answers = None
    current = dict(record.settings)
    spec.apply(cls, instance, settings)
    state = getattr(_LOCAL, "run", None)
    if state is None:
        spec.run(cls, instance, data)
    else:
        _queried(state, lambda: spec.run(cls, instance, data))
    spec.apply(cls, instance, current)
    if record.data is not data and record.data is not None:
        spec.load(cls, instance, record.data)


def _analysis_part(value: Any, state: "_Run", read: list | None) -> Any:
    """One input or setting of an OCCT analysis as a key part: a shape by its memo key
    (``_query_handle``), a number, a bool or None as an operation's, an OCCT enumeration by
    its value."""
    from nanocct.TopoDS import TopoDS_Shape

    if isinstance(value, TopoDS_Shape):
        if read is None:
            raise _Unkeyable("a setting that is a shape")
        made, placed = _query_handle(value, state)
        read.append(made)
        return placed
    # nanocct's enums are IntEnums, so numbers too: asked first, they key as they did.
    if hasattr(type(value), "__members__") and (type(value).__module__ or "").startswith("nanocct"):
        return ("enum", type(value).__name__, int(value))
    if value is None or isinstance(value, (bool, str, numbers.Real)):
        return _normalize(value, state)
    raise _Unkeyable(f"unkeyable analysis argument: {type(value).__name__}")


def _shape_argument(value: Any) -> Any:
    """A shape an analysis is given, or ``_Unkeyable``: what no key names, a progress range
    included, keeps it OCCT's own."""
    from nanocct.TopoDS import TopoDS_Shape

    if not isinstance(value, TopoDS_Shape):
        raise _Unkeyable(f"not a shape: {type(value).__name__}")
    return value


def _flag(value: Any) -> bool:
    if not isinstance(value, bool):
        raise _Unkeyable(f"not a bool: {type(value).__name__}")
    return value


class _CheckSpec(_Spec):
    """``BRepAlgoAPI_Check``: whether a shape, or two, are valid arguments of a boolean
    (``BOPAlgo_ArgumentAnalyzer``). Its verdict reads the shapes -- their geometry and
    tolerances, which their memo keys hold -- the operation, whether small edges and
    self-interference are tested, and the options it hands the analyzer: the fuzzy value, the
    parallel mode (the global default included: the constructor reads it into the object, and
    the key reads it from there) and the oriented boxes. Nothing else: no global tolerance,
    no randomness; it copies nothing into its arguments."""

    module, name = "nanocct.BRepAlgoAPI", "BRepAlgoAPI_Check"
    answers = ("IsValid",)
    perform = "Perform"
    loads = ("SetData",)
    settings = (("FuzzyValue", "SetFuzzyValue", None), ("RunParallel", "SetRunParallel", None),
                ("UseOBB", "SetUseOBB", None))

    def parse(self, args: tuple) -> tuple[tuple | None, dict]:
        return (self.data("SetData", args, None) if args else None), {}

    def data(self, method: str, args: tuple, current: tuple | None) -> tuple:
        from nanocct.BOPAlgo import BOPAlgo_Operation
        from nanocct.TopoDS import TopoDS_Shape

        if len(args) > 1 and isinstance(args[1], TopoDS_Shape):
            if len(args) > 5:
                raise _Unkeyable("a progress range")
            first, second, operation, small, interfering = (*args, *(BOPAlgo_Operation.BOPAlgo_UNKNOWN, True, True)[len(args) - 2:])
            if not isinstance(operation, BOPAlgo_Operation):
                raise _Unkeyable("an operation that is no BOPAlgo_Operation")
            return (_shape_argument(first), _shape_argument(second), operation, _flag(small), _flag(interfering))
        if not args or len(args) > 3:
            raise _Unkeyable("a progress range")
        first, small, interfering = (*args, *(True, True)[len(args) - 1:])
        return (_shape_argument(first), None, None, _flag(small), _flag(interfering))

    def load(self, cls: type, instance: Any, data: tuple) -> None:
        first, second, operation, small, interfering = data
        if second is None:
            cls.SetData(instance, first, small, interfering)
        else:
            cls.SetData(instance, first, second, operation, small, interfering)

    def run(self, cls: type, instance: Any, data: tuple) -> None:
        self.load(cls, instance, data)
        cls.Perform(instance)


@functools.cache
def _idle_vertex() -> Any:
    """A vertex at the origin: what an analyzer the memo answered was constructed on, since
    ``BRepCheck_Analyzer`` has no constructor that does not run."""
    from nanocct.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from nanocct.gp import gp_Pnt

    return BRepBuilderAPI_MakeVertex(gp_Pnt(0, 0, 0)).Vertex()


class _AnalyzerSpec(_Spec):
    """``BRepCheck_Analyzer``: whether a shape is valid (its topology, and with the geometric
    controls its edges' curves on their faces, its wires, its faces' orientation). Its verdict
    reads the shape -- its geometry, tolerances and its edges' SameParameter and SameRange
    flags, which its memo key holds (each sub-shape's state: tolerance, flags,
    representations) -- whether the geometric controls run, and the exact method. The
    parallel mode only spreads the sub-shapes over threads; keyed all the same. Nothing else:
    no global tolerance, no randomness, and it writes nothing into the shape."""

    module, name = "nanocct.BRepCheck", "BRepCheck_Analyzer"
    answers = ("IsValid",)
    runs = ("Init",)
    settings = (("IsParallel", "SetParallel", None), ("IsExactMethod", "SetExactMethod", None))

    def parse(self, args: tuple) -> tuple[tuple | None, dict]:
        if not args or len(args) > 4:
            raise _Unkeyable("not an analyzer's arguments")
        shape, geometric, parallel, exact = (*args, *(True, False, False)[len(args) - 1:])
        return (_shape_argument(shape), _flag(geometric)), {"SetParallel": (_flag(parallel),),
                                                            "SetExactMethod": (_flag(exact),)}

    def idle(self, cls: type, instance: Any, settings: dict) -> None:
        cls.__init__(instance, _idle_vertex(), False, settings["SetParallel"][0], settings["SetExactMethod"][0])

    def data(self, method: str, args: tuple, current: tuple | None) -> tuple:
        if not args or len(args) > 2:
            raise _Unkeyable("not Init's arguments")
        shape, geometric = (*args, *(True,)[len(args) - 1:])
        return (_shape_argument(shape), _flag(geometric))

    def run(self, cls: type, instance: Any, data: tuple) -> None:
        cls.Init(instance, *data)


class _DistanceSpec(_Spec):
    """``BRepExtrema_DistShapeShape``: the minimum distance between two shapes. It records
    whether it was found and its value: the least distance over every pair of the shapes'
    vertices, edges and faces, each pair's computed from their geometry alone, under the
    deflection, the flag, the algorithm and the parallel mode it is given, all keyed. The
    bounding boxes it prunes pairs with may read a mesh the shapes hold, which no key names,
    but they only drop a pair whose box lies farther than the least distance found: the
    pair that holds the minimum is never dropped, whatever order the pairs come in, so the
    value is the same. Which of several equally near points it hands back (``PointOnShape1``,
    ``NbSolution``) does depend on that order, so a point is not recorded: asking one runs it.
    No global tolerance, no randomness; it writes nothing into the shapes."""

    module, name = "nanocct.BRepExtrema", "BRepExtrema_DistShapeShape"
    answers = ("IsDone", "Value")
    perform = "Perform"
    loads = ("LoadS1", "LoadS2")

    settings = ((None, "SetDeflection", lambda: _occt("nanocct.Precision", "Precision").Confusion_s()),
                (None, "SetFlag", lambda: _occt("nanocct.Extrema", "Extrema_ExtFlag").Extrema_ExtFlag_MINMAX),
                (None, "SetAlgo", lambda: _occt("nanocct.Extrema", "Extrema_ExtAlgo").Extrema_ExtAlgo_Grad),
                ("IsMultiThread", "SetMultiThread", None))

    def parse(self, args: tuple) -> tuple[tuple | None, dict]:
        from nanocct.Extrema import Extrema_ExtAlgo, Extrema_ExtFlag

        if not args:
            return None, {}
        if len(args) < 2:
            raise _Unkeyable("one shape")
        first, second, *rest = args
        given = {}
        if rest and isinstance(rest[0], numbers.Real) and not isinstance(rest[0], bool):
            given["SetDeflection"] = (float(rest.pop(0)),)
        if len(rest) > 2:
            raise _Unkeyable("a progress range")
        if rest:
            if not isinstance(rest[0], Extrema_ExtFlag):
                raise _Unkeyable("a flag that is no Extrema_ExtFlag")
            given["SetFlag"] = (rest[0],)
        if len(rest) > 1:
            if not isinstance(rest[1], Extrema_ExtAlgo):
                raise _Unkeyable("an algorithm that is no Extrema_ExtAlgo")
            given["SetAlgo"] = (rest[1],)
        return (_shape_argument(first), _shape_argument(second)), given

    def data(self, method: str, args: tuple, current: tuple | None) -> tuple:
        if len(args) != 1:
            raise _Unkeyable("not one shape")
        first, second = current or (None, None)
        shape = _shape_argument(args[0])
        return (shape, second) if method == "LoadS1" else (first, shape)

    def load(self, cls: type, instance: Any, data: tuple) -> None:
        if data[0] is not None:
            cls.LoadS1(instance, data[0])
        if data[1] is not None:
            cls.LoadS2(instance, data[1])

    def run(self, cls: type, instance: Any, data: tuple) -> None:
        self.load(cls, instance, data)
        cls.Perform(instance)

    def read(self, cls: type, instance: Any) -> dict:
        done = cls.IsDone(instance)
        return {"IsDone": done, "Value": cls.Value(instance)} if done else {"IsDone": done}

    def performed(self, cls: type, instance: Any, answers: dict | None) -> Any:
        return answers["IsDone"] if answers is not None else cls.IsDone(instance)


_ANALYSES: tuple[_Spec, ...] = (_CheckSpec(), _AnalyzerSpec(), _DistanceSpec())


def _patch(cls: type, attr: str, label: str, kind: str) -> None:
    static = inspect.getattr_static(cls, attr)
    if kind == "classmethod":
        if not isinstance(static, classmethod):
            raise TypeError(f"{cls.__name__}.{attr} is not a classmethod")
        function = static.__func__
        if not getattr(function, "__kernel_memo__", False):
            setattr(cls, attr, classmethod(_wrap(label, function, kind)))
    elif isinstance(static, property):
        # An operation read as an attribute (``Face.uv_face``): its getter is the call.
        if not getattr(static.fget, "__kernel_memo__", False):
            setattr(cls, attr, property(_wrap(label, static.fget, kind), static.fset, static.fdel))
    else:
        if not inspect.isfunction(static):
            raise TypeError(f"{cls.__name__}.{attr} is not a plain method")
        if not getattr(static, "__kernel_memo__", False):
            function = {"bool_op": _with_pcurves, "deepcopy": _sharing}.get(label, lambda found: found)(static)
            setattr(cls, attr, _wrap(label, function, kind))


def _wrap(label: str, function: Any, kind: str) -> Any:
    @functools.wraps(function)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if label in _BOOLEAN_LABELS:
            _non_destructive(args, kwargs)
        state = getattr(_LOCAL, "run", None)
        if state is None or state.depth:
            if state is None and (_THREADS or _BUILDING) and label in _FILE_OPS:  # read on another thread
                _thread_read(args, kwargs)
            return function(*args, **kwargs)
        return _call(state, label, kind, function, args, kwargs)

    wrapper.__kernel_memo__ = True
    return wrapper


def _with_pcurves(function: Any) -> Any:
    """build123d's boolean, and then the p-curves it left unwritten (``_store_pcurves``):
    what runs on a miss, an uncached call and a boolean nested in another call, and never
    on a hit, which hands back what the miss wrote."""
    @functools.wraps(function)
    def _bool_op(self: Any, args: Any, tools: Any, operation: Any) -> Any:
        args, tools = list(args), list(tools)
        result = function(self, args, tools, operation)
        _store_pcurves(result, (self, *args, *tools))
        return result

    _bool_op.__kernel_original__ = function
    return _bool_op


def _original(function: Any) -> Any:
    """What ``install`` found, under the step ``_with_pcurves`` adds to a boolean or
    ``_sharing`` puts in place of a deep copy."""
    return getattr(function, "__kernel_original__", function)


def _sharing(function: Any) -> Any:
    """build123d's ``Shape.__deepcopy__`` as a placement: its own copy routine (``Shape._copied``),
    which copies every node of an assembly, deep copies the attributes, rebuilds each compound from
    its copied children, binds the joints to the copy and connects them within it, and stands the
    copy outside any assembly -- with each leaf's own ``TopoDS`` handle on the SAME ``TShape``, at
    the same location and orientation (``TopoDS_Shape.Located``), where build123d runs
    ``BRepBuilderAPI_Copy`` on it, and the record of how the shape was made kept, as it still
    names the copy's sub-shapes. Every build123d placement is a copy and a location: ``moved``,
    ``located`` and ``copy.copy`` place one (``_noting_placement``); the transforms, ``fix``,
    ``offset`` and a face's ``-`` replace its ``wrapped`` at once with what they made. So a part
    placed ten times is one B-rep and ten handles, as FreeCAD's ``App::Link`` places it, and the
    document places one prototype ten times. The kernel's own operations never change a shape
    they are given in place; a maker a model runs itself is given a copy of a placed shape first
    (``_unshared``). Every node of the source and of the copy is noted as placed (``_note_placed``)."""
    @functools.wraps(function)
    def __deepcopy__(self: Any, memo: dict) -> Any:
        from build123d.topology.shape_core import _empty_compound_at, _make_topods_compound_from_shapes

        def kernel_copy(node: Any) -> Any:
            wrapped = node.__dict__["_wrapped"]
            if node.children:  # rebuilt from the copied children
                return _empty_compound_at(wrapped.Location())
            if node.is_empty:
                return _make_topods_compound_from_shapes([])
            return wrapped.Located(wrapped.Location())

        result = self._copied(kernel_copy, memo, deep=True, keep_history=True)
        _note_tree(self, result)
        return result

    __deepcopy__.__kernel_original__ = function
    return __deepcopy__


def _noting_placement(function: Any) -> Any:
    """build123d's ``Shape._placed``, behind ``moved``, ``located`` and ``copy.copy``:
    a new object on the SAME TShape, as ``_sharing`` makes one, so
    the TShape is noted as placed (``_note_placed``) the same way. An assembly's children are
    copied without passing through ``_placed``, and each compound of the copy is a new TShape
    holding the shared ones, so every node of the source and of the copy is noted here."""
    @functools.wraps(function)
    def _placed(self: Any, wrapped: Any) -> Any:
        result = function(self, wrapped)
        _note_tree(self, result)
        return result

    _placed.__kernel_memo__ = True
    return _placed


def _note_tree(*roots: Any) -> None:
    """Every node of ``roots`` noted as placed (``_note_placed``): a copy's leaves share the
    source's TShapes, and each of its compounds is a new TShape holding them."""
    pending = list(roots)
    while pending:
        node = pending.pop()
        own = _wrapped(node)
        if own is not None:
            _note_placed(own.TShape())
        pending.extend(node.children)


def _note_placed(tshape: Any) -> None:
    """``tshape`` has a second handle now (``_sharing``): a maker that changes what it is
    given in place is given a copy of it (``_unshared``). Noted on the shape's record, or,
    for a shape no operation made, for the run."""
    state = getattr(_LOCAL, "run", None)
    made = _made_of(tshape, state)
    if made is not None:
        made.placed = True
    elif state is not None:
        state.placed.add(tshape)


def _is_placed(handle: Any, state: "_Run") -> bool:
    """Whether a placement shares ``handle``'s TShape, or the TShape of the shape holding it."""
    tshape = handle.TShape()
    if tshape in state.placed:
        return True
    made = _made_of(tshape, state)
    while made is not None:
        if made.placed:
            return True
        made = made.parent
    root = _SUBS.get(tshape)
    return root is not None and (root.placed or root.tshape in state.placed)


def _store_pcurves(result: Any, given: tuple) -> None:
    """A destructive boolean writes, into each edge it leaves on a plane, the edge's curve
    on that plane (its p-curve); a non-destructive one (``_non_destructive``) may write into
    no edge it was given, and leaves the edges it makes without one too, so every later
    query of one -- a fillet asks thousands -- projects it again. So, as the boolean
    returns, each edge of its result that is in none of its inputs -- an edge it made --
    has its p-curve on each plane of the result written once (``BRepLib``, which writes one
    only where the face is a plane and none is stored): the result's own edges, never an
    input's, so the boolean still leaves its inputs as it was given them."""
    from nanocct.TopoDS import TopoDS_Shape
    from nanocct.BRepLib import BRepLib
    from nanocct.TopExp import TopExp_Explorer
    import nanocct.TopoDS as TopoDS

    wrapped = _wrapped(result)
    if wrapped is None:
        return
    inputs: set = set()
    for shape in given:
        handle = _wrapped(shape)
        if handle is not None:
            edges = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
            TopExp.MapShapes_s(handle, TopAbs_EDGE, edges)
            find = edges.FindKey
            inputs.update(find(ordinal).TShape() for ordinal in range(1, edges.Extent() + 1))
    faces = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
    TopExp.MapShapes_s(wrapped, TopAbs_FACE, faces)
    for ordinal in range(1, faces.Extent() + 1):
        face = TopoDS.Face(faces.FindKey(ordinal))
        explorer = TopExp_Explorer(face, TopAbs_EDGE)
        while explorer.More():
            edge = TopoDS.Edge(explorer.Current())
            if edge.TShape() not in inputs:
                try:
                    BRepLib.BuildPCurveForEdgeOnPlane_s(edge, face)
                except Exception:  # noqa: BLE001 - an unwritten p-curve is projected when asked, as before
                    pass
            explorer.Next()


def _non_destructive(args: tuple, kwargs: dict) -> None:
    """Every boolean the layer sees runs non-destructive (``BOPAlgo_Options``):
    the kernel copies the sub-shapes it would change and shares the rest, so a
    boolean leaves its inputs as they were given, and what it leaves alone keeps
    its identity in the result (``kernel_trace``). Set before the call is keyed,
    so its key says what ran."""
    operation = args[3] if len(args) > 3 else kwargs.get("operation")
    if operation is not None:
        operation.SetNonDestructive(True)


def _helper(slot: str, function: Any) -> Any:
    """A constructor's kernel helper: hands back the TopoDS a constructor hit
    adopted, once, and otherwise builds as it always did."""
    @functools.wraps(function)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        adopt = getattr(_LOCAL, "adopt", None)
        if adopt is not None and adopt[0] == slot:
            _LOCAL.adopt = None
            return adopt[1]
        return function(*args, **kwargs)

    wrapper.__kernel_memo__ = True
    return wrapper


# --- the run ------------------------------------------------------------------------------


class _Run:
    """One model run: its trace, call counts, native registrations and maker
    bindings, transient results, foreign inputs and nesting depth, and how its
    features went: hits, misses and calls that ran uncached (``tally``, what the
    build's time line reports)."""

    def __init__(self, script_path: Path | None) -> None:
        self.id = next(_RUN_IDS)
        self.trace = Trace(Path(script_path).resolve().parent if script_path is not None else None)
        self.counts: dict[int, int] = {}
        self.tally = {"hits": 0, "misses": 0, "uncached": 0, "bodies_run": 0, "bodies_skipped": 0,
                      "queries_answered": 0, "queries_run": 0}
        self.depth = 0
        self.transient: dict[Any, _Made] = {}
        # Foreign inputs walked once and found to embed no persistent root, by
        # TShape, with how many children each held then (``_capture``).
        self.foreign: dict[Any, int] = {}
        # Entry reuse and eviction belong to the shared memo. The registrations
        # and feature indices already observed by this run remain its own.
        self.registered: dict[Any, _Made] = {}
        self.owners: dict[_Made, int] = {}
        self.previous: _Run | None = getattr(_LOCAL, "run", None)
        # The model whose body is running (``scope``): its calls are counted, and keyed,
        # as its own.
        self.scope: str | None = None
        # The logs of the model bodies running, innermost last (``body``), and the bodies
        # this run has run or replayed: each is in the trace once.
        self.bodies: list[_BodyLog] = []
        self.done: set[str] = set()
        # Per body, the files it read itself (``_audited``): its inputs by their bytes, and
        # those that are no regular file, which keep it running.
        self.reads: dict[str, list[str]] = {}
        self.unread: dict[str, list[str]] = {}
        # Per body, the files whose code it ran from bytes nobody read (``_hold_code``): no key.
        self.unsourced: dict[str, list[str]] = {}
        # Per body, each process it started or connected to (``_start_heard``), and what a thread it started took in
        # (``_took``): no key.
        self.started: dict[str, list[str]] = {}
        # The files read through the engine, or past it, while no body ran -- as the script loaded --
        # each with the SHA-256 of its bytes then (``build._opened``); and the working folder a relative path the
        # load named a file by resolved against (``_load_relative``), None where it named none; the folders its
        # code listed, each by what a listing of it showed then (``_listing_heard``); and the processes it started
        # or connected to (``_start_heard``), and what a thread it started took in (``_took``).
        self.loading: dict[str, str] = {}
        self.loaded_in: str | None = None
        self.listing: dict[str, str | None] = {}
        self.starting: list[str] = []
        # Per body, each file it read past the engine's readers, by the call that read it
        # (``_bypassed``): what keeps it running.
        self.bypassed: dict[str, list[tuple[str, str | None]]] = {}
        # Per body, each call it ran uncached and how many times (``_ran_uncached``): what keeps
        # it from being retained.
        self.uncached: dict[str, dict[str, int]] = {}
        # Per body this run ran or replayed: what it is made of -- its source, its checks
        # (each file it read, held to its bytes), whether those say all it read, and the
        # bodies it called -- its key in a document (``build``); and how it went, ``run``
        # or ``replayed``.
        self.keys: dict[str, tuple[str, list, bool, list[str]]] = {}
        self.statuses: dict[str, str] = {}
        # Per body this run replayed, or ran and kept: its record, whose snapshot is the result
        # as the body returned it (``placement``).
        self.records: dict[str, _Body] = {}
        # The TShapes no operation made that a placement shares (``_note_placed``).
        self.placed: set = set()
        # Per file key and site, the read of this build that decoded it (``_read_again``).
        self.decoded: dict[tuple, _Entry] = {}
        # A verifying build (``body``): every body the memo would replay runs, and its fresh
        # result is compared with the logged one; per body, how that went.
        self.verify = False
        self.verified: dict[str, str] = {}
        self.marked: list[str] = []

    def scoped(self, key_id: int) -> int:
        """A call's key as the running model's own: two bodies making the same call are
        two entries, each counted in its body."""
        return key_id if self.scope is None else _intern(("scope", self.scope, key_id))

    def count(self, key_id: int) -> int:
        n = self.counts.get(key_id, 0) + 1
        self.counts[key_id] = n
        return n

    def made_by(self, tshape: Any) -> int | None:
        """The feature of this run that made ``tshape``, or None."""
        made = _made_of(tshape, self)
        if made is None:
            return None
        return self.owners.get(made.root())

    def feature_of(self, shape: Any) -> int | None:
        """The feature that made ``shape``: the one that returned the object, else
        the maker of its TShape, else that of the shape it was extracted from."""
        index = self.trace.feature_of(shape)
        if index is not None:
            return index
        wrapped = _wrapped(shape)
        if wrapped is not None:
            index = self.made_by(wrapped.TShape())
            if index is not None:
                return index
        parent = getattr(shape, "topo_parent", None) if hasattr(shape, "__dict__") else None
        return self.feature_of(parent) if parent is not None and parent is not shape else None

    def account(self, handle: Any) -> tuple[dict[str, Any] | None, dict[str, int]]:
        """The lineage of one part this run made (``trace.Trace.account``): its element
        names by ordinal, None when no feature of the run made it, and the feature of the
        run, by index, each feature name of the lineage stands for. ``handle`` is the
        part's ``TopoDS_Shape``; its location is not part of it."""
        from nanocct.TopLoc import TopLoc_Location

        return self.trace.account(handle.Located(TopLoc_Location()), self.made_by, self.holder)

    def placement(self, name: str) -> Any:
        """A new placement of what body ``name`` returned in this run, as it returned it (its
        record's snapshot, ``_ShapeState.fresh``), leaving the objects it returned as the run
        holds them now; None for a body this run neither replayed nor ran and kept."""
        record = self.records.get(name)
        return None if record is None else record.snapshot.fresh()

    def holder(self, shape: Any) -> int | None:
        """The feature of this run whose result holds ``shape`` as a sub-shape (``_SUBS``,
        by its own TShape or its first face's): a part an assembly's copy holds, which no
        call returned itself."""
        from nanocct.TopExp import TopExp_Explorer

        root = _SUBS.get(shape.TShape())
        if root is None:
            explorer = TopExp_Explorer(shape, TopAbs_FACE)
            if explorer.More():
                root = _SUBS.get(explorer.Current().TShape())
        return None if root is None or root.tainted else self.owners.get(root)


@contextlib.contextmanager
def scope(name: str) -> Iterator[None]:
    """Inside it, the calls of this thread's run are the model ``name``'s own: counted
    from its first, and keyed with its name. A child's body opens its own scope and the
    parent's resumes after it, so neither shifts the other's ordinals."""
    state = getattr(_LOCAL, "run", None)
    if state is None:
        yield
        return
    previous, saved = state.scope, state.counts
    state.scope, state.counts = name, {}
    try:
        yield
    finally:
        state.scope, state.counts = previous, saved


@contextlib.contextmanager
def run(script_path: Path | None = None, *, program: str | None = None, model: Any = None) -> Iterator[_Run]:
    """A model run on this thread: inside it every patched call from the
    model's code is a feature, and a hit when the memo has one. ``script_path``
    is the model's script, whose folder feature paths are relative to. The run's
    ``tally`` says how its calls went: hits, misses, calls that ran uncached.
    ``program`` names the calling program's run and ``model`` what this run builds: runs of
    one program building models it has not built in its pass count as one (``_mark``). The
    outermost run is a build: the digests of the files it hashes are its own, gone with it
    (``_digest``)."""
    install()
    state = _Run(script_path)
    previous = getattr(_LOCAL, "run", None)
    outermost = previous is None
    digests = _Digests()
    if outermost:
        _mark(program, model)
        _LOCAL.digests = _DIGESTS[id(digests)] = digests
    _LOCAL.run = _BUILDING[id(state)] = state
    try:
        yield state
    finally:
        _LOCAL.run = previous
        _BUILDING.pop(id(state), None)
        state.trace.release()
        if outermost:
            _LOCAL.digests = None
            _DIGESTS.pop(id(digests), None)
            _sweep()


def _mark(program: str | None = None, model: Any = None) -> None:
    """A run begins: a marker at the end of both LRU orders. What the run hits, makes or
    keys moves behind it. A run of the program whose pass the last marker began, building a
    model that pass has not built, joins the pass: the marker stands, and what the run
    touches moves behind it, so the pass is one of the ``RUNS_KEPT`` however many models it
    builds."""
    with _LOCK:
        if program is not None and program == _PASS["program"] and model not in _PASS["models"] and _MARKS:
            _PASS["models"].add(model)
            return
        _PASS["program"], _PASS["models"] = program, {model}
    generation = next(_GENERATIONS)
    with _LOCK:
        _MEMO[(-generation, 0)] = None  # type: ignore[assignment]
        _KEY_IDS[("run", -generation)] = -generation
        _MARKS.append(generation)


def _sweep() -> None:
    """A run ended: forget every entry and key no run of the last ``RUNS_KEPT`` touched --
    all that lies in front of the oldest kept run's marker, the earlier markers with it."""
    with _LOCK:
        if len(_MARKS) <= RUNS_KEPT:
            return
        oldest = _MARKS[-RUNS_KEPT]
        del _MARKS[:-RUNS_KEPT]
        stop = (-oldest, 0)
        while _MEMO:
            key, entry = next(iter(_MEMO.items()))
            if key == stop:
                break
            _MEMO.popitem(last=False)
            if entry is not None:
                _drop(entry)
        for name in [name for name, body in _BODIES.items() if body.generation < oldest]:
            del _BODIES[name]
        stop_key = ("run", -oldest)
        while _KEY_IDS:
            key = next(iter(_KEY_IDS))
            if key == stop_key:
                break
            _KEY_IDS.popitem(last=False)


def stats() -> dict[str, int]:
    with _LOCK:
        return dict(_STATS, entries=len(_MEMO), registry=len(_REGISTRY))


def clear() -> None:
    """Forget every entry, so the next run computes everything."""
    with _LOCK:
        _MEMO.clear()
        _MARKS.clear()
        _PASS["program"], _PASS["models"] = None, set()
        _BODIES.clear()
        _ALWAYS.clear()
        _REGISTRY.clear()
        _LEDGER.clear()
        _KEY_IDS.clear()
        _MAPS.clear()
        _ORDINALS.clear()
        _STATE.clear()
        _SUBS.clear()


# --- bodies -------------------------------------------------------------------------------


class _BodyLog:
    """What one run of a model body did, kept to replay it (**Bodies**): its events in
    order -- ``("call", entry, op, frame, inputs, results, labels, *objects, *handles,
    *results, *returned)`` for a call it hit or made (one flat tuple: a log holds tens of
    thousands, and the collector walks every container), ``("maker", entry, frame, op, *objects)`` for a maker
    it ran, ``("body", record)`` for a body it called -- the checks its bytes are held to (a
    callable and what it answered), the keys it interned and, apart, their ids, and whether
    it can be replayed."""

    __slots__ = ("events", "checks", "held", "keys", "ids", "retainable", "reads", "unread", "keyed", "children",
                 "bypassed", "uncached", "code", "unsourced", "folder", "relative", "listed", "started")

    def __init__(self) -> None:
        # The working folder the body began in, and whether it named a file by a path relative to it
        # (``_relative_named``): what such a path names is that folder's file.
        self.folder = _working_folder()
        self.relative = False
        self.events: list[tuple] = []
        # Its checks, each once (``_hold``), and what tells them apart.
        self.checks: list[tuple[Callable[[], Any], Any]] = []
        self.held: set = set()
        self.keys: list[tuple] = []
        self.ids = array.array("q")
        self.retainable = True
        # Whether the body's key -- its source and its checks -- says all it read: false for
        # a body that read what has no bytes to hold (a pipe, a file that moved under it, a
        # file read past the engine's readers, another process), or that called such a body. A body run plain
        # is still keyed: it is not kept to replay, but what it makes is a function of its
        # key (``Run.keys``).
        self.keyed = True
        # The bodies it called, run, replayed or placed again, in order.
        self.children: list[str] = []
        # The files the body read itself (``_audited``): each regular one with the digest of its
        # bytes when opened (``None``: missing), and those that are no regular file.
        self.reads: dict[str, tuple | None] = {}
        self.unread: list[str] = []
        # The folders it listed (``_listing_heard``), each by what a listing of it showed then, or None: missing.
        self.listed: dict[str, str | None] = {}
        # The processes it started or connected to (``_start_heard``), and what a thread it started took in
        # (``_took``), as the build says each: they leave it no key.
        self.started: list[str] = []
        # The files it read past the engine's readers, each with the call (``_bypassed``).
        self.bypassed: list[tuple[str, str | None]] = []
        # The calls it ran uncached, each with how many times (``_ran_uncached``).
        self.uncached: dict[str, int] = {}
        # The first-party files whose code the body loaded while it ran (``_audited``,
        # ``loaded_code``), in order; and those whose code ran from bytes nobody read (``_hold_code``).
        self.code: dict[str, None] = {}
        self.unsourced: list[str] = []


class _Body:
    """A model body's last run in this process: what its caller said it is made of, its
    log, its result as it returned it, and the last outermost run that used it; the
    TShapes of the shapes it was given (``inputs``, a ``@memo`` call's), and whether a call
    of it may be replayed (``direct``: false for a ``@memo`` function that returned no
    geometry, whose log is kept only for the bodies that called it)."""

    __slots__ = ("name", "source", "log", "snapshot", "generation", "inputs", "direct", "serial", "harvest")

    def __init__(self, name: str, source: str, log: _BodyLog, snapshot: Any, generation: int,
                 inputs: tuple = ()) -> None:
        self.name, self.source, self.log, self.snapshot, self.generation = name, source, log, snapshot, generation
        self.inputs, self.direct = inputs, True
        # Which run of the body this is, process-wide: a replay keeps it, a run makes another
        # (``adopt``: what the shapes its run made past the engine are keyed by).
        self.serial = next(_SERIALS)
        # A model body's harvest (``harvest_of``): what the build made of its result's joints,
        # sequences and animations, with the tree it was made of and the files the sequences'
        # functions read. A run of the body makes a record without one.
        self.harvest: tuple | None = None


# Per model body, by its caller's name for it: the body's last run, kept while one of the
# last ``RUNS_KEPT`` outermost runs used it (``_sweep``).
_BODIES: dict[str, _Body] = {}
_SERIALS = itertools.count(1)
# Per function a verifying build found impure (``body``'s ``family``): it runs on every
# call for the worker's life, and so do the bodies that call it. With why.
_ALWAYS: dict[str, str] = {}


def body(name: str, source: Callable[[], str], function: Callable[[], Any], *, inputs: tuple = (),
         family: str | None = None, closing: Callable[[list[str]], list] | None = None) -> Any:
    """Run a model body, or replay its last run (**Bodies**). ``name`` is the body's
    identity, ``source()`` a digest of the code it is made of (asked only when bodies are
    kept); the files it reads through the memo are held to their bytes here. Outside a
    run, or with hits off, it is called. ``inputs`` are the TShapes of the shapes a
    ``@memo`` call was given: a replay needs the very ones the logged run had. ``family``
    is the function's identity apart from its arguments: what a verification that finds
    it impure marks to run always (``_ALWAYS``). ``closing`` says, when the body returns, what
    code it is made of beyond its source (``_hold_code``).

    A verifying run (``_Run.verify``) runs a body it would replay and compares the fresh
    result's geometry with the logged one (``_geometry``): a body whose result differs is
    named in ``_Run.verified`` and its function marked."""
    state = getattr(_LOCAL, "run", None)
    if state is None or not enabled():
        return function()
    if os.environ.get("CAD_ENGINE_BODIES", "1").strip() == "0":
        # Bodies off: every body runs, its calls hit one by one, nothing is logged.
        try:
            return function()
        finally:
            _STATS["bodies_run"] += 1
            state.tally["bodies_run"] += 1
    source = source()
    family = name if family is None else family
    record = _BODIES.get(name)
    logged = None
    if (record is not None and record.source == source and record.direct and record.inputs == inputs
            and family not in _ALWAYS and _replayable(record)):
        if not state.verify:
            state.done.discard(name)
            result = _replay(record, state)
            if state.bodies:
                parent = state.bodies[-1]
                parent.events.append(("body", record))
                _hold(parent, record.log.checks)
                parent.children.append(name)
            return result
        logged = _logged_geometry(record.snapshot)
    marked = len(state.marked)
    log = _BodyLog()
    state.done.add(name)
    state.bodies.append(log)
    uncached, errors = state.tally["uncached"], _STATS["errors"]
    try:
        result = function()
    except BaseException:
        if len(state.bodies) > 1:
            state.bodies[-2].retainable = state.bodies[-2].keyed = False
        raise
    finally:
        state.bodies.pop()
    _hold_code(log, closing)
    if log.reads or log.listed:
        _hold_reads(log, state)
    if log.reads:
        state.reads[name] = list(log.reads)
    state.keys[name] = (source, list(log.checks), log.keyed, list(log.children))
    state.statuses[name] = "run"
    if log.unread:
        state.unread[name] = list(dict.fromkeys(log.unread))
    if log.unsourced:
        state.unsourced[name] = list(dict.fromkeys(log.unsourced))
    if log.started:
        state.started[name] = list(dict.fromkeys(log.started))
    if log.bypassed:
        state.bypassed[name] = list(log.bypassed)
    if log.uncached:
        state.uncached[name] = dict(log.uncached)
    _STATS["bodies_run"] += 1
    state.tally["bodies_run"] += 1
    if logged is not None:
        differs = _differs(logged, _geometry(result))
        if not differs:
            state.verified[name] = "same"
        elif len(state.marked) > marked:
            # A body it called differed: that one is marked, and this one runs with it.
            state.verified[name] = "follows " + ", ".join(
                os.path.basename(script) + "::" + function
                for script, _, function in (found.rpartition("::") for found in state.marked[marked:]))
        else:
            state.verified[name] = "differs: " + differs
            _ALWAYS[family] = differs
            state.marked.append(family)
    snapshot = None
    if (log.retainable and state.tally["uncached"] == uncached and _STATS["errors"] == errors
            and family not in _ALWAYS):
        try:
            snapshot = _snapshot(result)
        except _Unkeyable:
            snapshot = None
    with _LOCK:
        if snapshot is None:
            _BODIES.pop(name, None)
            state.records.pop(name, None)
        else:
            _BODIES[name] = state.records[name] = _Body(name, source, log, snapshot, _MARKS[-1] if _MARKS else 0,
                                                        inputs)
    if state.bodies:
        parent = state.bodies[-1]
        # Its checks are the caller's too, kept or not: the caller's key says all it read.
        _hold(parent, log.checks)
        parent.children.append(name)
        if not log.keyed:
            parent.keyed = False
        if snapshot is None:
            parent.retainable = False
        else:
            parent.events.append(("body", _BODIES[name]))
    return result


def direct(name: str) -> None:
    """The body just run returned what a call of it cannot be replayed to (a ``@memo``
    function's result that is no geometry): its log stays, for the bodies that called it,
    but a call of it runs."""
    record = _BODIES.get(name)
    if record is not None:
        record.direct = False


def adopt(name: str, result: Any) -> Any:
    """A kept ``@memo`` call's result whose shapes its run made past the engine -- OCCT's own
    makers, which no key names -- as one operation of the caller's: keyed by the call (its
    name, which holds its arguments' digest) and by which run of it made them (``_Body.serial``),
    and registered, so what the caller makes of them is keyed and kept too. A replay of the call
    hands back those very shapes, and the operation is a hit; a run of it makes others, and a
    miss. A result any shape of which the memo made already, a call not kept, or none running:
    ``result`` as it is."""
    state = getattr(_LOCAL, "run", None)
    if state is None or state.depth or not enabled() or os.environ.get("CAD_ENGINE_BODIES", "1").strip() == "0":
        return result
    record = _BODIES.get(name)
    if record is None or not record.direct:
        return result
    Shape = _build123d().Shape
    shapes = list(result.values()) if isinstance(result, dict) else list(result) if isinstance(result, (list, tuple)) else [result]
    for shape in shapes:
        wrapped = _wrapped(shape) if isinstance(shape, Shape) else None
        if wrapped is None or _made_of(wrapped.TShape(), state) is not None or wrapped.TShape() in _SUBS:
            return result
    if isinstance(result, dict):
        names = list(result)
        made = _call(state, "memo", "function", lambda _name, _serial: [result[key] for key in names],
                     (name, record.serial), {})
        return dict(zip(names, made))
    return _call(state, "memo", "function", lambda _name, _serial: result, (name, record.serial), {})


def always() -> dict[str, str]:
    """The functions a verification found impure, each with why: they run on every call."""
    return dict(_ALWAYS)


# --- a model body's harvest -----------------------------------------------------------------


def harvest_of(state: _Run, name: str, tree: Any) -> tuple[Any, list] | None:
    """What the build made of model body ``name``'s result the last time (``keep_harvest``):
    the harvest and the checks of the files its sequences' functions read. Only when this run
    replayed the very run the harvest was made from (``_Body.serial``: a run makes another
    record), ``tree`` (the result's structure, as ``document.collect`` keys it) is the one it
    was made of, and every file those functions read has its bytes still. Else None: a run,
    a verifying run, a run with retention off, a file changed. ``state`` is the build's run,
    asked as its files are written, after it."""
    if (state.verify or not enabled() or state.statuses.get(name) != "replayed"
            or os.environ.get("CAD_ENGINE_BODIES", "1").strip() == "0"):
        return None
    record = _BODIES.get(name)
    if record is None or record.harvest is None or state.records.get(name) is not record:
        return None
    held_tree, harvest, checks = record.harvest
    if held_tree != tree:
        return None
    state.depth += 1
    try:
        for check, expected in checks:
            try:
                if check() != expected:
                    return None
            except _Unkeyable:
                return None
    finally:
        state.depth -= 1
    return harvest, checks


def keep_harvest(state: _Run, name: str, tree: Any, harvest: Any, checks: list, keyed: bool) -> None:
    """Keep the harvest of body ``name``'s result beside the body's run in this process
    (``harvest_of``), in memory only: gone with the record. Not kept where the sampled
    functions read what cannot be held to its bytes (``keyed``), or where this run's record of
    the body is not the one in the memo (a body not retained)."""
    if state.verify or not keyed or not enabled():
        return
    record = _BODIES.get(name)
    if record is None or state.records.get(name) is not record:
        return
    record.harvest = (tree, harvest, list(checks))


# --- the files a motion's function reads ---------------------------------------------------


class MotionReads:
    """The files the function motions of one model's document opened while they were sampled
    (``listened``), each held to its bytes as a body's reads are (``checks``), and whether they
    say all the functions read (``keyed``: false for a read of what is no regular file, past the
    engine's readers, or of a file that moved while it was read): inputs of the model's closure."""

    def __init__(self) -> None:
        self.checks: list[tuple[Callable[[], Any], Any]] = []
        self.held: set = set()
        self.keyed = True


@contextlib.contextmanager
def motion_reads() -> Iterator[MotionReads]:
    """Inside it, what this thread's harvest samples (``listened``) is heard into the one
    ``MotionReads`` it yields."""
    found = MotionReads()
    previous = getattr(_LOCAL, "motions", None)
    _LOCAL.motions = found
    try:
        yield found
    finally:
        _LOCAL.motions = previous


def listened(sample: Callable[[], list]) -> list:
    """A function motion's samples (``sample()``), the files its function opens heard while it
    is sampled (``_audited``) and held to their bytes in the ``motion_reads`` around it; outside
    one, or with retention off, just sampled."""
    held_by = getattr(_LOCAL, "motions", None)
    if held_by is None or not enabled() or os.environ.get("CAD_ENGINE_BODIES", "1").strip() == "0":
        return sample()
    log = _BodyLog()
    previous = getattr(_LOCAL, "sampling", None)
    _LOCAL.sampling = _BUILDING[id(log)] = log
    try:
        keys = sample()
    finally:
        _LOCAL.sampling = previous
        _BUILDING.pop(id(log), None)
    if log.reads or log.listed:
        _hold_reads(log, None)
    _hold(held_by, log.checks)
    if log.unread or log.bypassed or not log.retainable:
        held_by.keyed = False
    return keys


# --- a ``@memo`` call's arguments ------------------------------------------------------------

Unkeyable = _Unkeyable
# The most values a ``@memo`` call's arguments may hold, counted through its containers:
# past it the call is not keyed, and runs.
ARGUMENT_VALUES = 10_000
# build123d's value types, keyed by value (``_normalize``).
_VALUE_TYPES = frozenset({"Location", "Vector", "Axis", "Plane", "Color", "Rotation", "Pos", "Rot", "Matrix"})


def call_key(args: tuple, kwargs: dict) -> tuple[str, tuple]:
    """A ``@memo`` call's arguments as a digest, snapshotted now, and the TShapes of the
    shapes among them (what a replay must be given again). Plain values -- None, bools,
    numbers, strings, and tuples, lists and dicts of them -- by value, in order; an enum,
    a ``Path``; build123d's value types (``Location``, ``Vector``, ``Axis``, ``Plane``,
    ``Color``...) and a ``Material`` by value; a shape this process's operations made by
    its key (``_shape_key``). Anything else -- a callable, an arbitrary object, a shape
    made outside the memo, more than ``ARGUMENT_VALUES`` values -- raises ``Unkeyable``
    with why: the call runs."""
    state = getattr(_LOCAL, "run", None)
    if state is None:
        raise _Unkeyable("no build is running")
    budget = [ARGUMENT_VALUES]
    tshapes: list = []
    key = (tuple(_argument(value, state, budget, tshapes) for value in args),
           tuple((name, _argument(value, state, budget, tshapes)) for name, value in sorted(kwargs.items())))
    return hashlib.blake2b(repr(key).encode(), digest_size=10).hexdigest(), tuple(tshapes)


def _argument(value: Any, state: _Run, budget: list[int], tshapes: list) -> Any:
    budget[0] -= 1
    if budget[0] < 0:
        raise _Unkeyable(f"its arguments hold more than {ARGUMENT_VALUES} values")
    kind = type(value)
    if value is None or kind in (bool, int, float, str, bytes):
        return (kind.__name__, _normalize(value, state))
    if kind is tuple or kind is list:
        return (kind.__name__, tuple(_argument(item, state, budget, tshapes) for item in value))
    if kind is dict:
        return ("dict", tuple((_argument(name, state, budget, tshapes), _argument(item, state, budget, tshapes))
                              for name, item in value.items()))
    if isinstance(value, (enum.Enum, Path)):
        return _normalize(value, state)
    if isinstance(value, _build123d().Shape):
        try:
            found = _normalize(value, state)
        except _Unkeyable as error:
            raise _Unkeyable(f"a shape argument the memo cannot key ({error})") from None
        tshapes.extend(_wrapped(shape).TShape() for shape in _result_shapes(value) if _wrapped(shape) is not None)
        return found
    module = kind.__module__ or ""
    if (module.startswith("build123d") and kind.__name__ in _VALUE_TYPES) or (
            module == "bd_materials.finished" and kind.__name__ == "FinishedMaterial"):
        return _normalize(value, state)
    what = "a callable" if callable(value) else "an object"
    raise _Unkeyable(f"{what} argument ({module}.{kind.__qualname__}): not a value the memo keys")


def geometric(value: Any) -> bool:
    """Whether a result is geometry: a shape, or a tuple, list or dict whose leaves are."""
    if isinstance(value, _build123d().Shape):
        return True
    if isinstance(value, (list, tuple)):
        return all(geometric(item) for item in value)
    if isinstance(value, dict):
        return all(geometric(item) for item in value.values())
    return False


def _geometry(value: Any) -> Any:
    """What a verification compares of a result: per shape its class, label, colour, paints,
    material, placement and orientation, and its children or, for a leaf, its shape."""
    Shape = _build123d().Shape
    if isinstance(value, Shape):
        attrs = value.__dict__
        return _shape_geometry(type(value).__name__, attrs, attrs.get("_wrapped"),
                               [_geometry(child) for child in attrs.get("_NodeMixin__children") or ()])
    if isinstance(value, (list, tuple)):
        return (type(value).__name__, tuple(_geometry(item) for item in value))
    if isinstance(value, dict):
        return ("dict", tuple((repr(name), _geometry(item)) for name, item in value.items()))
    return ("value", repr(value))


def _logged_geometry(snapshot: Any) -> Any:
    """``_geometry`` of a body's logged result, read off its snapshot: restoring it would
    change live objects the fresh run is about to be handed (a child's result the body
    relabelled, moved or regrouped)."""
    if isinstance(snapshot, _ShapeState):
        return _shape_geometry(type(snapshot.obj).__name__, snapshot.attrs, snapshot.wrapped,
                               [_logged_geometry(child) for child in snapshot.children or ()])
    if isinstance(snapshot, _Sequence):
        return (snapshot.container.__name__, tuple(_logged_geometry(item) for item in snapshot.items))
    if isinstance(snapshot, _Mapping):
        return ("dict", tuple((repr(name), _logged_geometry(item)) for name, item in snapshot.items))
    return ("value", repr(snapshot.value))


def _shape_geometry(kind: str, attrs: dict, wrapped: Any, children: list) -> tuple:
    from cad._engine.document import material_key

    color = attrs.get("_color")
    head = (kind, attrs.get("label"), None if color is None else tuple(color),
            repr(sorted((attrs.get(FACE_COLORS) or {}).items())), material_key(attrs.get("_material")),
            tuple((o, material_key(m)) for o, m in sorted((attrs.get(FACE_MATERIALS) or {}).items())),
            None if wrapped is None else (_location_key(wrapped), int(wrapped.Orientation())))
    if children:
        return ("shape", head, tuple(children))
    from nanocct.TopLoc import TopLoc_Location

    return ("shape", head, None if wrapped is None else _Leaf(wrapped.Located(TopLoc_Location())))


class _Leaf:
    """A leaf shape a verification compares: the same TShape is the same geometry; another
    the same binary BRep (``_brep``), else the same geometry in another order
    of the BRep's entries (``_measured``): OCCT's parallel booleans and a replayed body can
    write one shape's sub-shapes in another order, the faces, edges and vertices alike."""

    __slots__ = ("shape",)

    def __init__(self, shape: Any) -> None:
        self.shape = shape

    def same(self, other: "_Leaf") -> bool:
        if self.shape.TShape() == other.shape.TShape():
            return True
        return _brep(self.shape) == _brep(other.shape) or _measured(self.shape) == _measured(other.shape)


def _brep(shape: Any) -> bytes:
    """A shape's binary BRep with its bookkeeping flags at one value (``mesh._settled``): one shape's bytes, compared
    with another's in this process, never a key."""
    from nanocct.BinTools import BinTools, BinTools_FormatVersion_VERSION_4

    from cad._engine.mesh import _settled

    with _settled(shape):
        return BinTools.Write_s(shape, False, False, BinTools_FormatVersion_VERSION_4)


def _measured(shape: Any) -> tuple:
    """A shape's geometry with no order: its solids, shells, faces, edges and vertices
    counted, and per face its area and centre, per edge its length and centre, per vertex its
    point, each rounded to 1e-6 and sorted. Two shapes alike but for the order of their BRep's
    entries measure alike; a value one unit in its last place apart may round apart, which
    reads as other geometry (the safe side)."""
    from nanocct.BRep import BRep_Tool
    from nanocct.BRepGProp import BRepGProp
    from nanocct.GProp import GProp_GProps
    from nanocct.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID, TopAbs_VERTEX
    from nanocct.TopExp import TopExp
    import nanocct.TopoDS as TopoDS

    def each(kind: Any) -> list:
        from nanocct.TopoDS import TopoDS_Shape
        found = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
        TopExp.MapShapes_s(shape, kind, found)
        return [found.FindKey(index) for index in range(1, found.Size() + 1)]

    def rounded(*values: float) -> tuple:
        return tuple(round(value, 6) + 0.0 for value in values)

    def props(sub: Any, surface: bool) -> tuple:
        found = GProp_GProps()
        (BRepGProp.SurfaceProperties_s if surface else BRepGProp.LinearProperties_s)(sub, found)
        centre = found.CentreOfMass()
        return rounded(found.Mass(), centre.X(), centre.Y(), centre.Z())

    counts = tuple(len(each(kind)) for kind in (TopAbs_SOLID, TopAbs_SHELL))
    faces = sorted(props(face, True) for face in each(TopAbs_FACE))
    edges = sorted(props(edge, False) for edge in each(TopAbs_EDGE))
    points = sorted(rounded(*BRep_Tool.Pnt_s(TopoDS.Vertex(vertex)).Coord__float__float__float()) for vertex in each(TopAbs_VERTEX))
    return counts, tuple(faces), tuple(edges), tuple(points)


def _differs(logged: Any, fresh: Any, where: str = "the result") -> str | None:
    """Where a fresh result's geometry (``_geometry``) is not the logged one's, or None."""
    if type(logged) is not type(fresh):
        return f"{where} is another kind of value"
    if isinstance(logged, _Leaf):
        return None if logged.same(fresh) else f"{where} has other geometry"
    if not isinstance(logged, tuple):
        return None if logged == fresh else f"{where} differs"
    if len(logged) != len(fresh):
        return f"{where} holds another number of items"
    if len(logged) == 3 and logged[0] == "shape":
        name = logged[1][1] or logged[1][0]
        if logged[1] != fresh[1]:
            return f"{where} ({name}) has another label, colour, material or placement"
        return _differs(logged[2], fresh[2], f"{where} > {name}")
    for a, b in zip(logged, fresh):
        found = _differs(a, b, where)
        if found:
            return found
    return None


def used(name: str) -> None:
    """A body is handed a result another body made earlier in this run (a child model
    called again): replaying it needs that body's run too, and its bytes count."""
    state = getattr(_LOCAL, "run", None)
    if state is None or not state.bodies:
        return
    record = _BODIES.get(name)
    parent = state.bodies[-1]
    parent.children.append(name)
    if record is None:
        parent.retainable = False
        known = state.keys.get(name)
        if known is None or not known[2]:
            parent.keyed = False
        else:
            _hold(parent, known[1])
    else:
        parent.events.append(("body", record))
        _hold(parent, record.log.checks)
        if record.log.reads:
            state.reads[name] = list(record.log.reads)


def replayable(name: str, source: str) -> bool:
    """Whether ``body(name, ...)``, its source ``source``, would replay the body's last run
    in this process rather than run it."""
    if not enabled() or os.environ.get("CAD_ENGINE_BODIES", "1").strip() == "0":
        return False
    record = _BODIES.get(name)
    return record is not None and record.source == source and _replayable(record)


def recipe(check: Callable[[], Any]) -> tuple | None:
    """What one of a body's checks reads, as a document can name it: ``("file", path)`` for
    a file read through the engine (``read_step``, the importers), ``("read", path)`` for
    one the body opened itself, ``("list", path)`` for a folder it, or the load it is held to, listed,
    ``("font", font, path, style)`` for a text's font, ``("folder",)`` for the working
    folder a relative path it named resolved against (``_relative_named``); None for a check no document can name
    (bytes handed to an importer)."""
    if isinstance(check, _ReadInput):
        return ("read", check.path)
    if isinstance(check, _ListInput):
        return ("list", check.path)
    if isinstance(check, _FolderInput):
        return ("folder",)
    if isinstance(check, functools.partial) and not check.keywords:
        if check.func is _file_key and len(check.args) == 1 and not isinstance(check.args[0], (bytes, bytearray)):
            return ("file", os.path.abspath(os.fspath(check.args[0])))
        if check.func is _font_key and len(check.args) == 3:
            font, path, style = check.args
            if font is not None and not isinstance(font, str):
                return None
            return ("font", font, None if path is None else os.path.abspath(os.fspath(path)),
                    None if style is None else style.name)
    return None


def recheck(found: tuple) -> Any:
    """What the check a recipe names (``recipe``) answers now -- a file's digest, or
    ``None`` for one gone (a body's own read), a folder's listing, the working folder -- raising for one that cannot
    be read."""
    kind = found[0]
    if kind == "file":
        return _file_key(found[1])
    if kind == "read":
        return _ReadInput(found[1], None)()
    if kind == "list":
        return _listing(found[1])
    if kind == "folder":
        return _FOLDER()
    if kind == "font":
        style = None
        if found[3] is not None:
            from build123d import FontStyle

            style = FontStyle[found[3]]
        return _font_key(found[1], found[2], style)
    raise ValueError(f"no check reads {kind!r}")


def _replayable(record: _Body) -> bool:
    """Whether every entry the body's run hit or made is still the memo's, and every file
    it read still has the bytes it read."""
    pending = [record]
    with _LOCK:
        while pending:
            log = pending.pop().log
            for event in log.events:
                if event[0] == "body":
                    pending.append(event[1])
                elif _MEMO.get(event[1].key) is not event[1]:
                    return False
    # A check reads the file a body read, to hash it again: the engine's own read, never one
    # of the running body's (``_audited``).
    state = getattr(_LOCAL, "run", None)
    if state is not None:
        state.depth += 1
    try:
        for check, expected in record.log.checks:
            try:
                if check() != expected:
                    return False
            except _Unkeyable:
                return False
    finally:
        if state is not None:
            state.depth -= 1
    return True


def keep(name: str) -> None:
    """Body ``name`` and every body it called count as used by this run, as a replay counts
    them, and are not replayed: their entries and keys move behind this run's marker and
    their records take its generation. A build that takes its model's document from memory
    (``build._previous``) so leaves the memo holding what an edit after it replays."""
    record = _BODIES.get(name)
    if record is None:
        return
    generation = _MARKS[-1] if _MARKS else 0
    pending, seen = [record], set()
    with _LOCK:
        while pending:
            current = pending.pop()
            if current.name in seen:
                continue
            seen.add(current.name)
            for event in current.log.events:
                if event[0] == "body":
                    pending.append(event[1])
                elif _MEMO.get(event[1].key) is event[1]:
                    _MEMO.move_to_end(event[1].key)
            for key, found in zip(current.log.keys, current.log.ids):
                _KEY_IDS[key] = found
                _KEY_IDS.move_to_end(key)
            if _BODIES.get(current.name) is current:
                current.generation = generation


def _replay(record: _Body, state: _Run) -> Any:
    """The body's last run, again, without its code: each entry bound to this run as a hit
    binds it and each feature recorded as it was; the result restored as it returned."""
    generation = _MARKS[-1] if _MARKS else 0
    for event in record.log.events:
        kind = event[0]
        if kind == "call":
            _, entry, op, frame, n_in, n_out, labels = event[:7]
            objects, handles = event[7:7 + n_in], event[7 + n_in:7 + n_in + n_out]
            results, returned = event[7 + n_in + n_out:7 + n_in + 2 * n_out], event[7 + n_in + 2 * n_out:]
            inputs = state.trace.given(objects, state.feature_of)
            _rebind(entry, state)
            inputs = [(shape, index, kept) for (shape, index, _handle), kept in zip(inputs, entry.handles)]
            feature = state.trace.record(op, frame, inputs, results, returned, labels=labels, result_handles=handles)
            feature.history = entry.history
            copied = _copy_origins(feature, state)
            entry.refresh(feature.index, state, copied)
            _decoded(state, entry)
        elif kind == "maker":
            entry, frame, op = event[1:4]
            inputs = state.trace.given(event[4:], state.feature_of) if op is not None else None
            _rebind(entry, state)
            feature = None
            if op is not None:
                inputs = [(shape, index, kept) for (shape, index, _handle), kept in zip(inputs, entry.handles)]
                feature = state.trace.record(op, frame, inputs, [], result_handles=[entry.snapshot.restore()])
                feature.history = entry.history
                _copy_origins(feature, state)
            entry.refresh(None if feature is None else feature.index, state, {})
        elif event[1].name not in state.done:
            _replay(event[1], state)
    with _LOCK:
        for key, found in zip(record.log.keys, record.log.ids):
            _KEY_IDS[key] = found
            _KEY_IDS.move_to_end(key)
    record.generation = generation
    state.records[record.name] = record
    state.done.add(record.name)
    state.keys[record.name] = (record.source, list(record.log.checks), record.log.keyed, list(record.log.children))
    state.statuses[record.name] = "replayed"
    if record.log.reads:
        state.reads[record.name] = list(record.log.reads)
    _STATS["bodies_skipped"] += 1
    state.tally["bodies_skipped"] += 1
    return record.snapshot.restore()


def _rebind(entry: "_Entry", state: _Run) -> None:
    """What a hit does to an entry's shapes: its makers back to the state its operation
    returned, its effects on its inputs applied again, its place in the memo's order."""
    _reset(entry.made, state.id)
    for index, effect in entry.effects:
        made = _made_of(entry.inputs[index], state)
        effect.apply(state.id, None if made is None else made.root())
        if made is not None:
            made.effects.append(effect)
    for made in entry.made:
        made.born = next(_SEQUENCE)
    with _LOCK:
        _MEMO.move_to_end(entry.key)


def _log_call(state: _Run, entry: "_Entry", op: str, frame: tuple, inputs: list, feature: Any,
              results: list, returned: list) -> None:
    objects = [shape for shape, _index, _handle in inputs]
    labels = [getattr(shape, "__dict__", {}).get("label") for shape in objects]
    state.bodies[-1].events.append(("call", entry, op, frame, len(objects), len(feature.results), tuple(labels),
                                    *objects, *feature.results, *results, *returned))


# --- the call -----------------------------------------------------------------------------


def _call(state: _Run, label: str, kind: str, function: Any, args: tuple, kwargs: dict) -> Any:
    if kind == "constructor" and not _constructs(label, args, kwargs):
        return function(*args, **kwargs)
    frame = state.trace.frame()
    if frame is None:
        return function(*args, **kwargs)
    state.depth += 1
    try:
        op = _op_name(label, kind, args, kwargs)
        shapes = _shape_args(_key_args(label, kind, args), kwargs)
        # The memo is an optimization and never the reason a build fails: a key,
        # a capture or a snapshot that cannot be taken makes the call run plain,
        # counted under errors, and the call is still a feature. With the memo
        # off a call is keyed as ever and never hits: identity is the same either way.
        key_id = None
        try:
            key_id = _intern(_build_key(label, kind, function, args, kwargs, state))
        except _Unkeyable:
            _STATS["unkeyable"] += 1
        except Exception:  # noqa: BLE001
            _STATS["errors"] += 1
        if key_id is None:
            return _plain(state, op, frame, kind, shapes, function, args, kwargs, capture=True)
        inputs = state.trace.given(shapes, state.feature_of)
        raw, key_id = key_id, state.scoped(key_id)
        n = state.count(key_id)
        entry = None
        if enabled():
            with _LOCK:
                entry = _MEMO.get((key_id, n))
                if entry is not None and entry.matches(shapes) and not _orphaned(entry, label, state):
                    _MEMO.move_to_end((key_id, n))
                else:
                    entry = None
        # A file read: decoded once a build per statement that reads it (``_read_again``).
        read = (raw, _site(frame)) if label in _FILE_OPS else None
        if read is not None:
            if entry is None:
                function = _read_again(state, read, function)
            else:
                _decoded(state, entry)
        if entry is not None:
            result = _hit(state, entry, kind, function, args, kwargs, shapes)
            # The hit's feature is the miss's: its results are the objects the miss made,
            # so its inputs are the handles the miss was given -- the same TShapes at the
            # same placements (the key says so), holding the locations those results were
            # built from. A handle taken now would hold a location the model made again
            # this run, equal in value and another object, which the kernel's ``IsSame``
            # (a location is its datum) would not find among the results' elements.
            inputs = [(shape, index, kept) for (shape, index, _handle), kept in zip(inputs, entry.handles)]
            results, returned = _result_shapes(result), _returned_shapes(result)
            feature = state.trace.record(op, frame, inputs, results, returned)
            # The very shapes the miss made, so the history it captured is theirs: no maker runs.
            feature.history = entry.history
            copied = _copy_origins(feature, state)
            entry.refresh(feature.index, state, copied)
            _STATS["hits"] += 1
            state.tally["hits"] += 1
            if state.bodies:
                _log_call(state, entry, op, frame, inputs, feature, results, returned)
            return None if kind == "constructor" else result
        try:
            captured = _capture(shapes, top=_composes(label, kind))
        except Exception:  # noqa: BLE001
            _STATS["errors"] += 1
            return _plain(state, op, frame, kind, shapes, function, args, kwargs, capture=False)
        # The inputs as given, before the call: an in-place operation (clean)
        # leaves its input wrapping the result's TShape.
        given = [_wrapped(shape).TShape() for shape in shapes]
        with kernel_history.recording() as makers, _refusal(op, kind, args, kwargs), _failing(captured, state):
            function_result = function(*args, **kwargs)
        result = args[0] if kind == "constructor" else function_result
        _STATS["misses"] += 1
        state.tally["misses"] += 1
        results, returned = _result_shapes(result), _returned_shapes(result)
        feature = state.trace.record(op, frame, inputs, results, returned)
        feature.history = _history(feature, makers)
        copied = _copy_origins(feature, state)
        del makers
        snapshot = None
        try:
            effects, sound = _effects(captured, state)
            if not sound or any(effect.geometric() for _index, effect in effects):
                # A source changed within this outer call. Its pre-call state
                # cannot certify whether a nested copy preceded that change.
                copied = _reject_copies(feature, copied, state)
            if sound:
                if kind == "constructor":
                    snapshot = _Adopt(_wrapped(result), dict(_CONSTRUCTOR_TARGETS)[label])
                else:
                    snapshot = _snapshot(result)
        except _Unkeyable:
            snapshot = None
            copied = _reject_copies(feature, copied, state)
        except Exception:  # noqa: BLE001
            _STATS["errors"] += 1
            snapshot = None
            copied = _reject_copies(feature, copied, state)
            for item in captured:
                _taint(_made_of(item.handle.TShape(), state), state)
        if snapshot is None:
            _register(result, None, feature.index, state, None, copied)
            if state.bodies:
                state.bodies[-1].retainable = False  # nothing kept to replay
            return function_result
        for index, effect in effects:
            effect.origin = (key_id, n, index)
        entry = _Entry(key=(key_id, n), inputs=given, snapshot=snapshot, effects=effects,
                       history=feature.history, in_place=kind != "constructor" and bool(args) and result is args[0],
                       handles=feature.handles)
        _replace(entry.key)
        entry.made = _register(result, entry.key, feature.index, state, entry, copied)
        entry.read = read
        _keep(entry)
        _decoded(state, entry)
        if state.bodies:
            _log_call(state, entry, op, frame, inputs, feature, results, returned)
        return function_result
    finally:
        state.depth -= 1


def _site(frame: tuple) -> tuple:
    """What names a call's feature, of the frame it is made from (``Trace.frame``): its
    statement (file, line, function), the targets it assigns -- not which execution -- and
    the caller whose assignment names it. Two calls from one site are named alike."""
    assignment = frame[3] if len(frame) > 3 else None
    return (*frame[:3], None if assignment is None else tuple(assignment[1]), frame[4] if len(frame) > 4 else None)


def _decoded(state: _Run, entry: "_Entry") -> None:
    """A read this build decoded, or hit, or replayed: what a later read of the same
    file from the same site shares (``_read_again``)."""
    if entry.read is not None and entry.made:
        state.decoded.setdefault(entry.read, entry)


def _read_again(state: _Run, read: tuple, function: Any) -> Any:
    """A file read again in one build -- the same bytes (its key is their digest), with
    the same arguments, from the same site (``_site``), by any model body: a helper
    reading one screw for each place it goes -- as ``function`` would read it, but
    decoded once: that first read's result again, as new objects on the same TShapes
    (``_ShapeState.fresh``), so the reads are one B-rep placed again and again, and
    their elements are named alike, as their prototype's. A read from another site is
    another feature, named apart (**names are the durable tie to code**), so it is
    decoded apart: one B-rep cannot carry two names. ``function`` itself where no read of
    the build from that site kept anything to share."""
    first = state.decoded.get(read)
    with _LOCK:
        if first is None or _MEMO.get(first.key) is not first or not first.made:
            return function

    def again(*_args: Any, **_kwargs: Any) -> Any:
        _STATS["shared_reads"] += 1
        return first.snapshot.fresh()

    return again


def _orphaned(entry: "_Entry", label: str, state: _Run) -> bool:
    """Whether an entry of a read that shared another's B-rep (``_read_again``) lost it: the
    read that decoded it is gone from the memo, and with it the registration that keys
    what is made of it. It reads again."""
    if label not in _FILE_OPS or entry.made:
        return False
    snapshot = entry.snapshot
    while isinstance(snapshot, _Sequence):
        if not snapshot.items:
            return False
        snapshot = snapshot.items[0]
    return isinstance(snapshot, _ShapeState) and _made_of(snapshot.wrapped.TShape(), state) is None


def _replace(key: tuple[int, int]) -> None:
    """Drop the key's earlier entry: it was made from inputs this run no longer has
    (or with hits off, by an earlier run)."""
    with _LOCK:
        replaced = _MEMO.pop(key, None)
        if replaced is not None:
            _drop(replaced)


def _keep(entry: "_Entry") -> None:
    """Into the memo as its newest entry, the oldest past ``CAPACITY`` dropped."""
    with _LOCK:
        _MEMO[entry.key] = entry
        _MEMO.move_to_end(entry.key)
        while len(_MEMO) > CAPACITY:
            _old_key, old = _MEMO.popitem(last=False)
            if old is not None:
                _drop(old)


def _ran_uncached(state: _Run, call: str) -> None:
    """A call ran with no key (``_plain``, a maker no key names): counted, and named in the
    running body's log, so its build says what keeps the body from being retained."""
    state.tally["uncached"] += 1
    if state.bodies:
        found = state.bodies[-1].uncached
        found[call] = found.get(call, 0) + 1


def _plain(state: _Run, op: str, frame: tuple, kind: str, shapes: list, function: Any, args: tuple,
           kwargs: dict, *, capture: bool) -> Any:
    """Run the call as plain build123d. It is still a feature, its results are
    this run's (so a later feature can name them as inputs), and what it does
    to a memoized shape is still accounted for."""
    _ran_uncached(state, f"build123d's {getattr(function, '__qualname__', None) or op}")
    if state.bodies:
        state.bodies[-1].retainable = False
    inputs = state.trace.given(shapes, state.feature_of)
    verified = capture
    try:
        top = _composes(op, kind)
        captured = _capture(shapes, embedded=True, top=top) if capture else []
    except Exception:  # noqa: BLE001
        _STATS["errors"] += 1
        captured = []
        verified = False
    with kernel_history.recording() as makers, _refusal(op, kind, args, kwargs), _failing(captured, state):
        function_result = function(*args, **kwargs)
    result = args[0] if kind == "constructor" else function_result
    feature = state.trace.record(op, frame, inputs, _result_shapes(result), _returned_shapes(result))
    feature.history = _history(feature, makers)
    copied = _copy_origins(feature, state)
    if not verified:
        copied = _reject_copies(feature, copied, state)
    del makers
    if captured:
        try:
            effects, sound = _effects(captured, state)
            if not sound or any(effect.geometric() for _index, effect in effects):
                copied = _reject_copies(feature, copied, state)
        except Exception:  # noqa: BLE001
            _STATS["errors"] += 1
            copied = _reject_copies(feature, copied, state)
    _register(result, None, feature.index, state, None, copied)
    return function_result


@contextlib.contextmanager
def _refusal(op: str, kind: str, args: tuple, kwargs: dict) -> Iterator[None]:
    """A kernel call the model made, which an OCCT exception leaves -- whatever its class, which
    differs by OCCT build (a zero-size box is ``Standard_Failure`` on macOS, ``Standard_DomainError``
    on Linux and Windows), and words or none: the exception is given the call, as the model wrote
    it at a glance (``kernel_call``, read by ``refused_call``), so the build's failure names where
    the kernel refused. The innermost call the memo saw is kept: one whose exception already names
    one is left as it is."""
    try:
        yield
    except Exception as error:
        if type(error).__module__.startswith("nanocct") and getattr(error, "kernel_call", None) is None:
            try:
                error.kernel_call = _shown_call(op, kind, args, kwargs)
            except Exception:  # noqa: BLE001 - naming the call never hides the failure
                pass
        raise


@contextlib.contextmanager
def _failing(captured: list, state: "_Run") -> Iterator[None]:
    """A call that fails may still have changed what it was given -- a fillet the kernel
    cannot make raises the tolerances of the solid it was asked of -- so what it did is
    noted as a call that returns has it noted (``_effects``): a hit of that input's maker
    then undoes it, and hands back the shape as it was made."""
    try:
        yield
    except BaseException:
        try:
            _effects(captured, state)
        except Exception:  # noqa: BLE001 - noting never hides the failure
            _STATS["errors"] += 1
            for item in captured:
                _taint(_made_of(item.handle.TShape(), state), state)
        raise


def refused_call(error: BaseException) -> str | None:
    """The kernel call the exception a build failed with says the kernel refused (``_refusal``),
    or None. Only that exception's own: one build123d raised in its own words from an OCCT one
    (a fillet's ``ValueError``) already says what went wrong, whatever it was raised from."""
    found = getattr(error, "kernel_call", None)
    return found if isinstance(found, str) else None


def _shown_call(op: str, kind: str, args: tuple, kwargs: dict) -> str:
    """``Solid.make_box(80, 30, 0, Plane)``: the call's name and its arguments, numbers as
    written, a shape or any other object by its type, a list by its length."""
    def shown(value: Any, deep: bool = True) -> str:
        if isinstance(value, bool) or value is None:
            return repr(value)
        if isinstance(value, (int, float)):
            return f"{value:g}"
        if isinstance(value, str):
            return repr(value) if len(value) <= 24 else repr(value[:21] + "...")
        if isinstance(value, (list, tuple)):
            if deep and len(value) <= 4:
                inner = ", ".join(shown(item, False) for item in value)
                return f"({inner})" if isinstance(value, tuple) else f"[{inner}]"
            kinds = sorted({type(item).__name__ for item in value})
            return f"[{len(value)} {kinds[0] if len(kinds) == 1 else 'items'}]"
        return type(value).__name__

    if kind == "instance" and args:
        name, given = f"{type(args[0]).__name__}.{op}", args[1:]
    elif kind in ("classmethod", "constructor"):
        name, given = op, args[1:]
    else:
        name, given = op, args
    parts = [shown(value) for value in given] + [f"{key}={shown(value)}" for key, value in kwargs.items()]
    text = f"{name}({', '.join(parts)})"
    return text if len(text) <= 120 else text[:117] + "..."


def _history(feature: Any, makers: list) -> "kernel_history.History | None":
    """What the makers the call ran report of its results (``kernel_history``), or None
    where it cannot be composed: the feature is then named without it, never failed."""
    try:
        history = kernel_history.compose(feature.handles, feature.results, makers)
    except Exception:  # noqa: BLE001
        kernel_history._STATS["errors"] += 1
        return None
    return history


def _copy_origins(feature: Any, state: _Run) -> dict[int, Any]:
    """Bind certified whole-body copies to their source's naming context before another
    operation can change it (``trace.Trace.preserve_copies``): by position, ``_COPIED``
    for a copy whose source this process made, None for one it did not. A copied
    descendant of an uncached assembly placement stays transient and can never make
    that operation a memo hit."""
    copies = feature.history.copies if feature.history is not None else {}
    if not copies:
        return {}
    try:
        state.trace.preserve_copies(feature, copies, state.made_by)
    except Exception:  # noqa: BLE001 - naming cannot make geometry fail
        _STATS["errors"] += 1
        return _reject_copies(feature, {position: None for position in copies}, state)
    return {position: None if _made_of(copy.source.TShape(), state) is None else _COPIED
            for position, copy in copies.items()}






def _reject_copies(feature: Any, copied: dict[int, Any], state: _Run) -> dict[int, None]:
    """Withdraw both kinds of inheritance, including what a later hit could use."""
    if not copied:
        return {}
    state.trace.reject_copies(feature)
    return {position: None for position in copied}


def _hit(state: _Run, entry: "_Entry", kind: str, function: Any, args: tuple, kwargs: dict, shapes: list) -> Any:
    if kind == "constructor":
        from build123d.topology.shape_core import downcast

        adopted = entry.snapshot.restore()
        _LOCAL.adopt = (entry.snapshot.slot, adopted)
        try:
            function(*args, **kwargs)
        finally:
            _LOCAL.adopt = None
        result = args[0]
        result.__dict__["_wrapped"] = downcast(adopted.Located(adopted.Location()))
    elif entry.in_place and shapes[0] is not entry.snapshot.obj:
        from build123d.topology.shape_core import downcast

        result = shapes[0]
        wrapped = entry.snapshot.wrapped
        result.__dict__["_wrapped"] = downcast(wrapped.Located(wrapped.Location()))
    else:
        result = entry.snapshot.restore()
    _reset(entry.made, state.id)
    for index, effect in entry.effects:
        # On the input as given, where the miss noted it: an in-place operation's hit has
        # just made the input object wrap the result.
        made = _made_of(entry.inputs[index], state)
        effect.apply(state.id, None if made is None else made.root())
        if made is not None:
            made.effects.append(effect)
    for made in entry.made:
        made.born = next(_SEQUENCE)
    return result














def _decoding(decode: Callable[[], Any], state: _Run) -> Any:
    """``decode()``, its own kernel calls cad's: none is a feature or an entry."""
    state.depth += 1
    try:
        return decode()
    finally:
        state.depth -= 1






def _composes(label: str, kind: str) -> bool:
    """Whether a call makes a container of the shapes it is given and changes nothing of
    one but its own ``Free`` flag: a compound's constructor."""
    return kind == "constructor" and label == "Compound"


def wrap_function(label: str, function: Callable[..., Any]) -> Callable[..., Any]:
    """``function`` as one operation of the memo: inside a model's run, a call from the
    model's code is a feature, keyed by its arguments -- a file argument of a ``_FILE_OPS``
    label by the file's bytes -- and a hit hands back the objects the first call made.
    Outside a run it only calls."""
    install()
    return _wrap(label, function, "function")


# --- makers a model runs itself ----------------------------------------------------------------
#
# A model that reaches past build123d for an OCCT maker (``_MAKER_TARGETS``) is handed this
# layer's subclass of it once the layer is installed (build123d keeps the classes it
# imported). One constructed from a model's code inside a run is one operation, as a
# build123d call is: keyed by its class, its constructor's arguments and the setters called
# on it before it runs, in order -- a shape it is given by the key of the operation that
# made its TShape, an edge or a face by its kind and index in the maker's own shape -- and
# what it made is registered as that operation's result, so what the model makes of it is
# keyed too. A hit runs nothing: ``Shape()`` hands back the TShape the earlier run's maker
# made, the effects that run had on its input are replayed, and every other method answers
# from that earlier maker, which made it. A call its key cannot name -- another method
# before it runs, an argument no key names, a shape no operation made -- makes it run plain,
# as does a run that is not the model's; once it ran, a setter is OCCT's own on it, and
# running it again runs OCCT's own, forgetting what its own run kept. A maker's run is one
# of the model's calls: its hit, its miss or its plain run is counted as a build123d call's
# is (``stats``, ``_Run.tally``). It is a feature too (``_MAKER_FEATURES``), so a
# shape a model places, copies or fixes past build123d keeps its names: given
# the shapes it was handed, named from what it reports (``Modified``), its hit's from what
# its miss reported, and where it reported nothing, from the shape it was given by
# ordinal when the two map one-to-one (``kernel_history.by_ordinal``).


# The makers that change the shape they are given in place: ``ShapeFix_Shape`` fixes the
# sub-shapes it is handed (their tolerances, p-curves, flags). Given a shape a placement
# shares (``_sharing``), it is given a copy of it instead (``_unshared``), so it never
# changes the shape's other placements. The copy is given in ``__new__``: the kernel's binding
# makes a ``Standard_Transient`` (a fix, OCCT's unify) there, of the arguments the class is
# called with, and every other maker in ``__init__``, which is handed the same copy. The others
# build what they make anew: a transform, a copy, a fillet, and a unify in its safe input mode,
# on unless a model turns it off.
_IN_PLACE = frozenset({"ShapeFix_Shape"})
# OCCT's unify (``ShapeUpgrade_UnifySameDomain``: build123d runs it on every boolean's result and
# in ``clean``, and a model may run its own) chains the edges it merges by their vertices' TShapes,
# whatever place each stands at. A shape can hold one TShape at two places -- a prism's two caps,
# which OCCT makes of one face's edges and vertices placed twice, so each lateral edge ends on one
# vertex at both its ends; a piece fused beside a moved piece of the same shape -- and on such a
# shape the unify can chain an edge at one place with an edge at the other and fail ("Courbes non
# jointives"). A unify that fails on such a shape is made again on a copy whose every sub-shape
# stands at one place (``_one_place``, ``_apart``): the same geometry, as cadgen 0.7 handed every
# child's result over. A unify that succeeds is the kernel's, untouched.


def _placed_twice(handle: Any) -> bool:
    """Whether ``handle`` holds one edge's or one vertex's TShape at two places or more."""
    from nanocct.TopoDS import TopoDS_Shape
    for kind in (TopAbs_EDGE, TopAbs_VERTEX):
        found = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()  # by TShape and place: an edge two faces share is one
        TopExp.MapShapes_s(handle, kind, found)
        count = found.Extent()
        if count > 1 and len({found.FindKey(ordinal).TShape() for ordinal in range(1, count + 1)}) < count:
            return True
    return False


def _one_place(cls: type) -> type:
    """A unify (OCCT's ``ShapeUpgrade_UnifySameDomain`` or the kernel's add-on of that name,
    which build123d runs) whose ``Build``, failing on a shape holding one TShape at two places,
    is made again: another of ``cls``, given a copy of the shape whose every sub-shape stands at
    one place (``_apart``) and the same flags and settings, which then answers ``Shape`` and
    ``History`` -- made anew, as the add-on cannot be given another shape. A subclass, so every
    other method is the class's own. What build123d's booleans and ``clean`` run, and what a
    model's own unify is made of."""
    class UnifySameDomain(cls):
        def __init__(self, *args: Any) -> None:
            super().__init__(*args)
            self.__dict__["_kernel_given"] = args
            self.__dict__["_kernel_settings"] = []
            self.__dict__["_kernel_again"] = None

        def Build(self, *args: Any) -> Any:  # noqa: N802 - OCCT's name
            try:
                return super().Build(*args)
            except Exception:
                given = self.__dict__.get("_kernel_given") or ()
                settings = self.__dict__.get("_kernel_settings") or []
                # Shapes it was told to keep are the given shape's own: a copy holds none of them.
                apart = _apart(given[0]) if given and not any(name.startswith("Keep") for name, _ in settings) else None
                if apart is None or apart is given[0]:
                    raise
                again = cls(apart, *given[1:])
                for name, values in settings:
                    getattr(again, name)(*values)
                answer = again.Build(*args)
                self.__dict__["_kernel_again"] = again
                return answer

        def Shape(self) -> Any:  # noqa: N802 - OCCT's name
            again = self.__dict__.get("_kernel_again")
            return super().Shape() if again is None else again.Shape()

        def History(self) -> Any:  # noqa: N802 - OCCT's name
            again = self.__dict__.get("_kernel_again")
            return super().History() if again is None else again.History()

    if hasattr(cls, "Initialize"):  # OCCT's: given its shape after it is made
        def initialize(self: Any, *args: Any) -> Any:
            self.__dict__["_kernel_given"] = args
            self.__dict__["_kernel_again"] = None
            return cls.Initialize(self, *args)

        initialize.__name__ = "Initialize"
        UnifySameDomain.Initialize = initialize

    def setting(name: str) -> Any:
        def set_(self: Any, *values: Any) -> Any:
            self.__dict__.setdefault("_kernel_settings", []).append((name, values))
            return getattr(cls, name)(self, *values)

        set_.__name__ = name
        return set_

    for name in ("SetLinearTolerance", "SetAngularTolerance", "AllowInternalEdges", "SetSafeInputMode",
                 "KeepShape", "KeepShapes"):
        if hasattr(cls, name):
            setattr(UnifySameDomain, name, setting(name))

    UnifySameDomain.__name__ = UnifySameDomain.__qualname__ = cls.__name__
    UnifySameDomain.__module__ = cls.__module__
    UnifySameDomain.__kernel_one_place__ = True
    return UnifySameDomain


def _apart(handle: Any) -> Any:
    """``handle``, or, when it holds one TShape at two places (``_placed_twice``), a copy of it --
    ``BRepBuilderAPI_Copy``, which gives each place a sub-shape of its own: the same geometry,
    every sub-shape at one place. Counted (``copied_apart``)."""
    from nanocct.BRepBuilderAPI import BRepBuilderAPI_Copy
    from nanocct.TopoDS import TopoDS_Shape

    if not isinstance(handle, TopoDS_Shape) or handle.IsNull() or not _placed_twice(handle):
        return handle
    _STATS["copied_apart"] += 1
    copy = getattr(BRepBuilderAPI_Copy, "__kernel_memo_class__", BRepBuilderAPI_Copy)  # the kernel's own
    return copy(handle).Shape()


def _unshared(args: tuple) -> tuple:
    """A maker's arguments with each shape a placement shares (``_is_placed``) replaced by
    a copy of it -- the layer's own ``BRepBuilderAPI_Copy``, so the copy is a feature of
    the model's run, keyed and named as the shape it copies -- outside a model's run, or
    for a shape no placement shares, the arguments as given. Counted (``copied_on_write``)."""
    from nanocct.BRepBuilderAPI import BRepBuilderAPI_Copy
    from nanocct.TopoDS import TopoDS_Shape

    state = getattr(_LOCAL, "run", None)
    if state is None or state.depth or not any(isinstance(value, TopoDS_Shape) for value in args):
        return args
    given = []
    for value in args:
        if isinstance(value, TopoDS_Shape) and not value.IsNull() and _is_placed(value, state):
            value = BRepBuilderAPI_Copy(value).Shape()
            _STATS["copied_on_write"] += 1
        given.append(value)
    return tuple(given)


def _maker_class(cls: type, perform: str | None, idle: tuple[int, ...], builds: bool,
                 setters: tuple[str, ...]) -> type:
    """``cls`` as a model's code meets it: a subclass whose instances are ``cls``'s own
    outside a model's run, and one operation inside it (``_Maker``)."""
    own = frozenset((*setters, perform, "Shape"))

    def __new__(made: type, *args: Any, **kwargs: Any) -> Any:
        if cls.__name__ in _IN_PLACE:
            args = _unshared(args)
        self = cls.__new__(made, *args, **kwargs)
        self.__dict__["_kernel_args"] = args
        return self

    def __init__(self: Any, *args: Any, **kwargs: Any) -> None:
        args = self.__dict__.pop("_kernel_args", args)  # as ``__new__`` was given them
        maker = _Maker.open(cls, args, kwargs)
        self.__dict__["_kernel_maker"] = maker
        if maker is not None and perform is None:
            maker.run(self, lambda: cls.__init__(self, *args),
                      idle=lambda: cls.__init__(self, *(args[i] for i in idle)))
        else:
            cls.__init__(self, *args, **kwargs)

    def running(self: Any, *args: Any, **kwargs: Any) -> Any:
        maker = self.__dict__.get("_kernel_maker")
        if maker is None:
            return getattr(cls, perform)(self, *args, **kwargs)
        if args or kwargs:
            maker.refuse()
        return maker.run(self, lambda: getattr(cls, perform)(self, *args, **kwargs))

    def Shape(self: Any) -> Any:  # noqa: N802 - OCCT's name
        maker = self.__dict__.get("_kernel_maker")
        if maker is not None:
            if maker.pending and builds and perform is not None:
                getattr(self, perform)()
            if maker.served is not None:
                return maker.served.restore()
        return cls.Shape(self)

    def setter(name: str) -> Any:
        def call(self: Any, *args: Any, **kwargs: Any) -> Any:
            maker = self.__dict__.get("_kernel_maker")
            if maker is not None:
                maker.note(name, args, kwargs)
            return getattr(cls, name)(self, *args, **kwargs)

        call.__name__ = name
        return call

    def __getattribute__(self: Any, name: str) -> Any:
        if name not in own and not name.startswith("_"):
            maker = object.__getattribute__(self, "__dict__").get("_kernel_maker")
            if maker is not None:
                if maker.served is not None:
                    return getattr(maker.served.maker, name)
                maker.refuse()
        return object.__getattribute__(self, name)

    namespace: dict[str, Any] = {name: setter(name) for name in setters if hasattr(cls, name)}
    namespace.update(__new__=__new__, __init__=__init__, Shape=Shape, __getattribute__=__getattribute__,
                     __kernel_memo__=True, __kernel_memo_class__=cls, __doc__=cls.__doc__, __module__=cls.__module__,
                     __qualname__=cls.__qualname__)
    if perform is not None:
        namespace[perform] = running
    return type(cls.__name__, (cls,), namespace)


class _Maker:
    """One maker a model's code constructed inside a run: its class, its constructor's
    arguments and the setters called on it while it has not run; once it ran, the entry
    its run is (a miss's or a hit's) and, on a hit, the earlier run that serves it."""

    __slots__ = ("cls", "args", "calls", "state", "pending", "plain", "served", "entry", "frame", "op")

    def __init__(self, cls: type, args: tuple, state: "_Run | None", frame: tuple | None = None) -> None:
        self.cls = cls
        self.args = args
        self.calls: list[tuple[str, tuple]] = []
        self.state = state
        self.pending = True
        self.plain = False
        self.served: _MakerRun | None = None
        self.entry: _Entry | None = None
        # Where the model constructed it, and the operation it is as a feature (None for a
        # maker whose run is no feature).
        self.frame = frame
        self.op = _MAKER_FEATURES.get(cls.__name__)

    @staticmethod
    def open(cls: type, args: tuple, kwargs: dict) -> "_Maker | None":
        """A maker to key, or None: not a model's run, or constructed by name."""
        state = getattr(_LOCAL, "run", None)
        if state is None or state.depth or kwargs:
            return None
        frame = state.trace.frame()
        if frame is None:
            return None
        return _Maker(cls, args, state, frame)

    def refuse(self) -> None:
        """A call no key names before the maker ran: it runs plain."""
        self.plain = self.plain or self.pending

    def note(self, name: str, args: tuple, kwargs: dict) -> None:
        """A setter called: named by the key while the maker has not run; once it ran, OCCT's
        own on this maker, as its next run is."""
        if self.pending:
            self.plain = self.plain or bool(kwargs)
            self.calls.append((name, args))

    def forget(self) -> None:
        """It runs again, on itself: what served it serves no more, and an entry its own run
        kept holds a maker no longer as that run left it."""
        entry, served = self.entry, self.served
        self.entry = self.served = None
        if entry is not None and served is None:
            with _LOCK:
                if _MEMO.get(entry.key) is entry:
                    _MEMO.pop(entry.key)
                    _drop(entry)

    def run(self, instance: Any, real: Callable[[], Any], idle: Callable[[], Any] | None = None) -> Any:
        """The maker's run: a hit, or ``real()`` keyed and kept; ``idle()`` constructs one
        that has not run, for a hit where the constructor runs it."""
        if not self.pending:
            self.forget()
            return real()
        state = self.state
        key_id = None
        own = getattr(_LOCAL, "run", None) is state and not state.depth
        if not self.plain and own:
            try:
                key_id, inputs = self.key()
            except _Unkeyable:
                pass
            except Exception:  # noqa: BLE001
                _STATS["errors"] += 1
        from nanocct.TopoDS import TopoDS_Shape

        shapes = [_Given(value) for value in self.args if isinstance(value, TopoDS_Shape)] if own else []
        # Run once: a maker an entry keeps holds no run, argument or call of its own.
        self.pending, self.state, self.args, self.calls = False, None, (), []
        # A feature's inputs as it is given them, taken before it runs (``Trace.given``).
        given = state.trace.given(shapes, state.feature_of) if own and self.op is not None else None
        if key_id is None:
            if not own:
                return real()
            _ran_uncached(state, f"OCCT's {self.cls.__name__}")
            if given is None:
                return real()
            # It runs plain, and is still a feature: what it made is this run's, named.
            with kernel_history.recording() as makers:
                answer = _decoding(real, state)
                result = self._result(instance)
            if result is not None:
                feature = self._feature(state, given, result, makers=makers)
                tshape = result.TShape()
                if _made_of(tshape, state) is None:
                    made = _Made(tshape, key=None, entry=None)
                    with _LOCK:
                        state.transient[tshape] = made
                        state.owners[made] = feature.index
            if state.bodies:
                state.bodies[-1].retainable = False
            return answer
        key_id = state.scoped(key_id)
        n = state.count(key_id)
        entry = None
        if enabled():
            with _LOCK:
                entry = _MEMO.get((key_id, n))
                if entry is not None and type(entry.snapshot) is _MakerRun and entry.matches(inputs):
                    _MEMO.move_to_end((key_id, n))
                else:
                    entry = None
        if entry is not None:
            if idle is not None:
                idle()
            _reset(entry.made, state.id)
            for index, effect in entry.effects:
                made = _made_of(_wrapped(inputs[index]).TShape(), state)
                effect.apply(state.id, None if made is None else made.root())
                if made is not None:
                    made.effects.append(effect)
            for made in entry.made:
                made.born = next(_SEQUENCE)
            feature = None
            if given is not None:
                # The miss's feature again: its inputs the handles the miss was given.
                given = [(shape, index, kept) for (shape, index, _handle), kept in zip(given, entry.handles)]
                feature = self._feature(state, given, entry.snapshot.wrapped, history=entry.history)
            entry.refresh(None if feature is None else feature.index, state, {})
            self.served, self.entry = entry.snapshot, entry
            _STATS["hits"] += 1
            state.tally["hits"] += 1
            if state.bodies:
                state.bodies[-1].events.append(("maker", entry, self.frame, self.op,
                                                *(shape for shape, _index, _handle in given or ())))
            return entry.snapshot.answer
        _STATS["misses"] += 1
        state.tally["misses"] += 1
        try:
            captured = _capture(inputs)
        except Exception:  # noqa: BLE001
            _STATS["errors"] += 1
            if state.bodies:
                state.bodies[-1].retainable = False
            return real()
        tshapes = [_wrapped(item).TShape() for item in inputs]
        with kernel_history.recording() as makers, _failing(captured, state):
            answer = _decoding(real, state)
            result = self._result(instance)
        feature = None
        if given is not None and result is not None:
            feature = self._feature(state, given, result, makers=makers)
        del makers
        try:
            effects, sound = _effects(captured, state)
        except Exception:  # noqa: BLE001
            _STATS["errors"] += 1
            for item in captured:
                _taint(_made_of(item.handle.TShape(), state), state)
            if state.bodies:
                state.bodies[-1].retainable = False
            return answer
        if not sound or result is None:
            if state.bodies:
                state.bodies[-1].retainable = False
            return answer
        for index, effect in effects:
            effect.origin = (key_id, n, index)
        entry = _Entry(key=(key_id, n), inputs=tshapes, snapshot=_MakerRun(result, answer, instance), effects=effects,
                       history=None if feature is None else feature.history,
                       handles=() if feature is None else feature.handles)
        _replace(entry.key)
        entry.made = _register_handle(result, entry.key, state, entry)
        if feature is not None:
            for made in entry.made:
                state.owners[made] = feature.index
        _keep(entry)
        self.entry = entry
        if state.bodies:
            state.bodies[-1].events.append(("maker", entry, self.frame, self.op,
                                            *(shape for shape, _index, _handle in given or ())))
        return answer

    def _result(self, instance: Any) -> Any:
        """What the maker made, as it hands it back (``Shape``), or None for nothing."""
        try:
            result = self.cls.Shape(instance)
        except Exception:  # noqa: BLE001 - it made nothing: nothing to keep
            return None
        return None if result is None or result.IsNull() else result

    def _feature(self, state: _Run, given: list, result: Any, *, makers: list | None = None,
                 history: Any = None) -> Any:
        """The maker's run as a feature of the run: the shapes it was given and what it
        made, named from what it reports (``makers``, composed) or reported (``history``,
        a hit's), as a build123d call's is."""
        feature = state.trace.record(self.op, self.frame, given, [], result_handles=[result.Located(result.Location())])
        if makers is not None:
            history = _history(feature, makers)
            if (history is None or not history.origins) and len(feature.handles) == 1 and feature.handles[0] is not None:
                # It reported nothing: what maps one-to-one onto what it was given is that.
                try:
                    history = kernel_history.by_ordinal(feature.handles[0], feature.results[0],
                                                        "I" if self.op == "copy" else "M") or history
                except Exception:  # noqa: BLE001 - naming cannot make geometry fail
                    _STATS["errors"] += 1
        feature.history = history
        _copy_origins(feature, state)
        return feature

    def key(self) -> tuple[int, list]:
        """The maker's key, as an operation's: its class, the constructor's arguments and
        the setters called, in order; and the shapes it was given, as inputs."""
        from nanocct.TopoDS import TopoDS_Shape

        state = self.state
        base = next((value for value in self.args if isinstance(value, TopoDS_Shape)), None)
        inputs = [_Given(value) for value in self.args if isinstance(value, TopoDS_Shape)]
        parts = tuple(_maker_value(value, state, None) for value in self.args)
        calls = tuple((name, tuple(_maker_value(value, state, base) for value in args)) for name, args in self.calls)
        # By its module too: OCCT's unify and the add-on share a name.
        return _intern((f"{self.cls.__module__}.{self.cls.__name__}", (parts, calls), (), ())), inputs


class _Given:
    """A ``TopoDS_Shape`` a maker was given, read as a shape input is: by ``_wrapped``."""

    def __init__(self, handle: Any) -> None:
        self.__dict__["_wrapped"] = handle


class _MakerRun:
    """A maker's run as its entry keeps it: what it made, what running it answered, and the
    maker, which answers whatever else a later run asks of the one it serves."""

    __slots__ = ("wrapped", "answer", "maker")

    def __init__(self, wrapped: Any, answer: Any, maker: Any) -> None:
        self.wrapped = wrapped.Located(wrapped.Location())
        self.answer = answer
        self.maker = maker

    def restore(self) -> Any:
        return self.wrapped.Located(self.wrapped.Location())


def _maker_value(value: Any, state: _Run, base: Any) -> Any:
    """One argument a maker was given, as a key part: a shape by :func:`_raw_key`, a
    transformation by its matrix, an OCCT enumeration by its value."""
    from nanocct.TopoDS import TopoDS_Shape
    from nanocct.gp import gp_GTrsf, gp_Trsf

    if isinstance(value, TopoDS_Shape):
        return ("shape", _raw_key(value, state, base))
    if isinstance(value, (gp_Trsf, gp_GTrsf)):
        return ("trsf" if isinstance(value, gp_Trsf) else "gtrsf",
                tuple(("n", _DOUBLE.pack(value.Value(row, column))) for row in (1, 2, 3) for column in (1, 2, 3, 4)))
    # nanocct's enums are IntEnums, so numbers too: asked first, they key as they did.
    if hasattr(type(value), "__members__") and (type(value).__module__ or "").startswith("nanocct"):
        return ("enum", type(value).__name__, int(value))
    if value is None or isinstance(value, (bool, str, numbers.Real)):
        return _normalize(value, state)
    raise _Unkeyable(f"unkeyable maker argument: {type(value).__name__}")


def _raw_key(handle: Any, state: _Run, base: Any) -> int:
    """The interned key of a ``TopoDS_Shape`` a maker was given, as a shape input's
    (:func:`_shape_key`) with no attributes: a TShape a memoized operation made, by that
    operation's key, or else a sub-shape of the maker's own shape ``base``, by its kind and
    index there; with its location and orientation."""
    if handle.IsNull():
        raise _Unkeyable("an empty shape")
    made = _made_of(handle.TShape(), state)
    if made is None and _SUBS.get(handle.TShape()) is not None and (base is None or handle is base):
        made = _held(handle.TShape(), int(handle.ShapeType()), state)
    if made is not None and (made.parent is None or made.held):
        head = made.base(None, state)
    elif base is not None and handle is not base:
        kind = int(handle.ShapeType())
        index = _sub_map(base, kind).FindIndex(handle)
        if index == 0:
            raise _Unkeyable("not a sub-shape of the maker's shape")
        head = ("sub", _raw_placed(base, state), kind, index, ())
    else:
        raise _Unkeyable("a shape no operation of this process made")
    return _intern((("shape", head, _location_key(handle), int(handle.Orientation())), ("raw",), ()))


def _raw_placed(handle: Any, state: _Run) -> tuple:
    made = _made_of(handle.TShape(), state)
    if made is None:
        made = _held(handle.TShape(), int(handle.ShapeType()), state)
    if made.parent is not None and not made.held:
        raise _Unkeyable("a shape no operation of this process made")
    return ("shape", made.base(None, state), _location_key(handle), int(handle.Orientation()))


def _register_handle(handle: Any, key: tuple[int, int], state: _Run, entry: "_Entry") -> list["_Made"]:
    """Register a maker's result under the entry that made it, as :func:`_register` does a
    result's shapes; one already registered (the maker handed back its input) keeps its
    first maker."""
    tshape = handle.TShape()
    if _made_of(tshape, state) is not None:
        return []
    made = _Made(tshape, key=key, entry=entry)
    with _LOCK:
        _REGISTRY[tshape] = made
        state.registered[tshape] = made
        _map_subs(handle, made, state)
    return [made]


def _constructs(label: str, args: tuple, kwargs: dict) -> bool:
    """Whether a constructor call builds a shape, rather than wrapping a
    ``TopoDS`` the kernel already holds or making an empty one."""
    from nanocct.TopoDS import TopoDS_Shape

    given = [value for value in args[1:]] + [value for name, value in kwargs.items()
                                              if name in ("obj", "outer_wire", "edges", "edge", "wire", "curve", "children")]
    if not given:
        return False
    first = given[0]
    if first is None or isinstance(first, TopoDS_Shape):
        return label == "Compound" and bool(kwargs.get("children"))
    return True


def _op_name(label: str, kind: str, args: tuple, kwargs: dict) -> str:
    if label in _BOOLEAN_LABELS:
        operation = args[3] if len(args) > 3 else kwargs.get("operation")
        name = type(operation).__name__
        return _BOOLEANS.get(name, name.removeprefix("BRepAlgoAPI_").lower())
    if kind == "classmethod":
        return f"{args[0].__name__}.{label}"
    return label


def _key_args(label: str, kind: str, args: tuple) -> tuple:
    if label == "deepcopy":
        return args[:1]  # the memo dict is not a parameter
    return args[1:] if kind in ("classmethod", "constructor") else args


def _wrapped(shape: Any) -> Any:
    """The shape's ``TopoDS_Shape`` from its own state, or None for an empty shape."""
    state = getattr(shape, "__dict__", None)
    wrapped = None if state is None else state.get("_wrapped")
    if isinstance(wrapped, TopoDS_Compound) and wrapped.NbChildren() == 0 and getattr(shape, "is_empty", False):
        return None  # the zero of a shape class holds an empty compound
    return wrapped


# --- keys -----------------------------------------------------------------------------------


def _intern(key: tuple) -> int:
    """A small id for a key tuple, so nested keys stay small. Ids are never
    reused: an entry whose key id left the table can only miss, never collide."""
    with _LOCK:
        found = _KEY_IDS.get(key)
        if found is None:
            found = _KEY_IDS[key] = next(_KEY_IDS_NEXT)
            while len(_KEY_IDS) > _KEYS:
                _KEY_IDS.popitem(last=False)
        else:
            _KEY_IDS.move_to_end(key)
    state = getattr(_LOCAL, "run", None)
    if state is not None and state.bodies:
        log = state.bodies[-1]
        log.keys.append(key)
        log.ids.append(found)
    return found


def _build_key(label: str, kind: str, function: Any, args: tuple, kwargs: dict, state: _Run) -> tuple:
    if label in _FILE_OPS:
        source = args[0] if args else kwargs.get("file_name", kwargs.get("filename", kwargs.get("path")))
        rest = args[1:]
        kw = {name: value for name, value in kwargs.items() if name not in ("file_name", "filename", "path")}
        file_key = _file_key(source)
        parts: tuple = (file_key, *(_normalize(value, state) for value in rest))
        relative = file_key[0] == "file" and not _anchored(os.fsdecode(source))
        if state.bodies:
            _hold(state.bodies[-1], [(functools.partial(_file_key, source), file_key)])
            if relative:
                _relative_named(state.bodies[-1])
        elif file_key[0] == "file":
            # Read as the script loads, by no body: an input of each body that holds what was made of it.
            state.loading.setdefault(os.path.abspath(os.fspath(source)), file_key[1])
            if relative:
                _load_relative(state)
    elif label == "make_text":
        # A text reads a font file: its bytes are the parameter, wherever the file is.
        bound = inspect.signature(function).bind(*args, **kwargs)
        bound.apply_defaults()
        arguments = dict(bound.arguments)
        arguments.pop("cls", None)
        font_args = (arguments.get("font"), arguments.pop("font_path", None), arguments.get("font_style"))
        font = _font_key(*font_args)
        if state.bodies:
            _hold(state.bodies[-1], [(functools.partial(_font_key, *font_args), font)])
            if font_args[1] is not None and not _anchored(os.fsdecode(font_args[1])):
                _relative_named(state.bodies[-1])
        parts = (("cls", args[0].__module__, args[0].__qualname__), font)
        kw = arguments
    else:
        # A compound made again around the same geometry is the same TopoDS, whatever
        # materials its children and it hold: a hit runs the constructor on them as given.
        bare = _LOCAL.bare = label == "Compound" and kind == "constructor"
        try:
            parts = tuple(_normalize(value, state) for value in _key_args(label, kind, args))
            kw = {name: value for name, value in kwargs.items() if not (bare and name == "material")}
            keywords = tuple(sorted((name, _normalize(value, state)) for name, value in kw.items()))
        finally:
            _LOCAL.bare = False
        if kind == "classmethod":
            parts = (("cls", args[0].__module__, args[0].__qualname__), *parts)
        elif kind == "constructor":
            parts = (("cls", type(args[0]).__module__, type(args[0]).__qualname__), *parts)
        return (label, parts, keywords, _settings())
    keywords = tuple(sorted((name, _normalize(value, state)) for name, value in kw.items()))
    return (label, parts, keywords, _settings())


def _settings() -> tuple:
    """What every operation runs under besides its arguments: build123d's
    class-wide ``SkipClean``, which a boolean and a sweep read to decide whether
    to unify what they made."""
    return ("clean", bool(_build123d().SkipClean.clean))


def _font_key(font: Any, font_path: Any, style: Any) -> tuple:
    """The font file a text construction reads, by its bytes: resolved as
    ``Compound.make_text`` resolves it -- a font file build123d can read is
    registered over the face it names, else the system font of that name and
    style is found -- and, like the call, leaving that registration behind."""
    from build123d.text import FONT_ASPECT, FontManager

    manager = FontManager()
    path = os.fspath(font_path) if font_path is not None else None
    if path and manager.check_font(path):
        faces = manager.register_font(path, True, False)
        font = font if font in faces else faces[0]
    try:
        found = manager.find_font(str(font), style)
        located = found.FontPath(FONT_ASPECT[style]).ToCString() if found is not None else ""
    except Exception as exc:  # noqa: BLE001 - a font the kernel cannot resolve is no key
        raise _Unkeyable(f"a font that cannot be resolved: {exc}") from exc
    if not located:
        raise _Unkeyable("a font with no file")
    return ("font", str(found.FontName().ToCString()), _file_key(located))


def _file_key(source: Any) -> tuple:
    """An imported file is its bytes, hashed again each build and at most once in one (``_digest``): a
    file's size and times say nothing of its bytes from one build to the next (``_ReadInput``), and a
    body that writes a file and reads it back reads it hashed again."""
    if isinstance(source, (bytes, bytearray)):
        return ("bytes", hashlib.sha256(bytes(source)).hexdigest())
    try:
        path = os.fspath(source)
    except TypeError as exc:
        raise _Unkeyable(str(exc)) from exc
    return ("file", _digest(path))


_DOUBLE = struct.Struct("<d")


_JOINT_FIELDS = ("relative_location", "relative_axis", "angle_reference", "angular_range", "linear_range",
                 "_angle", "angle", "position")


def _normalize(value: Any, state: _Run) -> Any:
    """One parameter as a hashable, deterministic key part. The kinds nearly every
    parameter is -- a float, an int, a string, a tuple or list of them -- are told by
    their exact type first; anything else, a subclass of one included, as below."""
    kind = type(value)
    if kind is float:
        return ("n", _DOUBLE.pack(value))
    if kind is tuple or kind is list:
        return ("seq", tuple([_normalize(item, state) for item in value]))
    if kind is int:
        return ("n", _DOUBLE.pack(float(value)))
    if kind is str or value is None or kind is bool:
        return value
    if isinstance(value, (str, bytes)):
        return value
    if isinstance(value, numbers.Real):
        # By value, as Python compares them: a radius of 3 and one of 3.0 are
        # one parameter, and the kernel takes a double either way.
        return ("n", _DOUBLE.pack(float(value)))
    if isinstance(value, enum.Enum):
        return ("enum", type(value).__name__, value.name)
    if isinstance(value, Path):
        return ("path", str(value))
    if isinstance(value, (list, tuple)):
        return ("seq", tuple(_normalize(item, state) for item in value))
    if isinstance(value, dict):
        return ("map", tuple(sorted((str(key), _normalize(item, state)) for key, item in value.items())))
    if isinstance(value, _build123d().Shape):
        if _wrapped(value) is None:
            # An empty shape -- ``bd.Sketch()``, ``bd.Part()``, what ``+`` starts from -- holds no
            # geometry: it is keyed by its class, and is no input of the call (``_shape_args``).
            return ("empty", type(value).__module__, type(value).__qualname__)
        return ("shape", _shape_key(value, state))
    type_name = type(value).__name__
    if type_name.startswith("BRepAlgoAPI"):
        return ("occ_op", type_name, _operation_settings(value))
    module = type(value).__module__ or ""
    if module.startswith("build123d"):
        if type_name.endswith("Joint"):
            # A joint by what places a part on it: its kind, label, frame or axis, reference, ranges,
            # the values it was connected at, and the kind and label of the joint it is connected to.
            other = getattr(value, "connected_to", None)
            return ("Joint", type_name, value.label, tuple(
                (name, _normalize(getattr(value, name), state)) for name in _JOINT_FIELDS if hasattr(value, name)),
                None if other is None else (type(other).__name__, other.label))
        if type_name == "Axis":
            return ("Axis", _normalize(tuple(value.position), state), _normalize(tuple(value.direction), state))
        if type_name == "Plane":
            return ("Plane", _normalize(tuple(value.origin), state), _normalize(tuple(value.x_dir), state),
                    _normalize(tuple(value.z_dir), state))
        if type_name == "Matrix":
            transform = value.wrapped
            return ("Matrix", tuple(("n", _DOUBLE.pack(transform.Value(row, column)))
                                    for row in (1, 2, 3) for column in (1, 2, 3, 4)))
        if type_name == "BoundBox":
            return ("BoundBox", _normalize(tuple(value.min), state), _normalize(tuple(value.max), state))
        if type_name == "UVFrame":
            # A flat frame laid on a face: the face (one of the call's shapes, ``_shape_args``), the map from flat
            # to the face's parameters -- a ``Matrix``; a map that is a function has no key -- and its tolerance.
            return ("UVFrame", _normalize(value.face, state), _normalize(value.mapping, state),
                    _normalize(value.tolerance, state))
        if type_name == "SheetMetalParameters":
            # A sheet's material (thickness, bend radius, K-factor, reference surface), a frozen value: by its fields.
            return (type_name, tuple((name, _normalize(getattr(value, name), state))
                                     for name in value.__dataclass_fields__))
        # Vector, Location, Rotation, Color: their components, in order.
        if hasattr(value, "__iter__"):
            return (type_name, _normalize(tuple(value), state))
    if module == "bd_materials.finished" and type_name == "FinishedMaterial":
        from cad._engine.document import material_key

        return ("FinishedMaterial", material_key(value))
    raise _Unkeyable(f"unkeyable argument type: {module}.{type_name}")


def _operation_settings(operation: Any) -> tuple:
    """Every setting an OCC boolean or splitter reports, as its caller left it before
    the call (build123d sets the fuzzy value and the glue mode of a fuse): a hit that
    ignored one would hand back another operation's result. Arguments and tools are
    not settings: ``_bool_op`` sets them from the shapes the key already names."""
    found = []
    for name in ("Operation", "FuzzyValue", "Glue", "NonDestructive", "CheckInverted"):
        getter = getattr(operation, name, None)
        if getter is None:
            continue
        value = getter()
        if isinstance(value, bool):
            found.append((name, value))
        elif isinstance(value, numbers.Real):
            found.append((name, _DOUBLE.pack(float(value))))
        else:
            found.append((name, type(value).__name__, int(value)))
    return tuple(found)


@functools.cache
def _build123d() -> Any:
    """The build123d names every call reads, imported once, on first use: importing this
    module imports no build123d."""
    import types

    from build123d.topology import Shape
    from build123d.topology.shape_core import SkipClean, downcast

    return types.SimpleNamespace(Shape=Shape, SkipClean=SkipClean, downcast=downcast)


def _shape_args(args: tuple, kwargs: dict) -> list:
    """The shapes a call was given, in call order, lists and tuples opened; an empty shape
    holds no geometry and is none of them (``_normalize`` keys it by its class); a flat frame (``UVFrame``) is
    the face it lies on."""
    shape = _build123d().Shape
    found: list = []
    pending = [value for _name, value in sorted(kwargs.items(), reverse=True)] if kwargs else []
    pending.extend(reversed(args))
    while pending:
        value = pending.pop()
        if isinstance(value, shape):
            if _wrapped(value) is not None:
                found.append(value)
        elif isinstance(value, (list, tuple)):
            pending.extend(reversed(value))
        elif type(value).__name__ == "UVFrame":
            pending.append(value.face)
    return found


_TRANSFORM = struct.Struct("<12d")


def _location_key(wrapped: Any) -> bytes:
    """A location's transformation, its twelve values packed in row order; most shapes
    are where their maker put them, at the identity, whose packing is computed once."""
    location = wrapped.Location()
    if location.IsIdentity():
        return _IDENTITY_KEY
    value = location.Transformation().Value
    return _TRANSFORM.pack(value(1, 1), value(1, 2), value(1, 3), value(1, 4), value(2, 1), value(2, 2),
                           value(2, 3), value(2, 4), value(3, 1), value(3, 2), value(3, 3), value(3, 4))


def _identity_key() -> bytes:
    from nanocct.TopLoc import TopLoc_Location

    value = TopLoc_Location().Transformation().Value
    return _TRANSFORM.pack(*(value(row, column) for row in (1, 2, 3) for column in (1, 2, 3, 4)))


_IDENTITY_KEY = _identity_key()


# The fields the engine keeps on a shape itself (the ``xbf_`` ones the key names below, each as it must).
_ENGINE_FIELDS = ("xbf_", "_cadgen_", "_kernel_")


@functools.cache
def _own_fields(kind: type) -> frozenset[str]:
    """The fields build123d and its tree keep on a shape of class ``kind``: every name a function of
    one of their classes among its bases stores on an object (``self.length = ...``, a property's
    setter, a private name as it is mangled), read once a class from their bytecode, a function this
    module wraps (``install``) through its wrapper. What a shape
    holds beside them is its model's own (``_fields_key``). A model's subclass of a build123d class
    is the model's: what its code stores is not among these."""
    import dis
    import types

    found: set[str] = set()

    def stored(code: types.CodeType) -> None:
        found.update(step.argval for step in dis.get_instructions(code) if step.opname == "STORE_ATTR")
        for held in code.co_consts:
            if isinstance(held, types.CodeType):
                stored(held)

    for base in kind.__mro__:
        if not (base.__module__ or "").startswith(("build123d", "anytree")):
            continue
        for value in vars(base).values():
            for function in (value, getattr(value, "__func__", None), getattr(value, "fget", None),
                             getattr(value, "fset", None), getattr(value, "fdel", None)):
                seen = 0
                while function is not None and seen < 8:  # through this module's own wrappers of it, to the class's
                    code = getattr(function, "__code__", None)
                    if isinstance(code, types.CodeType):
                        stored(code)
                    function, seen = getattr(function, "__wrapped__", None), seen + 1
    return frozenset(found)


def _fields_key(shape: Any, state: _Run) -> tuple:
    """A shape's own fields as a key part: each attribute its model set on it that build123d and the
    engine do not keep there (``part._stood = location``), by name and value. A hit hands back the
    result the first run made, whose fields are that run's (the copy an operation makes of a shape
    carries every field): an attribute outside the key would come back as it was before the code
    that sets it changed, or not at all. One whose value is no parameter (``_normalize``) leaves the
    call unkeyed, which its build says. Nearly every shape has none: one pass over its fields."""
    own = _own_fields(type(shape))
    extra = [name for name in shape.__dict__ if name not in own and not name.startswith(_ENGINE_FIELDS)]
    if not extra:
        return ()
    held = shape.__dict__
    return tuple((name, _normalize(held[name], state)) for name in sorted(extra))


def _shape_key(shape: Any, state: _Run) -> int:
    """The interned key of a shape input: its placed geometry, its attributes,
    its children, and the fields its model set on it (``_fields_key``)."""
    placed = _placed_key(shape, state)
    state_dict = shape.__dict__
    label = state_dict.get("label")
    if not isinstance(label, str):
        raise _Unkeyable("a label that is not a string")
    color = state_dict.get("_color")
    color_key = None if color is None else _normalize(tuple(color), state)
    face_colors = state_dict.get(FACE_COLORS) or {}
    # A compound's constructor holds its children's geometry, not their materials (``_build_key``).
    material = None if getattr(_LOCAL, "bare", False) else state_dict.get("_material")
    face_materials = () if getattr(_LOCAL, "bare", False) else state_dict.get(FACE_MATERIALS) or ()
    attrs = (
        "attrs", label, color_key, bool(state_dict.get("for_construction")),
        material if material is None or isinstance(material, str) else _normalize(material, state),
        tuple(sorted((int(ordinal), _normalize(tuple(rgba), state)) for ordinal, rgba in face_colors.items())),
        tuple(sorted((int(ordinal), _normalize(value, state)) for ordinal, value in dict(face_materials).items())),
        _normalize(state_dict.get("joints") or {}, state),  # a hit hands back the joints the first run held
        # and the mechanism states an assembly was given (``mechanism.mechanism_state``): a hit of an
        # operation on it hands back what the first run held, so a state is its input, and a
        # coupling (``mechanism.gear_pair`` and its two siblings) too, and an animation (``animations.animation``).
        _normalize(state_dict.get(CONFIGURATIONS) or {}, state),
        _normalize(state_dict.get(COUPLINGS) or {}, state),
        _normalize(state_dict.get(ANIMATIONS) or {}, state),
        # What a part declares for a robot description (``declarations``): a hit hands back the attributes
        # the first run's result held, so they are its input, as its material is.
        _normalize(state_dict.get("_frames") or {}, state),
        state_dict.get("_body"),
        _normalize(state_dict.get("_drives") or {}, state),
        _normalize(state_dict.get("_mass"), state),
        _normalize(state_dict.get("_points") or {}, state),
        bool(state_dict.get("_free")),
        state_dict.get("_link"),
    )
    children = tuple(_shape_key(child, state) for child in state_dict.get("_NodeMixin__children") or ())
    # A compound's constructor runs on its children as given (``_build_key``): their fields are theirs still.
    fields = () if getattr(_LOCAL, "bare", False) else _fields_key(shape, state)
    return _intern((placed, attrs, children, fields) if fields else (placed, attrs, children))


def _placed_key(shape: Any, state: _Run) -> tuple:
    """Where a shape's geometry came from, with its location and orientation."""
    wrapped = _wrapped(shape)
    if wrapped is None:
        raise _Unkeyable("an empty shape")
    tshape = wrapped.TShape()
    made = _made_of(tshape, state)
    if made is None:
        made = _register_sub(shape, wrapped, tshape, state)
    return ("shape", made.base(shape, state), _location_key(wrapped), int(wrapped.Orientation()))


def _made_of(tshape: Any, state: _Run | None) -> "_Made | None":
    if state is not None:
        found = state.registered.get(tshape)
        if found is not None and not found.tainted:
            return found
        found = state.transient.get(tshape)
        if found is not None and not found.tainted:
            return found
    found = _REGISTRY.get(tshape)
    if found is not None and not found.tainted:
        return found
    # A nested run can receive an outer run's live input after its entry was
    # evicted. Share that registration so a native mutation retires both views,
    # without borrowing the ancestor's feature index for this run's trace.
    ancestor = state.previous if state is not None else None
    while ancestor is not None:
        found = ancestor.registered.get(tshape)
        if found is not None and not found.tainted:
            return found
        found = ancestor.transient.get(tshape)
        if found is not None and not found.tainted:
            return found
        ancestor = ancestor.previous
    return None


def _register_sub(shape: Any, wrapped: Any, tshape: Any, state: _Run) -> "_Made":
    """Key a sub-shape by its ancestor: ``topo_parent``, the shape it was
    extracted from, and its index in that shape's map of its kind."""
    from build123d.topology import Shape

    parent = getattr(shape, "topo_parent", None)
    if not isinstance(parent, Shape) or parent is shape:
        return _held(tshape, int(wrapped.ShapeType()), state)
    parent_wrapped = _wrapped(parent)
    if parent_wrapped is None:
        raise _Unkeyable("a sub-shape of an empty shape")
    parent_made = _made_of(parent_wrapped.TShape(), state)
    if parent_made is None:
        parent_made = _register_sub(parent, parent_wrapped, parent_wrapped.TShape(), state)
    kind = int(wrapped.ShapeType())
    index = _sub_map(parent_wrapped, kind).FindIndex(wrapped)
    if index == 0:
        # Its topo_parent does not hold it where it is -- a copy, a shape re-placed below
        # its parent: the root holding its TShape names it.
        return _held(tshape, kind, state)
    made = _Made(tshape, key=None, entry=None, parent=parent_made, kind=kind, index=index)
    parent_made.subs.append(made)
    with _LOCK:
        if parent_made.persistent():
            _REGISTRY[tshape] = made
            state.registered[tshape] = made
        else:
            state.transient[tshape] = made
    return made


def _held(tshape: Any, kind: int, state: _Run) -> "_Made":
    """Key a shape with no ancestor to name it by -- one cast afresh out of a compound,
    or one its ``topo_parent`` does not hold where it is -- by the persistent root
    holding its TShape (``_SUBS``): its kind and its first ordinal among the root's
    sub-shapes of that kind, by TShape. The root is the same object on a hit, so the
    ordinal is too; its location is the shape's own, keyed beside it (``_placed_key``)."""
    root, index = _holder(tshape, kind)
    made = _Made(tshape, key=None, entry=None, parent=root, kind=kind, index=index)
    made.held = True
    with _LOCK:
        root.subs.append(made)
        _REGISTRY[tshape] = made
        state.registered[tshape] = made
    return made


def _held_head(tshape: Any, kind: int) -> tuple:
    """What names a sub-shape by the root holding its TShape: the root's key, the kind
    and the ordinal (``_held``)."""
    root, index = _holder(tshape, kind)
    return root.base(None, None), kind, index


def _holder(tshape: Any, kind: int) -> tuple["_Made", int]:
    """The persistent root holding ``tshape`` (``_SUBS``) and the TShape's first ordinal
    among the root's sub-shapes of ``kind``."""
    from nanocct.TopoDS import TopoDS_Shape
    from nanocct.TopAbs import TopAbs_ShapeEnum

    root = _SUBS.get(tshape)
    if root is None or root.tainted or root.parent is not None or not root.persistent():
        raise _Unkeyable("a shape no operation of this process made")
    with _LOCK:
        ordinals = _ORDINALS.get((root.tshape, kind))
        if ordinals is None:
            mapped = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
            TopExp.MapShapes_s(_handle_of(root.tshape), TopAbs_ShapeEnum(kind), mapped)
            ordinals = {}
            for ordinal in range(1, mapped.Extent() + 1):
                ordinals.setdefault(mapped.FindKey(ordinal).TShape(), ordinal)
            _ORDINALS[(root.tshape, kind)] = ordinals
            while len(_ORDINALS) > _SUB_MAPS:
                _ORDINALS.popitem(last=False)
        else:
            _ORDINALS.move_to_end((root.tshape, kind))
    index = ordinals.get(tshape)
    if index is None:
        raise _Unkeyable("a shape no operation of this process made")
    return root, index


def _sub_map(parent_wrapped: Any, kind: int) -> Any:
    """``TopExp.MapShapes`` of a located shape for one kind, kept for the shapes
    a model keeps extracting from."""
    from nanocct.TopoDS import TopoDS_Shape
    from nanocct.TopAbs import TopAbs_ShapeEnum

    key = (hash(parent_wrapped), kind)
    with _LOCK:
        found = _MAPS.get(key)
        if found is not None and found[0].IsSame(parent_wrapped):
            _MAPS.move_to_end(key)
            return found[1]
    mapped = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
    TopExp.MapShapes_s(parent_wrapped, TopAbs_ShapeEnum(kind), mapped)
    with _LOCK:
        _MAPS[key] = (parent_wrapped.Located(parent_wrapped.Location()), mapped)
        while len(_MAPS) > _SUB_MAPS:
            _MAPS.popitem(last=False)
    return mapped


# --- construction keys ----------------------------------------------------------------------










_NO_COPY = object()
_COPIED = object()
















# --- the registry ---------------------------------------------------------------------------


class _Made:
    """What the memo knows about one ``TShape``: the entry that made it and the
    position of the shape among that call's results (or the sub-shape relation
    that names it), the effects operations have had on it since, and its own
    registered sub-shapes. Runs bind their own features to this shared record."""

    __slots__ = ("tshape", "key", "position", "entry", "parent", "kind", "index", "effects",
                 "subs", "born", "origin", "tainted", "rowed", "held", "placed", "answers")

    def __init__(self, tshape: Any, *, key: tuple[int, int] | None,
                 entry: "_Entry | None", parent: "_Made | None" = None, kind: int | None = None,
                 index: int | None = None, position: int = 0, origin: Any = _NO_COPY) -> None:
        self.tshape = tshape
        self.key = key
        self.position = position
        self.entry = entry
        self.parent = parent
        self.kind = kind
        self.index = index
        self.effects: list[_Effect] = []
        self.subs: list[_Made] = []
        self.born = next(_SEQUENCE)
        # Whether this TShape is a certified whole-body copy (``_copy_origins``):
        # _COPIED of a source this process made, None of one it did not, _NO_COPY no copy.
        self.origin = origin
        # Unlike eviction, an unreplayable native mutation invalidates every
        # run still holding this very registration and its sub-shape records.
        self.tainted = False
        # The sub-shapes of this root the ledger holds rows for (``_rowed``): what a
        # reset of it reads, instead of every sub-shape it holds.
        self.rowed: set | None = None
        # Keyed by the root holding its TShape, not by an ancestor it was taken from
        # (``_held``).
        self.held = False
        # A placement shares this TShape (``_sharing``): a maker that changes what it is
        # given in place is given a copy of it (``_unshared``).
        self.placed = False
        # What the queries asked of this TShape answered (``_ask``), by their keys: kept as
        # long as the memo holds the record.
        self.answers: dict[tuple, tuple] | None = None

    def root(self) -> "_Made":
        made = self
        while made.parent is not None:
            made = made.parent
        return made

    def persistent(self) -> bool:
        return self.root().key is not None

    def base(self, shape: Any, state: _Run) -> tuple:
        """The key of this TShape as an input: the entry that made it, or the
        sub-shape relation, and the effects applied to it so far."""
        applied = tuple(effect.id for effect in self.effects)
        if self.parent is None:
            if self.key is None:
                raise _Unkeyable("a shape no memoized operation made")
            return ("made", self.key[0], self.key[1], self.position, applied)
        if self.held:
            return ("held", self.parent.base(None, state), self.kind, self.index, applied)
        parent = getattr(shape, "topo_parent", None)
        if parent is None:
            # It was handed another shape's attributes, ``topo_parent`` None among them --
            # build123d's fuse copies a sketch's onto the first face it fuses, a face of a
            # text's compound -- so no ancestor names it now: the root holding its TShape
            # does, as it names a shape cast afresh out of a compound (``_held``).
            return ("held", *_held_head(self.tshape, self.kind), applied)
        index = self.index
        parent_wrapped = _wrapped(parent)
        if parent_wrapped is not None and parent_wrapped.TShape() != self.parent.tshape:
            # Extracted now from another shape that holds this TShape -- a boolean's result
            # shares what it left alone with its input, and with an earlier result of other
            # inputs, whose extraction registered it first: its place is in THIS parent's map,
            # as a run that extracted it from this parent alone would register it.
            index = _sub_map(parent_wrapped, self.kind).FindIndex(_wrapped(shape))
            if index == 0:
                return ("held", *_held_head(self.tshape, self.kind), applied)
            try:
                return ("sub", _placed_key(parent, state), self.kind, index, applied)
            except _Unkeyable:
                # Extracted from a container no operation made -- the shell ``Face.sew_faces`` reads its groups
                # out of, which keeps the faces it was given where it found nothing to sew --: the root holding
                # its TShape names it, as it names a shape cast afresh out of a compound.
                return ("held", *_held_head(self.tshape, self.kind), applied)
        return ("sub", _placed_key(parent, state), self.kind, index, applied)

    def handle(self) -> Any:
        return _handle_of(self.tshape)


def _reset(makers: list[_Made], run_id: int) -> None:
    """Each of an entry's makers back to the state its operation returned: every
    row noted in the ledger on any sub-shape of its TShape by an earlier run, after
    it was made, undone, latest first. Rows this run applied are its own
    operations' and stay. The rows are found by the index the ledger keeps as it
    is written (``_rowed``, ``_Made.rowed``), never by walking the maker's
    sub-shapes: a hit costs the rows later operations left on its result, not the
    result's size. A row on a sub-shape the maker shares with an earlier root --
    the one that made the sub-shape, an input-ancestor of the maker's, which a hit
    handed back before it -- is the earlier root's, undone when it was reset; a row
    on a sub-shape of the maker's own, or on one it changed as an input, is the
    maker's. A row on a sub-shape a container holds is the first root's registered
    holding it: a part's, reset by its own maker, or the container's own."""
    for maker in makers:
        rowed = maker.rowed
        if _LEDGER:
            if rowed is None:
                candidates: Any = (maker.tshape,)
            else:
                candidates = rowed if maker.tshape in rowed else [maker.tshape, *rowed]
            for tshape in list(candidates):
                rows = _LEDGER.get(tshape)
                if not rows:
                    if rowed is not None:
                        rowed.discard(tshape)
                    continue
                kept = [row for row in rows if row.run == run_id or row.seq <= maker.born]
                for row in reversed(rows):
                    if row.run != run_id and row.seq > maker.born:
                        row.set(row.before)
                if kept:
                    _LEDGER[tshape] = kept
                else:
                    del _LEDGER[tshape]
                    if rowed is not None:
                        rowed.discard(tshape)
        elif rowed:
            rowed.clear()
        pending: list[_Made] = [maker]
        while pending:
            made = pending.pop()
            made.effects.clear()
            pending.extend(made.subs)


def _rowed(tshape: Any, holder: "_Made | None") -> None:
    """Index a ledger row on ``tshape`` at the roots whose reset may undo it
    (``_reset``): the root that holds the sub-shape most closely (``_SUBS``) and
    the root of the input it was changed on, ``holder``, when another."""
    first = _SUBS.get(tshape)
    for made in (first, holder):
        if made is None or made.tainted:
            continue
        if made.rowed is None:
            made.rowed = set()
        made.rowed.add(tshape)
        if holder is first:
            break


def _handle_of(tshape: Any) -> Any:
    from nanocct.TopoDS import TopoDS_Shape

    shape = TopoDS_Shape()
    shape.TShape(tshape)
    return shape


def _register(result: Any, key: tuple[int, int] | None, feature: int | None, state: _Run,
              entry: "_Entry | None", copied: dict[int, Any] | None = None) -> list[_Made]:
    """Register every shape of a result under the entry that made it, each at its
    position among the result's shapes, and bound to the run's ``feature`` that made
    it. A TShape already registered (a move shares its input's) keeps its first maker.
    Every sub-shape below a persistent root names the first root registered holding it
    (``_SUBS``, ``_map_subs``): a result made from an input shares the input's."""
    created: list[_Made] = []
    for position, shape in enumerate(_result_shapes(result)):
        wrapped = _wrapped(shape)
        if wrapped is None:
            continue
        tshape = wrapped.TShape()
        if _made_of(tshape, state) is not None:
            continue
        origin = copied.get(position, _NO_COPY) if copied else _NO_COPY
        made = _Made(tshape, key=key, entry=entry, position=position, origin=origin)
        made.placed = tshape in state.placed  # noted before the operation returned; a hit reads it here
        with _LOCK:
            if key is None:
                state.transient[tshape] = made
            else:
                _REGISTRY[tshape] = made
                state.registered[tshape] = made
                created.append(made)
                _map_subs(wrapped, made, state)
            if feature is not None:
                state.owners[made] = feature
    return created


def _map_subs(wrapped: Any, made: _Made, state: _Run) -> None:
    """Every sub-shape below a persistent root names the root (``_SUBS``), the first
    to hold it kept: what a foreign or transient wrapper that holds one of them
    embeds (``_embedded``), and where a ledger row on one is indexed (``_rowed``).
    The walk stops at a shape a persistent root already holds -- a part a compound
    is made of, registered when it was made -- whose sub-shapes are mapped already,
    under the first root to hold them: registering a container of parts
    costs its direct children, not the parts' sub-shapes. A compound no root holds
    is entered, a shape of any other kind mapped whole."""
    from nanocct.TopoDS import TopoDS_Iterator

    if _SUBS.setdefault(wrapped.TShape(), made) is not made:
        return  # a root registered before holds it, and walked below it
    pending = [wrapped]
    entered: set = set()
    while pending:
        iterator = TopoDS_Iterator(pending.pop())
        while iterator.More():
            child = iterator.Value()
            iterator.Next()
            tshape = child.TShape()
            held = _made_of(tshape, state)
            if held is not None and held.persistent():
                continue
            if int(child.ShapeType()) == _COMPOUND:
                if tshape not in entered:
                    entered.add(tshape)
                    _SUBS.setdefault(tshape, made)
                    pending.append(child)
                continue
            for sub in _mapped(child)[1]:
                _SUBS.setdefault(sub, made)


def _drop(entry: "_Entry") -> None:
    """Forget an entry's registrations and the ledger rows its effects, and the
    effects on its results, hold (the entry itself is already out of the memo)."""
    for _index, effect in entry.effects:
        effect.forget()
    pending = list(entry.made)
    while pending:
        made = pending.pop()
        if _REGISTRY.get(made.tshape) is made:
            _REGISTRY.pop(made.tshape)
        for effect in made.effects:
            effect.forget()
        if made.parent is None:
            _forget_states(made)
        pending.extend(made.subs)
    entry.made = []


def _taint(made: _Made | None, state: _Run) -> None:
    """An input changed in a way no hit can replay: its maker forgets it, so
    the next run rebuilds it and runs this operation on the fresh shape. Counted
    (``tainted``)."""
    if made is None:
        return
    root = made.root()
    with _LOCK:
        _STATS["tainted"] += 1
        pending = [root]
        while pending:
            item = pending.pop()
            item.tainted = True
            pending.extend(item.subs)
        if root.entry is not None:
            if _MEMO.get(root.entry.key) is root.entry:
                _MEMO.pop(root.entry.key)
            _drop(root.entry)
        else:
            pending = [root]
            while pending:
                item = pending.pop()
                if state.transient.get(item.tshape) is item:
                    state.transient.pop(item.tshape)
                if _REGISTRY.get(item.tshape) is item:
                    _REGISTRY.pop(item.tshape)
                pending.extend(item.subs)


def _returned_shapes(result: Any) -> list:
    """The shape objects a call returned itself: the result, or the members of a list or
    tuple it returned -- not the children they hold."""
    Shape = _build123d().Shape
    found: list = []
    pending = [result]
    while pending:
        value = pending.pop()
        if isinstance(value, Shape):
            found.append(value)
        elif isinstance(value, (list, tuple)):
            pending.extend(reversed(value))
    return found


def _result_shapes(result: Any) -> list:
    """Every shape object a result holds: itself, the members of a list or
    tuple, and anytree children, read off the node state."""
    Shape = _build123d().Shape
    found: list = []
    pending = [result]
    while pending:
        value = pending.pop()
        if isinstance(value, Shape):
            found.append(value)
            pending.extend(reversed(value.__dict__.get("_NodeMixin__children") or ()))
        elif isinstance(value, (list, tuple)):
            pending.extend(reversed(value))
        elif _is_unfolding(value):
            pending.extend(reversed(_bend_lines(value)))
    return found


# --- snapshots ----------------------------------------------------------------------------


class _Entry:
    __slots__ = ("key", "inputs", "snapshot", "effects", "history", "made", "in_place", "handles", "read")

    def __init__(self, *, key: tuple[int, int], inputs: list, snapshot: Any, effects: list,
                 history: Any = None, in_place: bool = False, handles: list = ()) -> None:
        self.key = key
        self.inputs = inputs
        # The inputs as the miss's feature was given them (``kernel_trace.Feature.handles``):
        # what a hit's feature is given too, since its results are the miss's objects.
        self.handles = list(handles)
        self.snapshot = snapshot
        self.effects = effects
        # What the makers reported of the results (``kernel_history.History``), captured on
        # the miss and kept, like the effects, as long as the entry: a hit names from it.
        self.history = history
        self.made: list[_Made] = []
        # The operation changed ``self`` and returned it (``clean``): a hit asked
        # by another object wrapping the same TShape changes THAT object, as the
        # operation would, and returns it.
        self.in_place = in_place
        # A file read's file key and site (``_read_again``), else None.
        self.read: tuple | None = None

    def matches(self, shapes: list) -> bool:
        if len(shapes) != len(self.inputs):
            return False
        for shape, tshape in zip(shapes, self.inputs):
            wrapped = _wrapped(shape)
            if wrapped is None or wrapped.TShape() != tshape:
                return False
        return True

    def refresh(self, feature: int | None, state: _Run, copied: dict[int, tuple | None]) -> None:
        """Bind the entry's shapes to this run, and to the feature of it that hit
        (none for a child's decode)."""
        for made in self.made:
            if feature is not None:
                state.owners[made] = feature
            pending = [made]
            while pending:
                item = pending.pop()
                state.registered[item.tshape] = item
                pending.extend(item.subs)
            if made.position in copied:
                made.origin = copied[made.position]


def _owned(attrs: dict, owner: Any) -> dict:
    """``attrs`` with every dict and list it holds copied: what the object holds of
    its own -- its joints, a decoded child's face colours and finish -- is the
    object's, and the model may change it in place without changing the snapshot."""
    import copy

    # Native FinishedMaterial and its PBR properties are mutable. Own their values
    # both when capturing and when restoring, including finishes painted on faces.
    return {name: copy.deepcopy(value) if name in ("_material", FACE_MATERIALS) else
            own_joints(value, owner) if name == "joints" and isinstance(value, dict) else
            dict(value) if type(value) is dict else list(value) if type(value) is list else value
            for name, value in attrs.items()}


def own_joints(joints: dict, owner: Any) -> dict:
    """A copy of a part's joints that is ``owner``'s: a ``JointDict`` bound to ``owner``, filled
    as a dict is -- its assignment would move each joint across from the part that holds it, and
    set it where it stands in the world. A plain dict, which a model may assign, is copied as one."""
    if type(joints) is dict:
        return dict(joints)
    own = type(joints)(owner)
    dict.update(own, joints)
    return own


def _joint_states(joints: Any) -> list[tuple[Any, dict]]:
    """Each joint a part holds with its own state as it is now: where it stands, the values it was
    connected at, what it is connected to and the mechanism's records on it. A joint is a live object
    the model goes on changing after the operation returned (``attach`` connects it and sets its
    values), so a snapshot that held the object alone would hand back what a later run left on it."""
    if not isinstance(joints, dict):
        return []
    return [(joint, dict(joint.__dict__)) for joint in joints.values() if hasattr(joint, "__dict__")]


class _ShapeState:
    """One live result object as the operation returned it, its joints' state included."""

    __slots__ = ("obj", "attrs", "wrapped", "children", "joints")

    def __init__(self, obj: Any) -> None:
        Shape = _build123d().Shape
        attrs = dict(obj.__dict__)
        wrapped = attrs.pop("_wrapped", None)
        if wrapped is None:
            raise _Unkeyable("an empty result")
        self.obj = obj
        self.wrapped = wrapped.Located(wrapped.Location())
        children = attrs.get("_NodeMixin__children")
        self.children = None
        if children is not None:
            if not all(isinstance(child, Shape) for child in children):
                raise _Unkeyable("a child that is not a shape")
            self.children = [_ShapeState(child) for child in children]
            attrs["_NodeMixin__children"] = None
        self.attrs = _owned(attrs, obj)
        self.joints = _joint_states(self.attrs.get("joints"))

    def restore(self) -> Any:
        attrs = _owned(self.attrs, self.obj)
        if self.children is not None:
            attrs["_NodeMixin__children"] = [state.obj for state in self.children]
        obj = self.obj
        obj.__dict__.clear()
        obj.__dict__["_wrapped"] = _build123d().downcast(self.wrapped.Located(self.wrapped.Location()))
        obj.__dict__.update(attrs)
        # The same joint objects, each in the state it had when the operation returned: no connection,
        # value or record a later run (or a later line of this one) left on them.
        for joint, state in self.joints:
            joint.__dict__.clear()
            joint.__dict__.update(state)
        if self.children is not None:
            for state in self.children:
                state.restore()
        return obj

    def fresh(self, memo: dict | None = None) -> Any:
        """New objects as the operation returned these, each a handle on the same TShape
        (``_sharing``): another placement of the result, the objects it returned left as
        the model holds them now."""
        import copy

        memo = {} if memo is None else memo
        cls = type(self.obj)
        obj = cls.__new__(cls)
        memo[id(self.obj)] = obj
        obj.__dict__["_wrapped"] = _build123d().downcast(self.wrapped.Located(self.wrapped.Location()))
        _note_placed(self.wrapped.TShape())
        # Each joint copied from its state when the operation returned, not from what the model left
        # on it since; as build123d's ``Joint.__deepcopy__`` copies one, its part and connection by
        # reference (rebound below). The joints' dict, copied next, finds these copies in ``memo``.
        for joint, state in self.joints:
            if id(joint) not in memo:
                made = type(joint).__new__(type(joint))
                memo[id(joint)] = made
                for name, value in state.items():
                    made.__dict__[name] = value if name in ("parent", "connected_to") else copy.deepcopy(value, memo)
        for name, value in self.attrs.items():
            if name != "_NodeMixin__children":
                obj.__dict__[name] = value if name in ("topo_path", "_history") else copy.deepcopy(value, memo)
        if self.children is not None:
            obj.__dict__["_NodeMixin__children"] = [state.fresh(memo) for state in self.children]
        if isinstance(obj.__dict__.get("joints"), dict):
            obj.__dict__["joints"] = own_joints(obj.__dict__["joints"], obj)
        for joint in (obj.__dict__.get("joints") or {}).values():
            joint.parent = obj
        # A joint copies its connection by reference (build123d's ``Joint.__deepcopy__``): one
        # connected to a joint made again here is connected to that joint, as ``Shape._copied``
        # connects a copy's joints within it.
        pending = [obj]
        while pending:
            node = pending.pop()
            for joint in (node.__dict__.get("joints") or {}).values():
                if getattr(joint, "connected_to", None) is not None:
                    joint.connected_to = memo.get(id(joint.connected_to), joint.connected_to)
            pending.extend(node.__dict__.get("_NodeMixin__children") or ())
        return obj


class _Sequence:
    __slots__ = ("container", "items")

    def __init__(self, container: type, items: list) -> None:
        self.container = container
        self.items = items

    def restore(self) -> Any:
        return self.container(item.restore() for item in self.items)

    def fresh(self, memo: dict | None = None) -> Any:
        memo = {} if memo is None else memo
        return self.container(item.fresh(memo) for item in self.items)


class _Mapping:
    __slots__ = ("items",)

    def __init__(self, items: list) -> None:
        self.items = items

    def restore(self) -> Any:
        return {name: item.restore() for name, item in self.items}

    def fresh(self, memo: dict | None = None) -> Any:
        memo = {} if memo is None else memo
        return {name: item.fresh(memo) for name, item in self.items}


class _Literal:
    __slots__ = ("value",)

    def __init__(self, value: Any) -> None:
        self.value = value

    def restore(self) -> Any:
        return self.value

    def fresh(self, memo: dict | None = None) -> Any:
        return self.value


def _is_unfolding(value: Any) -> bool:
    """Whether a result is what ``Shell.unfold`` returns (build123d's ``UnfoldOutput``), or the face map
    inside it, by its class's name and module: no import of build123d's sheet module to ask."""
    kind = type(value)
    return kind.__name__ in ("UnfoldOutput", "FaceMap") and str(kind.__module__).startswith("build123d")


def _bend_lines(value: Any) -> list:
    """The bend lines an unfold made, a bend's record each (an ``UnfoldOutput``'s, or its face map's): the
    shapes it holds that it made. The sheet faces its records name are its input's, keyed by the shell they
    are faces of."""
    face_map = value.face_map if type(value).__name__ == "UnfoldOutput" else value
    return [record.bend_line for record in dict.values(face_map) if record.bend_line is not None]


class _Unfolding:
    """``Shell.unfold``'s result, ``(flat, face_map)``: the flat pattern as any result is kept, and its face map,
    a dict keyed by the hash of each of the pattern's faces (their TShapes, which a hit hands back unchanged),
    whose records hold the folded sheet's face each developed from and a bend's line. A hit hands back the
    same map holding the same records, each of their shapes restored."""

    __slots__ = ("container", "flat", "face_map", "records")

    def __init__(self, value: Any) -> None:
        self.container = type(value)
        self.flat = _ShapeState(value.flat)
        self.face_map = value.face_map
        self.records = [(key, record, _ShapeState(record.sheet_face),
                         None if record.bend_line is None else _ShapeState(record.bend_line))
                        for key, record in dict.items(value.face_map)]

    def restore(self) -> Any:
        flat = self.flat.restore()
        for _key, _record, face, line in self.records:
            face.restore()
            if line is not None:
                line.restore()
        dict.clear(self.face_map)
        dict.update(self.face_map, ((key, record) for key, record, _face, _line in self.records))
        return self.container(flat, self.face_map)

    def fresh(self, memo: dict | None = None) -> Any:
        import dataclasses

        memo = {} if memo is None else memo
        flat = self.flat.fresh(memo)
        face_map = type(self.face_map)()
        # The keys stay: a fresh face is a new handle on the same TShape.
        dict.update(face_map, ((key, dataclasses.replace(record, sheet_face=face.fresh(memo),
                                                         bend_line=None if line is None else line.fresh(memo)))
                               for key, record, face, line in self.records))
        return self.container(flat, face_map)


class _Adopt:
    """A constructor's result: the TopoDS it built, for the next construction
    of the same thing to wrap."""

    __slots__ = ("wrapped", "slot")

    def __init__(self, wrapped: Any, slot: str | None) -> None:
        if wrapped is None:
            raise _Unkeyable("an empty construction")
        self.wrapped = wrapped.Located(wrapped.Location())
        self.slot = slot

    def restore(self) -> Any:
        return self.wrapped.Located(self.wrapped.Location())


def _snapshot(value: Any) -> Any:
    if isinstance(value, _build123d().Shape):
        return _ShapeState(value)
    if _is_unfolding(value):
        return _Unfolding(value)
    if isinstance(value, (list, tuple)):
        return _Sequence(type(value), [_snapshot(item) for item in value])
    if type(value) is dict:
        return _Mapping([(name, _snapshot(item)) for name, item in value.items()])
    if value is None or isinstance(value, (bool, int, float, str, bytes)):
        return _Literal(value)
    if getattr(type(value), "__kernel_value__", False):
        return _Literal(value)  # a read-only value (``reader.Mesh``): a hit hands back the same object
    raise _Unkeyable(f"a result that cannot be kept: {type(value).__name__}")


# --- effects on inputs ----------------------------------------------------------------------
#
# What an operation does to its inputs is read as each sub-shape's state
# (``_state``) after the operation and compared with the state before it. The
# memo keeps the state it last read of every sub-shape of a memoized shape
# (``_STATE``): written when a capture reads it and when a ledger row sets it,
# forgotten with the entry whose result holds the sub-shape. So an input is
# walked once per operation, after it, and the state before is what the memo
# already holds.

_STATE: dict[Any, tuple] = {}
# Every sub-shape of every persistent root, by TShape, to the first root registered
# holding it (``_register``): what a foreign or transient wrapper embeds when it holds
# one of them (``_embedded``). Forgotten with the root (``_forget_states``).
_SUBS: dict[Any, "_Made"] = {}


class _Captured:
    """One input before the operation: its full map, the TShape of each of its
    sub-shapes by ordinal and each one's state -- or, for a compound's
    constructor (``top``), its own TShape and state alone. A transient-only input
    keeps no scalar states: its topology alone guards its lineage registration."""

    __slots__ = ("index", "handle", "mapped", "tshapes", "rows", "embedded", "known", "top", "_held")

    def __init__(self, index: int, handle: Any, embedded: list[_Made], known: bool, *,
                 topology: tuple[Any, list] | None = None, structural_only: bool = False,
                 top: bool = False) -> None:
        self.index = index
        self.handle = handle
        self.embedded = embedded
        self.top = top
        if top:
            topology = (None, [handle.TShape()])
        # A directly memoized shape's sub-shapes have states the memo keeps.
        # Roots reached through uncontrolled wrappers are read fresh and kept nowhere.
        self.known = known
        self.mapped, self.tshapes = _mapped(handle) if topology is None else topology
        self._held = None
        if structural_only:
            self.rows = None
        elif known:
            rows = []
            kept = _STATE.get
            for tshape in self.tshapes:
                state = kept(tshape)
                if state is None:
                    state = _STATE[tshape] = _state(tshape)
                rows.append(state)
            self.rows = rows
        else:
            self.rows = [_state(tshape) for tshape in self.tshapes]

    def held(self) -> set:
        """The TShapes of its sub-shapes, as a set (``_covered``)."""
        if self._held is None:
            self._held = set(self.tshapes)
        return self._held


def _capture(shapes: list, *, embedded: bool = False, top: bool = False) -> list[_Captured]:
    """The inputs the operation may change: one per TShape, in call order, less
    any that is a sub-shape of another input (its ancestor's delta covers it).
    With ``embedded`` (an uncached call), each persistent root a foreign or
    transient input embeds is captured separately, with fresh scalar state. A
    transient input keeps only its topology map so a structural change forgets
    its old registration without blaming the unchanged roots it contains. A
    foreign input that embeds none is noted for the run (``_Run.foreign``) and
    passed over without a walk while its children are as many as when noted.
    With ``top`` (a call that composes its inputs, ``_composes``, which changes
    nothing of one but its own ``Free`` flag), each memoized input is captured as
    its own TShape alone, and nothing else is: no input's structure or embedded
    root can change."""
    state = getattr(_LOCAL, "run", None)
    distinct: list[_Captured] = []
    protected: dict[Any, _Captured] = {}
    seen: set = set()
    for index, shape in enumerate(shapes):
        wrapped = _wrapped(shape)
        if wrapped is None:
            continue
        tshape = wrapped.TShape()
        if tshape in seen:
            continue
        seen.add(tshape)
        made = _made_of(tshape, state)
        if top:
            if made is not None and made.persistent():
                distinct.append(_Captured(index, wrapped.Located(wrapped.Location()), [], known=True, top=True))
            continue
        topology = None
        structural_only = False
        if embedded and (made is None or not made.persistent()):
            if made is None and state is not None and state.foreign.get(tshape) == tshape.NbChildren():
                continue
            topology = _mapped(wrapped)
            roots = _embedded(wrapped, state, tshapes=topology[1])
            for root in roots:
                if root.tshape not in protected:
                    protected[root.tshape] = _Captured(index, root.handle(), [root], known=False)
            if made is None:
                if not roots and state is not None:
                    state.foreign[tshape] = tshape.NbChildren()
                continue
            structural_only = made.origin is _NO_COPY or made.origin is None
        distinct.append(_Captured(index, wrapped.Located(wrapped.Location()), [],
                                  known=made is not None and made.persistent(),
                                  topology=topology, structural_only=structural_only))
    if top:
        return distinct  # one TShape each: none covers another's state
    # A protected root is captured once even if it is also a direct input. Keep
    # each root's protection independent of the wrappers' topology guards and
    # of other roots that share or contain some of its native sub-shapes.
    distinct = [item for item in distinct if item.rows is None or item.handle.TShape() not in protected]
    return [item for item in distinct
            if item.rows is None or not _covered(item, distinct)] + list(protected.values())


# Past this many inputs, which input may hold which is told by their sub-shapes first.
_COVER_SCAN = 4


def _covered(item: _Captured, distinct: list[_Captured]) -> bool:
    """Whether another captured input's map holds ``item``: its ancestor's delta covers it.
    Only an input holding item's TShape can; with many inputs (a wire's edges), those are
    found by their sub-shapes first, and only they are asked."""
    others = [other for other in distinct if other is not item and other.rows is not None]
    if len(others) > _COVER_SCAN:
        tshape = item.handle.TShape()
        others = [other for other in others if tshape in other.held()]
    return any(other.mapped.Contains(item.handle) for other in others)


def _embedded(wrapped: Any, state: _Run | None, *, tshapes: list | None = None) -> list[_Made]:
    """The persistent memoized roots a foreign or transient shape holds: by a root's own
    TShape or an extracted sub-shape's (registered), or by any sub-shape of a root
    (``_SUBS``) -- a boolean's result shares its inputs' faces and edges, and an
    operation on it changes them in place."""
    if tshapes is None:
        _map, tshapes = _mapped(wrapped)
    found: list[_Made] = []
    for tshape in tshapes:
        made = _made_of(tshape, state)
        if made is None:
            made = _SUBS.get(tshape)
            if made is not None and made.tainted:
                made = None
        if made is not None and made.persistent() and made.root() not in found:
            found.append(made.root())
    return found


def _effects(captured: list[_Captured], state: _Run) -> tuple[list[tuple[int, "_Effect"]], bool]:
    """What the operation did to its inputs, as replayable deltas noted in the
    ledger; ``sound`` is False when a change could not be captured (the input,
    or what it embeds, was tainted)."""
    effects: list[tuple[int, _Effect]] = []
    sound = True
    rowed: set = set()
    for item in captured:
        tshapes = item.tshapes if item.top else _mapped(item.handle)[1]
        if item.rows is None:
            if tshapes != item.tshapes:
                _STATS["unreplayable"] += 1
                sound = False
                _taint(_made_of(item.handle.TShape(), state), state)
            continue
        rows = [_state(tshape) for tshape in tshapes]
        if item.embedded:
            if tshapes != item.tshapes or rows != item.rows:
                for made in item.embedded:
                    _taint(made, state)
                sound = False
            continue
        if rows == item.rows:
            continue
        effect = _delta(item, tshapes, rows, rowed)
        made = _made_of(item.handle.TShape(), state)
        if effect is None:
            _STATS["unreplayable"] += 1
            sound = False
            _taint(made, state)
            continue
        effect.note(state.id, None if made is None else made.root())
        effects.append((item.index, effect))
        if made is not None:
            made.effects.append(effect)
    return effects, sound


def _mapped(handle: Any) -> tuple[Any, list]:
    """A shape's full ``TopExp`` map, and the TShape of each sub-shape by ordinal."""
    from nanocct.TopoDS import TopoDS_Shape
    mapped = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
    TopExp.MapShapes_s(handle, mapped)
    find = mapped.FindKey
    return mapped, [find(ordinal).TShape() for ordinal in range(1, mapped.Extent() + 1)]


def _state(tshape: Any) -> tuple:
    """One sub-shape's cheap state: kind, tolerance, the seven flags, how many
    representations it holds, and an edge's parametric flags. The kernel hands a
    TShape back as its own class, which says its kind: an edge, a vertex or a face
    is told by it without the kind being asked; any other by its kind."""
    flags = (tshape.Free(), tshape.Modified(), tshape.Checked(), tshape.Orientable(), tshape.Closed(),
             tshape.Infinite(), tshape.Convex())
    cls = type(tshape)
    if cls is BRep_TEdge:
        return (_EDGE, tshape.Tolerance(), flags, tshape.Curves().Extent(),
                (tshape.SameParameter(), tshape.SameRange(), tshape.Degenerated()))
    if cls is BRep_TVertex:
        return (_VERTEX, tshape.Tolerance(), flags, tshape.Points().Extent(), None)
    if cls is BRep_TFace:
        return (_FACE, tshape.Tolerance(), flags, None, None)
    return (int(tshape.ShapeType()), None, flags, None, None)


def _forget_states(made: _Made) -> None:
    """Drop the states kept of a root's sub-shapes, and that they name it (``_SUBS``):
    the memo no longer holds it. A sub-shape another entry's result shares is read
    again when next captured, and names a root again when a result holding it
    registers -- that entry misses next, its input gone, and registers its own.

    A compound is walked as ``_map_subs`` walked it: a part another root the memo still
    holds keeps its states and its sub-shapes' names, which are that root's to forget, so
    forgetting a container of parts costs its direct children, not the parts' sub-shapes."""
    def forget(tshape: Any) -> None:
        _STATE.pop(tshape, None)
        if _SUBS.get(tshape) is made:
            del _SUBS[tshape]

    handle = made.handle()
    if int(handle.ShapeType()) != _COMPOUND:
        for tshape in _mapped(handle)[1]:
            forget(tshape)
        return
    from nanocct.TopoDS import TopoDS_Iterator

    forget(handle.TShape())
    pending = [handle]
    entered: set = set()
    while pending:
        iterator = TopoDS_Iterator(pending.pop())
        while iterator.More():
            child = iterator.Value()
            iterator.Next()
            tshape = child.TShape()
            held = _REGISTRY.get(tshape)
            if held is not None and not held.tainted and held.persistent() and held.root() is not made \
                    and _SUBS.get(tshape) is not made:
                continue
            if int(child.ShapeType()) == _COMPOUND:
                if tshape not in entered:
                    entered.add(tshape)
                    forget(tshape)
                    pending.append(child)
                continue
            for sub in _mapped(child)[1]:
                forget(sub)


def _representations(tshape: Any, kind: int) -> Any:
    return tshape.ChangeCurves() if kind == _EDGE else tshape.ChangePoints()


def _appended(tshape: Any, kind: int, count: int) -> Any:
    """The representations an edge or a vertex holds past the first ``count``:
    the ones the operation appended, in a list of their own (an element of the
    TShape's own list held from Python would keep nanocct from editing it), or ()."""
    representations = _representations(tshape, kind)
    if representations.Extent() <= count:
        return ()
    taken = type(representations)()
    for at, representation in enumerate(representations):
        if at >= count:
            taken.Append(representation)
    return taken


def _truncate(representations: Any, count: int) -> None:
    """Drop the representations past the first ``count``, from the tail. The
    kernel's list removes from its head: it is reversed in place, its head
    removed as many times, and reversed back -- nothing is rebuilt."""
    extra = representations.Extent() - count
    if extra <= 0:
        return
    representations.Reverse()
    for _ in range(extra):
        representations.RemoveFirst()
    representations.Reverse()


def _delta(item: _Captured, tshapes: list, rows: list[tuple], rowed: set) -> "_Effect | None":
    """The sparse change between the input's state before and after: for each
    sub-shape whose state differs, its scalars and the representations appended,
    read past the count before. None when the change is one no delta expresses:
    a sub-shape added or removed, or standing at another's ordinal, a kind
    changed, representations taken away. A sub-shape two inputs share is rowed
    once; an input whose every change another input rowed has an empty effect."""
    if len(rows) != len(item.rows):
        return None
    changed: list[_Row] = []
    for ordinal, (before, after) in enumerate(zip(item.rows, rows)):
        if before == after:
            continue
        tshape = tshapes[ordinal]
        if tshape != item.tshapes[ordinal] or before[0] != after[0]:
            return None
        if item.known:
            _STATE[tshape] = after
        if tshape in rowed:
            continue
        appended: Any = ()
        if before[3] is not None:
            if after[3] < before[3]:
                return None
            if after[3] > before[3]:
                appended = _appended(tshape, before[0], before[3])
        changed.append(_Row(tshape, before, after, appended))
        rowed.add(tshape)
    return _Effect(changed)


class _Row:
    """One sub-shape's state before and after an operation, settable either way."""

    __slots__ = ("tshape", "before", "after", "appended", "seq", "run")

    def __init__(self, tshape: Any, before: tuple, after: tuple, appended: Any) -> None:
        self.tshape = tshape
        self.before = before
        self.after = after
        self.appended = appended
        self.seq = 0
        self.run = 0

    def set(self, state: tuple) -> None:
        """Set the sub-shape to ``state`` (``before`` or ``after``), touching only
        what differs between the two: the scalars set, the representations the
        operation appended put back or dropped from the tail."""
        tshape, before, after = self.tshape, self.before, self.after
        if before[1] != after[1]:
            tshape.Tolerance(state[1])
        if before[2] != after[2]:
            free, modified, checked, orientable, closed, infinite, convex = state[2]
            tshape.Free(free)
            tshape.Modified(modified)
            tshape.Checked(checked)
            tshape.Orientable(orientable)
            tshape.Closed(closed)
            tshape.Infinite(infinite)
            tshape.Convex(convex)
        if before[4] != after[4]:
            same_parameter, same_range, degenerated = state[4]
            tshape.SameParameter(same_parameter)
            tshape.SameRange(same_range)
            tshape.Degenerated(degenerated)
        if before[3] != after[3]:
            representations = _representations(tshape, before[0])
            if state is after:
                for representation in self.appended:
                    representations.Append(representation)
            else:
                _truncate(representations, before[3])
        _STATE[tshape] = state


class _Effect:
    """One operation's change to one input, as sparse rows, replayable."""

    __slots__ = ("rows", "id", "origin", "_geometric")

    def __init__(self, rows: list[_Row]) -> None:
        self.rows = rows
        self._geometric: bool | None = None
        self.id = next(_EFFECT_IDS)
        # ``(key id, n, input index)`` of the memoized call that had this effect;
        # None for a call that ran plain.
        self.origin: tuple[int, int, int] | None = None

    def geometric(self) -> bool:
        """Whether the change reaches past the shapes' flags: a tolerance, a
        representation, an edge's parametric flags. Its rows never change: read once."""
        if self._geometric is None:
            self._geometric = any(row.before[1] != row.after[1] or row.before[3] != row.after[3] or row.appended
                                  or row.before[4] != row.after[4] for row in self.rows)
        return self._geometric

    def note(self, run_id: int, holder: "_Made | None" = None) -> None:
        """Into the ledger as applied by ``run_id``, the shapes already as the
        operation left them, each row indexed at the roots whose reset may undo it
        (``_rowed``); ``holder`` is the root of the input the effect was on."""
        for row in self.rows:
            row.seq = next(_SEQUENCE)
            row.run = run_id
            _LEDGER.setdefault(row.tshape, []).append(row)
            _rowed(row.tshape, holder)

    def apply(self, run_id: int, holder: "_Made | None" = None) -> None:
        for row in self.rows:
            row.set(row.after)
        self.note(run_id, holder)

    def forget(self) -> None:
        """Out of the ledger without touching the shapes: the memo no longer
        holds what these rows were applied to."""
        for row in self.rows:
            rows = _LEDGER.get(row.tshape)
            if rows is None:
                continue
            kept = [other for other in rows if other is not row]
            if kept:
                _LEDGER[row.tshape] = kept
            else:
                del _LEDGER[row.tshape]
