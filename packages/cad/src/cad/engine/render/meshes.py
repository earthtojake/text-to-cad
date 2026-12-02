"""Where the prototype's meshes come from: the engine's, never OCCT's.

- ``engine_meshes``: a server of this process's own reads the document and meshes every part on its pool
  (``serve.Server.mesh_all``), then hands each part's XBM buffer -- the bytes a snapshot draws, made by the
  engine's mesher as the daemon's are.
- ``save``/``load``: those buffers kept in a folder, a cold run's pre-built cache (prototype
  only: the engine itself writes no mesh to disk).
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any


def engine_meshes(path: Path) -> tuple[dict[str, Any], dict[str, bytes], dict[str, float]]:
    """The document's structure and every part's XBM buffer, meshed by the engine's mesher in a server of this
    process's own, with how long that took."""
    from cad.engine.serve import Server

    server = Server()
    try:
        started = time.perf_counter()
        doc = server.document(server.add(Path(path).resolve()))
        meshed = server.mesh_all(doc, None)
        structure = server.structure(doc)
        buffers = {p["key"]: server.cache.get(server.held_as(doc, p["key"])) for p in structure["prototypes"]}
    finally:
        server.stop()
    return structure, buffers, {"mesh": time.perf_counter() - started, "pool_seconds": meshed.get("seconds", 0.0)}


def save(folder: Path, buffers: dict[str, bytes]) -> None:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for key, data in buffers.items():
        (folder / f"{key}.xbm").write_bytes(data)


def load(folder: Path, keys: list[str]) -> dict[str, bytes]:
    folder = Path(folder)
    return {key: (folder / f"{key}.xbm").read_bytes() for key in keys}
