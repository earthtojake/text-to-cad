"""The page's view core, served beside the page at ``/cad-occt/``: by the viewer (``http_app``) and, through its
tunnel, by the CAD app (``cad_server.mcp.tunnel``). The view core is the WebAssembly module that the cad-occt
distribution carries (``cad_occt.modules()``), which the page reads every model with, an ``.xbf`` or a STEP, and the
texts that go with it. It is the install's one copy of the module: cad's runtime carries none.

What the page asks for (``@cad/core``'s ``createViewCoreAt``), each at ``/cad-occt/<name>``:

- ``manifest.json``, never kept (``no-store``): ``{"module": {"wasm": "cad-occt.<16 hex>.wasm", "sha256": ...,
  "bytes": ...}, "notice": "NOTICE.txt", "licences": [...]}``, made from cad-occt's manifest of its modules;
- the module, by the name the manifest gives it, which holds the first 16 hex digits of its SHA-256: a name that
  never names other bytes, so the viewer sends it as immutable (``IMMUTABLE``) and a browser keeps it, and the code it
  compiled from it, for good, while a new module is a new name;
- the notice that the module uses Open CASCADE Technology and OCCT's licence texts (the LGPL 2.1 and the Open CASCADE
  exception), which go wherever the module goes.

Each is sent as the file cad-occt keeps (``Response.stream_file``: the part a range asks for, as the tunnel asks),
never compressed here. What the files are is found once and kept while the module and the manifest are the same
files, so a checkout's module built again is served at once under its new name.

Where cad-occt holds no module to serve -- a checkout whose module is not built, an install that lost it -- every
request here is refused, 404, in one line that says what to do: cad-occt's own line in a checkout, naming what builds
the module; the reinstall in an install. The page then says it cannot read models, as for any module it cannot fetch.
"""

from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import NamedTuple

__all__ = ["IMMUTABLE", "ROUTE", "Served", "Unavailable", "answer", "served"]

ROUTE = "/cad-occt/"
MANIFEST = "manifest.json"
# The page's module, by the name cad-occt's manifest lists it under.
MODULE = "cad-occt.wasm"
NOTICE = "NOTICE.txt"
LICENCES = ("LICENSE_LGPL_21.txt", "OCCT_LGPL_EXCEPTION.txt")
IMMUTABLE = "public, max-age=31536000, immutable"
_TYPES = {".wasm": "application/wasm", ".txt": "text/plain; charset=utf-8"}
_SHA256 = re.compile(r"[0-9a-f]{64}")


class Unavailable(Exception):
    """No module to serve, said in one line."""


class Served(NamedTuple):
    """What ``/cad-occt/`` serves: the page's manifest, the module's name in it, and every other file by its name."""

    manifest: bytes
    module: str
    files: dict[str, Path]


_lock = threading.Lock()
# The last found: the module's and the manifest's paths, their files' stamps, and what was found from them.
_held: tuple[tuple[Path, Path], tuple, Served] | None = None


def _stamps(paths) -> tuple | None:
    stamps = []
    for path in paths:
        try:
            found = os.stat(path)
        except OSError:
            return None
        stamps.append((found.st_ino, found.st_size, found.st_mtime_ns, found.st_ctime_ns))
    return tuple(stamps)


def _lacking(folder: Path, what: str) -> Unavailable:
    from cad_server._internal.launch import reinstall_command

    return Unavailable(f"cad-occt's {folder} holds no {what}, so the page reads no model: install cad again: "
                       f"`{reinstall_command()}`")


def served() -> Served:
    """What the page's view core is now, from ``cad_occt.modules()``; ``Unavailable`` where there is none."""
    global _held
    with _lock:
        held = _held
    if held is not None and _stamps(held[0]) == held[1]:
        return held[2]
    import cad_occt

    try:
        folder = cad_occt.modules()
    except cad_occt.Refused as refused:
        raise Unavailable(str(refused)) from None
    paths = (folder / MANIFEST, folder / MODULE)
    # Stamped before they are read: a change after this is found at the next request.
    stamps = _stamps(paths)
    try:
        listed = json.loads(paths[0].read_bytes())["modules"]
        entry = next(module for module in listed if module.get("wasm") == MODULE)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration):
        raise _lacking(folder, f"{MANIFEST} listing {MODULE}") from None
    sha256, size = entry.get("sha256"), entry.get("bytes")
    if stamps is None or not isinstance(sha256, str) or not _SHA256.fullmatch(sha256) or type(size) is not int \
            or stamps[1][1] != size:
        raise _lacking(folder, f"{MODULE} that its {MANIFEST} lists")
    texts = {name: folder / name for name in (NOTICE, *LICENCES)}
    missing = [name for name, path in texts.items() if not path.is_file()]
    if missing:
        # The module goes with its licence or not at all.
        raise _lacking(folder, " or ".join(missing))
    name = f"cad-occt.{sha256[:16]}.wasm"
    page = {"module": {"wasm": name, "sha256": sha256, "bytes": size}, "notice": NOTICE, "licences": list(LICENCES)}
    found = Served(json.dumps(page, separators=(",", ":")).encode("utf-8"), name, {name: paths[1], **texts})
    with _lock:
        _held = (paths, stamps, found)
    return found


def answer(response, name: str, *, immutable: bool) -> None:
    """``/cad-occt/<name>`` answered on ``response`` (a ``cad_server.viewer.response.Response``); the module sent as
    immutable where ``immutable`` (the viewer's page, whose browser keeps it), else ``no-store`` like the rest."""
    try:
        found = served()
    except Unavailable as refused:
        response.send_plain(404, str(refused))
        return
    if name == MANIFEST:
        response.send_bytes(200, found.manifest, "application/json; charset=utf-8")
        return
    path = found.files.get(name)
    if path is None:
        response.send_plain(404, f"Not found: the view core's files are {', '.join([MANIFEST, *found.files])}")
        return
    try:
        stat_result = os.stat(path)
        response.stream_file(path, stat_result, _TYPES[path.suffix],
                             cache_control=IMMUTABLE if immutable and name == found.module else "no-store")
    except OSError:
        if response.written:
            raise
        response.send_plain(404, f"Not found: {path} is gone")
