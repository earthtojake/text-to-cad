"""sheet's measurements of exact geometry (``cad._internal.dfm.sheet`` says what they are for), and the unfold.

**The sheet.** Every face is sampled (``_dfm_brep.samples``) and an exact ray cast from each sample into the
material, square to the face, to the next face it crosses. The sheet's thickness ``t`` is the area-weighted
modal distance between a face and the face opposite it (an antiparallel plane, a coaxial cylinder), voted by
the faces that can be a sheet's two sides alone: those ``SKIN_WIDTHS`` times as wide as the two are apart,
each read in its own frame (``_Analysis._width``) -- nothing here reads the part's box in the world, so
nothing turns with its placement. A planar face whose rays mostly reach an antiparallel planar face ``t``
away is a *skin*. A pair of coaxial cylinders, one concave and one convex, whose rays cross ``t`` is a
*bend* (with no flat skin beside them: a tube, or a rolled sheet -- ``rolled``). A face
touching both faces of a pair (a skin and its opposite, a bend's inside and outside) is a cut *edge*; a cone
between a skin and a hole's wall is a countersink, and so is the cone of a hole sunk through the full thickness,
between a skin and its opposite; a cone in several faces (two half faces, as some systems write a hole) is
one. A chamfer or a round of a skin's edge is an *edge break*,
and a face square to the skin it joins to both skins through breaks is a cut edge too (its rays run across
the plate: its width, never its thickness), as is each face of a cut in several faces across the thickness,
joined tangent (a plate extruded both ways along an ellipse or a spline); a bend's end is broken by a cone or a torus about its axis; a break in several faces of one surface (a layer cut it across) is one break, and a countersink cut across is one; a cone, torus or freeform face a thickness across is *formed*
sheet, not a bend. Every other face, and every stretch of a skin whose rays
cross anything but ``t``, is not sheet (``not_sheet``: a boss, a pocket, a round, at its ref, with how far it
departs from ``t``).

**Bends.** The skins and the bends' cylinders joined by tangent edges form the sheet's two *sides*; the
side holding the largest skin is unfolded. Where both hold a skin as large (a sheet's two skins, wherever
nothing is cut into one alone), each is unfolded and read and the report holds what either says (``_merged``):
which is largest is rounding's, and a hole sunk, a pocket stepped or a cut run into a bend from one side reads
differently from each. Its coplanar skins are the flanges; each of its bend cylinders joins one or two of them.
A bend's inside radius is its concave cylinder's, its angle the angle the side's
cylinder spans about the axis (checked against the flanges' normals), its length the cylinder's extent along
the axis, and its tangent lines where the cylinders meet the flanges.

**The unfold.** From the largest flange (of those as large, the first in the part's faces), along its longest straight
edge (of those as long, the first in its edges), each flange is laid into the plane across the bends that join it
(a breadth-first walk): rotated flat about its bend and moved out by the bend allowance ``BA = angle *
(r + K t)`` (the length of the neutral surface, ``K`` the K-factor), the bend itself unrolled into a strip
``BA`` wide. The flanges' faces are moved exactly (a rigid transform each), so their holes and arcs stay
exact; a bend's strip is its cylinder's outline unrolled (exact for straight-ended bends, sampled where an
end is curved), and the breaks of its ends with it, those beside a cut that ends in the bend up to that
cut's line. Two bends meeting tangent with no flat between meet at a joint, a flange of no faces the
walk passes through (``_joints``): a joggle where they turn opposite ways, a compound bend where they turn the
same way; a flange between two opposed bends is an offset's web (``web_of``). The pieces are fused into the flat pattern (``unfold``). Holes, their distances (to the edge,
to each other, to each bend in four conventions), flanges' lengths, reliefs, notches, tabs and webs are all
measured on it, in the plane, by ``cad._internal.sheet_plane``; each found place is mapped back onto the
part for its ref.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from cad._internal import sheet_plane as plane
from cad._internal.dfm import Unmeasured
from cad._internal.dfm import sheet as rules_side
from cad.build123d import _dfm_brep as brep

__all__ = ["FAMILIES", "Unfolded", "measure", "unfold"]

#: The report's families, in order.
FAMILIES = ("parts", "not_sheet", "sharp_bends", "bends", "flanges", "channels", "reliefs", "hems", "curls", "holes",
            "hole_spacing", "hole_to_bend", "notches", "tabs", "webs", "gaps")
ITEM_CAP = 300
_PARALLEL = 0.9995
#: Surfaces with no axis to read (``_dfm_brep.Surface``): a cut or a break along an ellipse or a spline is one,
#: and is judged by its sampled normals.
_FREEFORM = ("bspline", "extrusion", "revolution", "offset", "other")
#: The most points a curve's chords are sampled at (an arc's at most 720 too).
_CURVE_POINTS = 720
#: A sheet's skin is at least this many times as wide as the sheet is thick (cad's own line, for which
#: of a part's opposite faces can be a sheet's two sides: a strip 7 mm wide of 2 mm sheet is cut from sheet; a
#: grille's webs, a bar's sides, a block's faces and a tube's two ends are not). Read on each face in its own
#: frame, so the same wherever the part stands.
SKIN_WIDTHS = 2.5
#: Where no face is that wide, one this many times as wide, and ``STRIP_LENGTHS`` times as long, as the part is
#: thick there still makes it a strip of sheet (a 100 x 4 mm strip of 2 mm sheet is laser cut; it has no wider
#: face to outvote). Narrower it is as much a bar on its side (100 x 8 x 6 mm); shorter, a block (40 x 30 x 15
#: mm). cad's own lines too.
STRIP_WIDTHS = 2.0
STRIP_LENGTHS = 10.0
#: A bend this far round or more is a hem (to 185 degrees, its inside diameter within ``sheet.HEM_DIAMETER_T``
#: thicknesses), a U-bend (as far round, wider) or a curl: its mold lines meet at no finite point, so it has no
#: setback, bend deduction or distance from a mold line.
HEM_DEG = 175.0


def _tolerance(thickness: float) -> float:
    """Two thicknesses this close are one."""
    return max(0.005, 0.002 * thickness)


def _r(value: Any, digits: int = 4) -> Any:
    if value is None:
        return None
    value = float(value)
    return round(value, digits) + 0.0 if math.isfinite(value) else None  # + 0.0: no -0.0


def _xyz(point: Any) -> list[float]:
    return [round(float(value), 4) + 0.0 for value in point]


class _Sets:
    """Union-find over small integers."""

    def __init__(self) -> None:
        self.parent: dict[int, int] = {}

    def add(self, item: int) -> None:
        self.parent.setdefault(item, item)

    def find(self, item: int) -> int:
        self.add(item)
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def join(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)

    def groups(self) -> list[list[int]]:
        found: dict[int, list[int]] = {}
        for item in sorted(self.parent):
            found.setdefault(self.find(item), []).append(item)
        return list(found.values())


@dataclass
class _Hit:
    area: float
    distance: float | None
    face: int          # the face it reaches (0: none)
    point: np.ndarray


@dataclass
class _Bend:
    number: int
    side_faces: list[int]           # the unfolded side's cylinder faces
    other_faces: list[int]          # the partner side's
    inner: list[int]
    outer: list[int]
    axis: np.ndarray
    origin: np.ndarray
    e1: np.ndarray
    e2: np.ndarray
    radius_side: float
    inside_radius: float
    outside_radius: float
    phi0: float
    span: float
    w0: float
    w1: float
    flanges: dict[int, int] = field(default_factory=dict)   # flange number -> 0 (at phi0) or 1 (at phi0 + span)
    normals_angle: float | None = None
    k: float = 0.0
    k_source: str = ""
    allowance: float = 0.0
    # placed in the flat: the parent flange's side at x' < 0, the child's at x' > allowance
    parent: int | None = None
    child: int | None = None
    sigma: float = 1.0
    frame: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None   # origin, x', y' in the flat
    to_flat: np.ndarray | None = None                                # the parent's placement (4x4)
    placed: bool = False

    @property
    def angle(self) -> float:
        return math.degrees(self.span)

    def phi(self, points: np.ndarray) -> np.ndarray:
        rel = points - self.origin
        return np.arctan2(rel @ self.e2, rel @ self.e1)

    def w(self, points: np.ndarray) -> np.ndarray:
        return (points - self.origin) @ self.axis

    def tangent_point(self, end: int, w: float = 0.0, radius: float | None = None) -> np.ndarray:
        phi = self.phi0 + (self.span if end else 0.0)
        r = self.radius_side if radius is None else radius
        return self.origin + r * (math.cos(phi) * self.e1 + math.sin(phi) * self.e2) + w * self.axis

    def circumferential(self, end: int) -> np.ndarray:
        phi = self.phi0 + (self.span if end else 0.0)
        return -math.sin(phi) * self.e1 + math.cos(phi) * self.e2


@dataclass
class _Flange:
    number: int
    faces: list[int]
    normal: np.ndarray
    origin: np.ndarray
    area: float
    to_flat: np.ndarray | None = None
    via: int | None = None   # the bend it was reached by
    # a joint, no flange: the line where two bends meet tangent with no flat between them (a joggle), as a
    # flange of no faces the unfold passes through, the two bends' numbers
    joint: tuple[int, int] | None = None


def _greatest_first(values: list[float]) -> list[int]:
    """The indices of lengths greatest first, and those as great (within ``plane.TIE_MM`` of the greatest of them)
    in their own order: equal lengths come out of the kernel some 1e-14 mm apart, and apart another way when the
    part is moved or built again, so which is greatest of equals is rounding's."""
    order = sorted(range(len(values)), key=lambda i: -values[i])
    start = 0
    while start < len(order):
        end = start + 1
        while end < len(order) and values[order[end]] > values[order[start]] - plane.TIE_MM:
            end += 1
        order[start:end] = sorted(order[start:end])
        start = end
    return order


def _opposed(first: _Bend, second: _Bend, flange: _Flange) -> bool:
    """Whether two parallel bends either side of a flange (or a joint) turn opposite ways: their axes on
    opposite sides of its plane (an S, a joggle), not the same side (a U, a compound bend)."""
    if abs(float(first.axis @ second.axis)) < _PARALLEL:
        return False
    a = float((first.origin - flange.origin) @ flange.normal)
    b = float((second.origin - flange.origin) @ flange.normal)
    return a * b < 0.0


@dataclass
class _Region:
    """A piece of the flat pattern and how to map its points back onto the part."""

    loop: plane.Loop
    to_part: Callable[[np.ndarray], np.ndarray]
    faces: list[int]


@dataclass
class _HoleLoop:
    loop: plane.Loop
    location_faces: list[int]
    xyz: np.ndarray
    in_bend: bool = False
    countersink: float | None = None
    ref: str | None = None      # where no face's wire gave it (read back from the flat): the face it lies on


def _matrix(rotation: np.ndarray, translation: np.ndarray) -> np.ndarray:
    m = np.eye(4)
    m[:3, :3] = rotation
    m[:3, 3] = translation
    return m


def _apply(matrix: np.ndarray, points: np.ndarray) -> np.ndarray:
    points = np.asarray(points, dtype=float).reshape(-1, 3)
    return points @ matrix[:3, :3].T + matrix[:3, 3]


def _trsf(matrix: np.ndarray) -> Any:
    from nanocct.gp import gp_Trsf

    trsf = gp_Trsf()
    m = matrix
    trsf.SetValues(m[0, 0], m[0, 1], m[0, 2], m[0, 3], m[1, 0], m[1, 1], m[1, 2], m[1, 3],
                   m[2, 0], m[2, 1], m[2, 2], m[2, 3])
    return trsf


