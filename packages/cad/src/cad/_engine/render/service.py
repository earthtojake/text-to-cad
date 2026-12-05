"""What a still is drawn from: an engine document (or a file read into one) held as the software
renderer draws it (``core.CoreScene``), in the process that asks for the picture.

**What it holds** (``Held``): one document -- its structure, each part's mesh (the XBM buffer, by
its key: nothing is meshed again) and each prototype's face groups (``core.part_meshes``) by its
geometry key and paints -- and the scenes drawn from them: one for the display modes and one for
Preview (Preview changes the view's lights and shading for good), made on first use. A version of
the document (``hold``) keeps the face groups of every part it shares with the last and makes only
the new ones. A picture (``draw``) is a ``snapshot.Still``: the pose (the engine's forward
kinematics, the scene's instances moved), Explode (``explode.py``), the mode and clip
(``Scene.show``), the camera (a preset, ``az:el`` or -- exactly, for ``--camera authored`` -- a
view's own camera by ``Scene.frame``; any other camera object fitted as the snapshot page fits one,
``frame_camera``), the grid, the annotation and the measurements painted as the page paints them
(``Scene.painter``), and Preview's look; answered as PNG bytes and a report.

**Who holds one**: a file's still (``stills.py``: an ``.xbf``, a STEP, a mesh file, a robot; a DXF
is a drawing, ``drawing.py``), and a build's document held in this process's memory
(``draw_here_each``: served from memory over the process's one mesh cache, meshed there, held).

Nothing is written: the verb writes the one PNG it is given.
"""

from __future__ import annotations

import gc
import json
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np

__all__ = ["Held", "draw_here_each", "frame_camera", "matte", "picture"]


def _matrix(values: list[float]) -> np.ndarray:
    return np.array(values, float).reshape(4, 4).T  # column-major, as the structure holds it


def _paints(prototype: dict[str, Any]) -> str:
    return json.dumps({"faces": prototype.get("faceColors") or {},
                       "materials": prototype.get("faceMaterials") or {}}, sort_keys=True)


# --- the camera --------------------------------------------------------------------------------


def frame_camera(scene: Any, spec: dict[str, Any], projection: str, focal_length: float,
                 padding: float = 0.04, tight: bool = True) -> dict[str, Any]:
    """A camera object (the snapshot contract's: ``position``, ``target``, ``up``, ``direction``,
    ``preset``, ``orthographicHalfHeight``, ``zoom``) on ``scene``'s view, fitted as the snapshot
    page fits one with its tight frame on (``fitOrthographicCamera`` then
    ``applyTightOrthographicFrame``, ``fitPerspectiveCamera``): its direction, up and target, then
    the frame on every placed vertex, ``padding`` of the picture each side; ``tight`` off, on the
    drawn parts' box. Its lengths (``position``, ``target``, ``orthographicHalfHeight``) are in the
    viewer's scene coordinates, as a Quick Edit packet's view carries them
    (``camera_in_millimetres``). (A view's own camera drawn exactly -- ``--camera authored``, a
    job's view with its tight frame off -- is ``Scene.frame``'s.) Sets ``scene.camera`` as
    ``Scene.frame`` does, for the overlays: set on the view by ``Scene.aim``."""
    from cad._engine.render.occt import camera_in_millimetres, direction_of, vertical_fov

    spec = camera_in_millimetres(spec, scene.millimetres_per_scene_unit)

    def vector(name: str) -> np.ndarray | None:
        value = spec.get(name)
        return None if value is None else np.array(value, float)

    # A preset or an azimuth:elevation pair, as camera.js reads one (``snapshot.parse_camera`` refused any other).
    preset = direction_of(str(spec.get("preset") or "iso").strip().lower())
    position, target = vector("position"), vector("target")
    points = scene.placed_points() if tight else scene.box_corners()
    low, high = points.min(0), points.max(0)
    centre = (low + high) / 2
    radius = max(float(np.linalg.norm(high - low)) / 2, 1.0)
    if target is None:
        target = centre
    if position is not None:
        d = position - target
    else:
        d = vector("direction") if spec.get("direction") is not None else np.array(preset[0], float)
    if not np.linalg.norm(d) > 1e-12:
        raise ValueError("camera.position must differ from camera.target")
    d = d / np.linalg.norm(d)
    up = vector("up") if spec.get("up") is not None else np.array(preset[1], float)
    zoom = float(spec.get("zoom") or 1.0)
    width, height = scene.canvas.width, scene.canvas.height
    aspect = width / height
    forward = -d
    right = np.cross(forward, up)
    if not np.linalg.norm(right) > 1e-12 and spec.get("up") is None:
        # Straight down or up with Z up implied (a 0:90 preset, a direction of [0, 0, 1]): +Y up the
        # picture, as the top and bottom presets have it.
        up = np.array(direction_of("top")[1], float)
        right = np.cross(forward, up)
    if not np.linalg.norm(right) > 1e-12:
        raise ValueError("camera.up must not lie along the direction the camera looks")
    right /= np.linalg.norm(right)
    screen_up = np.cross(right, forward)
    fov = vertical_fov(aspect, focal_length)
    if projection == "perspective":
        # three's zoom narrows the field of view.
        fov = float(np.degrees(2 * np.arctan(np.tan(np.radians(fov / 2)) / zoom)))
        if position is not None:
            eye = position
        else:
            safe = max(1 - 2 * padding, 0.1)
            vertical = np.tan(np.radians(fov / 2)) * safe
            horizontal = vertical * aspect
            relative = points - target
            depth = relative @ d
            near = max(radius / 1200, 0.01) * 2
            distance = float(max(np.max(depth + np.abs(relative @ right) / horizontal),
                                 np.max(depth + np.abs(relative @ screen_up) / vertical), np.max(depth + near)))
            eye = target + d * distance
        scale = None
    else:
        safe = max(1 - 2 * padding, 0.1)
        xs, ys = points @ right, points @ screen_up
        half = max((ys.max() - ys.min()) / (2 * safe), (xs.max() - xs.min()) / (2 * aspect * safe), 1e-6) / zoom
        if spec.get("orthographicHalfHeight"):
            half /= zoom  # the page's camera keeps a given half height's zoom over the frame it fits
        middle = right * (xs.max() + xs.min()) / 2 + screen_up * (ys.max() + ys.min()) / 2
        target = middle + d * float(target @ d)
        eye = target + d * radius * 4
        scale = 2 * half
    return scene.aim({"fov": fov, "direction": d, "up": screen_up, "right": right, "eye": eye, "target": target,
                      "projection": projection, "scale": scale})


