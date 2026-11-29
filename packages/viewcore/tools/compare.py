"""Quick parity check of the core's answers (tools/smoke.py's folder) against cad's (bench/reference.py's folder).

    python tools/compare.py [--exact | --libm] REF_DIR OUT_DIR [MODEL ...]

Per model, one line (JSON) of its checks, with the first differences found; the exit status is 1 where any check
fails. --exact holds every part's files byte-identical and the structure equal as JSON, key order aside: the native
build against cad's engine, which run the same OCCT. Without it, the parity bar: the structure equal (matrices within
1e-9); shape bytes identical; each mesh's header, face ordinals and edge table identical, edge points and vertices
within POINT, and where its triangles are not the same bytes, each face's triangles held to the bars below (an
interior laid otherwise is allowed, nothing else); elements and groups equal but floats within 1e-6 relative (1e-9
absolute near zero); measures' floats within 1e-9 relative. Where both folders hold a model's exports (exports/:
tools/smoke.py's and tools/dump.mjs's --exports; the lean module's hold no STEP), the STEP must be byte-identical and
each meshed one the same shape (same_export: its meshes parsed and held to the same bars); with --exact, each
byte-identical. The module and the native build run two builds of OCCT whose float arithmetic differs in its last
bits, so a mesh can hold the same triangles in another order, now and then a node more or less inside a face, and a
length differ in its last digit. --libm is for a STEP read by two builds whose C maths libraries differ (the
module's and the engine's or the native build's): OCCT's STEP transfer computes a value now and then (an angle
through acos, atan2) that two libraries round apart in its last bit, so a part's shape bytes may differ; they are
counted, not failed, and everything else is held as above, the structure exactly. The structure is compared whatever
the order of an object's keys. Standard library only.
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
            "vertices": view(6, "f", 4 * vertices), "positions": view(0, "f", 3 * nodes), "indices": view(2, "I", indices)}


# The bars a part's triangles are held to where two builds' meshes are not byte-identical. The two builds of OCCT
# differ in the last bits of their floats, so BRepMesh can lay a face's interior otherwise (another order, now and
# then a node more or less) while every face's outline comes from the same edge discretization, held identical above.
# So per face: its outline (the edges of its triangles used once) the same within POINT mm; its area within AREA of
# itself (an interior node moved within the deflection changes it by much less; 1e-6 was the worst measured); its
# triangle count within COUNT of itself or two triangles; every node of each within POINT of the other's nodes but
# for as many as that count lets differ. Per part: the bounds of its nodes within POINT, and the volume its triangles
# enclose within AREA (as a fraction of the largest).
POINT, AREA, COUNT = 1e-5, 1e-5, 0.01


def _point(m: dict, node: int) -> tuple[float, float, float]:
    pos = m["positions"]
    return pos[3 * node], pos[3 * node + 1], pos[3 * node + 2]


def _faces(m: dict) -> dict[int, dict]:
    """Each face's triangles' count, area, nodes and outline (a part's mesh, mesh())."""
    found = {}
    idx, rows = m["indices"], m["faces"]
    for at in range(0, len(rows), 3):
        ordinal, first, count = rows[at], rows[at + 1], rows[at + 2]
        area, edges, nodes = 0.0, {}, set()
        for k in range(first, first + count, 3):
            a, b, c = (_point(m, idx[k + j]) for j in range(3))
            u = [b[j] - a[j] for j in range(3)]
            v = [c[j] - a[j] for j in range(3)]
            area += 0.5 * math.sqrt((u[1] * v[2] - u[2] * v[1]) ** 2 + (u[2] * v[0] - u[0] * v[2]) ** 2
                                    + (u[0] * v[1] - u[1] * v[0]) ** 2)
            for edge in ((a, b), (b, c), (c, a)):
                key = tuple(sorted(edge))
                edges[key] = edges.get(key, 0) + 1
            nodes.update((a, b, c))
        found[ordinal] = {"triangles": count // 3, "area": area, "nodes": nodes,
                          "outline": {edge for edge, uses in edges.items() if uses == 1}}
    return found


def _unmatched(points: set, others: set, tol: float) -> int:
    """How many of ``points`` have no point of ``others`` within ``tol`` on every axis."""
    if points == others:
        return 0
    ranked = sorted(others)
    missing = 0
    for p in points:
        at = bisect.bisect_left(ranked, (p[0] - tol,))
        while at < len(ranked) and ranked[at][0] <= p[0] + tol:
            if all(abs(ranked[at][j] - p[j]) <= tol for j in range(3)):
                break
            at += 1
        else:
            missing += 1
    return missing


def _same_outline(one: set, other: set, tol: float) -> bool:
    if one == other:
        return True
    if len(one) != len(other):
        return False
    ends = lambda edges: {p for edge in edges for p in edge}  # noqa: E731
    return _unmatched(ends(one), ends(other), tol) == 0 and _unmatched(ends(other), ends(one), tol) == 0


def _volume(m: dict) -> float:
    idx, total = m["indices"], 0.0
    for k in range(0, len(idx), 3):
        a, b, c = (_point(m, idx[k + j]) for j in range(3))
        total += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                  + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
    return total


def _bounds(points) -> list[float]:
    points = list(points)
    if not points:
        return []
    return [min(p[j] for p in points) for j in range(3)] + [max(p[j] for p in points) for j in range(3)]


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
            continue
        worst = max((abs(p - q) for p, q in zip(x, y)), default=0.0)
        if worst > POINT:
            ok = False
            notes.append(f"{name} differ by up to {worst:g}")
    same_triangles = a["positions"] == b["positions"] and a["indices"] == b["indices"]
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
            if not _same_outline(one["outline"], other["outline"], POINT):
                why.append("outline differs")
            if (_unmatched(one["nodes"], other["nodes"], POINT) > allowed
                    or _unmatched(other["nodes"], one["nodes"], POINT) > allowed):
                why.append("nodes differ")
            if why:
                ok = False
                notes.append(f"face {ordinal}: {', '.join(why)}")
                if len(notes) > 6:
                    break
        nodes_a = [_point(a, n) for n in range(a["counts"][0])]
        nodes_b = [_point(b, n) for n in range(b["counts"][0])]
        if any(abs(x - y) > POINT for x, y in zip(_bounds(nodes_a), _bounds(nodes_b))):
            ok = False
            notes.append(f"bounds {_bounds(nodes_a)} != {_bounds(nodes_b)}")
        va, vb = _volume(a), _volume(b)
        if not close(va, vb, AREA, 1e-9):
            ok = False
            notes.append(f"volume {va:.9g} != {vb:.9g}")
    notes.append(f"nodes {a['counts'][0]}/{b['counts'][0]} indices {a['counts'][1]}/{b['counts'][1]}"
                 + (" (identical)" if same_triangles else " (another triangulation, within the bars)" if ok else ""))
    return ok, "; ".join(notes)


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
        if len(bx) != len(by) or any(abs(p - q) > POINT * max(1.0, abs(p)) for p, q in zip(bx, by)):
            return "differ"
        if not close(_area(x), _area(y), AREA, 1e-12):
            return "differ"
    return "same shape"


def compare(ref: Path, out: Path, exact: bool = False, libm: bool = False) -> dict:
    report = {"model": ref.name}
    sa, sb = json.loads((ref / "structure.json").read_bytes()), json.loads((out / "structure.json").read_bytes())
    found = diff(sa, sb, 0, 0, ordered=False) if libm else diff(sa, sb, 1e-12, 1e-9, ordered=False)
    report["structure"] = "ok" if not found else found
    shape, meshes, elements, measures = [], [], [], []
    for part in sorted((ref / "parts").iterdir(), key=lambda p: int(p.name)):
        other = out / "parts" / part.name
        if (part / "shape.bin").read_bytes() != (other / "shape.bin").read_bytes():
            shape.append(part.name)
        ok, note = compare_mesh((part / "mesh.xbm").read_bytes(), (other / "mesh.xbm").read_bytes())
        meshes.append((part.name, ok, note))
        for name in ("elements.json", "groups.json"):
            found = diff(json.loads((part / name).read_bytes()), json.loads((other / name).read_bytes()), 1e-6, 1e-9)
            if found:
                elements.append((part.name, name, found))
        found = diff(json.loads((part / "measure.json").read_bytes()), json.loads((other / "measure.json").read_bytes()),
                     1e-9, 1e-12)
        if found:
            measures.append((part.name, found))
    report["shape_bytes"] = "identical" if not shape else f"differ in parts {shape[:10]}"
    if libm:
        report["shape_bytes_apart"] = len(shape)
    bad = [m for m in meshes if not m[1]]
    triangulated = [m for m in meshes if "identical" not in m[2]]
    report["mesh"] = {"parts": len(meshes), "failing": bad[:5], "other_triangles": len(triangulated)}
    report["elements_groups"] = "ok" if not elements else elements[:5]
    report["measure"] = "ok" if not measures else measures[:5]
    if exact:
        names = tuple(f"parts/{part.name}/{name}" for part in (ref / "parts").iterdir()
                      for name in ("shape.bin", "mesh.xbm", "elements.json", "groups.json", "measure.json"))
        differ = [name for name in names if (ref / name).read_bytes() != (out / name).read_bytes()]
        if sa != sb:
            differ.append("structure.json")
        report["bytes"] = "identical" if not differ else f"differ: {sorted(differ)[:6]} ({len(differ)} files)"
    if (ref / "exports").is_dir() and (out / "exports").is_dir():
        # The lean module writes no STEP: a STEP the other folder lacks is not looked for; any other export is.
        report["exports"] = {path.name: same_export(path.name, path.read_bytes(), (out / "exports" / path.name).read_bytes(),
                                                    exact) if (out / "exports" / path.name).exists() else "differ"
                             for path in sorted((ref / "exports").iterdir())
                             if path.name != "step" or (out / "exports" / "step").exists()}
    report["ok"] = (report["structure"] == "ok" and (libm or report["shape_bytes"] == "identical") and not bad
                    and report["elements_groups"] == "ok" and report["measure"] == "ok"
                    and report.get("bytes", "identical") == "identical"
                    and all(v != "differ" for v in report.get("exports", {}).values()))
    return report


if __name__ == "__main__":
    argv = sys.argv[1:]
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
