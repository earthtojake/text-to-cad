"""Tessellation: one part as one buffer a renderer reads without parsing.

**The tolerance is a quarter per cent of the part, and nothing else.** A part is meshed with
``BRepMesh_IncrementalMesh`` at an absolute linear deflection of ``(Lx + Ly + Lz) / 300 *
DEVIATION`` of its own bounding box (``DEVIATION`` 0.25: 0.25 % of the box's mean side, half
FreeCAD's default Deviation of 0.5 %) and an angular deflection of ``ANGULAR`` (28.5 degrees,
FreeCAD's), with the kernel's face parallelism on. The deviation is FreeCAD's halved because a
large arc is drawn as a polygon whose outline no surface normal smooths: a 165 mm flange's rim
is 38 segments at 0.5 %, 0.28 mm short of the circle and corners in a still, and 53 at 0.25 %,
0.15 mm short. The angle sets the segment count of small radii, already finer than a
whole-model picture shows. Measured on 2026-10-25 against 0.5 %: 7 % more triangles on tom and
about half again on juno, mesh time 2 % less on tom and 19 % more on juno. ``TESSELLATION``
names the pair (the three are kept in the kernel-free ``mesh_format``, which the server reads
without the kernel), and a served part's URL carries it, so a browser holding a part's buffer made
at another pair never draws it. The constant pair is configurable nowhere: what the viewer, a
snapshot and the mesh cache hold is meshed at it. A GLB, an STL or a 3MF export alone may give its own
linear deflection (``mesh_shape(tolerance=)``, absolute, in millimetres; ``export/__init__.py``), a
ceiling: a part whose own deflection is finer keeps it, so a tolerance never makes a part coarser
than the viewer draws it (most of a robot's parts are small enough that a quarter per cent of them is
finer than a twentieth of a millimetre), and its own angular deflection (``angle``, in degrees, at most
``ANGULAR``), either alone. Such a part is meshed for that file and never cached; libcad meshes it so too, the same
bytes (``cad_mesh_within``), which an export's parts are meshed by on threads. The call goes
through ``IMeshTools_Parameters`` with one knob set besides:
``EnableControlSurfaceDeflectionAllSurfaces``, which holds analytic faces (torus, sphere,
cone) to the deflection -- measured across nine large documents, from 1.5-2x the deflection to
under 1x, for 2-13 % more triangles on those parts. An export's tolerance sets a second,
``ForceFaceDeflection``: without it a face whose edges carry a looser tolerance is meshed from
those edges, 0.15 mm off a sphere asked for 0.01 (#766); faces with tight edges mesh the same.
Every other knob was measured to change nothing useful and stays at its default.

**BRepMesh as it is.** No check, no second pass, no finer retry, no other tessellator: the
same measurement found the faces left without triangles the same few hundredths of a per
cent at every tolerance, different faces each time, and a retry finer brought back half,
unreliably. A face the mesher leaves without triangles is left out of the buffer -- its
face-table row has no indices -- and named: ``Mesh.unmeshed`` maps its ordinal to the
verdict, the mesher's own status first (``GetStatusFlags`` of the part's mesh, e.g.
``SelfIntersectingWire``: the face's discretized wire crosses itself), then what
``BRepCheck_Analyzer`` says of that face (``check``), which called most such faces valid.

A part is meshed from its binary shape bytes (``shape_bytes``: geometry only, at the
identity), read into a fresh shape: the mesh is a function of those bytes alone -- the same
wherever they are meshed, in this process or in another handed them -- never of a
triangulation some earlier call left on the shape, and the caller's shape is not written
to. (A topological copy is not enough: measured on a large document, a copy and the bytes
read back meshed 65 of 987 parts with other triangles on some planar faces. Nor is the
round trip idempotent: bytes read and written again differ, and so can their mesh. So a
caller hands another process the bytes, never a shape made from them.) The bytes a part is
keyed by are libcad's canonical form of its shape's (``document.part_key``,
``document.part_bytes``), which no read moves, so a worker and a daemon that only read the
xbf mesh one key from the same bytes.

The buffer (``Mesh.to_bytes``, format ``XBM2``) holds float32 positions and surface normals,
uint32 triangle indices, a face table of (face ordinal, first index, index count), an edge
table of (edge ordinal, first point, point count, class) with the edges' polylines, and a
vertex table of (vertex ordinal, x, y, z) for every vertex of the part. Ordinals are
``TopExp.MapShapes`` ordinals of the part, the ordinals its element names are kept by.
Selecting a face is a range of the index buffer; an edge, a range of the polyline buffer.

An edge's class is read from the B-rep alone (``edge_class``): ``FEATURE`` between two
faces that meet at an angle, ``TANGENT`` between two that meet at least G1
(``BRep_Tool.Continuity``, after ``BRepLib.EncodeRegularity`` on the copy), ``SEAM`` where a
face closes on itself, ``BOUNDARY`` with one face, ``NONMANIFOLD`` with more than two.
Degenerate edges are not in the table. An edge's polyline is its polygon on the
triangulation of the first of its faces that has one.

The arrays are read from the kernel without a Python loop per node: the part's
triangulations and polygons are written, as triangulation-only faces and edges, into the
kernel's binary shape format in memory (``BinTools``) and read back with numpy from that
one buffer; a buffer that does not read back as expected falls back to the kernel's
accessors, one node at a time.

The header is 80 little-endian bytes: the magic ``XBM2``, the format version, the counts of
nodes, indices, faces, edges, edge points and vertices, the byte offset of each of the seven
arrays, the two deflections, and three reserved words; then the arrays, each 4-byte
aligned, at their offsets.
"""