def view_of(scene: Any) -> dict[str, Any]:
    """The camera a picture was drawn from, where its fit settled, as a job's view holds one
    (``position``, ``target``, ``up`` and, orthographic, ``orthographicHalfHeight``, in the viewer's
    scene coordinates: ``camera_in_millimetres``): given back as a job's ``camera`` with
    ``output.tightFrame`` false it is drawn exactly so, with no fit, which is how several pictures
    share one frame whatever each shows."""
    camera, factor = scene.camera, scene.millimetres_per_scene_unit
    view = {"position": [float(value) / factor for value in camera["eye"]],
            "target": [float(value) / factor for value in camera["target"]],
            "up": [float(value) for value in camera["up"]]}
    if camera.get("scale") is not None:
        view["orthographicHalfHeight"] = float(camera["scale"]) / 2 / factor
    return view


# --- the picture -------------------------------------------------------------------------------


def _linear(srgb: np.ndarray) -> np.ndarray:
    return np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)


def _srgb(linear: np.ndarray) -> np.ndarray:
    return np.where(linear <= 0.0031308, linear * 12.92, 1.055 * np.power(linear, 1 / 2.4) - 0.055)


def matte(canvas: Any, paint: Callable[[np.ndarray], None] | None,
          backdrop: Callable[[Any], None]) -> np.ndarray:
    """The view drawn on nothing (a job's ``output.transparent``), as RGBA bytes: the renderer's backdrop is a
    fill it draws whole, so the view is drawn twice -- on black, then on white (``backdrop`` sets one,
    and None its own again), each painted -- and each pixel's coverage read from the two in linear
    light (where the renderer blends), its colour the black frame's over that coverage."""
    frames = []
    try:
        for colour in ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)):
            backdrop(colour)
            frame = canvas.frame()
            if paint is not None:
                paint(frame)
            frames.append(_linear(frame.astype(np.float64) / 255.0))
    finally:
        backdrop(None)
    black, white = frames
    alpha = np.clip(1.0 - (white - black).mean(-1), 0.0, 1.0)
    colour = np.clip(black / np.maximum(alpha, 1e-6)[..., None], 0.0, 1.0)
    return np.rint(np.concatenate([_srgb(colour), alpha[..., None]], -1) * 255).astype(np.uint8)


def finished(still: Any) -> dict[str, Any]:
    """How a picture was finished, for its report: on nothing, on a colour of its own, supersampled; nothing
    when none of them."""
    return {**({"transparent": True} if still.transparent else {}),
            **({"background": still.background} if still.background else {}),
            **({"renderScale": still.scale} if still.scale != 1 else {})}


