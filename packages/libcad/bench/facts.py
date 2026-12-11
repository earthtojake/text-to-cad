"""A part's facts as cad's engine measured them in Python, on the kernel cad's wheel carries, before libcad answered
them for the engine (``mesh.Topology``, ``mesh.measured`` until then): what the core's ``src/occt/topology.cpp`` follows,
rule for rule, kept here as the reference the core is held to -- ``bench/reference.py``'s elements and
measures, ``tools/accept.py``'s measures, and the engine's own test of its reads
(``tests/python/packages/cad/engine/test_reads.py``). It is no part of cad: cad's engine asks libcad. The rules are
``mesh_format.FACTS_VERSION``'s; a change to them is made in the core and here together.

    from facts import Topology, measured   # with bench/ on the path, in cad's environment
"""
from __future__ import annotations

from typing import Any

from cad._engine.kernel.bounds import box_limits, optimal_box
from cad._engine.mesh import BOUNDARY, CLASS_NAMES, _unique_faces, check, edge_class, read_shape, shape_bytes
from nanocct.NCollection import (
    NCollection_IndexedDataMap,
    NCollection_IndexedMap,
    NCollection_List,
)
from nanocct.TopTools import TopTools_ShapeMapHasher
from nanocct.TopoDS import TopoDS_Shape

__all__ = ["Topology", "measured"]


def _kind(value: Any) -> str:
    return str(getattr(value, "name", value)).rsplit(".", 1)[-1].removeprefix("GeomAbs_").lower()


def _point(point: Any) -> list[float]:
    return [point.X(), point.Y(), point.Z()]


# The facts' rules are ``FACTS_VERSION``'s (``mesh_format``): areas, centroids and volumes integrated adaptively to a
# relative ``GPROP_EPS`` (BRepGProp's Eps form: its fixed Gauss points cost 3x as much and were 5e-4 off on trimmed
# spheres), the part's box the union of its faces', a face checked in the whole table only where its mesh has none.
GPROP_EPS = 1e-3


