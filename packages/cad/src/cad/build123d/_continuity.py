"""The surface continuity check of exact geometry: how smoothly each pair of faces meets along the edge
they share -- G0, G1 or G2 -- measured on the B-rep (OCP), what ``cad.build123d.continuity(shape)`` runs.

**The edges** (``measure``). Every edge of a part that two of its faces share; a seam (an edge one face
meets twice, a cylinder's) lies inside one surface and is none, and a free edge (an open shell's border)
has no second face: each is counted (``seams``, ``free``), never judged. A part is read as a manufacturing
check reads it (``_dfm_brep.parts_of``), so an edge's ref is the one ``cad step inspect`` names
(``plate/edge 17``) and its faces' are too.

**Sampling.** Each edge at ``samples`` points (16 by default), spread evenly along its length at the
middles of equal stretches (``GCPnts_AbscissaPoint``; by its parameter where the kernel cannot measure
along it), never at its ends, where a third face meets. At each, on each face, the point its curve on that
face's surface gives (``BRepAdaptor_Curve2d``, the edge's own parameter) and the surface's local properties
there (``BRepLProp_SLProps``, to the second derivatives): the point, the unit normal, turned outward where
the face is reversed in its shell, and the principal curvatures and their directions, signed against that
outward normal (a convex fillet's is negative). From the two faces' answers:

- ``gap_mm``: how far apart the two faces' points are -- G0, position, holds within ``position_tolerance``.
- ``kink_deg``: the angle between the two outward normals -- G1, a shared tangent plane, holds within
  ``angle_tolerance``. A box's edge reads 90.
- ``curvature_per_mm``: each face's normal curvature *across* the edge (in the direction in its tangent
  plane square to the edge, ``k1 cos^2 + k2 sin^2`` of the principal ones: Euler's), and
  ``curvature_jump_per_mm`` their difference. Along the edge the two agree wherever G1 holds (both hold the
  edge's own curve), so across is where G2 can fail. G2 holds where the jump is within
  ``curvature_tolerance`` of the larger curvature -- and of no less than one over the part's size (its box's
  diagonal), so two nearly flat faces (a Bezier eased into a plane: 1e-12 against 0) are not judged by a
  ratio of noise: ``curvature_jump_ratio``.

Each sample is the worst class it holds (``open``, ``G0``, ``G1``, ``G2``), and the edge is its worst
sample's; ``kink_deg``, ``gap_mm`` and the curvature jump are each its largest, ``xyz`` where the edge is
worst. ``declared`` is the continuity the kernel keeps on the edge (``BRep_Tool.Continuity``: ``C0``,
``G1``, ``C1``, ``G2``, ``C2``, ``CN``), what a fillet or ``BRepLib.EncodeRegularity`` wrote: said beside
the measure, never instead of it. An edge whose samples the kernel could not evaluate at all (no normal at
any: a degenerate point) is named in ``unmeasured``; one sample of several missing is skipped.

**What looks smooth.** An edge that meets at a kink of ``smooth_below`` degrees or less is
``smooth_looking``: drawn as a blend, so the check judges it (``cad._internal.continuity``), where a
sharper crease is drawn on purpose and only said.

**For a viewer** (``along=True``). Each item carries ``along``, a row a sample: ``xyz``, the two outward
``normals``, ``kink_deg``, the two ``curvature_per_mm`` and ``gap_mm`` -- what a viewer needs to draw the
edges by class, a curvature comb across them, or where zebra stripes would break -- and every edge is listed,
uncapped. Nothing draws it yet.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np

from cad.build123d import _dfm_brep

__all__ = ["continuity", "measure"]

#: The parameter tolerance of the surfaces' local properties (``BRepLProp_SLProps``): far under any edge.
_RESOLUTION = 1e-9
#: Figures are kept to this many places, as a manufacturing check keeps them (1e-9).
_PLACES = 9


def _xyz(point: Any) -> np.ndarray:
    return np.array([point.X(), point.Y(), point.Z()], dtype=float)


def _round(value: float) -> float:
    rounded = round(float(value), _PLACES)
    return 0.0 if rounded == 0 else rounded


def _side(face: Any, curve2d: Any, adaptor: Any, t: float) -> tuple[np.ndarray, np.ndarray, Any] | None:
    """One face's answer at the edge's parameter ``t``: its point, its outward unit normal and its principal
    curvatures and directions (``(k1, k2, d1, d2)``, signed against the outward normal; None where the kernel
    gives none) -- or None where it gives no normal there."""
    from OCP.BRepLProp import BRepLProp_SLProps
    from OCP.TopAbs import TopAbs_REVERSED
    from OCP.gp import gp_Dir

    uv = curve2d.Value(t)
    props = BRepLProp_SLProps(adaptor, uv.X(), uv.Y(), 2, _RESOLUTION)
    point = _xyz(props.Value())
    if not props.IsNormalDefined():
        return None
    sign = -1.0 if face.Orientation() == TopAbs_REVERSED else 1.0
    normal = sign * _xyz(props.Normal())
    curvature = None
    if props.IsCurvatureDefined():
        if props.IsUmbilic():
            k = sign * props.MeanCurvature()
            curvature = (k, k, None, None)
        else:
            d1, d2 = gp_Dir(), gp_Dir()
            props.CurvatureDirections(d1, d2)
            curvature = (sign * props.MaxCurvature(), sign * props.MinCurvature(), _xyz(d1), _xyz(d2))
    return point, normal, curvature


def _across(curvature: Any, normal: np.ndarray, tangent: np.ndarray) -> float | None:
    """The normal curvature in the direction across the edge (in the tangent plane, square to the edge), by
    Euler's formula from the principal curvatures; None where the kernel gave none."""
    if curvature is None:
        return None
    k1, k2, d1, d2 = curvature
    if d1 is None:
        return float(k1)
    across = np.cross(normal, tangent)
    size = float(np.linalg.norm(across))
    if size < 1e-12:
        return None
    across /= size
    c, s = float(across @ d1), float(across @ d2)
    return float(k1 * c * c + k2 * s * s)


