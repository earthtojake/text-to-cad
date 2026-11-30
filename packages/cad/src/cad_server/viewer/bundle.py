"""A document's view bundle: what its page reads, written down ahead of time (the engine's **View bundle**).

A page shows a document by asking this application for each thing it draws (``kinds.py``). A view bundle
is those answers as files in one folder, so that a page can show the document with no engine: what ``cad
share`` uploads as a share's view, kept in the shared file's folder of the cache (``sharing``), and nothing
else writes. ``write`` opens the document as a page does, asks this application, in process, for every
read of its kind, and puts each answer's bytes at the path the layout gives its route. Nothing here makes
an answer: the engine and this application make each as they make it for a page, so a bundled answer is the
HTTP answer, byte for byte. What is the same for every document of a release is no file of a bundle.

A kernel document -- a model's, an ``.xbf``'s, a STEP's -- has no bundle: its page reads its ``.xbf``'s bytes
and derives everything it shows from them, so a share's view of one is that ``.xbf`` (``kernel_view``: the
document named; a share holds its file). So has a DXF, whose page draws its file itself. Nor has a KiCad board or
schematic: its page plots its project's files itself, which a share's view holds (``sharing.kicad_files``); nor
has a robot: its page resolves it from its files itself, which a share's view holds (``sharing.robot_files``). What
is left is a mesh file's: the file itself, as the share's files hold it.

Every answer is gathered into a folder made beside the bundle's (``atomic_replace.staging``) before the
bundle's own is touched, so a writing that fails -- the engine's refusal, a document that keeps changing --
leaves what was there as it was. A new bundle is then that folder, renamed. One written over an earlier
bundle moves in only the files whose bytes changed, the manifest last, and removes the files the document no
longer names. A folder whose manifest names a file holds it.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

from cad.engine.atomic_replace import replace_atomic, same_bytes, staging
from cad.engine.mesh_format import FACTS_VERSION
from cad.engine.export import ExportRefused
from cad.registry import DOCUMENT_TYPES

from . import url_norm
from .response import Captured, Request, Response

__all__ = ["FORMAT", "KERNEL", "MANIFEST", "kernel_view", "write"]

#: The layout's name, which a manifest says first: a reader of another number reads none of it.
FORMAT = "view-bundle/1"
MANIFEST = "manifest.json"
# How often a bundle is begun again when its document changes under it (a model built again, a file
# rewritten) before the writing fails saying so.
TRIES = 3
# The longest wait between two asks of an answer still being made (a file's read), in seconds.
RETRY_SECONDS = 1.0
# The kinds a page reads from their file's bytes (an .xbf's, a STEP's, a DXF's), of which no bundle is made
# (``kernel_view``).
KERNEL = frozenset(entry.wire for entry in DOCUMENT_TYPES.values() if entry.view in ("document", "drawing"))
# And those it plots itself from their project's files (a KiCad board, a schematic), or resolves itself from a robot's
# (a URDF, an SRDF), of which none is made either.
KICAD = frozenset(entry.wire for entry in DOCUMENT_TYPES.values() if entry.view == "plot")
ROBOT = frozenset(entry.wire for entry in DOCUMENT_TYPES.values() if entry.view == "robot")
_JSON = "application/json"
_CHUNK = 1 << 20
# A path of a bundle, as a manifest of ours names one: segments of plain letters, joined by ``/``.
_PATH = re.compile(r"[A-Za-z0-9._~-]+(?:/[A-Za-z0-9._~-]+)*")


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _previous(folder: Path) -> dict:
    """The manifest of the bundle ``folder`` holds, ``{}`` for a folder that is empty or not there yet.
    Anything else is refused by name before a file is written: a bundle is written over a bundle alone,
    since writing one removes the files its document no longer names."""
    if folder.is_file():
        raise ExportRefused(f"{folder.name} is a file: a view bundle is a folder")
    try:
        text = (folder / MANIFEST).read_text(encoding="utf-8")
    except FileNotFoundError:
        if folder.is_dir() and any(folder.iterdir()):
            raise ExportRefused(f"{folder.name} holds other files and no {MANIFEST}: a view bundle is written "
                                "into a new folder, or over an earlier bundle") from None
        return {}
    except OSError as error:
        raise ExportRefused(f"{folder.name}/{MANIFEST} could not be read ({error})") from None
    try:
        found = json.loads(text)
    except ValueError:
        found = None
    if not isinstance(found, dict) or not isinstance(found.get("files"), dict) or \
            not str(found.get("format") or "").startswith("view-bundle/"):
        raise ExportRefused(f"{folder.name}/{MANIFEST} is no view bundle's manifest: a bundle is written into a "
                            "new folder, or over an earlier bundle")
    return found


class _Changed(Exception):
    """The document changed while its bundle was read: begun again (``write``)."""


def _named(path: object) -> bool:
    """Whether ``path`` is a path inside a bundle as this module writes one (``_PATH``, no ``.`` or ``..``):
    the only kind a manifest read from disk is believed about, kept or removed by."""
    return isinstance(path, str) and _PATH.fullmatch(path) is not None and not {".", ".."} & set(path.split("/"))


class _Bundle:
    """One writing of a bundle: this application asked, each answer put at its path in the staging folder
    (``stage``), and what the bundle then holds (``files``: each file's ``bytes``, ``sha256`` and content
    ``type``), moved into its folder at the end (``land``)."""

    def __init__(self, app, folder: Path, stage: Path, previous: dict, release: str, roots: list[str],
                 shared: str = "") -> None:
        self.app, self.folder, self.stage, self.release = app, folder, stage, release
        # The file the bundle is of, as the share names it: its files are judged from it (``sharing.file_sources``).
        self.shared = shared
        # This bundle's files, by their paths in it; ``staged``, the paths this writing put.
        self.files: dict[str, dict] = {}
        self.staged: list[str] = []
        # The folders of this computer the document comes from: no JSON a bundle holds names one.
        self.roots = [root for root in roots if root and len(Path(root).parts) > 1]

    def manifest(self, document: dict) -> bytes:
        """The manifest of ``document``'s bundle as this writing holds it: every file by its path, sorted."""
        files = {path: self.files[path] for path in sorted(self.files)}
        manifest = {"format": FORMAT, "document": document,
                    "made": {"tool": "cad", "release": self.release, "facts": FACTS_VERSION}, "files": files}
        return (json.dumps(manifest, ensure_ascii=False, indent=1) + "\n").encode("utf-8")

    # --- asking this application ------------------------------------------------------------

    def ask(self, method: str, url: str, body: bytes = b"") -> tuple[int, str, bytes]:
        """One request answered in process, as a page's is over HTTP: its status, content type and body."""
        headers = {"x-cad-viewer": "1"}  # what a request that changes something carries
        if body:
            headers["content-length"] = str(len(body))
        request = Request(raw_method=method, path=url_norm.request_pathname(url), query=url_norm.request_query(url),
                          headers=headers, read_body=lambda: body)
        handler = Captured()
        response = Response(handler)
        try:
            self.app.handle(request, response)
        except Exception as error:  # noqa: BLE001 - the route's own crash is this writing's failure, in its words
            raise RuntimeError(f"{url}: {type(error).__name__}: {error}") from error
        if not response.written or handler.close_connection:
            raise RuntimeError(f"{url} was not answered whole")
        return handler.status, handler.headers.get("content-type", ""), handler.wfile.getvalue()

    def get(self, url: str, waiting: str | None = None) -> tuple[str, bytes]:
        """A read's 200: its content type and body. One still being made (202, its ``state`` ``waiting``)
        is asked again as a page asks, after the wait it names. Anything else fails in the answer's words."""
        while True:
            status, kind, body = self.ask("GET", url)
            if status == 200:
                return kind, body
            if status == 202 and waiting:
                try:
                    told = json.loads(body)
                except ValueError:
                    told = {}
                if told.get("state") == waiting:
                    time.sleep(min(max(float(told.get("retryMs") or 0) / 1000.0, 0.0), RETRY_SECONDS))
                    continue
            raise RuntimeError(f"{url.split('?', 1)[0]} answered {status}{_said(body)}")

    # --- putting files ----------------------------------------------------------------------

    def _staged(self, path: str) -> Path:
        target = self.stage / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if path not in self.staged:
            self.staged.append(path)
        return target

    def put(self, path: str, body: bytes, kind: str) -> None:
        """``body`` as the bundle's ``path``."""
        if kind.startswith(_JSON):
            self._portable(path, body)
        self._staged(path).write_bytes(body)
        self.files[path] = {"bytes": len(body), "sha256": _digest(body), "type": kind}

    def _portable(self, path: str, body: bytes) -> None:
        """Fail, by name, a JSON file that names a folder of this computer the document comes from: a
        bundle holds no path of the machine it was made on, and nothing of one that would is written.
        What this application adds of the computer is taken out before this, so what is left is the document's
        own words or a mistake of cad's."""
        for root in self.roots:
            # As a path is written: the folder, then a separator or the end of its string.
            for spelled in {root + end for end in ("/", "\\", '"')} | {json.dumps(root)[1:-1] + "\\"}:
                if spelled.encode("utf-8") in body:
                    raise RuntimeError(
                        f"the view bundle's {path} would name a folder of this computer ({root}), which a bundle "
                        "never holds: nothing was written. Where the document's own text names it (a label, a "
                        "note), change that; otherwise this is a bug in cad")

    # --- the manifest -----------------------------------------------------------------------

    def land(self, document: dict, previous: dict) -> dict:
        """The bundle put in its folder, and what was done: ``{"document", "files", "bytes", "written",
        "removed"}`` (``files`` and ``bytes`` count the manifest too). A new bundle is the staging folder
        renamed, whole. Over an earlier one, each file whose bytes differ is moved in, the manifest last,
        then the files the earlier manifest named and this one does not are removed."""
        files = self.files
        body = self.manifest(document)
        self._portable(MANIFEST, body)
        (self.stage / MANIFEST).write_bytes(body)
        done = {"document": document, "files": len(files) + 1,  # and the manifest
                "bytes": len(body) + sum(entry["bytes"] for entry in files.values())}
        if not previous:
            try:
                self.folder.rmdir()  # an empty folder there, which a rename is refused by on Windows
            except OSError:
                pass
            replace_atomic(self.stage, self.folder)
            return {**done, "written": [*self.staged, MANIFEST], "removed": []}
        written = []
        for path in [*self.staged, MANIFEST]:
            target = self.folder / path
            if same_bytes(target, self.stage / path):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            replace_atomic(self.stage / path, target)
            written.append(path)
        removed = []
        for path in sorted(previous.get("files") or {}):
            # Only a path inside the folder, as a manifest of ours names one: never one a stranger wrote in.
            if path in files or not _named(path):
                continue
            try:
                (self.folder / path).unlink()
            except OSError:
                continue
            removed.append(path)
            for parent in (self.folder / path).parents:
                if parent == self.folder:
                    break
                try:
                    parent.rmdir()
                except OSError:
                    break
        return {**done, "written": written, "removed": removed}