from __future__ import annotations

import io
import math
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator

import numpy as np
from nanocct.BRep import BRep_Tool
from nanocct.GeomAbs import GeomAbs_G1
import nanocct.TopoDS as TopoDS
from nanocct.NCollection import NCollection_List

__all__ = ["ANGULAR", "BOUNDARY", "DEVIATION", "FACTS_VERSION", "FEATURE", "HEADER", "MAGIC", "Mesh", "NONMANIFOLD", "SEAM",
           "TANGENT", "TESSELLATION", "check", "deflection", "mesh_shape"]



_G1 = int(GeomAbs_G1)
from cad._engine.arithmetic import dot, norm
from cad._engine.kernel.bounds import box_limits

# BRepMesh_Status bits, as the mesher's GetStatusFlags reports them.
_MESH_FLAGS = ((1, "Failure"), (2, "ReMesh"), (4, "SelfIntersectingWire"), (8, "UserBreak"))

from cad._engine.mesh_format import (
    ANGULAR,
    BOUNDARY,
    CLASS_NAMES,
    DEVIATION,
    FACTS_VERSION,
    FEATURE,
    HEADER,
    MAGIC,
    NONMANIFOLD,
    SEAM,
    TANGENT,
    TESSELLATION,
    VERSION,
    Mesh,
)
from nanocct.NCollection import (
    NCollection_IndexedDataMap,
    NCollection_IndexedMap,
)
from nanocct.TopTools import TopTools_ShapeMapHasher


def deflection(shape: Any) -> float:
    """The linear deflection of ``shape``: ``(Lx + Ly + Lz) / 300 * DEVIATION`` of its
    bounding box, with a floor for a box that is void or a point."""
    from nanocct.Bnd import Bnd_Box
    from nanocct.BRepBndLib import BRepBndLib

    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box, False)
    if box.IsVoid():
        return 0.1
    box.SetGap(0.0)
    xmin, ymin, zmin, xmax, ymax, zmax = box_limits(box)
    return max(((xmax - xmin) + (ymax - ymin) + (zmax - zmin)) / 300.0 * DEVIATION, 1e-4)


def _write(shape: Any) -> bytes:
    from nanocct.BinTools import BinTools, BinTools_FormatVersion_VERSION_4
    from nanocct.TopLoc import TopLoc_Location

    stream = io.BytesIO()
    BinTools.Write_s(shape.Located(TopLoc_Location()), stream, False, False, BinTools_FormatVersion_VERSION_4)
    return stream.getvalue()


# The bookkeeping flags of every sub-shape, as the canonical bytes hold them: (Free,
# Modified, Checked, Locked). They say what was done to a shape, not what it is: a read
# leaves the root free or not depending on the reader, a face maker leaves Checked set.
# Orientable, Closed, Infinite and Convex describe the geometry and are kept.
_BOOKKEEPING = (True, True, False, False)


