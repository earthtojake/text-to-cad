"""Every still drawn by libcad's software renderer (``cad._libcad.render``: ``cad_render`` in its
``include/libcad.h``), in the process that asks for it: no OpenGL, no display, no other process.

``CoreScene`` is ``occt.Scene`` drawn: the same decisions -- what ``show`` shows (``Scene.plan``), the camera ``frame``
fits (``Scene.aim`` keeps it), the clip's plane and its caps' colours (``clip.cut``, ``clip.cap_colour``), the grid's
bands (``grid.drawn``), the ink's ribbons, lines and text quads (``Scene._ink``, ``_line``, ``_quad``), a GLB's base
colour textures -- written as the renderer's scene, plain numbers and buffers, and drawn whole each time the frame is
asked (``CoreCanvas.frame``). Nothing here imports the kernel's bindings.

Preview is cad's own Preview code with the renderer under it (``Scene._studio``: its floor and the floor's shadow as
``triangles``, the shadow baked from the renderer's depth pictures, ``_depth``; ``_studio_backdrop``'s picture
behind; the key light's shadow map; the painter's tone mapping over frames the renderer draws). Preview seen from
under its floor is refused in one line (``PREVIEW_REFUSED``), the regular views named instead; a picture past what the
renderer draws at once is refused in one line too (``samples_for``).
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from cad._engine.mesh_format import Mesh
from cad._engine.render.look import LOOK
from cad._engine.render.occt import BACKGROUND, EDGE, EDGES_WIN_OFFSET, SEE_THROUGH_OFFSET, Scene
from cad._engine.render.shapes import _LINE_OF, LINES, FaceGroup

__all__ = ["PREVIEW_REFUSED", "CoreCanvas", "CoreScene", "part_meshes", "samples_for"]

# Samples a pixel: eight, as the viewer's own antialiasing; fewer where a picture is so large that the renderer's cap on samples in
# all (``MOST_SAMPLES``) asks it (``samples_for``).
SAMPLES = 8
#: What the renderer draws at most: samples in all (8192 x 8192 at one sample, 4096 x 4096 at four) and pixels a side.
MOST_SAMPLES = 2**26
MOST_SIDE = 16384
# What the ink's presentations step back by in OCCT's depth test (its shaded aspect's polygon offset).
INK_OFFSET = (1.0, 1.0)

#: What Preview does not draw, refused in one line: the regular views draw it.
PREVIEW_REFUSED = {
    "under": "Preview is not drawn from under its floor: use a camera above it, or a regular view (--display solid)",
}


def samples_for(width: int, height: int) -> int:
    """The samples a pixel a still of ``width`` x ``height`` is drawn with: ``SAMPLES``, or the most of 4, 2 and 1 the
    renderer's cap (``MOST_SAMPLES``) allows; refused in one line where it allows none (``snapshot.too_large``: a job
    checks its pictures so before anything is drawn)."""
    for samples in (SAMPLES, 4, 2, 1):
        if width * height * samples <= MOST_SAMPLES and max(width, height) <= MOST_SIDE:
            return samples
    from cad._engine.snapshot import SnapshotRefused, too_large

    raise SnapshotRefused(too_large((width, height), 1.0), part="size")


# --- a part, as the renderer draws it ------------------------------------------------------------------------


@dataclass
class PartMesh:
    """A part as ``shapes.PartShapes`` holds it, for the renderer: each face group's index ranges in the part's mesh
    (``[[first, count]...]``, or None for all of them), the edge classes it has, each group's material, and -- a GLB's
    -- each group's base colour texture (RGBA bytes, rows from the top) with each node's texture coordinates."""

    faces: dict[Any, list[list[int]] | None] = field(default_factory=dict)
    edges: dict[str, bool] = field(default_factory=dict)
    materials: dict[Any, Any] = field(default_factory=dict)
    textures: dict[Any, np.ndarray] = field(default_factory=dict)
    texels: np.ndarray | None = None


def _ranges(rows: np.ndarray, chosen: np.ndarray) -> list[list[int]]:
    """The index ranges of the face table's ``rows`` (ordinal, first, count) that ``chosen`` marks, runs joined."""
    found: list[list[int]] = []
    for _ordinal, first, count in rows[chosen & (rows[:, 2] > 0)].tolist():
        if found and found[-1][0] + found[-1][1] == first:
            found[-1][1] += count
        else:
            found.append([first, count])
    return found


