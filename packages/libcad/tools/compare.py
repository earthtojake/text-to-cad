"""Quick parity check of the core's answers (tools/smoke.py's folder) against cad's (bench/reference.py's folder).

    python tools/compare.py [--exact | --libm] REF_DIR OUT_DIR [MODEL ...]

Per model, one line (JSON) of its checks, with the first differences found; the exit status is 1 where any check
fails. --exact holds every part's files byte-identical and the structure equal as JSON, key order aside: the native
build against cad's engine, which run the same OCCT. Without it, the parity bar: the structure equal (matrices within
1e-9); shape bytes identical; each mesh's header, face ordinals and edge table identical, edge points and vertices
within POINT, and where its triangles are not the same bytes, each face's triangles held to the bars below (an
interior laid otherwise is allowed, nothing else); elements equal but floats within 1e-6 relative (1e-9
absolute near zero); measures' floats within 1e-9 relative, a measure's box within the positional bar. Where
both folders hold a model's exports (exports/:
tools/smoke.py's and tools/dump.mjs's --exports), the STEP must be byte-identical and
each meshed one the same shape (same_export: its meshes parsed and held to the same bars); with --exact, each
byte-identical. The module and the native build run two builds of OCCT whose float arithmetic differs in its last
bits, so a mesh can hold the same triangles in another order, now and then a node more or less inside a face, and a
length differ in its last digit. --libm is for a STEP read by two builds whose C maths libraries differ (the
module's and the engine's or the native build's): OCCT's STEP transfer computes a value now and then (an angle
through acos, atan2) that two libraries round apart in its last bit, so a part's shape bytes may differ; they are
counted, not failed, and everything else is held as above, the structure exactly. The structure is compared whatever
the order of an object's keys; without --exact (two builds of the core, the module and a native one), its bytes are
held identical besides: a structure is kept by the numbers that decide its bytes (cad's ``mesh_format.STRUCTURE``),
whichever build made it, so a page reads the native library's as its own. A number that is NaN never passes any bar: every comparison here is one NaN fails,
and an angle with a NaN normal is pi. Standard library only.
"""
from __future__ import annotations

import bisect
import io
import json
import math
import struct
import sys
import xml.etree.ElementTree as ET
import zipfile
from array import array
from pathlib import Path

HEADER = struct.Struct("<4sI6I7I2f3I")


def close(a: float, b: float, rel: float, absolute: float) -> bool:
    return a == b or abs(a - b) <= max(rel * max(abs(a), abs(b)), absolute)


def diff(a, b, rel: float, absolute: float, path: str = "", found: list | None = None, ordered: bool = True) -> list:
    """Where two JSON values differ: strings, ints, keys and lengths exactly (keys' order too, if ``ordered``),
    floats by tolerance."""
    found = [] if found is None else found
    if len(found) > 5:
        return found
    if isinstance(a, dict) and isinstance(b, dict):
        if (list(a) != list(b)) if ordered else (set(a) != set(b)):
            found.append(f"{path}: keys {sorted(set(a) ^ set(b))[:6]} or order")
        for k in a:
            if k in b:
                diff(a[k], b[k], rel, absolute, f"{path}/{k}", found, ordered)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            found.append(f"{path}: length {len(a)} != {len(b)}")
        for i, (x, y) in enumerate(zip(a, b)):
            diff(x, y, rel, absolute, f"{path}[{i}]", found, ordered)
    elif isinstance(a, float) or isinstance(b, float):
        if type(a) not in (int, float) or type(b) not in (int, float) or not close(a, b, rel, absolute):
            found.append(f"{path}: {a!r} != {b!r}")
    elif a != b or type(a) is not type(b):
        found.append(f"{path}: {a!r} != {b!r}")
    return found


def mesh(data: bytes) -> dict:
    magic, version, *rest = HEADER.unpack_from(data)
    counts, offsets, deflections = rest[:6], rest[6:13], rest[13:15]

    def view(at: int, code: str, count: int) -> array:
        values = array(code)
        values.frombytes(data[offsets[at]: offsets[at] + 4 * count])
        return values

    nodes, indices, faces, edges, points, vertices = counts
    return {"magic": magic, "version": version, "counts": counts, "deflections": deflections,
            "faces": view(3, "I", 3 * faces), "edges": view(4, "I", 4 * edges), "points": view(5, "f", 3 * points),
            "vertices": view(6, "f", 4 * vertices), "positions": view(0, "f", 3 * nodes), "normals": view(1, "f", 3 * nodes),
            "indices": view(2, "I", indices)}


