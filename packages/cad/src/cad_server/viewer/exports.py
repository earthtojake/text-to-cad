"""Session-owned, in-memory export jobs and explicitly requested temporary downloads.

No native save dialog: the destination is chosen on the browser's computer. Kernel
work goes through the engine worker. Disconnecting a request never cancels a job. Nothing is
inspected before a job: the page offers the formats a file's kind writes, and a job the engine
cannot write fails, saying why.

An artifact is deleted as soon as the browser has fetched it whole (the server saw its GET
end), and one nobody fetches within ``ARTIFACT_SECONDS`` (ten minutes) is deleted then; either
way its job is ``expired`` (``fetched`` says which), and the page offers to export it again. A
job's record lives as long as the engine that ran it -- the page session -- bounded by the
history, never by a day.

A KiCad board's exports (``BOARD``) are KiCad's: the job runs ``cad.kicad_pcb.export`` in the environment
of ``cad[kicad]`` (kicode's kicad-cli, ``cad_server._internal.integration_env``, made on first need), on the
job's own thread, never a request's, from the board's bytes the page shows (the catalog's hash of them,
checked before and, by ``mtime_ns-size``, after), as the file saved them: its zones' fills are the file's, never
refilled. One file is downloaded as it is; a folder of files (the Gerbers, the drill files, the PDF's two pages) as
one ``.zip``. A download of a kind that reads nothing but the board, its project file and KiCad (``KEPT``) is kept by
those (``export_key``) and answered again for the same key without KiCad. A KiCad schematic's (``SCHEMATIC``) are KiCad's the same
way (``cad.kicad_sch.export``: the PDF, the SVGs a sheet each, the netlist, the BOM), from the hierarchy the
sheet on screen belongs to, never kept: a schematic is many files.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import tempfile
import threading
import time
from pathlib import Path

FORMATS = {"step": ".step", "glb": ".glb", "stl": ".stl", "threemf": ".3mf", "dxf": ".dxf", "xbf": ".xbf", "original": ".xbf"}
# A KiCad board's (``cad.kicad._export.EXPORTS``), by the end of the download's name after the board's stem.
BOARD = {"gerbers": "-gerbers.zip", "drill": "-drill.zip", "pos": "-pos.csv", "bom": "-bom.csv", "step": ".step",
         "glb": ".glb", "odb": "-odb.zip", "ipc2581": "-ipc2581.xml", "pdf": "-pdf.zip", "dxf": "-outline.dxf"}
BOARD_SUFFIX = ".kicad_pcb"
# A KiCad schematic's (``cad.kicad._schematic.EXPORTS``): the PDF of every sheet, an SVG a sheet (zipped).
SCHEMATIC = {"pdf": ".pdf", "svg": "-svg.zip", "netlist": ".net", "bom": "-bom.csv"}
SCHEMATIC_SUFFIX = ".kicad_sch"
#: The board exports whose downloads are kept (``kept``, ``keep``): those that read nothing but the board, its project
#: file and KiCad -- not ``step`` and ``glb``, whose 3D models are files of their own, nor a BOM, whose schematic's
#: sheets are too.
KEPT = frozenset({"gerbers", "drill", "pos", "odb", "ipc2581", "pdf", "dxf"})


def is_board(spec) -> bool:
    return str(spec.get("file") or spec.get("doc") or "").lower().endswith(BOARD_SUFFIX)


def is_schematic(spec) -> bool:
    return str(spec.get("file") or spec.get("doc") or "").lower().endswith(SCHEMATIC_SUFFIX)


def kicad_kinds(spec) -> dict | None:
    """The formats KiCad writes of the KiCad file ``spec`` names (``BOARD``, ``SCHEMATIC``), else None."""
    return BOARD if is_board(spec) else SCHEMATIC if is_schematic(spec) else None


def ending(spec, kind) -> str:
    """The end of the download's name: a KiCad file's (``BOARD``, ``SCHEMATIC``) or any other document's (``FORMATS``)."""
    return (kicad_kinds(spec) or FORMATS)[kind]
