"""The kernel-free half of tessellation: the part buffer a renderer reads without parsing
(``Mesh``, its wire form ``XBM2``, which ``mesh.py`` describes) and the classes its edge table
names. Producers, the HTTP server and the mesh files' readers share it; the kernel's mesher
(``mesh.py``) makes one from a shape, a mesh file's reader from its triangles."""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

# numpy is loaded by a mesh's bytes alone (``Mesh.to_bytes``, ``Mesh.from_bytes``): what names a kept mesh or structure
# (``meshed_by``, ``structured_by``) is read where numpy is not installed, as the generated files' check reads it.
if TYPE_CHECKING:
    import numpy as np

# The tessellation (``mesh.py`` says why): a deviation of 0.25 (per cent of the box's mean side,
# its summed sides /300 as FreeCAD writes its own default of 0.5) and FreeCAD's angular deflection
# of 28.5 degrees.
DEVIATION = 0.25
ANGULAR = math.radians(28.5)
# The pair, by name: what a served part's URL carries (the structure's ``tessellation``).
TESSELLATION = f"{DEVIATION:g}-{math.degrees(ANGULAR):g}"

# The rules a part's facts are made by (libcad's ``cad_fact`` and ``cad_measure``), by number: whatever keeps facts (the
# document's reader, ``render.kept.Kept``) keeps them by it too, so facts made by other rules are never answered.
# 2: the part's box is the union of its faces' boxes, areas, centroids and volumes are integrated adaptively, and a
# face's checker verdict is in the part's whole table only where its mesh left the face without triangles.
FACTS_VERSION = 2

MAGIC = b"XBM2"
VERSION = 2
HEADER = struct.Struct("<4sI6I7I2f3I")
assert HEADER.size == 80

# The mesher's own number: another where libcad's mesher makes other bytes of a part's shape bytes at the same
# tessellation on the same OCCT release. A kept mesh is read back only where every number that decides its bytes is
# the one it was made by (``meshed_by``), so a change to the mesh's bytes that moves none of the others moves this one;
# the native meshes' digests the tests keep fail until it does (tests/python/packages/cad/engine/test_mesh_folders.py).
MESHING = 1
# The OCCT release libcad's builds mesh on (``cad._libcad.occt_version()``, which that test holds this to), named here
# so what names a kept mesh is read without loading the library.
OCCT = "8.0.1"


def meshed_by(mesher: str) -> list:
    """What decides the bytes of a part's mesh beside its shape bytes, which the folder a kept mesh is in is named by
    (``render.kept``): its ``mesher`` -- ``native``, libcad's library (another mesher, which might agree with it within a
    tolerance and not to the byte, keeps its meshes apart) -- the mesh's format (``VERSION``), the mesher's number (``MESHING``), the
    OCCT release (``OCCT``) and the tessellation (``TESSELLATION``). Never the release of cad, the digest of libcad's
    sources or its file: a release that changes none of these keeps its meshes."""
    return [mesher, VERSION, MESHING, OCCT, TESSELLATION]


# The structure's own number: another where libcad makes another structure of the same file's bytes (a document's
# prototypes, their keys, names, colours and placements, as ``structure()`` answers them) at the same tessellation on
# the same OCCT release. Every build of its library makes the same bytes of a file (``packages/libcad/tools/compare.py``
# holds two builds byte for byte), so a structure kept is read by every page and reader whose numbers are the ones it was
# made by (``structured_by``), whatever release made it; the structures' digests the tests keep fail until it moves
# (tests/python/packages/cad/engine/test_structure_digests.py).
STRUCTURE = 1


def structured_by() -> list:
    """What decides the bytes of a document's structure beside the file's: the structure's number (``STRUCTURE``), the
    OCCT release (``OCCT``: a STEP's parts are what OCCT reads of it) and the tessellation the structure names
    (``TESSELLATION``). The same for libcad's library and its module; never the release of cad, the digest of libcad's
    sources or its file: a release that changes none of these reads the structures an earlier one kept."""
    return ["structure", STRUCTURE, OCCT, TESSELLATION]

FEATURE, TANGENT, SEAM, BOUNDARY, NONMANIFOLD = 1, 2, 3, 5, 6
CLASS_NAMES = {FEATURE: "feature", TANGENT: "tangent", SEAM: "seam", BOUNDARY: "boundary",
               NONMANIFOLD: "non-manifold"}


@dataclass
class Mesh:
    positions: np.ndarray  # (V, 3) float32
    normals: np.ndarray  # (V, 3) float32; None for a mesh file of a format with none, never sent
    indices: np.ndarray  # (I,) uint32
    faces: np.ndarray  # (F, 3) uint32: ordinal, first index, index count
    edges: np.ndarray  # (E, 4) uint32: ordinal, first point, point count, class
    edge_points: np.ndarray  # (P, 3) float32
    vertices: np.ndarray  # (X, 4) float32: ordinal, x, y, z
    linear: float = 0.0
    angular: float = 0.0
    unmeshed: dict[int, str] = field(default_factory=dict)  # face ordinal: its BRepCheck verdict

    @property
    def triangles(self) -> int:
        return len(self.indices) // 3

    @property
    def nbytes(self) -> int:
        return sum(array.nbytes for array in (self.positions, self.normals, self.indices, self.faces, self.edges,
                                              self.edge_points, self.vertices))

    def to_bytes(self) -> bytes:
        import numpy as np

        arrays = [np.ascontiguousarray(self.positions, "<f4"), np.ascontiguousarray(self.normals, "<f4"),
                  np.ascontiguousarray(self.indices, "<u4"), np.ascontiguousarray(self.faces, "<u4"),
                  np.ascontiguousarray(self.edges, "<u4"), np.ascontiguousarray(self.edge_points, "<f4"),
                  np.ascontiguousarray(self.vertices, "<f4")]
        offsets = []
        at = HEADER.size
        for array in arrays:
            offsets.append(at)
            at += array.nbytes  # every element is 4 bytes: every offset stays aligned
        header = HEADER.pack(MAGIC, VERSION, len(self.positions), len(self.indices), len(self.faces),
                             len(self.edges), len(self.edge_points), len(self.vertices), *offsets,
                             self.linear, self.angular, 0, 0, 0)
        return b"".join([header, *(array.tobytes() for array in arrays)])

    @staticmethod
    def from_bytes(data: bytes) -> "Mesh":
        (magic, version, *rest) = HEADER.unpack_from(data)
        if magic != MAGIC or version != VERSION:
            raise ValueError("not a mesh buffer")
        import numpy as np

        counts, offsets, (linear, angular) = rest[:6], rest[6:13], rest[13:15]
        nodes, indices, faces, edges, points, vertices = counts

        def view(at: int, dtype: str, count: int, width: int) -> np.ndarray:
            array = np.frombuffer(data, dtype, count * width, offsets[at])
            return array.reshape(-1, width) if width > 1 else array

        found = Mesh(view(0, "<f4", nodes, 3), view(1, "<f4", nodes, 3), view(2, "<u4", indices, 1),
                     view(3, "<u4", faces, 3), view(4, "<u4", edges, 4), view(5, "<f4", points, 3),
                     view(6, "<f4", vertices, 4), linear, angular)
        found.unmeshed = {int(ordinal): "" for ordinal, _first, count in found.faces if count == 0}
        return found
