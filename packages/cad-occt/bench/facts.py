"""A part's facts as cad's engine measured them in Python, on the kernel cad's wheel carries, before cad-occt answered
them for the engine (``mesh.Topology``, ``mesh.measured`` until then): what the core's ``src/topology.cpp`` follows,
rule for rule, kept here as the reference the core is held to -- ``bench/reference.py``'s elements, groups and
measures, ``tools/accept.py``'s measures, and the engine's own test of its reads
(``tests/python/packages/cad/engine/test_reads.py``). It is no part of cad: cad's engine asks cad-occt. The rules are
``mesh_format.FACTS_VERSION``'s; a change to them is made in the core and here together.

    from facts import Topology, measured   # with bench/ on the path, in cad's environment
"""
from __future__ import annotations

import math
from typing import Any

from OCP.BRep import BRep_Tool
from OCP.TopoDS import TopoDS

from cad.engine.kernel.bounds import box_limits, optimal_box
from cad.engine.mesh import BOUNDARY, CLASS_NAMES, TANGENT, _unique_faces, check, edge_class, read_shape, shape_bytes

__all__ = ["Topology", "measured"]


def _kind(value: Any) -> str:
    return str(getattr(value, "name", value)).rsplit(".", 1)[-1].removeprefix("GeomAbs_").lower()


def _point(point: Any) -> list[float]:
    return [point.X(), point.Y(), point.Z()]


# The facts' rules are ``FACTS_VERSION``'s (``mesh_format``): areas, centroids and volumes integrated adaptively to a
# relative ``GPROP_EPS`` (BRepGProp's Eps form: its fixed Gauss points cost 3x as much and were 5e-4 off on trimmed
# spheres), the part's box the union of its faces', a face checked in the whole table only where its mesh has none.
GPROP_EPS = 1e-3

# How nearly two edges must run on through a vertex, opposed, to continue one chain where more
# than one could: a STEP's selector table's alignment.
CHAIN_ALIGNMENT_DEG = 3.0
CHAIN_ALIGNMENT_COS = -math.cos(math.radians(CHAIN_ALIGNMENT_DEG))


def _unit(vector: tuple[float, float, float]) -> tuple[float, float, float] | None:
    size = math.sqrt(sum(value * value for value in vector))
    return None if size < 1e-12 else (vector[0] / size, vector[1] / size, vector[2] / size)