from cad_server.jobs import Jobs, JobError as ExportError, STATUS_SECONDS, TERMINAL

ARTIFACT_SECONDS = 600
# What to do about an export refused with each status.
_HINTS = {404: "open Export again", 409: "open Export again", 410: "export it again", 413: "send less",
          429: "download the exports waiting first"}
MAX_RETAINED_BYTES = 4 * 1024**3
def specification(payload):
    # The document as its code built it: no part, no pose (the law of options).
    if not isinstance(payload, dict) or set(payload) != {"doc", "revision"}:
        raise ExportError("Export source is {doc, revision}.")
    if not all(isinstance(payload.get(k), str) and payload[k] for k in ("doc", "revision")):
        raise ExportError("Export requires the displayed document and revision.")
    return {"doc": payload["doc"], "revision": payload["revision"]}


def pack(written, folder, target):
    """The files an export wrote into ``folder``: one moved to ``target``, several zipped into it (by their
    paths inside ``folder``)."""
    import zipfile

    if not written:
        raise ExportError("KiCad wrote no file.")
    if len(written) == 1 and not target.name.endswith(".zip"):
        shutil.move(str(written[0]), str(target))
        return
    folder = Path(folder).resolve()  # as the export names what it wrote: /private/var, not /var, on macOS
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(Path(path).resolve() for path in written):
            archive.write(path, path.relative_to(folder).as_posix())


def export_key(board: Path) -> str:
    """The key a board's kept downloads are kept by: what a kind ``KEPT`` reads -- the board's bytes as saved, its
    project file's beside it (``.kicad_pro``: its text variables and net classes), and the KiCad that writes it, the
    environment of ``cad[kicad]`` its exports run in (``integration_env.found``: its folder is keyed by cad's release
    and its extra's pins, kicode's among them; kicode's own version where this process carries it) -- and the code
    that writes KiCad's command lines (``cad.kicad._export``), so a checkout's change to one is a new key."""
    import hashlib
    from importlib import metadata

    from cad.kicad import _export
    from cad_server._internal import integration_env

    digest = hashlib.sha256()
    for file in (board, board.with_suffix(".kicad_pro")):
        digest.update(file.suffix.encode())
        digest.update(file.read_bytes() if file.is_file() else b"\0none")
    state, folder, release = integration_env.found("kicad")
    if state == "carried":
        try:
            folder = f"kicode {metadata.version('kicode')}"
        except metadata.PackageNotFoundError:
            folder = "kicode"
    digest.update(f"\0{folder}\0{release}\0".encode("utf-8", "surrogateescape"))
    digest.update(Path(_export.__file__).read_bytes())
    return digest.hexdigest()


def _kept_folder(board: Path, key: str) -> Path:
    """Where the downloads of the board at ``board`` with ``key`` are kept: under its document in the engine's document
    cache, ``<cache>/documents/<the file's document id>/kicad/<key>/exports``, which forgetting the document removes."""
    from cad.engine.ids import file_id
    from cad.engine.places import cache_dir

    return cache_dir() / "documents" / file_id(board) / "kicad" / key / "exports"


def kept(board: Path, key: str, kind: str, filename: str) -> Path | None:
    """The download an earlier export of the board with ``key`` as ``kind`` made, kept; None for none."""
    if kind not in KEPT:
        return None
    path = _kept_folder(board, key) / kind / filename
    return path if path.is_file() else None


def keep(board: Path, key: str, kind: str, made: Path) -> None:
    """The download ``made`` kept for the board with ``key`` as ``kind``, and every other key's removed: a board's
    document keeps what was made of it as it is now (an earlier release's plots beside them too)."""
    from cad._internal.atomic_replace import replace_atomic

    if kind not in KEPT:
        return
    folder = _kept_folder(board, key)
    target = folder / kind / made.name
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(f".{target.name}.part")
        shutil.copyfile(made, partial)
        replace_atomic(partial, target)
    except OSError:
        return
    for other in folder.parent.parent.iterdir():
        if other != folder.parent and other.is_dir():
            shutil.rmtree(other, ignore_errors=True)