# The bars a part's triangles are held to where two builds' meshes are not byte-identical. The two builds of OCCT
# differ in the last bits of their floats, so BRepMesh can lay a face's interior otherwise (another order, now and
# then a node more or less) while every face's outline comes from the same edge discretization.
#   - A position is held within POINT_REL of its magnitude, at least POINT mm: a float32's spacing is 1.2e-7 of a
#     value (1.5e-5 mm at 128 mm), so a last bit apart on a large part passes and a node moved a hundredth of a
#     millimetre on it does not (tools/compare.py --bars).
#   - A normal is held within NORMAL radians of the other's at the same node.
#   - Per face: its outline (the edges of its triangles used once) the same; its area within AREA of itself (an
#     interior node moved within the deflection changes it by much less; 1e-6 was the worst measured); its triangle
#     count within COUNT of itself or two triangles; every node of each matched by one of the other's, as many as that
#     count lets aside; its orientation: how many of its triangles wind with its nodes' normals, the same within the
#     count (a face turned over winds against them all, which a part's volume says nothing of in an open shell).
#   - Per part: the bounds of its nodes, and the volume its triangles enclose within AREA (of the largest).
POINT, POINT_REL, NORMAL, AREA, COUNT = 1e-5, 1e-6, 1e-4, 1e-5, 0.01


def _tol(p) -> float:
    return max(POINT, POINT_REL * max(abs(x) for x in p))


def _point(m: dict, node: int) -> tuple[float, float, float]:
    pos = m["positions"]
    return pos[3 * node], pos[3 * node + 1], pos[3 * node + 2]


def _normal(m: dict, node: int) -> tuple[float, float, float]:
    n = m["normals"]
    return n[3 * node], n[3 * node + 1], n[3 * node + 2]


def _angle(u, v) -> float:
    """The angle between two normals; pi where either is no finite vector (a NaN never passes: min() and max()
    would hand NaN on as their other argument)."""
    if not all(math.isfinite(x) for x in (*u, *v)):
        return math.pi
    dot = sum(a * b for a, b in zip(u, v))
    nu, nv = math.sqrt(sum(a * a for a in u)), math.sqrt(sum(b * b for b in v))
    if nu == 0 or nv == 0:
        return 0.0 if nu == nv else math.pi
    return math.acos(max(-1.0, min(1.0, dot / (nu * nv))))


def _faces(m: dict) -> dict[int, dict]:
    """Each face's triangles' count, area, nodes (point -> normal), outline and how many wind with its normals."""
    found = {}
    idx, rows = m["indices"], m["faces"]
    for at in range(0, len(rows), 3):
        ordinal, first, count = rows[at], rows[at + 1], rows[at + 2]
        area, edges, nodes, winding = 0.0, {}, {}, 0
        for k in range(first, first + count, 3):
            corners = [idx[k + j] for j in range(3)]
            a, b, c = (_point(m, n) for n in corners)
            u = [b[j] - a[j] for j in range(3)]
            v = [c[j] - a[j] for j in range(3)]
            cross = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            area += 0.5 * math.sqrt(sum(x * x for x in cross))
            normal = [sum(_normal(m, n)[j] for n in corners) for j in range(3)]
            if sum(cross[j] * normal[j] for j in range(3)) > 0:
                winding += 1
            for edge in ((a, b), (b, c), (c, a)):
                key = tuple(sorted(edge))
                edges[key] = edges.get(key, 0) + 1
            for n, p in zip(corners, (a, b, c)):
                nodes[p] = _normal(m, n)
        found[ordinal] = {"triangles": count // 3, "area": area, "nodes": nodes, "winding": winding,
                          "outline": {edge for edge, uses in edges.items() if uses == 1}}
    return found


def _match(p, ranked: list):
    """The point of ``ranked`` (sorted) within the bar of ``p`` on every axis, or None."""
    tol = _tol(p)
    at = bisect.bisect_left(ranked, (p[0] - tol,))
    while at < len(ranked) and ranked[at][0] <= p[0] + tol:
        if all(abs(ranked[at][j] - p[j]) <= tol for j in range(3)):
            return ranked[at]
        at += 1
    return None