@contextmanager
def _settled(shape: Any) -> Iterator[None]:
    """``shape`` with every sub-shape's bookkeeping flags at ``_BOOKKEEPING``, set back after: what libcad writes of
    a part's shape, and the shape a kernel operation that clears flags as it walks (``document.direct``) or a
    comparison of two shapes' bytes (the memo's) is given, the model's own flags left as they were."""
    from nanocct.TopExp import TopExp
    from nanocct.NCollection import NCollection_IndexedMap
    from nanocct.TopTools import TopTools_ShapeMapHasher

    mapped = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
    TopExp.MapShapes_s(shape, mapped)
    free, modified, checked, locked = _BOOKKEEPING
    changed = []
    for ordinal in range(1, mapped.Extent() + 1):
        tshape = mapped.FindKey(ordinal).TShape()
        held = (tshape.Free(), tshape.Modified(), tshape.Checked(), tshape.Locked())
        if held != _BOOKKEEPING:
            changed.append((tshape, held))
            tshape.Free(free)
            tshape.Modified(modified)
            tshape.Checked(checked)
            tshape.Locked(locked)
    try:
        yield
    finally:
        for tshape, (free, modified, checked, locked) in changed:
            tshape.Free(free)
            tshape.Modified(modified)
            tshape.Checked(checked)
            tshape.Locked(locked)


def shape_bytes(shape: Any) -> bytes:
    """A part's shape as the kernel's binary shape bytes, geometry only (no triangulation), at the identity, its
    bookkeeping flags at one value (``_settled``): the bytes a part a document read is keyed and meshed from, as libcad
    answers them (``document.part_bytes``: of a document this engine wrote, their canonical form).

    Neither a shape nor its bytes rest under the kernel's reader: reading a shape's bytes sets each sub-shape location
    and direction from its numbers, which moves them by a last bit (``gp_Trsf.SetValues`` normalises and
    orthogonalises the matrix it is given), so each write and read moves them again and some never settle. A part's
    key and everything kept of it are therefore made of libcad's canonical form of these bytes, which no read moves
    (packages/libcad/README.md, "Two rules for a part's key")."""
    with _settled(shape):
        return _write(shape)


def read_shape(data: bytes) -> Any:
    """The shape of ``shape_bytes``: a fresh one, sharing nothing with any other."""
    from nanocct.BinTools import BinTools
    from nanocct.TopoDS import TopoDS_Shape

    shape = TopoDS_Shape()
    BinTools.Read_s(shape, io.BytesIO(bytes(data)))
    return shape


def mesh_shape(shape: Any, *, parallel: bool = True, tolerance: float | None = None,
               angle: float | None = None) -> Mesh:
    """Mesh one part (a shape, or its ``shape_bytes``) at its own frame: its location is not
    applied. ``parallel`` is the kernel's face parallelism; it does not change the result.
    ``tolerance`` is an export's own ceiling on the linear deflection, in millimetres: the finer of it
    and the part's quarter per cent (``deflection``). ``angle`` is its own ceiling on the angular
    deflection, in degrees: the finer of it and ``ANGULAR``."""
    from nanocct.BRepMesh import BRepMesh_IncrementalMesh
    from nanocct.IMeshTools import IMeshTools_Parameters

    local = read_shape(shape if isinstance(shape, (bytes, bytearray, memoryview)) else shape_bytes(shape))
    linear = deflection(local) if tolerance is None else min(deflection(local), float(tolerance))
    angular = ANGULAR if angle is None else min(ANGULAR, math.radians(float(angle)))
    parameters = IMeshTools_Parameters()
    parameters.Deflection, parameters.Angle, parameters.Relative, parameters.InParallel = linear, angular, False, parallel
    parameters.EnableControlSurfaceDeflectionAllSurfaces = True
    parameters.ForceFaceDeflection = tolerance is not None
    mesher = BRepMesh_IncrementalMesh(local, parameters)
    flags = mesher.GetStatusFlags()
    mesh = _extract(local, ", ".join(name for bit, name in _MESH_FLAGS if flags & bit) or "no status")
    mesh.linear, mesh.angular = linear, angular
    return mesh


# --- the B-rep's own facts -----------------------------------------------------------------


