"""What a still of an engine document shows, and how: the scene's decisions, which the software
renderer's scene (``core.CoreScene``) draws. Named for the OCCT viewer whose numbers it keeps --
its camera's scale and field of view (``occt_scale``, ``occt_fov``), its polygon offsets -- so a
still is the picture the viewer's own look gives.

- The document is read (``document.Loaded``: structure, names, colours, the mechanism) and every
  part's mesh is the engine's XBM buffer, its face groups by paint (``core.part_meshes``).
- Modes as the viewer's Display menu (``viewSettings.js``): solid (faces and every CAD edge),
  shaded (faces), parts (solid, each instance a colour of the workbench palette), xray (faces at
  0.22 opacity, every edge over them), hidden-line (faces in the backdrop's colour hiding the edges
  behind them), wireframe (every edge). A robot description's link meshes (``ROBOTS``) are drawn in solid and
  parts as the viewer draws them, faces alone: an STL's edges are its triangles' folds, which on a thin
  curved part (a cable's wires, tessellated at the engine's 28.5 degrees) are lines a pixel apart that hide
  its colour; the line modes draw them.
- Camera as the snapshot page's (``renderMeshScene.js``): a preset's or ``az:el``'s direction,
  orthographic with the tight frame (every placed vertex projected, padding 0.04), or perspective
  (``display.camera.projection``, 48 degrees, the same tight fit); or a prompt view's camera
  (``{position, target, up, orthographicHalfHeight}``), placed as it is.
- The pose: the engine's forward kinematics (``mechanism.posed_structure``); Explode: the
  viewer's own explode layout (``explode.py``); ``display.clip``: a plane, its cut capped as the
  viewer caps it (``clip.py``); the annotation and the measurements drawn as the viewer draws
  them: strokes as screen-width strips, a text mark's words (the viewer's face, set and rasterised
  as its canvas is, ``text.py``) on its quad, Measure's dimensions painted over the frame in
  screen space (``overlay.py``).
- Preview: physically based shading, an image-based environment, a key light with shadows on a
  floor that runs past the frame, the backdrop the floor's own colour as drawn, so the two meet
  without an edge; a part with a material in the material the modes draw it in (``finish.py``).
"""

from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Any

import numpy as np

from cad._engine.mesh_format import Mesh
from cad._engine.render.look import LOOK
from cad._engine.render.shapes import LINES, FaceGroup

MODES = ("solid", "shaded", "parts", "xray", "hidden-line", "wireframe")
#: The robot descriptions (``formats.robot``): their link meshes draw no edges where the faces are lit.
ROBOTS = frozenset({"urdf", "srdf"})
PRESETS = {
    "front": ((0, -1, 0), (0, 0, 1)), "back": ((0, 1, 0), (0, 0, 1)), "right": ((1, 0, 0), (0, 0, 1)),
    "left": ((-1, 0, 0), (0, 0, 1)), "top": ((0, 0, 1), (0, 1, 0)), "bottom": ((0, 0, -1), (0, 1, 0)),
    "iso": ((1, -1, 0.8), (0, 0, 1)),
}
# The regular modes' numbers are the look's (``look.py``), which the viewer draws by too, its
# backdrop among them: every snapshot of a 3D document stands on BACKGROUND, flat.
BACKGROUND = LOOK.backdrop
EDGE = dict(LOOK.edge_colours)
DEFAULT_FILL = LOOK.fill
PARTS = LOOK.palette
REFERENCE_HEIGHT = 900  # an annotation's ink is as heavy against the picture as on a viewer this tall
PADDING = 0.04
# A face's step in the depth test (``Aspect_POM_Fill``'s factor and units). One that writes depth steps back a
# hair, so the edges on it win; a see-through one, which writes none, a hair forward, so where it lies on an
# opaque face (a diffuser on its baffle) it is in front of it at every pixel, where at one depth the two would be
# decided pixel by pixel by how each one's triangles round their depth, in shards. The viewer's rule (the bundled
# ``@cad/core``'s ``lib/viewer/surfaceLook.js``, ``SEE_THROUGH_OFFSET``).
EDGES_WIN_OFFSET = (1.0, 1.0)
SEE_THROUGH_OFFSET = (0.0, -4.0)
FOCAL_LENGTH = 50.0  # the view's default camera.focalLength (viewSettings.js), on three's 35 mm film gauge
# Preview's studio is the viewer's, light (viewSettings.js previewDefaults, photographicStudioRig.js),
# drawn only in a still asked for Preview (``snapshot(preview=True)``, ``cad snapshot --preview``):
# the backdrop its pale blue-grey, lifted toward white behind the middle of the frame and shaded
# toward its corners (a dark and a light colour's share) and above the horizon (studioBackdrop.js);
BACKDROP = "#eef1f5"
BACKDROP_LIFT, BACKDROP_SHADE, BACKDROP_WALL = 0.07, (0.38, 0.1), 0.6
# the floor at the model's lowest point, #dde2e8 at 60%, full to 1.6 of the model's reach and gone at 6.
# OCCT draws it unlit in the colour the viewer's Preview draws it (its #dde2e8 lit by the studio and
# tone-mapped, a step lighter), read off the viewer's own Preview pictures;
FLOOR_COLOUR = "#e2e7ed"
FLOOR_OPACITY = 0.6
FLOOR_FADE = (1.6, 6.0)
# the floor's shadow (studioContactShadow.js): its square reaching 0.85 of the model's height past its
# footprint, occlusion reaching 0.5 of that height; contact, occlusion and the key's shadow near
# and far at these strengths, blurred narrow, medium and wide by these shares of the square; the
# key the viewer's (rotation 0). Baked here at SHADOW_TEXELS a side (the viewer: 512, the same blurs).
CONTACT_REACH, CONTACT_HEIGHT = 0.85, 0.5
CONTACT_STRENGTH = (0.75, 0.5, 0.75, 0.35)
CONTACT_BLUR = (0.012, 0.03, 0.06)
KEY_DIRECTION = (-0.35, -1.0, 1.5)
SHADOW_TEXELS = 160
# Its light is the viewer's rig too (photographicStudioRig.js): the key, a light of KEY_ILLUMINANCE from
# KEY_DIRECTION, and around the model the studio the regular modes reflect (``look.py``'s ``studio.hdr``:
# the viewer's room and its softboxes, baked), here at the viewer's full strength. OCCT bakes the
# environment's reflections by sampling, into a map 2 to this power a side with this many samples a texel:
# its own 512 texels at 256 samples leave a flat metal face mottled under sources this much brighter than
# their room.
KEY_ILLUMINANCE = 2.4
STUDIO_BAKE = {"PbrEnvPow2Size": 7, "PbrEnvBakingSpecNbSamples": 4096}


