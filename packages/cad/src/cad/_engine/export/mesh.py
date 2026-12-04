"""The mesh exports' common ground: each placed prototype's tessellation, from the one cache.

A part is meshed once per geometry key, wherever it is placed, from its shape bytes
(``Source.shape_data``) at the engine's one tolerance by libcad, as a document's reader and a still mesh it
(``render.stills.mesh_parts``: the bytes ``engine.mesh`` makes, on threads), and held in the
process's mesh cache (``serve.MESHES``), so a part one process writes to more than one mesh
file is meshed once. An export's own tolerance or angle
(``View.tolerance``, ``View.angle``: a GLB's, an STL's or a 3MF's) meshes each part again to within it
(``engine.mesh``, which alone takes them), for that file alone: the cache holds the engine's tolerance and
nothing else. A source that holds its
parts' meshes already (``Source.meshes``: libcad's reference conversion of a mesh file) is not meshed,
and nothing is cached.

A part's look, per triangle group: its painted faces' colours and materials, and its own
for the rest (``groups``).
"""

from __future__ import annotations

import json

from typing import Any

import numpy as np

from cad._engine.arithmetic import transform_points

__all__ = ["groups", "look_of", "meshes", "placed_points"]

DEFAULT_COLOR = (0.8, 0.8, 0.8, 1.0)


def meshes(view: Any) -> dict[int, Any]:
    """Each prototype the view places, by its index: its ``engine.mesh.Mesh``."""
    given = getattr(view.source, "meshes", None)
    if given is not None:
        return {index: given[view.prototypes[index]["key"]] for index in view.used()}
    from cad._engine.mesh import Mesh, mesh_shape
    from cad._engine.serve import MESHES

    found: dict[int, Any] = {}
    tolerance, angle = view.tolerance, view.angle
    if tolerance is not None or angle is not None:
        for index in view.used():
            key = view.prototypes[index]["key"]
            found[index] = made = mesh_shape(view.source.shape_data(key), parallel=True, tolerance=tolerance, angle=angle)
            if made.unmeshed:
                view.unmeshed = {**(view.unmeshed or {}), view.prototypes[index]["name"]: len(made.unmeshed)}
        return found
    from cad._engine.render.stills import mesh_parts

    keys = {index: view.prototypes[index]["key"] for index in view.used()}
    held = {key: MESHES.get(key) for key in dict.fromkeys(keys.values())}
    meshed = mesh_parts(None, {key: view.source.shape_data(key) for key, data in held.items() if data is None})
    for key, (data, unmeshed) in meshed.items():
        MESHES.put(key, data, {int(ordinal): said for ordinal, said in unmeshed.items()})
        held[key] = data
    return {index: Mesh.from_bytes(held[key]) for index, key in keys.items()}


def placed_points(points: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    return transform_points(np.asarray(points, dtype=np.float32).reshape(-1, 3), matrix)


def _material(value: Any) -> dict[str, Any] | None:
    return dict(value) if value else None


def look_of(color: Any, material: Any) -> tuple:
    """A hashable look: the base colour (RGBA) and the material -- its structure's JSON but its
    colour, as ``(key, value)`` pairs, lists as tuples (``dict(held)`` reads it) -- or None."""
    rgba = tuple(float(value) for value in (color if color is not None else DEFAULT_COLOR))
    if len(rgba) == 3:
        rgba = (*rgba, 1.0)
    held = None
    if material:
        held = json.dumps(material, sort_keys=True, separators=(",", ":"))
    return rgba, held


def groups(mesh: Any, prototype: dict[str, Any], color: Any = None) -> list[tuple[tuple, np.ndarray]]:
    """A part's triangles by look: its painted faces' colours and materials, its own (or
    ``color``, a placement's own colour) for the rest. A face given a material is drawn in
    the material's colour."""
    base = color if color is not None else prototype.get("color")
    material = _material(prototype.get("material"))
    if material is not None and color is None:
        base = base if base is not None else DEFAULT_COLOR
    face_colors = prototype.get("faceColors") or {}
    face_materials = prototype.get("faceMaterials") or {}
    own = look_of(base, material)
    if not face_colors and not face_materials:
        return [(own, mesh.indices)]
    by_look: dict[tuple, list] = {}
    for ordinal, first, count in mesh.faces:
        text = str(int(ordinal))
        given = face_materials.get(text)
        if given:
            look = look_of(face_colors.get(text) or base, given)
        elif text in face_colors:
            look = look_of(face_colors[text], None)
        else:
            look = own
        by_look.setdefault(look, []).append(mesh.indices[first:first + count])
    return [(look, np.concatenate(chunks)) for look, chunks in by_look.items()]