def _unique_faces(owners: Any) -> list[Any]:
    """The distinct faces of an ancestor list (a seam's face is in it twice). Read with
    ``First``/``Last``: the bound list's Python iterator costs milliseconds per list."""
    size = owners.Size()
    if size == 0:
        listed = []
    elif size <= 2:
        listed = [owners.First(), owners.Last()][:size]
    else:
        rest = NCollection_List[TopoDS_Shape]()
        rest.Assign(owners)
        listed = []
        while not rest.IsEmpty():
            listed.append(rest.First())
            rest.RemoveFirst()
    found: list[Any] = []
    for owner in listed:
        if not any(owner.IsSame(held) for held in found):
            found.append(owner)
    return [TopoDS.Face(face) for face in found]


def edge_class(edge: Any, faces: list[Any]) -> int:
    """One edge's class from its distinct faces (see the module docstring)."""
    if any(BRep_Tool.IsClosed_s(edge, face) for face in faces):
        return SEAM
    if len(faces) == 1:
        return BOUNDARY
    if len(faces) > 2:
        return NONMANIFOLD
    if len(faces) == 2 and int(BRep_Tool.Continuity_s(edge, faces[0], faces[1])) >= _G1:
        return TANGENT
    return FEATURE


def check(face: Any) -> str:
    """What ``BRepCheck_Analyzer`` says of one face: ``valid``, or each fault it finds on
    the face, its wires and its edges, the wires' first ("wire 1: SelfIntersectingWire;
    face: UnorientableShape")."""
    import nanocct.BRepCheck as brepcheck
    from nanocct.BRepCheck import BRepCheck_Analyzer
    from nanocct.TopAbs import TopAbs_EDGE, TopAbs_WIRE
    from nanocct.TopExp import TopExp_Explorer

    from cad._engine.kernel.checks import probed_statuses

    analyzer = BRepCheck_Analyzer(face)
    if analyzer.IsValid():
        return "valid"

    def faults(statuses: Any) -> list[str]:
        return [str(status).rsplit(".", 1)[-1].removeprefix("BRepCheck_") for status in statuses
                if status != brepcheck.BRepCheck_NoError]

    found: list[str] = []
    for kind, label in ((TopAbs_WIRE, "wire"), (TopAbs_EDGE, "edge")):
        explorer = TopExp_Explorer(face, kind)
        at = 0
        while explorer.More():
            at += 1
            result = analyzer.Result(explorer.Current())
            if result is not None:
                # A seam is met twice, once per orientation, and the analyzer keeps a
                # status in the face's context for one of them only: asked for the other,
                # StatusOnShape raises.
                try:
                    on_face = faults(result.StatusOnShape(face)) if result.IsStatusOnShape(face) else []
                    statuses = faults(result.Status()) + on_face
                except TypeError:  # OCP 8's status list is unbound; scalar checkers still name faults.
                    statuses = faults(probed_statuses(explorer.Current(), face))
                for text in dict.fromkeys(statuses):
                    found.append(f"{label} {at}: {text}")
            explorer.Next()
    result = analyzer.Result(face)
    if result is not None:
        try:
            statuses = faults(result.Status())
        except TypeError:
            statuses = faults(probed_statuses(face))
        found += [f"face: {text}" for text in dict.fromkeys(statuses)]
    if not found:
        return "invalid (kernel diagnostic unavailable)"
    shown = list(dict.fromkeys(found))
    return "; ".join(shown[:6]) + (f"; and {len(shown) - 6} more" if len(shown) > 6 else "")


# --- extraction ----------------------------------------------------------------------------


@dataclass
class _Face:
    ordinal: int
    triangulation: int  # its index among the distinct triangulations, -1 for none
    transform: np.ndarray | None  # 3x4, or None at the identity
    reversed: bool


def _transform(location: Any) -> np.ndarray | None:
    if location.IsIdentity():
        return None
    value = location.Transformation().Value
    return np.array([[value(row, column) for column in (1, 2, 3, 4)] for row in (1, 2, 3)])


