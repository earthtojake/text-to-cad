"""cad's Python conversion of a mesh file into another, the reference libcad's core is held to
(``cad._libcad.convert``; tests/python/packages/cad/engine/test_mesh_conversion.py): a mesh file read as a document of
its own kind -- triangles, with the parts, names, colours and placements its format carries -- and written by cad's
own STL, 3MF and GLB writers, as ``cad export`` wrote it before the core took it over.

    python meshes.py IN.stl|IN.3mf|IN.glb OUT.stl|OUT.3mf|OUT.glb   (with cad's environment)

An ``.stl`` is one part, its corners welded where they are the same point, its numbers millimetres; a ``.3mf`` its
objects placed by its build, their triangles' colours and display properties, its numbers in its declared unit made
millimetres; a ``.glb`` its scene's mesh nodes placed as the viewer places them (glTF's Y-up metres as Z-up
millimetres), a mesh a part and its primitives' materials its looks (cad's ``formats/gltf.py``). Each reader is numpy
and the standard library alone.

The document is the structure a B-rep document's is (``document.Loaded.structure``: prototypes, instances, a tree),
each prototype's mesh held beside it (``Source.meshes``) in place of a shape to tessellate, so the GLB, STL and 3MF
writers write it as they write any document."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from cad._engine.arithmetic import matmul, norm
from cad._engine.document import material_color, material_from_json
from cad._engine.export.mesh import DEFAULT_COLOR
from cad._engine.formats.gltf import (
    _COMPRESSED,
    _Z_UP,
    GltfError,
    _accessor,
    _buffers,
    _chunks,
    _local,
    _triangles,
    material_of,
)
from cad._engine.ids import stamp
from cad._engine.mesh_format import Mesh

__all__ = ["convert", "read"]

_KINDS = {".stl": "stl", ".3mf": "threemf", ".glb": "glb"}


def mesh_of(points: Any, triangles: Any, faces: Any = None, normals: Any = None) -> Mesh:
    """A part's buffer from a mesh file's numbers: ``points`` (V, 3) millimetres, ``triangles``
    (M, 3), each triangle's face ordinal (from 1; one face when None) and ``normals`` (V, 3) or
    None (a format that carries none). Its triangles are ordered by face, a face a range of them."""
    triangles = np.asarray(triangles, np.int64).reshape(-1, 3)
    ordinals = np.ones(len(triangles), np.int64) if faces is None else np.asarray(faces, np.int64).reshape(-1)
    order = np.argsort(ordinals, kind="stable")
    triangles, ordinals = triangles[order], ordinals[order]
    present, first, counts = np.unique(ordinals, return_index=True, return_counts=True)
    table = np.stack([present, first * 3, counts * 3], 1).astype(np.uint32) if len(present) \
        else np.array([[1, 0, 0]], np.uint32)
    shading = None
    if normals is not None:
        shading = np.asarray(normals, np.float64).reshape(-1, 3)
        length = norm(shading)[:, None]
        shading = np.where(length > 1e-12, shading / np.where(length > 1e-12, length, 1), (0.0, 0.0, 1.0))
        shading = shading.astype(np.float32)
    return Mesh(np.asarray(points, np.float64).reshape(-1, 3).astype(np.float32), shading,
                triangles.astype(np.uint32).reshape(-1), table, np.zeros((0, 4), np.uint32),
                np.zeros((0, 3), np.float32), np.zeros((0, 4), np.float32))


def _column_major(matrix: Any) -> list[float]:
    return [float(value) for value in np.asarray(matrix, float).T.reshape(-1)]


def _prototype(index: int, name: str, mesh: Mesh, color: Any, face_colors: dict[int, Any], material: Any,
               face_materials: dict[int, Any]) -> dict[str, Any]:
    key = f"mesh-{index}-{hashlib.blake2b(mesh.positions.tobytes() + mesh.indices.tobytes(), digest_size=10).hexdigest()}"
    return {"index": index, "key": key, "name": name, "color": None if color is None else [float(c) for c in color],
            "faceNames": {}, "edgeNames": {}, "vertexNames": {},
            "faceColors": {str(ordinal): [float(c) for c in rgba] for ordinal, rgba in sorted(face_colors.items())},
            "material": material,
            "faceMaterials": {str(ordinal): value for ordinal, value in sorted(face_materials.items())}}


def _stl(path: Path) -> tuple[list[tuple], list[tuple], dict[str, Any]]:
    from cad._engine.formats.stl import read_stl
    from cad._engine.reader import _welded

    points, triangles = _welded(read_stl(path))
    part = (path.stem, mesh_of(points, triangles), None, {}, None, {})
    return [part], [(0, np.eye(4), f"{path.stem}/{path.stem}")], {"name": path.stem, "prototype": 0, "instance": 0}


def _threemf(path: Path) -> tuple[list[tuple], list[tuple], dict[str, Any]]:
    from cad._engine.formats.meshes import build_of, painted
    from cad._engine.formats.threemf import read_3mf

    model = read_3mf(path)
    parts = []
    for part in model.parts:
        faces, color, face_colors, material, face_materials = painted(len(part.triangles), part.paints, model.paints)
        parts.append((part.name, mesh_of(np.asarray(part.points, np.float64) * model.unit, part.triangles, faces),
                      color, face_colors, material, face_materials))
    placed, tree = build_of(path, model)
    return parts, [(item.part, item.matrix, item.path) for item in placed], tree


def _look_color(value: dict | None) -> tuple:
    """A look's linear RGBA: its material JSON's PBR colour (sRGB) back to linear, its opacity (1
    where it has none) -- without ``bd_materials``, for a mesh file read where it is not installed,
    the colour straight from the JSON the round trip above would rebuild."""
    from cad._engine.colors import srgb_to_linear

    try:
        return material_color(material_from_json(value))
    except ModuleNotFoundError:
        values = (value or {}).get("pbr", {}).get("values") or {}
        color = values.get("color") or (0.8, 0.8, 0.8)
        return (*[round(srgb_to_linear(c), 6) for c in color],
                values.get("opacity") if values.get("opacity") is not None else 1.0)


# --- a GLB's parts and placements (what cad's formats/gltf.py read_gltf read) --------------------------------------

# glTF's metres as millimetres: the viewer's ``GLB_CAD_UNIT_SCALE``.
_MILLIMETRES = np.diag([1000.0, 1000.0, 1000.0, 1.0])


@dataclass
class GltfPart:
    """A glTF mesh: its name, its points (millimetres, once read), triangles (M, 3), normals (or
    None), each triangle's face (its primitive, from 1) and each face's material (None: none)."""

    name: str
    points: np.ndarray
    triangles: np.ndarray
    normals: np.ndarray | None
    faces: np.ndarray
    materials: list[dict[str, Any] | None] = field(default_factory=list)


@dataclass
class Read:
    """A GLB: its parts, and each placement of one -- (part, 4x4 in millimetres acting on columns,
    the node's name)."""

    parts: list[GltfPart]
    placed: list[tuple[int, np.ndarray, str]]



def _determinant(matrix: np.ndarray) -> float:
    """The determinant of a 4x4's upper 3x3, by cofactors along its first row: a plain product and sum, the same on
    every computer (``arithmetic``), where LAPACK's is its CPU's."""
    (a, b, c), (d, e, f), (g, h, i) = (row[:3] for row in np.asarray(matrix, float)[:3].tolist())
    return a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)