def _said(body: bytes) -> str:
    """An answer's own words for its refusal, in brackets, or nothing."""
    try:
        told = json.loads(body)
    except ValueError:
        return ""
    return f" ({told['error']})" if isinstance(told, dict) and told.get("error") else ""


# --- each kind's reads --------------------------------------------------------------------------
#
# One function per way a type is viewed (``cad.registry``'s ``view``): the page's reads of a document of
# it, each put at its route's path. ``envelope`` is the document as its page reads it first
# (``GET /api/v1/documents/<id>``); each answers the manifest's ``version``.


def _mesh_file(bundle: _Bundle, envelope: dict) -> str:
    """An STL's, a GLB's or a 3MF's: the file itself, which its page parses, as the share's files hold it: the bytes
    it was judged by (``sharing.file_sources``, ``File.copy_to``), never what a link put at its place since."""
    from cad_server import sharing

    kind = "threemf" if envelope["kind"] == "3mf" else envelope["kind"]
    entry = DOCUMENT_TYPES[kind]
    try:
        sources = sharing.file_sources(bundle.shared or envelope["source"]["path"], kind)
        (shown,) = [file for file in sources.files if file.path == sources.shared]
        path = f"source{entry.suffix}"
        target = bundle._staged(path)
        shown.copy_to(target)
    except (sharing.Unsharable, OSError) as error:
        raise ExportRefused(f"no view bundle of {envelope['name']}: {error}") from None
    bundle.files[path] = {"bytes": shown.size, "sha256": shown.sha256, "type": entry.mime}
    return str(envelope["version"])


