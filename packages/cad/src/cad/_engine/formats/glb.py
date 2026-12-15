"""A GLB read with numpy and Pillow alone, no kernel, as the stills hold it: its node tree as the
structure's tree, each mesh a part (one face per primitive), each placement an instance, each
primitive's material the structure's material and its base colour texture drawn on it. The
container, accessors and node transforms are ``gltf.py``'s.

- **Frame**: glTF's Y-up metres read as Z-up millimetres, as the viewer places a GLB
  (``glbMeshData.js``: Y up turned to Z up, times 1000); a file whose nodes declare
  ``extras.cadUpAxis: "z"`` is read Z up, as the viewer reads it. A placement is the product of
  the nodes' down the tree; the uniform scale a part's every placement shares is moved into the
  part's points, so its placements are rigid and its points millimetres. A length of the file --
  where ``display.clip.at`` stands -- is in glTF's metres, as the viewer reads one
  (``millimetresPerUnit`` 1000); the viewer's scene draws those metres as millimetres (core's
  ``lib/render/glbScene.js``), so a Quick Edit packet's camera, Measure's points and the ink are
  millimetres already (``millimetresPerSceneUnit`` 1).
- **Tree and paths**: a node with children is an assembly, a node with a mesh and none a part's
  instance; a node is called by its name, else its mesh's, else its parent's and its place
  (``rig.2``). An instance's path is its nodes' names from the root down, a node named by its
  whole path below the root (the engine's GLB names every node so) standing in for its parent's
  (``_below``): ``model/board/D44/housing``, as a flat file's would be.
- **Parts**: a mesh's triangle primitives (strips and fans unrolled; points and lines are no
  surface), one face each, with their normals where every primitive has them (else three's
  smoothing) and the viewer's feature edges (``buffer.py``, three's rounding at 1e-4 of the
  file's metres).
- **Materials**: each primitive's material as ``gltf.material_of`` reads it -- base colour
  (linear), metallic, roughness, emission, alpha (a ``BLEND`` material's; an opaque one is
  opaque, a transmissive one previewed: ``gltf.preview_alpha``) and the engine's KHR extensions.
  A primitive without one is the look's fill. Its base colour texture (decoded by Pillow, read by
  the texture coordinates its ``texCoord`` names, repeated) is drawn over the material's colour in
  the lit looks (Solid, Shaded, Preview) and not in the colour-only ones (Parts, X-ray, Hidden line).

What a GLB holds and a still does not draw is said (``warnings``): animations (drawn at rest),
skins and morph targets (their meshes as authored), and textures beyond the base colour.
Compressed geometry and buffers or images outside the file are refused by name.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np

from cad._engine.formats import Foreign, FormatError, Part, Placed, assemble, files_of
from cad._engine.formats.buffer import buffer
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

__all__ = ["glb_file", "read_glb"]


def _whole_from_itself(path: Path, gltf: dict[str, Any]) -> None:
    """Refuse a GLB that names a buffer or image outside itself. OCCT's reader would resolve
    such a ``uri`` against the file's folder and read that file as the model's bytes; a GLB is
    read whole from itself, as the numpy reader (``gltf._buffers``) already requires."""
    for kind in ("buffers", "images"):
        for index, item in enumerate(gltf.get(kind) or []):
            uri = (item or {}).get("uri") if isinstance(item, dict) else None
            if uri is not None and not (isinstance(uri, str) and uri.startswith("data:") and ";base64," in uri):
                raise FormatError(f"{path.name}: {kind[:-1]} {index} is a file outside the GLB ({uri}); "
                                  "a GLB is read whole from itself")


def _smooth(positions: np.ndarray, triangles: np.ndarray) -> np.ndarray:
    """three's ``computeVertexNormals`` on an indexed mesh: each vertex the sum of its triangles'
    area-weighted normals."""
    summed = np.zeros_like(positions)
    a, b, c = (positions[triangles[:, at]] for at in range(3))
    normal = np.cross(c - b, a - b)
    for column in range(3):
        np.add.at(summed, triangles[:, column], normal)
    return summed


def _picture(path: Path, gltf: dict[str, Any], buffers: list[bytes], index: int) -> np.ndarray:
    """Texture ``index``'s image as RGBA bytes, rows from the top: decoded by Pillow from its buffer view or its
    embedded ``data:`` URI."""
    import base64
    import io

    from PIL import Image

    image = gltf["images"][int(gltf["textures"][index]["source"])]
    if "bufferView" in image:
        view = gltf["bufferViews"][int(image["bufferView"])]
        begin = int(view.get("byteOffset", 0))
        data = buffers[view.get("buffer", 0)][begin:begin + int(view["byteLength"])]
    else:
        data = base64.b64decode(str(image["uri"]).partition(";base64,")[2])
    try:
        with Image.open(io.BytesIO(data)) as opened:
            return np.asarray(opened.convert("RGBA"), np.uint8).copy()
    except OSError as error:
        raise FormatError(f"{path.name}: texture {index}'s image does not read ({error})") from None


def read_glb(path: Path) -> tuple[list[Part], list[Placed], dict[str, Any], list[str]]:
    """The GLB at ``path`` as parts, their placements, the tree and the warnings (see the module docstring)."""
    path = Path(path)
    try:
        gltf, binary = _chunks(path)
        compressed = [name for name in gltf.get("extensionsUsed") or [] if name in _COMPRESSED]
        if compressed:
            raise FormatError(f"{path.name} is compressed ({', '.join(compressed)}): its numbers are not read")
        _whole_from_itself(path, gltf)
        return _read(path, gltf, _buffers(path, gltf, binary))
    except FormatError:
        raise
    except GltfError as error:
        raise FormatError(str(error)) from None
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as error:
        raise FormatError(f"{path.name}: its glTF does not read ({type(error).__name__}: {error})") from None


def _read(path: Path, gltf: dict[str, Any], buffers: list[bytes]) -> tuple[list[Part], list[Placed], dict, list[str]]:
    nodes = gltf.get("nodes") or []
    meshes = gltf.get("meshes") or []
    authored = [entry if isinstance(entry, dict) else {} for entry in gltf.get("materials") or []]
    z_up = any(str(((node or {}).get("extras") or {}).get("cadUpAxis") or "").lower() == "z"
               for node in nodes if isinstance(node, dict))
    scenes = gltf.get("scenes") or []
    if scenes:
        roots = [int(at) for at in (scenes[int(gltf.get("scene", 0))] or {}).get("nodes") or []]
    else:
        children = {int(child) for node in nodes for child in (node or {}).get("children") or []}
        roots = [at for at in range(len(nodes)) if at not in children]

    # Each material once, in the order the parts first wear it: its colour, the structure's material, its texture.
    looks: dict[int, tuple[tuple, dict[str, Any], np.ndarray | None, int]] = {}

    def look(index: int) -> tuple[tuple, dict[str, Any], np.ndarray | None, int]:
        if index not in looks:
            entry = authored[index]
            pbr = entry.get("pbrMetallicRoughness") or {}
            found = material_of(entry)
            rgb = [round(float(c), 6) for c in pbr.get("baseColorFactor", (1.0, 1.0, 1.0, 1.0))[:3]]
            colour = (*rgb, float(found["pbr"]["values"]["opacity"]))
            given = pbr.get("baseColorTexture")
            picture = _picture(path, gltf, buffers, int(given["index"])) if isinstance(given, dict) else None
            looks[index] = (colour, found, picture, int(given.get("texCoord", 0)) if picture is not None else 0)
        return looks[index]

    part_of: dict[int, int] = {}
    parts: list[Part] = []
    raw: list[tuple] = []  # each part's points (millimetres), triangles, faces, normals, texture coordinates

    def part(index: int) -> int:
        if index in part_of:
            return part_of[index]
        mesh = meshes[index] or {}
        points, corners, ordinals, normals, uvs = [], [], [], [], []
        face_colors, face_materials, textures = {}, {}, {}
        colour, base = None, 0
        for primitive in mesh.get("primitives") or []:
            mode = int(primitive.get("mode", 4))
            attributes = primitive.get("attributes") or {}
            if mode not in (4, 5, 6) or "POSITION" not in attributes:
                continue  # points and lines are no surface
            found = _accessor(gltf, buffers, attributes["POSITION"])
            count = len(found)
            rows = _triangles(mode, _accessor(gltf, buffers, primitive["indices"]).reshape(-1)
                              if "indices" in primitive else np.arange(count, dtype=np.int64))
            if len(rows) and (rows.min() < 0 or rows.max() >= count):
                raise FormatError(f"{path.name}: mesh {index} has a triangle naming a vertex it lacks")
            ordinal = len(ordinals) + 1
            worn = look(int(primitive["material"])) if "material" in primitive else None
            texel = None
            if worn is not None:
                rgba, material, picture, channel = worn
                paint = (*rgba, list(looks).index(int(primitive["material"])))
                face_colors[ordinal], face_materials[ordinal] = paint, material
                colour = colour or rgba
                if picture is not None and f"TEXCOORD_{channel}" in attributes:
                    textures[paint] = picture
                    texel = _accessor(gltf, buffers, attributes[f"TEXCOORD_{channel}"])[:, :2]
            points.append(found * 1000.0)
            normals.append(_accessor(gltf, buffers, attributes["NORMAL"]) if "NORMAL" in attributes else None)
            uvs.append(texel)
            corners.append(rows + base)
            ordinals.append(np.full(len(rows), ordinal, np.int64))
            base += count
        parts.append(Part(str(mesh.get("name") or "") or f"part{len(parts) + 1}", None, colour, face_colors, None,
                          face_materials, None, textures))
        raw.append((points, corners, ordinals, normals, uvs))
        part_of[index] = len(parts) - 1
        return part_of[index]

    # glTF's metres as millimetres, in each placement's translation (the points are made millimetres above), and its
    # Y up as Z up unless the file says it is Z up already.
    turn = np.eye(4) if z_up else _Z_UP
    placements: list[tuple[int, np.ndarray, str]] = []
    from cad._engine.document import MAX_ASSEMBLY_DEPTH, MAX_OCCURRENCES

    visited = 0

    def visit(index: int, world: np.ndarray, names: list[str], name: str, trail: tuple[int, ...]) -> dict[str, Any]:
        nonlocal visited
        visited += 1
        if visited > MAX_OCCURRENCES:
            raise FormatError(f"{path.name}: its node tree names more than {MAX_OCCURRENCES} occurrences")
        if len(names) > MAX_ASSEMBLY_DEPTH:
            raise FormatError(f"{path.name}: its node tree is deeper than {MAX_ASSEMBLY_DEPTH} levels")
        if index in trail:
            raise FormatError(f"{path.name}: node {index} holds itself")
        node = nodes[index] or {}
        local = _local(node)
        local[:3, 3] *= 1000.0
        world = world @ local
        children = [int(child) for child in node.get("children") or []]
        if "mesh" in node and not children:
            placements.append((part(int(node["mesh"])), world, "/".join(names)))
            return {"name": name, "prototype": part_of[int(node["mesh"])], "instance": len(placements) - 1}
        held: dict[str, Any] = {"name": name, "children": []}
        if "mesh" in node:  # a node with a mesh and children: its mesh its first child
            own = str((meshes[int(node["mesh"])] or {}).get("name") or "") or f"{name}.0"
            placements.append((part(int(node["mesh"])), world, "/".join(_below(names, own))))
            held["children"].append({"name": own, "prototype": part_of[int(node["mesh"])],
                                     "instance": len(placements) - 1})
        for at, child in enumerate(children, 1):
            below = nodes[child] or {}
            called = str(below.get("name") or "") or (str((meshes[int(below["mesh"])] or {}).get("name") or "")
                                                     if "mesh" in below else "") or f"{name}.{at}"
            held["children"].append(visit(child, world, _below(names, called), called, (*trail, index)))
        return held

    tops = []
    for at, root in enumerate(roots, 1):
        node = nodes[root] or {}
        name = (str(node.get("name") or "") or (str((meshes[int(node["mesh"])] or {}).get("name") or "")
                                                if "mesh" in node else "")
                or (path.stem if len(roots) == 1 else f"{path.stem}{at}"))
        tops.append(visit(root, turn, [name], name, ()))
    tree = tops[0] if len(tops) == 1 else {"name": path.stem, "children": tops}

    # Each part's scale, when every placement of it shares one: moved into its points.
    scales: dict[int, float] = {}
    for index, matrix, _where in placements:
        scale = _scale(matrix)
        held = scales.get(index, scale)
        scales[index] = scale if math.isclose(held, scale, rel_tol=1e-9) else math.nan
    for index, (points, corners, ordinals, normals, uvs) in enumerate(raw):
        scale = scales.get(index, 1.0)
        scale = 1.0 if math.isnan(scale) else scale
        positions = np.concatenate(points) * scale if points else np.zeros((0, 3))
        triangles = np.concatenate(corners) if corners else np.zeros((0, 3), np.int64)
        # Without normals of its own, three's glTF loader smooths the mesh over its shared vertices.
        shading = np.concatenate(normals) if normals and all(item is not None for item in normals) \
            else _smooth(positions, triangles)
        length = np.linalg.norm(shading, axis=1, keepdims=True)
        shading = np.where(length > 0, shading / np.where(length > 0, length, 1), 0.0)
        textured = any(item is not None for item in uvs)
        # The renderer reads a texture's rows from v = 1 down (OpenGL's way): glTF's v, from the image's top, turned.
        texels = np.concatenate([np.c_[item[:, 0], 1.0 - item[:, 1]] if item is not None else np.zeros((len(p), 2))
                                 for item, p in zip(uvs, points)]) if textured else None
        # three's rounding: 1e-4 of the file's numbers (metres), here 0.1 mm times the part's scale.
        mesh, drawn = buffer(positions, triangles, faces=np.concatenate(ordinals) if ordinals else None,
                             normals=shading, uvs=texels, weld=0.1 * scale, hashed=10.0 * scale)
        parts[index].mesh = mesh
        parts[index].uvs = drawn if textured else None
        if not textured:
            parts[index].textures = {}
    placed = []
    for index, matrix, where in placements:
        scale = scales.get(index, 1.0)
        rigid = matrix.copy()
        if not math.isnan(scale) and scale != 1.0:
            rigid[:3, :3] /= scale
        placed.append(Placed(index, rigid, where))
    warnings = []
    animations = len(gltf.get("animations") or [])
    if animations:
        warnings.append(f"its {animations} animation{'s are' if animations > 1 else ' is'} not played: drawn at rest")
    if gltf.get("skins") or any(primitive.get("targets") for mesh in meshes
                                for primitive in (mesh or {}).get("primitives") or []):
        warnings.append("its skins and morph targets are drawn as authored, unposed")
    unused = sorted({key for material in authored for key in ("normalTexture", "occlusionTexture", "emissiveTexture")
                     if key in material} | {"metallicRoughnessTexture" for material in authored
                                            if "metallicRoughnessTexture" in (material.get("pbrMetallicRoughness") or {})})
    if unused:
        warnings.append(f"its {', '.join(unused)} are not drawn: the base colour texture is")
    return parts, placed, tree, warnings


def _scale(matrix: np.ndarray) -> float:
    return float(np.cbrt(abs(np.linalg.det(matrix[:3, :3])))) or 1.0


def _below(names: list[str], child: str) -> list[str]:
    """A child's names from the root down: its parent's and its own, or -- a node named by its whole path
    below the root, as the engine's GLB names each (``board/D44`` under ``board``) -- its own in place
    of its parent's, so its path is the document's (``model/board/D44``), not ``model/board/board/D44``."""
    if len(names) > 1 and child.startswith(names[-1] + "/"):
        return [*names[:-1], child]
    return [*names, child]


def glb_file(path: Path) -> Foreign:
    parts, placed, tree, warnings = read_glb(path)
    if not any(part.mesh.triangles for part in parts):
        raise FormatError(f"{path.name} holds no triangles to draw")
    return assemble("glb", path, tree.get("name") or path.stem, parts, placed, tree, files_of([path]),
                    warnings=warnings, unit=1000.0, scene_unit=1.0)  # glTF's metres, drawn as millimetres