def picture(canvas: Any, paint: Callable[[np.ndarray], None] | None, still: Any,
            backdrop: Callable[[Any], None]) -> bytes:
    """The view drawn as a still asks it, as PNG bytes: painted over (``paint``), on nothing when
    it is ``transparent`` (``matte``), and -- drawn ``scale`` times its size, supersampled -- brought
    down to its size, each pixel the mean of those it covers. What the engine draws in pixels (ink,
    text, Measure, the grid) is drawn as heavy against the picture at any scale; the renderer's lines
    (edges, a drawing's hairlines) stay their width in pixels of the larger frame, so they come out finer."""
    from cad._engine.render.png import encode

    if still.transparent:
        frame = matte(canvas, paint, backdrop)
    else:
        frame = canvas.frame()
        if paint is not None:
            paint(frame)
    width, height = still.size
    if frame.shape[1] != width or frame.shape[0] != height:
        from PIL import Image

        if frame.shape[2] == 4:  # averaged premultiplied, so no colour of nothing bleeds into an edge
            image = Image.fromarray(frame, "RGBA").convert("RGBa").resize((width, height), Image.Resampling.BOX)
            frame = np.asarray(image.convert("RGBA"))
        else:
            frame = np.asarray(Image.fromarray(frame, "RGB").resize((width, height), Image.Resampling.BOX))
    return encode(frame)


# --- a document, held ----------------------------------------------------------------------------