def occt_scale(height: float, aspect: float) -> float:
    """OCCT's orthographic scale for a view ``height`` tall: the scale is the view's height, or its
    width when the picture is taller than wide."""
    return height if aspect >= 1 else height * aspect


def occt_fov(fov: float, aspect: float) -> float:
    """OCCT's field of view for a vertical one of ``fov`` degrees: like its scale, OCCT's field of
    view spans the width when the picture is taller than wide."""
    return fov if aspect >= 1 else math.degrees(2 * math.atan(math.tan(math.radians(fov) / 2) * aspect))


def vertical_fov(aspect: float, focal_length: float = FOCAL_LENGTH) -> float:
    """three's ``PerspectiveCamera.setFocalLength``: the film's height is the gauge over the aspect."""
    return math.degrees(2 * math.atan(0.5 * (35.0 / max(aspect, 1.0)) / focal_length))


def _matrix(values: list[float]) -> np.ndarray:
    return np.array(values, float).reshape(4, 4).T  # column-major, as WebGL reads it


def direction_of(camera: str) -> tuple[np.ndarray, np.ndarray]:
    """A preset's or ``azimuth:elevation``'s direction (target to eye) and up, as ``camera.js``."""
    if camera in PRESETS:
        direction, up = PRESETS[camera]
    else:
        azimuth, elevation = (math.radians(float(part)) for part in camera.split(":"))
        direction = (math.sin(azimuth) * math.cos(elevation), -math.cos(azimuth) * math.cos(elevation),
                     math.sin(elevation))
        up = (0, 0, 1)
    d = np.array(direction, float)
    return d / np.linalg.norm(d), np.array(up, float)


def camera_in_millimetres(camera: dict[str, Any], factor: float) -> dict[str, Any]:
    """A camera object's lengths -- ``position``, ``target`` and ``orthographicHalfHeight`` -- in the
    scene's millimetres, from the viewer's scene coordinates (``factor`` millimetres each:
    ``Scene.millimetres_per_scene_unit``), which a Quick Edit packet's view carries and ``--camera``
    takes: a document's and a GLB's millimetres, a robot's metres, a 3MF's declared unit. ``up``,
    ``direction``, ``zoom``, ``preset`` and ``name`` carry no length. The camera itself at 1."""
    if factor == 1.0:
        return camera
    scaled = dict(camera)
    for key in ("position", "target"):
        if camera.get(key) is not None:
            scaled[key] = [float(value) * factor for value in camera[key]]
    if camera.get("orthographicHalfHeight") is not None:
        scaled["orthographicHalfHeight"] = float(camera["orthographicHalfHeight"]) * factor
    return scaled