def read_gltf(path: Path) -> Read:
    """The GLB at ``path`` (see the module docstring)."""
    path = Path(path)
    gltf, binary = _chunks(path)
    compressed = [name for name in gltf.get("extensionsUsed") or [] if name in _COMPRESSED]
    if compressed:
        raise GltfError(f"{path.name} is compressed ({', '.join(compressed)}): its numbers are not read")
    try:
        return _read(path, gltf, _buffers(path, gltf, binary))
    except GltfError:
        raise
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise GltfError(f"{path.name}: its glTF does not read ({type(error).__name__}: {error})") from None


def _read(path: Path, gltf: dict[str, Any], buffers: list[bytes]) -> Read:
    nodes = gltf.get("nodes") or []
    meshes = gltf.get("meshes") or []
    materials = [material_of(entry or {}) for entry in gltf.get("materials") or []]
    z_up = any(str(((node or {}).get("extras") or {}).get("cadUpAxis") or "").lower() == "z" for node in nodes)
    frame = _MILLIMETRES if z_up else matmul(_Z_UP, _MILLIMETRES)
    scenes = gltf.get("scenes") or []
    if scenes:
        roots = list((scenes[int(gltf.get("scene", 0))] or {}).get("nodes") or [])
    else:
        children = {child for node in nodes for child in (node or {}).get("children") or []}
        roots = [index for index in range(len(nodes)) if index not in children]
    part_of: dict[int, int] = {}  # mesh index -> part
    parts: list[GltfPart] = []
    placed: list[tuple[int, np.ndarray, str]] = []

    def part(index: int) -> int:
        if index in part_of:
            return part_of[index]
        mesh = meshes[index] or {}
        points, normals, triangles, faces, looks = [], [], [], [], []
        shared: dict[tuple, tuple[int, int]] = {}  # (POSITION, NORMAL) accessors -> (first vertex, count)
        base = 0
        for primitive in mesh.get("primitives") or []:
            mode = int(primitive.get("mode", 4))
            attributes = primitive.get("attributes") or {}
            if mode not in (4, 5, 6) or "POSITION" not in attributes:
                continue
            key = (attributes["POSITION"], attributes.get("NORMAL"))
            if key not in shared:
                found = _accessor(gltf, buffers, attributes["POSITION"])
                shared[key] = (base, len(found))
                points.append(found)
                normals.append(None if key[1] is None else _accessor(gltf, buffers, key[1]))
                base += len(found)
            first, count = shared[key]
            corners = _accessor(gltf, buffers, primitive["indices"]).reshape(-1) if "indices" in primitive \
                else np.arange(count, dtype=np.int64)
            rows = _triangles(mode, corners)
            if len(rows) and (rows.min() < 0 or rows.max() >= count):
                raise GltfError(f"{path.name}: mesh {index} has a triangle naming a vertex it lacks")
            looks.append(materials[primitive["material"]] if "material" in primitive else None)
            triangles.append(rows + first)
            faces.append(np.full(len(rows), len(looks), np.int64))
        parts.append(GltfPart(str(mesh.get("name") or "") or f"mesh{index + 1}",
                          np.concatenate(points) if points else np.zeros((0, 3)),
                          np.concatenate(triangles) if triangles else np.zeros((0, 3), np.int64),
                          np.concatenate(normals) if normals and all(item is not None for item in normals) else None,
                          np.concatenate(faces) if faces else np.zeros(0, np.int64), looks))
        part_of[index] = len(parts) - 1
        return part_of[index]

    # A node listed by several parents (or one parent several times) is placed once for each, so
    # a small file can name an exponential tree: bounded as a document's assembly is.
    from cad._engine.document import MAX_ASSEMBLY_DEPTH, MAX_OCCURRENCES

    visited = 0

    def visit(index: int, parent: np.ndarray, trail: tuple[int, ...]) -> None:
        nonlocal visited
        if index in trail:
            raise GltfError(f"{path.name}: node {index} holds itself")
        if len(trail) >= MAX_ASSEMBLY_DEPTH:
            raise GltfError(f"{path.name}: its node tree is deeper than {MAX_ASSEMBLY_DEPTH} levels")
        visited += 1
        if visited > MAX_OCCURRENCES:
            raise GltfError(f"{path.name}: its node tree names more than {MAX_OCCURRENCES} occurrences")
        node = nodes[index] or {}
        world = matmul(parent, _local(node))
        if "mesh" in node:
            mesh = int(node["mesh"])
            name = str(node.get("name") or "") or str((meshes[mesh] or {}).get("name") or "") or f"node{index}"
            placed.append((part(mesh), world, name))
        for child in node.get("children") or []:
            visit(int(child), world, (*trail, index))

    for root in roots:
        visit(int(root), frame, ())
    # Each part's scale, when every placement of it shares one: moved into its points.
    scales: dict[int, float] = {}
    for index, matrix, _name in placed:
        scale = float(np.cbrt(abs(_determinant(matrix)))) or 1.0
        held = scales.get(index, scale)
        scales[index] = scale if math.isclose(held, scale, rel_tol=1e-9) else math.nan
    rigid = []
    for index, matrix, name in placed:
        matrix = matrix.copy()
        if not math.isnan(scales[index]):
            matrix[:3, :3] /= scales[index]
        rigid.append((index, matrix, name))
    for index, scale in scales.items():
        if not math.isnan(scale):
            parts[index].points = parts[index].points * scale
    return Read(parts, rigid)


