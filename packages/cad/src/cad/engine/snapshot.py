"""``cad <type> snapshot SRC OUT.png``: a picture of a document or of a file the viewer opens,
drawn by OCCT as the viewer draws it. One dispatcher by SRC's suffix:

- ``.xbf``, ``.step``: a document, served by the engine (the daemon, so its meshes are the ones
  the viewer and every build share, or with ``daemon=False`` a server in this process; a model's own
  document, which ``Model.snapshot`` and ``cadgen.snapshot(model, ...)`` draw, from its worker's
  memory over its one mesh cache), meshed there and drawn from those meshes (``render/service.py``).
- ``.stl``, ``.3mf``, ``.glb``: a mesh file, read by its reader (``formats/``: numpy, zip and XML,
  OCCT's glTF reader) into a structure and part buffers as a document's are, with the viewer's
  feature edges, and drawn by the documents' own path; a GLB's base colour textures through OCCT.
- ``.urdf``, ``.srdf``: a robot, its link meshes placed by the viewer's forward
  kinematics (``formats/robot.py``), drawn as a document is; ``--pose`` poses it.
- ``.dxf``: a drawing, from above, in its pens, in the viewer's 2D look (``render/drawing.py``).
- ``.kicad_pcb``: a KiCad board, read from the file on each draw and painted flat in its layer
  colours, from the top or mirrored from below (``render/board.py``); its ``--display`` is a board
  mode (``board``, ``copper``, ``assembly``, ``placement``) or ``{mode, side, poured, layers,
  active, others, zones, tracks, window}`` (the active layer drawn on top, ``others`` the rest
  ``shown``, ``dimmed`` or ``hidden`` -- the outline and the holes through an active copper layer kept at full
  strength; the earlier ``dim: true`` reads as ``dimmed`` -- the zones' and tracks' opacities from 0 to 1,
  and ``window``, ``[x0, y0, x1, y1]`` in KiCad's millimetres, the box of the board the still frames, filling it).
- ``.kicad_sch``: a KiCad schematic, its hierarchy read from the files on each draw and one sheet
  painted flat in KiCad's schematic colours (``render/schematic.py``); its ``--display`` is
  ``{sheet, border, title}`` (the root sheet, ``/``, unless it names another: ``/Power/``; KiCad's title
  block drawn unless ``title`` is false, the page's edge and frame with ``border``).

Through the daemon each file drawn gets a render process of its own, warm, read again when a file
it read changes; ``daemon=False`` (Python's alone) draws in this process. An engine that cannot make an
OpenGL context (``NO_GL``: on Linux, a daemon started with no X display and no Xvfb of its own) fails the
picture; where this process can draw (``drawable_here``: the kernel here and a context it can make, as
under ``xvfb-run``), it draws the picture itself instead, saying so on stderr -- a held document's
exported through the engine to a temporary xbf first -- and where it cannot, the engine's failure stands.
Every kind is drawn in the engine's one
look (``render/look.py``). The modes, the camera fit, clip, grid and Preview are the viewer's, in
the look the viewer's viewport resolves for the same display settings. Every picture is light: a 3D
document on the look's flat backdrop (Preview's studio sweep only for a still asked for Preview,
``--preview``), the drawing's white paper, KiCad's light colours,
whatever theme the person's viewer is in: a snapshot is a tool for an agent, and dark is the harder
to read, so no request, flag or packet names a theme. The answer is PNG bytes, which this writes to
OUT.

The request is the snapshot contract's where it applies (``--display`` mode or JSON, ``--grid``,
``--camera``, ``clip`` -- its ``at`` in the file's unit, as the viewer reads it: a
document's millimetres, a robot's or a GLB's metres, a 3MF's declared unit (``render/clip.py``) --
the sizes, ``--json``), and what a kind does not offer is
refused by name before anything renders: ``parts`` and ``exploded`` for a file that places a single
part, ``--pose`` for a mesh, and every display setting for a drawing. ``--display
exploded=0.6`` (or ``display.exploded``) moves the parts apart as the viewer's Explode does, by its
amount (0.5 unless one is given). A document's PMI is drawn as the viewer shows it, on the parts
as made (``render/pmi.py``); ``pmi=off`` (``display.pmi`` false) draws none, and asking for it
(``pmi`` or ``pmi=on``, ``display.pmi`` true) of a document that carries none, or exploded, posed or
in Preview, is refused by name. ``--annotation FILE`` draws the viewer's annotation over the
model (its ink on the parts it was drawn on, wherever they stand): an annotation file, or the Quick
Edit packet that carries one (a ``.snapshot.json``). ``--measurements FILE`` draws Measure's
dimensions. A camera object's lengths (``position``, ``target``, ``orthographicHalfHeight``), a
measurement's points and the ink are in the viewer's scene coordinates, as a Quick Edit packet
carries them -- a document's and a GLB's millimetres, a robot's metres, a 3MF's declared unit --
and a still reads them through the structure's ``millimetresPerSceneUnit`` (``render/occt.py``
``camera_in_millimetres``); ``clip.at`` alone is in the file's unit, a GLB's metres.
``--camera authored`` draws the picture from the view the ink was drawn in, exactly
(no fit): a mark names its view only by label ("view 1"), and the view -- its camera, size and
projection -- is a job of the packet (``authored``). Nothing is written but OUT.

``--view NAME`` (``PART/NAME`` where two parts have one) draws a part's
named view (``cad.build123d``'s ``view``) as the viewer applies it: down its camera from its part's first placement
shown, cut by its section (the Clip's), only the PMI it shows, at its own placements (``view_of``).
An unknown view, one with ``--camera`` or a clip beside it, one with a section on an exploded
picture, and one whose section its placement turns off the world's axes are refused by name.

``--pose`` draws a document's mechanism at a configuration (its name) or at joint and coupling
values (a JSON object, the rest as built): each link placed by its pairs from the ground; a robot's
at a group state of its SRDF or at joint values over where the viewer opens it. A turn is degrees;
a slide is in the file's unit, a document's millimetres or a robot's metres. An unknown
configuration, joint or coupling, a value out of range and a mechanism that is not a tree are
refused by name before anything renders.

``--job PACKET`` replays a Quick Edit packet (the ``.snapshot.json`` the viewer writes) or a job
file in its words (``job_pictures``): every output of every job drawn, each job a view with its
own camera, display (its hidden and isolated parts among it), pose (``jointValues``, or ``motion``: a
configuration sequence at a time, ``{"name", "at"}``) and, a
robot's, the visuals it hid (``selection.hide``), a board's, what its prompt named lit
(``references``: board references, ``render/board_refs.py``), the packet's ink and dimensions over each, at
the output settings the job gives (``output``: ``padding``, ``tightFrame``, ``transparent``, ``background``,
``renderScale``, ``sizeProfile``). A view's own camera with the tight frame off is drawn exactly;
any other camera is fitted with the job's padding. Every request is checked before anything
renders, and a failure writes none of the job's pictures, leaving every output as it was.
"""

from __future__ import annotations

import base64
import contextlib
import functools
import json
import math
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, TypeVar

from cad.engine.atomic_replace import replace_atomic, staging
from cad.engine.render.presets import PRESETS

__all__ = ["NO_GL", "SnapshotRefused", "Still", "asked_view", "authored", "by_id", "draw", "draw_pictures",
           "drawable_here", "job_input", "job_pictures", "no_gl", "options", "parse_annotation", "parse_camera",
           "parse_display", "parse_measurements", "parse_pose", "parse_references", "picture_path", "refusing",
           "snapshot", "view_of"]

DISPLAY_MODES = ("solid", "shaded", "parts", "xray", "hidden-line", "wireframe")
DISPLAY_KEYS = frozenset({"mode", "grid", "camera", "clip", "exploded", "hidden", "isolated", "edges", "pmi"})
# The edge classes a picture draws as lines over its faces, by the names the mesh and the viewer give them
# (``render.shapes.LINES``; the viewer's ``CAD_EDGE_CLASS_IDS``): where two faces meet at an angle or a face
# has a free border (``feature``), where they meet smoothly (``tangent``: a fillet's ends, a loft's rows),
# and where a face closes on itself (``seam``: a cylinder's, a loft's). All of them unless ``display.edges``
# names which (``{"classes": [...]}``; ``edges=feature`` on the command line).
EDGE_CLASSES = ("feature", "tangent", "seam")
# What the viewer's hide and isolate leave out of a picture: each a list of part refs (``refs``), the
# display object's and a Quick Edit packet's alike.
VISIBILITY = ("hidden", "isolated")
EXPLODED_KEYS = frozenset({"enabled", "amount"})
# Explode's amount when a request names none: the viewer's own default.
EXPLODED_AMOUNT = 0.5
# ``display.clip``, as the viewer's display settings take it (``@cad/core``'s ``displaySettings.js``,
# ``DISPLAY_CLIP_SETTINGS_KEYS``): ``partColors`` is the viewer's cap colour switch, off (the one section colour)
# unless it is ``true``.
CLIP_KEYS = frozenset({"enabled", "axis", "at", "invert", "partColors"})
CLIP_AXES = ("x", "y", "z")
# The camera presets' names: the stills' own table (``render/presets.py``), which a PMI view names too.
CAMERA_PRESETS = frozenset(PRESETS)
CAMERA_KEYS = frozenset({"preset", "name", "position", "target", "up", "direction", "zoom", "orthographicHalfHeight"})
# What a camera object leaves to the display (``display.camera``): the lens, not where the camera stands.
LENS_KEYS = ("projection", "focalLength")
# ``--camera authored``: the view the annotation's ink was drawn in, exactly (``authored``).
AUTHORED = "authored"
# The Quick Edit packets an annotation file is looked for beside (``cad_server.viewer`` writes them).
PACKETS = "*.snapshot.json"
# The viewer's annotation file (``@cad/core`` ``common/annotation.js``) and Measure's marks.
ANNOTATION_KEYS = frozenset({"units", "parts", "marks"})
MARK_KINDS = ("stroke", "area", "text")
MARK_MAX = 8192  # a still's annotation holds at most this many marks
TEXT_MAX_CHARS, TEXT_MAX_LINES = 10000, 256  # a text mark's words
FONT_PX_MAX, STROKE_WIDTH_MAX = 512.0, 256.0  # a mark sizes a raster from these; bound them
MEASUREMENT_KEYS = frozenset({"start", "end", "label", "color"})
MAX_MEASUREMENTS = 64
# The snapshot contract's size profiles; a request names one or a width and a height.
SIZE_PROFILES = {
    "simple": (1200, 900), "simple-square": (1024, 1024), "diagnostic": (1600, 1200), "labeled": (1600, 1200),
    "assembly": (1800, 1200), "assembly-large": (1920, 1440), "presentation": (2400, 1600),
    "presentation-large": (2800, 1800), "contact-sheet": (2400, 1600),
}
DEFAULT_SIZE = SIZE_PROFILES["diagnostic"]
MAX_SIDE = 8192
# ``--job``: a Quick Edit packet (``cad_server.viewer``'s ``.snapshot.json``), a job, or a list of jobs; each job a
# view, its outputs the pictures it writes, its output settings how they are framed and finished.
PACKET_KEYS = frozenset({"input", "jobs", "annotation", "measurements", "hidden", "isolated", "references"})
JOB_KEYS = frozenset({"input", "camera", "display", "preview", "jointValues", "selection", "annotation", "measurements",
                      "output", "outputs", "references"})