def _extract(shape: Any, mesher_status: str = "no status") -> Mesh:
    from nanocct.BinTools import BinTools, BinTools_FormatVersion_VERSION_4
    from nanocct.BRep import BRep_Builder, BRep_Tool
    from nanocct.BRepLib import BRepLib, BRepLib_ToolTriangulatedShape
    from nanocct.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED, TopAbs_VERTEX
    from nanocct.TopExp import TopExp
    from nanocct.TopLoc import TopLoc_Location
    from nanocct.TopoDS import (
        TopoDS_Compound,
        TopoDS_Edge,
        TopoDS_Face,
    )
    import nanocct.TopoDS as TopoDS
    from nanocct.NCollection import (
        NCollection_IndexedDataMap,
        NCollection_IndexedMap,
    )
    from nanocct.TopTools import TopTools_ShapeMapHasher

    faces = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
    TopExp.MapShapes_s(shape, TopAbs_FACE, faces)
    builder = BRep_Builder()
    holder = TopoDS_Compound()
    builder.MakeCompound(holder)
    triangulations: dict[Any, int] = {}
    held: list[Any] = []
    face_rows: list[_Face] = []
    by_face: dict[Any, int] = {}
    unmeshed: dict[int, str] = {}
    for ordinal in range(1, faces.Extent() + 1):
        face = TopoDS.Face(faces.FindKey(ordinal))
        location = TopLoc_Location()
        triangulation = BRep_Tool.Triangulation_s(face, location)
        if triangulation is None or triangulation.NbTriangles() == 0:
            face_rows.append(_Face(ordinal, -1, None, False))
            unmeshed[ordinal] = f"BRepMesh: {mesher_status}; BRepCheck: {check(face)}"
            continue
        tshape = face.TShape()
        index = triangulations.get(tshape)
        if index is None:
            BRepLib_ToolTriangulatedShape.ComputeNormals_s(face, triangulation)
            index = triangulations[tshape] = len(held)
            held.append(triangulation)
            bare = TopoDS_Face()
            builder.MakeFace(bare, triangulation)
            builder.Add(holder, bare)
        face_rows.append(_Face(ordinal, index, _transform(location), face.Orientation() == TopAbs_REVERSED))
        by_face[tshape] = index

    BRepLib.EncodeRegularity_s(shape, 1e-3)  # the copy's own edges: continuity for the classes
    edges = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
    TopExp.MapShapes_s(shape, TopAbs_EDGE, edges)
    ancestors = NCollection_IndexedDataMap[TopoDS_Shape, NCollection_List[TopoDS_Shape], TopTools_ShapeMapHasher]()
    TopExp.MapShapesAndAncestors_s(shape, TopAbs_EDGE, TopAbs_FACE, ancestors)
    polygons: dict[tuple, int] = {}
    polygon_list: list[Any] = []
    # ordinal, class, polygon (-1 for none), its face's transform
    edge_rows: list[tuple[int, int, int, np.ndarray | None]] = []
    for ordinal in range(1, edges.Extent() + 1):
        edge = TopoDS.Edge(edges.FindKey(ordinal))
        if BRep_Tool.Degenerated_s(edge):
            continue
        at = ancestors.FindIndex(edge)
        owners = _unique_faces(ancestors.FindFromIndex(at)) if at else []
        kind = edge_class(edge, owners) if owners else BOUNDARY
        found = None
        for face in owners:
            location = TopLoc_Location()
            triangulation = BRep_Tool.Triangulation_s(face, location)
            index = by_face.get(face.TShape()) if triangulation is not None else None
            if index is None:
                continue
            polygon = BRep_Tool.PolygonOnTriangulation_s(edge, triangulation, location)
            if polygon is not None:
                found = (polygon, triangulation, index, location)
                break
        if found is None:
            edge_rows.append((ordinal, kind, -1, None))
            continue
        polygon, triangulation, face_index, location = found
        # An extrusion's far cap shares its edges' TShapes with the near cap's, moved by a
        # location: the same face holds a polygon for each, so the edge's location is the key's too.
        key = (edge.TShape(), edge.Location().HashCode(), face_index)
        index = polygons.get(key)
        if index is None:
            index = polygons[key] = len(polygon_list)
            polygon_list.append((polygon, face_index))
            bare = TopoDS_Edge()
            builder.MakeEdge(bare)
            builder.UpdateEdge(bare, polygon, triangulation)
            builder.Add(holder, bare)
        edge_rows.append((ordinal, kind, index, _transform(location)))

    vertex_map = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
    TopExp.MapShapes_s(shape, TopAbs_VERTEX, vertex_map)
    vertices = np.zeros((vertex_map.Extent(), 4), dtype=np.float32)
    for ordinal in range(1, vertex_map.Extent() + 1):
        point = BRep_Tool.Pnt_s(TopoDS.Vertex(vertex_map.FindKey(ordinal)))
        vertices[ordinal - 1] = (ordinal, point.X(), point.Y(), point.Z())

    stream = io.BytesIO()
    BinTools.Write_s(holder, stream, True, True, BinTools_FormatVersion_VERSION_4)
    read = _read_dump(stream.getvalue(), len(held), len(polygon_list))
    if read is None:
        read = _read_accessors(held, [polygon for polygon, _index in polygon_list])
    mesh = _assemble(face_rows, edge_rows, polygon_list, *read, vertices)
    mesh.unmeshed = unmeshed
    return mesh