def _classed(gap: float, kink: float, ratio: float | None, resolved: dict[str, Any]) -> str:
    if gap > resolved["position_tolerance"]:
        return "open"
    if kink > resolved["angle_tolerance"]:
        return "G0"
    if ratio is None or ratio > resolved["curvature_tolerance"]:
        return "G1"
    return "G2"


def _declared(edge: Any, a: Any, b: Any) -> str | None:
    from OCP.BRep import BRep_Tool

    try:
        shape = BRep_Tool.Continuity_s(edge, a, b)
    except Exception:  # noqa: BLE001 - an edge the kernel keeps no regularity for says none
        return None
    return str(getattr(shape, "name", shape)).replace("GeomAbs_", "")


def _parameters(curve: Any, length: float, count: int) -> list[float]:
    """``count`` parameters spread evenly along the edge by length, at the middles of equal stretches."""
    from OCP.GCPnts import GCPnts_AbscissaPoint

    first, last = curve.FirstParameter(), curve.LastParameter()
    found = []
    for k in range(count):
        fraction = (k + 0.5) / count
        try:
            at = GCPnts_AbscissaPoint(curve, fraction * length, first)
            found.append(at.Parameter() if at.IsDone() else first + fraction * (last - first))
        except Exception:  # noqa: BLE001 - a curve the kernel cannot measure along is read by its parameter
            found.append(first + fraction * (last - first))
    return found