class ExportJobs(Jobs):
    def __init__(self, server, *, run=None, clock=time.time, root=None):
        self.server, self.clock = server, clock
        super().__init__(clock=clock)
        self.root = Path(root) if root else None
        self.run = run or self._worker
        self.started = False

    def _maintenance(self):
        # Crash recovery has no persistent job registry. Reap only this service's private
        # directories after a full day; living owners refresh their directory timestamp.
        for directory in (self.root or Path(tempfile.gettempdir())).glob("cad-download-*"):
            try:
                if directory.is_dir() and not directory.is_symlink() and time.time() - directory.stat().st_mtime > STATUS_SECONDS:
                    shutil.rmtree(directory)
            except OSError:
                pass
        while True:
            with self.changed:
                self.changed.wait(timeout=30)
                self._prune()
                for job in self.jobs.values():
                    if job["directory"]:
                        try:
                            os.utime(job["directory"], None)
                        except OSError:
                            pass
                active = any(j["state"] not in TERMINAL for j in self.jobs.values())
            if active:
                self.server.touch()
            else:
                # Only run a janitor while this session owns anything.
                with self.changed:
                    if not self.jobs:
                        self.started = False
                        return

    def keeps_alive(self):
        with self.changed:
            self._prune()
            return any(job["state"] not in TERMINAL or job["state"] == "ready" for job in self.jobs.values())

    def _start(self):
        if not self.started:
            self.started = True
            threading.Thread(target=self._maintenance, daemon=True, name="cad-export-cleanup").start()

    def _prune(self):
        now = self.clock()
        for ident, job in list(self.jobs.items()):
            if job["state"] == "ready" and (job.get("fetched") or now >= job["expiresAt"]) and not job["readers"]:
                self._remove(job)
                self._change(job, state="expired", stage="Export downloaded" if job.get("fetched") else "Export expired")

    def _source(self, spec):
        if "file" in spec:
            # A document as ``POST /api/documents/<id>/exports`` names it (``create``'s ``file``): its own file, a
            # model's .xbf among them, exported from the file as it is now, which must be the version the request
            # was checked against; the export's worker refuses bytes that change after this check (``expected``).
            from .document_files import file_stamp

            path = Path(spec["file"])
            if file_stamp(str(path)) != spec["version"]:
                raise ExportError("The source changed. Open Export again to use the displayed revision.", 409)
            return {"path": str(path)}, {"version": spec["version"]}, path.stem
        if self.server is None:
            raise ExportError("This host does not serve exportable documents.")
        from cad.engine.export import MESHES

        if Path(spec["doc"]).suffix.lower() in MESHES or kicad_kinds(spec) is not None:
            return self._mesh_source(spec)
        # A file's (an .xbf's, a STEP's) is exported from the file as it is now, which the page shows (it reads the
        # bytes itself): its version now must be the one shown, and the export's worker reads it, refusing bytes
        # that change after this check (``expected``). Nothing the engine read of it before, nor a read of it still
        # running in the background, stands in for the file.
        ident = spec["doc"]
        try:
            version = self.server.version_of(ident)
        except (KeyError, ValueError, OSError):
            version = None
        path = None if ident in self.server.model_loaders else self.server.file_of(ident)
        if path is not None:
            if version != spec["revision"]:
                raise ExportError("The source changed. Open Export again to use the displayed revision.", 409)
            return {"path": path}, {"version": version}, Path(path).stem
        # A model's, asked of its worker; a document held in memory alone, as held.
        try:
            doc = self.server.document(ident)
        except (KeyError, ValueError, OSError):
            doc = None
        if doc is None or doc.version != spec["revision"]:
            raise ExportError("The source changed. Open Export again to use the displayed revision.", 409)
        path, digest = str(doc.path), doc.structure.get("exportRevision")
        label = str(doc.structure.get("name") or "")
        from cad.engine.ids import is_id

        if is_id(path):
            # A document known by its id alone (a model's) is exported from what the engine holds,
            # never built again (``Daemon.document``).
            if not digest:
                raise ExportError("Reopen this model before exporting.", 409)
            source, expected = {"id": path}, {"digest": digest, "id": path, "modelRevision": spec["revision"]}
            return source, expected, label or "export"
        return {"path": path}, {"version": spec["revision"]}, Path(path).stem

    @staticmethod
    def _mesh_source(spec):
        """A mesh file or a KiCad board the page shows (``doc`` its absolute path, ``revision`` the catalog's
        hash of the bytes on screen), exported from the file as it is now: refused
        when its bytes are not the ones shown, and by the worker when it changes after this check
        (``{"version": "<mtime_ns>-<size>"}``, ``export/viewer.check``)."""
        from cad_server.viewer.scanner import _file_stats, _sha256_file, is_served_cad_asset

        path = Path(spec["doc"])
        stat = _file_stats(str(path)) if path.is_absolute() and is_served_cad_asset(str(path)) else None
        if stat is None or _sha256_file(str(path), stat) != spec["revision"]:
            raise ExportError("The source changed. Open Export again to use the displayed revision.", 409)
        return {"path": str(path)}, {"version": f"{stat.st_mtime_ns}-{stat.st_size}"}, path.stem

    def _worker(self, spec, target, progress):
        if kicad_kinds(spec) is not None:
            return self._kicad(spec, target, progress)
        from cad.engine.client import request

        source, expected, _name = self._source(spec)
        answer = request({"op": "export", "source": source, "expected": expected, "destinations": [str(target)],
                          "original": spec.get("format") == "original"}, on_progress=progress)
        if not answer or "failed" in answer:
            raise ExportError((answer or {}).get("failed", "The export worker disconnected."))
        return answer["done"]

    def _kicad(self, spec, target, progress):
        """KiCad's ``spec["format"]`` of the board or the schematic, run where kicode is (``integration_env``),
        into a folder of its own beside ``target``; then the one file it wrote moved to ``target``, or every
        file it wrote zipped into it. A file whose bytes changed while KiCad read it is refused."""
        from cad_server._internal import integration_env

        source, expected, _name = self._source(spec)
        board = Path(source["path"])
        schematic = is_schematic(spec)
        # An export of the same key made before is the same file (``KEPT``, ``export_key``): answered without KiCad.
        # A schematic's reads every sheet of its hierarchy: never kept.
        board_key = None if schematic or spec["format"] not in KEPT else export_key(board)
        held = None if board_key is None else kept(board, board_key, spec["format"], target.name)
        if held is not None:
            shutil.copyfile(held, target)
            return {"written": [str(target)], "warnings": [], "kept": True}
        progress({"kind": "export", "stage": "Preparing KiCad"})
        python = integration_env.environment("kicad", lambda line: None, engine=False)
        out = target.parent / "kicad"
        progress({"kind": "export", "stage": "Running KiCad"})
        try:
            found = integration_env.call(python, "kicad_sch" if schematic else "kicad_pcb", "export",
                                         [str(board), spec["format"], str(out)], {})
        except integration_env.Failed as error:
            raise ExportError(str(error)) from None
        stat = board.stat()
        if f"{stat.st_mtime_ns}-{stat.st_size}" != expected["version"]:
            raise ExportError("The source changed. Open Export again to use the displayed revision.", 409)
        written = [Path(path) for path in found.get("written") or ()]
        pack(written, out, target)
        shutil.rmtree(out, ignore_errors=True)
        if board_key is not None and export_key(board) == board_key:
            keep(board, board_key, spec["format"], target)
        return {"written": [str(target)], "warnings": list(found.get("warnings") or ())}

    def create(self, payload, file=None):
        """A job for an export ``payload`` asks: ``{requestId, epoch, source: {doc, revision}, format}``. ``file``: the
        document's own file and its version, ``(path, version)``, where its route checked ``revision`` against the
        document's files (``POST /api/documents/<id>/exports``); else ``source`` is checked as ``/api/v1`` names it."""
        if not isinstance(payload, dict) or set(payload) != {"requestId", "epoch", "source", "format"}:
            raise ExportError("Export requires requestId, epoch, source and format.")
        spec = specification(payload["source"])
        if file is not None:
            spec["file"], spec["version"] = str(file[0]), str(file[1])
        kind, request_id = payload["format"], payload["requestId"]
        kinds = kicad_kinds(spec) or FORMATS
        if not isinstance(kind, str) or kind not in kinds or not isinstance(request_id, str) or not re.fullmatch(r"[\w-]{16,100}", request_id):
            raise ExportError("Invalid export format or request identity.")
        if payload["epoch"] != self.epoch:
            raise ExportError("The export session restarted. Open Export again.", 409)
        normalized = json.dumps(payload, sort_keys=True)
        with self.changed:
            self._prune()
            if request_id in self.requests:
                return self._submit(request_id, normalized)
            if sum(j.get("bytes", 0) for j in self.jobs.values() if j["state"] == "ready") >= MAX_RETAINED_BYTES:
                raise ExportError("Export storage is full. Download the exports waiting first.", 429)
            # An expired, failed or cancelled job holds no file: past the history bound
            # it is forgotten (its request ID stays a tombstone), so the session keeps exporting.
            for ident in [i for i, j in self.jobs.items() if j["state"] in TERMINAL and not j["directory"] and not j["readers"]]:
                if len(self.jobs) < 128:
                    break
                self.jobs.pop(ident)
            self._start()
            spec["format"] = kind
            return self._submit(request_id, normalized, spec=spec, expiresAt=0, readers=0,
                                directory=None, filename="export" + ending(spec, kind))

    def _perform(self, job, progress):
        _source, _expected, name = self._source(job["spec"])
        stem = (re.sub(r"[^\w .-]", "_", name)[:100].strip(" .") or "export")
        filename = stem + ending(job["spec"], job["spec"]["format"])
        directory = Path(tempfile.mkdtemp(prefix="cad-download-", dir=self.root))
        with self.changed:
            job["directory"] = directory
            self._change(job, filename=filename, stage="Preparing export")
            if job["cancel"]:
                return {}
        target = directory / filename
        self.run(job["spec"], target, progress)
        with self.changed:
            if job["cancel"]:
                return {}
            size = target.stat().st_size
            retained = sum(j.get("bytes", 0) for j in self.jobs.values() if j["state"] == "ready")
            if size + retained > MAX_RETAINED_BYTES:
                raise ExportError("Export exceeded the temporary storage limit.")
            return {"state": "ready", "stage": "Ready to save", "bytes": size,
                    "expiresAt": self.clock() + ARTIFACT_SECONDS}

    def _finished(self, job):
        if job["state"] != "ready":
            self._remove(job)

    def close(self):
        """The engine is stopping: no artifact outlives the process that manages it."""
        with self.changed:
            for job in self.jobs.values():
                job["cancel"] = job["cancel"] or job["state"] not in TERMINAL
                self._remove(job)
                if job["state"] == "ready":
                    self._change(job, state="expired", stage="Export expired")
            self.changed.notify_all()

    def _remove(self, job):
        if job["directory"]:
            shutil.rmtree(job["directory"], ignore_errors=True)
            job["directory"] = None

    def public(self, job):
        fields = ("id", "requestId", "filename", "state", "stage", "sequence", "createdAt", "finishedAt", "expiresAt", "bytes",
                  "error", "fetched")
        return {**{k: job[k] for k in fields if k in job}, "epoch": self.epoch}

    def get(self, ident, after=None, wait=0):
        """A job's state; asked ``after`` its sequence, the answer waits for the next change, an
        unfinished job's as a ready one's, whose file going (fetched, or past its window) is what
        turns the page's Download again into Export again."""
        with self.changed:
            self._prune()
            job = self.jobs.get(ident)
            if job is not None and after is not None and job["sequence"] == after and job["state"] == "ready":
                self.changed.wait_for(lambda: job["sequence"] != after, timeout=min(25, max(0, wait)))
                return super().get(ident)
            return super().get(ident, after, wait)

    def fetched(self, ident):
        """The browser has the whole file: it is deleted now, its job expired as ``fetched``."""
        with self.changed:
            job = self.jobs.get(ident)
            if job is not None and job["state"] == "ready":
                job["fetched"] = True
                self._prune()

    @contextlib.contextmanager
    def artifact(self, ident):
        with self.changed:
            self.get(ident)
            job = self.jobs[ident]
            # Fetched whole or past its window, it is gone to a new reader at once, though
            # its file stays until an earlier download still finishing lets go of it (``_prune``).
            going = job["state"] == "ready" and (job.get("fetched") or self.clock() >= job["expiresAt"])
            if job["state"] != "ready" or going:
                raise ExportError("Export is not available for download.",
                                  410 if going or job["state"] == "expired" else 409)
            job["readers"] += 1
            path = job["directory"] / job["filename"]
        try:
            yield path
        finally:
            with self.changed:
                job["readers"] -= 1
                self._prune()

    def answer(self, response, work):
        """``work(self)``'s ``(status, body)`` sent as JSON; an export's refusal as its status and
        its sentence, with what to do (``{"error", "hint"}``)."""
        try:
            status, body = work(self)
            response.send_json(status, body)
        except (ValueError, OSError) as error:
            status = getattr(error, "status", 400)
            response.send_json(status, {"error": str(error), "hint": _HINTS.get(status, "open Export again")})

    def handle(self, request, response, tail):
        """``GET /api/v1/exports[/<job>[/file]]`` (``tail``: what follows ``exports``): the session's
        epoch, a job's state, a finished job's file. A job is made by its document's route
        (``POST /api/v1/documents/<id>/exports``: ``create``)."""
        if not tail:
            # The session's epoch, which a new request names (``create``): a request a page
            # kept across a reload is refused once this server has gone, never run again.
            return self.answer(response, lambda jobs: (200, {"epoch": jobs.epoch}))
        if len(tail) == 1:
            after = request.query.get("after")
            return self.answer(response, lambda jobs: (200, jobs.get(tail[0], int(after) if after is not None else None,
                                                                     float(request.query.get("wait") or 0))))
        try:
            with self.artifact(tail[0]) as path:
                from urllib.parse import quote
                # A plain browser download: every browser names it, the ASCII form for any
                # that ignores RFC 5987 (the page's link names it too, with `download`).
                plain = re.sub(r"[^ -~]", "_", path.name).replace('"', "_").replace("\\", "_")
                response.stream_file(path, path.stat(), "application/octet-stream", [
                    ("content-disposition", f'attachment; filename="{plain}"; filename*=UTF-8\'\'{quote(path.name)}'),
                    ("x-content-type-options", "nosniff")])
        except (ValueError, OSError) as error:
            status = getattr(error, "status", 400)
            return response.send_json(status, {"error": str(error), "hint": _HINTS.get(status, "open Export again")})
        # The whole file reached the browser -- no range, and the page did not hang up
        # part way -- so it is deleted at once; a broken transfer keeps it for a retry.
        whole = not (request.header("range") if hasattr(request, "header") else "")
        if whole and getattr(response, "gone", False) is not True and request.method == "GET":
            self.fetched(tail[0])
        return None