class Topology:
    """A part's faces, edges and vertices by ordinal, and what the kernel measures of each
    when asked (``face``, ``edge``, ``vertex``): nothing is measured ahead, but by ``elements``,
    every one's at once. It reads the part as the mesher does, from its shape bytes, so
    continuity it encodes is written on no one else's shape."""

    def __init__(self, shape: Any) -> None:
        from nanocct.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
        from nanocct.TopExp import TopExp
        from nanocct.NCollection import NCollection_IndexedMap
        from nanocct.TopTools import TopTools_ShapeMapHasher
        from nanocct.TopoDS import TopoDS_Shape

        self.shape = read_shape(shape if isinstance(shape, (bytes, bytearray, memoryview)) else shape_bytes(shape))
        self.maps = {}
        for name, kind in (("face", TopAbs_FACE), ("edge", TopAbs_EDGE), ("vertex", TopAbs_VERTEX)):
            found = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
            TopExp.MapShapes_s(self.shape, kind, found)
            self.maps[name] = found
        self._ancestors: Any = None
        self._boxes: dict[int, Any] = {}  # each face's box, once: the part's box is their union (``measured``)

    def _get(self, kind: str, ordinal: int) -> Any:
        import nanocct.TopoDS as TopoDS

        found = self.maps[kind]
        if not 1 <= ordinal <= found.Extent():
            raise KeyError(f"the part has no {kind} {ordinal} (it has {found.Extent()})")
        shape = found.FindKey(ordinal)
        return {"face": TopoDS.Face, "edge": TopoDS.Edge, "vertex": TopoDS.Vertex}[kind](shape)

    def _box(self, ordinal: int) -> Any:
        found = self._boxes.get(ordinal)
        if found is None:
            found = self._boxes[ordinal] = optimal_box(self._get("face", ordinal))
        return found

    def face(self, ordinal: int, checked: bool = True) -> dict[str, Any]:
        """One face's facts; ``checked``, with its checker's verdict (``check``), as a pick asks."""
        from nanocct.BRepAdaptor import BRepAdaptor_Surface
        from nanocct.BRepGProp import BRepGProp
        from nanocct.GProp import GProp_GProps

        face = self._get("face", ordinal)
        props = GProp_GProps()
        BRepGProp.SurfaceProperties_s(face, props, GPROP_EPS)
        box = self._box(ordinal)
        bounds = list(box_limits(box)) if not box.IsVoid() else None
        surface = BRepAdaptor_Surface(face, False)
        kind = _kind(surface.GetType())
        found = {"kind": "face", "ordinal": ordinal, "area": props.Mass(), "centroid": _point(props.CentreOfMass()),
                 "surface": kind, "box": None if bounds is None else {"min": bounds[:3], "max": bounds[3:]}}
        if checked:
            found["check"] = check(face)
        # A round face's radii, as a STEP's pick data carries them: what its card reads.
        if kind == "cylinder":
            found["radius"] = surface.Cylinder().Radius()
        elif kind == "sphere":
            found["radius"] = surface.Sphere().Radius()
        elif kind == "torus":
            torus = surface.Torus()
            found["majorRadius"], found["minorRadius"] = torus.MajorRadius(), torus.MinorRadius()
        return found

    def edge(self, ordinal: int) -> dict[str, Any]:
        from nanocct.BRep import BRep_Tool
        from nanocct.BRepAdaptor import BRepAdaptor_Curve
        from nanocct.BRepGProp import BRepGProp
        from nanocct.BRepLib import BRepLib
        from nanocct.GProp import GProp_GProps
        from nanocct.TopAbs import TopAbs_EDGE, TopAbs_FACE
        from nanocct.TopExp import TopExp
        from nanocct.NCollection import (
            NCollection_IndexedDataMap,
            NCollection_List,
        )
        from nanocct.TopTools import TopTools_ShapeMapHasher
        from nanocct.TopoDS import TopoDS_Shape

        edge = self._get("edge", ordinal)
        if self._ancestors is None:
            BRepLib.EncodeRegularity_s(self.shape, 1e-3)  # as the mesher classes edges
            self._ancestors = NCollection_IndexedDataMap[TopoDS_Shape, NCollection_List[TopoDS_Shape], TopTools_ShapeMapHasher]()
            TopExp.MapShapesAndAncestors_s(self.shape, TopAbs_EDGE, TopAbs_FACE, self._ancestors)
        degenerate = BRep_Tool.Degenerated_s(edge)
        at = self._ancestors.FindIndex(edge)
        faces = _unique_faces(self._ancestors.FindFromIndex(at)) if at else []
        kind = 0 if degenerate else (edge_class(edge, faces) if faces else BOUNDARY)
        props = GProp_GProps()
        BRepGProp.LinearProperties_s(edge, props)
        first, last = TopExp.FirstVertex_s(edge, True), TopExp.LastVertex_s(edge, True)
        vertices = self.maps["vertex"]
        curve = None if degenerate else BRepAdaptor_Curve(edge)
        found = {"kind": "edge", "ordinal": ordinal, "length": props.Mass(),
                 "curve": "degenerate" if degenerate else _kind(curve.GetType()),
                 "class": CLASS_NAMES.get(kind, "degenerate"), "classCode": kind,
                 "faces": [self.maps["face"].FindIndex(face) for face in faces],
                 "endpoints": [_point(BRep_Tool.Pnt_s(vertex)) for vertex in (first, last) if not vertex.IsNull()],
                 "vertices": [vertices.FindIndex(vertex) for vertex in (first, last) if not vertex.IsNull()]}
        # A circle's radius and the span it sweeps, as a STEP's pick data carries them.
        if found["curve"] == "circle":
            found["radius"] = curve.Circle().Radius()
            found["sweepRadians"] = abs(curve.LastParameter() - curve.FirstParameter())
        return found

    def vertex(self, ordinal: int) -> dict[str, Any]:
        from nanocct.BRep import BRep_Tool

        vertex = self._get("vertex", ordinal)
        return {"kind": "vertex", "ordinal": ordinal, "position": _point(BRep_Tool.Pnt_s(vertex)),
                "tolerance": BRep_Tool.Tolerance_s(vertex)}

    def elements(self, unmeshed: Any = ()) -> dict[str, Any]:
        """The part's whole table: every face's, edge's and vertex's facts (``face``, ``edge``,
        ``vertex``: each what asking for that one answers, but that a face says its checker's verdict only
        where its mesh left it without triangles, ``unmeshed``'s ordinals), keyed by ordinal as text. A function of the part's shape bytes and its mesh."""
        unmeshed = set(unmeshed)
        faces = {str(ordinal): self.face(ordinal, ordinal in unmeshed)
                 for ordinal in range(1, self.maps["face"].Extent() + 1)}
        return {"faces": faces,
                **{plural: {str(ordinal): getattr(self, kind)(ordinal)
                            for ordinal in range(1, self.maps[kind].Extent() + 1)}
                   for plural, kind in (("edges", "edge"), ("vertices", "vertex"))}}

    def measured(self) -> dict[str, Any]:
        """The part measured as a whole (module ``measured``), its box the union of its faces' boxes (those
        its facts made already, and the rest), and of its edges outside faces and vertices outside edges."""
        from nanocct.Bnd import Bnd_Box
        from nanocct.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
        from nanocct.TopExp import TopExp_Explorer

        box = Bnd_Box()
        for ordinal in range(1, self.maps["face"].Extent() + 1):
            box.Add(self._box(ordinal))
        for kind, avoid in ((TopAbs_EDGE, TopAbs_FACE), (TopAbs_VERTEX, TopAbs_EDGE)):
            free = TopExp_Explorer(self.shape, kind, avoid)
            while free.More():
                box.Add(optimal_box(free.Current()))
                free.Next()
        return _whole(self.shape, box)