def _edge(part: _dfm_brep.Part, edge: Any, a: Any, b: Any, floor: float, resolved: dict[str, Any]) -> dict[str, Any] | None:
    """One edge's item, or None where no sample could be evaluated."""
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Curve2d, BRepAdaptor_Surface
    from OCP.gp import gp_Pnt, gp_Vec

    import build123d as bd

    curve = BRepAdaptor_Curve(edge)
    length = float(bd.Edge(edge).length)
    sides = [(face, BRepAdaptor_Curve2d(edge, face), BRepAdaptor_Surface(face)) for face in (a, b)]
    rows: list[dict[str, Any]] = []
    for t in _parameters(curve, length, resolved["samples"]):
        point, tangent = gp_Pnt(), gp_Vec()
        try:
            curve.D1(t, point, tangent)
            answers = [_side(face, curve2d, adaptor, t) for face, curve2d, adaptor in sides]
        except Exception:  # noqa: BLE001 - a sample the kernel cannot evaluate is skipped; the edge's others stand
            continue
        size = tangent.Magnitude()
        if size < 1e-300 or any(answer is None for answer in answers):
            continue
        along = _xyz(tangent) / size
        (pa, na, ca), (pb, nb, cb) = answers  # type: ignore[misc]
        gap = float(np.linalg.norm(pa - pb))
        kink = math.degrees(math.acos(max(-1.0, min(1.0, float(na @ nb)))))
        ka, kb = _across(ca, na, along), _across(cb, nb, along)
        jump = ratio = None
        if ka is not None and kb is not None:
            jump = abs(ka - kb)
            ratio = jump / max(abs(ka), abs(kb), floor)
        rows.append({"xyz": _xyz(point), "normals": (na, nb), "gap": gap, "kink": kink, "curvature": (ka, kb),
                     "jump": jump, "ratio": ratio, "class": _classed(gap, kink, ratio, resolved)})
    if not rows:
        return None
    worst = min(range(len(rows)), key=lambda i: (_CLASS_RANK[rows[i]["class"]], -rows[i]["kink"],
                                                 -(rows[i]["ratio"] or 0.0)))
    kind = rows[worst]["class"]
    kink = max(row["kink"] for row in rows)
    face_a, face_b = part.face_ordinal(a), part.face_ordinal(b)
    item: dict[str, Any] = {
        "location": part.ref("edge", part.edge_ordinal(edge)), "faces": [part.ref("face", face_a), part.ref("face", face_b)],
        "class": kind, "declared": _declared(edge, a, b), "smooth_looking": kink <= resolved["smooth_below"],
        "kink_deg": _round(kink), "gap_mm": _round(max(row["gap"] for row in rows)),
        "length_mm": _round(length), "samples": len(rows), "xyz": [_round(x) for x in rows[worst]["xyz"]],
    }
    jumps = [row for row in rows if row["ratio"] is not None]
    if kind in ("G1", "G2") and jumps:
        most = max(jumps, key=lambda row: row["ratio"])
        item["curvature_jump_per_mm"] = _round(most["jump"])
        item["curvature_jump_ratio"] = _round(most["ratio"])
        item["curvature_per_mm"] = [_round(k) for k in most["curvature"]]
    else:
        # A jump in curvature means nothing where the faces already kink or part: G2 is judged past G1 alone.
        item["curvature_jump_per_mm"] = item["curvature_jump_ratio"] = item["curvature_per_mm"] = None
        item["not_applicable"] = ["curvature_jump_per_mm", "curvature_jump_ratio", "curvature_per_mm"]
    if resolved["along"]:
        item["along"] = [{"xyz": [_round(x) for x in row["xyz"]],
                          "normals": [[_round(x) for x in normal] for normal in row["normals"]],
                          "kink_deg": _round(row["kink"]), "gap_mm": _round(row["gap"]),
                          "curvature_per_mm": [None if k is None else _round(k) for k in row["curvature"]],
                          "class": row["class"]} for row in rows]
    return item


_CLASS_RANK = {"open": 0, "G0": 1, "G1": 2, "G2": 3}


def _shared(part: _dfm_brep.Part) -> tuple[list[tuple[Any, Any, Any]], int, int]:
    """Every edge of ``part`` two of its faces share, with the two; and how many are seams (one face met
    twice) and free (one face alone)."""
    from OCP.BRep import BRep_Tool
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS
    from OCP.collections import (
        IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher as TopTools_IndexedDataMapOfShapeListOfShape)

    ancestry = TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(part.shape.wrapped, TopAbs_EDGE, TopAbs_FACE, ancestry)
    shared: list[tuple[Any, Any, Any]] = []
    seams = free = 0
    for index in range(1, ancestry.Extent() + 1):
        owners = list(ancestry.FindFromIndex(index))
        distinct: list[Any] = []
        for owner in owners:
            if not any(owner.IsSame(other) for other in distinct):
                distinct.append(owner)
        edge = TopoDS.Edge(ancestry.FindKey(index))
        if BRep_Tool.Degenerated_s(edge):
            continue
        if len(distinct) == 1:
            if len(owners) > 1:
                seams += 1
            else:
                free += 1
            continue
        if len(distinct) == 2:
            shared.append((edge, TopoDS.Face(distinct[0]), TopoDS.Face(distinct[1])))
    return shared, seams, free


