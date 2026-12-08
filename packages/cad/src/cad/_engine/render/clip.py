"""The viewer's Clip, as the stills draw it (``core.CoreScene._clip``): one plane cutting the model
and its cut capped, as core's ``lib/viewer/sectionCaps.js`` caps it.

**The viewer.** ``display.clip`` is one plane along an axis, at ``at`` (in the file's unit, the one
a person reads a length of the model in -- a document's millimetres, a robot's or a GLB's metres, a
3MF's declared unit: core's ``lib/viewer/sceneUnits.js``, ``clipInWorld``; else the middle of the
model at rest), keeping the lower side (``invert`` the upper). Each mesh is capped where it is cut
by a stencil pass and an unlit plane (``MeshBasicMaterial``) in #e9a451, the one section colour, or in
the mesh's own colour where ``partColors`` is true: a flat fill, hiding whatever is behind the cut, lit by
nothing. The grid is never cut.

**Here.** ``cut`` is the plane, which the renderer cuts every part with (its scene's ``clip``), and
each instance shown its ``cap`` item, drawn flat where the plane cuts the part. The cap's colour
(``cap_colour``) is #e9a451 as it is (sRGB), unless ``partColors`` is true: then the instance's -- its
colour or its part's, else the look's fill; the palette's colour in Parts -- linear and raised to
``LOOK.colour_power`` as a lit face's albedo is (power 1 in Preview's PBR). Wireframe draws no faces and so
no caps.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from cad._engine.render.look import LOOK

CAP = "#e9a451"  # the viewer's cap when it is not in the part's colour


def cut(scene: Any, clip: dict[str, Any]) -> tuple[list[float], list[float]]:
    """The clip's plane as a normal and a point on it, the normal pointing into the half the cut keeps (OCCT
    keeps the half-space the normal points into). ``at`` is in the file's unit, as the viewer reads it
    (``clipInWorld``): ``scene.millimetres_per_unit`` of the scene's millimetres each; without it
    the plane goes through the middle of the model at rest."""
    axis = "xyz".index(clip.get("axis", "x"))
    if clip.get("at") is not None:
        at = float(clip["at"]) * scene.millimetres_per_unit
    else:
        low, high = scene.rest_bounds()
        at = (low[axis] + high[axis]) / 2
    normal, point = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
    normal[axis] = 1.0 if clip.get("invert") else -1.0
    point[axis] = at
    return normal, point


def _linear(value: Any) -> np.ndarray:
    """A ``#rrggbb`` (sRGB) or an rgb(a) tuple (linear) as linear RGB."""
    if isinstance(value, str):
        from cad._engine.render.grid import hex_colour, to_linear

        return to_linear(hex_colour(value))
    return np.asarray(value[:3], float)


def cap_colour(scene: Any, index: int, clip: dict[str, Any]) -> tuple[float, float, float]:
    """Instance ``index``'s cap colour, linear, as the frame buffer is to hold it."""
    if clip.get("partColors", False) is not True:
        return tuple(float(c) for c in _linear(CAP))  # type: ignore[return-value]
    from cad._engine.render.occt import PARTS

    instance = scene.structure["instances"][index]
    if scene.mode == "parts":
        rgba: Any = PARTS[instance.get("palette", index) % len(PARTS)]
    else:
        rgba = instance.get("color") or scene.prototypes[instance["prototype"]].get("color") or LOOK.fill
    power = 1.0 if scene.preview else LOOK.colour_power
    return tuple(round(float(c), 6) for c in np.clip(_linear(rgba), 0, 1) ** power)  # type: ignore[return-value]