def part_meshes(prototype: dict[str, Any], mesh: Mesh) -> PartMesh:
    """``shapes.prototype_shapes`` for the renderer: the same groups, in the same order (the part's own faces, then
    each paint by its colour and material), as ranges of the mesh's triangles; the edge classes with a polyline."""
    colors = prototype.get("faceColors") or {}
    materials = prototype.get("faceMaterials") or {}
    group_of: dict[int, FaceGroup] = {}
    group_materials: dict[Any, Any] = {}
    for ordinal in set(colors) | set(materials):
        material = materials.get(ordinal)
        raw = colors.get(ordinal)
        key = None if material is None else json.dumps(material, sort_keys=True, separators=(",", ":"), allow_nan=False)
        group = FaceGroup(tuple(raw) if raw is not None else None, key)
        group_of[int(ordinal)] = group
        if material is not None:
            group_materials[group] = material
    rows = np.asarray(mesh.faces, np.int64).reshape(-1, 3)
    found = PartMesh(materials=group_materials)
    if not group_of:
        if len(mesh.indices):
            found.faces[None] = None
    else:
        ordinals = rows[:, 0]
        painted = np.array([int(o) in group_of for o in ordinals.tolist()], bool)
        found.faces[None] = _ranges(rows, ~painted)
        for group in sorted(set(group_of.values()), key=str):
            mine = np.array([group_of.get(int(o)) == group for o in ordinals.tolist()], bool)
            found.faces[group] = _ranges(rows, mine)
        found.faces = {group: ranges for group, ranges in found.faces.items() if ranges}  # none without triangles
    edges = np.asarray(mesh.edges, np.int64).reshape(-1, 4)
    edges = edges[edges[:, 2] >= 2]
    for line in LINES:
        if np.isin(edges[:, 3], [c for c, n in _LINE_OF.items() if n == line]).any():
            found.edges[line] = True
    return found


# --- the scene -------------------------------------------------------------------------------------------------


class _Payloads:
    """A scene's buffers in the order it names them, each by its place: a keyed one (a part's mesh, the
    environment) once."""

    def __init__(self) -> None:
        self.data: list[bytes] = []
        self._at: dict[str, int] = {}

    def add(self, data: bytes, key: str | None = None) -> int:
        if key is not None and key in self._at:
            return self._at[key]
        self.data.append(data)
        if key is not None:
            self._at[key] = len(self.data) - 1
        return len(self.data) - 1

    def array(self, values: Any, dtype: str) -> int:
        return self.add(np.ascontiguousarray(values, dtype).tobytes())


def _linear(value: Any) -> list[float]:
    from cad._engine.render.finish import linear

    return [float(c) for c in linear(value)]


def render(scene: dict[str, Any], payloads: list[bytes]) -> tuple[bytes, float]:
    """``scene`` drawn by libcad's renderer, its payloads in order: the picture's bytes as its ``format`` asks, and
    the seconds it drew for."""
    import cad._libcad

    started = time.perf_counter()
    scene = {**scene, "payloads": [len(data) for data in payloads]}
    data = cad._libcad.render(json.dumps(scene, separators=(",", ":")), b"".join(payloads))
    return data, time.perf_counter() - started


class CoreCanvas:
    """What a ``CoreScene`` is drawn on: its size, and its frame drawn whole each time it is asked."""

    def __init__(self, scene: "CoreScene", width: int, height: int) -> None:
        self.scene, self.width, self.height = scene, width, height
        self.seconds = 0.0  # what the renderer drew for, every frame of the picture

    def frame(self, *, text: bool = True) -> np.ndarray:
        """The scene drawn, as sRGB bytes (height, width, 3); ``text`` off: without its text marks."""
        scene, payloads = self.scene.describe(text=text)
        data, seconds = render(scene, payloads)
        self.seconds += seconds
        return np.frombuffer(data, np.uint8).reshape(self.height, self.width, 4)[..., :3].copy()

    def png(self, paint: Any = None) -> bytes:
        from cad._engine.render.png import encode

        frame = self.frame()
        if paint is not None:
            paint(frame)
        return encode(frame)

    def save(self, path: str, paint: Any = None) -> float:
        started = time.perf_counter()
        data = self.png(paint)
        with open(path, "wb") as handle:
            handle.write(data)
        return time.perf_counter() - started

    def close(self) -> None:
        """Nothing is held between frames."""