def _unmatched(points, others, normals=None) -> tuple[int, int]:
    """How many of ``points`` have no point of ``others`` within the bar, and how many matched ones have a normal
    past NORMAL of the other's (``points`` and ``others`` as point -> normal where ``normals``)."""
    ranked = sorted(others)
    missing = turned = 0
    for p in points:
        q = p if p in others else _match(p, ranked)
        if q is None:
            missing += 1
        elif normals and _angle(points[p], others[q]) > NORMAL:
            turned += 1
    return missing, turned


def _same_outline(one: set, other: set) -> bool:
    if one == other:
        return True
    if len(one) != len(other):
        return False
    ends = lambda edges: {p for edge in edges for p in edge}  # noqa: E731
    return _unmatched(ends(one), ends(other))[0] == 0 and _unmatched(ends(other), ends(one))[0] == 0


def _volume(m: dict) -> float:
    """The volume the triangles enclose, taken about the middle of their bounds: about the origin, a part far from it
    would weigh a crack a last bit wide (each face's nodes are its own) by its distance."""
    idx, total = m["indices"], 0.0
    box = _bounds(_point(m, n) for n in range(m["counts"][0]))
    middle = [(box[j] + box[j + 3]) / 2 for j in range(3)] if box else [0.0, 0.0, 0.0]
    for k in range(0, len(idx), 3):
        a, b, c = ([p - o for p, o in zip(_point(m, idx[k + j]), middle)] for j in range(3))
        total += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                  + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
    return total


def _bounds(points) -> list[float]:
    points = list(points)
    if not points:
        return []
    return [min(p[j] for p in points) for j in range(3)] + [max(p[j] for p in points) for j in range(3)]


def _close_points(x, y) -> bool:
    return all(abs(p - q) <= max(POINT, POINT_REL * max(abs(p), abs(q))) for p, q in zip(x, y))


def compare_mesh(ref: bytes, out: bytes) -> tuple[bool, str]:
    a, b = mesh(ref), mesh(out)
    notes, ok = [], True
    if (a["magic"], a["version"], a["deflections"]) != (b["magic"], b["version"], b["deflections"]):
        ok = False
        notes.append(f"header {a['deflections']} != {b['deflections']}")
    fa, fb = a["faces"], b["faces"]
    if list(fa[0::3]) != list(fb[0::3]):
        ok = False
        notes.append("face ordinals differ")
    if a["edges"] != b["edges"]:
        ok = False
        notes.append("edge table differs")
    for name in ("points", "vertices"):
        x, y = a[name], b[name]
        if len(x) != len(y):
            ok = False
            notes.append(f"{name}: {len(x)} != {len(y)}")
        elif not _close_points(x, y):
            ok = False
            notes.append(f"{name} differ past the bar")
    same_triangles = a["indices"] == b["indices"] and a["positions"] == b["positions"]
    if same_triangles and a["normals"] != b["normals"]:
        turned = sum(1 for n in range(a["counts"][0]) if _angle(_normal(a, n), _normal(b, n)) > NORMAL)
        if turned:
            ok = False
            notes.append(f"{turned} normals turned past {NORMAL} rad")
    if not same_triangles and ok:
        faces_a, faces_b = _faces(a), _faces(b)
        for ordinal, one in faces_a.items():
            other = faces_b.get(ordinal)
            if other is None:
                continue
            allowed = max(2, round(COUNT * max(one["triangles"], other["triangles"])))
            why = []
            if abs(one["triangles"] - other["triangles"]) > allowed:
                why.append(f"triangles {one['triangles']} != {other['triangles']}")
            if not close(one["area"], other["area"], AREA, 1e-12):
                why.append(f"area {one['area']:.9g} != {other['area']:.9g}")
            if not _same_outline(one["outline"], other["outline"]):
                why.append("outline differs")
            missing, turned = _unmatched(one["nodes"], other["nodes"], normals=True)
            back, _ = _unmatched(other["nodes"], one["nodes"])
            if missing > allowed or back > allowed:
                why.append("nodes differ")
            if turned:
                why.append(f"{turned} normals turned")
            if abs(one["winding"] - other["winding"]) > allowed:
                why.append(f"orientation: {one['winding']} of {one['triangles']} triangles wind with the normals, "
                           f"{other['winding']} of {other['triangles']}")
            if why:
                ok = False
                notes.append(f"face {ordinal}: {', '.join(why)}")
                if len(notes) > 6:
                    break
        nodes_a = [_point(a, n) for n in range(a["counts"][0])]
        nodes_b = [_point(b, n) for n in range(b["counts"][0])]
        if not _close_points(_bounds(nodes_a), _bounds(nodes_b)):
            ok = False
            notes.append(f"bounds {_bounds(nodes_a)} != {_bounds(nodes_b)}")
        va, vb = _volume(a), _volume(b)
        if not close(va, vb, AREA, 1e-9):
            ok = False
            notes.append(f"volume {va:.9g} != {vb:.9g}")
    notes.append(f"nodes {a['counts'][0]}/{b['counts'][0]} indices {a['counts'][1]}/{b['counts'][1]}"
                 + (" (identical)" if same_triangles else " (another triangulation, within the bars)" if ok else ""))
    return ok, "; ".join(notes)


