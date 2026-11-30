"""A document's view bundle: what its page reads, written down ahead of time (the engine's **View bundle**).

A page shows a document by asking this application for each thing it draws (``kinds.py``). A view bundle
is those answers as files in one folder, so that a page can show the document with no engine: what ``cad
share`` uploads as a share's view, kept in the shared file's folder of the cache (``sharing``), and nothing
else writes. ``write`` opens the document as a page does, asks this application, in process, for every
read of its kind, and puts each answer's bytes at the path the layout gives its route. Nothing here makes
an answer: the engine and this application make each as they make it for a page, so a bundled answer is the
HTTP answer, byte for byte, but where the layout says otherwise: a robot's structure names its meshes where the
bundle holds them, and no path of the computer it was made on. What is the same for every document of a
release is no file of a bundle.

A kernel document -- a model's, an ``.xbf``'s, a STEP's -- has no bundle: its page reads its ``.xbf``'s bytes
and derives everything it shows from them, so a share's view of one is that ``.xbf`` (``kernel_view``: the
document named; a share holds its file). A KiCad board's bundle is its
plot alone: a share shows a board in 2D, and its 3D is a GLB of its own (an export), shared as a file of its own.
A schematic's page reads a sheet at a time, the first with the hierarchy's index: each sheet's page is held
without it, and the index once.

Every answer is gathered into a folder made beside the bundle's (``atomic_replace.staging``) before the
bundle's own is touched, so a writing that fails -- the engine's refusal, a document that keeps changing --
leaves what was there as it was. A new bundle is then that folder, renamed. One written over an earlier
bundle keeps what it can: a file named by its content (a robot's mesh) is the same bytes in every bundle that
holds it, so only the files whose bytes changed are moved in, the manifest last, and the files the document
no longer names are removed. A folder whose manifest names a file holds it.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import quote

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
# The longest wait between two asks of an answer still being made (a drawing, a file's read), in seconds.
RETRY_SECONDS = 1.0
# The kinds a page reads from their file's bytes (an .xbf's, a STEP's), of which no bundle is made (``kernel_view``).
KERNEL = frozenset(entry.wire for entry in DOCUMENT_TYPES.values() if entry.view == "document")
# And those it plots itself from their project's files (a KiCad board, a schematic), of which none is made either.
KICAD = frozenset(entry.wire for entry in DOCUMENT_TYPES.values() if entry.view == "plot")
_JSON = "application/json"
_CHUNK = 1 << 20
# A path of a bundle, as a manifest of ours names one: segments of ``_segment``'s letters, joined by ``/``.
_PATH = re.compile(r"[A-Za-z0-9._~-]+(?:/[A-Za-z0-9._~-]+)*")


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file_digest(path: Path) -> tuple[str, int] | None:
    """A file's digest and size, or None for one that is not there."""
    found, size = hashlib.sha256(), 0
    try:
        with open(path, "rb") as handle:
            while chunk := handle.read(_CHUNK):
                found.update(chunk)
                size += len(chunk)
    except OSError:
        return None
    return found.hexdigest(), size


def _segment(name: str) -> str:
    """A name (a part's key, a tessellation) as one segment of a bundle path: its ASCII letters, digits,
    ``.``, ``_`` and ``-`` as they are, every other byte ``~`` and its two hex digits (a schematic's sheet
    ``/Power/`` is ``~2FPower~2F``). So a segment is a file name on every system, reads the
    same in a URL as on a disk -- no ``%`` for a file server to decode -- and names one key alone."""
    found = "".join(char if char.isascii() and (char.isalnum() or char in "._-") else
                    "".join(f"~{byte:02X}" for byte in char.encode("utf-8")) for char in str(name))
    if found in ("", ".", ".."):
        raise ExportRefused(f"{name!r} names no file of a view bundle")
    return found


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
        # The file the bundle is of, as the share names it: its files are judged from it (``sharing.view_meshes``).
        self.shared = shared
        # What an earlier writing by this release, by the facts' same rules, left, by its path in the bundle: a
        # content-named file among them is kept (a part's table is named by its key, and its facts' rules can change).
        made = previous.get("made") if isinstance(previous.get("made"), dict) else {}
        same = (previous.get("format") == FORMAT and made.get("release") == release
                and made.get("facts") == FACTS_VERSION)
        self.kept = {path: entry for path, entry in (previous.get("files") or {}).items()
                     if _named(path) and isinstance(entry, dict)} if same else {}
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

    def holds(self, path: str) -> bool:
        """Whether the folder holds ``path`` already as an earlier writing by this release left it (its
        manifest's digest is the file's): a content-named file, kept and asked of no one, and read, so its time is
        set to now (``places.used``: a part's mesh the cache keeps longest is the one read last)."""
        from cad.engine.places import used

        entry = self.kept.get(path)
        found = _file_digest(self.folder / path) if entry is not None else None
        if entry is None or found != (entry.get("sha256"), entry.get("bytes")):
            return False
        used(self.folder / path)
        self.files[path] = {"bytes": entry["bytes"], "sha256": entry["sha256"], "type": entry.get("type") or ""}
        return True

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

    def take(self, path: str, url: str, *, immutable: bool = False, waiting: str | None = None) -> None:
        """The answer of ``url`` at ``path``; one named by its content (``immutable``) and held already
        is not asked for."""
        if immutable and self.holds(path):
            return
        kind, body = self.get(url, waiting)
        self.put(path, body, kind)

    def _portable(self, path: str, body: bytes) -> None:
        """Fail, by name, a JSON file that names a folder of this computer the document comes from: a
        bundle holds no path of the machine it was made on, and nothing of one that would is written.
        What this application adds of the computer is taken out before this (``_engine_document``,
        ``_robot``), so what is left is the document's own words or a mistake of cad's."""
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