class CoreScene(Scene):
    """``occt.Scene`` drawn by the software renderer: the scene's decisions as they are, what it shows a draw list
    the renderer is handed for each frame."""

    def __init__(self, path: Any, buffers: dict[str, bytes], **given: Any) -> None:
        self.buffers = buffers  # each part's mesh as the renderer is handed it
        self.ink: list[tuple[Any, ...]] = []  # the annotation's ribbons, lines and text quads, as made
        self.cut: list[float] | None = None  # the clip's plane, [a, b, c, d]: what is kept is where ax+by+cz+d >= 0
        self.backdrop_picture: np.ndarray | None = None  # Preview's backdrop: the row OCCT shows (``_behind``)
        self.grid_bands: Any = None
        super().__init__(path, buffers, **given)

    # --- what is shown, as the renderer takes it -----------------------------------------------------------

    def _canvas(self, size: tuple[int, int]) -> CoreCanvas:
        return CoreCanvas(self, *size)

    @staticmethod
    def _part(prototype: dict[str, Any], mesh: Mesh) -> PartMesh:
        return part_meshes(prototype, mesh)

    def _setup_view(self) -> None:
        self.lights = []

    def _rig(self, colour_only: bool) -> None:
        self.colour_only = colour_only

    def _take_down(self) -> None:
        self.shown = []

    def _put_up(self, plan: list[tuple[str, int, int, Any, Any]], look: str) -> None:
        self.shown = list(plan)

    def _clip(self, clip: dict[str, Any] | None) -> None:
        """``clip.apply`` for the renderer: the plane, and a cap for each instance shown (none in Wireframe)."""
        from cad._engine.render import clip as section

        self.caps, self.cut = [], None
        if not clip or clip.get("enabled") is False:
            return
        normal, point = section.cut(self, clip)
        self.cut = [*map(float, normal), -float(np.dot(normal, point))]
        if self.mode == "wireframe":
            return
        for index, instance in enumerate(self.structure["instances"]):
            p = instance["prototype"]
            if index in self.hidden or not len(self.meshes[self.prototypes[p]["key"]].indices):
                continue
            cap = ("cap", index, p, None, section.cap_colour(self, index, clip))
            self.caps.append(cap)
            self.shown.append(cap)

    def aim(self, camera: dict[str, Any]) -> dict[str, Any]:
        self.camera = camera  # the renderer fits near and far to what it draws
        if self.studio:
            self._studio_backdrop()  # the sweep's shading follows the camera
        return camera

    def project(self, points: np.ndarray) -> np.ndarray:
        """World points to output pixels (x right, y down), through the camera as the renderer draws by it."""
        camera = self.camera
        eye, target = np.asarray(camera["eye"], float), np.asarray(camera["target"], float)
        back = (eye - target) / np.linalg.norm(eye - target)
        right = np.cross(np.asarray(camera["up"], float), back)
        right /= np.linalg.norm(right)
        up = np.cross(back, right)
        v = np.asarray(points, float).reshape(-1, 3) - eye
        x, y = v @ right, v @ up
        width, height = self.canvas.width, self.canvas.height
        if camera["projection"] == "perspective":
            focal = (height / 2) / np.tan(np.radians(camera["fov"]) / 2)
            depth = -(v @ back)
            return np.column_stack([width / 2 + focal * x / depth, height / 2 - focal * y / depth])
        pixel = camera["scale"] / height
        return np.column_stack([width / 2 + x / pixel, height / 2 - y / pixel])

    def grid(self, on: bool = True) -> float:
        from cad._engine.render import grid

        clock = time.perf_counter()
        self.grid_bands = grid.drawn(self) if on and not self.preview else None
        return time.perf_counter() - clock

    def _ink(self, nodes: np.ndarray, triangles: np.ndarray, color: str) -> None:
        self.ink.append(("triangles", np.asarray(nodes, float), np.asarray(triangles), color))

    def _line(self, points: np.ndarray, color: str, width: float, closed: bool) -> None:
        points = np.asarray(points, float)
        self.ink.append(("line", np.vstack([points, points[:1]]) if closed else points, color, width))

    def _quad(self, corners: np.ndarray, picture: np.ndarray) -> None:
        self.ink.append(("text", np.asarray(corners, float), np.ascontiguousarray(picture, np.uint8)))

    def clear_overlays(self, keep: Any = ()) -> None:
        self.overlays, self.ink = [], []
        self.text_quads, self.screen_marks, self.fonts = [], [], set()

    def backdrop(self, colour: Any = None) -> None:
        self.behind = None if colour is None else tuple(colour)

    def _bare(self, boxes: list[tuple[int, int, int, int]]) -> list[np.ndarray]:
        """Each box of the frame drawn without the text quads: the whole frame drawn once so, cut up."""
        bare = self.canvas.frame(text=False)
        return [bare[y0:y1, x0:x1] for x0, y0, x1, y1 in boxes]

    def preview_look(self) -> float:
        """Preview's look: its rig (the key casting its shadow, the studio's environment at full strength,
        ``describe``), its studio (the floor and its shadow, ``_studio``) and its backdrop."""
        clock = time.perf_counter()
        self._studio()
        self.studio = True
        self._studio_backdrop()
        return time.perf_counter() - clock

    def _stage(self, nodes: list[tuple], triangles: list[tuple], *, colours: list[tuple] | None = None,
               texels: list[tuple] | None = None, picture: np.ndarray | None = None, below: bool = False) -> None:
        self.stage.append(_Staged(nodes, triangles, colours, texels, picture, below))

    def _behind(self, picture: np.ndarray) -> None:
        # OCCT stretches a background picture over the view reading its first texture row (v = 0), the picture's
        # last, at every pixel: that row, the same all the way down.
        self.backdrop_picture = np.ascontiguousarray(np.asarray(picture, np.uint8)[-1:, :, :3])

    def _through(self) -> np.ndarray | None:
        if self._under_floor():
            from cad._engine.snapshot import SnapshotRefused

            raise SnapshotRefused(PREVIEW_REFUSED["under"], part="camera")
        return None

    def _depth(self, eye: Any, target: Any, up: Any, scale: float, size: int, z_range: Any = None,
               keep_above: float | None = None) -> np.ndarray:
        """``Scene._depth`` by the renderer: the model's depth from an orthographic camera, a sample a pixel, as OCCT
        reads it back (``occt_depth``). OCCT draws the square picture at the view's own aspect, the scale spanning
        its height (its width where the view is taller than wide), so the model is squeezed by that aspect along
        the camera's other side, as OCCT squeezes it into the square."""
        aspect = self.canvas.width / self.canvas.height
        back = np.asarray(eye, float) - np.asarray(target, float)
        back /= np.linalg.norm(back)
        right = np.cross(np.asarray(up, float), back)
        right /= np.linalg.norm(right)
        axis, squeeze = (right, 1 / aspect) if aspect >= 1 else (np.cross(back, right), aspect)
        squeezed = np.eye(4)
        squeezed[:3, :3] += (squeeze - 1) * np.outer(axis, axis)
        squeezed[:3, 3] = (np.eye(3) - squeezed[:3, :3]) @ np.asarray(target, float)
        found, payloads = self.describe(placement=lambda index: squeezed @ self.placement(index), model=True)
        camera = {"projection": "orthographic", "eye": [float(v) for v in eye], "target": [float(v) for v in target],
                  "up": [float(v) for v in up], "height": float(scale)}
        if z_range is not None:
            camera["near"], camera["far"] = float(z_range[0]), float(z_range[1])
        found.update(width=size, height=size, samples=1, format="depth", camera=camera)
        if keep_above is not None:  # z >= keep_above, where the model was squeezed
            normal = np.linalg.solve(squeezed[:3, :3].T, [0.0, 0.0, 1.0])
            point = squeezed[:3, :3] @ [0.0, 0.0, float(keep_above)] + squeezed[:3, 3]
            found["clip"] = [*map(float, normal), -float(normal @ point)]
        data, seconds = render(found, payloads)
        self.canvas.seconds += seconds
        return occt_depth(np.frombuffer(data, np.float32).reshape(size, size))

    def save(self, out: Any) -> float:
        return self.canvas.save(str(out), self.painter())

    # --- the scene the renderer draws -----------------------------------------------------------------------

    def describe(self, *, text: bool = True, model: bool = False, placement: Any = None) -> tuple[dict[str, Any], list[bytes]]:
        """The frame as the renderer takes it (shown, framed): the scene and its payloads in order. ``text`` off: the
        text marks left out (``_bare``); ``model``: the model alone (no studio, grid or ink: a depth picture's),
        placed by ``placement`` where given."""
        payloads = _Payloads()
        mesh_at: dict[int, int] = {}
        meshes: list[int] = []

        def mesh(p: int) -> int:
            if p not in mesh_at:
                key = self.prototypes[p]["key"]
                mesh_at[p] = len(meshes)
                meshes.append(payloads.add(self.buffers[key], f"mesh:{key}"))
            return mesh_at[p]

        placements: list[bytes] = []
        placed_at: dict[int, int] = {}
        placing = placement or self.placement

        def placed(index: int) -> int:
            if index not in placed_at:
                placed_at[index] = len(placements)
                placements.append(np.ascontiguousarray(placing(index).T, "<f8").tobytes())
            return placed_at[index]

        look, mode = self.look(), self.mode
        backdrop = _linear(self.background or BACKGROUND)
        layer = "topmost" if mode in ("xray", "wireframe") else "default"
        draw: list[dict[str, Any]] = []
        for kind, index, p, which, color in self.shown:
            if kind == "faces":
                draw.append(self._faces_draw(p, which, color, look, backdrop, mesh(p), placed(index), payloads))
            elif kind == "edges":
                draw.append({"edges": mesh(p), "classes": sorted(c for c, n in _LINE_OF.items() if n == which),
                             "matrix": placed(index), "color": _linear(EDGE[which]), "width": LOOK.edge_width,
                             "layer": layer})
            else:
                draw.append({"cap": mesh(p), "matrix": placed(index), "color": [float(c) for c in color]})
        if not model:
            if self.grid_bands is not None and len(self.grid_bands.triangles):
                draw.append(self._grid_draw(payloads))
            for item in self.ink:
                if item[0] == "text" and not text:
                    continue
                draw.append(self._ink_draw(item, payloads))
            # OCCT draws a layer's structures by display priority: the floor (below) before the model, the shadow after.
            shown = [staged for staged in self.stage if staged.shown]
            draw = ([staged.item(payloads) for staged in shown if staged.below] + draw
                    + [staged.item(payloads) for staged in shown if not staged.below])
        found: dict[str, Any] = {
            "width": self.canvas.width, "height": self.canvas.height,
            "samples": samples_for(self.canvas.width, self.canvas.height), "format": "rgba",
            "background": [float(c) for c in self.behind] if self.behind is not None else backdrop,
            "camera": self._camera_of(),
        }
        if self.studio and self.behind is None and self.backdrop_picture is not None:
            picture = self.backdrop_picture
            found["backdrop"] = {"payload": payloads.add(picture.tobytes()), "width": picture.shape[1],
                                 "height": picture.shape[0]}
        if self.studio:
            found["light"] = _preview_light(payloads)
        elif look == "xray":
            found["phong"] = {"ambient": LOOK.xray.ambient, "specular": LOOK.xray.specular,
                              "shininess": LOOK.xray.shininess,
                              "lights": [{"direction": list(light.direction), "intensity": light.intensity}
                                         for light in LOOK.xray.lights]}
        else:
            found["light"] = {
                "lights": [{"direction": list(light.direction), "intensity": light.intensity} for light in LOOK.lights],
                "environment": _look_environment(payloads)}
        if self.cut is not None:
            found["clip"] = list(self.cut)
        found["meshes"] = meshes
        found["matrices"] = payloads.add(b"".join(placements))
        found["draw"] = draw
        return found, payloads.data

    def _camera_of(self) -> dict[str, Any]:
        camera = self.camera
        found = {"projection": camera["projection"], "eye": [float(v) for v in camera["eye"]],
                 "target": [float(v) for v in camera["target"]], "up": [float(v) for v in camera["up"]]}
        if camera["projection"] == "perspective":
            found["fov"] = float(camera["fov"])
        else:
            found["height"] = float(camera["scale"])
        return found

    def _faces_draw(self, p: int, group: Any, color: Any, look: str, backdrop: list[float], mesh: int,
                    matrix: int, payloads: _Payloads) -> dict[str, Any]:
        """A face group's draw: ``Scene._faces``'s presentation in the renderer's numbers."""
        from cad._engine.render import finish

        ranges = self.parts[p].faces[group]
        item: dict[str, Any] = {"faces": mesh, "matrix": matrix, "layer": "default"}
        if ranges is not None:
            item["ranges"] = ranges
        fill = isinstance(color, str)
        if look == "hidden":
            item.update(shading="unlit", color=backdrop, alpha=1.0)
        elif look == "xray":
            base = finish.linear(color if color is not None else LOOK.fill)
            item.update(shading="phong", color=[float(c) for c in base], alpha=LOOK.mode("xray").opacity)
        elif look == "pbr" and (fill or self._material_of(p, group) is None):
            # Preview's surface without a material: its colour as it is, opaque, OCCT's default
            # PBR material at normalized roughness 0.5.
            base = finish.linear(color if color is not None else LOOK.fill)
            item.update(shading="pbr", color=[float(c) for c in base], alpha=1.0, metallic=0.0,
                        roughness=0.01 + 0.99 * 0.5, ior=1.5, emission=[0.0, 0.0, 0.0])
        else:
            own = None if fill else self._material_of(p, group)
            if fill:  # a fill (Parts) keeps the part's opacity, as the viewer's does
                part = self.prototypes[p].get("color") or ()
                color = (*finish.linear(color), float(part[3]) if len(part) > 3 else 1.0)
            made = finish.finish(color, own)
            item.update(shading="pbr", color=[float(c) for c in made["color"]], alpha=float(made["alpha"]),
                        metallic=float(made["metallic"]), roughness=float(made["roughness"]), ior=float(made["ior"]),
                        emission=[float(c) for c in made["emission"]])
        picture = self.parts[p].textures.get(group) if look in ("lit", "pbr") and not fill else None
        if picture is not None:  # a GLB's base colour texture, over its material's colour
            key = self.prototypes[p]["key"]
            item["texels"] = payloads.add(self.parts[p].texels.tobytes(), f"texels:{key}")
            item["texture"] = {"payload": payloads.add(picture.tobytes(), f"texture:{key}:{id(picture)}"),
                               "width": picture.shape[1], "height": picture.shape[0]}
        see_through = look == "xray" or (look != "hidden" and item["alpha"] < 1)
        item["offset"] = list(SEE_THROUGH_OFFSET if see_through else EDGES_WIN_OFFSET)
        return item

    def _grid_draw(self, payloads: _Payloads) -> dict[str, Any]:
        """The grid's bands (``grid._present``): its profile texture, blended, stepped back as a face, never cut."""
        bands = self.grid_bands
        picture = _profile()
        return {"triangles": {"positions": payloads.array(bands.points, "<f4"),
                              "texels": payloads.array(bands.texels, "<f4"),
                              "indices": payloads.array(bands.triangles, "<u4")},
                "texture": {"payload": payloads.add(picture.tobytes(), "grid"),
                            "width": picture.shape[1], "height": picture.shape[0]},
                "color": [1.0, 1.0, 1.0, 1.0], "blend": True, "offset": [1.0, 1.0], "clip": False, "layer": "default"}

    @staticmethod
    def _ink_draw(item: tuple[Any, ...], payloads: _Payloads) -> dict[str, Any]:
        """A mark of the ink in the Top layer: tested against the model's depth, writing none, cut by the clip."""
        kind = item[0]
        if kind == "triangles":
            _kind, nodes, triangles, color = item
            return {"triangles": {"positions": payloads.array(nodes, "<f4"), "indices": payloads.array(triangles, "<u4")},
                    "color": [*_linear(color), 1.0], "blend": False, "offset": list(INK_OFFSET), "clip": True,
                    "layer": "top"}
        if kind == "line":
            _kind, points, color, width = item
            return {"lines": {"positions": payloads.array(points, "<f4"),
                              "counts": payloads.array([len(points)], "<u4")},
                    "color": _linear(color), "width": float(width), "clip": True, "layer": "top"}
        _kind, corners, picture = item  # a text mark: its canvas on its quad, three's uv, blended by its alpha
        return {"triangles": {"positions": payloads.array(corners, "<f4"),
                              "texels": payloads.array([[0.0, 1.0], [1.0, 1.0], [1.0, 0.0], [0.0, 0.0]], "<f4"),
                              "indices": payloads.array([[0, 1, 2], [0, 2, 3]], "<u4")},
                "texture": {"payload": payloads.add(picture.tobytes()), "width": picture.shape[1],
                            "height": picture.shape[0]},
                "color": [1.0, 1.0, 1.0, 1.0], "blend": True, "offset": list(INK_OFFSET), "clip": True, "layer": "top"}