OUTPUT_KEYS = frozenset({"path", "width", "height", "camera", "label"})
SETTINGS_KEYS = frozenset({"sizeProfile", "padding", "tightFrame", "transparent", "renderScale", "background"})
SELECTION_KEYS = {"hide": "hidden", "focus": "isolated"}  # a view's selection, as the display says it
# The frame's margin each side, a share of the picture (the camera fit's), and the supersampling.
PADDING, PADDING_RANGE = 0.04, (0.0, 0.15)
RENDER_SCALE_RANGE = (1.0, 3.0)


class SnapshotRefused(ValueError):
    """A request the snapshot will not draw, said before anything renders. ``part``: which part of the
    request it refused, one word (``refusing``: ``source``, ``out``, ``display``, ``display.mode``,
    ``display.exploded``, ``display.clip``, ``display.grid``, ``display.visibility``, ``camera``, ``pose``,
    ``size``, ``annotation``, ``measurements``, ``references``, ``job``), never the value given: what the
    server's telemetry counts a refusal by (``cad_server.analytics.SNAPSHOT_PARTS``); None where none said."""

    part: str | None = None

    def __init__(self, *args: Any, part: str | None = None) -> None:
        super().__init__(*args)
        if part is not None:
            self.part = part


_Checked = TypeVar("_Checked", bound=Callable[..., Any])


def refusing(part: str) -> Callable[[_Checked], _Checked]:
    """A check whose refusals name ``part`` of the request (``SnapshotRefused.part``), unless a check it
    called named its own first: the innermost part stands."""

    def named(function: _Checked) -> _Checked:
        @functools.wraps(function)
        def checked(*args: Any, **kwargs: Any) -> Any:
            try:
                return function(*args, **kwargs)
            except SnapshotRefused as error:
                if error.part is None:
                    error.part = part
                raise

        return checked  # type: ignore[return-value]

    return named


class NoSuchFile(SnapshotRefused):
    """A file a flag names (``--annotation``, ``--measurements``, ``--job``) that is not there: refused as every
    request is, and told apart as the input that is not there it is (the server's ``cad`` command says it
    ``not_found``)."""


# --- the request ---------------------------------------------------------------------------


def _json_or_file(text: str, label: str) -> Any:
    candidate = Path(text)
    if not text.lstrip().startswith(("{", "[")) and candidate.suffix == ".json" and candidate.is_file():
        text = candidate.read_text(encoding="utf-8")
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise SnapshotRefused(f"{label} is not JSON: {error}") from None


@refusing("display.exploded")
def _amount(text: str) -> float:
    try:
        amount = float(text)
    except ValueError:
        amount = math.nan
    if not 0 <= amount <= 1:
        raise SnapshotRefused(f"exploded={text} is no amount; Explode's amount is 0 (together) to 1 (apart)")
    return amount


@refusing("display.exploded")
def _exploded(value: Any) -> dict[str, Any]:
    """``display.exploded``, checked: ``{"enabled", "amount"}``, the amount 0 to 1 (0.5 unless given)."""
    if not isinstance(value, dict):
        raise SnapshotRefused('display.exploded is {"enabled": true, "amount": 0 to 1}')
    unknown = sorted(set(value) - EXPLODED_KEYS)
    if unknown:
        raise SnapshotRefused(f"display.exploded has no {', '.join(unknown)}; it takes enabled and amount")
    enabled = value.get("enabled", True)
    if not isinstance(enabled, bool):
        raise SnapshotRefused("display.exploded.enabled is true or false")
    amount = value.get("amount", EXPLODED_AMOUNT)
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not 0 <= amount <= 1:
        raise SnapshotRefused("display.exploded.amount is a number from 0 (together) to 1 (apart)")
    return {"enabled": enabled, "amount": float(amount)}


@refusing("display.clip")
def _clip(value: Any) -> dict[str, Any]:
    """``display.clip``, checked as the viewer checks it (``@cad/core``'s ``displaySettings.js``): ``enabled``,
    ``axis`` (x, y or z), ``at`` (the plane's coordinate on its axis, in the file's unit) and ``invert``, and
    the viewer's ``partColors`` (the cut faces in each part's colour; the one section colour unless ``true``). A
    clip given cuts unless it says ``"enabled": false``."""
    if not isinstance(value, dict):
        raise SnapshotRefused('display.clip is {"axis": "x", "y" or "z", "at": the plane\'s coordinate on it, '
                              '"invert": true or false}')
    unknown = sorted(set(value) - CLIP_KEYS)
    if unknown:
        raise SnapshotRefused(f"display.clip has no {', '.join(unknown)}; it takes {', '.join(sorted(CLIP_KEYS))}")
    if "axis" in value and value["axis"] not in CLIP_AXES:
        raise SnapshotRefused(f"display.clip.axis is x, y or z, not {value['axis']!r}")
    at = value.get("at")
    if "at" in value and (isinstance(at, bool) or not isinstance(at, (int, float)) or not math.isfinite(at)):
        raise SnapshotRefused("display.clip.at is a number: the plane's coordinate on its axis, in the file's unit")
    for key in ("enabled", "invert", "partColors"):
        if key in value and not isinstance(value[key], bool):
            raise SnapshotRefused(f"display.clip.{key} is true or false")
    return dict(value)


def exploded_amount(display: dict[str, Any]) -> float:
    """How far apart the display moves the parts: 0 when it does not explode them."""
    exploded = display.get("exploded")
    return float(exploded["amount"]) if exploded and exploded.get("enabled") else 0.0


@refusing("display")
def parse_display(value: str | None, grid: bool, *, board: bool = False, schematic: bool = False) -> dict[str, Any]:
    """``--display``: a mode, ``exploded=AMOUNT``, ``edges=CLASS``, by commas (``hidden-line,exploded=0.6``), or
    the viewer's display object (JSON, or a JSON file); a drawing takes none. A KiCad board's
    (``board``) is its own vocabulary (``render/board.py``), and so is a schematic's (``schematic``:
    ``render/schematic.py``)."""
    if schematic:
        from cad.engine.render.schematic import display_options as schematic_options

        return schematic_options(value, grid)
    if board:
        from cad.engine.render.board import display_options

        return display_options(value, grid)
    display: dict[str, Any] = {}
    if value:
        text = value.strip()
        if text.startswith("{") or text.endswith(".json"):
            parsed = _json_or_file(text, "--display")
            if not isinstance(parsed, dict):
                raise SnapshotRefused("--display is a mode or a JSON object")
            display = dict(parsed)
        else:
            for token in (part.strip() for part in text.split(",")):
                name, equals, amount = token.partition("=")
                if name == "exploded" and "exploded" not in display:
                    display["exploded"] = {"enabled": True, "amount": _amount(amount) if equals else EXPLODED_AMOUNT}
                elif name == "edges" and equals and "edges" not in display:
                    display["edges"] = {"classes": [amount.strip()]}
                elif token in DISPLAY_MODES and "mode" not in display:
                    display["mode"] = token
                elif token in ("pmi", "pmi=on", "pmi=off") and "pmi" not in display:
                    display["pmi"] = token != "pmi=off"
                else:
                    raise SnapshotRefused(f"--display {token!r} is no display mode; the modes are {', '.join(DISPLAY_MODES)}, "
                                          "exploded=AMOUNT moves the parts apart, edges=CLASS draws the edges "
                                          f"of one class alone ({', '.join(EDGE_CLASSES)}), and pmi or pmi=off "
                                          "draws the document's PMI or not (one of each, by commas)",
                                          part="display.mode")
    if "exploded" in display:
        display["exploded"] = _exploded(display["exploded"])
    if "clip" in display:
        display["clip"] = _clip(display["clip"])
    unknown = sorted(set(display) - DISPLAY_KEYS)
    if unknown:
        raise SnapshotRefused(f"display has no {', '.join(unknown)}; an engine document's display takes "
                              f"{', '.join(sorted(DISPLAY_KEYS))}")
    if "mode" in display and display["mode"] not in DISPLAY_MODES:
        raise SnapshotRefused(f"display.mode {display['mode']!r} is no display mode; the modes are {', '.join(DISPLAY_MODES)}",
                              part="display.mode")
    if "grid" in display and not isinstance(display["grid"], bool):
        raise SnapshotRefused("display.grid is true or false", part="display.grid")
    if "pmi" in display and not isinstance(display["pmi"], bool):
        raise SnapshotRefused("display.pmi is true or false", part="display")
    if "edges" in display:
        edges = display["edges"]
        classes = edges.get("classes") if isinstance(edges, dict) and set(edges) == {"classes"} else None
        if (not isinstance(classes, list) or not classes or len(set(map(str, classes))) != len(classes)
                or not all(name in EDGE_CLASSES for name in classes)):
            raise SnapshotRefused('display.edges is {"classes": [...]}, the edge classes drawn, each once, of '
                                  f"{', '.join(EDGE_CLASSES)}; not {edges!r}", part="display")
    _visibility(display)
    if grid:
        display["grid"] = True
    return display


