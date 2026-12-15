"""What made each element of a model's document, carried in its ``.xbf``: written by the build beside the
element names, answered by any reader of the file (``made_by``), with or without the worker that built it.

A build writes, on each named part's label (``document.PROVENANCE_GUID``), the part's record (``record``):
per feature its names hold, the feature's operation, the function that called it and that function's file,
relative to the document's folder as the build closure spells its paths (``previous``); and the part's fold
table, what each folded atom of its names stands for (``kernel.trace``), so a folded name is spelled out
again. JSON, compressed (zlib, then base64: an ASCII string attribute), the schema and the part's geometry
key first, so a reader finds a part's record by scanning the file's bytes for it (``records``) -- no kernel,
no OCAF read. A record is made of what the part's names are made of alone (no line, no time, no absolute
path), so a fresh build and a warm one write the same one, and a warm build writes again only the labels of
the parts whose names or features changed (libcad's kept document, patched).

No line is written (the design laws' **names are the durable tie to code**): the line is read where it is
now. ``made_by`` finds the function in the file the record names, relative to the document's folder: the
line of the assignment in it that names the feature (``sources``' assignment sites), else of its ``def``.
It says whether that file is the one the document was built from (``changed``: its bytes against the
SHA-256 the build closure recorded of it), so a comment edited since the build -- which builds nothing
again -- still answers the line the function is at now. A file that is not there answers its function
and path with no line. A document with no record (written by an earlier release, or another program)
answers no ``made_by``.
"""

from __future__ import annotations

import ast
import base64
import json
import os
import re
import threading
import zlib
from collections import OrderedDict
from pathlib import Path
from typing import Any

__all__ = ["SCHEMA", "features_of", "folded_atoms", "made_by", "record", "records", "table"]

SCHEMA = "cadgen.engine provenance/1"
# The start of every record's text, then the part's key: what a scan of a file's bytes finds.
_PREFIX = b'{"schema":"' + SCHEMA.encode() + b'","key":"'
_KINDS = {"face": "faces", "edge": "edges", "vertex": "vertices"}
# Per file read (its path, size and time), its records by key: the most recently read last.
_READ: "OrderedDict[tuple, dict[str, list[str]]]" = OrderedDict()
_READ_HELD = 16
# Per source digest, where each function is defined (``_defined``).
_DEFINED: "OrderedDict[str, dict[str, int]]" = OrderedDict()
_LOCK = threading.Lock()


def folded_atoms(text: str) -> list[str]:
    """The folded atoms of names one per line, or of a derivation: read off each '~',
    which only a folded atom holds -- the feature before it, back to the ':' or the
    start, and the twelve hex digits of the digest after it."""
    pieces = text.split("~")
    return [f"{piece.rsplit(':', 1)[-1]}~{after[:12]}" for piece, after in zip(pieces, pieces[1:])]


def features_of(text: str) -> list[str]:
    """The features a derivation names, in order, its last step's last: its atoms' and its steps'."""
    atom, *steps = text.split(";")
    found = [atom.split("~", 1)[0] if "~" in atom else atom.rsplit(".", 1)[0]]
    for step in steps:
        head, *extras = step.split("+")
        found.extend(extra[2:].split("~", 1)[0] if "~" in extra else extra[2:].rsplit(".", 1)[0] for extra in extras)
        if ":" in head:
            found.append(head.split(":", 1)[1])
    return found


def _last_feature(name: str) -> str:
    text = name.split(":", 1)[1] if ":" in name[:2] else name
    found = features_of(text)
    return found[-1] if found else ""