class _Staged:
    """A presentation of Preview's studio (``Scene._stage``), kept for the renderer: shown or put away as the scene
    puts its structures away, drawn as an unlit, blended ``triangles`` draw, never cut, kept out of the near plane's
    fit."""

    def __init__(self, nodes: list[tuple], triangles: list[tuple], colours: list[tuple] | None,
                 texels: list[tuple] | None, picture: np.ndarray | None, below: bool) -> None:
        self.nodes = np.asarray(nodes, np.float32)
        self.triangles = np.asarray(triangles, np.uint32)
        self.colours = None if colours is None else np.asarray(colours, np.uint8)
        self.texels = None if texels is None else np.asarray(texels, np.float32)
        self.picture = None if picture is None else np.asarray(picture, np.uint8)
        self.below, self.shown = below, True

    def Erase(self) -> None:  # noqa: N802 - OCCT's structure's words, which the scene's Preview code calls
        self.shown = False

    def Remove(self) -> None:  # noqa: N802
        self.shown = False

    def Display(self) -> None:  # noqa: N802
        self.shown = True

    def item(self, payloads: _Payloads) -> dict[str, Any]:
        found: dict[str, Any] = {"positions": payloads.array(self.nodes, "<f4"),
                                 "indices": payloads.array(self.triangles, "<u4")}
        item: dict[str, Any] = {"triangles": found, "color": [1.0, 1.0, 1.0, 1.0], "blend": True, "offset": [1.0, 1.0],
                                "clip": False, "infinite": True, "layer": "default"}
        if self.colours is not None:
            found["colors"] = payloads.array(self.colours, "u1")
        if self.texels is not None:
            found["texels"] = payloads.array(self.texels, "<f4")
        if self.picture is not None:
            picture = self.picture if self.picture.shape[2] == 4 else np.concatenate(
                [self.picture, np.full(self.picture.shape[:2] + (1,), 255, np.uint8)], -1)
            item["texture"] = {"payload": payloads.array(picture, "u1"), "width": picture.shape[1],
                               "height": picture.shape[0]}
        return item