def measure(document: _dfm_brep.Document, resolved: dict[str, Any]) -> dict[str, Any]:
    """The report of ``document``'s every part (the module's docstring): its ``edges`` family, the edges not
    measured (``unmeasured``), and the document's and its parts' facts, as a manufacturing check reports
    them. ``Unmeasured("document_empty")`` for a document with no part that has a face."""
    from cad._internal import continuity
    from cad._internal.dfm import Unmeasured

    if not document.parts:
        raise Unmeasured("document_empty", "the document holds no part with a face to measure")
    items: list[dict[str, Any]] = []
    unmeasured: list[str] = []
    seams = free = 0
    for part in document.parts:
        box = part.shape.bounding_box(optimal=False)
        diagonal = float((box.size.X ** 2 + box.size.Y ** 2 + box.size.Z ** 2) ** 0.5)
        floor = 1.0 / diagonal if diagonal > 0 else 0.0
        shared, part_seams, part_free = _shared(part)
        seams += part_seams
        free += part_free
        for edge, a, b in shared:
            try:
                item = _edge(part, edge, a, b, floor, resolved)
            except Exception:  # noqa: BLE001 - an edge the kernel cannot read is said, never a pass
                item = None
            if item is None:
                unmeasured.append(part.ref("edge", part.edge_ordinal(edge)))
            else:
                items.append(item)
    items.sort(key=continuity.rank)
    by_class = {kind: sum(1 for item in items if item["class"] == kind) for kind in continuity.CLASSES}
    hidden = [item["kink_deg"] for item in items if item["class"] == "G0" and item["smooth_looking"]]
    listed = items if resolved["along"] else items[:continuity.ITEMS]
    edges = {"items": listed, "count": len(items), "by_class": by_class,
             "smooth_looking": sum(1 for item in items if item["smooth_looking"]),
             "worst_hidden_kink_deg": max(hidden) if hidden else None,
             "worst_curvature_jump_ratio": max((item["curvature_jump_ratio"] for item in items
                                                if item["class"] == "G1" and item["smooth_looking"]), default=None),
             "seams": seams, "free": free}
    return {"check": "continuity", "document": document.facts(), "bodies": [part.facts() for part in document.parts],
            "edges": edges, "unmeasured": unmeasured, "partial": bool(unmeasured)}


def continuity(shape: Any, *, position_tolerance: float | None = None, angle_tolerance: float | None = None,
               curvature_tolerance: float | None = None, smooth_below: float | None = None,
               require: str | None = None, samples: int | None = None, along: bool = False,
               strict: bool = False) -> Any:
    """The surface continuity check of a live build123d ``shape`` (a part, a surface, or an assembly's every
    part): every edge two faces share, classed G0 (they touch at a kink), G1 (one tangent plane) or G2
    (curvature continuous too), with its worst kink and curvature jump, at refs (``plate/edge 17``) as the
    engine would name its document.

    The edges that look smooth -- a kink of ``smooth_below`` degrees or less (10) -- are judged: one that
    kinks over ``angle_tolerance`` (0.5 deg) is a blend that is G0 alone (``continuity.hidden_kink``, a
    warning); with ``require`` (``"G1"`` or ``"G2"``), one below it is an error (``continuity.below_required``).
    Faces that drift apart over ``position_tolerance`` (0.01 mm) are ``continuity.open``, an error. G2 holds
    where the curvature across the edge jumps by ``curvature_tolerance`` (0.05) of the larger or less.
    ``samples``: points per edge (16). ``along``: each edge's every sample in its item (``along``: points,
    normals, curvatures), every edge listed -- what a viewer draws zebra or curvature combs from. ``strict``
    fails the check on a warning too.

    A ``CheckResult``: ``status`` ``ok``, ``failed`` or ``not_checked`` (an edge not measured, its
    ``reason`` ``continuity_unmeasured``), its findings at edge refs with the two faces in ``refs``, and
    ``measurements``: ``edges`` (``items`` the most suspect first, ``count``, ``by_class``), ``tolerances``.
    ``ArgumentRefused`` naming the option for a value out of range."""
    from cad._internal import continuity as type_side
    from cad._internal.dfm import Unmeasured, _common
    from cad._internal.manufacturing import not_checked
    from cad._internal.refused import ArgumentRefused

    if not hasattr(getattr(shape, "wrapped", None), "ShapeType"):
        raise ArgumentRefused(f"shape is a build123d shape (a Part, a Solid, a Face, a Compound of labelled parts), "
                              f"not {'None' if shape is None else 'a ' + type(shape).__name__}")
    _common.require_bool("strict", strict)
    resolved = type_side.options(position_tolerance=position_tolerance, angle_tolerance=angle_tolerance,
                                 curvature_tolerance=curvature_tolerance, smooth_below=smooth_below,
                                 require=require, samples=samples, along=along)
    document = _dfm_brep.parts_of(shape)
    label = Path(document.name or "shape")
    try:
        report = measure(document, resolved)
    except Unmeasured as failure:
        return not_checked(label, failure.message, failure.code)
    report = {"source": {"type": "shape", "measured_as": "brep", "document": document.name or "shape"}, **report}
    return type_side.finish(label, report, resolved, strict)