def _section(data: bytes, name: bytes, start: int) -> tuple[int, int]:
    at = data.find(b"\n" + name + b" ", start)
    if at < 0:
        raise ValueError(name)
    end = data.index(b"\n", at + 1)
    return int(data[at + len(name) + 2:end]), end + 1


def _read_dump(data: bytes, expected: int, expected_polygons: int) -> tuple[list, list] | None:
    """The triangulations and polygons of a ``BinTools`` dump (format 4), or None when the
    dump does not read as one: the counts differ, or the shapes section is not where the
    arrays end."""
    try:
        count, at = _section(data, b"PolygonOnTriangulations", 0)
        if count != expected_polygons:
            return None
        polygons = []
        for _ in range(count):
            n = int(np.frombuffer(data, "<i4", 1, at)[0])
            at += 4
            polygons.append(np.frombuffer(data, "<i4", n, at))
            at += 4 * n + 8  # the indices, the deflection
            has_parameters = data[at]
            at += 1
            if has_parameters:
                at += 8 * n
        count, at = _section(data, b"Triangulations", at)
        if count != expected:
            return None
        triangulations = []
        for _ in range(count):
            nodes, triangles = (int(value) for value in np.frombuffer(data, "<i4", 2, at))
            has_uv, has_normals = data[at + 8], data[at + 9]
            at += 18  # the counts, the two flags, the deflection
            points = np.frombuffer(data, "<f8", 3 * nodes, at).reshape(-1, 3)
            at += 24 * nodes
            if has_uv:
                at += 16 * nodes
            corners = np.frombuffer(data, "<i4", 3 * triangles, at).reshape(-1, 3)
            at += 12 * triangles
            normals = None
            if has_normals:
                normals = np.frombuffer(data, "<f4", 3 * nodes, at).reshape(-1, 3)
                at += 12 * nodes
            triangulations.append((points, corners, normals))
        if not data.startswith(b"\nTShapes ", at):
            return None
        return triangulations, polygons
    except (ValueError, IndexError):
        return None


def _read_accessors(held: list, polygons: list) -> tuple[list, list]:
    """The same arrays read one node at a time, through the kernel's accessors."""
    triangulations = []
    for triangulation in held:
        nodes = triangulation.NbNodes()
        points = np.array([triangulation.Node(i).Coord() for i in range(1, nodes + 1)], dtype=float).reshape(-1, 3)
        corners = np.array([triangulation.Triangle(i).Get() for i in range(1, triangulation.NbTriangles() + 1)],
                           dtype=np.int32).reshape(-1, 3)
        normals = None
        if triangulation.HasNormals():
            normals = np.array([(lambda d: (d.X(), d.Y(), d.Z()))(triangulation.Normal(i))
                                for i in range(1, nodes + 1)], dtype=np.float32).reshape(-1, 3)
        triangulations.append((points, corners, normals))
    found = [np.array([polygon.Node(i) for i in range(1, polygon.NbNodes() + 1)], dtype=np.int32)
             for polygon in polygons]
    return triangulations, found


def _turned(points: np.ndarray, transform: np.ndarray) -> np.ndarray:
    """Points (n x 3) times a placement's rotation (``transform[:, :3]``), each row's sum from +0 in index order
    (``arithmetic.py``): a normal's zero keeps the sign it is given."""
    return np.stack([0.0 + points[:, 0] * transform[row, 0] + points[:, 1] * transform[row, 1]
                     + points[:, 2] * transform[row, 2] for row in range(3)], axis=1)