def _preview_light(payloads: _Payloads) -> dict[str, Any]:
    """``Scene.preview_look``'s rig as the renderer's light: the key (its direction, its strength, the shadow map it
    casts at 4096 texels with a bias of 0.002) and the environment at full strength, baked as ``STUDIO_BAKE`` asks."""
    from cad._engine.render.occt import KEY_DIRECTION, KEY_ILLUMINANCE, STUDIO_BAKE

    key = -np.asarray(KEY_DIRECTION, float) / np.linalg.norm(KEY_DIRECTION)
    return {"lights": [{"direction": [float(v) for v in key], "intensity": KEY_ILLUMINANCE,
                        "shadow": {"resolution": 4096, "bias": 0.002}}],
            "environment": {**_look_image(payloads), "intensity": 1.0,
                            "specularSize": STUDIO_BAKE["PbrEnvPow2Size"],
                            "specularSamples": STUDIO_BAKE["PbrEnvBakingSpecNbSamples"]}}


def _look_image(payloads: _Payloads) -> dict[str, Any]:
    """The look's environment as an image the renderer makes its light of, at the look's strength."""
    data, width, height = _radiance()
    return {"payload": payloads.add(data, "environment:look"), "width": width, "height": height,
            "intensity": LOOK.environment.intensity}