_READS = {"mesh": _mesh_file}
_VIEWS = {entry.wire: entry.view for entry in DOCUMENT_TYPES.values()}


def _open(bundle: _Bundle, path: str) -> dict:
    """The document a page opens (``POST /api/v1/documents``: the file by its path), asked again while the engine
    reads it: its envelope."""
    opening = json.dumps({"path": path}).encode()
    while True:
        status, _kind, body = bundle.ask("POST", "/api/v1/documents", opening)
        if status != 202:
            break
        time.sleep(min(max(float(json.loads(body).get("retryMs") or 0) / 1000.0, 0.0), RETRY_SECONDS))
    if status != 201:
        raise ExportRefused(f"no view bundle of {Path(path).name}: {json.loads(body).get('error') or status}")
    return json.loads(bundle.get(f"/api/v1/documents/{json.loads(body)['id']}")[1])


def write(app, path: str, folder, *, release: str) -> dict:
    """Write the view bundle of the CAD file at ``path`` (absolute; a model's ``.xbf`` is the model a live
    worker holds, else the file) into ``folder`` through ``app`` (the engine's page's application), by this
    ``release`` of cad: ``cad share``'s step. Returns what was done: ``{"path", "document", "files", "bytes",
    "written", "removed"}`` (``written``: the paths whose bytes this writing put, the manifest among them;
    ``removed``: the ones an earlier bundle there held and this document does not name).

    ``ExportRefused`` for a folder that holds something other than a bundle, a file the engine does not
    read, a kernel document (``KERNEL``: its page reads its ``.xbf``, ``kernel_view``) and a type no bundle is
    made of yet. A document that keeps changing while it is read fails, saying so. Whatever fails, the folder is
    left as it was: its files are moved in only once every answer is in hand."""
    from cad.registry import type_of

    found = type_of(Path(path))
    if found is not None and found.wire in KERNEL:
        raise ExportRefused(f"no view bundle is made of a {found.wire}: its page reads the document's file itself, "
                            "which is a share's view of it")
    if found is not None and found.wire in KICAD:
        raise ExportRefused(f"no view bundle is made of a {found.wire}: its page plots its project's files itself, "
                            "which are a share's view of it")
    if found is not None and found.wire in ROBOT:
        raise ExportRefused(f"no view bundle is made of a {found.wire}: its page resolves the robot from its files "
                            "itself, which are a share's view of it")
    folder = Path(folder)
    previous = _previous(folder)
    roots = [os.path.dirname(path)]
    opener = _Bundle(app, folder, folder, {}, release, roots)
    envelope = _open(opener, path)
    view = _VIEWS.get(envelope["kind"])
    if view not in _READS:
        raise ExportRefused(f"no view bundle is made of a {envelope['kind']} yet: one is made of "
                            f"{', '.join(kind for kind, viewed in _VIEWS.items() if viewed in _READS)}")
    located = (envelope.get("source") or {}).get("path")
    if isinstance(located, str) and located:
        roots.append(os.path.dirname(located))  # a model's script's folder, a file's own
    folder.parent.mkdir(parents=True, exist_ok=True)
    for _attempt in range(TRIES):
        with staging(folder) as stage:
            stage.mkdir()
            bundle = _Bundle(app, folder, stage, previous, release, roots, str(path))
            try:
                version = _READS[view](bundle, envelope)
            except _Changed:
                envelope = _open(opener, path)
                continue
            again = _open(opener, path)
            if again["version"] != envelope["version"]:
                envelope = again
                continue
            # The picture the page kept of it, where it kept one.
            status, kind, body = bundle.ask("GET", f"/api/v1/documents/{envelope['id']}/thumbnail")
            if status == 200:
                bundle.put("thumbnail.png", body, kind)
            document = {"id": envelope["id"], "kind": envelope["kind"], "name": envelope["name"], "version": version}
            return {"path": str(folder), **bundle.land(document, previous)}
    raise RuntimeError(f"{envelope['name']} changed each of the {TRIES} times its view bundle was read: "
                       "share it again once it is built")


def kernel_view(app, path: str) -> dict:
    """What a share shows of the kernel document at ``path`` (absolute; a model's ``.xbf`` is the model a live worker
    holds, else the file), of the KiCad board or schematic there, or of the robot, through ``app``: ``{"document":
    {"id", "kind", "name", "version"}}``, the document opened as its page opens it (nothing is read for it) and named
    as its envelope names it. Its page reads its file, plots its project's files or resolves the robot's, which the
    share holds. ``ExportRefused`` for any other kind."""
    opener = _Bundle(app, Path(path), Path(path), {}, "", [])
    envelope = _open(opener, path)
    if envelope["kind"] not in KERNEL | KICAD | ROBOT:
        raise ExportRefused(f"{Path(path).name} is a {envelope['kind']}: its share's view is its bundle (``write``)")
    return {"document": {"id": envelope["id"], "kind": envelope["kind"], "name": envelope["name"],
                         "version": str(envelope["version"])}}
