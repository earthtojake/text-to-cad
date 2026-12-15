"""A part's face groups and edge classes, as every still draws them: one face group per colour and
material (``FaceGroup``; matching faces drawn as one), and the edge classes a mesh's edges are drawn
in (``LINES``: ``feature`` -- feature, boundary and non-manifold edges, as the viewer groups them --,
``tangent`` and ``seam``)."""

from __future__ import annotations

from dataclasses import dataclass

from cad._engine.mesh_format import BOUNDARY, FEATURE, NONMANIFOLD, SEAM, TANGENT

__all__ = ["LINES", "FaceGroup"]

LINES = ("feature", "tangent", "seam")
_LINE_OF = {FEATURE: "feature", BOUNDARY: "feature", NONMANIFOLD: "feature", TANGENT: "tangent", SEAM: "seam"}


@dataclass(frozen=True)
class FaceGroup:
    """A painted colour and material identity, independent of face order."""

    color: tuple | None
    material_key: str | None