@refusing("display.visibility")
def _visibility(display: dict[str, Any]) -> None:
    for field in VISIBILITY:
        if field in display and (not isinstance(display[field], list)
                                 or not all(isinstance(ref, str) and ref.strip() for ref in display[field])):
            raise SnapshotRefused(f"display.{field} is a list of part refs (an occurrence's path: hand/finger.2)")


@refusing("annotation")
def packet_visibility(value: Any) -> dict[str, list[str]]:
    """What a Quick Edit packet (``--annotation``'s, ``_packet``) hides and isolates, as the viewer
    had it: its ``hidden`` and ``isolated`` part refs; nothing for an annotation file."""
    if value is None:
        return {}
    found = _load(value, "--annotation")
    if not _packet(found):
        return {}
    taken = {field: found[field] for field in VISIBILITY if found.get(field) is not None}
    _visibility(taken)
    return taken


@refusing("display.visibility")
def hidden_instances(structure: dict[str, Any], display: dict[str, Any], name: str) -> frozenset[int]:
    """The instances a picture leaves out: those ``display.hidden``'s refs name, and, where
    ``display.isolated`` is given, every one its refs do not. A ref is a part or an assembly
    (every part below it), in the refs grammar, or a glob over the occurrences (``*skin*``,
    ``*/screw``, ``chest/skin_screw.?``: ``refs.matching``; several in one string, by commas), or --
    a robot's -- the viewer's id of a visual (``link:v1``, every object it draws, or
    ``link:v1/object/0``, one), as a robot's view names what it hid; one that names nothing, or an
    element, is refused by name, and so is a choice that leaves nothing to draw."""
    if not display.get("hidden") and display.get("isolated") is None:
        return frozenset()
    from cad.engine import refs

    visuals: dict[str, set[int]] = {}
    for index, instance in enumerate(structure.get("instances") or []):
        if instance.get("visual"):
            visuals.setdefault(instance["visual"], set()).add(index)
            if instance.get("object") is not None:
                visuals.setdefault(f"{instance['visual']}/object/{instance['object']}", set()).add(index)

    def named(field: str) -> set[int]:
        found: set[int] = set()
        for ref in display.get(field) or ():
            if ref in visuals:
                found.update(visuals[ref])
                continue
            if isinstance(ref, str) and refs.GLOB & set(ref) and '"' not in ref:  # a quoted label is itself
                for pattern in (item.strip() for item in ref.split(",")):
                    if not refs.GLOB & set(pattern):
                        found.update(named_by(field, pattern))
                        continue
                    nodes = refs.glob_structure(structure, pattern)
                    if not nodes:
                        raise SnapshotRefused(f"display.{field}: the glob {pattern!r} matches no part or assembly "
                                              f"of {name}")
                    found.update(part.payload["instance"] for node in nodes for part in node.parts()
                                 if "instance" in part.payload)
                continue
            found.update(named_by(field, ref))
        return found

    def named_by(field: str, ref: str) -> set[int]:
        """The instances one ref of the grammar names: its parts, or every part of its assembly."""
        found: set[int] = set()
        try:
            hits = refs.resolve_structure(structure, ref)
        except refs.RefError as error:
            raise SnapshotRefused(f"display.{field}: {error}") from None
        for hit in hits:
            if hit.kind is not None:
                raise SnapshotRefused(f"display.{field}: {ref!r} names {hit.kind} {hit.ordinal} of a part; "
                                      "it takes parts and assemblies")
            found.update(node.payload["instance"] for node in hit.node.parts() if "instance" in node.payload)
        return found

    every = set(range(len(structure.get("instances") or [])))
    drawn = (named("isolated") if display.get("isolated") is not None else set(every)) - named("hidden")
    if not drawn:
        raise SnapshotRefused(f"display.hidden and display.isolated leave nothing of {name} to draw")
    return frozenset(every - drawn)


def asked_view(view: Any, camera: Any, where: str = "--view") -> str | None:
    """The view a picture is asked for (``--view NAME``), checked before anything renders: a name
    (``PART/NAME`` where two parts have one), and no camera beside it, a view being seen down its
    own (``where`` says who asked)."""
    if view is None:
        return None
    if not isinstance(view, str) or not view.strip():
        raise SnapshotRefused(f"{where} is the name of a view of a part (cad.build123d's view), or PART/NAME")
    if camera is not None:
        raise SnapshotRefused(f"{where} {view} is seen down its own camera; remove --camera")
    return view


@refusing("camera")
def parse_camera(value: str | None) -> Any:
    """``--camera``: a preset, an ``azimuth:elevation`` pair in degrees, a camera JSON object, or
    ``authored``: the camera the annotation's ink was drawn in (``--annotation``'s ``view``)."""
    if not value:
        return None
    text = value.strip()
    if text.lower() == AUTHORED:
        return AUTHORED
    if text.startswith("{"):
        parsed = _json_or_file(text, "--camera")
        if not isinstance(parsed, dict):
            raise SnapshotRefused("--camera is a preset, an azimuth:elevation pair or a JSON object")
        moved = {key: parsed[key] for key in LENS_KEYS if key in parsed}
        if moved:
            raise SnapshotRefused(f"camera {', '.join(moved)} belongs to display.camera: "
                                  f"--display '{json.dumps({'camera': moved})}'")
        unknown = sorted(set(parsed) - CAMERA_KEYS)
        if unknown:
            said = f"camera has no {', '.join(unknown)}; its keys are {', '.join(sorted(CAMERA_KEYS))}"
            if {"azimuth", "elevation"} & set(unknown):
                # The angles are the string form's, which says them in degrees: --camera 45:30.
                angles = [parsed.get("azimuth"), parsed.get("elevation")]
                given = all(isinstance(angle, (int, float)) and not isinstance(angle, bool) for angle in angles)
                said += ("; an azimuth and an elevation, in degrees, are --camera "
                         + (":".join(f"{angle:g}" for angle in angles) if given else "AZIMUTH:ELEVATION (45:30)"))
            raise SnapshotRefused(said)
        _camera_values(parsed)
        return parsed
    if text.lower() in CAMERA_PRESETS:
        return text.lower()
    if _angle_pair(text):
        return text
    raise SnapshotRefused(f"camera {text!r} is no preset ({', '.join(sorted(CAMERA_PRESETS))}), "
                          "azimuth:elevation pair, JSON object or authored")


def _angle_pair(text: str) -> bool:
    """Whether ``text`` is an ``azimuth:elevation`` pair of degrees (``45:30``), as ``camera.js`` reads one."""
    pair = text.split(":")
    try:
        return len(pair) == 2 and all(math.isfinite(float(part)) for part in pair)
    except ValueError:
        return False


@refusing("camera")
def _camera_values(camera: dict[str, Any]) -> None:
    """A camera object's values, checked as the viewer's ``camera.js`` checks them (``normalizeCameraSpec``):
    ``preset`` a preset or an ``azimuth:elevation`` pair; ``position`` and ``target`` three numbers, ``up``
    and ``direction`` three and not all 0; ``zoom`` and ``orthographicHalfHeight`` above 0; ``name`` a word."""
    preset = camera.get("preset")
    if "preset" in camera and not (isinstance(preset, str) and (preset.strip().lower() in CAMERA_PRESETS
                                                                 or _angle_pair(preset))):
        raise SnapshotRefused(f"camera.preset {preset!r} is no preset ({', '.join(sorted(CAMERA_PRESETS))}) "
                              "or azimuth:elevation pair")
    for key in ("position", "target", "up", "direction"):
        if key in camera and not _numbers(camera[key], 3):
            raise SnapshotRefused(f"camera.{key} is [x, y, z]")
        if key in ("up", "direction") and key in camera and sum(value * value for value in camera[key]) <= 1e-12:
            raise SnapshotRefused(f"camera.{key} is [x, y, z], not all 0")
    for key in ("zoom", "orthographicHalfHeight"):
        value = camera.get(key)
        if key in camera and (isinstance(value, bool) or not isinstance(value, (int, float))
                              or not math.isfinite(value) or value <= 0):
            raise SnapshotRefused(f"camera.{key} is a number above 0")
    if "name" in camera and not isinstance(camera["name"], str):
        raise SnapshotRefused("camera.name is the view's name, a string")


def _load(value: Any, label: str) -> Any:
    """A flag's JSON: the value itself (a function's), JSON text, or the path of a file of it."""
    if not isinstance(value, (str, Path)):
        return value
    text = str(value).strip()
    if text.startswith(("{", "[")):
        try:
            return json.loads(text)
        except json.JSONDecodeError as error:
            raise SnapshotRefused(f"{label} is not JSON: {error}") from None
    path = Path(text).expanduser()
    if not path.is_file():
        raise NoSuchFile(f"{label} {text}: no such file")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise SnapshotRefused(f"{label} {path.name} is not JSON: {error}") from None


def _numbers(value: Any, count: int | None = None) -> bool:
    return isinstance(value, list) and (count is None or len(value) == count) and all(
        isinstance(number, (int, float)) and not isinstance(number, bool) and math.isfinite(number) for number in value)