class Topology:
    """A part's faces, edges and vertices by ordinal, and what the kernel measures of each
    when asked (``face``, ``edge``, ``vertex``): nothing is measured ahead, but by ``elements``,
    every one's at once. It reads the part as the mesher does, from its shape bytes, so
    continuity it encodes is written on no one else's shape."""

    def __init__(self, shape: Any) -> None:
        from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
        from OCP.TopExp import TopExp
        from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher

        self.shape = read_shape(shape if isinstance(shape, (bytes, bytearray, memoryview)) else shape_bytes(shape))
        self.maps = {}
        for name, kind in (("face", TopAbs_FACE), ("edge", TopAbs_EDGE), ("vertex", TopAbs_VERTEX)):
            found = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
            TopExp.MapShapes_s(self.shape, kind, found)
            self.maps[name] = found
        self._ancestors: Any = None
        self._boxes: dict[int, Any] = {}  # each face's box, once: the part's box is their union (``measured``)

    def _get(self, kind: str, ordinal: int) -> Any:
        from OCP.TopoDS import TopoDS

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
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        from OCP.BRepGProp import BRepGProp
        from OCP.GProp import GProp_GProps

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
        from OCP.BRep import BRep_Tool
        from OCP.BRepAdaptor import BRepAdaptor_Curve
        from OCP.BRepGProp import BRepGProp
        from OCP.BRepLib import BRepLib
        from OCP.GProp import GProp_GProps
        from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
        from OCP.TopExp import TopExp
        from OCP.collections import IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher

        edge = self._get("edge", ordinal)
        if self._ancestors is None:
            BRepLib.EncodeRegularity_s(self.shape, 1e-3)  # as the mesher classes edges
            self._ancestors = IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher()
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

    def groups(self) -> dict[str, dict[str, int]]:
        """How a pick of one face or edge grows, as a STEP's selector table says it: each face's
        tangent group (faces joined across tangent edges of one solid) and each edge's chain (edges
        that continue one another at a shared vertex: two edges of a common face of one solid,
        where more than one could continue the one that runs on within ``CHAIN_ALIGNMENT_DEG``,
        and only when each is the other's choice). Keyed by ordinal, as text; a group is the
        smallest ordinal in it."""
        from OCP.BRepAdaptor import BRepAdaptor_Curve
        from OCP.BRepLib import BRepLib
        from OCP.gp import gp_Pnt, gp_Vec
        from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID
        from OCP.TopExp import TopExp
        from OCP.collections import IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher, IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher

        faces_map, edges_map, vertices_map = self.maps["face"], self.maps["edge"], self.maps["vertex"]
        BRepLib.EncodeRegularity_s(self.shape, 1e-3)
        ancestors = IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher()
        TopExp.MapShapesAndAncestors_s(self.shape, TopAbs_EDGE, TopAbs_FACE, ancestors)
        # Each face's solid (the first that holds it): neither grouping crosses solids.
        solid_of: dict[int, int] = {}
        solids = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
        TopExp.MapShapes_s(self.shape, TopAbs_SOLID, solids)
        for at in range(1, solids.Extent() + 1):
            held = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
            TopExp.MapShapes_s(solids.FindKey(at), TopAbs_FACE, held)
            for index in range(1, held.Extent() + 1):
                solid_of.setdefault(faces_map.FindIndex(held.FindKey(index)), at)

        parent = {ordinal: ordinal for ordinal in range(1, faces_map.Extent() + 1)}

        def root(table: dict[int, int], item: int) -> int:
            while table[item] != item:
                table[item] = table[table[item]]
                item = table[item]
            return item

        edge_faces: dict[int, set[int]] = {}
        tangents: dict[int, tuple[Any, Any]] = {}
        ends: dict[int, tuple[int, int]] = {}
        for ordinal in range(1, edges_map.Extent() + 1):
            edge = TopoDS.Edge(edges_map.FindKey(ordinal))
            at = ancestors.FindIndex(edge)
            faces = _unique_faces(ancestors.FindFromIndex(at)) if at else []
            owners = {faces_map.FindIndex(face) for face in faces}
            edge_faces[ordinal] = owners
            if BRep_Tool.Degenerated_s(edge):
                continue
            if len(faces) == 2 and edge_class(edge, faces) == TANGENT:
                one, two = sorted(owners)
                if solid_of.get(one) == solid_of.get(two):
                    parent[root(parent, one)] = root(parent, two)
            first, last = TopExp.FirstVertex_s(edge, False), TopExp.LastVertex_s(edge, False)
            if first.IsNull() or last.IsNull():
                continue
            ends[ordinal] = (vertices_map.FindIndex(first), vertices_map.FindIndex(last))
            if ends[ordinal][0] == ends[ordinal][1]:
                continue
            try:
                curve, point, vector = BRepAdaptor_Curve(edge), gp_Pnt(), gp_Vec()
                curve.D1(curve.FirstParameter(), point, vector)
                into_first = _unit((vector.X(), vector.Y(), vector.Z()))
                curve.D1(curve.LastParameter(), point, vector)
                into_last = _unit((-vector.X(), -vector.Y(), -vector.Z()))
            except Exception:  # noqa: BLE001 - an edge with no tangent is in no chain
                continue
            if into_first is not None and into_last is not None:
                tangents[ordinal] = (into_first, into_last)

        at_vertex: dict[int, list[tuple[int, int]]] = {}
        for ordinal, pair in tangents.items():
            for end, vertex in enumerate(ends[ordinal]):
                at_vertex.setdefault(vertex, []).append((ordinal, end))
        solid_of_edge = {ordinal: min((solid_of.get(face, 0) for face in owners), default=0) for ordinal, owners in edge_faces.items()}
        choice: dict[tuple[int, int], tuple[int, int]] = {}
        for here in at_vertex.values():
            for ordinal, end in here:
                candidates = [(other, other_end) for other, other_end in here if other != ordinal
                              and solid_of_edge[other] == solid_of_edge[ordinal] and edge_faces[other] & edge_faces[ordinal]]
                if len(candidates) > 1:
                    direction = tangents[ordinal][end]
                    candidates = [(other, other_end) for other, other_end in candidates
                                  if sum(a * b for a, b in zip(direction, tangents[other][other_end])) < CHAIN_ALIGNMENT_COS]
                if len(candidates) == 1:
                    choice[(ordinal, end)] = candidates[0]
        chains = {ordinal: ordinal for ordinal in tangents}
        for here, there in choice.items():
            if choice.get(there) == here:
                chains[root(chains, here[0])] = root(chains, there[0])
        # A group is named by its smallest member, so the answer does not hang on the union's order.
        def named(table: dict[int, int]) -> dict[str, int]:
            smallest: dict[int, int] = {}
            for item in table:
                top = root(table, item)
                smallest[top] = min(smallest.get(top, item), item)
            return {str(item): smallest[root(table, item)] for item in sorted(table)}
        return {"faces": named(parent), "edges": named(chains)}

    def vertex(self, ordinal: int) -> dict[str, Any]:
        from OCP.BRep import BRep_Tool

        vertex = self._get("vertex", ordinal)
        return {"kind": "vertex", "ordinal": ordinal, "position": _point(BRep_Tool.Pnt_s(vertex)),
                "tolerance": BRep_Tool.Tolerance_s(vertex)}

    def elements(self, unmeshed: Any = ()) -> dict[str, Any]:
        """The part's whole table: every face's, edge's and vertex's facts (``face``, ``edge``,
        ``vertex``: each what asking for that one answers, but that a face says its checker's verdict only
        where its mesh left it without triangles, ``unmeshed``'s ordinals), keyed by ordinal as text, and how
        a pick grows (``groups``). A function of the part's shape bytes and its mesh: what a view bundle
        holds of a part, since no kernel answers its reader."""
        unmeshed = set(unmeshed)
        faces = {str(ordinal): self.face(ordinal, ordinal in unmeshed)
                 for ordinal in range(1, self.maps["face"].Extent() + 1)}
        return {"faces": faces,
                **{plural: {str(ordinal): getattr(self, kind)(ordinal)
                            for ordinal in range(1, self.maps[kind].Extent() + 1)}
                   for plural, kind in (("edges", "edge"), ("vertices", "vertex"))},
                "groups": self.groups()}

    def measured(self) -> dict[str, Any]:
        """The part measured as a whole (module ``measured``), its box the union of its faces' boxes (those
        its facts made already, and the rest), and of its edges outside faces and vertices outside edges."""
        from OCP.Bnd import Bnd_Box
        from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
        from OCP.TopExp import TopExp_Explorer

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
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp
    from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher

    solids = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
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