def record(key: str, features: dict[str, dict[str, Any]], table: dict[str, str], folder: Path) -> str | None:
    """A part's record as its label holds it: ``features`` its names' features (each its ``operation``,
    ``function`` and ``file``, an absolute path), ``table`` its fold table, ``folder`` the document's. None
    for a part whose names name no feature."""
    if not features:
        return None
    from cad._engine.previous import _relative

    held = {"features": {name: [found.get("operation"), found.get("function"), _relative(found.get("file"), folder)]
                         for name, found in sorted(features.items())},
            "table": dict(sorted(table.items()))}
    text = json.dumps(held, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode()
    packed = base64.b64encode(zlib.compress(text, 6)).decode("ascii")
    return json.dumps({"schema": SCHEMA, "key": key, "data": packed}, ensure_ascii=True, separators=(",", ":"))


def records(data: bytes) -> dict[str, list[str]]:
    """Every part's record a document's bytes hold, by the part's key: the records' texts, in the file's order
    (two labels of one geometry, painted apart, hold one each)."""
    found: dict[str, list[str]] = {}
    at = data.find(_PREFIX)
    while at >= 0:
        end = data.find(b"}", at)
        if end < 0:
            break
        text = data[at:end + 1]
        try:
            held = json.loads(text)
            found.setdefault(str(held["key"]), []).append(held["data"])
        except (ValueError, KeyError, TypeError):
            pass
        at = data.find(_PREFIX, end)
    return found


def _read(path: Path) -> dict[str, list[str]]:
    """The records of the file at ``path`` (``records``), read once per state of the file."""
    stat = path.stat()
    state = (str(path), stat.st_size, stat.st_mtime_ns)
    with _LOCK:
        found = _READ.get(state)
        if found is not None:
            _READ.move_to_end(state)
            return found
    found = records(path.read_bytes())
    with _LOCK:
        _READ[state] = found
        while len(_READ) > _READ_HELD:
            _READ.popitem(last=False)
    return found


def _unpacked(data: str) -> dict[str, Any] | None:
    try:
        held = json.loads(zlib.decompress(base64.b64decode(data, validate=True)))
    except (ValueError, zlib.error, TypeError):
        return None
    return held if isinstance(held, dict) and isinstance(held.get("features"), dict) else None


def _spelled(text: str, table: dict[str, str], depth: int = 0) -> str:
    """A name with every folded atom it holds spelled out, from its part's table."""
    for atom in folded_atoms(text):
        if atom in table and depth < 64:
            text = text.replace(atom, _spelled(table[atom], table, depth + 1))
    return text


def table(path: Path | str, key: str) -> dict[str, str]:
    """Part ``key``'s fold table in the ``.xbf`` at ``path``: what each folded atom of its names stands for, from
    every record of it the file holds; empty for a file or part with none."""
    try:
        held = _read(Path(path))
    except OSError:
        return {}
    found: dict[str, str] = {}
    for data in held.get(key, ()):
        unpacked = _unpacked(data)
        if unpacked is not None and isinstance(unpacked.get("table"), dict):
            found.update(unpacked["table"])
    return found


def made_by(path: Path | str, key: str, name: str | None, closure: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """What made the element named ``name`` of part ``key`` of the ``.xbf`` at ``path``, as the record its build
    wrote says (``record``): the element's name, the feature that made it (its last step's), that feature's
    operation, its function and the function's ``file`` (as found here, relative to the document's folder), the
    ``line`` the function's call is at in that file now (``_located``; None where the file or the function is not
    there), whether the file has ``changed`` since the build (its bytes against the closure's record of them; None
    where it is not there or the closure names none), and, where the name folds part of its derivation, the
    derivation spelled out. None for an element with no name, or a document with no record of the part (an earlier
    release's, another program's) or none of that feature. ``closure`` is the document's (``previous.of``), read
    from the file where not given."""
    if not name:
        return None
    path = Path(path)
    try:
        held = _read(path)
    except OSError:
        return None
    feature = _last_feature(name)
    for data in held.get(key, ()):
        found = _unpacked(data)
        if found is None or feature not in found["features"]:
            continue
        operation, function, file = (list(found["features"][feature]) + [None, None, None])[:3]
        answer: dict[str, Any] = {"name": name, "feature": feature, "operation": operation, "function": function,
                                  "file": None, "line": None, "changed": None}
        spelled = _spelled(name, found.get("table") or {})
        if spelled != name:
            answer["derivation"] = spelled
        _located(answer, path.parent, file, function, feature, closure if closure is not None else _closure(path))
        return answer
    return None


def _closure(path: Path) -> dict[str, Any] | None:
    from cad._engine import previous

    try:
        return previous.of(path)
    except (OSError, ValueError):
        return None


def _located(answer: dict[str, Any], folder: Path, file: Any, function: Any, feature: str,
             closure: dict[str, Any] | None) -> None:
    """``answer``'s ``file``, ``line`` and ``changed``: the file the record names, relative to the document's
    folder; the line the function's call is at in it now; and whether its bytes are those the build read."""
    from cad._engine import previous, sources

    where = previous.recorded_path(file, folder)
    if where is None:
        return
    answer["file"] = where
    try:
        digest = sources.digest(Path(where)) if os.path.isfile(where) else None
    except OSError:
        digest = None
    if digest is None:
        return
    recorded = None
    for row in (closure or {}).get("modules") or []:
        if isinstance(row, list) and len(row) >= 3 and row[0] == file:
            recorded = row[2]
    source = (closure or {}).get("source") or {}
    if recorded is None and source.get("path") == file:
        recorded = source.get("sha256")
    if recorded is not None:
        answer["changed"] = digest != recorded
    if isinstance(function, str):
        answer["line"] = _line(Path(where), digest, function, feature)


def _defined(path: Path, digest: str) -> dict[str, int]:
    """Per function name of the file at ``path`` (of SHA-256 ``digest``), the line of its first ``def``; parsed once
    per digest."""
    with _LOCK:
        found = _DEFINED.get(digest)
    if found is None:
        found = {}
        for node in ast.walk(ast.parse(path.read_bytes(), filename=str(path))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                found[node.name] = min(found.get(node.name, node.lineno), node.lineno)
        with _LOCK:
            _DEFINED[digest] = found
            while len(_DEFINED) > _READ_HELD:
                _DEFINED.popitem(last=False)
    return found


def _line(path: Path, digest: str, function: str, feature: str) -> int | None:
    """The line in ``path`` (of SHA-256 ``digest``) now of the call that made ``feature`` in ``function``: the assignment there whose
    target names the feature (``sources``' sites: a feature is ``<function>.<target>``, or a call made on the way to
    it, ``<target>_<operation><n>``, or a later run of it, ``<target>2``), else the function's own (its ``def``);
    None where the file holds no such function."""
    from cad._engine import sources

    try:
        sites = sources._facts(path, digest)[2]
        defined = _defined(path, digest).get(function)
    except (OSError, SyntaxError, ValueError):
        return None
    if function == "<module>":
        defined = 1
    if defined is None:
        return None
    prefix = f"{function}."
    local = feature[len(prefix):] if feature.startswith(prefix) else None
    if local is None:
        return defined
    best: tuple[int, int] | None = None
    for start, _end, names, _elements, scope in sites:
        if scope != function:
            continue
        for target in names:
            if local == target or re.fullmatch(re.escape(target) + r"(_?[0-9]+|_[A-Za-z_.]*[0-9]+)", local):
                if best is None or len(target) > best[0]:
                    best = (len(target), start[0])
    return best[1] if best is not None else defined