def check_bars(data: bytes) -> list[str]:
    """The bars held to a real part's mesh (an XBM2 buffer, a large part's best): each change below must pass or fail
    as named. What fails to is returned."""
    def changed(edit) -> bytes:
        m = bytearray(data)
        magic, version, *rest = HEADER.unpack_from(data)
        offsets = rest[6:13]
        edit(m, offsets, rest[:6])
        return bytes(m)

    def node_at(m, offsets, node):  # its x
        return offsets[0] + 12 * node

    def far_node(offsets, counts):
        pos = mesh(data)["positions"]
        return max(range(counts[0]), key=lambda n: abs(pos[3 * n]))

    def ulp(m, offsets, counts):
        at = node_at(m, offsets, far_node(offsets, counts))
        bits = struct.unpack_from("<I", m, at)[0]
        struct.pack_into("<I", m, at, bits + 1)

    def moved(m, offsets, counts):
        at = node_at(m, offsets, far_node(offsets, counts))
        struct.pack_into("<f", m, at, struct.unpack_from("<f", m, at)[0] + 0.01)

    def normals_up(m, offsets, counts):
        for n in range(counts[0]):
            struct.pack_into("<3f", m, offsets[1] + 12 * n, 0.0, 0.0, 1.0)

    def normal_nan(m, offsets, counts):
        struct.pack_into("<f", m, offsets[1], float("nan"))

    def point_nan(m, offsets, counts):
        struct.pack_into("<f", m, node_at(m, offsets, far_node(offsets, counts)), float("nan"))

    def turned_over(m, offsets, counts):
        faces = mesh(data)["faces"]
        first, count = faces[1], faces[2]
        for k in range(first, first + count, 3):
            at = offsets[2] + 4 * k
            i, j = struct.unpack_from("<2I", m, at + 4)
            struct.pack_into("<2I", m, at + 4, j, i)

    largest = max(abs(x) for x in mesh(data)["positions"])
    wrong = [] if largest >= 128 else [f"the part reaches {largest:g} mm: a large part (past 128 mm) is wanted"]
    for name, edit, passes in (("one last bit", ulp, True), ("a node moved 0.01 mm", moved, False),
                               ("every normal (0, 0, 1)", normals_up, False), ("a normal NaN", normal_nan, False),
                               ("a position NaN", point_nan, False), ("a face turned over", turned_over, False)):
        ok, note = compare_mesh(data, changed(edit))
        if ok != passes:
            wrong.append(f"{name}: {'passes' if ok else 'fails'} ({note})")
    return wrong