def _perpendicular(axis: np.ndarray) -> np.ndarray:
    trial = np.array([1.0, 0.0, 0.0]) if abs(axis[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    e1 = trial - axis * float(trial @ axis)
    return e1 / np.linalg.norm(e1)


# --- faces: their neighbours and samples -------------------------------------------------------------------


@dataclass(frozen=True)
class _Join:
    """Two faces meeting at an edge, and whether they meet tangent (``smooth``)."""

    ordinal: int
    faces: tuple[int, int]
    smooth: bool
    midpoint: tuple[float, float, float]


def _adjacency(part: brep.Part) -> list[_Join]:
    """Every edge two faces of ``part`` share, whether they meet tangent there, and its midpoint: what
    ``_dfm_brep.edges`` gives less the corner's convexity, in time linear in the edges (each face's
    surface properties made once)."""
    from nanocct.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Curve2d
    from nanocct.BRepGProp import BRepGProp_Face
    from nanocct.gp import gp_Pnt, gp_Vec
    from nanocct.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from nanocct.TopExp import TopExp
    import nanocct.TopoDS as TopoDS
    from nanocct.NCollection import (
        NCollection_IndexedDataMap,
        NCollection_List,
    )
    from nanocct.TopTools import TopTools_ShapeMapHasher
    from nanocct.TopoDS import TopoDS_Shape
    TopTools_IndexedDataMapOfShapeListOfShape = NCollection_IndexedDataMap[TopoDS_Shape, NCollection_List[TopoDS_Shape], TopTools_ShapeMapHasher]

    ancestry = TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(part.shape.wrapped, TopAbs_EDGE, TopAbs_FACE, ancestry)
    props: dict[int, Any] = {}
    found: list[_Join] = []
    for index in range(1, ancestry.Extent() + 1):
        listed = ancestry.FindFromIndex(index)  # iterating an OCCT list from Python costs milliseconds an item
        owners: list[Any] = []
        for owner in ([] if listed.Size() == 0 else [listed.First()] if listed.Size() == 1
                      else [listed.First(), listed.Last()] if listed.Size() == 2 else list(listed)):
            if not any(owner.IsSame(other) for other in owners):
                owners.append(owner)
        if len(owners) != 2:
            continue
        edge = TopoDS.Edge(ancestry.FindKey(index))
        try:
            curve = BRepAdaptor_Curve(edge)
            t = (curve.FirstParameter() + curve.LastParameter()) / 2.0
            point = curve.Value(t)
            normals = []
            for owner in owners:
                face = TopoDS.Face(owner)
                ordinal = part.face_ordinal(face)
                if ordinal not in props:
                    props[ordinal] = BRepGProp_Face(face)
                uv = BRepAdaptor_Curve2d(edge, face).Value(t)
                p, n = gp_Pnt(), gp_Vec()
                props[ordinal].Normal(uv.X(), uv.Y(), p, n)
                size = n.Magnitude()
                normals.append((ordinal, np.array(brep._xyz(n)) / size if size > 1e-300 else np.zeros(3)))
        except Exception:  # noqa: BLE001 - a degenerate edge joins nothing to measure
            continue
        (a, na), (b, nb) = normals
        between = math.degrees(math.acos(max(-1.0, min(1.0, float(na @ nb)))))
        found.append(_Join(part.edge_ordinal(edge), (a, b), between < brep.SMOOTH_DEG, brep._xyz(point)))
    return found


def _samples(face: Any, count: int) -> list[brep.Sample]:
    """``count`` points on ``face`` spread by area, each on the surface with its outward normal and its share
    of the face's area: the face's triangulation's triangles taken at evenly spaced fractions of its
    cumulative area, each sample the surface at its triangle's middle (``_dfm_brep.samples`` evaluates every
    sub-triangle's; this evaluates only those taken, the surface's properties made once)."""
    from nanocct.BRep import BRep_Tool
    from nanocct.BRepGProp import BRepGProp_Face
    from nanocct.gp import gp_Pnt, gp_Vec
    from nanocct.TopLoc import TopLoc_Location

    brep._triangulated(face, brep.deflection_for(face))  # the face's own size: the same however it is turned
    location = TopLoc_Location()
    triangulation = BRep_Tool.Triangulation_s(face.wrapped, location)
    if triangulation is None or triangulation.NbTriangles() == 0:
        return []
    trsf = location.Transformation()
    nodes = np.array([brep._xyz(triangulation.Node(i).Transformed(trsf)) for i in range(1, triangulation.NbNodes() + 1)])
    uvs = (np.array([(triangulation.UVNode(i).X(), triangulation.UVNode(i).Y())
                     for i in range(1, triangulation.NbNodes() + 1)]) if triangulation.HasUVNodes() else None)
    corners = np.array([triangulation.Triangle(i).Get() for i in range(1, triangulation.NbTriangles() + 1)]) - 1
    a, b, c = nodes[corners[:, 0]], nodes[corners[:, 1]], nodes[corners[:, 2]]
    areas = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    total = float(areas.sum())
    if total <= 0.0:
        return []
    cumulative = np.cumsum(areas)
    picks = np.searchsorted(cumulative, (np.arange(count) + 0.5) / count * total)
    picks = np.minimum(picks, len(areas) - 1)
    props = BRepGProp_Face(face.wrapped)
    found = []
    for k in picks:
        i, j, l = corners[k]
        if uvs is not None:
            u, v = (uvs[i] + uvs[j] + uvs[l]) / 3.0
            p, n = gp_Pnt(), gp_Vec()
            props.Normal(float(u), float(v), p, n)
            size = n.Magnitude()
            point = np.array(brep._xyz(p))
            normal = np.array(brep._xyz(n)) / size if size > 1e-300 else np.zeros(3)
        else:
            point = (nodes[i] + nodes[j] + nodes[l]) / 3.0
            normal = np.cross(nodes[j] - nodes[i], nodes[l] - nodes[i])
            normal = normal / (np.linalg.norm(normal) or 1.0)
        found.append(brep.Sample(point, normal, total / count))
    return found


def _triangles(face: Any) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None:
    """A face's triangulation: its triangles' corners and each one's outward area vector, or None."""
    from nanocct.BRep import BRep_Tool
    from nanocct.TopAbs import TopAbs_REVERSED
    from nanocct.TopLoc import TopLoc_Location

    brep._triangulated(face, brep.deflection_for(face))
    location = TopLoc_Location()
    triangulation = BRep_Tool.Triangulation_s(face.wrapped, location)
    if triangulation is None or triangulation.NbTriangles() == 0:
        return None
    trsf = location.Transformation()
    nodes = np.array([brep._xyz(triangulation.Node(i).Transformed(trsf)) for i in range(1, triangulation.NbNodes() + 1)])
    corners = np.array([triangulation.Triangle(i).Get() for i in range(1, triangulation.NbTriangles() + 1)]) - 1
    a, b, c = nodes[corners[:, 0]], nodes[corners[:, 1]], nodes[corners[:, 2]]
    outward = 0.5 * np.cross(b - a, c - a) * (-1.0 if face.wrapped.Orientation() == TopAbs_REVERSED else 1.0)
    return a, b, c, outward


def _cut_below(face: Any, skins: list[tuple[np.ndarray, np.ndarray]]) -> float:
    """The volume between ``face`` and the skins it faces (each a point on the skin's plane and its outward
    normal): what a countersink or an edge break cut from the sheet under that skin, the prisms from the
    face's triangulation's triangles up to the plane."""
    found = _triangles(face)
    if found is None:
        return 0.0
    a, b, c, outward = found
    total = 0.0
    for origin, normal in skins:
        shadow = outward @ normal            # each triangle's area in the skin's plane, above 0 where it faces it
        depth = ((origin - a) @ normal + (origin - b) @ normal + (origin - c) @ normal) / 3.0
        total += float((shadow * depth)[(shadow > 0.0) & (depth > 0.0)].sum())
    return total


def _cut_about(face: Any, origin: np.ndarray, axis: np.ndarray, radius: float) -> float:
    """The volume between ``face`` and the cylinder of ``radius`` about ``axis`` it breaks the end of: what a
    bend's end's break cut from the sheet. The flux through the face of the radial field (r - R^2 / r) / 2,
    whose divergence is 1 and which is 0 on the cylinder and lies in the planes that close the cut (the end
    square to the axis, the two through it)."""
    found = _triangles(face)
    if found is None:
        return 0.0
    a, b, c, outward = found
    rel = (a + b + c) / 3.0 - origin
    radial = rel - np.outer(rel @ axis, axis)
    r2 = np.maximum((radial * radial).sum(axis=1), 1e-300)
    return abs(float((0.5 * (1.0 - radius * radius / r2) * (radial * outward).sum(axis=1)).sum()))


# --- wires as points ---------------------------------------------------------------------------------------


def _edge_points(edge: Any, reverse: bool, count: int = 48, more: float = 0.0) -> tuple[np.ndarray, str, Any]:
    """An edge's points in its wire's direction: a line's two ends, a curve sampled; its kind and its circle
    (centre, axis, radius) when it is one. An arc's chords are counted as if it were ``more`` mm longer."""
    from nanocct.BRepAdaptor import BRepAdaptor_Curve
    from nanocct.GeomAbs import GeomAbs_Circle, GeomAbs_Line

    curve = BRepAdaptor_Curve(edge)
    first, last = curve.FirstParameter(), curve.LastParameter()
    kind = curve.GetType()
    circle = None
    if kind == GeomAbs_Line:
        params = np.array([first, last])
        name = "line"
    elif kind == GeomAbs_Circle:
        circ = curve.Circle()
        radius = circ.Radius()
        sweep = abs(last - first)
        step = min(math.radians(5.0), 2.0 * math.acos(max(-1.0, 1.0 - plane.CHORD_MM / radius)) if radius > plane.CHORD_MM
                   else math.radians(5.0))
        n = int(min(720, max(2, math.ceil((sweep + more / max(radius, plane.CHORD_MM)) / max(step, 1e-4))))) + 1
        params = np.linspace(first, last, n)
        name = "circle"
        circle = (np.array(brep._xyz(circ.Location())), np.array(brep._xyz(circ.Position().Direction())), radius)
    else:
        # an ellipse, a spline: ``count`` points, or more where its chords must be to stay within ``CHORD_MM`` of
        # the curve, as an arc's are (``count`` alone left an outline's extent and area short where it bends
        # sharply)
        from nanocct.GCPnts import GCPnts_QuasiUniformDeflection

        params = np.linspace(first, last, count + 1)
        sampled = GCPnts_QuasiUniformDeflection(curve, plane.CHORD_MM, first, last)
        if sampled.IsDone() and sampled.NbPoints() > count + 1:
            params = (np.array([sampled.Parameter(i) for i in range(1, sampled.NbPoints() + 1)])
                      if sampled.NbPoints() <= _CURVE_POINTS else np.linspace(first, last, _CURVE_POINTS))
        name = "curve"
    if reverse:
        params = params[::-1]
    points = np.array([brep._xyz(curve.Value(float(u))) for u in params])
    return points, name, circle


def _wire_loop(wire: Any, face: Any, mapping: Callable[[np.ndarray], np.ndarray] | None = None,
               label: Any = None, redrawn: Callable[[Any, Any], bool] | None = None
               ) -> tuple[plane.Loop, np.ndarray, list[Any]]:
    """A wire of a face as a loop: its points (mapped into the plane by ``mapping``, else the face's own
    XY), each segment's straightness and source edge; also the wire's 3D points and its edges. In the XY,
    an arc ``redrawn`` (its sweep a rounding's) that is a whole number of chords long is kept either way
    (``plane.Loop.ways``)."""
    from nanocct.BRepTools import BRepTools_WireExplorer
    from nanocct.TopAbs import TopAbs_REVERSED

    explorer = BRepTools_WireExplorer(wire, face)
    points3, straight, sources, circles, edges, ways = [], [], [], [], [], []
    while explorer.More():
        edge = explorer.Current()
        reverse = explorer.Orientation() == TopAbs_REVERSED
        pts, kind, circle = _edge_points(edge, reverse)
        edges.append(edge)
        circles.append(circle)
        sampled = [pts]
        if redrawn is not None and circle is not None and redrawn(edge, circle):
            low, high = (_edge_points(edge, reverse, more=slack)[0] for slack in (-plane.TIE_MM, plane.TIE_MM))
            if len(low) < len(high):
                sampled = [low, high]
        ways.append([points[:, :2] for points in sampled])
        for i in range(len(pts) - 1):
            points3.append(pts[i])
            straight.append(kind == "line")
            sources.append(edge)
        explorer.Next()
    if not points3:
        return plane.Loop(np.zeros((0, 2)), np.zeros(0, bool)), np.zeros((0, 3)), edges
    points3 = np.array(points3)
    flat = mapping(points3) if mapping is not None else points3[:, :2]
    loop = plane.Loop(flat[:, :2], np.array(straight), sources, label)
    if circles and all(c is not None for c in circles):
        centres = np.array([c[0] for c in circles])
        radii = np.array([c[2] for c in circles])
        if np.ptp(radii) < 1e-7 and np.ptp(centres, axis=0).max() < 1e-7:
            centre = mapping(centres[:1]) if mapping is not None else centres[:1]
            loop.circle = (float(centre[0, 0]), float(centre[0, 1]), float(radii[0]))
    if loop.circle is None and any(len(sampled) > 1 for sampled in ways):
        loop.ways = ways
    return loop, points3, edges


def _redrawn(pieces: list[Any]) -> Callable[[Any, Any], bool]:
    """Whether an arc of the flat was drawn anew, its sweep so known to within rounding: a break's, drawn
    through three points (``_Analysis._projected``), or a split skin's, merged (``clean``). No arc of the skins'
    and strips' own ``pieces``, whose parameters are exact, is then as long on its circle."""
    from nanocct.BRepAdaptor import BRepAdaptor_Curve
    from nanocct.GeomAbs import GeomAbs_Circle

    arcs = []
    for piece in pieces:
        for edge in piece.edges():
            curve = BRepAdaptor_Curve(edge.wrapped)
            if curve.GetType() == GeomAbs_Circle:
                circ = curve.Circle()
                arcs.append((*brep._xyz(circ.Location())[:2], circ.Radius(),
                             abs(curve.LastParameter() - curve.FirstParameter())))
    own = np.array(arcs, dtype=float).reshape(-1, 4)

    def redrawn(edge: Any, circle: Any) -> bool:
        curve = BRepAdaptor_Curve(edge)
        arc = [*circle[0][:2], circle[2], abs(curve.LastParameter() - curve.FirstParameter())]
        return not (np.abs(own - arc) < plane.TIE_MM).all(axis=1).any()

    return redrawn


def _round(loop: plane.Loop) -> tuple[float, float, float] | None:
    """A round hole whose rim chords drew (a break's, a cone's laid in pieces): its points on one circle, within
    their sag, and no chord sagging more."""
    if len(loop.points) < 12:
        return None
    centre = loop.centroid()
    radii = np.linalg.norm(loop.points - np.asarray(centre)[None], axis=1)
    if float(np.ptp(radii)) > 2.0 * plane.CHORD_MM + 1e-6:
        return None
    radius = float(radii.max())
    half = np.linalg.norm(np.roll(loop.points, -1, axis=0) - loop.points, axis=1) / 2.0
    if float((radius - np.sqrt(np.maximum(radius ** 2 - half ** 2, 0.0))).max()) > 2.0 * plane.CHORD_MM + 1e-6:
        return None
    return (float(centre[0]), float(centre[1]), radius)


def _own_tolerances(face: Any) -> Any:
    """A face laid into the flat with the tolerances its own edges need: what it had in the part was the
    part's, set by edges that are not in the flat (Linux's fillet of an elliptical notch leaves 0.9 mm on a
    vertex), and the flat's fuse would take the breaks within it as touching."""
    from nanocct.BRepLib import BRepLib
    from nanocct.Precision import Precision
    from nanocct.ShapeFix import ShapeFix_ShapeTolerance

    ShapeFix_ShapeTolerance().SetTolerance(face.wrapped, Precision.Confusion_s())
    BRepLib.UpdateTolerances_s(face.wrapped, True)
    return face


def _merged_flat(shape: Any) -> Any:
    """The flat's faces fused and merged where they lie in one plane: every piece is laid into z = 0, but a part
    read back from a STEP leaves a flange's laid plane tilted some 3e-12 rad (its directions rounded), above the
    kernel's 1e-12 for one plane, and the flange would stay a face of its own (its outline read as a cutout)."""
    import build123d as bd
    # OCCT #1541 workaround; back to nanocct.ShapeUpgrade once OCCT is fixed
    from nanocct.AddOns.ShapeClean import ShapeUpgrade_UnifySameDomain

    unify = ShapeUpgrade_UnifySameDomain(shape.wrapped, True, True, True)
    unify.AllowInternalEdges(False)
    unify.SetAngularTolerance(1e-9)
    try:
        unify.Build()
    except Exception:  # noqa: BLE001 - as build123d's clean(): the faces as fused
        return shape
    return bd.Shape.cast(unify.Shape())


def _unslivered(face: Any) -> Any:
    """A flat face without the slivers between a break's projected chords and the skin's exact arc beside it:
    inner wires a few chords' sag wide (twice their area over their length under 0.01 mm)."""
    import build123d as bd

    inner = face.inner_wires()
    kept = [wire for wire in inner if 2.0 * bd.Face(wire).area / max(wire.length, 1e-12) >= 0.01]
    return face if len(kept) == len(inner) else bd.Face(face.outer_wire(), kept)


def _overlap(pieces: list[Any]) -> float:
    """The area of the flat pattern's pieces that lies on another piece: the common area of each two whose
    boxes overlap (two that meet along a line share none), measured by intersecting them -- never by the
    pieces' areas less the fused pattern's, which counts whatever a fuse loses of faces that are not exact
    (a STEP's planes and cylinders written as NURBS)."""
    from nanocct.BRepAlgoAPI import BRepAlgoAPI_Common
    from nanocct.BRepGProp import BRepGProp
    from nanocct.GProp import GProp_GProps

    boxes = [piece.bounding_box() for piece in pieces]
    lo = np.array([(box.min.X, box.min.Y) for box in boxes])
    hi = np.array([(box.max.X, box.max.Y) for box in boxes])
    total = 0.0
    for i in range(len(pieces)):
        within = (np.minimum(hi[i], hi[i + 1:]) - np.maximum(lo[i], lo[i + 1:]) > 1e-6).all(axis=1)
        for j in np.nonzero(within)[0] + i + 1:
            common = BRepAlgoAPI_Common(pieces[i].wrapped, pieces[int(j)].wrapped)
            if not common.IsDone():
                raise RuntimeError("two pieces of the flat pattern could not be intersected")
            props = GProp_GProps()
            BRepGProp.SurfaceProperties_s(common.Shape(), props)
            total += max(0.0, float(props.Mass()))
    return total


def _simplify(points: np.ndarray) -> np.ndarray:
    """A closed polygon without repeated or collinear points."""
    kept = [p for i, p in enumerate(points) if i == 0 or np.linalg.norm(p - points[i - 1]) > 1e-9]
    if len(kept) > 1 and np.linalg.norm(kept[0] - kept[-1]) <= 1e-9:
        kept.pop()
    changed = True
    while changed and len(kept) > 3:
        changed = False
        for i in range(len(kept)):
            a, b, c = kept[i - 1], kept[i], kept[(i + 1) % len(kept)]
            u, v = b - a, c - b
            if abs(u[0] * v[1] - u[1] * v[0]) <= 1e-9 * (np.linalg.norm(u) * np.linalg.norm(v) + 1e-300) \
                    and float(u @ v) >= 0:
                kept.pop(i)
                changed = True
                break
    return np.array(kept)


def _in_line(a: tuple[float, float, float], b: tuple[float, float, float], c: tuple[float, float, float]) -> bool:
    """Whether b lies between a and c on their line, in the plane (within a ten-millionth of a millimetre: a
    short piece's direction is no steadier than its ends are exact)."""
    u, v = (b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1])
    return abs(u[0] * v[1] - u[1] * v[0]) <= 1e-7 * math.hypot(c[0] - a[0], c[1] - a[1]) \
        and u[0] * v[0] + u[1] * v[1] > 0.0


def _chorded(path: list[tuple[float, float, float]]) -> list[tuple[float, float, float]]:
    """A sampled curve's path in the plane as the fewest of its points whose chords stay within ``CHORD_MM``
    of the rest (as an arc's chords do): a curve in a plane square to the plate (the mitre where two rounds
    meet) is its one chord, and no curve is left as chords shorter than the tolerance its face is fused with."""
    points = np.array(path)[:, :2]
    keep = np.zeros(len(points), bool)
    keep[[0, -1]] = True
    spans = [(0, len(points) - 1)]
    while spans:
        first, last = spans.pop()
        if last - first < 2:
            continue
        start, chord = points[first], points[last] - points[first]
        length = float(np.linalg.norm(chord))
        between = points[first + 1:last] - start
        if length > 1e-12:
            along = np.clip(between @ chord / length ** 2, 0.0, 1.0)
            away = np.linalg.norm(between - along[:, None] * chord, axis=1)
        else:  # a closed curve: from its start
            away = np.linalg.norm(between, axis=1)
        furthest = int(np.argmax(away))
        if away[furthest] > plane.CHORD_MM:
            keep[first + 1 + furthest] = True
            spans += [(first, first + 1 + furthest), (first + 1 + furthest, last)]
    return [point for point, kept in zip(path, keep) if kept]


# --- the analysis ------------------------------------------------------------------------------------------


def _band(faces: list[Any]) -> Any | None:
    """The one face that rings of one torus are, each a whole turn and end to end in the torus's own parameter, or
    None. The kernel does not merge them where that parameter runs past its period (the far half of a hole's full
    round, swept); two halves that were two faces whole are not end to end in it, and stay two."""
    import build123d as bd
    from nanocct.BRep import BRep_Tool
    from nanocct.BRepAdaptor import BRepAdaptor_Surface
    from nanocct.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from nanocct.BRepTools import BRepTools

    rings = sorted((BRepTools.UVBounds_s(face.wrapped) for face in faces), key=lambda ring: ring[2])
    if any(abs(u1 - u0 - 2.0 * math.pi) > 1e-9 for u0, u1, _, _ in rings) or \
            any(abs(after[2] - ring[3]) > 1e-7 for ring, after in zip(rings, rings[1:])):
        return None
    along = [BRepAdaptor_Surface(face.wrapped).Torus().Position().Direction() for face in faces]
    if any(along[0].Dot(other) < _PARALLEL for other in along):
        return None
    u0, u1, low, _ = rings[0]
    made = BRepBuilderAPI_MakeFace(BRep_Tool.Surface_s(faces[0].wrapped), u0, u1, low, rings[-1][3], 1e-7)
    if not made.IsDone():
        return None
    band = bd.Face(made.Face().Oriented(faces[0].wrapped.Orientation()))
    area = sum(face.area for face in faces)
    return band if abs(band.area - area) <= 1e-6 * area else None


class _Analysis:
    def __init__(self, part: brep.Part, options: dict[str, Any]) -> None:
        self.part = part
        self.options = options
        self.faces = part.faces()
        self.surfaces = [brep.surface(face) for face in self.faces]
        self.areas = np.array([float(face.area) for face in self.faces])
        self.edges = _adjacency(part)
        self.neighbors: dict[int, set[int]] = {i: set() for i in range(1, len(self.faces) + 1)}
        self.smooth: dict[int, set[int]] = {i: set() for i in range(1, len(self.faces) + 1)}
        self.edge_faces: dict[int, tuple[int, int]] = {}
        for edge in self.edges:
            a, b = edge.faces
            self.neighbors[a].add(b)
            self.neighbors[b].add(a)
            self.edge_faces[edge.ordinal] = (a, b)
            if edge.smooth:
                self.smooth[a].add(b)
                self.smooth[b].add(a)
        self.rays = brep.Rays(part.shape)
        self.thickness: float | None = None
        self.why = ""
        self.skins: set[int] = set()
        self.bend_faces: set[int] = set()
        self.edge_set: set[int] = set()
        self.breaks: dict[int, float] = {}        # chamfers and rounds of a cut edge: face -> its depth along t
        self.break_skins: dict[int, set[int]] = {}  # each one's skins (the side it breaks)
        self.bend_breaks: dict[int, int] = {}     # the breaks of a bend's ends: face -> the bend face it breaks
        self.bend_rounds: set[int] = set()        # those rounded whole, from one of its cylinders to the other
        self.bend_cuts: dict[int, set[int]] = {}  # a cut that ends in a bend, along its axis -> the breaks by it
        self.formed: set[int] = set()             # cones, tori, freeform faces a thickness across: formed
        self.countersinks: dict[int, float] = {}
        self.wall_of: dict[int, int] = {}
        self._cones_read: set[int] = set()
        self._cone_of: dict[int, set[int]] = {}
        self._run_of: dict[int, set[int]] = {}
        self._joined: dict[int, list[Any]] | None = None
        self._merged_from: dict[int, list[int]] = {}  # a piece -> its break's pieces, the first first (``_laid``)
        self.partners: dict[int, set[int]] = {}
        self.not_sheet: list[dict[str, Any]] = []
        self.off_edges: set[int] = set()          # cut edges of a stretch off the sheet's thickness
        self.sharp: list[dict[str, Any]] = []     # corners joined without a bend (sharp_bends)
        self.explained: set[int] = set()          # not_sheet faces a sharp_bends item names
        self.bends: list[_Bend] = []
        self.flanges: list[_Flange] = []
        self.side: set[int] = set()
        self.flat: Any = None
        self.flat_loops: list[plane.Loop] = []
        self.holes: list[_HoleLoop] = []
        self.regions: list[_Region] = []
        self.unfold_note = ""
        self.missing: list[str] = []
        self.joggles: list[dict[str, Any]] = []
        self.overlap = 0.0
        self.sheet_fraction = 0.0
        self.block = False                        # no face a skin's width against its opposite: a bar, a block
        self._boxes: tuple[np.ndarray, np.ndarray] | None = None
        self._sheet_volume: float | None = None
        self._sunk_walls: dict[int, int] | None = None  # each face of a countersunk hole's wall -> its cone

    def ref(self, ordinal: int) -> str:
        return self.part.ref("face", int(ordinal))

    def again(self) -> "_Analysis":
        """This reading of the sheet, its faces, rays and classes shared, with nothing unfolded yet: for the other
        side (``sides``)."""
        other = copy.copy(self)
        other.side, other.flanges, other.bends, other.joggles = set(), [], [], []
        other.sharp, other.explained = [], set(self.explained)
        other.flat, other.flat_loops, other.holes, other.regions = None, [], [], []
        other.unfold_note, other.missing, other.overlap = "", [], 0.0
        other._cones_read = set()
        return other

    def mirrored(self, other: "_Analysis") -> dict[str, str]:
        """The refs of this reading's side, each the face opposite it on ``other``'s side: what one feature is
        called from either side."""
        found: dict[str, str] = {}
        for a in sorted(self.side):
            facing = sorted(b for b in self.partners.get(a, ()) if b in other.side)
            if facing and a not in other.side:
                found[self.ref(a)] = self.ref(facing[0])
        return found

    # -- the sheet ----------------------------------------------------------------------------------------

    def _opposite(self, a: int, b: int) -> bool:
        sa, sb = self.surfaces[a - 1], self.surfaces[b - 1]
        if sa.kind == "plane" and sb.kind == "plane":
            return float(np.dot(sa.normal, sb.normal)) < -_PARALLEL
        if sa.kind == "cylinder" and sb.kind == "cylinder":
            return self._coaxial(sa, sb)
        return False

    @staticmethod
    def _coaxial(sa: brep.Surface, sb: brep.Surface, tolerance: float = 1e-4) -> bool:
        aa, ab = np.array(sa.axis), np.array(sb.axis)
        if abs(float(aa @ ab)) < _PARALLEL:
            return False
        offset = np.array(sb.origin) - np.array(sa.origin)
        return float(np.linalg.norm(offset - aa * float(offset @ aa))) < tolerance * max(1.0, sa.radius or 1.0)

    def probe(self) -> None:
        total = float(self.areas.sum())
        self.hits: dict[int, list[_Hit]] = {}
        self.normals: dict[int, np.ndarray] = {}  # each face's samples' outward normals
        for ordinal, face in enumerate(self.faces, start=1):
            share = self.areas[ordinal - 1] / total if total > 0 else 1.0
            count = 48 if share > 0.02 else 16 if share > 0.002 else 8
            found = []
            samples = _samples(face, count)
            self.normals[ordinal] = np.array([sample.normal for sample in samples]).reshape(-1, 3)
            for sample in samples:
                hit = self.rays.first(sample.point, -sample.normal, skip=1e-6)
                if hit is None:
                    found.append(_Hit(sample.area, None, 0, sample.point))
                else:
                    found.append(_Hit(sample.area, hit[0], self.part.face_ordinal(hit[1]), sample.point))
            self.hits[ordinal] = found

    def _width(self, a: int) -> tuple[float, float]:
        """How wide and how long face ``a`` is, in its own frame: a plane's outline's smallest rectangle's short
        and long sides, a cylinder's length along its axis (both)."""
        surface = self.surfaces[a - 1]
        points = np.array([(p.X, p.Y, p.Z) for edge in self.faces[a - 1].outer_wire().edges()
                           for p in (edge.position_at(float(u)) for u in np.linspace(0.0, 1.0, 9))])
        if surface.kind == "cylinder":
            along = float(np.ptp(points @ np.array(surface.axis)))
            return along, along
        u = _perpendicular(np.array(surface.normal))
        long, short, _ = plane.min_rectangle(np.column_stack([points @ u, points @ np.cross(surface.normal, u)]))
        return short, long

    def classify(self) -> None:
        # The votes for the thickness: every ray between a face and the face opposite it -- an antiparallel
        # plane, a coaxial cylinder (a bend's, a rolled part's) -- that is a skin's, the face ``SKIN_WIDTHS``
        # times as wide as the two are apart. A tube's ends, a bar's sides and a block's faces are opposite too,
        # and are no sheet's skins.
        opposite = {a: [h for h in hs if h.distance is not None and h.face and self._opposite(a, h.face)]
                    for a, hs in self.hits.items()}
        opposite = {a: hs for a, hs in opposite.items() if hs}
        sizes = {a: self._width(a) for a in opposite}
        widths = {a: size[0] for a, size in sizes.items()}
        planar = [(h.distance, h.area) for a, hs in opposite.items() for h in hs
                  if widths[a] >= SKIN_WIDTHS * h.distance * (1.0 - 1e-9)]
        # a strip's faces vote only where no wider face does
        planar = planar or [(h.distance, h.area) for a, hs in opposite.items() for h in hs
                            if widths[a] >= STRIP_WIDTHS * h.distance * (1.0 - 1e-9)
                            and sizes[a][1] >= STRIP_LENGTHS * h.distance * (1.0 - 1e-9)]
        if not planar and opposite:
            # no skin: the facts are read as before, off the opposite faces there are, and the part is not sheet
            widest = max(opposite, key=lambda a: (widths[a], self.areas[a - 1]))
            apart = float(np.median([h.distance for h in opposite[widest]]))
            self.why = (f"no face is {STRIP_WIDTHS:g} times as wide and {STRIP_LENGTHS:g} times as long as it is "
                        f"from the face opposite it (the widest is {widths[widest]:.4g} mm wide and {apart:.4g} mm "
                        "across): a bar or a block, not sheet")
            self.block = True
            planar = [(h.distance, h.area) for hs in opposite.values() for h in hs]
        if not planar:
            self.why = "no face lies opposite another a constant distance across"
            across = [(round(h.distance, 3), h.area) for a, hs in self.hits.items() for h in hs
                      if h.distance is not None and self.surfaces[a - 1].kind not in ("plane", "cylinder")]
            if across:
                totals: dict[float, float] = {}
                for distance, area in across:
                    totals[distance] = totals.get(distance, 0.0) + area
                mode = max(totals, key=totals.get)
                if totals[mode] >= 0.5 * sum(area for _, area in across):
                    self.why = (f"a {mode:.4g} mm shell of freeform faces: formed or stamped, not cut flat and "
                                "bent on a brake")
            return
        distances = np.array([d for d, _ in planar])
        weights = np.array([w for _, w in planar])
        bins = np.round(distances / 1e-3).astype(np.int64)
        totals: dict[int, float] = {}
        for key, weight in zip(bins, weights):
            totals[int(key)] = totals.get(int(key), 0.0) + float(weight)
        peak = max(totals, key=lambda key: (totals[key], -key)) * 1e-3
        tolerance = _tolerance(peak)
        near = np.abs(distances - peak) <= tolerance
        thickness = float((distances[near] * weights[near]).sum() / weights[near].sum())
        self.thickness = thickness
        self.tolerance = tol = _tolerance(thickness)

        # a face's samples share its area equally (``_samples``), so its shares are counted, exactly: summed areas
        # put a face half across at 0.4999999 or 0.5 by the last bits of its area, which a move changes
        share: dict[int, float] = {}
        pair_area: dict[tuple[int, int], float] = {}
        for a, hs in self.hits.items():
            good = 0
            for h in hs:
                if h.distance is not None and h.face and abs(h.distance - thickness) <= tol and self._opposite(a, h.face):
                    good += 1
                    pair_area[(a, h.face)] = pair_area.get((a, h.face), 0.0) + h.area
            share[a] = good / (len(hs) or 1)
        for (a, b), value in pair_area.items():
            sampled = sum(h.area for h in self.hits[a]) or 1.0
            if value >= 0.02 * sampled:
                self.partners.setdefault(a, set()).add(b)
                self.partners.setdefault(b, set()).add(a)
        for a in self.hits:
            kind = self.surfaces[a - 1].kind
            if share[a] >= 0.5 and kind == "plane":
                self.skins.add(a)
            elif share[a] >= 0.5 and kind == "cylinder":
                self.bend_faces.add(a)
        # a coaxial pair whose cylinders meet a skin square to their axis is a hole's wall and a round
        # outline (a washer), not a bend
        for a in list(self.bend_faces):
            axis = np.array(self.surfaces[a - 1].axis)
            for b in self.neighbors[a] - self.smooth[a]:
                if b in self.skins and abs(float(np.dot(self.surfaces[b - 1].normal, axis))) > _PARALLEL:
                    self.bend_faces.discard(a)
                    break
        paired = self.skins | self.bend_faces
        # a countersink: a cone about a skin's normal, meeting that skin and a coaxial hole wall; for the
        # cut edges below it stands in for the skin it is sunk into
        stands_for: dict[int, int] = {}
        for a in self.hits:
            surface = self.surfaces[a - 1]
            if a in paired or surface.kind != "cone":
                continue
            # a cone in several faces (two half faces, as some systems write a hole; one a corner of the outline
            # cuts from the rest) is one: what its faces touch together
            near = self._cone_neighbors(a)
            axis = np.array(surface.axis)
            skins = sorted(b for b in near if b in self.skins
                           and abs(float(np.dot(self.surfaces[b - 1].normal, axis))) > _PARALLEL)
            # a hole's wall (concave): a cone above an outline's convex round is that edge's chamfer
            walls = sorted(b for b in near if self.surfaces[b - 1].kind == "cylinder"
                           and self.surfaces[b - 1].concave is not False
                           and b not in paired and self._coaxial(surface, self.surfaces[b - 1], 1e-3))
            rim = 2.0 * max(self._largest_circle(c) for c in self._cone_faces(a))
            own = [b for b in skins if b in self.neighbors[a]] or skins
            if skins and walls:
                self.countersinks[a] = rim
                self.wall_of[a] = next((b for b in walls if b in self.neighbors[a]), walls[0])
                stands_for[a] = own[0]
            elif surface.concave and any(c in self.partners.get(b, ()) for b in skins for c in skins) \
                    and self._through_circle(a) is not None:
                # a hole sunk through the full thickness, to a knife edge at the far skin or past it: no wall is
                # left, the hole is the cone's small end, and the skin it is sunk into the one it faces
                self.countersinks[a] = rim
                stands_for[a] = max(own, key=lambda b: float(
                    (self.normals[a] @ np.array(self.surfaces[b - 1].normal)).mean()))
        # and for every face of that skin its cone meets (a skin in several faces, split through the hole)
        sunk_into = {a: {b for b in self._cone_neighbors(a) if b in self.skins and self._coplanar(b, skin)}
                     for a, skin in stands_for.items()}
        for a in self.hits:
            if a in paired or a in self.countersinks:
                continue
            near = {c for b in self.neighbors[a] for c in sunk_into.get(b, {b})}
            near = [b for b in near if b in paired]
            if any(c in self.partners.get(b, ()) for b in near for c in near):
                self.edge_set.add(a)
        self._edge_breaks(paired, stands_for)
        self._bend_breaks(paired)
        self._cuts_across(paired)
        self._full_rounds()
        self._whole_depths()
        self._formed(thickness, tol, paired)
        # a face square to two opposite planar faces is a cut edge of whatever lies between them, whatever its
        # thickness: a stretch off the sheet's thickness is judged on its skins, not on its edges' rays, which
        # run along the stretch to its far end
        for a in self.hits:
            if a not in paired and a not in self.countersinks and a not in self.edge_set and a not in self.breaks \
                    and a not in self.formed and self._between_opposites(a):
                self.off_edges.add(a)
        sheet = paired | self.edge_set | set(self.countersinks) | set(self.breaks) | self.formed
        self.sheet_fraction = float(self.areas[[a - 1 for a in sheet]].sum() / self.areas.sum()) if sheet else 0.0
        for a in sorted(self.breaks):
            pieces = self._pieces(a)
            if a != pieces[0]:
                continue  # counted at its first piece
            self._not_sheet(a, "edge_break", None, 0.0, self._middle(a), self.areas[[b - 1 for b in pieces]].sum())
            self.not_sheet[-1].update(deviation_mm=None, break_mm=_r(self.breaks[a]))
            if len(pieces) > 1:
                self.not_sheet[-1]["pieces"] = [self.ref(b) for b in sorted(pieces)]
        for a in sorted(self.formed):
            self._not_sheet(a, "formed", _r(thickness), 0.0, self._middle(a), self.areas[a - 1])
            self.not_sheet[-1]["deviation_mm"] = None
        for a, hs in self.hits.items():
            if (a in sheet and a not in self.skins) or a in self.off_edges:
                continue
            valid = [h for h in hs if h.distance is not None and h.face not in self.countersinks]
            if a in self.skins:
                # a ray that reaches the other skin's break is short by that break, reported as one
                off = [h for h in valid if abs(h.distance - thickness) > tol and h.face not in self.breaks]
                sampled = sum(h.area for h in hs) or 1.0
                if sum(h.area for h in off) < 0.02 * sampled:
                    continue
                worst = max(off, key=lambda h: abs(h.distance - thickness))
                kind = "thicker" if worst.distance > thickness else "thinner"
                self._not_sheet(a, kind, worst.distance, abs(worst.distance - thickness), worst.point,
                                sum(h.area for h in off) / sampled * self.areas[a - 1])
                continue
            kind = "unpaired"
            step = self._step(a, thickness, tol)
            if step is not None:
                # the side of a boss, patch or pocket: its rays run across the feature, so its height off the skin
                # beside it is what it adds to (or takes from) the sheet
                kind, local, point = step
                self._not_sheet(a, kind, local, abs(local - thickness), point, self.areas[a - 1])
                continue
            if valid:
                worst = max(valid, key=lambda h: abs(h.distance - thickness))
                local, deviation, point = worst.distance, abs(worst.distance - thickness), worst.point
                facing = [h for h in valid if h.face and self._opposite(a, h.face)]
                if facing and 2 * len(facing) >= len(hs):  # counted, as share is
                    kind = "thicker" if worst.distance > thickness else "thinner"
            else:
                # no ray of it crosses the part: by its own size (never its box in the world, which turns with it)
                local, deviation = None, math.sqrt(float(self.areas[a - 1]))
                centre = self.faces[a - 1].center()
                point = np.array([centre.X, centre.Y, centre.Z])
            self._not_sheet(a, kind, local, max(deviation, tol), point, self.areas[a - 1])

    def rolled(self) -> tuple[str, str]:
        """What a part with no flat skin whose cylinders are a thickness apart is, and what that means here:
        ("tube", why it is no sheet part) for a closed section; ("rolled", what was not measured) for a sheet
        rolled round with no flat flange, which is sheet, and which this check does not unroll; ("", "") for
        any other part."""
        if self.skins or not self.bend_faces:
            return "", ""
        t = float(self.thickness)
        inside = min(float(self.surfaces[a - 1].radius) for a in self.bend_faces)
        axis = np.array(self.surfaces[min(self.bend_faces) - 1].axis)
        # open where a face along the axis joins the inside to the outside: a slit's wall, the sheet's two ends
        slit = any(self.surfaces[a - 1].kind != "plane" or abs(float(np.dot(self.surfaces[a - 1].normal, axis))) < _PARALLEL
                   for a in self.edge_set)
        if slit:
            return "rolled", (f"a {t:.4g} mm sheet rolled to a {inside:.4g} mm inside radius with no flat flange is "
                              "rolled on plate rolls, not bent on a brake: this check unfolds a part from a flat "
                              "flange, so its roll, its holes and its flat pattern were not measured")
        return "tube", (f"a closed section, a tube of {t:.4g} mm wall and {inside:.4g} mm inside radius: no flat "
                        "blank bends into it")

    def _step(self, a: int, thickness: float, tol: float) -> tuple[str, float, np.ndarray] | None:
        """For a face standing square on a skin beside it (a plane square to it, a cylinder about its normal):
        thicker or thinner, the sheet's thickness plus or less the face's height off that skin, and its
        middle."""
        surface = self.surfaces[a - 1]
        if surface.kind not in ("plane", "cylinder"):
            return None
        for b in self.neighbors[a]:
            if b not in self.skins:
                continue
            normal = np.array(self.surfaces[b - 1].normal)
            square = (abs(float(np.dot(surface.normal, normal))) < 0.01 if surface.kind == "plane"
                      else abs(float(np.dot(surface.axis, normal))) > _PARALLEL)
            if not square:
                continue
            points = self._boundary([a], per_edge=5)
            heights = (points - np.array(self.surfaces[b - 1].origin)) @ normal
            high, low = float(heights.max()), float(heights.min())
            centre = self.faces[a - 1].center()
            middle = np.array([centre.X, centre.Y, centre.Z])
            if high > tol:
                return "thicker", thickness + high, middle
            if -thickness + tol < low < -tol:  # through the sheet it is a cut's wall, not a pocket's
                return "thinner", thickness + low, middle
        return None

    def _between_opposites(self, a: int) -> bool:
        """Whether face ``a`` (a plane or a cylinder) stands square between two opposite planar faces it
        touches, facing away from each other and nearer than its own rays run: the cut edge of a stretch of
        plate, whose rays run along the stretch."""
        surface = self.surfaces[a - 1]
        if surface.kind not in ("plane", "cylinder"):
            return False
        sides = []
        for b in self.neighbors[a]:
            other = self.surfaces[b - 1]
            if other.kind != "plane" or b in self.edge_set:
                continue  # a cut edge's neighbours across the sheet are its skins, never two other cut edges
            normal = np.array(other.normal)
            square = (abs(float(np.dot(surface.normal, normal))) < 0.01 if surface.kind == "plane"
                      else abs(float(np.dot(surface.axis, normal))) > _PARALLEL)
            if square:
                sides.append((normal, np.array(other.origin)))
        # opposite, and facing away from each other: material between them (a pocket's walls face each other);
        # and nearer each other than the face's own rays run: across the stretch, not along it (a boss's top
        # lies between its sides too, but its rays cross less than the sides are apart)
        along = [h.distance for h in self.hits.get(a, ()) if h.distance is not None]
        if not along:
            return False
        reach = float(np.median(along))
        return any(float(p @ q) < -_PARALLEL and float((oq - op) @ p) < 0.0 and -float((oq - op) @ p) < 0.5 * reach
                   for i, (p, op) in enumerate(sides) for q, oq in sides[i + 1:])

    def _middle(self, ordinal: int) -> np.ndarray:
        centre = self.faces[ordinal - 1].center()
        return np.array([centre.X, centre.Y, centre.Z])

    def _square(self, a: int, skin: int) -> bool:
        """Whether face ``a`` stands square to ``skin``: a plane across it, a cylinder about its normal."""
        surface, normal = self.surfaces[a - 1], np.array(self.surfaces[skin - 1].normal)
        if surface.kind == "plane":
            return abs(float(np.dot(surface.normal, normal))) < 0.01
        if surface.kind == "cylinder":
            return abs(float(np.dot(surface.axis, normal))) > _PARALLEL
        if surface.kind in _FREEFORM:  # cut along an ellipse or a spline: square to it at every sample
            cosines = np.abs(self.normals[a] @ normal)
            return bool(len(cosines)) and float(cosines.max()) < 0.01
        return False

    def _break_of(self, b: int, skin: int, t: float, tol: float) -> float | None:
        """How deep face ``b`` reaches into the sheet from ``skin`` (along its normal) where it is a chamfer or
        a round of that skin's edge: a plane at a slant to it, a convex cylinder along it or a cone, torus or
        sphere about its normal, no larger than the thickness and within the sheet; None where it is not."""
        surface, normal = self.surfaces[b - 1], np.array(self.surfaces[skin - 1].normal)
        kind = surface.kind
        if kind == "plane":
            if not 0.01 < abs(float(np.dot(surface.normal, normal))) < _PARALLEL:
                return None
        elif kind == "cylinder":
            if surface.concave is not False or abs(float(np.dot(surface.axis, normal))) > 0.01 \
                    or float(surface.radius or math.inf) > t + tol:
                return None
        elif kind == "cone":
            if abs(float(np.dot(surface.axis, normal))) < _PARALLEL:
                return None
        elif kind in ("torus", "sphere"):
            size = surface.minor_radius if kind == "torus" else surface.radius
            if surface.concave is not False or float(size or math.inf) > t + tol or (
                    kind == "torus" and abs(float(np.dot(surface.axis, normal))) < _PARALLEL):
                return None
        elif kind in _FREEFORM:
            # a chamfer or a round along an ellipse or a spline: facing the skin's side at every sample, at a
            # slant to it somewhere, neither square to it nor flat with it all over
            cosines = self.normals[b] @ normal
            if not len(cosines) or float(cosines.min()) < -0.01 or float(cosines.max()) < 0.01 \
                    or float(cosines.min()) > _PARALLEL:
                return None
        else:
            return None
        return self._depth(b, skin, t, tol)

    def _depth(self, b: int, skin: int, t: float, tol: float) -> float | None:
        """How deep face ``b`` reaches into the sheet from ``skin`` (along its normal), or None where it runs
        out of the sheet."""
        heights = (self._boundary([b], per_edge=3) - np.array(self.surfaces[skin - 1].origin)) @ \
            np.array(self.surfaces[skin - 1].normal)
        if heights.max() > tol or heights.min() < -(t + tol):
            return None
        return float(heights.max() - heights.min())

    def _split_cuts(self, paired: set[int], stands_for: dict[int, int], reached: dict[int, set[int]]) -> None:
        """Cut edges in several faces across the thickness: a plate extruded both ways along an ellipse or a
        spline (the kernel merges the halves of a plane or a cylinder, and leaves a surface of extrusion's two
        faces, split at mid-thickness), layers joined and never merged. No one face of such a cut touches both
        skins. From each skin (and from its countersinks and its breaks, ``reached``) the faces square to it are
        followed through their tangent joins: a face reached from a skin and from its opposite is a cut edge."""
        loose = {a for a in self.hits if a not in paired and a not in self.countersinks and a not in self.edge_set}
        # a face of the cut that is a cut edge already (a break of each skin beside it) is followed through
        through = loose | self.edge_set
        found: dict[int, set[int]] = {}
        for skin in sorted(self.skins):
            doors = {skin} | {c for c, s in stands_for.items() if s == skin} | \
                {b for b, skins in reached.items() if skin in skins}
            front = sorted({a for door in doors for a in self.neighbors[door]
                            if a in through and self._square(a, skin)})
            seen = set(front)
            while front:
                a = front.pop()
                for b in sorted(self.smooth[a]):
                    if b in through and b not in seen and self._square(b, skin):
                        seen.add(b)
                        front.append(b)
            for a in seen & loose:
                found.setdefault(a, set()).add(skin)
        for a, skins in found.items():
            if any(c in self.partners.get(b, ()) for b in skins for c in skins):
                self.edge_set.add(a)

    def _edge_breaks(self, paired: set[int], stands_for: dict[int, int]) -> None:
        """The chamfers and rounds that break the cut edges (``breaks``), and the cut edges behind them: a face
        square to a skin, joined to it and to its opposite skin through such faces, is a cut edge, and so is one
        of a cut in several faces across the thickness (``_split_cuts``). Its rays run across the plate, so
        they measure its width, never its thickness."""
        t, tol = float(self.thickness), self.tolerance
        reached: dict[int, set[int]] = {}
        depth: dict[int, float] = {}
        frontier = [(skin, skin) for skin in sorted(self.skins)]
        for _ in range(3):  # a chamfer, the facet where two meet, the next chamfer
            following = []
            for face, skin in frontier:
                # one surface is one step, in however many pieces layers cut it (``_run``)
                front = list(self.neighbors[face])
                while front:
                    b = front.pop()
                    if b in paired or b in self.countersinks or b in self.edge_set or skin in reached.get(b, ()):
                        continue
                    extent = self._break_of(b, skin, t, tol)
                    if extent is None:
                        continue
                    reached.setdefault(b, set()).add(skin)
                    depth[b] = max(depth.get(b, 0.0), extent)
                    following.append((b, skin))
                    front.extend(self.smooth[b] & self._run(b))
            frontier = following
        for a in self.hits:
            if a in paired or a in self.countersinks or a in self.edge_set or a in reached:
                continue
            near = {stands_for.get(b, b) for b in self.neighbors[a]} & paired
            for b in self.neighbors[a] & set(reached):
                near |= reached[b]
            if any(c in self.partners.get(b, ()) for b in near for c in near) and \
                    any(self._square(a, b) for b in near if b in self.skins):
                self.edge_set.add(a)
        self._split_cuts(paired, stands_for, reached)
        # a break of a cut edge: beside one, beside a break of the opposite skin (two chamfers meeting at a
        # knife edge), or beside such a break (the facet where two chamfers meet)
        used = {b for b in reached if self.neighbors[b] & self.edge_set or any(
            c in self.partners.get(s, ()) for other in self.neighbors[b] & set(reached)
            for s in reached[b] for c in reached[other])}
        grown = True
        while grown:
            grown = False
            for b in reached:
                if b not in used and self.neighbors[b] & used:
                    used.add(b)
                    grown = True
        self.breaks = {b: depth[b] for b in sorted(used)}
        self.break_skins = {b: reached[b] for b in sorted(used)}

    def _bend_breaks(self, paired: set[int]) -> None:
        """The chamfers and rounds of a bend's ends (``bend_breaks``, and ``breaks`` with the skins' own): a
        cone or a torus about the bend's axis beside one of its cylinders, within the sheet and no deeper than
        it, at a cut edge or at a flange's break. A cut edge broken along a flange is broken round the bend
        too, and one rounded whole round it (a full round, r = t/2: a torus from one cylinder to the other,
        which touches both sides and so was read as a cut edge) is a break too (``bend_rounds``)."""
        t, tol = float(self.thickness), self.tolerance
        for c in sorted(self.bend_faces):
            cylinder = self.surfaces[c - 1]
            axis, origin = np.array(cylinder.axis), np.array(cylinder.origin)
            into = 1.0 if cylinder.concave else -1.0  # the sheet lies outside a bend's inside face
            for b in sorted(self.neighbors[c]):
                surface = self.surfaces[b - 1]
                # a full round of the sheet's side run on round the bend: a torus about its axis, t/2 round,
                # between its two cylinders
                whole = b in self.edge_set and surface.kind == "torus" and \
                    abs(float(surface.minor_radius or 0.0) - t / 2) <= tol and \
                    bool(self.neighbors[b] & self.partners.get(c, set()))
                # and one a layer cut in several faces: no one of them touches both cylinders, and none is a cut
                # edge
                run = self._run(b) if surface.kind == "torus" and not whole else {b}
                if len(run) > 1 and abs(float(surface.minor_radius or 0.0) - t / 2) <= tol \
                        and self._coaxial(cylinder, surface, 1e-3) \
                        and not any(a in paired or a in self.countersinks or a in self.edge_set or a in self.breaks
                                    for a in run):
                    near = {x for a in run for x in self.neighbors[a]} - run
                    rel = self._boundary(sorted(run), per_edge=3) - origin
                    depth = into * (np.linalg.norm(rel - np.outer(rel @ axis, axis), axis=1) - float(cylinder.radius))
                    if near & self.partners.get(c, set()) and near & (self.edge_set | set(self.breaks)) \
                            and depth.min() >= -tol and depth.max() <= t + tol:
                        for a in sorted(run):
                            self.breaks[a] = float(depth.max() - depth.min())
                            self.bend_breaks[a] = c
                            self.bend_rounds.add(a)
                        continue
                if b in paired or b in self.countersinks or (b in self.edge_set and not whole) or b in self.breaks \
                        or surface.kind not in ("cone", "torus") or not self._coaxial(cylinder, surface, 1e-3) \
                        or float(surface.minor_radius or 0.0) > t + tol \
                        or not self.neighbors[b] & (self.edge_set | set(self.breaks)):
                    continue
                rel = self._boundary([b], per_edge=3) - origin
                depth = into * (np.linalg.norm(rel - np.outer(rel @ axis, axis), axis=1) - float(cylinder.radius))
                if depth.min() < -tol or depth.max() > t + tol:
                    continue
                self.breaks[b] = float(depth.max() - depth.min())
                self.bend_breaks[b] = c
                if whole:
                    self.bend_rounds.add(b)
                    self.edge_set.discard(b)
                    continue
                # and the rest of it, where a layer cut it in several faces: the one beside the cut edge does
                # not touch the cylinder
                for other in sorted(self._run(b) - {b}):
                    if other in paired or other in self.countersinks or other in self.edge_set or other in self.breaks:
                        continue
                    rel = self._boundary([other], per_edge=3) - origin
                    depth = into * (np.linalg.norm(rel - np.outer(rel @ axis, axis), axis=1) - float(cylinder.radius))
                    if depth.min() < -tol or depth.max() > t + tol:
                        continue
                    self.breaks[other] = float(depth.max() - depth.min())
                    self.bend_breaks[other] = c

    def _cuts_across(self, paired: set[int]) -> None:
        """A cut that ends in a bend, along its axis (a notch's end), its edges broken: a plane parallel to the axis
        that crosses both cylinders and reaches them through their breaks is a cut edge, as it is where it is left
        square. A chamfer or a round along it (behind its plane: a step's wall meets it in a corner, and stands in
        front of it), and the facet where that meets the next cut's, are breaks of the bend (``bend_breaks``);
        they and the breaks of the bend's ends beside them are laid up to the line the cut makes on the side
        unfolded (``bend_cuts``, ``_stopped``)."""
        t, tol = float(self.thickness), self.tolerance
        taken = paired | self.edge_set | set(self.countersinks) | set(self.breaks)
        beside: dict[int, tuple[int, float]] = {}  # a face within the sheet -> the cylinder beside it, and how deep
        along: set[int] = set()                    # those that may break an edge along the axis
        for c in sorted(self.bend_faces):
            cylinder = self.surfaces[c - 1]
            axis, origin = np.array(cylinder.axis), np.array(cylinder.origin)
            into = 1.0 if cylinder.concave else -1.0
            for b in sorted(self.neighbors[c] - taken):
                surface = self.surfaces[b - 1]
                rel = self._boundary([b], per_edge=3) - origin
                depth = into * (np.linalg.norm(rel - np.outer(rel @ axis, axis), axis=1) - float(cylinder.radius))
                if depth.min() < -tol or depth.max() > t + tol:
                    continue
                beside[b] = c, float(np.ptp(depth))
                if (surface.kind == "plane" and abs(float(np.dot(surface.normal, axis))) < 1e-6) or (
                        surface.kind == "cylinder" and surface.concave is False
                        and float(surface.radius or math.inf) <= t + tol
                        and abs(float(np.dot(surface.axis, axis))) > _PARALLEL
                        and not self._coaxial(cylinder, surface, 1e-3)):
                    along.add(b)
        planes = [a for a in self.hits if a not in taken and self.surfaces[a - 1].kind == "plane"]
        found: set[int] = set()  # the breaks of these cuts
        # a chamfer reaches both cylinders through its cut as the cut does through it: the cut is the one that
        # touches neither, or, broken on one side alone, the larger
        for a in sorted(planes, key=lambda a: (bool(self.neighbors[a] & self.bend_faces), -self.areas[a - 1], a)):
            if a in found:
                continue
            surface = self.surfaces[a - 1]
            normal, at = np.array(surface.normal), np.array(surface.origin)
            behind = {b for b in self.neighbors[a] & along
                      if float(((self._boundary([b], per_edge=3) - at) @ normal).max()) <= tol}
            reached = set()
            for b in self.neighbors[a]:
                c = b if b in self.bend_faces else beside[b][0] if b in behind else self.bend_breaks.get(b)
                if c in self.bend_faces:
                    cylinder = self.surfaces[c - 1]
                    if abs(float(normal @ np.array(cylinder.axis))) < 1e-6 and \
                            abs(float(normal @ (at - np.array(cylinder.origin)))) < float(cylinder.radius):
                        reached.add(c)
            if not any(d in self.partners.get(c, ()) for c in reached for d in reached):
                continue
            self.edge_set.add(a)
            along.discard(a)
            beside.pop(a, None)
            broken = behind & along
            # and the facet where one meets the break of the next cut
            broken |= {b for f in broken for b in self.neighbors[f] & set(beside)
                       if self.surfaces[b - 1].kind in (*_FREEFORM, "sphere") and self.neighbors[b] & self.edge_set}
            found |= broken
            for b in sorted(broken):
                self.bend_breaks[b], self.breaks[b] = beside[b]
            self.bend_cuts[a] = broken | {f for b in broken | {a} for f in self.neighbors[b] if f in self.bend_breaks}

    def _break_faces(self, a: int) -> list[int]:
        """Break ``a`` and the faces of its surface that are the same break (``_run``): of the same skins, or of
        the same bend."""
        return sorted(b for b in self._run(a) if b in self.breaks
                      and self.break_skins.get(b) == self.break_skins.get(a)
                      and self.bend_breaks.get(b) == self.bend_breaks.get(a))

    def _whole_depths(self) -> None:
        """A break in several faces is as deep as they are together."""
        for a in sorted(self.breaks):
            group = self._break_faces(a)
            if a != group[0] or len(group) < 2:
                continue
            points = self._boundary(group, per_edge=3)
            if a in self.bend_breaks:
                cylinder = self.surfaces[self.bend_breaks[a] - 1]
                axis, rel = np.array(cylinder.axis), points - np.array(cylinder.origin)
                depth = float(np.ptp(np.linalg.norm(rel - np.outer(rel @ axis, axis), axis=1)))
            else:
                depth = max((float(np.ptp(points @ np.array(self.surfaces[s - 1].normal)))
                             for s in self.break_skins.get(a, ())), default=self.breaks[a])
            for b in group:
                self.breaks[b] = depth

    def _full_rounds(self) -> None:
        """A cut edge rounded whole, from one skin to the other (a full round, r = t/2): a convex cylinder along
        the skins, or a torus or a sphere about their normal, beside both and a break of each. No face of the
        cut is left square to the skins, and the blank ran out to where the round is widest, past both skins'
        outlines: it is a break of both skins (``breaks``), laid into the flat as theirs are (``_halves``), and
        no cut edge."""
        t, tol = float(self.thickness), self.tolerance
        rounds = []
        for a in sorted(self.edge_set):
            if self.surfaces[a - 1].kind not in ("cylinder", "torus", "sphere"):
                continue
            skins = self.neighbors[a] & self.skins
            depths = [self._break_of(a, s, t, tol) for s in sorted(skins)]
            if not depths or any(depth is None for depth in depths) or \
                    not any(c in self.partners.get(b, ()) for b in skins for c in skins):
                continue
            self.edge_set.discard(a)
            self.breaks[a] = max(float(depth) for depth in depths if depth is not None)
            self.break_skins[a] = set(skins)
            rounds.append(a)
        # and one a layer cut in several faces: no one of them touches both skins, and each is a break already,
        # of the skin it is beside or of both. Together they are a break of both
        pieces: set[int] = set()
        for a in sorted(self.breaks):
            run = self._run(a)
            if a in pieces or len(run) < 2 or self.surfaces[a - 1].kind not in ("cylinder", "torus", "sphere"):
                continue
            pieces |= run
            skins = {s for b in run for s in self.neighbors[b] & self.skins}
            if any(b not in self.breaks or b in self.bend_breaks for b in run) or \
                    not any(c in self.partners.get(b, ()) for b in skins for c in skins) or \
                    any(self._break_of(b, s, t, tol) is None for b in run for s in skins):
                continue
            for b in sorted(run):
                self.break_skins[b] = set(skins)
                rounds.append(b)
        # and where two meet at a corner of the outline, the face that turns it (a sphere, a torus, a swept
        # round's surface of revolution), which touches the skins at a point, if at all: within the sheet, a break
        # of the skins of the round beside it
        while rounds:
            a = rounds.pop()
            for b in sorted(self.neighbors[a]):
                kind = self.surfaces[b - 1].kind
                # (a piece of that face a layer cut off may be a break of the one skin it faces already)
                piece = b in self.breaks and len(self._run(b)) > 1 and b not in self.bend_breaks and \
                    self.break_skins.get(b, set()) < self.break_skins[a]
                if (b in self.breaks and not piece) or b in self.edge_set or b in self.skins or b in self.bend_faces \
                        or b in self.countersinks or kind not in ("torus", "sphere", "revolution"):
                    continue
                depths = [self._depth(b, s, t, tol) if kind == "revolution" else self._break_of(b, s, t, tol)
                          for s in sorted(self.break_skins[a])]
                if any(depth is None for depth in depths):
                    continue
                self.breaks[b] = max(float(depth) for depth in depths if depth is not None)
                self.break_skins[b] = set(self.break_skins[a])
                rounds.append(b)

    def _formed(self, thickness: float, tol: float, paired: set[int]) -> None:
        """Cones, tori, spheres and freeform faces whose rays mostly cross the sheet's thickness: sheet formed
        (rolled, spun, stamped), not bent on a brake (``formed``)."""
        for a, hs in self.hits.items():
            if self.surfaces[a - 1].kind not in ("cone", "torus", "sphere", "bspline", "revolution") or \
                    a in paired or a in self.countersinks or a in self.edge_set or a in self.breaks:
                continue
            across = sum(1 for h in hs if h.distance is not None and abs(h.distance - thickness) <= tol)
            if hs and 2 * across >= len(hs):  # counted, as share is
                self.formed.add(a)

    def _largest_circle(self, ordinal: int) -> float:
        from nanocct.BRepAdaptor import BRepAdaptor_Curve
        from nanocct.GeomAbs import GeomAbs_Circle

        best = 0.0
        for edge in self.faces[ordinal - 1].edges():
            curve = BRepAdaptor_Curve(edge.wrapped)
            if curve.GetType() == GeomAbs_Circle:
                best = max(best, curve.Circle().Radius())
        return best

    def _through_circle(self, cone: int) -> tuple[list[Any], np.ndarray, tuple[np.ndarray, np.ndarray, float]] | None:
        """A countersink's hole: its cone's smallest whole circle (where it meets the wall, or the far skin of
        one sunk through the full thickness); None where the cone has no whole circle (a hole the outline
        cuts)."""
        circles = self._whole_circles(cone)
        return circles[0] if circles else None

    def _whole_circles(self, cone: int) -> list[tuple[list[Any], np.ndarray, tuple[np.ndarray, np.ndarray, float]]]:
        """A cone's whole circles, smallest first: each point's edge, the points (closed) and the circle. A cone
        in several faces (two half faces, as some systems write a hole) is whole: its arcs of one circle that
        together are a whole turn are that circle."""
        from nanocct.BRepAdaptor import BRepAdaptor_Curve

        circles: list[tuple[tuple[np.ndarray, np.ndarray, float], float, list[tuple[Any, np.ndarray]]]] = []
        seen: set[int] = set()
        for face in sorted(self._cone_faces(cone)):
            for edge in self.faces[face - 1].edges():
                ordinal = self.part.edge_ordinal(edge)
                if ordinal in seen:
                    continue  # the circle two faces of the cone share
                seen.add(ordinal)
                points, _, circle = _edge_points(edge.wrapped, False)
                if circle is None:
                    continue
                curve = BRepAdaptor_Curve(edge.wrapped)
                turn = abs(curve.LastParameter() - curve.FirstParameter())
                for i, (other, total, arcs) in enumerate(circles):
                    if abs(other[2] - circle[2]) < 1e-6 * max(1.0, circle[2]) \
                            and float(np.linalg.norm(other[0] - circle[0])) < 1e-6 * max(1.0, circle[2]):
                        circles[i] = (other, total + turn, [*arcs, (edge.wrapped, points)])
                        break
                else:
                    circles.append((circle, turn, [(edge.wrapped, points)]))
        whole = []
        for circle, total, arcs in sorted(circles, key=lambda item: item[0][2]):
            if total < 2.0 * math.pi - 1e-6:
                continue
            if len(arcs) == 1:
                edge, points = arcs[0]
                whole.append(([edge] * len(points), points, circle))
                continue
            # the arcs' points in turn about the axis, closed
            centre, axis, _ = circle
            u = _perpendicular(axis)
            v = np.cross(axis, u)
            edges = [edge for edge, points in arcs for _ in points[:-1]]
            points = np.vstack([points[:-1] for _, points in arcs])
            order = np.argsort(np.arctan2((points - centre) @ v, (points - centre) @ u))
            points, edges = points[order], [edges[i] for i in order]
            whole.append(([*edges, edges[0]], np.vstack([points, points[:1]]), circle))
        return whole

    def _cone_neighbors(self, cone: int) -> set[int]:
        """The faces a cone's faces touch, but its own."""
        faces = self._cone_faces(cone)
        return {b for a in faces for b in self.neighbors[a]} - faces

    def _cone_faces(self, cone: int) -> set[int]:
        """``cone`` and the faces of the same cone it runs on in, each joined tangent to the last."""
        if cone in self._cone_of:
            return self._cone_of[cone]

        def same(a: int, b: int) -> bool:
            sa, sb = self.surfaces[a - 1], self.surfaces[b - 1]
            if sb.kind != "cone" or not self._coaxial(sa, sb, 1e-6):
                return False
            ta, tb = math.tan(math.radians(sa.half_angle_deg)), math.tan(math.radians(sb.half_angle_deg))
            if abs(abs(ta) - abs(tb)) > 1e-9 or abs(ta) < 1e-12:
                return False
            apex = lambda s, tan: np.array(s.origin) - np.array(s.axis) * s.radius / tan  # noqa: E731
            return float(np.linalg.norm(apex(sa, ta) - apex(sb, tb))) < 1e-6 * max(1.0, sa.radius)

        found, front = {cone}, [cone]
        while front:
            a = front.pop()
            for b in self.smooth[a] - found:
                if same(a, b):
                    found.add(b)
                    front.append(b)
        for a in found:
            self._cone_of[a] = found
        return found

    def _run(self, a: int) -> set[int]:
        """``a`` and the faces of the same surface it runs on in, each joined tangent to the last: one face a
        layer cut in several (layers joined and never merged). A plane, a cylinder, a cone, a torus and a sphere
        are the same by their figures; any other surface by its kind."""
        if a in self._run_of:
            return self._run_of[a]

        def same(a: int, b: int) -> bool:
            sa, sb = self.surfaces[a - 1], self.surfaces[b - 1]
            if sa.kind != sb.kind:
                return False
            if sa.kind == "plane":
                return self._coplanar(a, b)
            if sa.kind == "cylinder":
                return self._same_cylinder(a, b)
            if sa.kind == "cone":
                return b in self._cone_faces(a)
            near = 1e-6 * max(1.0, float(sa.radius or 0.0))
            if sa.kind in ("torus", "sphere"):
                return float(np.linalg.norm(np.array(sa.origin) - np.array(sb.origin))) < near \
                    and abs(float(sa.radius) - float(sb.radius)) < near \
                    and (sa.kind == "sphere" or (abs(float(sa.minor_radius) - float(sb.minor_radius)) < near
                                                 and abs(float(np.dot(sa.axis, sb.axis))) > _PARALLEL))
            return True

        found, front = {a}, [a]
        while front:
            c = front.pop()
            for b in self.smooth[c] - found:
                if same(c, b):
                    found.add(b)
                    front.append(b)
        for b in found:
            self._run_of[b] = found
        return found

    def _not_sheet(self, ordinal: int, kind: str, local: float | None, deviation: float, point: Any,
                   area: float) -> None:
        self.not_sheet.append({"kind": kind, "surface": self.surfaces[ordinal - 1].kind,
                               "local_thickness_mm": _r(local), "sheet_thickness_mm": _r(self.thickness),
                               "deviation_mm": _r(deviation), "area_mm2": _r(area, 3),
                               # a verdict's: None on a part that is not sheet, or a face a sharp_bends item
                               # explains (the round of a corner modelled without a bend)
                               "judged": True, "location": self.ref(ordinal), "xyz": _xyz(point),
                               "face": int(ordinal)})

    # -- bends --------------------------------------------------------------------------------------------

    def sides(self) -> list[set[int]]:
        """The sides that hold the largest skin, a skin in several faces (split through a hole) whole: its coplanar
        faces joined. Of skins as large, every side that holds one, in the part's faces' order: a sheet's two skins
        are as large wherever nothing is sunk, stepped or cut into one alone, and rounding picks either. One side
        is unfolded at a time (``find_bends``); where two are as large, both are read (``_part``)."""
        if self.thickness is None or not self.skins:
            return []
        sides = _Sets()
        nodes = self.skins | self.bend_faces
        for a in nodes:
            sides.add(a)
            for b in self.smooth[a]:
                if b in nodes:
                    sides.join(a, b)
        groups = sides.groups()
        whole = _Sets()
        for a in self.skins:
            whole.add(a)
            for b in self.smooth[a]:
                if b in self.skins and self._coplanar(a, b):
                    whole.join(a, b)
        skins = self._by_area(whole.groups())
        top = math.sqrt(float(self.areas[[m - 1 for m in skins[0]]].sum()))
        found: list[set[int]] = []
        for skin in skins:
            if math.sqrt(float(self.areas[[m - 1 for m in skin]].sum())) <= top - plane.TIE_MM:
                break
            side = next(set(group) for group in groups if skin[0] in group)
            if side not in found:
                found.append(side)
        return found

    def find_bends(self, side: set[int] | None = None) -> None:
        """Bends and flanges of one side (``sides``: the first where none is given)."""
        if self.thickness is None or not self.skins:
            return
        self.side = set(side) if side is not None else self.sides()[0]
        # flanges: the side's coplanar skins joined by tangent edges
        flats = _Sets()
        for a in self.side:
            if a in self.skins:
                flats.add(a)
                for b in self.smooth[a]:
                    if b in self.skins and b in self.side and self._coplanar(a, b):
                        flats.join(a, b)
        for number, members in enumerate(self._by_area(flats.groups())):
            first = self.surfaces[members[0] - 1]
            self.flanges.append(_Flange(number, members, np.array(first.normal), np.array(first.origin),
                                        float(self.areas[[m - 1 for m in members]].sum())))
        flange_of = {face: flange.number for flange in self.flanges for face in flange.faces}
        cylinders = _Sets()
        for a in self.side & self.bend_faces:
            cylinders.add(a)
            for b in self.neighbors[a]:
                if b in self.side and b in self.bend_faces and self._same_cylinder(a, b):
                    cylinders.join(a, b)
        for number, members in enumerate(cylinders.groups()):
            bend = self._bend(number, members, flange_of)
            if bend is not None:
                self.bends.append(bend)
        self._joints()

    def _by_area(self, groups: list[list[int]]) -> list[list[int]]:
        """Groups of faces largest first, and those as large (the squares of their areas no further apart in side
        than rounding) in the faces' order, which no placement changes."""
        sides = [math.sqrt(float(self.areas[[m - 1 for m in group]].sum())) for group in groups]
        return [groups[i] for i in _greatest_first(sides)]

    def largest(self, faces: Any) -> int:
        """The largest of ``faces``: of those as large (``_greatest_first``), the first."""
        faces = sorted(faces)
        return faces[_greatest_first([math.sqrt(float(self.areas[a - 1])) for a in faces])[0]]

    def _joints(self) -> None:
        """Bends that meet tangent with no flat between them: each meeting a joint, a flange of no faces at the
        tangent line both bends' ends share, so the unfold runs on from one bend to the next -- each bend's strip
        laid on where the last one ends, as a flange between them would be. Two that turn opposite ways are a
        joggle (``joggles``); two the same way round, a compound bend, are unrolled and no more."""
        of: dict[int, _Bend] = {face: bend for bend in self.bends for face in bend.side_faces}
        seen: set[tuple[int, int]] = set()
        for edge in self.edges:
            a, b = edge.faces
            if not edge.smooth or a not in of or b not in of or of[a] is of[b]:
                continue
            first, second = of[a], of[b]
            key = (min(first.number, second.number), max(first.number, second.number))
            if key in seen:
                continue
            point = np.array(edge.midpoint)
            ends = []
            for bend in (first, second):
                phi = float(bend.phi(point[None])[0])
                d0 = abs((phi - bend.phi0 + math.pi) % (2 * math.pi) - math.pi)
                d1 = abs((phi - bend.phi0 - bend.span + math.pi) % (2 * math.pi) - math.pi)
                ends.append(0 if d0 <= d1 else 1)
            if any(end in bend.flanges.values() for end, bend in zip(ends, (first, second))):
                continue  # a flat already meets that end
            seen.add(key)
            import build123d as bd

            at = self.faces[a - 1].normal_at(bd.Vector(*point))
            normal = np.array([at.X, at.Y, at.Z])
            joint = _Flange(len(self.flanges), [], normal / np.linalg.norm(normal), point, 0.0,
                            joint=(first.number, second.number))
            self.flanges.append(joint)
            first.flanges[joint.number] = ends[0]
            second.flanges[joint.number] = ends[1]
            if _opposed(first, second, joint):
                self.joggles.append({"bends": [self.ref(first.inner[0]), self.ref(second.inner[0])], "web_mm": 0.0,
                                     "location": self.ref(first.inner[0]), "xyz": _xyz(point)})
            # two bends the same way round are one compound bend: unrolled through the joint, no joggle

    def find_sharp(self) -> None:
        """Corners joined without a bend (``sharp_bends``): two skins at an angle meeting at an edge (a sharp
        corner: ``Box + Box``, a shelled box), a round on one side of a corner with no concentric round a
        thickness across (``inside_only``, ``outside_only``), and skins no bend joins to the unfolded side
        (``unjoined``). Their flanges are not in the flat pattern."""
        if self.thickness is None or not self.skins:
            return
        t = float(self.thickness)
        kept = set(self.side) | {b for a in self.side for b in self.partners.get(a, ())}
        dropped = self.skins - kept
        sharp = []
        for edge in self.edges:
            a, b = edge.faces
            if edge.smooth or a not in self.skins or b not in self.skins or b in self.partners.get(a, ()):
                continue
            na, nb = np.array(self.surfaces[a - 1].normal), np.array(self.surfaces[b - 1].normal)
            if abs(float(na @ nb)) >= _PARALLEL:
                continue
            sharp.append((edge, math.degrees(math.acos(max(-1.0, min(1.0, float(na @ nb)))))))
        corners = _Sets()
        for i, (first, _) in enumerate(sharp):
            corners.add(i)
            for j in range(i):
                apart = np.linalg.norm(np.array(first.midpoint) - np.array(sharp[j][0].midpoint))
                if apart <= 2.5 * t and abs(sharp[i][1] - sharp[j][1]) < 1.0:
                    corners.join(i, j)
        reached: set[int] = set()
        for group in corners.groups():
            edges = [sharp[i][0] for i in group]
            faces = sorted({f for edge in edges for f in edge.faces})
            reached.update(faces)
            where = next((f for f in faces if f in dropped), faces[0])
            self.sharp.append({"kind": "sharp", "angle_deg": _r(sharp[group[0]][1]), "inside_radius_mm": 0.0,
                               "outside_radius_mm": 0.0, "thickness_mm": _r(t), "edge_count": len(edges),
                               "location": self.ref(where), "faces": [self.ref(f) for f in faces],
                               "xyz": _xyz(edges[0].midpoint)})
        for a in self.hits:
            surface = self.surfaces[a - 1]
            if surface.kind != "cylinder" or a in self.bend_faces or a in self.edge_set or a in self.off_edges \
                    or a in self.breaks:
                continue
            axis = np.array(surface.axis)
            normals = [np.array(self.surfaces[b - 1].normal) for b in self.neighbors[a]
                       if b in self.skins and abs(float(np.dot(self.surfaces[b - 1].normal, axis))) < 0.01]
            if not any(abs(float(p @ q)) < _PARALLEL for i, p in enumerate(normals) for q in normals[i + 1:]):
                continue
            radius = float(surface.radius)
            concave = bool(surface.concave)
            if not concave and radius <= t + self.tolerance:
                continue  # a round no bend's outside could be (a broken edge): not_sheet judges it
            faces = sorted(b for b in self.neighbors[a] if b in self.skins)
            reached.update(faces)
            self.explained.add(a)
            centre = self.faces[a - 1].center()
            self.sharp.append({"kind": "inside_only" if concave else "outside_only",
                               "angle_deg": None, "inside_radius_mm": _r(radius) if concave else None,
                               "outside_radius_mm": None if concave else _r(radius), "thickness_mm": _r(t),
                               "edge_count": 0, "location": self.ref(a),
                               "faces": [self.ref(f) for f in [a, *faces]], "xyz": _xyz((centre.X, centre.Y, centre.Z))})
        # a flange joined through a formed face: sheet.formed_surface says why it is not in the flat
        formed = {b for f in self.formed for b in self.neighbors[f]}
        formed |= {c for b in formed for c in self.partners.get(b, ())}
        unjoined = sorted(dropped - reached - formed)
        if unjoined:
            largest = self.largest(unjoined)
            centre = self.faces[largest - 1].center()
            self.sharp.append({"kind": "unjoined", "angle_deg": None, "inside_radius_mm": None,
                               "outside_radius_mm": None, "thickness_mm": _r(t), "edge_count": 0,
                               "location": self.ref(largest), "faces": [self.ref(f) for f in unjoined],
                               "xyz": _xyz((centre.X, centre.Y, centre.Z))})

    def sheet_volume(self) -> float:
        """The volume of the sheet the part is cut from, as cut and bent: the part's, and what its countersinks
        and edge breaks took from it afterwards (the blank has that material, the flat pattern its area)."""
        if self._sheet_volume is None:
            cut = 0.0
            for a, c in self.bend_breaks.items():
                if a in self.bend_rounds:
                    # rounded whole, from one cylinder to the other: what it cut runs out to the outline's plane
                    # square to the axis, where the round is widest (the prisms up to it, as up to a skin)
                    surface = self.surfaces[a - 1]
                    axis, centre = np.array(surface.axis, dtype=float), np.array(surface.origin, dtype=float)
                    side = 1.0 if float(((self._boundary([a], per_edge=3) - centre) @ axis).mean()) > 0.0 else -1.0
                    cut += sum(_cut_below(face, [(centre + side * float(surface.minor_radius) * axis, side * axis)])
                               for face in self._laid(a))
                    continue
                cylinder = self.surfaces[c - 1]
                cut += sum(_cut_about(face, np.array(cylinder.origin), np.array(cylinder.axis),
                                      float(cylinder.radius)) for face in self._laid(a))
            for a in [*self.countersinks, *(b for b in self.breaks if b not in self.bend_breaks)]:
                near = self._cone_neighbors(a) if a in self.countersinks else self.neighbors[a]
                skins = self.break_skins.get(a) or {b for b in near & self.skins if abs(float(
                    np.dot(self.surfaces[b - 1].normal, self.surfaces[a - 1].axis))) > _PARALLEL}
                planes: list[int] = []  # a skin in several faces (split through the hole or the round) is one
                for s in sorted(skins):
                    if not any(self._coplanar(s, p) for p in planes):
                        planes.append(s)
                cut += sum(_cut_below(face, [(np.array(self.surfaces[s - 1].origin),
                                              np.array(self.surfaces[s - 1].normal)) for s in planes])
                           for face in self._laid(a))
            self._sheet_volume = float(self.part.shape.volume) + cut
        return self._sheet_volume

    def flat_fraction(self) -> float | None:
        """The flat pattern's area, at K = 0.5 (each placed bend's strip widened to its mid-thickness arc), over
        the sheet's volume (``sheet_volume``) over its thickness: 1 where the flat holds all of the part's
        material."""
        if self.flat is None or not self.thickness:
            return None
        t = float(self.thickness)
        neutral = float(self.flat.area) + sum(bend.span * (0.5 - bend.k) * t * (bend.w1 - bend.w0)
                                               for bend in self.bends if bend.frame is not None)
        volume = self.sheet_volume()
        return neutral / (volume / t) if volume > 0 else None

    def _coplanar(self, a: int, b: int) -> bool:
        sa, sb = self.surfaces[a - 1], self.surfaces[b - 1]
        if float(np.dot(sa.normal, sb.normal)) < _PARALLEL:
            return False
        return abs(float(np.dot(np.array(sb.origin) - np.array(sa.origin), sa.normal))) < 1e-6 * max(1.0, self.thickness or 1)

    def _same_cylinder(self, a: int, b: int) -> bool:
        sa, sb = self.surfaces[a - 1], self.surfaces[b - 1]
        return self._coaxial(sa, sb) and abs(sa.radius - sb.radius) < 1e-6 * max(1.0, sa.radius)

    def _boundary(self, faces: list[Any], per_edge: int = 9) -> np.ndarray:
        """Points along the edges of ``faces`` (each the part's face of that number, or a face itself)."""
        points = []
        for a in faces:
            for edge in (self.faces[a - 1] if isinstance(a, int) else a).edges():
                for u in np.linspace(0.0, 1.0, per_edge):
                    p = edge.position_at(float(u))
                    points.append((p.X, p.Y, p.Z))
        return np.array(points)

    def _bend(self, number: int, members: list[int], flange_of: dict[int, int]) -> _Bend | None:
        surface = self.surfaces[members[0] - 1]
        axis = np.array(surface.axis, dtype=float)
        axis /= np.linalg.norm(axis)
        origin = np.array(surface.origin, dtype=float)
        e1 = _perpendicular(axis)
        e2 = np.cross(axis, e1)
        others = sorted({b for a in members for b in self.partners.get(a, ()) if b in self.bend_faces})
        if not others:
            return None
        other = self.surfaces[others[0] - 1]
        radii = {bool(surface.concave): surface.radius, bool(other.concave): other.radius}
        if True not in radii or False not in radii:
            return None
        inner = members if surface.concave else others
        outer = others if surface.concave else members
        points = self._boundary(members)
        rel = points - origin
        phis = np.sort(np.mod(np.arctan2(rel @ e2, rel @ e1), 2 * math.pi))
        gaps = np.diff(np.concatenate([phis, phis[:1] + 2 * math.pi]))
        widest = int(np.argmax(gaps))
        span = 2 * math.pi - float(gaps[widest])
        phi0 = float(phis[(widest + 1) % len(phis)])
        # to the cut: a bend's end's breaks are its length too, as a flange's are its outline
        # (one in several faces as the one face it is: its widest point is on no edge of a piece of it)
        ends = [face for b, c in self.bend_breaks.items() if c in members or c in others for face in self._laid(b)]
        ws = np.concatenate([rel, self._boundary(ends) - origin]) @ axis if ends else rel @ axis
        bend = _Bend(number, sorted(members), others, sorted(inner), sorted(outer), axis, origin, e1, e2,
                     float(surface.radius), float(radii[True]), float(radii[False]), phi0, span,
                     float(ws.min()), float(ws.max()))
        for edge in self.edges:
            a, b = edge.faces
            if not edge.smooth:
                continue
            for cylinder, flat in ((a, b), (b, a)):
                if cylinder in members and flat in flange_of:
                    phi = float(bend.phi(np.array(edge.midpoint)[None])[0])
                    d0 = abs((phi - phi0 + math.pi) % (2 * math.pi) - math.pi)
                    d1 = abs((phi - phi0 - span + math.pi) % (2 * math.pi) - math.pi)
                    bend.flanges.setdefault(flange_of[flat], 0 if d0 <= d1 else 1)
        attached = list(bend.flanges)
        if len(attached) == 2:
            na, nb = (self.flanges[attached[0]].normal, self.flanges[attached[1]].normal)
            bend.normals_angle = math.degrees(math.acos(max(-1.0, min(1.0, float(na @ nb)))))
        t = float(self.thickness)
        given = self.options.get("k_factor")
        if given is not None:
            bend.k, bend.k_source = float(given), "given (--k-factor)"
        else:
            bend.k, bend.k_source = rules_side.k_factor(self.options.get("material"), bend.inside_radius, t)
        bend.allowance = span * (bend.inside_radius + bend.k * t)
        return bend

    # -- the unfold ---------------------------------------------------------------------------------------

    def unfold(self) -> None:
        import build123d as bd
        from nanocct.BRepBuilderAPI import BRepBuilderAPI_Transform

        if not self.flanges:
            self.unfold_note = "no flat flange to unfold from"
            return
        base = self.flanges[0]
        normal = base.normal / np.linalg.norm(base.normal)
        x_axis = self._longest_direction(base) - normal * float(self._longest_direction(base) @ normal)
        x_axis /= np.linalg.norm(x_axis)
        y_axis = np.cross(normal, x_axis)
        rotation = np.vstack([x_axis, y_axis, normal])
        base.to_flat = _matrix(rotation, -rotation @ base.origin)
        by_flange: dict[int, list[_Bend]] = {}
        for bend in self.bends:
            for flange in bend.flanges:
                by_flange.setdefault(flange, []).append(bend)
        queue = [base.number]
        cycles = 0
        while queue:
            current = self.flanges[queue.pop(0)]
            for bend in by_flange.get(current.number, []):
                if bend.placed:
                    continue
                child_number = next((f for f in bend.flanges if f != current.number), None)
                if child_number is not None and self.flanges[child_number].to_flat is not None:
                    twin = self._twin(bend, current, self.flanges[child_number])
                    if twin is not None:
                        # a bend line a cut interrupts: one more stretch of the bend that placed the child, laid
                        # out along the same line in the flat, with its own strip
                        self._place(bend, current, None)
                        bend.child = child_number
                        continue
                    cycles += 1
                    bend.placed = True
                    continue
                self._place(bend, current, self.flanges[child_number] if child_number is not None else None)
                if child_number is not None:
                    queue.append(child_number)
        unreached = [f.number for f in self.flanges if f.to_flat is None and f.joint is None]
        # what is not in the flat: each flange no bend reached (its largest face), each bend not laid out
        self.missing = [self.ref(self.largest(f.faces)) for f in self.flanges
                        if f.to_flat is None and f.joint is None] + \
            [self.ref(b.inner[0]) for b in self.bends if b.frame is None]
        notes = []
        if cycles:
            notes.append(f"{cycles} bend(s) close a loop of flanges: the part does not unfold in one piece "
                         "without a cut (a seam)")
        if unreached:
            notes.append(f"{len(unreached)} flange(s) are joined to the rest by no bend")
        self.unfold_note = "; ".join(notes)
        pieces, broken = [], []
        for flange in self.flanges:
            if flange.to_flat is None:
                continue
            trsf = _trsf(flange.to_flat)
            for a in flange.faces:
                moved = _own_tolerances(bd.Face(BRepBuilderAPI_Transform(self.faces[a - 1].wrapped, trsf, True).Shape()))
                pieces.append(moved)
                self._flange_regions(a, flange)
            # a chamfered or rounded edge: the skin stops short of the cut, so the flat is the cut outline, the
            # skin and each break laid into its plane
            sides = set(flange.faces) | {b for a in flange.faces for b in self.partners.get(a, ())}
            # and a countersink sunk into this side (its skin's hole is the countersink's rim, the cut the hole
            # below it) or beside a break (the round end of a chamfered slot, read back from the flat)
            sunk = {c: self._cone_neighbors(c) & sides for c in self.countersinks
                    if self._cone_neighbors(c) & (set(flange.faces) | set(self.breaks))}
            for b, skins in [*self.break_skins.items(), *sunk.items()]:
                if skins & sides:
                    for whole in self._laid(b):
                        for face in self._halves(b, whole):
                            projected = self._projected(b, flange, face)
                            if projected is not None:
                                broken.append(projected)
        for bend in self.bends:
            if bend.to_flat is not None:
                pieces.extend(self._strip(bend))
                # its ends' breaks: the cylinder stops short of the cut as a skin does, so each is unrolled too
                faces = {*bend.side_faces, *bend.other_faces}
                broken.extend(piece for b, c in self.bend_breaks.items() if c in faces for whole in self._laid(b)
                              for half in self._bend_halves(b, whole)
                              for piece in [self._unrolled(b, bend, half)] if piece is not None)
        if not pieces:
            return
        overlap = _overlap(pieces)
        self.overlap = overlap if overlap > 1e-6 * sum(piece.area for piece in pieces) + 1e-6 else 0.0
        fused = _merged_flat(pieces[0].fuse(*pieces[1:], tol=1e-6)) if len(pieces) > 1 else pieces[0]
        if broken:  # the breaks of both skins lie over each other: the overlap is the flanges' and strips' alone
            # face up, as the flanges and the strips are: the far skin's breaks project face down, and a face
            # lying face down is fused beside its neighbours and never joined to them
            broken = [face if face.normal_at().Z > 0.0 else -face for piece in broken for face in piece.faces()]
            try:
                fused = bd.Compound(children=[_unslivered(face) for face in
                                              _merged_flat(fused.fuse(*broken, tol=2.5 * plane.CHORD_MM)).faces()])
            except Exception:  # noqa: BLE001 - the skins' outline stands where the breaks do not fuse
                pass
        faces = fused.faces()
        self.flat = faces[0] if len(faces) == 1 else bd.Compound(children=list(faces))
        redrawn = _redrawn(pieces) if broken or len(pieces) > 1 else None
        for face in faces:
            outer, _, _ = _wire_loop(face.outer_wire().wrapped, face.wrapped, redrawn=redrawn)
            outer.label = "outer"
            self.flat_loops.append(outer)
            for wire in face.inner_wires():
                loop, _, _ = _wire_loop(wire.wrapped, face.wrapped, redrawn=redrawn)
                loop.label = "hole"
                loop.circle = loop.circle or _round(loop)
                self.flat_loops.append(loop)
        self._holes_from_flat()

    def _holes_from_flat(self) -> None:
        """The flat pattern's holes that no face's inner wire gave: a hole crossing a bend's tangent line is
        part of the flange's and the bend's outer wires, and a hole only once they are fused. Its centre is
        its ``plane.fewer``'s, and of the faces as near that its own comes first: not one another hole is named
        by, then not a skin or a bend, which holes share (a finding is a ``location``'s)."""
        named = {self.ref(hole.location_faces[0]) for hole in self.holes}
        shared = self.skins | self.bend_faces
        recorded = [hole.loop.centroid() for hole in self.holes if len(hole.loop.points)]
        for loop in self.flat_loops:
            if loop.label != "hole" or len(loop.points) < 3:
                continue
            if recorded and plane.inside(np.array(recorded), [loop]).any():
                continue
            centre = plane.fewer(loop).centroid()
            ref, xyz = self.locate(centre, plane.TIE_MM, last=lambda a: (self.ref(a) in named, a in shared))
            named.add(ref)
            in_bend = any(_in_zone(bend, point) for bend in self.bends for point in plane.either(loop).points)
            self.holes.append(_HoleLoop(loop, [], np.array(xyz), in_bend, self._sunk_at(np.array(xyz), loop), ref))

    def _sunk_at(self, xyz: np.ndarray, loop: plane.Loop) -> float | None:
        """The countersink of a hole the flat gave (a skin in several faces, split through the hole, holds no
        wire of it): the one whose axis runs through it, its hole this one's size."""
        if loop.circle is None:
            return None
        for cone in sorted(set(self.countersinks) - self._cones_read):
            surface = self.surfaces[cone - 1]
            axis, offset = np.array(surface.axis), xyz - np.array(surface.origin)
            if float(np.linalg.norm(offset - axis * float(offset @ axis))) > 1e-3 * max(1.0, loop.circle[2]):
                continue
            wall = self.wall_of.get(cone)
            small = self._through_circle(cone) if wall is None else None
            radius = float(self.surfaces[wall - 1].radius) if wall is not None else small[2][2] if small else None
            if radius is not None and abs(radius - loop.circle[2]) <= 2.0 * plane.CHORD_MM:
                self._cones_read |= self._cone_faces(cone)
                return self.countersinks[cone]
        return None

    def _twin(self, bend: _Bend, parent: _Flange, child: _Flange) -> _Bend | None:
        """The bend that placed ``child`` from ``parent`` when ``bend`` is another stretch of its line: about the
        same axis, of the same radius and angle, turning ``parent`` into ``child`` the same way."""
        twin = next((other for other in self.bends if other.number == child.via), None)
        if twin is None or twin.parent != parent.number or twin.frame is None:
            return None
        if abs(float(twin.axis @ bend.axis)) < _PARALLEL:
            return None
        offset = bend.origin - twin.origin
        tolerance = 1e-4 * max(1.0, twin.radius_side)
        if float(np.linalg.norm(offset - twin.axis * float(offset @ twin.axis))) > tolerance:
            return None
        if abs(bend.radius_side - twin.radius_side) > tolerance or abs(bend.span - twin.span) > 1e-4:
            return None
        if bend.flanges.get(parent.number) is None or bend.flanges.get(child.number) is None:
            return None
        return twin

    def _longest_direction(self, flange: _Flange) -> np.ndarray:
        lines = [edge for a in flange.faces for edge in self.faces[a - 1].edges() if edge.geom_type.name == "LINE"]
        if not lines:
            return _perpendicular(flange.normal)
        longest = lines[_greatest_first([edge.length for edge in lines])[0]]
        p0, p1 = longest.position_at(0), longest.position_at(1)
        direction = np.array([p1.X - p0.X, p1.Y - p0.Y, p1.Z - p0.Z])
        return direction / np.linalg.norm(direction)

    def _place(self, bend: _Bend, parent: _Flange, child: _Flange | None) -> None:
        end_parent = bend.flanges[parent.number]
        bend.parent = parent.number
        bend.sigma = 1.0 if end_parent == 0 else -1.0
        bend.to_flat = parent.to_flat
        bend.placed = True
        u = bend.sigma * bend.circumferential(end_parent)
        p0 = bend.tangent_point(end_parent)
        origin = _apply(parent.to_flat, p0[None])[0]
        x = parent.to_flat[:3, :3] @ u
        y = parent.to_flat[:3, :3] @ bend.axis
        bend.frame = (origin[:2], x[:2], y[:2])
        if child is None:
            return
        bend.child = child.number
        end_child = bend.flanges[child.number]
        v = bend.sigma * bend.circumferential(end_child)
        q0 = bend.tangent_point(end_child)
        rotation = np.outer(u, v) + np.outer(bend.axis, bend.axis) + np.outer(parent.normal, child.normal)
        translation = p0 + bend.allowance * u - rotation @ q0
        child.to_flat = parent.to_flat @ _matrix(rotation, translation)
        child.via = bend.number

    def _unroll(self, bend: _Bend) -> Callable[[np.ndarray], np.ndarray]:
        """Points of the bend's side cylinder into the flat (x, y, z=0)."""
        end_parent = 0 if bend.sigma > 0 else 1
        u = bend.sigma * bend.circumferential(end_parent)
        phi_parent = bend.phi0 + (bend.span if end_parent else 0.0)

        def mapped(points: np.ndarray) -> np.ndarray:
            s = np.mod(bend.sigma * (bend.phi(points) - phi_parent), 2 * math.pi)
            s = np.where(s > bend.span + (2 * math.pi - bend.span) / 2, s - 2 * math.pi, s)
            fraction = s / bend.span if bend.span > 1e-12 else np.zeros_like(s)
            w = bend.w(points)
            at = bend.tangent_point(end_parent)[None] + w[:, None] * bend.axis[None] + \
                (fraction * bend.allowance)[:, None] * u[None]
            return _apply(bend.to_flat, at)

        return mapped

    def _from_flat_bend(self, bend: _Bend) -> Callable[[np.ndarray], np.ndarray]:
        origin, x, y = bend.frame

        def back(points: np.ndarray) -> np.ndarray:
            rel = np.asarray(points, dtype=float).reshape(-1, 2) - origin
            xs, ws = rel @ x, rel @ y
            phi_parent = bend.phi0 + (bend.span if bend.sigma < 0 else 0.0)
            fraction = np.clip(xs / bend.allowance if bend.allowance > 1e-12 else 0.0, 0.0, 1.0)
            phi = phi_parent + bend.sigma * fraction * bend.span
            radial = np.cos(phi)[:, None] * bend.e1[None] + np.sin(phi)[:, None] * bend.e2[None]
            return bend.origin[None] + bend.radius_side * radial + ws[:, None] * bend.axis[None]

        return back

    def _strip(self, bend: _Bend) -> list[Any]:
        import build123d as bd

        mapping = self._unroll(bend)
        pieces = []
        for a in bend.side_faces:
            face = self.faces[a - 1]
            outer, points3, _ = _wire_loop(face.outer_wire().wrapped, face.wrapped, mapping)
            polygon = _simplify(np.column_stack([outer.points, np.zeros(len(outer.points))])[:, :2])
            if len(polygon) < 3:
                continue
            shape = bd.make_face(bd.Polyline(*[(float(x), float(y), 0.0) for x, y in polygon], close=True))
            for wire in face.inner_wires():
                loop, inner3, _ = _wire_loop(wire.wrapped, face.wrapped, mapping)
                ring = _simplify(loop.points)
                if len(ring) >= 3:
                    hole = bd.make_face(bd.Polyline(*[(float(x), float(y), 0.0) for x, y in ring], close=True))
                    shape = shape.cut(hole).faces()[0]
                    self._hole(wire, face, loop, inner3, in_bend=True)
            pieces.append(shape)
            # a cut that ends in it is behind its breaks, as a flange's cut edges are
            cuts = {cut for cut, beside in self.bend_cuts.items() if beside & self.neighbors[a]}
            self.regions.append(_Region(plane.Loop(polygon, np.ones(len(polygon), bool)), self._from_flat_bend(bend),
                                        sorted(self.neighbors[a] | {a} | cuts)))
        return pieces

    def _bend_halves(self, ordinal: int, face: Any = None) -> list[Any]:
        """A bend's end's break (or ``face``, the one face it is with others), as it is unrolled: a full round in
        its two halves, split where it is widest, at the cylinder midway through the sheet (whole, its outline
        unrolls onto itself); any other whole."""
        import build123d as bd

        face, surface = self.faces[ordinal - 1] if face is None else face, self.surfaces[ordinal - 1]
        if ordinal not in self.bend_rounds:
            return [face]
        t = float(self.thickness)
        axis, origin = np.array(surface.axis, dtype=float), np.array(surface.origin, dtype=float)
        reach = 4.0 * (float(surface.radius) + t)
        try:
            middle = bd.Solid.make_cylinder(float(surface.radius), 2 * reach,
                                            bd.Plane(tuple(origin - reach * axis), z_dir=tuple(axis)))
            wall = middle.faces().filter_by(bd.GeomType.CYLINDER)[0]
            halves = [half for half in face.split(wall, keep=bd.Keep.ALL) if isinstance(half, bd.Face)]
        except Exception:  # noqa: BLE001 - a round that does not split is unrolled whole
            return [face]
        return halves if len(halves) == 2 else [face]

    def _cut_line(self, cut: int, bend: _Bend) -> tuple[float, float, float, float]:
        """A cut that ends in ``bend``, in its strip: how far along the allowance the cut's plane crosses the
        cylinder unfolded, the way out of the sheet there (1 or -1 along it), and from where to where along the
        axis the cut runs: between the cut edges it meets."""
        normal = np.array(self.surfaces[cut - 1].normal, dtype=float)
        across = np.cross(normal, bend.axis)
        middle = self._middle(cut) - bend.origin
        offset = float(middle @ normal)
        reach = math.sqrt(max(0.0, bend.radius_side ** 2 - offset * offset))
        at = min((bend.origin + float(middle @ bend.axis) * bend.axis + offset * normal + sign * reach * across
                  for sign in (1.0, -1.0)), key=lambda point: float(np.linalg.norm(point - bend.origin - middle)))
        origin, x, _ = bend.frame
        line, off = (self._unroll(bend)(np.array([at, at + 1e-3 * normal]))[:, :2] - origin) @ x
        others = self.edge_set - {cut}
        ends = [tuple(vertex) for edge in self.faces[cut - 1].edges()
                if others & set(self.edge_faces.get(self.part.edge_ordinal(edge), ())) for vertex in edge.vertices()]
        ws = bend.w(np.array(ends)) if ends else np.zeros(0)
        if not len(ws) or float(np.ptp(ws)) <= self.tolerance:
            ws = bend.w(self._boundary([cut]))
        return float(line), math.copysign(1.0, off - line), float(ws.min()), float(ws.max())

    def _stopped(self, ordinal: int, points: np.ndarray, bend: _Bend, cuts: list[int]) -> np.ndarray:
        """A break beside a cut that ends in its bend, as it is laid: the rectangle it spans along the axis and
        along the allowance, beside the cut up to the cut's line, past it up to the cut's end; a side nearer the
        line or an end than the breaks are fused at is on it, as is one nearer an end than the break is deep (the
        mitre where it meets the next). Unrolled about the axis as it is, a face of a cut that is not radial runs
        past that line or stops short of it (as the side unfolded is the bend's inside or its outside), and the
        curves where two breaks meet there are chords shorter than that tolerance."""
        origin, x, y = bend.frame
        near = 2.5 * plane.CHORD_MM
        mitre = max(near, self.breaks.get(ordinal, 0.0))
        laid = np.column_stack([(points - origin) @ x, (points - origin) @ y])
        low, high = laid.min(axis=0), laid.max(axis=0)
        for cut in cuts:
            line, out, start, end = self._cut_line(cut, bend)
            middle = (low[1] + high[1]) / 2.0
            low[0] = line if abs(low[0] - line) < near else low[0]
            high[0] = line if abs(high[0] - line) < near else high[0]
            if middle <= start:
                high[1] = min(high[1], start)
            elif middle >= end:
                low[1] = max(low[1], end)
            else:
                low[1] = start if low[1] < start + mitre else low[1]
                high[1] = end if high[1] > end - mitre else high[1]
                (high if out > 0.0 else low)[0] = line
        if (high - low).min() <= self.tolerance:
            return np.zeros((0, 2))  # all of it past the cut
        corners = np.array([low, (high[0], low[1]), high, (low[0], high[1])])
        return origin + corners[:, :1] * x + corners[:, 1:] * y

    def _unrolled(self, ordinal: int, bend: _Bend, face: Any = None) -> Any | None:
        """A bend's end's break (or ``face``, a part of it) unrolled with its bend (its outline about the axis,
        as the strip's; beside a cut that ends in the bend, up to it, ``_stopped``), or None."""
        import build123d as bd

        face = self.faces[ordinal - 1] if face is None else face
        outer, _, _ = _wire_loop(face.outer_wire().wrapped, face.wrapped, self._unroll(bend))
        cuts = [cut for cut, beside in self.bend_cuts.items() if ordinal in beside]
        polygon = _simplify(self._stopped(ordinal, outer.points, bend, cuts) if cuts else outer.points)
        if len(polygon) < 3:
            return None
        return bd.make_face(bd.Polyline(*[(float(x), float(y), 0.0) for x, y in polygon], close=True))

    def _laid(self, ordinal: int) -> list[Any]:
        """A break's or a countersink's face as it is measured and laid into the flat: itself, or, where it is one
        face in several (a round or a countersink cut in two by a layer, joined and never merged), the face they
        are once merged at the first of them and nothing at the others. Laid face by face, a piece that projects
        narrower than the tolerance the flat is fused at is lost there, and a hole's rim with it (a countersink's
        layer 0.008 mm across closed its hole). A countersink's faces split through its axis stay as they are
        (``_halves`` lays each)."""
        if self._joined is None:
            import build123d as bd
            from nanocct.BRep import BRep_Builder
            # OCCT #1541 workaround; back to nanocct.ShapeUpgrade once OCCT is fixed
            from nanocct.AddOns.ShapeClean import ShapeUpgrade_UnifySameDomain
            from nanocct.TopoDS import TopoDS_Compound

            def merged(members: list[int]) -> Any | None:
                """The one face the kernel makes of the part's faces ``members``, or None."""
                try:
                    compound, builder = TopoDS_Compound(), BRep_Builder()
                    builder.MakeCompound(compound)
                    for b in members:
                        builder.Add(compound, self.faces[b - 1].wrapped)
                    unify = ShapeUpgrade_UnifySameDomain(compound, True, True, True)
                    unify.Build()
                    faces = bd.Compound(unify.Shape()).faces()
                    if len(faces) == 1:
                        return faces[0]
                    torus = self.surfaces[members[0] - 1].kind == "torus"
                    return _band([self.faces[b - 1] for b in members]) if torus else None
                except Exception:  # noqa: BLE001 - faces that do not merge are laid as they are
                    return None

            # a countersink's faces meet across the thickness at a curve (a layer's cut), its halves at a line
            curved = {frozenset(join.faces) for join in self.edges
                      if self.part.edges()[join.ordinal - 1].geom_type.name != "LINE"}
            groups = [(self._break_faces(a), lambda b, members: True) for a in sorted(self.breaks)]
            groups += [(sorted(self._cone_faces(c)), lambda b, members: any(
                frozenset((b, m)) in curved for m in members)) for c in sorted(self.countersinks)]
            self._joined = {}
            tried: set[tuple[int, ...]] = set()
            for group, joins in groups:
                if len(group) < 2 or tuple(group) in tried:
                    continue
                tried.add(tuple(group))
                # grown a face at a time, from the part's own faces (they share their edges; a merged face
                # shares none): the kernel merges what it would have made one face, and no more (a round about
                # a hole that was two faces whole stays two)
                left = list(group)
                while left:
                    members, whole = [left.pop(0)], None
                    grown = True
                    while grown:
                        grown = False
                        for b in [b for b in left if any(self.smooth[b] & set(members)) and joins(b, members)]:
                            more = merged([*members, b])
                            if more is not None:
                                members.append(b)
                                left.remove(b)
                                whole, grown = more, True
                    if whole is not None:
                        self._joined.update({b: [] for b in members})
                        self._joined[members[0]] = [whole]
                        self._merged_from.update({b: members for b in members})
        return self._joined.get(ordinal, [self.faces[ordinal - 1]])

    def _pieces(self, ordinal: int) -> list[int]:
        """The part's faces that are one with face ``ordinal`` as it is laid (``_laid``), the first of them first."""
        self._laid(ordinal)
        return self._merged_from.get(ordinal, [ordinal])

    def _halves(self, ordinal: int, face: Any = None) -> list[Any]:
        """A break's face (or ``face``, the one face it is with others), as it is laid into the flat: a full round
        in its two halves, split where it is widest, at the sheet's mid-plane (each half's outline projects onto
        the plane as its shadow; the whole round's folds back on itself to a line); any other break whole."""
        import build123d as bd

        face = self.faces[ordinal - 1] if face is None else face
        skins = self.break_skins.get(ordinal, set())
        if len(skins) < 2 or self.surfaces[ordinal - 1].kind not in ("cylinder", "torus", "sphere", "revolution"):
            return [face]
        skin = self.surfaces[min(skins) - 1]
        normal = np.array(skin.normal, dtype=float)
        middle = np.array(skin.origin, dtype=float) - 0.5 * float(self.thickness) * normal
        try:
            halves = [half for half in face.split(bd.Plane(tuple(middle), z_dir=tuple(normal)),
                                                  keep=bd.Keep.ALL) if isinstance(half, bd.Face)]
        except Exception:  # noqa: BLE001 - a round that does not split is laid in whole
            return [face]
        return halves if len(halves) == 2 else [face]

    def _projected(self, ordinal: int, flange: _Flange, face: Any = None) -> Any | None:
        """A break's face (or ``face``, a part of it) laid into its flange's plane (its outline projected onto
        it), or None."""
        import build123d as bd

        face = self.faces[ordinal - 1] if face is None else face
        mapping = lambda points: _apply(flange.to_flat, points)  # noqa: E731

        def polygon_face(points: np.ndarray) -> Any | None:
            polygon = _simplify(np.asarray(points)[:, :2])
            if len(polygon) < 3:
                return None
            x, y = polygon[:, 0], polygon[:, 1]
            if abs(float(x @ np.roll(y, -1) - y @ np.roll(x, -1))) / 2.0 < 1e-9:
                return None  # a face square to the plane: a line in it
            return bd.make_face(bd.Polyline(*[(float(u), float(v), 0.0) for u, v in polygon], close=True))

        normal = flange.normal / np.linalg.norm(flange.normal)

        def flat(point: np.ndarray) -> tuple[float, float, float]:
            x, y = mapping(np.asarray(point)[None])[0][:2]
            return (float(x), float(y), 0.0)

        def exact(pieces: list[tuple[np.ndarray, Any]]) -> Any | None:
            """The projected outline as exact edges: an arc about the plate's normal stays an arc, a line or an
            arc square to the plate (a round's end) is the chord it projects to, any other curve its chords
            (``_chorded``)."""
            drawn: list[tuple[str, Any]] = []  # a whole circle, an arc's three points, a path's points
            for points, circle in pieces:
                ends = flat(points[0]), flat(points[-1])
                if circle is not None and abs(float(circle[1] @ normal)) > _PARALLEL:
                    if math.dist(*ends) < 1e-9:
                        drawn.append(("circle", circle))
                    else:
                        drawn.append(("arc", [ends[0], flat(points[len(points) // 2]), ends[1]]))
                elif circle is None and len(points) > 2:
                    drawn.append(("path", _chorded([flat(p) for p in points])))
                elif math.dist(*ends) > 1e-9:
                    drawn.append(("path", list(ends)))
            # each piece starts where the last one ends: the kernel joins two edges at a vertex within its
            # tolerance, and an edge may end a hair off it (an edge a layer cut, the mitre where a round along an
            # ellipse meets one along a line). The wire drawn here joins edges within 1e-7 mm alone: left open,
            # the outline fell back to its sampled points, whose chords along a mitre are shorter than the
            # tolerance the breaks are fused with, and the fuse lost material there
            runs = [points for how, points in drawn if how != "circle"]
            for last, following in zip(runs, runs[1:] + runs[:1]):
                if last is not following and 0.0 < math.dist(last[-1], following[0]) < 1e-6:
                    following[0] = last[-1]
            made: list[Any] = []  # an edge, or a straight piece's two ends

            def straight(a: tuple[float, float, float], b: tuple[float, float, float]) -> None:
                # two pieces on in one line are one (a mitre between two rounds, in the faces a layer cut it in)
                if made and isinstance(made[-1], tuple) and _in_line(made[-1][0], a, b):
                    made[-1] = (made[-1][0], b)
                else:
                    made.append((a, b))

            for how, points in drawn:
                if how == "circle":
                    made.append(bd.Edge.make_circle(points[2], bd.Plane(flat(points[0]))))
                elif how == "arc":
                    made.append(bd.ThreePointArc(*points))
                else:
                    for a, b in zip(points, points[1:]):
                        if math.dist(a, b) > 1e-9:
                            straight(a, b)
            if len(made) > 2 and isinstance(made[0], tuple) and isinstance(made[-1], tuple) \
                    and _in_line(made[-1][0], *made[0]):
                made[0] = (made.pop()[0], made[0][1])
            if not made:
                return None
            built = bd.Face(bd.Wire([bd.Line(*piece) if isinstance(piece, tuple) else piece for piece in made]))
            return built if built.area > 1e-9 else None

        try:
            from nanocct.BRepTools import BRepTools_WireExplorer
            from nanocct.TopAbs import TopAbs_REVERSED

            edges = face.outer_wire().edges()
            seams = [edge for edge in edges if sum(edge.wrapped.IsSame(other.wrapped) for other in edges) > 1]
            if not seams:
                pieces = []
                explorer = BRepTools_WireExplorer(face.outer_wire().wrapped, face.wrapped)
                while explorer.More():
                    points, _, circle = _edge_points(explorer.Current(), explorer.Orientation() == TopAbs_REVERSED)
                    pieces.append((points, circle))
                    explorer.Next()
                try:
                    return exact(pieces)
                except Exception:  # noqa: BLE001 - edges that do not close exactly: the sampled outline
                    outer, _, _ = _wire_loop(face.outer_wire().wrapped, face.wrapped, mapping)
                    return polygon_face(outer.points)
            # a whole turn about an axis (a cone, a torus round a hole or a disc): its closed edges, the largest
            # less the rest; and where the outline cuts it (a countersink whose rim runs off the plate: a whole
            # turn at its hole, none at its rim), the edges between two passes of the seam, one outline
            rings, runs = [], [[]]
            explorer = BRepTools_WireExplorer(face.outer_wire().wrapped, face.wrapped)
            while explorer.More():
                edge = explorer.Current()
                if any(edge.IsSame(seam.wrapped) for seam in seams):
                    runs.append([])
                else:
                    points, _, circle = _edge_points(edge, explorer.Orientation() == TopAbs_REVERSED)
                    if float(np.linalg.norm(points[0] - points[-1])) < 1e-9:
                        rings.append(exact([(points, circle)]) if circle is not None else polygon_face(mapping(points)))
                    else:
                        runs[-1].append((points, circle))
                explorer.Next()
            for run in ([[*runs[-1], *runs[0]], *runs[1:-1]] if len(runs) > 1 else runs):
                if not run:
                    continue
                if float(np.linalg.norm(run[0][0][0] - run[-1][0][-1])) > 1e-6:
                    return None  # no outline of its own: the skin's stands there
                try:
                    rings.append(exact(run))
                except Exception:  # noqa: BLE001 - edges that do not close exactly: their sampled outline
                    rings.append(polygon_face(mapping(np.vstack([points for points, _ in run]))))
            rings = sorted((ring for ring in rings if ring is not None), key=lambda ring: -ring.area)
            if not rings:
                return None
            return rings[0].cut(*rings[1:]).faces()[0] if len(rings) > 1 else rings[0]
        except Exception:  # noqa: BLE001 - a break that does not project leaves the skin's outline there
            return None

    def _flange_regions(self, ordinal: int, flange: _Flange) -> None:
        face = self.faces[ordinal - 1]
        mapping = lambda points: _apply(flange.to_flat, points)  # noqa: E731
        outer, _, _ = _wire_loop(face.outer_wire().wrapped, face.wrapped, mapping)
        inverse = np.linalg.inv(flange.to_flat)
        near = self.neighbors[ordinal] | {ordinal}
        for _ in range(2):  # the cut edges behind its breaks, and the facets between them
            near = near | {c for b in near if b in self.breaks
                           for piece in self._pieces(b) for c in self.neighbors[piece]}
        self.regions.append(_Region(outer, lambda points: _apply(
            inverse, np.column_stack([np.asarray(points).reshape(-1, 2), np.zeros(len(np.asarray(points).reshape(-1, 2)))])),
            sorted(near)))
        # each countersink's hole once: its cone may be in several faces, its skin too (split through the hole)
        rims = self._cones_read
        for wire in face.inner_wires():
            touched = {f for edge in wire.edges() for f in self.edge_faces.get(self.part.edge_ordinal(edge), ())}
            if touched & set(self.breaks):
                continue  # a hole with a broken edge: read back from the flat, at its cut size
            sunk = sorted(touched & set(self.countersinks))
            if sunk and (touched - {ordinal} - set(sunk) or not all(
                    self._coaxial(self.surfaces[sunk[0] - 1], self.surfaces[c - 1], 1e-3) for c in sunk)):
                continue  # a cutout a countersink's rim runs into, two rims that overlap: read back from the flat
            rims |= {c for cone in sunk for c in self._cone_faces(cone)}
            loop, points3, _ = _wire_loop(wire.wrapped, face.wrapped, mapping)
            if len(loop.points) < 3:
                continue  # a point the skin is touched at (a full round's corner): one degenerate edge, no hole
            self._hole(wire, face, loop, points3)
        # a countersink whose rim is no whole circle of the skin's (it runs off the outline, into a cutout or
        # into another rim) is part of a wire that is no hole of its own: its hole is the cone's small end,
        # which the flat has once the cone is laid into it. Where the skin is in several faces, split through
        # the hole, its rim is whole all the same, in the cone's faces: the hole is that, as a wire's would be.
        skin = self.surfaces[ordinal - 1]
        for cone in sorted((self.neighbors[ordinal] & set(self.countersinks)) - rims):
            if cone in rims:
                continue  # another face of a cone already read
            rims |= self._cone_faces(cone)
            circles = self._whole_circles(cone)
            if not circles:
                continue
            here = [c for c in circles if abs(float((c[2][0] - np.array(skin.origin)) @ np.array(skin.normal)))
                    < 1e-6 * max(1.0, c[2][2])]
            edges, points3, (centre, _, radius) = here[-1] if here else circles[0]
            flat = mapping(points3[:-1])
            loop = plane.Loop(flat[:, :2], np.zeros(len(flat), dtype=bool), edges[:-1])
            at = mapping(centre[None])[0]
            loop.circle = (float(at[0]), float(at[1]), float(radius))
            if here:
                loop.through_diameter = 2.0 * float(circles[0][2][2])
            self.holes.append(_HoleLoop(loop, [self.wall_of.get(cone, cone)], centre, False, self.countersinks[cone]))

    def _hole(self, wire: Any, face: Any, loop: plane.Loop, points3: np.ndarray, in_bend: bool = False) -> None:
        skin = self.part.face_ordinal(face)
        walls = []
        for edge in wire.edges():
            ordinal = self.part.edge_ordinal(edge)
            pair = self.edge_faces.get(ordinal)
            if pair:
                walls.extend(f for f in pair if f != skin and f not in walls)
        countersink = None
        through = None
        for wall in list(walls):
            if wall in self.countersinks:
                countersink = self.countersinks[wall]
                through = self.wall_of.get(wall)
                if through is not None:
                    walls = [through] + [w for w in walls if w != through]
        if through is not None:
            loop.through_diameter = 2.0 * float(self.surfaces[through - 1].radius)
        elif countersink is not None:
            # sunk through the full thickness: no wall, the hole its cone's small end
            small = next((self._through_circle(wall) for wall in walls if wall in self.countersinks), None)
            if small is not None:
                loop.through_diameter = 2.0 * float(small[2][2])
        elif countersink is None:
            if self._sunk_walls is None:
                self._sunk_walls = {face: cone for cone, wall in self.wall_of.items() for face in self._wall_faces(wall)}
            for wall in walls:
                if wall in self._sunk_walls:
                    countersink = self.countersinks[self._sunk_walls[wall]]
        centre = points3.mean(axis=0) if len(points3) else np.zeros(3)
        self.holes.append(_HoleLoop(loop, walls or [skin], centre, in_bend, countersink))

    def _wall_faces(self, wall: int) -> set[int]:
        """A hole's wall whole: ``wall`` and the faces the same cylinder runs on in across the thickness, each
        joined tangent to the last (a wall in layers: the countersink is beside one face, the far skin's rim
        beside another)."""
        found, front = {wall}, [wall]
        while front:
            a = front.pop()
            for b in self.smooth[a] - found:
                if self.surfaces[a - 1].kind == self.surfaces[b - 1].kind == "cylinder" and self._same_cylinder(a, b):
                    found.add(b)
                    front.append(b)
        return found

    # -- back onto the part -------------------------------------------------------------------------------

    def locate(self, point: Any, within: float = 0.0, last: Callable[[int], Any] = lambda face: False
               ) -> tuple[str, list[float]]:
        """The ref of the part's face nearest a point of the flat pattern, and the point on the part: at a corner,
        as near (``within``) two regions or two faces, the first's (of faces, those ``last`` puts first)."""
        import build123d as bd

        p = np.asarray(point, dtype=float).reshape(1, 2)
        best, region = math.inf, None
        for candidate in self.regions:
            inside = plane.inside(p, [candidate.loop])[0]
            d = 0.0 if inside else plane.segments_distance(p, p, candidate.loop.a, candidate.loop.b)[0]
            if d < best - within:
                best, region = d, candidate
        if region is None:
            return self.part.ref("face", 1), [float(p[0, 0]), float(p[0, 1]), 0.0]
        at = region.to_part(p)[0]
        vector = bd.Vector(*[float(v) for v in at])
        reach = 1e-3 + (self.thickness or 0.0)
        if self._boxes is None:
            boxes = [face.bounding_box() for face in self.faces]
            self._boxes = (np.array([(b.min.X, b.min.Y, b.min.Z) for b in boxes]),
                           np.array([(b.max.X, b.max.Y, b.max.Z) for b in boxes]))
        lo, hi = self._boxes
        faces = np.array(region.faces)
        bound = np.linalg.norm(np.maximum(0.0, np.maximum(lo[faces - 1] - at, at - hi[faces - 1])), axis=1)
        # a point of the outline lies on a cut edge's face: the nearest of those within a thickness, else
        # the nearest face of all; faces whose boxes are farther than the best found are not measured
        measured: list[tuple[bool, float, int]] = []
        least = math.inf
        for k in np.argsort(bound):
            a = int(faces[k])
            if bound[k] > least + within and bound[k] > reach:
                break
            d = self.faces[a - 1].distance_to(vector)
            least = min(least, d)
            measured.append((a in self.edge_set and d <= reach, d, a))
        kept = [(d, a) for edge, d, a in measured if edge] or [(d, a) for _, d, a in measured]
        closest, first = min(kept, key=lambda found: found[0])
        nearest = min((a for d, a in kept if d < closest + within), key=lambda a: (last(a), a), default=first)
        return self.ref(nearest), _xyz(at)


# --- the families --------------------------------------------------------------------------------------------


def _bend_item(analysis: _Analysis, bend: _Bend) -> dict[str, Any]:
    t = float(analysis.thickness)
    angle = bend.angle
    tangent = math.tan(math.radians(angle) / 2) if angle < HEM_DEG else None
    # a fold flat on itself, or a few thicknesses off it, is a hem; one round a wide radius is a U-bend
    hem = HEM_DEG <= angle <= 185.0 and 2.0 * bend.inside_radius <= rules_side.HEM_DIAMETER_T * t * (1.0 + 1e-9)
    kind = "hem" if hem else "curl" if angle > 185.0 else "bend"
    lines = []
    for end in (0, 1):
        for radius in (bend.inside_radius, bend.outside_radius):
            a = bend.tangent_point(end, bend.w0, radius)
            b = bend.tangent_point(end, bend.w1, radius)
            lines.append([_xyz(a), _xyz(b)])
    middle = (bend.w0 + bend.w1) / 2
    xyz = bend.origin + bend.inside_radius * (math.cos(bend.phi0 + bend.span / 2) * bend.e1 +
                                              math.sin(bend.phi0 + bend.span / 2) * bend.e2) + middle * bend.axis
    setback = bend.outside_radius * tangent if tangent is not None else None
    return {
        "kind": kind, "inside_radius_mm": _r(bend.inside_radius), "outside_radius_mm": _r(bend.outside_radius),
        "thickness_mm": _r(bend.outside_radius - bend.inside_radius),
        "radius_to_thickness": _r(bend.inside_radius / t if t else None),
        "angle_deg": _r(angle), "included_angle_deg": _r(180.0 - angle), "angle_from": "span of the bend's cylinder",
        "flanges_angle_deg": _r(bend.normals_angle), "length_mm": _r(bend.w1 - bend.w0),
        "axis": _xyz(bend.axis), "axis_origin": _xyz(bend.origin + bend.w0 * bend.axis),
        "tangent_lines": lines, "k_factor": _r(bend.k), "k_factor_source": bend.k_source,
        "bend_allowance_mm": _r(bend.allowance),
        "bend_deduction_mm": _r(2 * setback - bend.allowance) if setback is not None else None,
        "flange_count": sum(1 for f in bend.flanges if analysis.flanges[f].joint is None),
        "location": analysis.ref(bend.inner[0]), "faces": [analysis.ref(a) for a in bend.inner + bend.outer],
        "xyz": _xyz(xyz),
    }


def _frame_points(bend: _Bend, xs: np.ndarray, ws: np.ndarray) -> np.ndarray:
    origin, x, y = bend.frame
    return origin[None] + np.asarray(xs)[:, None] * x[None] + np.asarray(ws)[:, None] * y[None]


def _barrier(points: np.ndarray) -> plane.Loop:
    return plane.Loop(np.asarray(points), np.ones(len(points), bool))


def _tangent_barriers(analysis: _Analysis, skip: _Bend | None = None) -> list[plane.Loop]:
    found = []
    for bend in analysis.bends:
        if bend.frame is None or bend is skip:
            continue
        for x in (0.0, bend.allowance):
            found.append(_barrier(_frame_points(bend, np.array([x, x]), np.array([bend.w0, bend.w1]))))
    return found


def _flanges(analysis: _Analysis, outer: list[plane.Loop]) -> tuple[list[dict], dict[tuple[int, int], dict]]:
    items, by_side = [], {}
    t = float(analysis.thickness)
    for bend in analysis.bends:
        if bend.frame is None:
            continue
        barriers = outer + _tangent_barriers(analysis, skip=bend)
        span = bend.w1 - bend.w0
        ws = bend.w0 + span * (0.04 + 0.92 * np.linspace(0.0, 1.0, 11))
        tangent = math.tan(math.radians(bend.angle) / 2) if bend.angle < HEM_DEG else None
        eps = 1e-6 * max(1.0, t)
        for side, flange_number, x0, sign in (("parent", bend.parent, 0.0, -1.0),
                                              ("child", bend.child, bend.allowance, 1.0)):
            if flange_number is None or analysis.flanges[flange_number].joint is not None:
                continue  # a joint between two tangent bends is no flange: a joggle's (``joggles``)
            origins = _frame_points(bend, np.full(len(ws), x0 + sign * eps), ws)
            direction = np.repeat((sign * bend.frame[1])[None], len(ws), axis=0)
            hit, _, _ = plane.cast(origins, direction, barriers, skip=1e-9)
            # a station whose start is off the flat -- the bend runs on past its flange there -- has no flange
            # at all: length 0, judged by the same rule as a short one, at that stretch of the bend
            off = ~plane.inside(origins, outer) if outer else np.zeros(len(ws), dtype=bool)
            stations = np.where(off, 0.0, hit + eps)
            kept = off | np.isfinite(hit)
            lengths = stations[kept]
            if not len(lengths):
                continue
            least, half = float(lengths.min()), float(np.median(lengths))
            inside = bend.inside_radius * tangent if tangent is not None else None
            outside = bend.outside_radius * tangent if tangent is not None else None
            flange = analysis.flanges[flange_number]
            # a flange between two bends that turn opposite ways is an offset's web: its two bends
            pair = [b for b in analysis.bends if flange_number in b.flanges]
            web = ([analysis.ref(b.inner[0]) for b in pair]
                   if len(pair) == 2 and _opposed(pair[0], pair[1], flange) else None)
            item = {
                "bend": analysis.ref(bend.inner[0]), "side": side, "web_of": web, "joggle_web": None,
                "length_tangent_mm": _r(least), "length_tangent_half_mm": _r(half),
                "length_inside_mm": _r(least + inside) if inside is not None else None,
                "length_inside_half_mm": _r(half + inside) if inside is not None else None,
                "length_outside_mm": _r(least + outside) if outside is not None else None,
                "length_outside_half_mm": _r(half + outside) if outside is not None else None,
                "length_outside_minus_radius_mm": _r(least + outside - bend.inside_radius) if outside is not None else None,
                "stations": len(lengths), "stations_off_flange": int(off.sum()),
                "location": analysis.ref(flange.faces[0]),
            }
            if off.any():
                # the bend's stretch past the flange: the item is at the bend, where the first such station is
                at = _frame_points(bend, np.array([x0]), np.array([ws[int(np.flatnonzero(off)[0])]]))
                item["location"] = analysis.ref(bend.inner[0])
            else:
                at = _frame_points(bend, np.array([x0 + sign * least / 2]), np.array([ws[len(ws) // 2]]))
            item["xyz"] = analysis.locate(at[0])[1]
            items.append(item)
            by_side[(bend.number, flange_number)] = item
    return items, by_side


def _channels(analysis: _Analysis, by_side: dict[tuple[int, int], dict]) -> list[dict]:
    items = []
    for flange in analysis.flanges:
        if flange.joint is not None:
            continue
        bends = [b for b in analysis.bends if flange.number in b.flanges and b.frame is not None]
        for i, first in enumerate(bends):
            for second in bends[i + 1:]:
                if abs(float(first.axis @ second.axis)) < _PARALLEL:
                    continue
                g1 = next((f for f in first.flanges if f != flange.number), None)
                g2 = next((f for f in second.flanges if f != flange.number), None)
                if g1 is None or g2 is None or g1 == g2:
                    continue
                if float(analysis.flanges[g1].normal @ analysis.flanges[g2].normal) > -0.9:
                    continue
                base = by_side.get((first.number, flange.number))
                side1, side2 = by_side.get((first.number, g1)), by_side.get((second.number, g2))
                if not base or not side1 or not side2 or base.get("length_outside_mm") is None:
                    continue
                if side1.get("length_outside_mm") is None or side2.get("length_outside_mm") is None:
                    continue
                tangent2 = math.tan(math.radians(second.angle) / 2) if second.angle < HEM_DEG else 0.0
                base_length = base["length_tangent_mm"] + first.outside_radius * math.tan(math.radians(first.angle) / 2) \
                    + second.outside_radius * tangent2
                flange_length = max(side1["length_outside_mm"], side2["length_outside_mm"])
                items.append({"base_length_mm": _r(base_length), "flange_length_mm": _r(flange_length),
                              "base_to_flange_ratio": _r(base_length / flange_length if flange_length else None),
                              "location": analysis.ref(flange.faces[0]), "bends": [analysis.ref(first.inner[0]),
                                                                                    analysis.ref(second.inner[0])],
                              "xyz": base.get("xyz")})
    return items


def _in_zone(bend: _Bend, point: np.ndarray) -> bool:
    """Whether a point of the flat pattern lies in a bend's strip."""
    if bend.frame is None:
        return False
    origin, x, y = bend.frame
    rel = np.asarray(point) - origin
    xs, ws = float(rel @ x), float(rel @ y)
    return -1e-9 <= xs <= bend.allowance + 1e-9 and bend.w0 - 1e-9 <= ws <= bend.w1 + 1e-9


def _end_points(bend: _Bend, w: float) -> np.ndarray:
    """A bend's end at ``w`` along its axis, on the part: its tangent points and its middle, inside and outside."""
    return np.array([bend.origin + radius * (math.cos(phi) * bend.e1 + math.sin(phi) * bend.e2) + w * bend.axis
                     for radius in (bend.inside_radius, bend.outside_radius)
                     for phi in (bend.phi0, bend.phi0 + bend.span / 2, bend.phi0 + bend.span)])


def _meets(bend: _Bend, w_end: float, bends: list[_Bend], t: float) -> bool:
    """Whether a bend's end meets another bend's end: a bend about another axis whose end lies within three
    of the larger outside-radius-plus-thickness of the two (a box's corner, a corner relief cut there or not)."""
    here = _end_points(bend, w_end)
    for other in bends:
        if other is bend or abs(float(other.axis @ bend.axis)) >= _PARALLEL:
            continue
        reach = 3.0 * (max(bend.outside_radius, other.outside_radius) + t)
        for w in (other.w0, other.w1):
            there = _end_points(other, w)
            if float(np.min(np.linalg.norm(here[:, None] - there[None], axis=2))) <= reach:
                return True
    return False


def _reliefs(analysis: _Analysis, material: list[plane.Loop]) -> list[dict]:
    items = []
    t = float(analysis.thickness)
    eps = max(1e-4, 0.005 * t)
    holes = [loop for loop in material if loop.label == "hole"]

    def on_hole(point: np.ndarray) -> bool:
        spot = _barrier(np.array([point, point]))  # in a hole (a bend's curved end reaches into it), or on its edge
        return bool(plane.inside(point[None], holes)[0]) or any(plane.distance(hole, spot)[0] <= eps for hole in holes)

    for bend in analysis.bends:
        if bend.frame is None:
            continue
        _, x, y = bend.frame
        for end, w_end, out in (("start", bend.w0, -1.0), ("end", bend.w1, 1.0)):
            beyond = w_end + out * eps
            for side, flange_number, x_side, sign in (("parent", bend.parent, 0.0, -1.0),
                                                      ("child", bend.child, bend.allowance, 1.0)):
                if flange_number is None:
                    continue
                probe_flange = _frame_points(bend, np.array([x_side + sign * eps]), np.array([beyond]))
                probe_zone = _frame_points(bend, np.array([bend.allowance / 2]), np.array([beyond]))
                continues = plane.inside(np.vstack([probe_flange, probe_zone]), material)
                where = _frame_points(bend, np.array([x_side]), np.array([w_end]))[0]
                ref, xyz = analysis.locate(where)
                # a corner: this end meets another bend's end, by the geometry, relieved or not
                corner = _meets(bend, w_end, analysis.bends, t) or any(
                    _in_zone(other, point) for other in analysis.bends if other is not bend
                    for point in np.vstack([probe_flange, probe_zone]))
                item = {"bend": analysis.ref(bend.inner[0]), "end": end, "side": side,
                        "kind": "corner" if corner else "bend", "location": ref, "xyz": xyz}
                if continues.any() and on_hole(_frame_points(bend, np.array([bend.allowance / 2]), np.array([w_end]))[0]):
                    # the bend stops at a hole in the bend line and runs on past it: the hole's finding
                    # (hole_to_bend, hole_in_bend), no relief missing
                    continue
                if continues.any():
                    item.update(needed=True, present=False, width_mm=0.0, depth_tangent_mm=0.0,
                                depth_centerline_mm=0.0, depth_centerline_minus_radius_mm=0.0,
                                detail="another bend starts where this one ends: no corner relief" if corner else
                                "the flange's material runs on past the bend's end: no relief")
                    items.append(item)
                    continue
                hit, _, _ = plane.cast(probe_flange, (out * y)[None], material, skip=1e-9)
                if not np.isfinite(hit[0]) or hit[0] > 50.0 * t + 2 * (bend.w1 - bend.w0):
                    continue  # the flange ends with the bend: nothing to relieve
                width = float(hit[0]) + eps
                mid = _frame_points(bend, np.array([bend.allowance / 2]), np.array([w_end + out * width / 2]))
                depth, _, _ = plane.cast(mid, (sign * x)[None], material, skip=1e-9)
                depth_center = float(depth[0]) if np.isfinite(depth[0]) else None
                item.update(needed=True, present=True, width_mm=_r(width),
                            detail=f"a relief {width:.3g} mm wide" + (
                                f", {depth_center:.3g} mm deep from the bend line" if depth_center is not None else ""),
                            depth_centerline_mm=_r(depth_center),
                            depth_tangent_mm=_r(depth_center - bend.allowance / 2) if depth_center is not None else None,
                            depth_centerline_minus_radius_mm=_r(depth_center - bend.inside_radius)
                            if depth_center is not None else None)
                items.append(item)
    return items


def _holes(analysis: _Analysis, outer: list[plane.Loop]) -> tuple[list[dict], list[dict], list[dict]]:
    holes, spacing, to_bend = [], [], []
    edges = [plane.either(other) for other in outer]
    for hole in analysis.holes:
        loop = hole.loop
        reached = plane.either(loop)  # its distances are the least, whichever way rounding sampled its arcs
        if getattr(loop, "through_diameter", None):
            kind, size, length = "round", loop.through_diameter, loop.through_diameter
        elif loop.circle is not None:
            kind, size, length = "round", 2.0 * loop.circle[2], 2.0 * loop.circle[2]
        else:
            size, length = plane.least_feret(loop)
            kind = "slot" if length > 1.2 * size and not loop.straight.all() else "cutout"
        edge = min((plane.distance(reached, other)[0] for other in edges), default=None)
        item = {"kind": kind, "size_mm": _r(size), "diameter_mm": _r(size) if kind == "round" else None,
                "length_mm": _r(length), "edge_distance_mm": _r(edge), "in_bend": hole.in_bend,
                "countersunk": hole.countersink is not None, "countersink_diameter_mm": _r(hole.countersink),
                "location": hole.ref or analysis.ref(hole.location_faces[0]),
                "faces": [analysis.ref(a) for a in hole.location_faces] or [hole.ref], "xyz": _xyz(hole.xyz)}
        holes.append(item)
        best = None
        for bend in analysis.bends:
            if bend.frame is None:
                continue
            # the bend's two tangent lines and its centre line in the flat; a whole circle's distances are exact
            lines = [_barrier(_frame_points(bend, np.array([x0, x0]), np.array([bend.w0, bend.w1])))
                     for x0 in (0.0, bend.allowance, bend.allowance / 2)]
            near, far, d_center = (plane.distance(reached, line)[0] for line in lines)
            origin, x, y = bend.frame
            if loop.circle is not None:
                at, radius = np.array(loop.circle[:2]) - origin, loop.circle[2]
                reach = (float(at @ x) - radius, float(at @ x) + radius)
            else:
                reach = (float(((loop.points - origin) @ x).min()), float(((loop.points - origin) @ x).max()))
            slack = 1e-6 * max(1.0, float(analysis.thickness))
            if reach[1] <= slack:
                d_tangent = near
            elif reach[0] >= bend.allowance - slack:
                d_tangent = far
            else:
                # it reaches between the tangent lines: in the bend where it does so along the bend's own length
                rel = loop.points - origin
                along = _span_within(np.column_stack([rel @ x, rel @ y]), 0.0, bend.allowance)
                if along is not None and along[1] > bend.w0 + slack and along[0] < bend.w1 - slack:
                    d_tangent = 0.0
                elif reach[0] < -slack and reach[1] > bend.allowance + slack:
                    # a cutout across both tangent lines past the bend's end: the bend ends at it -- a window through
                    # the bend, a relief, which ``reliefs`` measures there -- and it is no hole beside this bend
                    continue
                else:
                    d_tangent = min(near, far)
            if best is None or d_tangent < best[0]:
                best = (d_tangent, d_center, bend)
        if best is not None:
            d_tangent, d_center, bend = best
            tangent = math.tan(math.radians(bend.angle) / 2) if bend.angle < HEM_DEG else None
            outside = d_tangent + bend.outside_radius * tangent if tangent is not None else None
            to_bend.append({
                "bend": analysis.ref(bend.inner[0]), "distance_tangent_mm": _r(d_tangent),
                "distance_centerline_mm": _r(d_center),
                "distance_inside_mm": _r(d_tangent + bend.inside_radius * tangent) if tangent is not None else None,
                "distance_outside_mm": _r(outside),
                "distance_outside_minus_radius_mm": _r(outside - bend.inside_radius) if outside is not None else None,
                "inside_radius_mm": _r(bend.inside_radius), "bend_angle_deg": _r(bend.angle),
                "location": item["location"], "xyz": item["xyz"]})
    pairs: dict[tuple[int, int], dict] = {}
    for d, i, j in plane.nearest_pairs([hole.loop for hole in analysis.holes], plane.TIE_MM):
        key = (min(i, j), max(i, j))
        if holes[key[0]]["kind"] != "round" and holes[key[1]]["kind"] != "round":
            continue  # the bar between two cutouts is a web (``_outline_features``), not two holes' spacing
        pairs[key] = {"distance_mm": _r(d), "location": holes[key[0]]["location"],
                      "other": holes[key[1]]["location"], "xyz": holes[key[0]]["xyz"]}
    return holes, _one_a_place_first(list(pairs.values())), to_bend


def _one_a_place_first(items: list[dict]) -> list[dict]:
    """``hole_spacing``'s items nearest first, and of those as near one at each place before a second at any: a
    finding is a place's, and the list is cut at ``ITEM_CAP`` where holes as near have several pairs each."""
    items = sorted(items, key=lambda item: item["distance_mm"])
    first = {item["location"]: item for item in reversed(items)}
    return sorted(items, key=lambda item: (item["distance_mm"], first[item["location"]] is not item))


def _span_within(points: np.ndarray, lo: float, hi: float) -> tuple[float, float] | None:
    """The range of the second coordinate over the part of a closed polyline whose first lies in ``lo`` to
    ``hi`` (each segment clipped to the band), or None where none of it does."""
    a, b = points, np.roll(points, -1, axis=0)
    dx = b[:, 0] - a[:, 0]
    with np.errstate(divide="ignore", invalid="ignore"):
        t0, t1 = (lo - a[:, 0]) / dx, (hi - a[:, 0]) / dx
    level = np.abs(dx) < 1e-300  # a segment along the band: all of it in, or none
    enter = np.where(level, 0.0, np.clip(np.minimum(t0, t1), 0.0, 1.0))
    leave = np.where(level, 1.0, np.clip(np.maximum(t0, t1), 0.0, 1.0))
    within = np.where(level, (a[:, 0] >= lo) & (a[:, 0] <= hi), np.maximum(t0, t1) >= 0.0) & \
        np.where(level, True, np.minimum(t0, t1) <= 1.0)
    if not within.any():
        return None
    dy = b[:, 1] - a[:, 1]
    ends = np.concatenate([(a[:, 1] + enter * dy)[within], (a[:, 1] + leave * dy)[within]])
    return float(ends.min()), float(ends.max())


def _outline_features(analysis: _Analysis | None, loops: list[plane.Loop], thickness: float | None,
                      locate: Callable[[Any], tuple[str, list[float]]]) -> dict[str, list[dict]]:
    """Notches, tabs, webs and gaps of a flat outline (``loops``: outer loops labelled ``outer``, holes
    ``hole``), each located by ``locate`` (a flat point to a ref and a point). A web is the narrowest material
    within an outline (a neck), or the bar between a cutout that is no round hole and the cutout nearest it
    (a grille's slots, two windows side by side): the bars of one width are one item, with how many cutouts
    they lie between (``cutouts``) -- one feature, where ``hole_spacing`` would say each pair of slots."""
    least = max(1e-3, 0.01 * (thickness or 0.1))
    notches, tabs, webs, gaps = [], [], [], []
    notch_at = web_at = locate
    if analysis is not None:  # of faces as near, one no other of the family names, then no skin or bend
        shared = analysis.skins | analysis.bend_faces  # (which all share): a finding is a location's

        def own_at(named: set[str]) -> Callable[[Any], tuple[str, list[float]]]:
            def at(point: Any) -> tuple[str, list[float]]:
                ref, xyz = analysis.locate(point, plane.TIE_MM, last=lambda a: (analysis.ref(a) in named, a in shared))
                named.add(ref)
                return ref, xyz
            return at
        notch_at, web_at = own_at(set()), own_at(set())
    outer = [loop for loop in loops if loop.label == "outer"]
    for loop in outer:
        for pocket in plane.pockets(loop, least=least):
            ref, xyz = notch_at(pocket.deepest)
            notches.append({"width_mm": _r(pocket.width), "length_mm": _r(pocket.depth),
                            "length_to_width": _r(pocket.depth / pocket.width), "area_mm2": _r(pocket.area, 3),
                            "location": ref, "xyz": xyz})
        for tab in plane.tabs(loop, material_left=plane.area(loop) > 0, least=least):
            ref, xyz = locate(tab.tip)
            tabs.append({"width_mm": _r(tab.width), "length_mm": _r(tab.length),
                         "length_to_width": _r(tab.length / tab.width), "location": ref, "xyz": xyz})
    spacing = max(0.05, min(0.5, (thickness or 1.0) / 4))
    for width in plane.widths(loops, [loop.label == "outer" for loop in loops], spacing=spacing):
        a, b = width.loops
        if width.kind == "material":
            if a != b or loops[a].label != "outer":
                continue  # between two contours: hole_to_edge and hole_spacing measure it
            ref, xyz = web_at(width.start)
            webs.append({"width_mm": _r(width.width), "location": ref, "xyz": xyz, "said": "a neck of the outline",
                         "across": [_r(v) for v in (*width.start, *width.end)]})
        else:
            # across a hole its least width is the hole's size (``holes.size_mm``) but where it necks in: a gap
            # then, narrower than the hole (a keyhole's slot, a dumbbell's waist)
            if a == b and loops[a].label != "outer" and \
                    width.width >= plane.feret(loops[a].points)[0] - max(2.0 * plane.CHORD_MM, 1e-6 * width.width):
                continue
            ref, xyz = locate(width.start)
            gaps.append({"width_mm": _r(width.width), "location": ref, "xyz": xyz,
                         "between": "one contour" if a == b else "two contours"})
    cutouts = [loop for loop in loops if loop.label == "hole" and loop.circle is None]
    bars: dict[int, list[tuple[int, float, list[int]]]] = {}  # a width's: a cutout, the width, every one as near
    for k, near in enumerate(plane.as_near(cutouts, plane.TIE_MM)):
        if near:
            width_mm = min(near)[0]
            size = round(round(width_mm, 6) * 1000)  # to the micron, half of one rounding one way whatever the noise
            bars.setdefault(size, []).append((k, width_mm, [j for _, j in near]))
    for alike in bars.values():  # one item: the least of their widths, at the first as narrow
        least_width = min(width_mm for _, width_mm, _ in alike)
        k, _, others = next(bar for bar in alike if bar[1] <= least_width + plane.TIE_MM)
        _, start, end = plane.distance(cutouts[k], cutouts[others[0]], plane.TIE_MM)
        ref, xyz = web_at(start)
        between = {cutout for first, _, across in alike for cutout in (first, *across)}
        webs.append({"width_mm": _r(least_width), "location": ref, "xyz": xyz,
                     "across": [_r(float(v)) for v in (*start, *end)],
                     "cutouts": len(between), "said": f"between {len(between)} cutouts"})
    return {"notches": notches, "tabs": tabs, "webs": webs, "gaps": gaps}


def _capped(items: list[dict], key: str | None, reverse: bool = False) -> list[dict]:
    if key is not None:
        items = sorted(items, key=lambda item: (item.get(key) is None, item.get(key) if item.get(key) is not None
                                                else 0.0), reverse=reverse)
    return items[:ITEM_CAP]


def _worse() -> dict[tuple[str, str], str]:
    """Which way each figure is worse, (family, field) to ``min`` or ``max``: as the rules judge it (a field two
    rules judge both ways is neither's), and the figures other findings read (``sheet.findings``)."""
    ops: dict[tuple[str, str], set[str]] = {}
    for rule in rules_side.RULES.rules:
        ops.setdefault((rule.family, rule.field), set()).add(rule.op)
    found = {key: next(iter(op)) for key, op in ops.items() if len(op) == 1}
    found.update({("parts", "flat_overlap_mm2"): "max", ("parts", "flat_material_fraction"): "off",
                  ("holes", "in_bend"): "any"})
    return found


#: (family, field) to which way the figure is worse (``_worse``).
_WORSE = _worse()


def _renamed(value: Any, names: dict[str, str]) -> Any:
    """``value`` with every ref of one side named as the face opposite it (``_Analysis.mirrored``)."""
    if isinstance(value, str):
        return names.get(value, value)
    if isinstance(value, list):
        return [_renamed(item, names) for item in value]
    if isinstance(value, dict):
        return {key: _renamed(item, names) for key, item in value.items()}
    return value


#: Families whose items are named by their own faces (a hole by its wall), the same from either side: an item one
#: side alone has is another feature (a pocket's floor, stepped into one skin, is a hole of that skin's alone).
_NAMED = ("holes", "hole_spacing", "hole_to_bend")


def _same(family: str, item: dict[str, Any]) -> tuple[Any, ...]:
    """What an item is, apart from its figures and its place: its refs (a pair either way round) and its kind (a
    hole's is how it reads: a hole across a bend line is a slot from one side, a cutout from the other)."""
    return (tuple(sorted(str(item[key]) for key in ("location", "other") if key in item)),
            str(item.get("bend")), None if family == "holes" else str(item.get("kind")))


def _pair(family: str, mine: dict[str, Any], theirs: dict[str, Any]) -> dict[str, Any]:
    """One item read from two sides: each figure a rule or a finding judges, the worse of the two; the rest,
    the first side's."""
    found = dict(mine)
    for key, value in theirs.items():
        held = found.get(key)
        op = _WORSE.get((family, key))
        if key == "not_in_flat":
            found[key] = list(dict.fromkeys([*(held or ()), *(value or ())]))
        elif key == "unfold_note":
            found[key] = held or value
        elif op == "any":
            found[key] = bool(held) or bool(value)
        elif op is None or isinstance(held, bool) or not isinstance(held, (int, float)) \
                or not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        elif op == "min":
            found[key] = min(held, value)
        elif op == "max":
            found[key] = max(held, value)
        elif op == "off":  # the further from 1 (a flat holding less, or more, than the part's material)
            found[key] = held if abs(held - 1.0) >= abs(value - 1.0) else value
    return found


def _union(family: str, mine: list[dict], theirs: list[dict], raw: list[dict], reach: float) -> list[dict]:
    """Two sides' items of one family as one list. Each of the first side's is merged (``_pair``) with the other
    side's item that is the same (``_same``, its refs as read or as named from the first side: ``theirs`` is
    ``raw`` renamed), else the nearest on the part within ``reach``; an item of the outline still alone, with the
    nearest of the other side's still alone of its kind (the same feature, placed apart: a web's narrowest station
    at either end). The other side's left over are added: a feature one side alone has (``_NAMED``)."""
    def kind(item: dict) -> tuple[Any, bool, Any]:
        return item.get("kind"), "cutouts" in item, item.get("bend")

    def apart(item: dict, other: dict) -> float:
        if item.get("xyz") is None or other.get("xyz") is None:
            return math.inf
        return float(np.linalg.norm(np.array(other["xyz"], dtype=float) - np.array(item["xyz"], dtype=float)))

    left = list(range(len(theirs)))
    found: list[dict] = []
    alone = []
    for item in mine:
        best, at = None, None
        same = _same(family, item)
        for k in left:
            score = (_same(family, theirs[k]) != same and _same(family, raw[k]) != same, apart(item, theirs[k]))
            if (score[0] and score[1] > reach) or (best is not None and score >= best):
                continue
            best, at = score, k
        if at is None:
            alone.append(len(found))
            found.append(item)
            continue
        left.remove(at)
        found.append(_pair(family, item, theirs[at]))
    for n in alone if family not in _NAMED else ():
        item = found[n]
        near = [k for k in left if kind(theirs[k]) == kind(item)]
        if near:
            at = min(near, key=lambda k: (apart(item, theirs[k]), k))
            left.remove(at)
            found[n] = _pair(family, item, theirs[at])
    return found + [theirs[k] for k in left]


def _merged(readings: list[tuple[_Analysis, dict[str, Any]]]) -> dict[str, Any]:
    """One part's families read from each of its sides as large (``_Analysis.sides``) as one: what either side
    says is said (``_union``), so no finding hangs on which of them rounding makes largest. The first side's
    places and the rest of its figures stand."""
    first, out = readings[0]
    reach = 2.0 * float(first.thickness or 0.0) + 1e-3  # one feature, seen from the two skins
    for analysis, found in readings[1:]:
        names = analysis.mirrored(first)
        for family in FAMILIES:
            mine, theirs = out.get(family), found.get(family)
            if family == "not_sheet" or isinstance(mine, Exception) or theirs is None:
                continue
            if isinstance(theirs, Exception):
                out[family] = theirs  # not measured from one side: said so, as that side alone would
                continue
            out[family] = _union(family, mine, _renamed(theirs, names), theirs, reach)
        for family, faces in (found.get("_lost") or {}).items():
            out.setdefault("_lost", {}).setdefault(family, set()).update(faces)
        failed = dict(out.get("_failed") or {})
        for face, count in (found.get("_failed") or {}).items():
            failed[face] = max(count, failed.get(face, 0))
        out["_failed"] = failed
        said = out.get("_findings") or []
        said += [finding for finding in found.get("_findings") or () if finding not in said]
        if said:
            out["_findings"] = said
    return out


def _part(part: brep.Part, options: dict[str, Any]) -> dict[str, Any]:
    """Every family of one part: a list of items, or the exception that stopped it."""
    out: dict[str, Any] = {}
    analysis = _Analysis(part, options)
    analysis.probe()
    analysis.classify()
    t = analysis.thickness
    largest = analysis.largest(analysis.skins) if analysis.skins else 1
    item: dict[str, Any] = {
        "name": part.name, "thickness_mm": _r(t), "given_thickness_mm": options.get("thickness"),
        "sheet_area_fraction": _r(analysis.sheet_fraction), "skin_faces": len(analysis.skins),
        "not_sheet_faces": len(analysis.not_sheet), "bent": False, "location": part.ref("face", largest),
    }
    is_sheet = t is not None and bool(analysis.skins) and analysis.sheet_fraction >= 0.5 and not analysis.block
    kind, said = analysis.rolled() if t is not None and not analysis.block else ("", "")
    if kind == "rolled":
        # sheet, rolled: no error of the part's, and no pass of what this check does not unroll -- its bends
        # are not measured (the one family that says so: the rest hold nothing of it)
        item.update(is_sheet=True, rolled=True)
        out.update({family: [] for family in FAMILIES}, parts=[item], not_sheet=analysis.not_sheet,
                   bends=Unmeasured("rolled", said), _lost={}, _failed={})
        for record in analysis.not_sheet:
            record["face"] = analysis.ref(record["face"])
        return out
    if t is not None and not is_sheet:
        analysis.why = analysis.why or said or \
            f"only {100 * analysis.sheet_fraction:.0f}% of its area is a {t:.4g} mm sheet"
    item["is_sheet"] = is_sheet
    if analysis.why:
        item["why"] = analysis.why
    out["not_sheet"] = analysis.not_sheet
    out["parts"] = [item]

    def settle() -> None:
        # the facts stay; a part that is not sheet, or a round a sharp_bends item names, gets no thickness verdict
        # one feature, one place: faces off the thickness that touch (a pocket's floor and walls, a boss's top
        # and side) share the ref of the one furthest off it, each keeping its own (``face``)
        off = {record["face"]: record for record in analysis.not_sheet
               if record["kind"] in ("thicker", "thinner", "unpaired")}
        features = _Sets()
        for a in off:
            features.add(a)
            for b in analysis.neighbors[a]:
                if b in off:
                    features.join(a, b)
        for group in features.groups():
            worst = max(group, key=lambda a: (off[a]["deviation_mm"] or 0.0, -a))
            for a in group:
                off[a]["location"] = analysis.ref(worst)
        for record in analysis.not_sheet:
            if not is_sheet or record.get("face") in analysis.explained:
                record["judged"] = None
            record["face"] = analysis.ref(record["face"])

    screens, listed = [analysis.rays.screen], [analysis.rays.faces]
    # the faces the reading's own rays failed on (its skins, its thickness) are not measured in any family
    read = brep.failed_ordinals(part, screens, listed)
    lost: dict[str, set[int]] = {family: set(read) for family in FAMILIES} if read else {}
    out["_lost"] = lost
    if not is_sheet:
        settle()
        for family in FAMILIES:
            out.setdefault(family, [])
        out["_failed"] = read
        missed = brep.unintersected_said(part, read)
        if missed:
            out["_findings"] = [missed]
        return out
    # where the sheet's two sides are as large, each is unfolded and read, and the report holds what either says
    # (``_merged``): which one is largest is rounding's, and they read differently where a hole is sunk, a pocket
    # stepped or a cut run on into a bend from one side alone
    sides = analysis.sides()
    readings = []
    for number, side in enumerate(sides):
        sided = analysis if number == 0 else analysis.again()
        here = {**out, "parts": [copy.deepcopy(item)], "_lost": copy.deepcopy(lost)}
        readings.append((sided, _read(sided, side, here, here["parts"][0], screens, listed,
                                      settle if number == 0 else None)))
    return _merged(readings)


def _read(analysis: _Analysis, side: set[int], out: dict[str, Any], item: dict[str, Any], screens: list[Any],
          listed: list[Any], settle: Callable[[], None] | None) -> dict[str, Any]:
    """Every family of one part as unfolded from ``side``, into ``out`` (``settle`` the not_sheet facts once)."""
    part, t, lost = analysis.part, analysis.thickness, out["_lost"]
    settle = settle or (lambda: None)
    try:
        analysis.find_bends(side)
        out["bends"] = [_bend_item(analysis, bend) for bend in analysis.bends]
        analysis.find_sharp()
        out["sharp_bends"] = analysis.sharp
        item["sharp_bend_count"] = len(analysis.sharp)
    except Exception as error:  # noqa: BLE001 - one family's failure is reported, the rest measured
        settle()
        for family in ("sharp_bends", "bends", "flanges", "channels", "reliefs", "hems", "curls", "holes", "hole_spacing",
                       "hole_to_bend", "notches", "tabs", "webs", "gaps"):
            out[family] = error
        return out
    settle()
    out["curls"] = [{"inside_radius_mm": b["inside_radius_mm"], "outside_radius_mm": b["outside_radius_mm"],
                     "angle_deg": b["angle_deg"], "location": b["location"], "xyz": b["xyz"]}
                    for b in out["bends"] if b["kind"] == "curl"]
    item["bend_count"] = len(analysis.bends)
    item["bent"] = bool(analysis.bends)  # its own: bending's thickness limit is a bent part's
    item["flange_count"] = sum(1 for flange in analysis.flanges if flange.joint is None)
    try:
        analysis.unfold()
    except Exception as error:  # noqa: BLE001
        for family in ("flanges", "channels", "reliefs", "hems", "holes", "hole_spacing", "hole_to_bend",
                       "notches", "tabs", "webs", "gaps"):
            out[family] = error
        item["unfold_note"] = f"the part did not unfold: {error}"
        return out
    item["unfold_note"] = analysis.unfold_note or None
    item["not_in_flat"] = list(analysis.missing)
    item["joggles"] = list(analysis.joggles)
    outer = [loop for loop in analysis.flat_loops if loop.label == "outer"]
    if outer:
        points = np.vstack([loop.points for loop in outer])
        long, short, angle = plane.min_rectangle(points)
        if len(outer) == 1 and outer[0].circle is not None:  # a disc: its diameter, not its chords' rectangle
            long = short = 2.0 * outer[0].circle[2]
        item.update(flat_length_mm=_r(long), flat_width_mm=_r(short),
                    flat_area_mm2=_r(sum(abs(plane.area(loop)) for loop in analysis.flat_loops
                                         if loop.label == "outer") -
                                     sum(abs(plane.area(loop)) for loop in analysis.flat_loops if loop.label == "hole"), 3),
                    flat_overlap_mm2=_r(analysis.overlap, 3) or None,
                    neutral_area_ratio=_r(analysis.sheet_volume() / t / analysis.flat.area
                                          if analysis.flat is not None and analysis.flat.area > 0 else None, 5),
                    flat_material_fraction=_r(analysis.flat_fraction(), 5),
                    flat_bend_lines=[[_r(v, 3) for v in (*_frame_points(b, np.array([b.allowance / 2] * 2),
                                                                       np.array([b.w0, b.w1]))[0],
                                                         *_frame_points(b, np.array([b.allowance / 2] * 2),
                                                                        np.array([b.w0, b.w1]))[1])]
                                     for b in analysis.bends if b.frame is not None])
    families: dict[str, Callable[[], Any]] = {}
    flange_sides: dict[tuple[int, int], dict] = {}

    def flanges() -> list[dict]:
        found, sides = _flanges(analysis, outer)
        flange_sides.update(sides)
        return found

    material = analysis.flat_loops
    families["flanges"] = flanges
    families["channels"] = lambda: _channels(analysis, flange_sides)
    families["reliefs"] = lambda: _reliefs(analysis, material)

    def hems() -> list[dict]:
        found = []
        for bend, record in zip(analysis.bends, out.get("bends") or []):
            if record["kind"] != "hem":
                continue
            lengths = [flange_sides[(bend.number, f)]["length_tangent_mm"] for f in bend.flanges
                       if (bend.number, f) in flange_sides]
            found.append({"inside_diameter_mm": _r(2 * bend.inside_radius), "gap_mm": _r(2 * bend.inside_radius),
                          "return_length_mm": _r(min(lengths)) if lengths else None, "angle_deg": record["angle_deg"],
                          "location": record["location"], "xyz": record["xyz"]})
        return found

    families["hems"] = hems
    hole_parts: dict[str, list[dict]] = {}

    def holes(name: str) -> list[dict]:
        if not hole_parts:
            found, spacing, to_bend = _holes(analysis, outer)
            hole_parts.update(holes=found, hole_spacing=spacing, hole_to_bend=to_bend)
        return hole_parts[name]

    for name in ("holes", "hole_spacing", "hole_to_bend"):
        families[name] = (lambda name=name: holes(name))
    features: dict[str, list[dict]] = {}

    def outline(name: str) -> list[dict]:
        if not features:
            features.update(_outline_features(analysis, analysis.flat_loops, t, analysis.locate))
        return features[name]

    for name in ("notches", "tabs", "webs", "gaps"):
        families[name] = (lambda name=name: outline(name))
    for name, run in families.items():
        was = brep.failures(screens)
        try:
            out[name] = run()
        except Exception as error:  # noqa: BLE001 - one family's failure is reported, the rest measured
            out[name] = error
        new = brep.failed_ordinals(part, screens, listed, was)
        if new:
            lost.setdefault(name, set()).update(new)
    out["_failed"] = brep.failed_ordinals(part, screens, listed)
    missed = brep.unintersected_said(part, out["_failed"])
    if missed:
        out["_findings"] = [missed]
    return out


#: The fields of a sheet's items that hold a place, and those that hold a direction (``brep.moved``).
_PLACES = frozenset({"xyz", "axis_origin", "tangent_lines"})
_DIRECTIONS = frozenset({"axis"})

_SORT = {"not_sheet": ("deviation_mm", True), "sharp_bends": (None, False), "bends": ("radius_to_thickness", False),
         "flanges": ("length_tangent_mm", False), "reliefs": ("width_mm", False), "holes": ("size_mm", False),
         "hole_spacing": ("distance_mm", False), "hole_to_bend": ("distance_tangent_mm", False),
         "notches": ("width_mm", False), "tabs": ("width_mm", False), "webs": ("width_mm", False),
         "gaps": ("width_mm", False), "channels": ("base_to_flange_ratio", False), "hems": ("inside_diameter_mm", False),
         "curls": ("inside_radius_mm", False), "parts": (None, False)}


def measure(document: brep.Document, options: dict[str, Any], candidates: bool) -> dict[str, Any]:
    """The sheet report of ``document``: facts alone, every family's ``items`` at a ref."""
    if not document.parts:
        raise Unmeasured("document_empty", "the document holds no part to measure")
    results: list[dict[str, Any]] = []
    # A part that is another's geometry moved (``brep.copies``) is measured once, its first's items said again at
    # its own refs and places: a sheet is read in its own frame, wherever it stands.
    copies = brep.copies(document.parts) if len(document.parts) > 1 else {}
    for index, part in enumerate(document.parts):
        copy = copies.get(index)
        if copy is not None:
            first = document.parts[copy.of]
            results.append({family: (found if isinstance(found, Exception) else
                                     brep.moved(found, copy, first, part, _PLACES, _DIRECTIONS))
                            for family, found in results[copy.of].items() if not family.startswith("_")})
            # its first's faces the kernel failed on are its own, ordinal for ordinal
            results[-1]["_lost"] = results[copy.of].get("_lost", {})
            # a web's ends (``across``) are places in a flat pattern: its first's, the same flat
            for item in results[-1].get("webs") or () if isinstance(results[-1].get("webs"), list) else ():
                if "across" in item:
                    item["flat_pattern_of"] = first.owner or first.name
            said = brep.unintersected_said(part, results[copy.of].get("_failed") or {})
            if said:
                results[-1]["_findings"] = [said]
            continue
        try:
            results.append(_part(part, options))
        except Exception as error:  # noqa: BLE001 - a part that cannot be measured fails its families alone
            results.append({family: error for family in FAMILIES})
    for result in results:
        # every item carries its own part's thickness: what its rules scale by (``sheet._scales``)
        parts = result.get("parts")
        thickness = parts[0].get("thickness_mm") if isinstance(parts, list) and parts else None
        for family, found in result.items():
            if thickness is not None and isinstance(found, list) and family in FAMILIES[2:]:
                for item in found:
                    item.setdefault("thickness_mm", thickness)
        # its broken cut edges, every one: what sheet.edge_break says of the part, whatever the cap leaves of its
        # items in the document's not_sheet
        records = result.get("not_sheet")
        broken = [item for item in records if item.get("kind") == "edge_break" and item.get("judged")] \
            if isinstance(parts, list) and parts and isinstance(records, list) else []
        if broken:
            parts[0]["edge_breaks"] = {"count": len(broken), "location": broken[0].get("location"),
                                       "break_mm": max(float(item.get("break_mm") or 0.0) for item in broken)}
    report: dict[str, Any] = {}
    partial = []
    for family in FAMILIES:
        items: list[dict] = []
        failure = None
        for part, result in zip(document.parts, results):
            value = result.get(family, [])
            if isinstance(value, Exception):
                # what this check does not measure says itself; anything else, with what raised it
                said = str(value) if isinstance(value, Unmeasured) else f"{type(value).__name__}: {value}"
                failure = failure or ": ".join(filter(None, (part.owner or part.name, said)))
                continue
            items.extend(value)
        if failure is not None:
            report[family] = {"error": failure}
            partial.append(family)
            continue
        key, reverse = _SORT.get(family, (None, False))
        report[family] = {"items": _capped(items, key, reverse), "count": len(items)}
        # the faces its rays could not be intersected with: its figures there not measured (``rules``)
        unmeasured = sorted({part.ref("face", ordinal) for part, result in zip(document.parts, results)
                             for ordinal in (result.get("_lost") or {}).get(family, ())})
        if unmeasured:
            report[family]["unmeasured_faces"] = unmeasured
    report["partial"] = bool(partial)
    report["partial_sections"] = partial
    found = [finding for result in results for finding in result.get("_findings", ())]
    if found:
        report["findings"] = found
    return report


# --- the public unfold -------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Unfolded:
    """A part unfolded: its flat pattern (``face``, in the XY plane), each bend's centre line in it
    (``bend_lines``) and its tangent lines, the thickness and the K-factor of each bend."""

    face: Any
    bend_lines: tuple[Any, ...]
    tangent_lines: tuple[Any, ...]
    thickness: float
    k_factors: tuple[float, ...]
    note: str = ""


def _unfolded(shape: Any, thickness: float | None, k_factor: float | None,
              material: str | None) -> list[Unfolded]:
    import build123d as bd

    from cad._internal.dfm import materials

    materials.resolve(material)  # refused by name where unknown; the name itself keeps its alloy (6061, 316)
    options = {"thickness": thickness, "k_factor": k_factor, "material": material}
    if k_factor is not None and not 0.0 < float(k_factor) <= 0.5:
        raise ValueError(f"k_factor is the neutral axis's place in the thickness, above 0 and at most 0.5, "
                         f"not {k_factor}")
    found = []
    for part in brep.parts_of(shape).parts:
        analysis = _Analysis(part, options)
        analysis.probe()
        analysis.classify()
        if analysis.thickness is None or not analysis.skins:
            raise ValueError(f"{part.name or 'the shape'} is not sheet metal: "
                             f"{analysis.why or analysis.rolled()[1] or 'no thickness'}")
        if thickness is not None and abs(analysis.thickness - float(thickness)) > max(0.01, 0.005 * float(thickness)):
            raise ValueError(f"{part.name or 'the shape'} is {analysis.thickness:.4g} mm thick, not {float(thickness):g}")
        analysis.find_bends()
        analysis.find_sharp()
        name = part.name or "the shape"
        if analysis.sharp:
            places = ", ".join(corner["location"] for corner in analysis.sharp[:4])
            raise ValueError(f"{name} does not unfold as modelled: {len(analysis.sharp)} corner(s) are modelled "
                             f"without a bend (at {places}); model an inside radius r >= t and an outside radius "
                             "r + t at each corner, about one axis")
        analysis.unfold()
        if analysis.flat is None:
            raise ValueError(f"{name} did not unfold: {analysis.unfold_note}")
        fraction = analysis.flat_fraction()
        if fraction is not None and abs(fraction - 1.0) > rules_side.FLAT_MATERIAL_SLACK:
            raise ValueError(f"{name}'s flat pattern holds {100 * fraction:.0f}% of its material, so it is not its "
                             "blank: a stretch off the sheet's thickness, or a flange or a bend that did not unfold "
                             "(check it with cad dfm FILE --process sheet)")
        lines, tangents = [], []
        for bend in analysis.bends:
            if bend.frame is None:
                continue
            for x, into in ((bend.allowance / 2, lines), (0.0, tangents), (bend.allowance, tangents)):
                a, b = _frame_points(bend, np.array([x, x]), np.array([bend.w0, bend.w1]))
                into.append(bd.Edge.make_line((float(a[0]), float(a[1]), 0.0), (float(b[0]), float(b[1]), 0.0)))
        found.append(Unfolded(analysis.flat, tuple(lines), tuple(tangents), float(analysis.thickness),
                              tuple(bend.k for bend in analysis.bends), analysis.unfold_note))
    return found


def unfold(shape: Any, *, thickness: float | None = None, k_factor: float | None = None,
           material: str | None = None, bend_lines: bool = False) -> Any:
    """The flat pattern of a bent sheet metal part (a build123d ``Shape``): exact 2D geometry in the XY
    plane, ready to return from a ``@dxf`` model.

    Each flange is rotated flat about its bend and the bend replaced by a strip as wide as its bend
    allowance, ``BA = angle * (inside radius + K * thickness)``; holes and arcs stay exact. ``thickness``
    (mm) is checked against the part's measured one; ``k_factor`` is the neutral axis's place in the
    thickness (the shop's, from its bend table; default Hubs's air-bending chart by ``material`` and each
    bend's radius). One part gives its flat ``Face`` (or a ``Compound`` of the
    pieces that do not join); several parts, a ``Compound`` of each one's. With ``bend_lines`` the result
    is a ``Compound`` of the cut outline labelled ``CUT`` and the bends' centre lines labelled ``BEND`` (an
    empty one for a flat plate, which has none): a DXF writes each label as its own layer. ``ValueError`` for a
    shape that is not one thickness of sheet.
    """
    import build123d as bd

    found = _unfolded(shape, thickness, k_factor, material)
    flats = [item.face for item in found]
    cut = flats[0] if len(flats) == 1 else bd.Compound(children=flats)
    if not bend_lines:
        return cut
    cut.label = "CUT"
    lines = [line for item in found for line in item.bend_lines]
    # One shape of all the lines, not an assembly of them: a child would be a part of its own, on a layer of its own.
    bends = bd.Compound(lines)
    bends.label = "BEND"
    return bd.Compound(children=[cut, bends])
