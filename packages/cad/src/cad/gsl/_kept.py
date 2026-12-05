"""A GSL model's checked mesh, kept: where it is, what the record of the last check says, and whether it is the
model's as the file is now.

A ``.gsl`` is text, and what is shown, exported and drawn of it is its mesh, which only a check makes
(``cad inspect part.gsl``: ``cad.omega._check``). The check keeps the mesh that passed, and its record, in the
cache folder under the model's document id, as every view derived of a document is kept (law 2), never beside the
model: ``<cache>/documents/<id>/gsl/mesh.glb`` and ``mesh.json`` (the id ``cad._engine.ids.file_id``, the same in
every process, so the check in the omega integration's environment and the viewer agree on the folder). The mesh
is written first and the record last, each whole (``keep``), so a reader that finds a record finds its mesh.

The record (``mesh.json``)::

    {"format": 1, "source": <sha256 of the .gsl's bytes>, "imports": [[name, stamp], ...], "release": <cad's>,
     "gsl": <gsl's version>, "depth": 9, "scene": <@scene's size>, "verdict": "ok" | "failed",
     "findings": [<the first three, each {"code", "message"}>], "meshOf": <the source the kept mesh was made of>,
     "measurements": {...}}

It is keyed by the model's bytes, not its stamp, so a checkout that rewrites the file unchanged leaves it current;
by the stamps of the files it imports (``importMesh``, ``importStep``), which a model reads beside itself; and by
the release that checked it, since each release pins its own omega-core. A failed check writes the record alone,
its findings and the source that failed, and leaves the last passing mesh where it is (``meshOf`` still names what
it was made of).

``state`` is what the viewer lists of a model (``cad._viewer.gsl_mesh``): ``current`` (the kept mesh is the
model's as it is), ``stale`` (the model changed since: the last mesh is still there), ``failed`` (the last check
of the model as it is failed) or ``none`` (nothing kept). ``fresh`` is the kept mesh where ``cad export`` and
``cad snapshot`` can take it as it is.

The standard library alone: the viewer service imports this, and nothing of omega.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

__all__ = ["FOLDER", "FORMAT", "MESH", "RECORD", "STATES", "digest", "folder", "fresh", "imports", "keep", "read",
           "state"]

#: The folder of a model's document folder in the cache that holds what its check keeps.
FOLDER = "gsl"
MESH = "mesh.glb"
RECORD = "mesh.json"
#: The record's format: a record of another is no record.
FORMAT = 1
#: What the viewer says of a model's mesh (``state``), and ``unsupported`` where omega-core has no build.
STATES = ("current", "stale", "failed", "none", "unsupported")
#: The files a model reads beside itself: ``importMesh 0 "scan.stl";``, ``part = importStep "part.step";``.
_IMPORTED = re.compile(r"\bimport(?:Mesh|Step)\b[^\"\n;]*\"([^\"\n]+)\"")


def folder(path: str | os.PathLike) -> Path:
    """The folder that holds what the check of the model at ``path`` keeps."""
    from cad._engine.ids import file_id
    from cad._state.library import DOCUMENTS
    from cad._state.places import cache_dir

    return cache_dir() / DOCUMENTS / file_id(path) / FOLDER


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def imports(path: str | os.PathLike, data: bytes) -> list[list[Any]]:
    """Each file the model at ``path`` (its bytes ``data``) imports beside itself, by the name it gives, with its
    stamp (None: not there), sorted."""
    from cad._state.folder import file_version

    names = sorted(set(_IMPORTED.findall(data.decode("utf-8", errors="replace"))))
    return [[name, file_version(Path(path).parent / name)] for name in names]


def read(path: str | os.PathLike) -> dict[str, Any] | None:
    """The record of the last check of the model at ``path``, or None: none kept, or one that does not read."""
    try:
        record = json.loads((folder(path) / RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) and record.get("format") == FORMAT else None


def keep(path: str | os.PathLike, record: dict[str, Any], mesh: Path | None = None) -> None:
    """The check of the model at ``path`` kept: ``mesh``, the GLB that passed, where one did, then ``record`` (its
    ``format`` set here), each written whole. A cache folder that cannot be written keeps nothing, said by the
    ``OSError``."""
    from cad._internal.atomic_replace import replace_atomic, temp_suffix, write_bytes_atomic

    where = folder(path)
    where.mkdir(parents=True, exist_ok=True)
    if mesh is not None:
        staged = where / f"{MESH}{temp_suffix()}"
        try:
            staged.write_bytes(Path(mesh).read_bytes())
            replace_atomic(staged, where / MESH)
        finally:
            staged.unlink(missing_ok=True)
    write_bytes_atomic(where / RECORD, json.dumps({**record, "format": FORMAT}, indent=1).encode("utf-8"))


def _now(path: str | os.PathLike) -> tuple[str, list[list[Any]]] | None:
    """The model's source digest and imports as the file is now, or None where it does not read."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    return digest(data), imports(path, data)


def state(path: str | os.PathLike) -> tuple[str, dict[str, Any] | None]:
    """What is kept of the model at ``path``, and its record: ``current``, ``stale``, ``failed`` or ``none``
    (``STATES``; ``unsupported`` is the platform's, said by the caller)."""
    record = read(path)
    meshed = (folder(path) / MESH).is_file()
    now = _now(path)
    if record is None or now is None:
        return ("stale" if meshed else "none"), record
    if [record.get("source"), record.get("imports")] == list(now):
        if record.get("verdict") == "failed":
            return "failed", record
        if record.get("verdict") == "ok" and meshed:
            return "current", record
    return ("stale" if meshed else "none"), record


def fresh(path: str | os.PathLike, release: str) -> Path | None:
    """The kept mesh of the model at ``path`` where it is the model's as the file is now, checked by ``release``
    (a release pins its own omega-core), else None."""
    record = read(path)
    now = _now(path)
    mesh = folder(path) / MESH
    if record is None or now is None or not mesh.is_file():
        return None
    if record.get("verdict") != "ok" or record.get("release") != release:
        return None
    return mesh if [record.get("meshOf"), record.get("imports")] == list(now) else None