def _triangles_of_export(format: str, data: bytes) -> list[tuple[str, list]]:
    """A meshed export's meshes, each (name, its triangles as point triples): an STL's one, a 3MF's objects, a
    GLB's primitives (its accessors read, no node transform applied)."""
    if format == "stl":
        count = struct.unpack_from("<I", data, 80)[0]
        triangles = [struct.unpack_from("<9f", data, 84 + 50 * k + 12) for k in range(count)]
        return [("stl", [(t[0:3], t[3:6], t[6:9]) for t in triangles])]
    if format == "threemf":
        root = ET.fromstring(zipfile.ZipFile(io.BytesIO(data)).read("3D/3dmodel.model"))
        found = []
        for obj in root.iter():
            if not obj.tag.endswith("}object"):
                continue
            vertices = [tuple(float(v.get(axis)) for axis in "xyz") for v in obj.iter() if v.tag.endswith("}vertex")]
            triangles = [tuple(vertices[int(t.get(k))] for k in ("v1", "v2", "v3"))
                         for t in obj.iter() if t.tag.endswith("}triangle")]
            found.append((obj.get("id"), triangles))
        return found
    # glb
    length = struct.unpack_from("<I", data, 12)[0]
    gltf = json.loads(data[20:20 + length])
    binary = data[20 + length + 8:]
    views, accessors = gltf.get("bufferViews", []), gltf.get("accessors", [])

    def read(index: int, width: int) -> list:
        accessor = accessors[index]
        view = views[accessor["bufferView"]]
        at = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        code = {5126: "f", 5125: "I", 5123: "H", 5121: "B"}[accessor["componentType"]]
        size = struct.calcsize("<" + code)
        stride = view.get("byteStride") or size * width
        return [struct.unpack_from(f"<{width}{code}", binary, at + n * stride) for n in range(accessor["count"])]

    found = []
    for m, item in enumerate(gltf.get("meshes", [])):
        for p, primitive in enumerate(item.get("primitives", [])):
            if primitive.get("mode", 4) != 4 or "POSITION" not in primitive.get("attributes", {}):
                continue
            positions = read(primitive["attributes"]["POSITION"], 3)
            order = [i[0] for i in read(primitive["indices"], 1)] if "indices" in primitive else list(range(len(positions)))
            found.append((f"{item.get('name', m)}/{p}", [tuple(positions[order[k + j]] for j in range(3))
                                                         for k in range(0, len(order) - 2, 3)]))
    return found


def _area(triangles: list) -> float:
    total = 0.0
    for a, b, c in triangles:
        u = [b[j] - a[j] for j in range(3)]
        v = [c[j] - a[j] for j in range(3)]
        total += 0.5 * math.sqrt((u[1] * v[2] - u[2] * v[1]) ** 2 + (u[2] * v[0] - u[0] * v[2]) ** 2
                                 + (u[0] * v[1] - u[1] * v[0]) ** 2)
    return total


def same_export(format: str, a: bytes, b: bytes, exact: bool) -> str:
    """"identical"; "same shape": a meshed export whose bytes differ as its meshes can (another triangulation within
    the bars: per mesh, triangle count within COUNT or two, the bounds of its points within POINT, its area within
    AREA); or "differ". A STEP, and anything held exactly, is identical or differs."""
    if a == b:
        return "identical"
    if exact or format == "step":
        return "differ"
    try:
        one, other = _triangles_of_export(format, a), _triangles_of_export(format, b)
    except (ValueError, KeyError, IndexError, struct.error, ET.ParseError, zipfile.BadZipFile):
        return "differ"
    if [name for name, _ in one] != [name for name, _ in other]:
        return "differ"
    for (_, x), (_, y) in zip(one, other):
        if abs(len(x) - len(y)) > max(2, round(COUNT * max(len(x), len(y)))):
            return "differ"
        bx = _bounds(p for t in x for p in t)
        by = _bounds(p for t in y for p in t)
        if len(bx) != len(by) or not _close_points(bx, by):
            return "differ"
        if not close(_area(x), _area(y), AREA, 1e-12):
            return "differ"
    return "same shape"