def _glb(path: Path) -> tuple[list[tuple], list[tuple], dict[str, Any]]:
    read = read_gltf(path)
    parts = []
    for part in read.parts:
        looks = part.materials
        if len(looks) <= 1 or all(look == looks[0] for look in looks):
            # One look for every primitive: the part's own.
            own = looks[0] if looks else None
            parts.append((part.name, mesh_of(part.points, part.triangles, None, part.normals),
                          None if own is None else _look_color(own), {}, own, {}))
            continue
        # Several looks: the one most of its triangles wear is the part's own (of two alike, the first), and
        # each other primitive a painted face -- as the document the GLB was written from holds them, so what
        # is written from this names the part's look its default and no look that nothing wears.
        worn = np.bincount(np.asarray(part.faces, np.int64), minlength=len(looks) + 1)[1:]
        own = looks[int(np.argmax(worn))]
        face_colors = {at: DEFAULT_COLOR if look is None else _look_color(look)
                       for at, look in enumerate(looks, 1) if look != own}
        face_materials = {at: look for at, look in enumerate(looks, 1) if look is not None and look != own}
        parts.append((part.name, mesh_of(part.points, part.triangles, part.faces, part.normals),
                      None if own is None else _look_color(own), face_colors, own,
                      face_materials))
    placed = [(index, matrix, f"{path.stem}/{name}") for index, matrix, name in read.placed]
    leaves = [{"name": name, "prototype": index, "instance": at} for at, (index, _matrix, name) in enumerate(read.placed)]
    tree = leaves[0] if len(leaves) == 1 else {"name": path.stem, "children": leaves}
    return parts, placed, tree