def _color(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 7 and value.startswith("#") and all(
        digit in "0123456789abcdefABCDEF" for digit in value[1:])


def _packet(found: Any) -> bool:
    """A Quick Edit packet: an annotation and the views it was drawn in -- the ``.snapshot.json``
    the viewer writes (``jobs``), or the request it posts (``views``)."""
    return isinstance(found, dict) and isinstance(found.get("annotation"), dict) and (
        isinstance(found.get("jobs"), list) or isinstance(found.get("views"), list))


@refusing("annotation")
def parse_annotation(value: Any) -> dict[str, Any] | None:
    """``--annotation``: the viewer's annotation (its file's path, its JSON, or a Quick Edit packet
    that carries it), checked where a still reads it: its marks and each part's placement. The page
    and the stills draw it; neither refuses it after this."""
    if value is None:
        return None
    found = _load(value, "--annotation")
    if _packet(found):
        found = found["annotation"]
    if not isinstance(found, dict) or not isinstance(found.get("marks"), list):
        raise SnapshotRefused("--annotation is the viewer's annotation file: an object of units, parts and marks")
    unknown = sorted(set(found) - ANNOTATION_KEYS)
    if unknown:
        raise SnapshotRefused(f"--annotation has no {', '.join(unknown)}; an annotation has {', '.join(sorted(ANNOTATION_KEYS))}")
    if len(found["marks"]) > MARK_MAX:
        raise SnapshotRefused(f"--annotation has at most {MARK_MAX} marks")
    for name, part in (found.get("parts") or {}).items():
        if not isinstance(part, dict) or not _numbers(part.get("placement"), 16):
            raise SnapshotRefused(f"--annotation: parts.{name}.placement is a 4x4 matrix of 16 numbers")
    for index, mark in enumerate(found["marks"]):
        at = f"--annotation: marks[{index}]"
        if not isinstance(mark, dict) or mark.get("kind") not in MARK_KINDS:
            raise SnapshotRefused(f"{at}.kind is one of {', '.join(MARK_KINDS)}")
        points = mark.get("points")
        if not _numbers(points) or not points or len(points) % 3:
            raise SnapshotRefused(f"{at}.points are x, y, z triples")
        if not _color(mark.get("color")):
            raise SnapshotRefused(f"{at}.color is #rrggbb")
        if mark.get("part") is not None and not isinstance(mark["part"], str):
            raise SnapshotRefused(f"{at}.part is an occurrence id or null")
        if mark["kind"] == "text" and len(points) != 12:
            raise SnapshotRefused(f"{at}: a text mark's points are its four corners")
        if mark.get("view") is not None and not isinstance(mark["view"], str):
            raise SnapshotRefused(f"{at}.view is the label of the view it was drawn in")
        text = mark.get("text")
        if text is not None and (not isinstance(text, str) or len(text) > TEXT_MAX_CHARS
                                 or text.count("\n") + 1 > TEXT_MAX_LINES):
            raise SnapshotRefused(f"{at}.text is at most {TEXT_MAX_CHARS} characters on {TEXT_MAX_LINES} lines")
        for key, high in (("fontPx", FONT_PX_MAX), ("width", STROKE_WIDTH_MAX)):
            value = mark.get(key)
            if value is not None and not (isinstance(value, (int, float)) and not isinstance(value, bool)
                                          and math.isfinite(value) and 0 <= value <= high):
                raise SnapshotRefused(f"{at}.{key} is a number from 0 to {high:g}")
    return found


@refusing("measurements")
def parse_measurements(value: Any) -> list[dict[str, Any]] | None:
    """``--measurements``: Measure's dimensions, ``[{start, end, label, color}]`` (or one of them,
    as a chip copies it): a file's path, or its JSON."""
    if value is None:
        return None
    found = _load(value, "--measurements")
    found = [found] if isinstance(found, dict) else found
    if not isinstance(found, list) or len(found) > MAX_MEASUREMENTS:
        raise SnapshotRefused(f"--measurements is a list of at most {MAX_MEASUREMENTS} {{start, end, label, color}}")
    marks = []
    for index, mark in enumerate(found):
        at = f"--measurements[{index}]"
        if not isinstance(mark, dict) or set(mark) - MEASUREMENT_KEYS:
            raise SnapshotRefused(f"{at} is {{start, end, label, color}}")
        for key in ("start", "end"):
            if not _numbers(mark.get(key), 3):
                raise SnapshotRefused(f"{at}.{key} is [x, y, z]")
        if not isinstance(mark.get("label"), str):
            raise SnapshotRefused(f"{at}.label is its words")
        if not _color(mark.get("color")):
            raise SnapshotRefused(f"{at}.color is #rrggbb")
        marks.append({"start": list(mark["start"]), "end": list(mark["end"]), "label": mark["label"], "color": mark["color"]})
    return marks


@dataclass
class View:
    """A view an annotation was drawn in, as a Quick Edit packet holds it: its camera (the snapshot
    contract's object: position, target, up, orthographicHalfHeight), its lens (``display.camera``:
    the projection) and its size."""

    camera: Any
    lens: dict[str, Any] | None
    size: tuple[int, int] | None


def _view_of(packet: dict[str, Any], label: str) -> View | None:
    """The view ``label`` names in a packet: a job whose output carries the label (the
    ``.snapshot.json``), or a view of the label (the request the viewer posts)."""
    def size(width: Any, height: Any) -> tuple[int, int] | None:
        return (int(width), int(height)) if isinstance(width, int) and isinstance(height, int) else None

    for job in packet.get("jobs") or []:
        if not isinstance(job, dict):
            continue
        for output in job.get("outputs") or []:
            if isinstance(output, dict) and output.get("label") == label:
                return View(job.get("camera"), (job.get("display") or {}).get("camera"),
                            size(output.get("width"), output.get("height")))
    for view in packet.get("views") or []:
        if isinstance(view, dict) and view.get("label") == label:
            return View(view.get("camera"), (view.get("display") or {}).get("camera"),
                        size(view.get("width"), view.get("height")))
    return None


@refusing("camera")
def authored(camera: Any, annotation: dict[str, Any] | None, source: Any, document: Path) -> tuple[Any, bool, View | None]:
    """The camera a still is drawn with, whether it is drawn exactly so (no fit to the model), and
    the view it came from. ``authored`` is the view the annotation's ink was drawn in: a mark names
    its view by label alone ("view 1", the last mark's), and the view is a job of the Quick Edit
    packet that carried the annotation -- ``source`` itself when it is one (``--annotation`` given a
    ``.snapshot.json``), else the newest packet beside the annotation file that draws ``document``.
    Anything else is itself, fitted. Refused by name when the marks name no view or no packet holds
    it."""
    if camera != AUTHORED:
        return camera, False, None
    if annotation is None:
        raise SnapshotRefused("--camera authored is the view an annotation's ink was drawn in: give --annotation FILE")
    label = next((mark["view"] for mark in reversed(annotation["marks"]) if mark.get("view")), None)
    if label is None:
        raise SnapshotRefused("--camera authored: the annotation's marks name no view they were drawn in")
    given = _load(source, "--annotation") if source is not None else None
    packets: list[dict[str, Any]] = [given] if _packet(given) else []
    beside = None
    if not packets and isinstance(source, (str, Path)) and not str(source).lstrip().startswith("{"):
        beside = Path(source).expanduser().resolve().parent
        for candidate in sorted(beside.glob(PACKETS), key=lambda path: path.stat().st_mtime, reverse=True):
            try:
                found = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                continue
            if _packet(found) and str(found.get("input") or "") and Path(found["input"]).resolve() == document:
                packets.append(found)
    for packet in packets:
        view = _view_of(packet, label)
        if view is not None and isinstance(view.camera, dict):
            unknown = sorted(set(view.camera) - CAMERA_KEYS)
            if unknown or not all(_numbers(view.camera.get(key), 3) for key in ("position", "target")):
                raise SnapshotRefused(f"--camera authored: {label!r}'s camera is no camera object "
                                      f"({', '.join(unknown) or 'it lacks a position or a target'})")
            return dict(view.camera), True, view
        if view is not None and isinstance(view.camera, str):
            return parse_camera(view.camera), False, view
    where = f"beside {Path(source).name} " if beside is not None else ""
    raise SnapshotRefused(f"--camera authored: the annotation's ink was drawn in {label!r}, and no Quick Edit packet "
                          f"(.snapshot.json) {where}holds that view of {document.name}: give the packet as --annotation")


@refusing("pose")
def parse_pose(value: str | None) -> Any:
    """``--pose``: a configuration's name, a configuration sequence at a time of it (``walk@0.6``), or
    ``{"<joint or coupling>": value}`` (JSON, or a JSON file of it)."""
    if value is None:
        return None
    text = value.strip()
    if not text:
        raise SnapshotRefused("--pose names a configuration or a sequence at a time (NAME@SECONDS), or gives joint "
                              "values as a JSON object")
    if text.startswith("{") or (text.endswith(".json") and Path(text).is_file()):
        parsed = _json_or_file(text, "--pose")
        if not isinstance(parsed, dict):
            raise SnapshotRefused("--pose is a configuration's name or a JSON object of joint values")
        return parsed
    return text


@refusing("size")
def parse_size(width: int | None, height: int | None, profile: str | None) -> tuple[int, int]:
    if profile and (width or height):
        raise SnapshotRefused("--size-profile names a size; give it, or --width and --height, not both")
    if profile:
        if profile not in SIZE_PROFILES:
            raise SnapshotRefused(f"--size-profile {profile!r} is not one of {', '.join(SIZE_PROFILES)}")
        return SIZE_PROFILES[profile]
    size = (width or DEFAULT_SIZE[0], height or DEFAULT_SIZE[1])
    for side in size:
        if not 16 <= side <= MAX_SIDE:
            raise SnapshotRefused(f"an image side is 16 to {MAX_SIDE} pixels, not {side}")
    return size


# --- the verb ------------------------------------------------------------------------------


DOCUMENTS = (".xbf", ".step", ".stp")
# The files no document, each read by its reader (``formats.KINDS``): meshes, robots, a drawing.
FILES = (".stl", ".3mf", ".glb", ".urdf", ".srdf", ".dxf", ".kicad_pcb", ".kicad_sch")
MESHES = (".stl", ".3mf", ".glb")


@dataclass
class Still:
    """What a picture is asked to show, checked: the display (mode, grid, clip, Explode, the
    projection), the camera and whether it is drawn exactly so (``exact``: ``--camera authored``,
    a job's own view; no fit), Preview, the size, the pose, the annotation and the measurements
    drawn over it, and how it is finished (a job's output settings): the fit's ``padding`` each
    side, a share of the picture, on every drawn vertex (``tight``) or the drawn parts' box, a
    ``transparent`` backdrop or a flat ``background`` colour, and ``scale`` times the size drawn and
    brought down (supersampling); ``view``, a part's named view it is drawn as (``view_of``: its
    camera, its section, its PMI).
    The request OCCT draws, and what a renderer process is handed (``as_json``)."""

    display: dict[str, Any] = field(default_factory=dict)
    camera: Any = None
    exact: bool = False
    preview: bool = False
    size: tuple[int, int] = DEFAULT_SIZE
    pose: Any = None
    annotation: dict[str, Any] | None = None
    measurements: list[dict[str, Any]] | None = None
    padding: float = PADDING
    tight: bool = True
    transparent: bool = False
    scale: float = 1.0
    view: str | None = None
    references: list[str] | None = None  # a board's: what its prompt named, lit (``parse_references``)
    background: str | None = None  # the flat colour behind a 3D document (``#rrggbb``); None: the look's own

    def as_json(self) -> dict[str, Any]:
        return {"display": self.display, "camera": self.camera, "exact": self.exact, "preview": self.preview,
                "size": list(self.size), "pose": self.pose, "annotation": self.annotation,
                "measurements": self.measurements, "padding": self.padding, "tight": self.tight,
                "transparent": self.transparent, "scale": self.scale, "view": self.view,
                "references": self.references, "background": self.background}

    @staticmethod
    def from_json(found: dict[str, Any]) -> "Still":
        return Still(dict(found.get("display") or {}), found.get("camera"), bool(found.get("exact")),
                     bool(found.get("preview")), tuple(found.get("size") or DEFAULT_SIZE), found.get("pose"),
                     found.get("annotation"), found.get("measurements"), float(found.get("padding", PADDING)),
                     bool(found.get("tight", True)), bool(found.get("transparent")), float(found.get("scale") or 1.0),
                     found.get("view"), found.get("references"), found.get("background"))

    @property
    def drawn(self) -> tuple[int, int]:
        """The size the picture is drawn at: its size, times ``scale`` (brought down after)."""
        return (max(1, round(self.size[0] * self.scale)), max(1, round(self.size[1] * self.scale)))


@refusing("references")
def parse_references(value: Any, document: Path) -> list[str] | None:
    """A board's ``references`` (a packet's, or a job's): what its prompt named, each a board reference
    (``#R1``, ``#track:<uuid>``, ``#F.Cu@x10y5..x20y15``), lit over the board; ``None`` for none. Each is
    checked as the language says it (``cad.engine.formats.kicad.refs``) and kept canonical."""
    if value is None:
        return None
    if Path(os.fspath(document)).suffix.lower() != ".kicad_pcb":
        raise SnapshotRefused(f"references light what a board's prompt named; {Path(os.fspath(document)).name} is no board")
    from cad.engine.formats.kicad.refs import parse_board_selector
    from cad.engine.render.board_refs import MAX_REFERENCES

    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise SnapshotRefused("references lists board references: #R1, #R1.2, #net:GND, #track:<uuid>, #F.Cu@x10y5..x20y15")
    if len(value) > MAX_REFERENCES:
        raise SnapshotRefused(f"references names at most {MAX_REFERENCES} things")
    canonical = []
    for item in value:
        selector = parse_board_selector(item)
        if selector is None:
            raise SnapshotRefused(f"references: {item!r} is not a board reference (#R1, #R1.2, #net:GND, #track:<uuid>, #F.Cu@x10y5)")
        canonical.append(selector.canonical)
    return canonical


def refusals(still: Still, structure: dict[str, Any], name: str) -> None:
    """What the document's view does not offer, refused by name before anything renders: Parts and
    Explode colour or move placed parts apart, and a document of one has nothing to part."""
    placed = len(structure.get("instances") or [])
    if placed >= 2 or still.preview:
        return
    count = f"{placed} part{'' if placed == 1 else 's'}"
    if still.display.get("mode") == "parts":
        raise SnapshotRefused(f"display.mode parts colours each placed part apart; {name} places {count}. Use solid.",
                              part="display.mode")
    if exploded_amount(still.display) > 0:
        raise SnapshotRefused(f"display.exploded moves a document's parts apart; {name} places {count}. "
                              "Remove display.exploded.", part="display.exploded")


def draws_pmi(still: Still, structure: dict[str, Any], name: str) -> bool:
    """Whether the picture draws the document's PMI (``structure["pmi"]``, its manufacturing
    annotations), as the viewer draws it: by default wherever the document carries any and its parts
    stand as made -- not exploded, posed or in Preview, where the viewer draws none; ``display.pmi``
    false draws none. Asked for (``display.pmi`` true, or a view of a document carrying any: its PMI
    is what a view shows) where it cannot be drawn, it is refused by name, never quietly left out."""
    asked = still.display.get("pmi")
    if asked is False:
        return False
    carried = bool(structure.get("pmi"))
    moved = [why for why, on in (("display.exploded", exploded_amount(still.display) > 0),
                                 ("--pose", still.pose is not None), ("--preview", still.preview)) if on]
    if asked is True and not carried:
        raise SnapshotRefused(f"display.pmi draws a document's PMI; {name} carries none. Remove display.pmi.")
    if (asked is True or (still.view is not None and carried)) and moved:
        who = "display.pmi draws the PMI" if asked is True else f"--view {still.view} draws its PMI"
        raise SnapshotRefused(f"{who} on the parts as made; {' and '.join(moved)} "
                              f"{'moves or restages' if len(moved) == 1 else 'move or restage'} them. "
                              "Remove one or the other.")
    return carried and not moved


def view_of(still: Still, structure: dict[str, Any], name: str, hidden: frozenset[int]) -> dict[str, Any] | None:
    """The part's named view a picture is drawn as (``still.view``), placed (``pmi.view_at``) where
    the picture shows its part -- ``{"view", "at"}`` -- or None for none. Refused by name before
    anything renders: a name no view has (``NAME``, or ``PART/NAME``; one two parts have is asked
    for by its part), one the viewer cannot apply, one whose part the picture does not show, one
    with a clip beside its own section, one with a section on an exploded picture (placed on the
    parts as made, which Explode then moves, its PMI drawn or not), and one whose section its
    placement turns off the world's axes: a still cuts only square to a world axis and never along
    another (law 17)."""
    if still.view is None:
        return None
    from cad.engine.render import pmi

    found = pmi.views(structure)
    prototypes = structure.get("prototypes") or []

    def part_name(view: dict[str, Any]) -> str:
        part = view["part"]
        return (prototypes[part].get("name") or f"part {part}") if part in range(len(prototypes)) else "no part"

    def full(view: dict[str, Any]) -> str:  # what names it whichever part has it: PART/NAME
        return f"{part_name(view)}/{view['name']}"

    named = [view for view in found if still.view in (view["name"], full(view))]
    if not named:
        listed = [full(view) for view in found]
        known = (f"its views are {', '.join(listed[:-1])} and {listed[-1]}" if len(listed) > 1
                 else f"its view is {listed[0]}" if listed else "it has none (cad.build123d's view)")
        raise SnapshotRefused(f"{name} has no view {still.view!r}; {known}")
    if len(named) > 1:
        raise SnapshotRefused(f"{name}: {still.view!r} is a view of {' and of '.join(map(part_name, named))}; "
                              f"give its part: {', '.join(map(full, named))}")
    [view] = named
    if not view["supported"]:
        raise SnapshotRefused(f"view {view['name']} of {part_name(view)} cannot be drawn: {view['unsupported']}")
    at = pmi.view_at(view, structure, hidden)
    if at is None:
        raise SnapshotRefused(f"view {view['name']} is of {part_name(view)}, which the picture does not show")
    clip = still.display.get("clip")
    if view["section"] and clip and clip.get("enabled") is not False:
        raise SnapshotRefused(f"view {view['name']} is cut by its own section; remove display.clip")
    if view["section"] and exploded_amount(still.display) > 0:
        raise SnapshotRefused(f"view {view['name']} is cut by its section on the parts as made; display.exploded "
                              "moves them apart. Remove one or the other.")
    if at["section_off"]:
        raise SnapshotRefused(f"view {view['name']}'s section is not on the axes of {part_name(view)}'s placement "
                              f"the picture shows: its {view['section']['axis']} axis is turned off the world's, and a "
                              "still cuts only square to a world axis, never along another")
    return {"view": view, "at": at}


def stamp() -> str:
    """The time a generated picture name carries: UTC, to the second (``20261022T174512Z``)."""
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


@refusing("out")
def names_a_folder(text: str) -> bool:
    """Whether OUT names a folder to write a generated name into: a trailing separator says so (a
    folder that need not exist yet), else a folder that is there. A trailing separator on a file
    that is there is refused: it names a folder, and what cannot become one."""
    path = Path(text).expanduser()
    if text.endswith(("/", "\\")):
        if path.exists() and not path.is_dir():
            raise SnapshotRefused(f"{text} ends in a separator, which names a folder, and {path} is a file")
        return True
    return path.is_dir()


def stem_of(source: Any) -> str:
    """What a generated picture name starts with: the drawn file's stem, a model's name, or a
    document's id."""
    named = getattr(source, "name", None)
    if isinstance(named, str) and not isinstance(source, Path):
        return named  # a Model
    return Path(os.fspath(source)).stem or "snapshot"


@refusing("out")
def picture_path(out: Any, source: Any, *, at: str | None = None, job: tuple[int, int] = (0, 1),
                 output: tuple[int, int] = (0, 1)) -> Path:
    """Where a picture is written: OUT as given, or -- OUT a folder (``names_a_folder``) -- a name
    made inside it, ``<stem>[_j<m>][_<n>]_<UTC time>.png`` (``stem_of`` the source; the job's place
    in a packet of several, and the output's in a job of several, where they tell pictures apart;
    ``at`` the one time every picture of a run shares)."""
    text = os.fspath(out)
    if not names_a_folder(text):
        return Path(text).expanduser().resolve()
    told = [f"j{job[0] + 1}"] if job[1] > 1 else []
    told += [str(output[0] + 1)] if output[1] > 1 else []
    return (Path(text).expanduser() / f"{'_'.join([stem_of(source), *told, at or stamp()])}.png").resolve()


def write_png(out: Path, data: bytes) -> None:
    """The one file a snapshot writes: beside ``out`` first, then moved over it, so a failure
    leaves whatever was at ``out`` as it was, and no temporary file beside it."""
    with staging(out) as temporary:
        temporary.write_bytes(data)
        replace_atomic(temporary, out)


def options(display: Any = None, camera: Any = None, grid: bool = False, width: int | None = None,
            height: int | None = None, size_profile: str | None = None, view: str | None = None, *,
            board: bool = False, schematic: bool = False) -> tuple[dict[str, Any], Any, tuple[int, int]]:
    """A snapshot's options as a function gives them -- ``display`` a mode, a
    JSON text or the display object, ``camera`` a preset, a pair, JSON text or a camera object --
    checked as the verb checks its flags (``view`` beside them: ``asked_view``)."""
    shown = parse_display(_flag_text(display, "--display"), bool(grid), board=board, schematic=schematic)
    framed = parse_camera(_flag_text(camera, "--camera"))
    asked_view(view, framed)
    return shown, framed, parse_size(width, height, size_profile)


def _flag_text(value: Any, flag: str) -> str | None:
    """``--display`` or ``--camera`` as a function may give it -- its text, or the object it names --
    as the text the flag's parser reads; anything else refused by name, as the flag takes it."""
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, dict):
        return json.dumps(value)
    takes = (f"a mode ({', '.join(DISPLAY_MODES)}) or the display object" if flag == "--display" else
             f"a preset ({', '.join(sorted(CAMERA_PRESETS))}), an azimuth:elevation pair or a camera object")
    raise SnapshotRefused(f"{flag} is {takes}, not {json.dumps(value, default=repr)[:80]}",
                          part="display" if flag == "--display" else "camera")