def _drawing(bundle: _Bundle, envelope: dict) -> str:
    """A DXF's: its drawing, flattened to what its page paints."""
    bundle.take("drawing.json", f"{envelope['api']}/drawing", waiting="drawing")
    return str(envelope["version"])


def _robot(bundle: _Bundle, envelope: dict) -> str:
    """A URDF's or an SRDF's: the robot resolved for its page, and every mesh it draws -- a primitive cad
    meshed (``parts/<digest>``) and a link's mesh file (which a page reads by its path on this computer),
    each named in the bundle by its content. The structure is the answer but for where each mesh is: a
    visual's ``url`` is its mesh's path in the bundle, and the ``path`` a link's facts give a mesh file
    (where it is on this computer) is the file's name alone. A mesh file is the share's files' own copy of it
    (``sharing.view_meshes``): one they leave out is left out of the bundle too, its ``url`` a path the bundle
    holds no file at (``meshes/left-out-<n>.<format>``), which a page fails to read as it fails a mesh that is
    missing, and its facts' ``path`` the name its description gives it."""
    api = envelope["api"]
    kind, body = bundle.get(f"{api}/structure")
    structure = json.loads(body)
    placed: dict[str, str] = {}
    meshes: dict | None = None
    left = 0
    for visual in structure.get("visuals") or []:
        mesh = visual.get("mesh") or {}
        url = str(mesh.get("url") or "")
        if url not in placed:
            if url.startswith(f"{api}/parts/"):
                placed[url] = f"parts/{_segment(url.rsplit('/', 1)[1])}.glb"
                bundle.take(placed[url], url, immutable=True)
            elif url.startswith("/api/v1/local/files?"):
                if meshes is None:
                    meshes = _meshes(bundle.shared, envelope)
                held = _mesh(url, meshes, envelope["name"])
                fmt = _segment(str(mesh.get("format") or "bin"))
                if held is None:
                    left += 1
                    placed[url] = f"meshes/left-out-{left}.{fmt}"
                else:
                    sent, data = held
                    placed[url] = f"meshes/{_digest(data)}.{fmt}"
                    bundle.put(placed[url], data, sent)
            else:
                raise RuntimeError(f"{envelope['name']}: the visual {visual.get('id')} names its mesh by {url!r}, "
                                   "which is no read of the engine's: this is a bug in cad")
        mesh["url"] = placed[url]
    for link in structure.get("links") or []:
        for fact in [*(link.get("visuals") or []), *(link.get("collisions") or [])]:
            if isinstance(fact.get("path"), str):
                if meshes is None:
                    meshes = _meshes(bundle.shared, envelope)
                held = os.path.normcase(os.path.realpath(fact["path"])) in meshes
                fact["path"] = os.path.basename(fact["path"] if held else str(fact.get("filename") or "")) or "mesh"
    bundle.put("structure.json", json.dumps(structure, separators=(",", ":")).encode(), kind)
    return str(envelope["version"])


def _held_as(url: str) -> str:
    """The file a link's mesh ``url`` (``/api/v1/local/files?path=<abs>``) reaches, as ``sharing.view_meshes`` names
    one: the ``os.path.normcase`` of its real path."""
    from urllib.parse import parse_qs, urlsplit

    path = (parse_qs(urlsplit(url).query).get("path") or [""])[0]
    return os.path.normcase(os.path.realpath(path)) if path else ""