class Held:
    """One document as the stills hold it (see the module docstring), drawn by the software renderer
    (``core.CoreScene``) in the process that asks."""

    def __init__(self, path: Path, name: str | None = None) -> None:
        self.path = Path(path)
        # What a picture's refusals call the document: its file's name, or the model's own for a build's
        # document that no file holds, drawn under a stand-in path (``snapshot._occt``).
        self.name = name or self.path.name
        self.structure: dict[str, Any] | None = None
        self.version: str | None = None
        self.buffers: dict[str, bytes] = {}
        self.shapes: dict[tuple[str, str], Any] = {}
        self.scenes: dict[bool, Any] = {}  # Preview or not: a scene
        self.kept: dict[bool, list[Any]] = {}  # what Preview's look shows for good (its floor)
        self.last: tuple[dict[str, Any], tuple[int, int]] | None = None  # the modes' last display and size
        # A file read by its reader (``open``): how it poses (a robot's), what it read, what it warned.
        self.kind: str | None = None
        self.poser: Any = None
        self.files: dict[str, Any] = {}
        self.warnings: list[str] = []

    def open(self) -> dict[str, Any]:
        """The file at ``path`` read by its reader (``formats.read``: a mesh file, a robot) and held
        as a document is: what ``hold`` answers, the files read and their stamps, the warnings."""
        from cad._engine import formats

        started = time.perf_counter()
        found = formats.read(self.path)
        read = round((time.perf_counter() - started) * 1000)
        self.kind, self.poser, self.files, self.warnings = found.kind, found.pose, found.files, found.warnings
        held = self.hold(found.structure, found.buffers, found.shapes)
        return {**held, "readMs": read, "kind": found.kind, "files": found.files, "warnings": found.warnings}

    def hold(self, structure: dict[str, Any], buffers: dict[str, bytes], shapes: dict[str, Any] | None = None) -> dict[str, Any]:
        """A version of the document: its structure and the meshes of the parts this lacks. The
        shapes of every part it shares with the last are kept and the new are made now (``shapes``:
        those a reader made already, by key: a GLB's textured parts); a scene of the modes that was
        drawn is made again from them now too, its presentations computed for the display it last
        showed, so the next picture waits on neither."""
        from cad._engine.mesh_format import Mesh

        from cad._engine.render.core import part_meshes as part

        started = time.perf_counter()
        keys = {p["key"] for p in structure["prototypes"]}
        kept = {key: data for key, data in {**self.buffers, **buffers}.items() if key in keys}
        missing = sorted(keys - set(kept))
        if missing:  # refused whole: what this holds stays as it was
            raise KeyError(f"no mesh of part{'s' if len(missing) > 1 else ''} {', '.join(missing)}")
        self.buffers = kept
        wanted = {(p["key"], _paints(p)): p for p in structure["prototypes"]}
        made = 0
        for found, prototype in wanted.items():
            if found not in self.shapes:
                given = (shapes or {}).get(found[0])
                self.shapes[found] = given if given is not None else \
                    part(prototype, Mesh.from_bytes(self.buffers[found[0]]))
                made += 1
        for gone in set(self.shapes) - set(wanted):
            del self.shapes[gone]
        again = False
        if structure.get("version") != self.version or self.structure is None:
            again = False in self.scenes and self.last is not None
            self.close()
        self.structure, self.version = structure, structure.get("version")
        if again:
            assert self.last is not None
            display, size = self.last
            scene, _fresh = self._scene(False, size)
            scene.explode(0)
            scene.show(display)
        return {"parts": len(wanted), "made": made, "kept": len(wanted) - made, "scene": again,
                "ms": round((time.perf_counter() - started) * 1000)}

    def close(self) -> None:
        """Let go of the scenes, at once and whole, between pictures: each canvas closed, then the
        scenes collected here and now (a scene collected while another draws takes that one's
        environment map with it). The meshes and shapes stay."""
        if not self.scenes:
            return
        for scene in self.scenes.values():
            scene.clear_overlays()
            scene.canvas.close()
        self.scenes.clear()
        self.kept.clear()
        gc.collect()

    def _scene(self, preview: bool, size: tuple[int, int]) -> tuple[Any, bool]:
        from cad._engine.render.core import CoreScene as Scene

        scene = self.scenes.get(preview)
        if scene is not None:
            return scene, False
        assert self.structure is not None
        parts = [self.shapes[(p["key"], _paints(p))] for p in self.structure["prototypes"]]
        scene = self.scenes[preview] = Scene(self.path, self.buffers, size=size, structure=self.structure, parts=parts)
        return scene, True

    def draw(self, still: Any) -> tuple[bytes, dict[str, Any]]:
        """``still`` (a ``snapshot.Still``) drawn: the PNG's bytes and what was drawn."""
        from cad._engine.mechanism import posed_structure
        from cad._engine.render.occt import FOCAL_LENGTH
        from cad._engine.snapshot import SnapshotRefused, exploded_amount, hidden_instances, refusals

        if self.structure is None:
            raise RuntimeError("the renderer holds no document")
        started = time.perf_counter()
        timings: dict[str, int] = {}
        shown, posed = self.structure, None
        if still.pose is not None:
            if self.kind is not None and self.poser is None:
                raise SnapshotRefused(f"--pose poses a mechanism; {self.name} is a mesh and has none", part="pose")
            try:
                shown = (self.poser or posed_structure)(self.structure, still.pose)
            except ValueError as error:  # mechanism.KinematicsError: what the pose names wrong, by name
                raise SnapshotRefused(f"--pose: {error}", part="pose") from None
            posed = shown["kinematics"]["pose"]
        refusals(still, shown, self.name)
        hidden = hidden_instances(shown, still.display, self.name)
        clock = time.perf_counter()
        scene, fresh = self._scene(still.preview, still.drawn)
        if fresh:
            timings["sceneMs"] = round((time.perf_counter() - clock) * 1000)
        scene.canvas.width, scene.canvas.height = still.drawn  # supersampled, brought down after (``picture``)
        if scene.background != still.background:  # the colour it stands on: this picture's, never the last one's
            scene.background = still.background
            scene.backdrop(None)
        # The pose moves the instances: the structure and matrices the scene places them by.
        scene.structure, scene.matrices = shown, [_matrix(instance["matrix"]) for instance in shown["instances"]]
        scene.hidden = hidden  # hidden and isolated parts: every look leaves them out
        clock = time.perf_counter()
        scene.clear_overlays(keep=self.kept.get(still.preview, ()))
        scene.grid(False)
        display = dict(still.display)
        if not still.preview:
            self.last = (display, still.size)
        scene.explode(exploded_amount(display))
        scene.show(display, preview=still.preview)
        timings["presentMs"] = round((time.perf_counter() - clock) * 1000)
        clock = time.perf_counter()
        lens = display.get("camera") or {}
        projection = lens.get("projection") or ("perspective" if still.preview else "orthographic")
        focal_length = float(lens.get("focalLength") or FOCAL_LENGTH)
        camera = still.camera if still.camera is not None else "iso"
        if isinstance(camera, str):
            scene.frame(camera, projection, focal_length, padding=still.padding, tight=still.tight)
            name = camera
        elif still.exact:
            scene.frame(camera, projection, focal_length)  # a view's own camera, placed as it is
            name = "authored"
        else:
            frame_camera(scene, camera, projection, focal_length, still.padding, still.tight)
            name = str(camera.get("name") or "custom")
        if display.get("grid"):
            scene.grid(True)
        if still.annotation:
            scene.annotate(still.annotation)
        if still.measurements:
            scene.measure(still.measurements)
        if still.preview and still.preview not in self.kept:
            before = len(scene.overlays)
            scene.preview_look()
            self.kept[True] = scene.overlays[before:]  # what it shows for good (its studio is the scene's)
        elif still.preview:
            scene.restage()  # the floor's shadow follows a pose or Explode
        timings["frameMs"] = round((time.perf_counter() - clock) * 1000)
        clock = time.perf_counter()
        scene.canvas.seconds = 0.0
        data = picture(scene.canvas, scene.painter(), still, scene.backdrop)
        timings["drawMs"] = round((time.perf_counter() - clock) * 1000)
        from cad._engine.render.core import samples_for

        # What the renderer drew for, of the draw, and the samples a pixel it drew.
        timings["softwareMs"] = round(scene.canvas.seconds * 1000)
        drawn_by = {"renderer": "software", "samples": samples_for(*still.drawn)}
        timings["renderMs"] = round((time.perf_counter() - started) * 1000)
        unmeshed = {p.get("name") or p["key"]: p["unmeshed"] for p in self.structure["prototypes"] if p.get("unmeshed")}
        untextured = {p.get("name") or p["key"]: p["untextured"] for p in self.structure["prototypes"]
                      if p.get("untextured")}
        return data, {"width": still.size[0], "height": still.size[1], **finished(still), "camera": name,
                      "settledCamera": view_of(scene), "projection": projection,
                      "displayMode": display.get("mode", "solid"), "preview": still.preview,
                      "parts": len(self.structure["prototypes"]), "instances": len(shown["instances"]),
                      "unmeshed": unmeshed, **({"untextured": untextured} if untextured else {}),
                      "pose": posed, "exploded": exploded_amount(display) or None,
                      **drawn_by, **({"font": ", ".join(sorted(scene.fonts))} if scene.fonts else {}),
                      **({"kind": self.kind, "warnings": self.warnings} if self.kind else {}), "timings": timings}