def _look_environment(payloads: _Payloads) -> dict[str, Any]:
    """The look's environment as the renderer's light takes it, at the look's strength: what an earlier process kept of
    the light the renderer made of it (``LIGHT``) where there is one, else its image."""
    _KEPT["light used"] = True
    found = _kept_light()
    if found is None:
        return _look_image(payloads)
    name, data = found
    return {"kept": payloads.add(data, "environment:kept"), "name": name, "intensity": LOOK.environment.intensity}


#: The light the renderer makes of the look's environment, kept between processes in the cache folder
#: (``cache_dir() / "stills" / "light-<name>.env"``): the environment's cube map and each specular texel the stills
#: have baked of it, as libcad keeps it (its ``"environment"`` format). A process that reads it back neither decodes
#: the image nor makes the cube map, and bakes only the texels no still asked for before; what it draws is the same.
#: Named by the digest of what it is made from: libcad's build (``stills._library``), the image and the code that
#: decodes it, and ``LIGHT``'s own number. One is kept: a new one written removes the others.
LIGHT = 1
_LIGHT_GUARD = threading.Lock()


def _light_name() -> str:
    from cad._engine.render import finish
    from cad._engine.render.stills import _library

    digest = hashlib.blake2b(json.dumps(_library()).encode("utf-8"), digest_size=20)
    for made_of in (LOOK.environment_path, Path(finish.__file__)):
        digest.update(b"\0" + made_of.read_bytes())
    digest.update(b"\0" + str(LIGHT).encode())
    return digest.hexdigest()