def _assemble(face_rows: list[_Face], edge_rows: list, polygon_list: list, triangulations: list,
              polygons: list, vertices: np.ndarray) -> Mesh:
    """The part's arrays from its faces' triangulations, joined first and computed on as one:
    a part of a thousand faces costs a few array operations, not a few per face."""
    face_table = np.zeros((len(face_rows), 3), dtype=np.uint32)
    face_table[:, 0] = [face.ordinal for face in face_rows]
    meshed = [(row, face) for row, face in enumerate(face_rows) if face.triangulation >= 0]
    points_list, corners_list, normals_list = [], [], []
    node_counts, triangle_counts, stored_flags, reversed_flags = [], [], [], []
    for _row, face in meshed:
        points, corners, stored = triangulations[face.triangulation]
        has = stored is not None and len(stored) == len(points)
        normals = stored if has else np.zeros((len(points), 3), dtype=np.float32)
        if face.transform is not None:
            points = _turned(points, face.transform) + face.transform[:, 3]
            normals = _turned(normals, face.transform)
        points_list.append(points)
        corners_list.append(corners)
        normals_list.append(normals)
        node_counts.append(len(points))
        triangle_counts.append(len(corners))
        stored_flags.append(has)
        reversed_flags.append(face.reversed)
    if meshed:
        nodes = np.asarray(node_counts)
        triangles = np.asarray(triangle_counts)
        positions = np.concatenate(points_list).astype(np.float64, copy=False)
        normals = np.concatenate(normals_list).astype(np.float64)
        bases = np.concatenate(([0], np.cumsum(nodes)[:-1]))
        corners = np.concatenate(corners_list).astype(np.int64) - 1 + np.repeat(bases, triangles)[:, None]
        flipped = np.repeat(np.asarray(reversed_flags), triangles)
        corners[flipped] = corners[flipped][:, [0, 2, 1]]
        a, b, c = positions[corners[:, 0]], positions[corners[:, 1]], positions[corners[:, 2]]
        geometric = np.cross(b - a, c - a)
        stored = np.asarray(stored_flags)
        starts = np.concatenate(([0], np.cumsum(triangles)[:-1]))
        # A triangulation is shared by both orientations of its face: its normals point
        # whichever way the first one to compute them faced.
        facing = np.add.reduceat(dot(geometric, normals[corners[:, 0]]), starts)
        normals[np.repeat(stored & (facing < 0), nodes)] *= -1
        if not stored.all():
            mine = np.repeat(~stored, triangles)
            summed = np.zeros_like(positions)
            for column in range(3):
                np.add.at(summed, corners[mine, column], geometric[mine])
            lengths = norm(summed)[:, None]
            computed = np.repeat(~stored, nodes)
            normals[computed] = (summed / np.where(lengths > 0, lengths, 1))[computed]
        counts = np.zeros(len(face_rows), dtype=np.int64)
        counts[[row for row, _face in meshed]] = triangles * 3
        face_table[:, 2] = counts
        face_table[:, 1] = np.concatenate(([0], np.cumsum(counts)[:-1]))
        positions32, normals32 = positions.astype(np.float32), normals.astype(np.float32)
        indices = corners.astype(np.uint32).ravel()
    else:
        positions32 = normals32 = np.zeros((0, 3), dtype=np.float32)
        indices = np.zeros(0, dtype=np.uint32)
    edge_table = np.zeros((len(edge_rows), 4), dtype=np.uint32)
    lines = []
    point_base = 0
    for row, (ordinal, kind, index, transform) in enumerate(edge_rows):
        if index < 0:
            edge_table[row] = (ordinal, point_base, 0, kind)
            continue
        polygon = polygons[index]
        points, _corners, _normals = triangulations[polygon_list[index][1]]
        line = points[polygon.astype(np.int64) - 1]
        if transform is not None:
            line = _turned(line, transform) + transform[:, 3]
        lines.append(line.astype(np.float32))
        edge_table[row] = (ordinal, point_base, len(line), kind)
        point_base += len(line)

    def joined(items: list, width: int, dtype: Any) -> np.ndarray:
        return np.concatenate(items) if items else np.zeros((0, width) if width > 1 else 0, dtype=dtype)

    return Mesh(positions32, normals32, indices, face_table, edge_table, joined(lines, 3, np.float32), vertices)