def _drawn(held: Any, stills: list[Any]) -> list[tuple[bytes, dict[str, Any]]]:
    """Each still drawn from what ``held`` holds, the snapshot's ``draw`` stage said before each
    (``progress.say``: counted when there are several)."""
    from cad._engine.progress import say

    drawn = []
    for index, still in enumerate(stills):
        say("draw", count=[index, len(stills)] if len(stills) > 1 else None)
        drawn.append(held.draw(still))
    return drawn


def draw_here_each(document: Path, stills: list[Any], *, source: Any) -> list[tuple[bytes, dict[str, Any]]]:
    """The stills of a build's document held in this process's memory (``source``, a job's pictures of it): each
    part's mesh taken from the process's one mesh cache, else meshed here by libcad (``stills.mesh_parts``, as a
    reader meshes a file's parts), and drawn in software from what was held (``stills.draw_held``). A mesh file a
    worker exports (``source.mesh``: triangles, no B-rep) is read by its reader, as a file's still is
    (``stills.draw_each``). Where it is goes to this process's job (``progress.say``)."""
    from cad._engine.progress import say
    from cad._engine.render.stills import draw_each, draw_held, mesh_parts, meshed_structure
    from cad._engine.serve import MESHES

    if source.mesh is not None:
        return draw_each(document, stills)
    started = time.perf_counter()
    say("scene", detail=document.name)
    shapes = {p["key"]: source.shape_data(p["key"]) for p in source.structure["prototypes"]}
    made: dict[str, tuple[bytes, dict[str, str]]] = {}
    for key in shapes:
        buffer = MESHES.get(key)
        if buffer is not None:
            made[key] = (buffer, dict(MESHES.unmeshed(key) or {}))
    served = time.perf_counter()
    meshed = mesh_parts(document, {key: shape for key, shape in shapes.items() if key not in made})
    for key, (buffer, unmeshed) in meshed.items():
        MESHES.put(key, buffer, unmeshed)
    made.update(meshed)
    structure = meshed_structure(source.structure, made)
    buffers = {key: buffer for key, (buffer, _unmeshed) in made.items()}
    stand_in = getattr(source, "path", None) is None  # a build's document, no file of it
    seconds = time.perf_counter() - served
    timings = {"serveMs": round((served - started) * 1000), "meshMs": round(seconds * 1000)}
    drawn = draw_held(document, structure, buffers, stills, structure.get("name") if stand_in else None)
    for _data, report in drawn:
        report["timings"] = {**timings, **report["timings"]}
        report["mesh"] = {"parts": len(shapes), "meshed": len(meshed), "seconds": round(seconds, 4),
                          "mode": "inline"}
    return drawn