def _light_files(name: str) -> tuple[Path, Path]:
    """Where the light named ``name`` is kept: the cache folder, then the spare one where the cache folder refuses the
    write (``places.spare_cache_dir``), read in that order."""
    from cad._state.places import cache_dir, spare_cache_dir

    return tuple(root / "stills" / f"light-{name}.env" for root in (cache_dir(), spare_cache_dir()))


def _kept_light() -> tuple[str, bytes] | None:
    """What an earlier process kept of the look's light (``LIGHT``): its name and its bytes, read once a process and
    tried on the renderer; None where there is none, or none it reads back (removed then)."""
    with _LIGHT_GUARD:
        if "light" not in _KEPT:
            _KEPT["light"] = None
            name = _light_name()
            for path in _light_files(name):
                try:
                    data = path.read_bytes()
                    break
                except OSError:
                    continue
            else:
                return None
            payloads = _Payloads()
            light = {"environment": {"kept": payloads.add(data), "name": name,
                                     "intensity": LOOK.environment.intensity}}
            try:
                render({**_NOTHING, "light": light}, payloads.data)
            except Exception:  # noqa: BLE001 - one it does not read back is made again from the image, and kept anew
                try:
                    path.unlink()
                except OSError:
                    pass
                return None
            _KEPT["light"] = (name, data)
        return _KEPT["light"]


