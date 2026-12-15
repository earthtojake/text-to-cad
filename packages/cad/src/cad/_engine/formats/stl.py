"""An STL's triangles, binary or ASCII, read with numpy: one part, its numbers taken as
millimetres (an STL says no unit; the viewer draws its numbers as they are).

Binary or ASCII is told as three's ``STLLoader`` tells it, but for bytes after the facets: binary when
the header, the count and that many 50-byte facets fit in the file (bytes after them are not read, as most
readers take them); else ASCII when ``solid`` opens it (within its first bytes); else a binary STL that
does not hold the facets its header counts -- cut short, or no STL at all -- refused. A vertex that is not a
finite number (``nan``, ``inf``) is refused too: no file is written of it. A facet's own normal is not
read: the viewer smooths or creases the triangles itself (``buffer.py``)."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np

__all__ = ["StlError", "read_stl"]

_FACET = np.dtype([("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("attribute", "<u2")])
_VERTEX = re.compile(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)")


class StlError(ValueError):
    """A file that does not read as an STL, said by name."""


def _binary(data: bytes) -> bool:
    if len(data) >= 84 and 84 + 50 * int.from_bytes(data[80:84], "little") <= len(data):
        return True
    return not any(data[offset:offset + 5] == b"solid" for offset in range(5))


def _finite(corners: np.ndarray, name: str) -> np.ndarray:
    """``corners``, each a finite number; else refused, naming the first that is not."""
    bad = np.flatnonzero(~np.isfinite(corners))
    if bad.size:
        raise StlError(f"{name}: a vertex is not a finite number ({float(corners.flat[bad[0]])!r})")
    return corners


def read_stl(path: Path) -> np.ndarray:
    """The triangles of the STL at ``path``: (M, 3, 3) float64, as its numbers are."""
    data = Path(path).read_bytes()
    name = Path(path).name
    if _binary(data):
        if len(data) < 84:
            raise StlError(f"{name} is too short to be an STL")
        count = int.from_bytes(data[80:84], "little")
        if 84 + 50 * count > len(data):
            raise StlError(f"{name} is not a whole STL: its header counts {count} facets of 50 bytes, and "
                           f"{len(data) - 84} bytes follow it")
        facets = np.frombuffer(data, _FACET, count, 84)
        return _finite(facets["corners"].astype(np.float64), name)
    found = _VERTEX.findall(data)
    if len(found) % 3:
        raise StlError(f"{name}: an ASCII STL's vertices come three to a facet; it has {len(found)}")
    try:
        corners = np.array(found, dtype=np.float64).reshape(-1, 3, 3)
    except ValueError as error:
        raise StlError(f"{name}: a vertex is not three numbers ({error})") from None
    return _finite(corners, name)
