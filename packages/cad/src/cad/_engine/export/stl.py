"""Binary STL: every placed triangle, in millimetres, its normal from its corners. The header is
the document's name, and the export's own tolerance and angle after it when it gave either."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

import numpy as np

from cad._engine.arithmetic import norm
from cad._engine.export import within
from cad._engine.export.mesh import meshes, placed_points

__all__ = ["header", "write"]

_RECORD = np.dtype([("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("attribute", "<u2")])


def header(name: str, tolerance: float | None, angle: float | None = None) -> bytes:
    """The 80 bytes before the triangles: the name, cut to leave room for the tolerance and the angle
    it was meshed to within when the export gave either."""
    meshed = within(tolerance, angle)
    said = f" (meshed within {meshed})".encode("ascii") if meshed else b""
    return (name.encode("ascii", "replace")[:80 - len(said)] + said).ljust(80, b" ")


def write(view: Any, path: Path) -> None:
    held = meshes(view)
    total = sum(held[placed.prototype].triangles for placed in view.placements)
    with open(path, "wb") as handle:
        handle.write(header(view.name, view.tolerance, view.angle))
        handle.write(struct.pack("<I", total))
        for placed in view.placements:
            mesh = held[placed.prototype]
            if not mesh.triangles:
                continue
            corners = placed_points(mesh.positions, placed.matrix)[mesh.indices.reshape(-1, 3)]
            normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
            lengths = norm(normal)[:, None]
            rows = np.zeros(len(corners), dtype=_RECORD)
            rows["normal"] = normal / np.where(lengths > 0, lengths, 1)
            rows["corners"] = corners
            handle.write(rows.tobytes())