def keep_light() -> None:
    """The look's light as the renderer holds it now kept for the next process (``LIGHT``), where a still of this
    process lit by it baked a texel the kept one lacks; written beside its place and moved over it, so two processes at
    once each keep a whole one. Where the cache folder refuses the write it is kept in the spare one
    (``places.spare_cache_dir``); where neither can be written, nowhere."""
    if not _KEPT.get("light used"):
        return
    from cad._engine.atomic_replace import replace_atomic, staging

    found = _KEPT.get("light")
    payloads = _Payloads()
    scene = {**_NOTHING, "format": "environment", "light": {"environment": _look_environment(payloads)},
             "unless": len(found[1]) if found else -1}
    data, _seconds = render(scene, payloads.data)
    if not data:
        return
    from cad._state.places import make_spare_cache_dir

    name = _light_name()
    cached, spare = _light_files(name)
    for path in (cached, spare):
        if path is spare and make_spare_cache_dir() is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with staging(path) as temporary:
                temporary.write_bytes(data)
                replace_atomic(temporary, path)
            break
        except OSError:
            continue
    else:
        return
    with _LIGHT_GUARD:
        _KEPT["light"] = (name, data)
    for other in path.parent.glob("light-*.env"):
        if other != path:
            try:
                other.unlink()
            except OSError:
                pass


def warm(preview: bool) -> None:
    """The renderer made ready for a still's light, drawing nothing: its library loaded, the look's environment read
    and the light the renderer makes of it (Preview's, ``preview``) made once for the process, as the first still
    would make it. Run beside what a still reads first; what it makes is the same whoever makes it."""
    payloads = _Payloads()
    light = _preview_light(payloads) if preview else {"environment": _look_environment(payloads)}
    render({**_NOTHING, "light": light}, payloads.data)


def release() -> None:
    """What this process keeps from one still for the next given back: the look's light as the renderer made it (its
    cube map and baked texels, libcad's), the bytes it was read back from, the look's image, the shadow map, and the
    asking thread's samples (libcad's ``"release"``). Kept for the next process first (``keep_light``), so the next
    still reads the light back from the cache folder rather than make it again; what it draws is the same."""
    try:
        keep_light()
    except Exception:  # noqa: BLE001 - a light not kept is made again from the image by the next still
        pass
    with _LIGHT_GUARD:
        for key in ("light", "light used", "radiance"):
            _KEPT.pop(key, None)
    render({"format": "release"}, [])


# A scene of nothing: one pixel, its light alone asked of the renderer.
_NOTHING = {"width": 1, "height": 1, "samples": 1, "draw": [],
            "camera": {"projection": "orthographic", "eye": [0, 0, 1], "target": [0, 0, 0], "up": [0, 1, 0], "height": 1}}


def occt_depth(depth: np.ndarray) -> np.ndarray:
    """A depth picture as ``Scene._depth`` reads OCCT's back: the 8-bit picture OCCT dumps a depth into (stretched
    from its least to its most, ``(BYTE)(scale * (value - least) + 0.5)``), the two ends read as floats where the
    bytes are least and most, and the bytes put back between them."""
    least, most = float(depth.min()), float(depth.max())
    if most == least:
        least, most = 0.0, 255.0
    scale = 255.0 / (most - least)
    levels = np.floor(scale * (depth - np.float32(least)).astype(np.float64) + 0.5).astype(np.uint8).astype(np.float64)
    low_at, high_at = np.unravel_index(levels.argmin(), levels.shape), np.unravel_index(levels.argmax(), levels.shape)
    low, high = float(depth[low_at]), float(depth[high_at])
    return low + levels / 255.0 * (high - low)


_KEPT: dict[Any, Any] = {}


def _radiance() -> tuple[bytes, int, int]:
    """The look's environment as the renderer takes it: float32 RGB rows, +Z at the top (``finish.environment``), and
    its width and height; read once."""
    if "radiance" not in _KEPT:
        from cad._engine.render import finish

        radiance = finish.environment()
        _KEPT["radiance"] = (np.ascontiguousarray(radiance, "<f4").tobytes(), radiance.shape[1], radiance.shape[0])
    return _KEPT["radiance"]


def _profile() -> np.ndarray:
    """The grid's profile texture as bytes, cut short as OCCT's pixmap takes a colour (``grid.profile_texture``)."""
    if "profile" not in _KEPT:
        from cad._engine.render import grid

        _KEPT["profile"] = (np.clip(grid.profile(LOOK.backdrop), 0, 1) * 255.0).astype(np.uint8)
    return _KEPT["profile"]