def read(path: Any) -> Any:
    """The mesh file at ``path`` (``.stl``, ``.3mf``, ``.glb``) as an ``export.Source`` (see the
    module docstring). A file that does not read as its suffix says, or holds no triangle, is
    refused by name (``ExportRefused``)."""
    from cad._engine.export import ExportRefused, Source
    from cad._engine.formats.stl import StlError
    from cad._engine.formats.threemf import ThreeMfError

    path = Path(path)
    kind = _KINDS[path.suffix.lower()]
    if not path.is_file():
        raise ExportRefused(f"no mesh {path}")
    stat = path.stat()
    try:
        parts, placed, tree = {"stl": _stl, "threemf": _threemf, "glb": _glb}[kind](path)
    except (StlError, ThreeMfError, GltfError) as error:
        raise ExportRefused(str(error)) from None
    if not any(mesh.triangles for _name, mesh, *_look in parts):
        raise ExportRefused(f"{path.name} holds no triangles")
    prototypes = [_prototype(index, *part) for index, part in enumerate(parts)]
    instances = [{"prototype": part, "path": where, "matrix": _column_major(matrix), "color": None}
                 for part, matrix, where in placed]
    structure = {"name": path.stem, "path": str(path), "version": stamp(stat), "units": "mm",
                 "kind": kind, "prototypes": prototypes, "instances": instances, "tree": tree}
    meshes = {prototype["key"]: part[1] for prototype, part in zip(prototypes, parts)}
    return Source(structure, {}, live=False, path=path, meshes=meshes, mesh=kind)


def shaded(mesh: Any) -> Any:
    """A mesh with normals to draw by: its own, or -- a mesh from a format that carries none (an
    STL's, a 3MF's) -- the viewer's for such a mesh (``formats.buffer``: creased at 30 degrees up
    to 10,000 triangles, flat above), its corners drawn apart, three to a triangle. A face keeps
    its range of triangles."""
    if mesh.normals is not None:
        return mesh
    from cad._engine.formats.buffer import CREASED_MAX, _unit_normals, creased_normals
    from cad._engine.mesh_format import Mesh

    corners = np.asarray(mesh.positions, np.float64)[np.asarray(mesh.indices, np.int64)].reshape(-1, 3, 3)
    normals = creased_normals(corners) if len(corners) <= CREASED_MAX else np.repeat(_unit_normals(corners), 3, axis=0)
    lost = ~(norm(normals) > 1e-12)  # a triangle of no area points nowhere: up, say
    normals[lost] = (0.0, 0.0, 1.0)
    return Mesh(corners.reshape(-1, 3).astype(np.float32), normals.astype(np.float32),
                np.arange(len(corners) * 3, dtype=np.uint32), mesh.faces, mesh.edges, mesh.edge_points, mesh.vertices)


def convert(source: Any, destination: Any) -> int:
    """The mesh file at ``source`` written as ``destination``'s kind (its suffix), as ``cad export`` wrote it; the
    file's size. Refused (``ExportRefused``) as that export refused it."""
    from cad._engine.export import ExportRefused, refused, translate

    why = refused(source, destination)
    if why:
        raise ExportRefused(why)
    document = read(source)
    if Path(destination).suffix.lower() == ".glb":  # a GLB draws by normals: the viewer's where the file has none
        document.meshes = {key: shaded(mesh) for key, mesh in document.meshes.items()}
    return translate(document, None, destination)


if __name__ == "__main__":
    import sys

    print(convert(Path(sys.argv[1]), Path(sys.argv[2])))