def compare(ref: Path, out: Path, exact: bool = False, libm: bool = False) -> dict:
    report = {"model": ref.name}
    sa, sb = json.loads((ref / "structure.json").read_bytes()), json.loads((out / "structure.json").read_bytes())
    found = diff(sa, sb, 0, 0, ordered=False) if libm else diff(sa, sb, 1e-12, 1e-9, ordered=False)
    report["structure"] = "ok" if not found else found
    if not exact and (ref / "structure.json").read_bytes() != (out / "structure.json").read_bytes():
        report["structure"] = "ok, but not the same bytes" if not found else found
    shape, meshes, elements, measures = [], [], [], []
    for part in sorted((ref / "parts").iterdir(), key=lambda p: int(p.name)):
        other = out / "parts" / part.name
        if (part / "shape.bin").read_bytes() != (other / "shape.bin").read_bytes():
            shape.append(part.name)
        ok, note = compare_mesh((part / "mesh.xbm").read_bytes(), (other / "mesh.xbm").read_bytes())
        meshes.append((part.name, ok, note))
        for name in ("elements.json", "unmeshed.json"):
            found = diff(json.loads((part / name).read_bytes()), json.loads((other / name).read_bytes()), 1e-6, 1e-9)
            if found:
                elements.append((part.name, name, found))
        # A measure's numbers within 1e-9 of themselves, but its box within the positional bar: a box is the union of
        # its faces', which OCCT widens by a tolerance (1e-7 mm) where it bounds a curve by its poles, and two builds
        # a last bit apart can widen one edge and not the other (measured: a flywheel's top, 12.0000001 and 12.0).
        ma, mb = json.loads((part / "measure.json").read_bytes()), json.loads((other / "measure.json").read_bytes())
        box_a = ma.pop("box", None) if isinstance(ma, dict) else None
        box_b = mb.pop("box", None) if isinstance(mb, dict) else None
        found = diff(ma, mb, 1e-9, 1e-12)
        if (box_a is None) != (box_b is None):
            found.append(f"/box: {box_a} != {box_b}")
        elif box_a is not None:
            corners_a = [*box_a.get("min", []), *box_a.get("max", [])]
            corners_b = [*box_b.get("min", []), *box_b.get("max", [])]
            if len(corners_a) != len(corners_b) or not _close_points(corners_a, corners_b):
                found.append(f"/box: {box_a} != {box_b}")
        if found:
            measures.append((part.name, found))
    report["shape_bytes"] = "identical" if not shape else f"differ in parts {shape[:10]}"
    if libm:
        report["shape_bytes_apart"] = len(shape)
    bad = [m for m in meshes if not m[1]]
    triangulated = [m for m in meshes if "identical" not in m[2]]
    report["mesh"] = {"parts": len(meshes), "failing": bad[:5], "other_triangles": len(triangulated)}
    report["elements"] = "ok" if not elements else elements[:5]
    report["measure"] = "ok" if not measures else measures[:5]
    if exact:
        names = tuple(f"parts/{part.name}/{name}" for part in (ref / "parts").iterdir()
                      for name in ("shape.bin", "mesh.xbm", "unmeshed.json", "elements.json", "measure.json"))
        differ = [name for name in names if (ref / name).read_bytes() != (out / name).read_bytes()]
        if sa != sb:
            differ.append("structure.json")
        report["bytes"] = "identical" if not differ else f"differ: {sorted(differ)[:6]} ({len(differ)} files)"
    if (ref / "exports").is_dir() and (out / "exports").is_dir():
        report["exports"] = {path.name: same_export(path.name, path.read_bytes(), (out / "exports" / path.name).read_bytes(),
                                                    exact) if (out / "exports" / path.name).exists() else "differ"
                             for path in sorted((ref / "exports").iterdir())}
    report["ok"] = (report["structure"] == "ok" and (libm or report["shape_bytes"] == "identical") and not bad
                    and report["elements"] == "ok" and report["measure"] == "ok"
                    and report.get("bytes", "identical") == "identical"
                    and all(v != "differ" for v in report.get("exports", {}).values()))
    return report


if __name__ == "__main__":
    argv = sys.argv[1:]
    if argv[:1] == ["--bars"]:
        wrong = check_bars(Path(argv[1]).read_bytes())
        for line in wrong:
            print(line, file=sys.stderr)
        print("the bars hold" if not wrong else "the bars do not hold")
        sys.exit(1 if wrong else 0)
    exact, libm = "--exact" in argv, "--libm" in argv
    argv = [arg for arg in argv if arg not in ("--exact", "--libm")]
    ref_root, out_root = Path(argv[0]), Path(argv[1])
    names = argv[2:] or sorted(p.name for p in out_root.iterdir() if (p / "structure.json").exists())
    failed = []
    for name in names:
        report = compare(ref_root / name, out_root / name, exact, libm)
        print(json.dumps(report), flush=True)
        if not report["ok"]:
            failed.append(name)
    if failed:
        print(f"{len(failed)} of {len(names)} models differ: {', '.join(failed)}", file=sys.stderr)
    sys.exit(1 if failed else 0)