def draw(source: Any, out: Path, *, display: Any = None, camera: Any = None, grid: bool = False,
         preview: bool = False, pose: Any = None, width: int | None = None, height: int | None = None,
         size_profile: str | None = None, annotation: Any = None, measurements: Any = None,
         view: str | None = None) -> dict[str, Any]:
    """A build's document (an ``export.Source``, in this process's memory) drawn into ``out``:
    a model's picture (``Model.snapshot``). Served from memory over the process's mesh
    cache, so nothing the build meshed is meshed again."""
    shown, framed, size = options(display, camera, grid, width, height, size_profile, view)
    path = source.path or Path(out).with_suffix(".xbf")
    return snapshot(path, Path(out), display=shown, camera=framed, preview=bool(preview),
                    size=None if width is None and height is None and size_profile is None else size, pose=pose,
                    source=source, annotation=parse_annotation(annotation), measurements=parse_measurements(measurements),
                    annotation_source=annotation, view=view)


def snapshot(document: Path, out: Path, *, display: dict[str, Any] | None = None, camera: Any = None,
             preview: bool = False, size: tuple[int, int] | None = None, daemon: bool = True,
             pose: Any = None, source: Any = None, annotation: dict[str, Any] | None = None,
             measurements: list[dict[str, Any]] | None = None, annotation_source: Any = None,
             view: str | None = None, progress: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    """Draw ``document`` -- an ``.xbf`` or a ``.step`` the engine serves and meshes, or a file its
    reader reads (``FILES``: a mesh, a robot, a drawing) -- into ``out`` (a ``.png``); returns what
    was drawn and how long each stage took. ``pose``: a configuration's name (a robot's group
    state) or ``{joint: value}``, the engine placing each link by its pairs from the ground (a
    robot's by its joints from its root); None draws the document as built (a robot where the
    viewer opens it); a mesh has no mechanism to pose. ``source``: the document is a
    build's, held in this process (``draw``). ``annotation`` (``parse_annotation``'s) and
    ``measurements`` are drawn over the model; ``camera`` ``authored`` is the view the ink was
    drawn in, read from the Quick Edit packet ``annotation_source`` is (or is beside: ``authored``),
    and its size and projection unless ``size`` and ``display.camera`` say otherwise. ``size`` None
    is the default size. ``view``: a part's named view it is drawn as
    (``view_of``), refused with a camera. Raises ``SnapshotRefused`` for a request it will not
    draw, before rendering; one refused or failed leaves the file at ``out`` as it was
    (``write_png``). Where the picture is goes to ``progress`` where one is given, a frame each
    stage (``progress.py``: ``scene``, ``draw``, ``write``); inside a job of this process's (a
    worker's request) its frames are that job's."""
    started = time.perf_counter()
    document, out = Path(document).resolve(), Path(out).resolve()
    return _snapshot(document, out, display=display, camera=camera, preview=preview, size=size, daemon=daemon,
                     pose=pose, source=source, annotation=annotation, measurements=measurements,
                     annotation_source=annotation_source, started=started, view=view, progress=progress)


def _checked(document: Path, out: Path, source: Any = None) -> str:
    """What a picture draws and where it goes, checked before anything renders: SRC a file the
    stills draw, and there (unless a build's ``source`` holds it), or a document's id, OUT a
    ``.png``. SRC's suffix (an id's document is drawn as an ``.xbf``)."""
    if by_id(document):
        if out.suffix.lower() != ".png":
            raise SnapshotRefused(f"a snapshot is a .png; {out.name} is not one", part="out")
        return ".xbf"
    suffix = document.suffix.lower()
    if suffix not in DOCUMENTS and suffix not in FILES:
        raise SnapshotRefused(f"{document.name} is neither a document (.xbf, .step) nor a file the stills draw "
                              f"({', '.join(FILES)})", part="source")
    if source is None and not document.is_file():
        raise SnapshotRefused(f"no document {document}", part="source")
    if out.suffix.lower() != ".png":
        raise SnapshotRefused(f"a snapshot is a .png; {out.name} is not one", part="out")
    return suffix


def _snapshot(document: Path, out: Path, *, display: dict[str, Any] | None, camera: Any, preview: bool,
              size: tuple[int, int] | None, daemon: bool, pose: Any, source: Any, annotation: dict[str, Any] | None,
              measurements: list[dict[str, Any]] | None, annotation_source: Any, started: float,
              view: str | None = None, progress: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    suffix = _checked(document, out, source)
    display = dict(display or {})
    named = asked_view(view, camera)
    framed, exact, view = authored(camera, annotation, annotation_source, document)
    # What the viewer hid and isolated when the packet was written, unless the display says.
    for field, refs in packet_visibility(annotation_source).items():
        display.setdefault(field, refs)
    if view is not None and view.lens and "camera" not in display:
        display["camera"] = dict(view.lens)  # the view's projection
    size = size or (view.size if view is not None and view.size else DEFAULT_SIZE)
    still = Still(display, framed, exact, preview, tuple(size), pose, annotation, measurements, view=named)
    if suffix in MESHES and pose is not None:
        raise SnapshotRefused(f"--pose poses a document's mechanism; {document.name} is a mesh and has none", part="pose")
    if not out.parent.is_dir():
        out.parent.mkdir(parents=True, exist_ok=True)
    return _occt(document, out, still, daemon, source, started, progress)


def _job_scope(document: Path, outputs: list[Path], progress: Callable[[dict[str, Any]], None] | None) -> Any:
    """The job whose frames a picture's stages are (``progress.say``): this process's where one runs
    (a worker's request, a job's pictures) -- left as it is -- else a snapshot job of its own for the
    document (named by its id, or its file's name) and its pictures, each frame to ``progress``
    (``progress.building``)."""
    from cad.engine import progress as progressing

    if progressing.current() is not None:
        return contextlib.nullcontext()
    job = os.fspath(document) if by_id(document) else document.name
    return progressing.building(progressing.Progress(progress or (lambda _frame: None), kind="snapshot", job=job,
                                                     outputs=[str(path) for path in outputs]))


def _occt(document: Path, out: Path, still: Still, daemon: bool, source: Any, started: float,
          progress: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    """A document drawn by OCCT from the engine's meshes, or a file from what its reader read
    (``render/service.py``): by the daemon's render process for it, warm, or in this process
    (``daemon=False``, a model's own document from its worker's memory). The answer is the PNG's
    bytes; this writes the one file. A document named by its id is drawn by the engine from what
    it holds (``api._source``): read, never built. Its stages are said as the picture reaches them
    (``progress.py``): the daemon's or the worker's frames relayed to ``progress``, this process's
    said by itself (``_job_scope``), and ``write`` as the file is written."""
    from cad.engine.progress import say

    with _job_scope(document, [out], progress):
        if by_id(document) and source is None:
            from cad.engine import api

            spec = api._source(str(document))
            try:
                drawn = api._exported({"op": "export", "source": spec, "destinations": [],
                                       "draw_still": {"out": str(out), "still": still.as_json()},
                                       "cwd": os.getcwd()}, spec, lambda _text: None, daemon, progress)["drawn"]
            except Exception as error:
                if not (daemon and _here_instead(error)):
                    raise
                return _held_here(document, out, still, started)
            return {**drawn, "document": str(document)}  # the id it was named by, not the worker's stand-in
        if daemon and source is None:
            try:
                data, report = _drawn_by_engine(document, out, still, progress)
            except Exception as error:
                if not _here_instead(error):
                    raise
                data, report = _draw_here(document, still, None)
        else:
            data, report = _draw_here(document, still, source)
        # A build's document held in memory, no file of it (``draw``), is served under a name made from
        # ``out``: a path no file is at, which the report never names.
        stand_in = source is not None and getattr(source, "path", None) is None
        say("write", detail=out.name)
        return _written(document, out, data, report, started, named=None if stand_in else str(document))


#: What an engine that has no OpenGL context to draw in fails a picture with (``render.context.Unavailable``,
#: carried as the failure's type: ``api._failed``'s ``raised``).
NO_GL = "cad.engine.render.context.Unavailable"


def no_gl(error: BaseException) -> bool:
    """Whether ``error`` is the engine's failure to make an OpenGL context to draw a picture in (``NO_GL``)."""
    return getattr(error, "raised", None) == NO_GL


def drawable_here() -> str | None:
    """None when this process can draw a picture itself -- the kernel importable here and an OpenGL context
    made (``render.context.available``: on Linux an X display, this process's ``DISPLAY``) --, else why not.
    Asked only once the engine could not draw: it loads the kernel."""
    import importlib.util

    try:
        if importlib.util.find_spec("OCP") is None:
            return "this process has no CAD kernel to draw with"
    except (ImportError, ValueError):
        return "this process has no CAD kernel to draw with"
    from cad.engine.render.context import available

    return available()


def _here_instead(error: BaseException) -> bool:
    """Whether a picture the engine failed is drawn in this process instead: the engine had no OpenGL context
    (``no_gl``) and this process can draw (``drawable_here``), said once on stderr."""
    if not no_gl(error):
        return False
    why = drawable_here()
    if why is not None:
        return False
    print("warning: the engine could not make an OpenGL context to draw in (on Linux: it has no X display); "
          "this process draws the picture instead", file=sys.stderr)
    return True


def _drawn_by_engine(document: Path, out: Path, still: Still,
                     progress: Callable[[dict[str, Any]], None] | None) -> tuple[bytes, dict[str, Any]]:
    """A file's picture drawn by the daemon's render process for it: the PNG's bytes and what was drawn."""
    from cad.engine.client import request

    answer = request({"op": "draw", "path": str(document), "still": still.as_json(), "out": str(out)},
                     on_progress=progress)
    if answer is None:
        raise RuntimeError("no engine daemon")
    if "refused" in answer:
        raise SnapshotRefused(answer["refused"], part=answer.get("part"))
    if "failed" in answer:
        if "type" not in answer:
            raise RuntimeError(answer["failed"])
        from cad.engine import api

        raise api._failed(answer)  # an EngineError: the type the render process failed with in it
    return base64.b64decode(answer["png"]), answer["report"]


def _draw_here(document: Path, still: Still, source: Any) -> tuple[bytes, dict[str, Any]]:
    """A picture drawn in this process (``render/service.py``): a file read here, or a build's ``source``."""
    from cad.engine.formats import FormatError
    from cad.engine.render.service import draw_here

    try:
        return draw_here(document, still, source=source)
    except FormatError as error:
        raise SnapshotRefused(str(error), part="source") from None


def _held_here(document: Path, out: Path, still: Still, started: float) -> dict[str, Any]:
    """A held document's picture drawn in this process: the document exported by the engine to an xbf in a
    temporary folder (an export draws nothing), read and drawn here, and named by its id."""
    import tempfile

    from cad.engine import api
    from cad.engine.progress import say

    with tempfile.TemporaryDirectory(prefix="cad-snapshot-") as folder:
        saved = Path(folder) / "document.xbf"
        api.export(os.fspath(document), saved, progress=False)
        data, report = _draw_here(saved, still, None)
        say("write", detail=out.name)
        found = _written(saved, out, data, report, started, named=None)
    return {**found, "document": os.fspath(document)}


def _written(document: Path, out: Path, data: bytes, report: dict[str, Any], started: float, *,
             named: str | None = "") -> dict[str, Any]:
    """A picture drawn, written to ``out``: its warnings said, and what was drawn -- ``named``, the
    document's file (``document`` by default), or None for a document no file holds."""
    named = str(document) if named == "" else named
    _warn(report.get("unmeshed") or {})
    shown = Path(named).name if named else "the document"
    _warn_untextured(report.get("untextured") or {})
    _warn_left_out(shown, report.get("pmiLeftOut") or [])
    for warning in report.get("warnings") or []:
        print(f"warning: {shown}: {warning}", file=sys.stderr)
    write_png(out, data)
    report["timings"]["totalMs"] = round((time.perf_counter() - started) * 1000)
    found = {"ok": True, "output": str(out), **report, "bytes": out.stat().st_size}
    return {"document": named, **found} if named else found


# --- a job: a Quick Edit packet's views, drawn ---------------------------------------------------


def by_id(document: Any) -> bool:
    """Whether a picture's document is named by its id: drawn from what the engine holds."""
    from cad.engine.ids import is_id

    return is_id(os.fspath(document))


def job_input(job: Any) -> str | None:
    """The file a job draws, as it names it (its first job's, else the packet's), for whoever
    counts what was drawn; None where it names none, or cannot be read."""
    try:
        found = _load(job, "--job")
    except SnapshotRefused:
        return None
    first = found[0] if isinstance(found, list) and found else found
    jobs = first.get("jobs") if isinstance(first, dict) else None
    if isinstance(jobs, list) and jobs and isinstance(jobs[0], dict) and jobs[0].get("input"):
        return str(jobs[0]["input"])
    return str(first["input"]) if isinstance(first, dict) and first.get("input") else None


@refusing("job")
def _settings(value: Any, where: str, drawing: bool) -> dict[str, Any]:
    """A job's output settings (``output``), checked: ``sizeProfile``, ``padding`` (0 to 0.15 of
    the picture each side), ``tightFrame``, ``transparent``, ``renderScale`` (1 to 3), and
    ``background`` (a ``#rrggbb``: the flat colour behind a 3D document, in place of the look's own;
    not with ``transparent``, which draws on nothing, nor for a drawing, which stands on its paper)."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise SnapshotRefused(f"{where} is an object of {', '.join(sorted(SETTINGS_KEYS))}")
    unknown = sorted(set(value) - SETTINGS_KEYS)
    if unknown:
        raise SnapshotRefused(f"{where} has no {', '.join(unknown)}; it takes {', '.join(sorted(SETTINGS_KEYS))}")
    if "sizeProfile" in value and value["sizeProfile"] not in SIZE_PROFILES:
        raise SnapshotRefused(f"{where}.sizeProfile {value['sizeProfile']!r} is not one of {', '.join(SIZE_PROFILES)}")
    for key, (low, high) in (("padding", PADDING_RANGE), ("renderScale", RENDER_SCALE_RANGE)):
        number = value.get(key)
        if key in value and (isinstance(number, bool) or not isinstance(number, (int, float))
                             or not low <= number <= high):
            raise SnapshotRefused(f"{where}.{key} is a number from {low:g} to {high:g}")
    for key in ("tightFrame", "transparent"):
        if key in value and not isinstance(value[key], bool):
            raise SnapshotRefused(f"{where}.{key} is true or false")
    if "background" in value:
        if not _color(value["background"]):
            raise SnapshotRefused(f"{where}.background is a colour as #rrggbb, not {value['background']!r}")
        if value.get("transparent"):
            raise SnapshotRefused(f"{where} gives background and transparent: a picture stands on a colour or on nothing")
        if drawing:
            raise SnapshotRefused(f"{where} gives background, which is behind a model; a drawing stands on its paper")
    if drawing:
        framed = [key for key in ("padding", "tightFrame") if key in value]
        if framed:
            raise SnapshotRefused(f"{where} gives {' and '.join(framed)}, which fit a camera to a model; a drawing "
                                  "is framed by its plan view, or fitted whole with the pane's margin")
    return value


@refusing("camera")
def _view_camera(value: Any, where: str, projection: str, tight: bool) -> tuple[Any, bool]:
    """A job's camera (or an output's), and whether it is drawn exactly: the view's own camera --
    a position, a target and, orthographic, its half height -- with the tight frame off is the view
    the person looked through, placed as it is; any other camera is fitted (``--camera``'s)."""
    if value is None:
        return None, False
    camera = parse_camera(value if isinstance(value, str) else json.dumps(value))
    if not isinstance(camera, dict):
        return camera, False
    half = camera.get("orthographicHalfHeight")
    whole = _numbers(camera.get("position"), 3) and _numbers(camera.get("target"), 3) and (
        projection == "perspective" or (isinstance(half, (int, float)) and not isinstance(half, bool) and half > 0))
    if camera.get("up") is not None and not _numbers(camera["up"], 3):
        raise SnapshotRefused(f"{where}.up is [x, y, z]")
    return camera, bool(whole) and not tight


@refusing("size")
def _job_size(output: dict[str, Any], settings: dict[str, Any], flags: tuple[Any, Any, Any], where: str) -> tuple[int, int]:
    """An output's size: the flags' for every output, else its own, else its job's profile."""
    if any(flag is not None for flag in flags):
        return parse_size(*flags)
    width, height = output.get("width"), output.get("height")
    for key, side in (("width", width), ("height", height)):
        if side is not None and (isinstance(side, bool) or not isinstance(side, int)):
            raise SnapshotRefused(f"{where}.{key} is a number of pixels")
    if width is not None or height is not None:
        return parse_size(width, height, None)
    return SIZE_PROFILES[settings["sizeProfile"]] if settings.get("sizeProfile") else DEFAULT_SIZE


@refusing("job")
def job_pictures(job: Any, source: Any = None, *, display: Any = None, camera: Any = None, grid: bool = False,
                 preview: bool = False, pose: Any = None, width: int | None = None, height: int | None = None,
                 size_profile: str | None = None, annotation: Any = None,
                 measurements: Any = None, view: str | None = None) -> list[tuple[Path, Path, Still]]:
    """Every picture a job names (``--job``: a Quick Edit packet, a job, or a list of jobs), each
    ``(the file drawn, the picture written, what it shows)``, checked before anything renders.

    A job is a view: its ``camera`` (an output's own over it), its ``display`` (the parts it hid and
    isolated among it, and -- a robot's -- the visuals its ``selection`` hid), its pose
    (``jointValues``), Preview, the ink and dimensions over it (its own, else the packet's), and its
    output settings (``_settings``); each of its ``outputs`` a picture at its ``path`` (a folder
    gives a name in it: ``picture_path``) and size. ``source`` is drawn in place of every job's
    input; a flag given overrides every job: the display, the grid, the camera, Preview, the pose,
    the ink, the dimensions, and the size of every output; ``view`` (``--view``) draws every job as
    a part's named view, in place of its camera."""
    given = _load(job, "--job")
    if isinstance(given, dict) and isinstance(given.get("jobs"), list):
        unknown = sorted(set(given) - PACKET_KEYS)
        if unknown:
            raise SnapshotRefused(f"--job has no {', '.join(unknown)}; a packet has {', '.join(sorted(PACKET_KEYS))}")
        shared, jobs = given, given["jobs"]
    elif isinstance(given, list):
        shared, jobs = {}, given
    elif isinstance(given, dict) and "outputs" in given:
        shared, jobs = {}, [given]
    else:
        raise SnapshotRefused("--job is a Quick Edit packet ({input, jobs, ...}), a job ({input, camera, display, "
                              "outputs, ...}) or a list of jobs")
    if not jobs:
        raise SnapshotRefused("--job names no job")
    shown_flags = None  # parsed per file: each file family owns its Display vocabulary
    display = _flag_text(display, "--display")
    camera_flag = parse_camera(_flag_text(camera, "--camera"))
    view_flag = asked_view(view, camera_flag)
    pose_flag = parse_pose(pose) if isinstance(pose, str) else pose
    ink_flag = parse_annotation(annotation)
    dimensions_flag = parse_measurements(measurements)
    sizes = (width, height, size_profile)
    if any(flag is not None for flag in sizes):
        parse_size(*sizes)
    at = stamp()
    pictures: list[tuple[Path, Path, Still]] = []
    for j, view in enumerate(jobs):
        where = f"--job: jobs[{j}]"
        if not isinstance(view, dict):
            raise SnapshotRefused(f"{where} is an object: {{input, camera, display, outputs, ...}}")
        unknown = sorted(set(view) - JOB_KEYS)
        if unknown:
            raise SnapshotRefused(f"{where} has no {', '.join(unknown)}; a job takes {', '.join(sorted(JOB_KEYS))}")
        named = source if source is not None else view.get("input") or shared.get("input")
        if not named:
            raise SnapshotRefused(f"{where} names no input, and no SRC is given")
        document = Path(os.fspath(named))
        if not by_id(document):
            document = document.expanduser().resolve()
        board = document.suffix.lower() == ".kicad_pcb"
        schematic = document.suffix.lower() == ".kicad_sch"
        drawing = board or schematic or document.suffix.lower() == ".dxf"
        shown_flags = parse_display(display, grid, board=board, schematic=schematic) if display is not None else None
        settings = _settings(view.get("output"), f"{where}.output", drawing)
        tight, padding = settings.get("tightFrame", True), float(settings.get("padding", PADDING))
        scale = float(settings.get("renderScale", 1.0))
        if shown_flags is not None:
            shown = dict(shown_flags)
        else:
            if view.get("display") is not None and not isinstance(view["display"], dict):
                raise SnapshotRefused(f"{where}.display is the view's display object")
            shown = (parse_display(json.dumps(view["display"]), grid, board=board, schematic=schematic)
                     if view.get("display") else ({"grid": True} if grid else {}))
        selection = view.get("selection")
        if selection is not None:
            if not isinstance(selection, dict) or set(selection) - set(SELECTION_KEYS):
                raise SnapshotRefused(f"{where}.selection is {{hide, focus}}: the parts the view hid, or alone showed")
            for key, field_name in SELECTION_KEYS.items():
                if selection.get(key):
                    shown[field_name] = [*(shown.get(field_name) or []), *selection[key]]
            _visibility(shown)
        if view.get("preview") is not None and not isinstance(view["preview"], bool):
            raise SnapshotRefused(f"{where}.preview is true or false")
        studio = bool(preview or view.get("preview"))  # Preview's photographic look, in place of the display's mode
        projection = (shown.get("camera") or {}).get("projection") or ("perspective" if studio else "orthographic")
        ink = ink_flag if annotation is not None else parse_annotation(view.get("annotation", shared.get("annotation")))
        dimensions = dimensions_flag if measurements is not None else parse_measurements(
            view.get("measurements", shared.get("measurements")))
        lit = parse_references(view.get("references", shared.get("references")), document)
        posed = pose_flag if pose is not None else view.get("jointValues")
        if isinstance(posed, str):
            posed = parse_pose(posed)
        if posed is not None and document.suffix.lower() in MESHES:
            raise SnapshotRefused(f"{where}: --pose poses a document's mechanism; {document.name} is a mesh and has none")
        outputs = view.get("outputs")
        if not isinstance(outputs, list) or not outputs:
            raise SnapshotRefused(f"{where}.outputs lists the pictures it writes, at least one")
        for o, output in enumerate(outputs):
            at_output = f"{where}.outputs[{o}]"
            output = {"path": output} if isinstance(output, str) else output
            if not isinstance(output, dict) or not output.get("path"):
                raise SnapshotRefused(f"{at_output} is a path, or an object with a path")
            unknown = sorted(set(output) - OUTPUT_KEYS)
            if unknown:
                raise SnapshotRefused(f"{at_output} has no {', '.join(unknown)}; an output takes "
                                      f"{', '.join(sorted(OUTPUT_KEYS))}")
            out = picture_path(output["path"], document, at=at, job=(j, len(jobs)), output=(o, len(outputs)))
            _checked(document, out)
            size = _job_size(output, settings, sizes, at_output)
            if max(size) * scale > 2 * MAX_SIDE:
                raise SnapshotRefused(f"{at_output} is {size[0]}x{size[1]}, which renderScale {scale:g} draws past "
                                      f"{2 * MAX_SIDE} pixels a side")
            framed, exact = (_view_camera(camera_flag, "--camera", projection, tight) if camera is not None
                             else _view_camera(output.get("camera", view.get("camera")), f"{at_output}.camera",
                                               projection, tight))
            if view_flag is not None:
                framed, exact = None, False  # a part's named view is seen down its own camera, every job's
            if framed == AUTHORED:
                framed, exact, _view = authored(AUTHORED, ink, given if isinstance(given, dict) else None, document)
            pictures.append((document, out, Still(shown, framed, exact, studio, size,
                                                  posed, ink, dimensions, padding, tight,
                                                  bool(settings.get("transparent")), scale, view_flag, lit,
                                                  settings.get("background"))))
    written = [out for _document, out, _still in pictures]
    twice = sorted({str(out) for out in written if written.count(out) > 1})
    if twice:
        raise SnapshotRefused(f"--job writes {', '.join(twice)} twice: give each output a path of its own")
    for document, _out, still in pictures:
        if document.suffix.lower() == ".kicad_pcb":
            from cad.engine.render.board import refusals as board_refusals

            board_refusals(still, document.name)
        if document.suffix.lower() == ".kicad_sch":
            from cad.engine.render.schematic import refusals as schematic_refusals

            schematic_refusals(still, document.name)
        if document.suffix.lower() == ".dxf":
            from cad.engine.render.drawing import refusals as drawing_refusals

            drawing_refusals(still, document.name)
    return pictures


def draw_pictures(pictures: list[tuple[Path, Path, Still]], *, daemon: bool = True,
                  progress: Callable[[dict[str, Any]], None] | None = None) -> list[dict[str, Any]]:
    """A job's pictures drawn (``job_pictures``), each written to its file: through the daemon, a
    render process warm for each file, or in this process, each file served once for all its
    pictures. All or nothing: every picture is drawn into a staged file beside its output, and
    the staged files are moved over the outputs only once every one is drawn. A picture that
    fails leaves every output as it was and removes only the staged files (``_staged``). Where
    each picture is goes to ``progress`` (``snapshot``'s frames)."""
    with contextlib.ExitStack() as stages:  # each picture's staging folder, gone with the job
        staged = []
        for document, out, still in pictures:
            out.parent.mkdir(parents=True, exist_ok=True)
            staged.append((document, out, stages.enter_context(staging(out)), still))
        drawn = _draw_staged(staged, daemon, progress)
        for (_document, out, stage, _still), found in zip(staged, drawn):
            replace_atomic(stage, out)
            found["output"] = str(out)
        return drawn


def _draw_staged(staged: list[tuple[Path, Path, Path, Still]], daemon: bool,
                 progress: Callable[[dict[str, Any]], None] | None = None) -> list[dict[str, Any]]:
    """Each picture of a job drawn into its staged file (``draw_pictures``)."""
    if daemon or any(by_id(document) for document, _out, _stage, _still in staged):
        return [_occt(document, stage, still, daemon, None, time.perf_counter(), progress)
                for document, _out, stage, still in staged]
    from cad.engine.formats import FormatError
    from cad.engine.progress import say
    from cad.engine.render.service import draw_here_each

    drawn: list[dict[str, Any]] = []
    at = 0
    while at < len(staged):
        document = staged[at][0]
        # The pictures of one file in a row, drawn from one serve of it: one snapshot job, its stages
        # said once for the serve and the scene, then per picture (``draw_here_each``, ``say``).
        group = staged[at:at + next((n for n, picture in enumerate(staged[at:]) if picture[0] != document),
                                    len(staged) - at)]
        started = time.perf_counter()
        with _job_scope(document, [out for _document, out, _stage, _still in group], progress):
            try:
                answers = draw_here_each(document, [still for _document, _out, _stage, still in group])
            except FormatError as error:
                raise SnapshotRefused(str(error), part="source") from None
            for index, ((_document, out, stage, _still), (data, report)) in enumerate(zip(group, answers)):
                say("write", detail=out.name, count=[index, len(group)] if len(group) > 1 else None)
                drawn.append(_written(document, stage, data, report, started))
        at += len(group)
    return drawn


#: The parts the mesher's warning names before it counts the rest.
UNMESHED_NAMED = 4


def _warn(unmeshed: dict[str, list[int]]) -> dict[str, list[int]]:
    """One warning for the faces the mesher left without triangles, which the picture lacks: how many, of how
    many parts, the first ``UNMESHED_NAMED`` parts named with their faces' ordinals. A vendor's STEP leaves a
    few on a large assembly (a screw's tip, a sliver a boolean left), so it is a line, not a line a part."""
    if not unmeshed:
        return unmeshed
    count = sum(len(faces) for faces in unmeshed.values())
    named = [f"{name} ({', '.join(map(str, faces))})" for name, faces in unmeshed.items()]
    rest = len(named) - UNMESHED_NAMED
    listed = "; ".join(named[:UNMESHED_NAMED]) + (f"; and {rest} more part{'s' if rest != 1 else ''}" if rest > 0
                                                   else "")
    print(f"warning: the mesher left {count} face{'s' if count != 1 else ''} of {len(named)} "
          f"part{'s' if len(named) != 1 else ''} without triangles, so the picture does not draw "
          f"{'them' if count != 1 else 'it'}: {listed}", file=sys.stderr)
    return unmeshed


def _warn_left_out(document: str, left: list[dict[str, Any]]) -> None:
    """A warning for each of the document's PMI the picture leaves out (``render/pmi.left_out``),
    and why: its part's name first, the document's (as its warnings name it) for one on no part; a
    broken one's status said."""
    for item in left:
        status = "" if item["status"] == "ok" else f" ({item['status']})"
        print(f"warning: {item['part'] or document}: the picture does not draw PMI {item['id']}{status}: "
              f"{item['reason']}", file=sys.stderr)



def _warn_untextured(untextured: dict[str, dict[str, list[str]]]) -> None:
    """A warning for each part whose material's texture maps the picture leaves out (``untextured``)."""
    from cad.engine.document import untextured_said

    for name, materials in untextured.items():
        print(f"warning: {untextured_said(name, materials)}", file=sys.stderr)