class Scene:
    """A document on a canvas, as the stills decide what to draw of it: what ``show`` shows (``plan``), where
    ``frame`` puts the camera, the ink, Measure, Explode and Preview's studio. How it is put up and drawn --
    ``_canvas``, ``_part``, ``_put_up``, ``_clip``, ``aim``, ``project``, ``_stage``, ``_depth`` and the rest
    -- is the renderer's scene's (``core.CoreScene``). ``parts``: each prototype's face groups
    (``core.part_meshes``) already made, by index (``service.Held``), else made here."""

    def __init__(self, path: Path, buffers: dict[str, bytes], *, size: tuple[int, int] = (1600, 1200),
                 structure: dict[str, Any] | None = None, pose: Any = None, parts: list[Any] | None = None) -> None:
        self.timings: dict[str, float] = {}
        clock = time.perf_counter()
        self.path = Path(path)
        if structure is None:
            from cad._engine.document import Loaded

            structure = Loaded(self.path).structure()
        self.rest_structure = structure
        if pose is not None:
            from cad._engine.mechanism import posed_structure

            structure = posed_structure(structure, pose)
        self.structure = structure
        # The millimetres one of the file's units is (``formats.assemble``): a document's are millimetres
        # (1), a robot's and a GLB's metre 1000. A length asked of the file -- where ``display.clip.at``
        # stands -- is in that unit, as the viewer reads one (``sceneUnits.js``).
        self.millimetres_per_unit = float(structure.get("millimetresPerUnit") or 1.0)
        # And one of the viewer's scene coordinates: the file's unit, but a GLB's millimetre (the viewer
        # draws glTF's metres as millimetres). A Quick Edit packet's camera, Measure's points and the ink
        # are in those coordinates (``camera_in_millimetres``, ``measure``, ``annotate``).
        self.millimetres_per_scene_unit = float(structure.get("millimetresPerSceneUnit") or self.millimetres_per_unit)
        self.timings["read"] = time.perf_counter() - clock
        clock = time.perf_counter()
        self.canvas = self._canvas(size)
        self.timings["context"] = time.perf_counter() - clock
        clock = time.perf_counter()
        self.prototypes = structure["prototypes"]
        self.meshes = {p["key"]: Mesh.from_bytes(buffers[p["key"]]) for p in self.prototypes}
        self.parts = list(parts) if parts is not None else [self._part(p, self.meshes[p["key"]])
                                                            for p in self.prototypes]
        self.timings["shapes"] = time.perf_counter() - clock
        self.matrices = [_matrix(instance["matrix"]) for instance in structure["instances"]]
        self.rest = [_matrix(instance["matrix"]) for instance in self.rest_structure["instances"]]
        self.boxes = {}
        for index, prototype in enumerate(self.prototypes):
            positions = self.meshes[prototype["key"]].positions
            if len(positions):
                self.boxes[index] = (positions.min(0).astype(float), positions.max(0).astype(float))
        self.offsets: dict[int, np.ndarray] = {}
        self.sources: dict[tuple, Any] = {}
        # The flat colour a picture asked to stand on (a job's ``output.background``, ``#rrggbb``); None: the look's.
        self.background: str | None = None
        self.shown: list[Any] = []
        # The instances a picture leaves out (``display.hidden``, ``display.isolated``): not
        # shown, framed, capped or shadowed.
        self.hidden: frozenset[int] = frozenset()
        self.carriers: dict[int, Any] = {}  # each prototype's cap carrier, made on the first clip (``clip.py``)
        self.caps: list[Any] = []  # the carriers shown, each an instance's (``clip.py``)
        self.overlays: list[Any] = []
        self.structures: list[Any] = []  # presentations made below AIS: the text quads
        self.text_quads: list[tuple[np.ndarray, str]] = []  # their world corners and colours
        self.screen_marks: list[dict[str, Any]] = []  # painted over the frame: Measure's
        self.fonts: set[str] = set()  # the faces the words of the frame were set in (text.face_source)
        self.stage: list[Any] = []  # Preview's studio: its floor and the floor's shadow
        self.studio = False
        self.behind: tuple[float, ...] | None = None  # the flat colour behind the model (``backdrop``); None: its own
        self.staged = b""  # the placements its shadow was baked for
        self.mode = None
        self.display: dict[str, Any] = {}
        self.preview = False
        self.colour_only = False  # the view's rig: X-ray's colour-only one, else the look's own
        self._setup_view()

    # --- sources: one presentation per part and look ----------------------------------------

    def _material_of(self, index: int, group: Any) -> Any:
        """The structure's material for a part's face group: the part's, or a paint's own."""
        prototype = self.prototypes[index]
        if group is None:
            return prototype.get("material")
        if isinstance(group, FaceGroup):
            return self.parts[index].materials.get(group)
        paints = prototype.get("faceMaterials") or {}
        ordinal = next((key for key, value in (prototype.get("faceColors") or {}).items() if tuple(value) == group), None)
        return paints.get(ordinal)  # a paint without a material of its own is its colour alone, as the viewer's

    # --- what is shown ----------------------------------------------------------------------

    def placement(self, index: int) -> np.ndarray:
        matrix = self.matrices[index]
        offset = self.offsets.get(index)
        if offset is not None:
            matrix = matrix.copy()
            matrix[:3, 3] += offset
        return matrix

    def show(self, display: dict[str, Any] | None = None, *, preview: bool = False) -> float:
        """Show every instance in ``display``'s mode (or Preview's look); the seconds it took to
        build what is shown (presentations computed on first use, then shared)."""
        clock = time.perf_counter()
        display = dict(display or {})
        mode = "solid" if preview else display.get("mode", "solid")
        self._take_down()
        self.mode, self.display, self.preview = mode, display, preview
        look = self.look()
        if not preview:  # Preview's look puts up its own (``preview_look``)
            self._rig(look == "xray")
        self._put_up(self.plan(), look)
        self._clip(display.get("clip"))
        seconds = time.perf_counter() - clock
        self.timings["present"] = seconds
        return seconds

    def look(self) -> str:
        """How the faces shown are lit: ``hidden`` (hidden-line's, the backdrop's colour), ``xray`` (the
        colour-only model), ``pbr`` (Preview's) or ``lit`` (the look's own)."""
        mode = self.mode
        return "hidden" if mode == "hidden-line" else "xray" if mode == "xray" else "pbr" if self.preview else "lit"

    def plan(self) -> list[tuple[str, int, int, Any, Any]]:
        """What ``show`` puts up for the mode shown, in the order it is drawn: per instance not hidden, each face
        group of its part (``("faces", instance, prototype, group, colour)``) and each edge class drawn
        (``("edges", instance, prototype, class, None)``). Every renderer draws this list."""
        mode, display, preview = self.mode, self.display, self.preview
        faces = mode != "wireframe"
        edges = not preview and mode != "shaded" and not (mode in ("solid", "parts")
                                                          and self.structure.get("kind") in ROBOTS)
        # ``display.edges``: the edge classes drawn (``snapshot.EDGE_CLASSES``); every class without it.
        classes = (display.get("edges") or {}).get("classes") or LINES
        found: list[tuple[str, int, int, Any, Any]] = []
        for index, instance in enumerate(self.structure["instances"]):
            if index in self.hidden:
                continue
            p = instance["prototype"]
            part = self.parts[p]
            rgba = instance.get("color") or self.prototypes[p].get("color")
            rgba = tuple(rgba) if rgba else None
            if mode == "parts":
                rgba = PARTS[instance.get("palette", index) % len(PARTS)]
            if faces:
                for group in part.faces:
                    color = rgba if group is None or mode == "parts" else (
                        (group.color if group.color is not None else rgba)
                        if isinstance(group, FaceGroup) else group)
                    found.append(("faces", index, p, group, color))
            if edges:
                for line in LINES:
                    if line in part.edges and line in classes:
                        found.append(("edges", index, p, line, None))
        return found

    # --- clip --------------------------------------------------------------------------------

    def rest_bounds(self) -> tuple[np.ndarray, np.ndarray]:
        from cad._engine.render.explode import placed_box

        boxes = [placed_box(self.boxes[i["prototype"]], m) for i, m in zip(self.rest_structure["instances"], self.rest)
                 if i["prototype"] in self.boxes]
        return np.min([b[0] for b in boxes], 0), np.max([b[1] for b in boxes], 0)

    # --- camera ------------------------------------------------------------------------------

    def placed_points(self) -> np.ndarray:
        chunks = []
        for index, instance in enumerate(self.structure["instances"]):
            if index in self.hidden:
                continue
            positions = self.meshes[self.prototypes[instance["prototype"]]["key"]].positions
            if len(positions):
                m = self.placement(index)
                chunks.append(positions.astype(float) @ m[:3, :3].T + m[:3, 3])
        return np.concatenate(chunks)

    def _pinned(self, camera: dict[str, Any], projection: str, focal_length: float) -> dict[str, Any]:
        """A camera as a prompt's view holds it (``{position, target, up, orthographicHalfHeight}``,
        ``annotation/views.js``, its lengths in the viewer's scene coordinates: ``camera_in_millimetres``),
        placed as it is, the way the snapshot page places one (``fitOrthographicCamera``: the
        half-height the vertical half-extent, no fit, no padding)."""
        camera = camera_in_millimetres(camera, self.millimetres_per_scene_unit)
        eye, target = np.array(camera["position"], float), np.array(camera["target"], float)
        up = np.array(camera.get("up") or (0.0, 0.0, 1.0), float)
        d = (eye - target) / (np.linalg.norm(eye - target) or 1.0)
        right = np.cross(-d, up)
        right /= np.linalg.norm(right) or 1.0
        screen_up = np.cross(right, -d)
        aspect = self.canvas.width / self.canvas.height
        scale = None
        if projection != "perspective":
            scale = 2 * float(camera["orthographicHalfHeight"]) / float(camera.get("zoom") or 1.0)
        return self.aim({"fov": vertical_fov(aspect, focal_length), "direction": d, "up": screen_up, "right": right,
                         "eye": eye, "target": target, "projection": projection, "scale": scale})

    def box_corners(self) -> np.ndarray:
        """The eight corners of the box of every part drawn, placed (``fitOrthographicCamera``'s fit)."""
        from cad._engine.render.explode import placed_box

        boxes = [placed_box(self.boxes[i["prototype"]], self.placement(n))
                 for n, i in enumerate(self.structure["instances"])
                 if i["prototype"] in self.boxes and n not in self.hidden]
        lo, hi = np.min([b[0] for b in boxes], 0), np.max([b[1] for b in boxes], 0)
        return np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])

    def frame(self, camera: str | dict[str, Any] = "iso", projection: str = "orthographic",
              focal_length: float = FOCAL_LENGTH, *, padding: float = PADDING, tight: bool = True) -> dict[str, Any]:
        """The snapshot page's framing: the direction a preset or ``az:el`` names, then the tight
        frame on every placed vertex (orthographic), or the perspective fit on the same points, with
        ``padding`` of the picture each side (a job's ``output.padding``); ``tight`` off (a job's
        ``output.tightFrame``) fits the drawn parts' box instead. Or a prompt view's own camera,
        placed as it is (``_pinned``)."""
        if isinstance(camera, dict):
            return self._pinned(camera, projection, focal_length)

        d, up = direction_of(camera)
        forward = -d
        right = np.cross(forward, up)
        right /= np.linalg.norm(right)
        screen_up = np.cross(right, forward)
        if not tight or (self.mode == "wireframe" and projection != "perspective"):
            # The page's tight frame fits the meshes it draws; Wireframe draws none, so the page
            # falls back to the scene's box (``fitOrthographicCamera``): its eight corners.
            points = self.box_corners()
        else:
            points = self.placed_points()
        width, height = self.canvas.width, self.canvas.height
        aspect = width / height
        safe = max(1 - 2 * padding, 0.1)
        low, high = points.min(0), points.max(0)
        centre = (low + high) / 2
        radius = float(np.linalg.norm(high - low)) / 2 or 1.0
        fov = vertical_fov(aspect, focal_length)
        if projection == "perspective":
            vertical = math.tan(math.radians(fov / 2)) * safe
            horizontal = vertical * aspect
            relative = points - centre
            depth = relative @ d
            near = max(radius / 1200, 0.01) * 2
            distance = float(max(np.max(depth + np.abs(relative @ right) / horizontal),
                                 np.max(depth + np.abs(relative @ screen_up) / vertical), np.max(depth + near)))
            target, eye = centre, centre + d * distance
            scale = None
        else:
            xs, ys = points @ right, points @ screen_up
            half = max((ys.max() - ys.min()) / (2 * safe), (xs.max() - xs.min()) / (2 * aspect * safe), 1e-6)
            mid = right * (xs.max() + xs.min()) / 2 + screen_up * (ys.max() + ys.min()) / 2
            target = mid + d * float(centre @ d)
            eye = target + d * radius * 4
            scale = 2 * half
        return self.aim({"fov": fov, "direction": d, "up": screen_up, "right": right, "eye": eye, "target": target,
                         "projection": projection, "scale": scale})

    # --- grid, explode, overlays -----------------------------------------------------------------

    def explode(self, amount: float) -> float:
        from cad._engine.render.explode import offsets

        clock = time.perf_counter()
        self.offsets = offsets(self.structure, [self.meshes[p["key"]] for p in self.prototypes], self.matrices,
                               amount) if amount > 0 else {}
        return time.perf_counter() - clock

    def _pixel_size(self, point: np.ndarray) -> float:
        """World millimetres per output pixel at ``point`` for the camera framed."""
        camera = self.camera
        if camera["scale"] is not None:
            return camera["scale"] / self.canvas.height
        depth = float(np.dot(np.asarray(point) - camera["eye"], -camera["direction"]))
        return 2 * depth * math.tan(math.radians(camera["fov"] / 2)) / self.canvas.height

    def _ribbon(self, points: np.ndarray, color: str, width: float, closed: bool = False,
                widths: Any = None) -> None:
        """A polyline ``width`` pixels wide, as the viewer's screen-space lines are (three's
        ``Line2``): each segment its own quad facing the camera, as wide as the line at its two ends
        (``widths``: the pen's share of the width at each point), each point a disc of that width, so
        segments meet round however sharp the turn (a core-profile GL context draws GL lines one
        pixel wide)."""
        points = np.asarray(points, float)
        shares = np.ones(len(points)) if widths is None or len(widths) != len(points) else np.asarray(widths, float)
        if closed:
            points, shares = np.vstack([points, points[:1]]), np.append(shares, shares[:1])
        view = np.asarray(self.camera["direction"], float)
        right, up = np.asarray(self.camera["right"], float), np.asarray(self.camera["up"], float)
        half = np.array([self._pixel_size(p) * width / 2 for p in points]) * shares
        steps = points[1:] - points[:-1]
        sides = np.cross(steps, view)
        sides /= np.maximum(np.linalg.norm(sides, axis=1, keepdims=True), 1e-12)
        count = len(steps)
        quads = np.empty((4 * count, 3))
        quads[0::4], quads[1::4] = points[:-1] + sides * half[:-1, None], points[:-1] - sides * half[:-1, None]
        quads[2::4], quads[3::4] = points[1:] + sides * half[1:, None], points[1:] - sides * half[1:, None]
        a = np.arange(count) * 4
        triangles = [np.stack([a, a + 1, a + 2], 1), np.stack([a + 1, a + 3, a + 2], 1)]
        rim = 16
        turn = np.linspace(0, 2 * math.pi, rim, endpoint=False)
        ring = np.cos(turn)[:, None] * right + np.sin(turn)[:, None] * up
        discs = (points[:, None, :] + ring[None] * half[:, None, None]).reshape(-1, 3)
        centres = len(quads) + len(discs) + np.arange(len(points))
        first = len(quads) + np.arange(len(points))[:, None] * rim
        k = np.arange(rim)[None, :]
        triangles.append(np.stack([np.repeat(centres, rim), (first + k).ravel(), (first + (k + 1) % rim).ravel()], 1))
        self._ink(np.vstack([quads, discs, points]), np.concatenate(triangles), color)

    def _polyline(self, points: np.ndarray, color: str, width: float, closed: bool = False,
                  widths: Any = None) -> None:
        if width > 1.5 and getattr(self, "camera", None) is not None:
            self._ribbon(points, color, width, closed, widths)
            return
        self._line(points, color, width, closed)

    def _text_quad(self, corners: np.ndarray, mark: dict[str, Any]) -> None:
        """A text mark as the viewer draws it (``annotation.js``): its words on the viewer's
        canvas (``text.text_canvas``) mapped onto the quad of its four corners -- corner 0 the
        canvas's top-left, 1 its top-right, 2 bottom-right, 3 bottom-left; triangles 0-1-2 and
        0-2-3 with three's uv (0,1) (1,1) (1,0) (0,0) -- unlit and two-sided, blended by the
        canvas's alpha, filtered trilinearly from mipmaps; drawn after the model in the Top layer,
        so hidden where the model is in front of it, and writing no depth, as the viewer's mesh
        (``depthTest``, no ``depthWrite``, render order 40)."""
        from cad._engine.render.text import TEXT_SCALE, face, text_canvas

        picture = text_canvas(mark.get("text", ""), float(mark.get("fontPx", 14)), mark["color"])
        self.fonts.add(face(500, float(mark.get("fontPx", 14)) * TEXT_SCALE).name)
        self._quad(np.asarray(corners, float), picture)
        self.text_quads.append((np.asarray(corners, float), mark["color"]))

    def annotate(self, annotation: dict[str, Any]) -> list[np.ndarray]:
        """The viewer's annotation data drawn: each mark's points in its part's frame (``part``:
        ``i<instance>``, placed where the scene now has the instance; else its recorded placement),
        a stroke a polyline of its width, a text mark its words on its quad (``_text_quad``). The
        points and the recorded placements are in the viewer's scene coordinates, as it wrote them
        (``millimetres_per_scene_unit`` of the scene's millimetres each). Returns each mark's world
        points, for checking where they land."""
        scale = self.canvas.height / REFERENCE_HEIGHT
        factor = self.millimetres_per_scene_unit
        placed_marks = []
        for mark in annotation.get("marks", []):
            points = np.array(mark["points"], float).reshape(-1, 3) * factor
            part = mark.get("part")
            if part and part.startswith("i") and part[1:].isdigit() and int(part[1:]) < len(self.matrices):
                matrix = self.placement(int(part[1:]))
            elif part and part in annotation.get("parts", {}):
                matrix = _matrix(annotation["parts"][part]["placement"])
                matrix[:3, 3] *= factor  # the viewer's placement: its translation in its coordinates
            else:
                matrix = np.eye(4)
            world = points @ matrix[:3, :3].T + matrix[:3, 3]
            placed_marks.append(world)
            if mark["kind"] == "stroke":
                self._polyline(world, mark["color"], mark.get("width", 2) * scale, bool(mark.get("closed")), mark.get("widths"))
            elif mark["kind"] == "area":
                self._polyline(world[:mark.get("outline", len(world))], mark["color"], 1.5 * scale, True)
            elif len(world) == 4:
                self._text_quad(world, mark)
        return placed_marks

    def measure(self, marks: list[dict[str, Any]]) -> None:
        """The snapshot job's ``measurements``, painted over the finished frame as the snapshot
        page paints them on its 2D canvas (``overlay.py``): in screen space, over everything. Their
        ``start`` and ``end`` are in the viewer's scene coordinates, as Measure took them
        (``millimetres_per_scene_unit`` of the scene's millimetres each)."""
        from cad._engine.render.overlay import LABEL_FACE
        from cad._engine.render.text import face

        factor = self.millimetres_per_scene_unit
        self.screen_marks = [{**mark, "start": [float(value) * factor for value in mark["start"]],
                              "end": [float(value) * factor for value in mark["end"]]} for mark in marks]
        if any(str(mark.get("label") or "").strip() for mark in marks):
            self.fonts.add(face(*LABEL_FACE).name)

    # --- preview ------------------------------------------------------------------------------

    def _studio_backdrop(self) -> None:
        """The viewer's backdrop (``studioBackdrop.js``) behind everything, for the camera framed:
        its colour lifted toward white behind the middle of the frame (a little above it), shaded
        toward the corners and, above the horizon, by how far the view looks up. Drawn as a picture
        stretched over the view, in display colour, as the viewer draws it into its canvas."""
        camera = self.camera
        width, height = 96, 72
        aspect = self.canvas.width / self.canvas.height
        ys, xs = np.mgrid[0:height, 0:width]
        nx, ny = (xs + 0.5) / width * 2 - 1, 1 - (ys + 0.5) / height * 2

        def smoothstep(low: float, high: float, value: np.ndarray) -> np.ndarray:
            t = np.clip((value - low) / (high - low), 0, 1)
            return t * t * (3 - 2 * t)

        forward = -np.asarray(camera["direction"], float)
        if camera["projection"] == "perspective":
            tangent = math.tan(math.radians(camera["fov"]) / 2)
            rays = (forward[None, None, :] + (nx * tangent * aspect)[..., None] * camera["right"]
                    + (ny * tangent)[..., None] * camera["up"])
        else:
            rays = np.broadcast_to(forward, (height, width, 3))
        rays = rays / np.linalg.norm(rays, axis=-1, keepdims=True)
        reach = np.clip(np.hypot(nx * aspect, ny - 0.12) / math.hypot(aspect, 1.12), 0, 1)
        glow = 1 - smoothstep(0.0, 0.75, reach)
        corner = smoothstep(0.3, 1.0, reach)
        wall = smoothstep(0.0, 0.55, rays[..., 2])
        base = np.array([int(BACKDROP[i:i + 2], 16) for i in (1, 3, 5)], float) / 255
        luma = float(base @ [0.2126, 0.7152, 0.0722])
        shade = BACKDROP_SHADE[0] + (BACKDROP_SHADE[1] - BACKDROP_SHADE[0]) * luma
        colour = base + (1 - base) * (BACKDROP_LIFT * glow * glow)[..., None]
        colour = colour * (1 - shade * np.clip(corner + BACKDROP_WALL * wall, 0, 1))[..., None]
        self._behind(np.rint(np.clip(colour, 0, 1) * 255).astype(np.uint8))

    def _studio_place(self) -> dict[str, Any]:
        """Where the viewer's studio puts its floor and its shadow (``updateGround``): the floor at
        the model's lowest point as it stands (Preview's default placement, core's
        ``RENDER_FLOOR_PLACEMENT``), centred under the model at rest, its reach the larger of the
        model's radius and its footprint's half-diagonal; the shadow's square ``reach`` of the
        model's height past its footprint, occlusion reaching ``height`` of that height above the
        floor."""
        from cad._engine.render.explode import placed_box

        low, high = self.rest_bounds()
        span = high - low
        radius = float(np.linalg.norm(span)) / 2 or 1.0
        # The lowest point of the parts' boxes where they stand now, as the viewer's scene measures
        # its bounds (three's ``Box3.applyMatrix4``, ``placed_box``): a pose or Explode moves it.
        floor = float(min(placed_box(self.boxes[i["prototype"]], self.placement(n))[0][2]
                          for n, i in enumerate(self.structure["instances"]) if i["prototype"] in self.boxes))
        above = max(float(high[2]) - floor, radius * 0.05)
        half_span = float(max(span[0], span[1])) / 2
        return {"centre": ((low[0] + high[0]) / 2, (low[1] + high[1]) / 2), "z": floor, "radius": radius,
                "reach": max(radius, math.hypot(span[0], span[1]) / 2),
                "shadow_half": (half_span + above * CONTACT_REACH) * 1.12,
                "range": max(above, half_span * 0.5) * CONTACT_HEIGHT, "top": float(high[2])}

    def _studio_floor(self, place: dict[str, Any]) -> None:
        """The viewer's floor: #dde2e8 at 60%, as its Preview draws it (``FLOOR_COLOUR``), unlit,
        full out to ``FLOOR_FADE[0]`` of the model's reach and fading (squared, a long tail) to
        nothing at ``FLOOR_FADE[1]`` of it, so it has no edge from any camera: a disc of rings, the
        fade in its vertices' alpha."""
        rings, segments = 48, 96
        outer = place["reach"] * FLOOR_FADE[1]
        cx, cy = place["centre"]
        rgb = [int(FLOOR_COLOUR[i:i + 2], 16) for i in (1, 3, 5)]
        nodes: list[tuple] = []
        colours: list[tuple] = []
        angles = np.linspace(0, 2 * math.pi, segments, endpoint=False)
        for ring in range(rings + 1):
            fraction = ring / rings
            t = np.clip((fraction - FLOOR_FADE[0] / FLOOR_FADE[1]) / (1 - FLOOR_FADE[0] / FLOOR_FADE[1]), 0, 1)
            fade = (1 - t * t * (3 - 2 * t)) ** 2
            colour = (*rgb, int(round(255 * FLOOR_OPACITY * fade)))
            if ring == 0:
                nodes.append((cx, cy, place["z"]))
                colours.append(colour)
                continue
            for angle in angles:
                r = outer * fraction
                nodes.append((cx + r * math.cos(angle), cy + r * math.sin(angle), place["z"]))
                colours.append(colour)
        triangles: list[tuple] = []
        for segment in range(segments):  # the centre is 0, ring k's s-th point 1 + (k-1)*segments + s
            following = (segment + 1) % segments
            triangles.append((0, 1 + segment, 1 + following))
            for ring in range(1, rings):
                inner, outer_ring = 1 + (ring - 1) * segments, 1 + ring * segments
                triangles.append((inner + segment, outer_ring + segment, outer_ring + following))
                triangles.append((inner + segment, outer_ring + following, inner + following))
        self._stage(nodes, triangles, colours=colours, below=True)

    def _contact_shadow(self, place: dict[str, Any]) -> None:
        """The viewer's floor shadow (``studioContactShadow.js``), baked as it bakes it: the
        heights of the lowest surfaces over the floor, seen from just below it (contact: tight, and
        occlusion: broad, both 1 at the floor and 0 at the top of the contact range), and whether
        the viewer's key reaches each floor point (its direction, ``KEY_DIRECTION``; the model above
        the floor seen along it), each blurred as it blurs them (narrow, medium, wide), put together
        as it does (the key's shadow crisp and full near the model, soft and light away from it), and
        faded inside the square. Laid on the floor as an unlit black picture of that darkness at
        the floor's opacity, its alpha set so OCCT's blend in linear light leaves what three's blend
        of display colours leaves on the floor."""
        size = SHADOW_TEXELS
        cx, cy = place["centre"]
        half, contact, floor = place["shadow_half"], place["range"], place["z"]
        below = contact * 0.004
        # Heights, from just below the floor looking up: the camera's right is -x (columns mirrored).
        depth = self._depth((cx, cy, floor - below), (cx, cy, floor + contact), (0, 1, 0), 2 * half, size,
                            z_range=(below * 0.5, below + contact))[:, ::-1]
        height = below * 0.5 + depth * (below + contact - below * 0.5) - below
        near = 1 - np.clip(height / contact, 0, 1)
        # The key: the model above the floor, seen along the key's direction.
        light = np.asarray(KEY_DIRECTION, float) / np.linalg.norm(KEY_DIRECTION)
        right = np.cross(-light, (0, 0, 1))
        right /= np.linalg.norm(right)
        up = np.cross(right, -light)
        origin = np.array([cx, cy, floor])
        low, high = self.rest_bounds()
        corners = [np.array([x, y, z]) for x in (low[0], high[0], cx - half, cx + half) for y in (low[1], high[1], cy - half, cy + half)
                   for z in (floor, high[2])]
        reach = 1.02 * max(max(abs((c - origin) @ right), abs((c - origin) @ up)) for c in corners)
        seen = self._depth(origin + light * place["radius"] * 10, origin, up, 2 * reach, size, keep_above=floor) < 0.999999
        texel = (np.arange(size) + 0.5) / size * 2 - 1
        xs, ys = cx + texel[None, :] * half, cy - texel[:, None] * half  # rows top first: +y at the top
        u = ((xs - cx) * right[0] + (ys - cy) * right[1]) / reach
        v = ((xs - cx) * up[0] + (ys - cy) * up[1]) / reach
        columns = np.clip((u + 1) / 2 * size - 0.5, 0, size - 1)
        rows = np.clip((1 - v) / 2 * size - 0.5, 0, size - 1)
        c0, r0 = np.floor(columns).astype(int), np.floor(rows).astype(int)
        c1, r1 = np.minimum(c0 + 1, size - 1), np.minimum(r0 + 1, size - 1)
        fc, fr = columns - c0, rows - r0
        mask = seen.astype(np.float64)
        blocked = ((mask[r0, c0] * (1 - fc) + mask[r0, c1] * fc) * (1 - fr) + (mask[r1, c0] * (1 - fc) + mask[r1, c1] * fc) * fr)

        def blur(picture: np.ndarray, share: float) -> np.ndarray:
            sigma = share * size
            taps = np.arange(-math.ceil(2 * sigma), math.ceil(2 * sigma) + 1)
            kernel = np.exp(-0.5 * (taps / sigma) ** 2)
            kernel /= kernel.sum()
            pad = len(taps) // 2
            for axis in (0, 1):
                padded = np.pad(picture, [(pad, pad) if a == axis else (0, 0) for a in (0, 1)], mode="edge")
                picture = np.apply_along_axis(lambda line: np.convolve(line, kernel, mode="valid"), axis, padded)
            return picture

        narrow, medium, wide = CONTACT_BLUR
        r, g = blur(near ** 3, narrow), blur(near, wide)
        b, a = blur(blocked, narrow), blur(blocked, medium)
        strength = CONTACT_STRENGTH
        occlusion = 1 - (1 - strength[0] * r) * (1 - strength[1] * g)
        t = np.clip(g / 0.5, 0, 1)
        proximity = t * t * (3 - 2 * t)
        key = (a + (b - a) * proximity) * (strength[3] + (strength[2] - strength[3]) * proximity)
        darkness = 1 - (1 - occlusion) * (1 - key)
        uv = (np.arange(size) + 0.5) / size
        edge = np.minimum(np.minimum(uv, 1 - uv)[None, :], np.minimum(uv, 1 - uv)[:, None])
        t = np.clip(edge / 0.08, 0, 1)
        alpha = darkness * t * t * (3 - 2 * t) * FLOOR_OPACITY
        # Black over the floor: three leaves (1 - alpha) of the floor's display colour, OCCT the
        # same share of its light; so OCCT's alpha is what leaves that display colour.
        under = np.array([int(FLOOR_COLOUR[i:i + 2], 16) for i in (1, 3, 5)], float) / 255 * FLOOR_OPACITY + (1 - FLOOR_OPACITY)
        lum = float(under @ [0.2126, 0.7152, 0.0722])

        def linear(c: Any) -> Any:
            return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)

        alpha = 1 - linear((1 - alpha) * lum) / linear(lum)
        picture = np.zeros((size, size, 4), np.uint8)
        picture[..., 3] = np.rint(np.clip(alpha, 0, 1) * 255).astype(np.uint8)
        lift = floor + place["radius"] * 1e-4
        corners = ((cx - half, cy - half, 0, 0), (cx + half, cy - half, 1, 0), (cx + half, cy + half, 1, 1),
                   (cx - half, cy + half, 0, 1))
        self._stage([(x, y, lift) for x, y, _u, _v in corners], [(0, 1, 2), (0, 2, 3)],
                    texels=[(u, v) for _x, _y, u, v in corners], picture=picture)

    def _studio(self) -> None:
        """The viewer's Preview studio around the model: its floor and the floor's shadow (its
        backdrop, ``_studio_backdrop``, goes behind once the environment that lights the model is
        baked)."""
        self.clear_stage()
        place = self._studio_place()
        self._contact_shadow(place)  # baked from the model alone, before the floor exists
        self._studio_floor(place)
        self.staged = self._placed()

    def _placed(self) -> bytes:
        shown = [i for i in range(len(self.matrices)) if i not in self.hidden]  # a part hidden is no shadow
        return np.round(np.concatenate([self.placement(i).ravel() for i in shown] or [np.zeros(1)]), 6).tobytes()

    def restage(self) -> None:
        """Preview's floor shadow baked again when the parts moved since it was (a pose, Explode),
        as the viewer bakes it again: the floor and the shadow's square stay where the model at rest
        put them."""
        if self.studio and self._placed() != self.staged:
            self._studio()

    def clear_stage(self) -> None:
        for structure in self.stage:
            structure.Erase()
            structure.Remove()
        self.stage = []

    def _relay_text(self, frame: np.ndarray) -> None:
        """The text marks laid over ``frame`` as three lays them. OCCT blends a transparent quad
        in linear light (its frame buffer is sRGB); three blends the sRGB values themselves (it
        encodes in the shader and draws into a plain 8-bit buffer), which leaves a glyph's partly
        covered pixels darker. So each quad's rectangle of the frame is drawn again without the
        quads (``_bare``), the quad's coverage as drawn (filtered, hidden
        behind the model) is read back from the two in linear light, and the mark's colour is laid
        over the bare pixels by that coverage, in sRGB."""
        height, width = frame.shape[:2]
        boxes = []
        for corners, color in self.text_quads:
            screen = self.project(corners)
            x0, y0 = (int(max(math.floor(v) - 2, 0)) for v in screen.min(0))
            x1, y1 = int(min(math.ceil(screen[:, 0].max()) + 3, width)), int(min(math.ceil(screen[:, 1].max()) + 3, height))
            if x1 > x0 and y1 > y0:
                boxes.append((x0, y0, x1, y1, color))
        if not boxes:
            return
        bares = self._bare([box[:4] for box in boxes])

        def linear(c: np.ndarray) -> np.ndarray:
            return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)

        for (x0, y0, x1, y1, color), bare in zip(boxes, bares):
            drawn = frame[y0:y1, x0:x1]
            touched = (drawn != bare).any(-1)
            if not touched.any():
                continue
            ink = np.array([int(color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)], float) / 255
            seen, under = drawn[touched].astype(np.float64) / 255, bare[touched].astype(np.float64) / 255
            span = linear(ink) - linear(under)
            weight = np.where(np.abs(span) > 0.02, np.abs(span), 0.0)
            ratio = (linear(seen) - linear(under)) / np.where(weight > 0, span, 1.0)
            cover = np.clip((ratio * weight).sum(-1) / np.maximum(weight.sum(-1), 1e-9), 0, 1)[:, None]
            drawn[touched] = np.rint((ink * cover + under * (1 - cover)) * 255).astype(np.uint8)

    def _on_black_and_white(self) -> tuple[np.ndarray, np.ndarray]:
        """The view drawn on black and then on white, each in linear light; its own backdrop is put
        back behind it after."""
        behind = self.behind
        try:
            frames = []
            for colour in ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)):
                self.backdrop(colour)
                frames.append(_LINEAR[self.canvas.frame()])
        finally:
            self.backdrop(behind)
        return frames[0], frames[1]

    def _under_floor(self) -> bool:
        """Whether the camera framed looks at the model from under Preview's floor."""
        camera = self.camera or {}
        if not self.stage or "eye" not in camera:
            return False
        place = self._studio_place()
        eye, target = camera["eye"], camera["target"]
        # In perspective what the eye sees starts at the eye; an orthographic view looks along its
        # direction from as far back as the scene reaches.
        return bool(eye[2] < place["z"] if camera.get("projection") == "perspective" else eye[2] < target[2])

    def _tone(self) -> np.ndarray:
        """What Preview's tone mapping adds to a frame of the view, in linear light (height, width, 3).
        The viewer tone-maps what it draws (``neutral``); OCCT's raster does not, and the studio around
        the model is drawn in the colours the viewer's comes out in. So the model is drawn alone twice
        (on black, then on white, the floor and its shadow put away), each pixel's cover and colour are
        read from the two as a picture on nothing reads them (``service.matte``), and what tone mapping
        changes that colour by, at that cover, is what a frame gains: nothing where no model is, and
        under the floor the share of it the floor lets through (``_through``). A frame holds no light
        past 1, so a highlight comes out the tone a full white does."""
        for structure in self.stage:
            structure.Erase()
        try:
            black, white = self._on_black_and_white()
        finally:
            for structure in self.stage:
                structure.Display()
        cover = np.clip(1.0 - (white - black).mean(-1, keepdims=True), 0.0, 1.0)
        colour = np.clip(black / np.maximum(cover, 1e-6), 0.0, 1.0)
        gained = cover * (neutral(colour) - colour)
        through = self._through()
        return (gained if through is None else gained * through).astype(np.float32)

    def painter(self) -> Any:
        """What paints over the finished frame (sRGB bytes, in place): the text marks as three lays
        them, Preview's tone mapping (``_tone``, read once for the picture), then Measure's marks;
        None when there is nothing to paint."""
        toned = self.studio
        if not (self.text_quads or self.screen_marks or toned):
            return None
        gained: list[np.ndarray] = []

        def paint(frame: np.ndarray) -> None:
            if self.text_quads:
                self._relay_text(frame)
            if toned:
                if not gained:
                    gained.append(self._tone())
                lit = gained[0].any(-1)
                mapped = np.clip(_LINEAR[frame[lit]] + gained[0][lit], 0.0, 1.0)
                mapped = np.where(mapped <= 0.0031308, mapped * 12.92, 1.055 * np.power(mapped, 1 / 2.4) - 0.055)
                frame[lit] = np.rint(mapped * 255).astype(np.uint8)
            if self.screen_marks:
                from cad._engine.render.overlay import paint_measurements

                paint_measurements(frame, self.screen_marks, self.project)
        return paint


# An sRGB byte's linear light.
_LINEAR = (lambda c: np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4))(np.arange(256) / 255.0).astype(np.float32)


def neutral(colour: np.ndarray) -> np.ndarray:
    """Linear light (..., 3) tone-mapped as the viewer's Preview tone-maps it (three's
    ``NeutralToneMapping``, Khronos PBR Neutral, at exposure 1): the sheen every dielectric adds taken
    off (what makes a black part black), colours kept as they are up to 0.76, and what is brighter
    eased under 1, losing its colour as it nears it."""
    start, desaturation = 0.8 - 0.04, 0.15
    least = colour.min(-1, keepdims=True)
    colour = colour - np.where(least < 0.08, least - 6.25 * least * least, 0.04)
    peak = colour.max(-1, keepdims=True)
    span = 1.0 - start
    eased = 1.0 - span * span / (np.maximum(peak, start) + span - start)
    grey = 1.0 - 1.0 / (desaturation * (peak - eased) + 1.0)
    mapped = colour * (eased / np.maximum(peak, 1e-9)) * (1.0 - grey) + eased * grey
    return np.where(peak < start, colour, mapped)
