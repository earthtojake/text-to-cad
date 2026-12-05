"""The mesh exports' common ground: each placed prototype's tessellation, from the one cache.

A part is meshed once per geometry key, wherever it is placed, from its shape bytes
(``Source.shape_data``) at the engine's one tolerance by libcad, as a document's reader and a still mesh it
(``render.stills.mesh_parts``: the bytes ``engine.mesh`` makes, on threads), and held in the
process's mesh cache (``serve.MESHES``), so a part one process writes to more than one mesh
file is meshed once. An export's own tolerance or angle
(``View.tolerance``, ``View.angle``: a GLB's, an STL's or a 3MF's) meshes each part again to within it,
for that file alone: by libcad on threads too, the bytes ``engine.mesh.mesh_shape`` makes at them (``_within``); the
cache holds the engine's tolerance and nothing else. A source that holds its
parts' meshes already (``Source.meshes``: libcad's reference conversion of a mesh file) is not meshed,
and nothing is cached.

A part's look, per triangle group: its painted faces' colours and materials, and its own
for the rest (``groups``).
"""

from __future__ import annotations

import json
from pathlib import Path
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
    from cad._engine.mesh import Mesh
    from cad._engine.serve import MESHES

    keys = {index: view.prototypes[index]["key"] for index in view.used()}
    tolerance, angle = view.tolerance, view.angle
    if tolerance is not None or angle is not None:
        made = _within(view.source, list(dict.fromkeys(keys.values())), tolerance, angle)
        found: dict[int, Any] = {}
        for index, key in keys.items():
            found[index] = mesh = Mesh.from_bytes(made[key])
            if mesh.unmeshed:
                view.unmeshed = {**(view.unmeshed or {}), view.prototypes[index]["name"]: len(mesh.unmeshed)}
        if tolerance is not None and found:
            # A ceiling: each part meshed at the finer of it and its own deflection. What the file says it was meshed
            # within is the coarsest deflection its parts were meshed at -- never a tolerance coarser than every
            # part's own, which meshed nothing finer (``cad export --tolerance 1e9``). Each buffer holds its
            # deflection as a float32: one within its rounding of the ceiling is the ceiling.
            used = max(float(mesh.linear) for mesh in found.values())
            if used < tolerance * (1 - 1e-6):
                view.tolerance = min(tolerance, float(f"{used:.6g}"))
        return found
    from cad._engine.render.stills import mesh_parts

    held = {key: MESHES.get(key) for key in dict.fromkeys(keys.values())}
    meshed = mesh_parts(None, {key: view.source.shape_data(key) for key, data in held.items() if data is None})
    for key, (data, unmeshed) in meshed.items():
        MESHES.put(key, data, {int(ordinal): said for ordinal, said in unmeshed.items()})
        held[key] = data
    return {index: Mesh.from_bytes(held[key]) for index, key in keys.items()}


def _within(source: Any, keys: list[str], tolerance: float | None, angle: float | None) -> dict[str, bytes]:
    """Each part of ``keys`` meshed again to within an export's own ``tolerance`` and ``angle``, its XBM2 buffer by
    key: the buffer ``engine.mesh.mesh_shape`` makes of its shape bytes, made by libcad on threads, each part handed
    to them as its bytes are had (``_given``; ``render.stills.mesh_parts_within``), as a document's parts are meshed
    at the engine's own (``render.stills.mesh_parts``); by the kernel, in turn, where libcad does not load."""
    from cad._engine.render.stills import mesh_parts_within

    given = _given(source, keys)
    try:
        made = mesh_parts_within(keys, given, tolerance, angle)
    finally:
        given.close()
    if made is None:
        from cad._engine.mesh import mesh_shape

        made = {key: mesh_shape(source.shape_data(key), parallel=True, tolerance=tolerance, angle=angle).to_bytes()
                for key in keys}
    return made


class _given:
    """Each part's shape bytes by key as libcad's read of the source's file answers them (``Document.shape_bytes``,
    the bytes whose digest a part's key is), where its digest is that key: no kernel shape written and read again
    for them; any other part's (a key the file claims for several geometries, a document libcad does not read here)
    as the source makes them (``Source.shape_data``)."""

    def __init__(self, source: Any, keys: list[str]) -> None:
        from cad._engine.export import _libcad_document

        self.source, self.opened, self.index = source, None, {}
        path = getattr(source, "path", None)
        xbf = getattr(source, "data", None) is not None or (path is not None and Path(path).suffix.lower() == ".xbf")
        found = _libcad_document(source) if xbf else None  # a STEP's parts are keyed by its reader, not their bytes
        if found is not None:
            self.opened, structure = found
            wanted = set(keys)
            for prototype in structure.get("prototypes") or []:
                if prototype.get("key") in wanted:
                    self.index.setdefault(prototype["key"], prototype["index"])

    def __call__(self, key: str) -> bytes:
        import hashlib

        if key in self.index:
            data = self.opened.shape_bytes(self.index[key])
            if hashlib.blake2b(data, digest_size=16).hexdigest() == key:
                return data
        return self.source.shape_data(key)

    def close(self) -> None:
        if self.opened is not None:
            self.opened.close()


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