def measured(data: Any) -> dict[str, Any]:
    """What the kernel measures of a part as a whole, from its shape bytes (``shape_bytes``) read
    into a fresh shape, as the mesher reads them: its volume in cubic millimetres, of its solids
    (``BRepGProp``), and how many it has -- a part of faces or wires alone has none, and no volume to
    weigh -- how many of them are inside out (``inverted``: faces pointing inward, a negative volume,
    which a boolean of build123d can make), and its box in its own frame (``{"min", "max"}``, None for
    an empty part), which ``cad inspect`` places where each occurrence stands for the document's
    bounds. A function of those bytes alone, so the engine keeps it by the part's geometry key (and
    ``FACTS_VERSION``). Its box is the union of its faces' (``Topology.measured``)."""
    return Topology(data).measured()


def _whole(shape: Any, box: Any) -> dict[str, Any]:
    from nanocct.BRepGProp import BRepGProp
    from nanocct.GProp import GProp_GProps
    from nanocct.TopAbs import TopAbs_SOLID
    from nanocct.TopExp import TopExp
    from nanocct.NCollection import NCollection_IndexedMap
    from nanocct.TopTools import TopTools_ShapeMapHasher
    from nanocct.TopoDS import TopoDS_Shape

    solids = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
    TopExp.MapShapes_s(shape, TopAbs_SOLID, solids)
    total, inverted = 0.0, 0
    for at in range(1, solids.Extent() + 1):
        props = GProp_GProps()
        BRepGProp.VolumeProperties_s(solids.FindKey(at), props, GPROP_EPS)
        total += abs(props.Mass())
        inverted += props.Mass() < -_INSIDE_OUT
    bounds = list(box_limits(box)) if not box.IsVoid() else None
    return {"volume": total, "solids": solids.Extent(), "inverted": inverted,
            "box": None if bounds is None else {"min": bounds[:3], "max": bounds[3:]}}


# A solid whose volume is less than this many cubic millimetres below zero is inside out; nearer zero,
# a degenerate one, which no sign says anything of.
_INSIDE_OUT = 1e-9