def _meshes(shared: str, envelope: dict) -> dict:
    """The mesh files the share's files of the robot description at ``shared`` hold (``sharing.view_meshes``), which
    are the ones its view holds; ``ExportRefused`` where its files cannot be shared, in their words."""
    from cad_server import sharing

    try:
        return sharing.view_meshes(shared, envelope["kind"])
    except (sharing.Unsharable, OSError) as error:
        raise ExportRefused(f"no view bundle of {envelope['name']}: its files cannot be shared: {error}") from None


def _mesh(url: str, meshes: dict, name: str) -> tuple[str, bytes] | None:
    """A link's mesh file, which a page reads by its path on this computer (``url``), as a share's view holds it: the
    share's files' copy of the file it reaches (``meshes``, ``sharing.view_meshes``), its bytes the ones they were
    judged by (``File.read``). Its content type and bytes; None for one the share's files leave out (outside the
    project, a link out of it or to a file of another kind), which the view leaves out too; ``ExportRefused`` for one
    changed since it was judged."""
    from cad_server import sharing

    from .content_types import content_type_for_path

    file = meshes.get(_held_as(url))
    if file is None:
        return None
    try:
        data = file.read()
    except sharing.Unsharable as error:
        raise ExportRefused(f"no view bundle of {name}: {error}") from None
    return content_type_for_path(str(file.source)), data


def _board(bundle: _Bundle, envelope: dict) -> str:
    """A KiCad board's: its plot alone, the board as geometry per layer, its pours KiCad's refill where KiCad could
    refill them, made off the request as its page waits for it. A share shows a board in 2D: its 3D, with its parts'
    models, is a GLB of its own (an export), shared as a file of its own."""
    bundle.take("plot.json", f"{envelope['api']}/plot", waiting="plotting")
    return str(envelope["version"])


def _schematic(bundle: _Bundle, envelope: dict) -> str:
    """A KiCad schematic's: each sheet of its hierarchy a page, as its page reads one after the first, without the
    hierarchy's index (``sheets/<path>.json``), and that index once (``schematic.json``: the ``schematic`` of a
    plot read with it, which every sheet's holds alike), which a reader puts back where a page asks for it."""
    api = envelope["api"]
    root = f"{api}/plot?sheet={quote('/', safe='')}"
    kind, first = bundle.get(root)
    index = json.loads(first).get("schematic")
    if not isinstance(index, dict) or not isinstance(index.get("sheets"), list):
        raise RuntimeError(f"{api}/plot answered no index of the hierarchy: this is a bug in cad")
    for sheet in dict.fromkeys(str(row["path"]) for row in index["sheets"]):
        bundle.take(f"sheets/{_segment(sheet)}.json", f"{api}/plot?sheet={quote(sheet, safe='')}&index=0")
    bundle.put("schematic.json", json.dumps(index, separators=(",", ":"), ensure_ascii=False).encode("utf-8"), kind)
    # A sheet rewritten while the pages were read changes the hierarchy's first page or its index.
    if bundle.get(root)[1] != first:
        raise _Changed()
    return str(envelope["version"])


def _plot(bundle: _Bundle, envelope: dict) -> str:
    """A KiCad board's or schematic's: what its page reads of its plot (``_board``, ``_schematic``)."""
    return (_board if envelope["kind"] == "kicad_pcb" else _schematic)(bundle, envelope)


_READS = {"mesh": _mesh_file, "drawing": _drawing, "robot": _robot, "plot": _plot}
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
        raise ExportRefused(f"no view bundle is made of a {found.wire}: its page reads the document's .xbf itself, "
                            "which is a share's view of it")
    if found is not None and found.wire in KICAD:
        raise ExportRefused(f"no view bundle is made of a {found.wire}: its page plots its project's files itself, "
                            "which are a share's view of it")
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
    holds, else the file), or of the KiCad board or schematic there, through ``app``: ``{"document": {"id", "kind",
    "name", "version"}}``, the document opened as its page opens it (nothing is read for it) and named as its envelope
    names it. Its page reads its file, or plots its project's files, which the share holds. ``ExportRefused`` for any
    other kind."""
    opener = _Bundle(app, Path(path), Path(path), {}, "", [])
    envelope = _open(opener, path)
    if envelope["kind"] not in KERNEL | KICAD:
        raise ExportRefused(f"{Path(path).name} is a {envelope['kind']}: its share's view is its bundle (``write``)")
    return {"document": {"id": envelope["id"], "kind": envelope["kind"], "name": envelope["name"],
                         "version": str(envelope["version"])}}
