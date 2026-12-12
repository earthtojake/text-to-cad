"""The models live workers hold, as the viewer reads them: from the record every worker keeps
(``cad._engine.record``), never from a build of its own. The viewer loads no kernel and builds nothing.

A script's worker writes, in its ``state.json``, each model document its last runs built (``documents``: the
document's id, its ``.xbf`` and the state its build left it in, its name and its generation) and how its last build
ended (``outcome``). A document id a live worker lists is that worker's while that ``.xbf`` is in that state (another
process's rewrite of it makes the document that file; ``cad._engine.documents.holding``): its file is the ``.xbf``
it names, which a page reads as it reads any file (``file_of``), and a page that shows it keeps the worker alive by a
lease in the worker's ``watch/`` folder (``watch``, renewed while the page shows it), and the reader of its file too,
where one is alive (``cad._engine.readers``; a lease starts none: the viewer starts a reader only to make what a
page draws of its document, ``making``), by a lease in that reader's: the reader a run hands each version to, or the
one that made what the page draws, stays while the page shows it. A document no live worker lists is its file alone, found
where a build said its id (``record.ids_lookup``) or where the library knows it.

The viewer reads no build: a page follows its document's file on disk and says only its own loading. Nothing is
written for the viewer: a worker that dies is gone from the record (its lock let go), and what it said with it.

What a page asks of a model beyond its file goes to its worker, found by the document's id, over the worker's
door: the parameters its last run recorded (``parameters``) and a look at other values of them (``Previews``).
What made one element of it is its file's to say (``provenance``), not a worker's. Nothing here knows a script:
where none is live, there is nothing to ask, and the page shows no Parameters tab.
"""

from __future__ import annotations

import os
import re
import secrets
import threading
import time
from collections import OrderedDict
from typing import Any

from cad._engine import documents, record

__all__ = ["LIVE", "LiveModels", "PREVIEW_IDLE", "Previews"]

# How long a preview is held with nothing reading it, in seconds: a page that closed without dropping its own. A
# preview is a file and what its reader made of it, and a page on it reads from it again only at a pick in a part
# it has not measured yet, or a download: it is kept for as long as a person may look at it.
PREVIEW_IDLE = 1800.0
# The previews held per page (the one on screen and the next) and pages held at once, the least recent dropped.
PREVIEWS_PER_PAGE = 2
PAGES_HELD = 8
# A page names itself with a token of its own making: what keeps one page's previews from another's.
_PAGE = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
# A worker that answers nothing within this many seconds is taken as not holding the document now.
ASK_SECONDS = 5.0


class LiveModels:
    """The live workers' documents, read from the record, and the leases a page's watch holds on them."""

    def __init__(self, holder: str | None = None) -> None:
        self.holder = holder or f"viewer-{os.getpid()}"
        self.lock = threading.Lock()
        self.watching: dict[str, int] = {}  # per document id, how many watch it now
        self.leases: dict[str, record.Lease] = {}  # per document id, the lease held on its worker
        self.reader_leases: dict[str, record.Lease] = {}  # per document id, the lease held on its file's reader
        self.stopping = threading.Event()
        self.renewer: threading.Thread | None = None

    # --- what the record says -----------------------------------------------------------------------------------

    @staticmethod
    def holding(ident: str) -> tuple[record.Seen, dict[str, Any]] | None:
        """The live worker that lists document ``ident`` and its row there (``{xbf, version, name, generation}``), or
        None: the engine's own answer (``documents.holding``)."""
        return documents.holding(ident)

    def holds(self, ident: str) -> bool:
        return self.holding(ident) is not None

    def named(self, ident: str) -> str | None:
        """The ``.xbf`` model document ``ident`` names, there or not: its live worker's, else where a build said its
        id; None for neither."""
        found = self.holding(ident)
        if found is not None:
            return found[1]["xbf"]
        try:
            return record.ids_lookup(ident)
        except OSError:
            return None

    def file_of(self, ident: str) -> str | None:
        """The ``.xbf`` of model document ``ident`` while it is a file (``named``); None otherwise."""
        path = self.named(ident)
        return path if path is not None and os.path.isfile(path) else None

    def model(self, ident: str, parameters: bool = False) -> dict[str, Any] | None:
        """What a live worker holds of model document ``ident`` (the library's ``api.LIVE``): ``{"id", "state",
        "builtAt", "source": {"script", "name", "xbf"}, "generation", "files"}`` (``files``: the paths of the files its
        model declares, ``previewing.Book``); None where none does. Its state is ``failed``
        where its last run failed (the document is the ``.xbf`` its previous good build wrote), else ``live``. With
        ``parameters``, also what the worker recorded of its parameters (``"parameters"``: ``parameters``'s answer,
        asked of the worker)."""
        found = self.holding(ident)
        if found is None:
            return None
        seen, row = found
        outcome = seen.state.get("outcome")
        outcome = outcome if isinstance(outcome, dict) else {}
        script = (seen.entry.record() or {}).get("script")
        model = {"id": ident, "state": "failed" if row.get("failed") else "live", "builtAt": outcome.get("at"),
                 "source": {"script": script, "name": row.get("name"), "xbf": row.get("xbf")},
                 "generation": row.get("generation"), "files": list(row.get("files") or [])}
        if parameters:
            model["parameters"] = self.parameters(ident)
        return model

    def models(self) -> list[dict[str, Any]]:
        """Every live worker, as ``cad status`` lists it: its process (its id and when it started,
        ``workers.identity``), its script and Python, state, memory, how long since it was
        used, how long its build or preview under way has run (``busy``, None with none), whether a page watches it,
        and the documents it holds: their ids (``documents``) and, in that order, each one's ``.xbf`` (``files``)."""
        from cad._engine import workers

        now = time.time()
        found = []
        for seen in record.alive(now):
            made = seen.entry.record() or {}
            pid, mark = workers.identity(made)
            used, held = record._number(seen.state.get("lastUsed")), seen.state.get("documents")
            found.append({"key": seen.entry.key, "pid": pid, workers.MARK: mark, "script": made.get("script"),
                          "python": made.get("python"), "release": made.get("release"), "state": seen.state.get("state"),
                          "rssMb": seen.state.get("rssMb"), "builds": seen.state.get("builds"),
                          "watched": seen.watched,
                          "idle": round(max(0.0, now - used), 1) if used > 0 else 0.0,
                          "busy": _since(seen.state.get("busySince"), now),
                          "progress": seen.state.get("progress"),
                          "documents": sorted(held) if isinstance(held, dict) else [],
                          "files": [(held[ident] or {}).get("xbf") for ident in sorted(held)]
                          if isinstance(held, dict) else []})
        return found

    # --- what is asked of a worker ------------------------------------------------------------------------------

    def ask(self, ident: str, message: dict[str, Any]) -> tuple[dict[str, Any], bytes] | None:
        """``message`` asked of the live worker that holds document ``ident``: its answer and the bytes after it;
        None where none holds it, or the one that did is gone before it answered."""
        from cad._engine import workers

        found = self.holding(ident)
        if found is None:
            return None
        worker = workers._dial(found[0].entry)
        if worker is None:
            return None
        with worker:
            try:
                return worker.request(message)
            except workers.WorkerLost:
                return None

    def parameters(self, ident: str) -> dict[str, Any] | None:
        """The parameters model document ``ident``'s live worker recorded of its last build (``{script, name,
        rows, generation}``), or None: no live worker, or none recorded."""
        answered = self.ask(ident, {"op": "parameters", "document": ident})
        if answered is None or not isinstance(answered[0].get("done"), dict):
            return None
        return answered[0]["done"]

    # --- what a page watches ------------------------------------------------------------------------------------

    def watch(self, ident: str) -> None:
        """Document ``ident`` watched by a page: its worker's lease held while any page watches it (law 18)."""
        with self.lock:
            self.watching[ident] = self.watching.get(ident, 0) + 1
            self._start()
        self.renew(ident)

    def unwatch(self, ident: str) -> None:
        """One watch of ``ident`` over; the lease is let go with the last, and its worker goes idle in its time."""
        with self.lock:
            left = self.watching.get(ident, 0) - 1
            if left > 0:
                self.watching[ident] = left
                return
            self.watching.pop(ident, None)
            dropped = [self.leases.pop(ident, None), self.reader_leases.pop(ident, None)]
        for lease in dropped:
            if lease is not None:
                lease.drop()

    def renew(self, ident: str) -> None:
        """The leases of a watched document renewed: on the worker that holds it now (another, after a run in a
        new worker), nothing for a document no live worker holds; and on its file's reader, where one is alive."""
        found = self.holding(ident)
        lease = record.Lease(found[0].entry.folder, self.holder) if found is not None else None
        reader = self._reader_lease(found[1]["xbf"] if found is not None else self.file_of(ident))
        with self.lock:
            if ident not in self.watching:
                return
            olds = [(self.leases.pop(ident, None), lease), (self.reader_leases.pop(ident, None), reader)]
            if lease is not None:
                self.leases[ident] = lease
            if reader is not None:
                self.reader_leases[ident] = reader
        for old, new in olds:
            if old is not None and (new is None or old.path != new.path):
                old.drop()
            if new is not None:
                try:
                    new.renew()
                except OSError:
                    pass

    def _reader_lease(self, path: str | None) -> record.Lease | None:
        """A lease on the reader of the file at ``path`` where one is alive; None where none is (none is started)."""
        if path is None:
            return None
        try:
            from cad._engine import readers

            item = record.entry(readers.key(path), record.READERS)
            return record.Lease(item.folder, self.holder) if item.folder.is_dir() else None
        except Exception:  # noqa: BLE001 - no reader here to keep: the file is read as it is asked
            return None

    def _start(self) -> None:
        if self.renewer is None:
            self.renewer = threading.Thread(target=self._renewing, name="cad-leases", daemon=True)
            self.renewer.start()

    def _renewing(self) -> None:
        while not self.stopping.wait(record.LEASE_SECONDS / 3):
            with self.lock:
                watched = list(self.watching)
            for ident in watched:
                self.renew(ident)

    def stop(self) -> None:
        """Every lease let go, as the viewer stops."""
        self.stopping.set()
        with self.lock:
            leases = [*self.leases.values(), *self.reader_leases.values()]
            self.leases, self.reader_leases, self.watching = {}, {}, {}
        for lease in leases:
            lease.drop()


# The viewer's one reader of the live workers (``cad._viewer.service``, its application's).
def know_built(library: Any, notes: Any) -> None:
    """Each model's ``.xbf`` a build said it wrote (``record.ids_said``) known to ``library`` from now on, where the
    file is there and the library knows it by no entry yet, and its part occurrences noted (``notes``) where the
    build counted them of the file as it still is: a run's model is listed, Part or Assembly, without the file ever
    being read, and a later run of the same model writes nothing."""
    from cad._engine import record
    from cad._state.folder import file_version

    try:
        files = library.read()["files"]
        for ident, said in record.ids_said().items():
            path = said["path"]
            if ident in files or not os.path.isfile(path):
                continue
            library.know(path)
            if type(said.get("parts")) is int and said.get("version") == file_version(path):
                notes.count(path, said["parts"], said["version"])
    except OSError:
        pass  # a library or a record it cannot read now: read again on the next look


LIVE = LiveModels()


def served(server: Any, live: LiveModels = LIVE) -> "Previews":
    """``server`` (a ``serve.Server``, a router's record of the documents its pages show: the viewer service's, ``cad mcp``'s) told what
    live workers hold: a model's parameters as its live worker recorded them, a page's look at other values of them
    (the ``Previews`` returned, which its process expires in its time), and a document a page or a view watches
    keeping its live worker (law 18: the worker's watch lease under ``live``'s holder, renewed while it is watched)."""
    previews = Previews(server, live)
    server.parameters = lambda ident, _version=None: live.parameters(ident)
    server.preview_parameters = previews.preview
    watch, unwatch = server.watch, server.unwatch

    def watching(ident: str, page: bool = False) -> None:
        watch(ident, page)
        live.watch(ident)

    def unwatching(ident: str, page: bool = False) -> None:
        unwatch(ident, page)
        live.unwatch(ident)

    server.watch, server.unwatch = watching, unwatching
    return previews


class Previews:
    """A page's look at a model at other values of its parameters: asked of the model's live worker, which checks
    the values against what its last run recorded and the script's bytes against that run's, and builds that one
    model with nothing written. The ``.xbf`` bytes it sends back are written to a file of the viewer's own, named as
    the document's file, and held for the page that asked under an id of its own (``serve.Server.keep_preview``,
    ``<id>~preview-<token>``): what the page draws of it, and its downloads, are made of that file as any document's
    are (its reader: ``making``, ``exporting``), and that is all it is. A page holds two at most, the viewer those of
    ``PAGES_HELD`` pages; a page's are dropped by its next answer, by values equal to the document's, and once
    nobody has read them for ``PREVIEW_IDLE`` seconds.

    **Where.** In the cache folder (``places.cache_dir``), ``previews/<this process>/<page>/<slot>/<file name>``:
    ``<this process>`` its id and when it started (a folder of a process that no longer runs is removed by the
    next that starts here), ``<page>`` a digest of the document's id and the page's token, and ``<slot>`` one of
    ``PREVIEWS_PER_PAGE``: a page's next preview is written over the one it lets go, so the reader of that file,
    started where a page's read first needs it, reads each one after it warm. Beside each file, its downloads (``exports/``).
    **What is kept of it first.** The worker writes the mesh of each part the preview made new where the viewer's
    store answers a page, and sends the document's structure with its bytes (``giving.previewed``), which is kept
    under the name of the file's version before the page is told it: a page's first reads of a preview find both,
    and no reader reads the file for them.
    **What removes them.** A preview let go has the structure kept of it removed (by its file's version:
    no other names it; the meshes of its parts are kept by their geometry, as any document's are, and stay), and the
    slot it was in where no preview took it: the file, its downloads, and its reader asked to retire. A page's folder
    goes with its last slot."""

    def __init__(self, server: Any, live: LiveModels = LIVE, folder: Any = None) -> None:
        self.server, self.live = server, live
        self.lock = threading.Lock()
        self.pages: "OrderedDict[tuple[str, str], list[str]]" = OrderedDict()
        self.made: dict[str, float] = {}
        self.files: dict[str, tuple[str, str]] = {}  # per preview held, its file and that file's version
        self._folder = folder

    @property
    def folder(self) -> Any:
        """This process's folder of previews, the folders of processes that no longer run removed as it is first
        named."""
        if self._folder is None:
            from pathlib import Path

            from cad._engine import workers
            from cad._state.places import cache_dir

            root = Path(cache_dir()) / "previews"
            self._folder = root / f"{os.getpid()}-{workers.started(os.getpid()) or 0}"
            _sweep(root, self._folder)
        return self._folder

    def preview(self, ident: str, values: Any, page: Any) -> dict[str, Any]:
        """Model document ``ident`` at ``values`` (``{name: number}``), for the page ``page`` names: ``{"id",
        "preview": {"id", "version", "basis", "values", "seconds", "memo"}}`` -- ``version`` its file's --;
        ``{"id", "preview": null}`` where the values are the document's; ``{"id", "superseded": true}`` where a newer
        request took its place. ``ParameterRefused`` as the worker refuses it, ``no_worker`` where none holds the
        document."""
        from cad._engine.parameters import ParameterRefused
        from cad._engine.previewing import last_line

        if not isinstance(values, dict) or not all(isinstance(name, str) for name in values):
            raise ValueError('a preview is {"values": {name: number, ...}, "page": token}')
        if not isinstance(page, str) or not _PAGE.match(page):
            raise ValueError("a preview names its page by a token of letters, digits, - and _ (at most 64)")
        answered = self.live.ask(ident, {"op": "preview", "document": ident, "values": values})
        if answered is None:
            raise ParameterRefused(f"{ident} has no live worker that recorded where its parameters are in the code",
                                   "no_worker", "run the model's script again, then change its parameters")
        answer, payload = answered
        if "failed" in answer:
            if answer.get("code") == "superseded":
                return {"id": ident, "superseded": True}
            if answer.get("code"):
                refused = ParameterRefused(str(answer["failed"]), str(answer["code"]), answer.get("hint"))
                if isinstance(answer.get("reason"), str):
                    refused.reason = answer["reason"]
                raise refused
            refused = ParameterRefused(f"the preview's build failed: {last_line(str(answer['failed']))}",
                                       "build_failed", "try other values, or run the script again")
            refused.detail = str(answer["failed"])  # type: ignore[attr-defined]
            raise refused
        done = answer.get("done") or {}
        if done.get("preview", True) is None:
            self.drop(ident, page)
            return {"id": ident, "preview": None}
        if not done.get("ok"):
            if done.get("code"):
                raise ParameterRefused(str(done.get("error")), str(done["code"]), done.get("hint"))
            refused = ParameterRefused(f"the model does not build at these values: {last_line(str(done.get('error')))}",
                                       "build_failed", "try other values, or fix the model's code for these")
            refused.detail = str(done.get("error"))  # type: ignore[attr-defined]
            raise refused
        size = int(done.get("xbf") or 0) or len(payload)
        xbf = payload[:size]
        made = int((done.get("pieces") or {}).get("structure") or 0)
        structure = payload[size:size + made] if made else None
        held = f"{ident}~preview-{secrets.token_hex(8)}"
        version = self._hold(ident, page, held, xbf, structure)
        return {"id": ident, "preview": {"id": held, "version": version, "basis": done.get("generation"),
                                         "values": done.get("values"),
                                         "seconds": (done.get("timings") or {}).get("total"), "memo": done.get("memo")}}

    def _hold(self, ident: str, page: str, held: str, xbf: bytes, structure: bytes | None = None) -> str:
        """Preview ``held`` written to the slot of ``page``'s folder that the one it lets go was in (the class
        docstring) and held: its file's version. ``structure``, where the worker made it, kept under the name of
        that file's version before the page can name it."""
        import hashlib
        import shutil

        from cad._engine.atomic_replace import put
        from cad._engine.giving import structure_name
        from cad._engine.ids import stamp

        named = self.server.file_of(ident)
        name = os.path.basename(named) if named else f"{ident}.xbf"
        place = hashlib.blake2b(f"{ident}\0{page}".encode("utf-8"), digest_size=8).hexdigest()
        dropped: list[str] = []
        with self.lock:
            kept = self.pages.pop((ident, page), [])
            staying = kept[len(kept) - PREVIEWS_PER_PAGE + 1:] if PREVIEWS_PER_PAGE > 1 else []
            taken = {os.path.basename(os.path.dirname(self.files[each][0])) for each in staying if each in self.files}
            slot = next(str(at) for at in range(PREVIEWS_PER_PAGE) if str(at) not in taken)
            folder = self.folder / place / slot
            path = folder / name
            # What the slot's preview before was downloaded as goes with it.
            shutil.rmtree(folder / "exports", ignore_errors=True)
            if folder.is_dir():
                for other in folder.iterdir():
                    if other.is_file() and other.name != name:
                        other.unlink(missing_ok=True)
            folder.mkdir(parents=True, exist_ok=True)
            put(path, lambda temporary: temporary.write_bytes(xbf), compare=False)
            version = stamp(os.stat(path))
            if structure is not None:
                _keep_structure(structure_name(path, version), structure)
            self.files[held] = (str(path), version)
            self.server.keep_preview(held, str(path))
            kept.append(held)
            self.made[held] = time.monotonic()
            dropped += kept[:-PREVIEWS_PER_PAGE]
            self.pages[(ident, page)] = kept[-PREVIEWS_PER_PAGE:]
            while len(self.pages) > PAGES_HELD:
                _place, older = self.pages.popitem(last=False)
                dropped += older
            for gone in dropped:
                self.made.pop(gone, None)
        self._let_go(dropped)
        return version

    def drop(self, ident: str, page: str | None = None) -> None:
        """Document ``ident``'s previews dropped: ``page``'s, else every page's."""
        with self.lock:
            places = [place for place in self.pages if place[0] == ident and (page is None or place[1] == page)]
            dropped = [held for place in places for held in self.pages.pop(place)]
            for gone in dropped:
                self.made.pop(gone, None)
        self._let_go(dropped)

    def expire(self, now: float | None = None) -> None:
        """Previews no page has read for ``PREVIEW_IDLE`` seconds dropped (the viewer's tending)."""
        now = time.monotonic() if now is None else now
        with self.lock:
            stale = {held for held, made in self.made.items()
                     if now - max(made, self.server.preview_read(held)) > PREVIEW_IDLE}
            for place in list(self.pages):
                kept = [held for held in self.pages[place] if held not in stale]
                if kept:
                    self.pages[place] = kept
                else:
                    del self.pages[place]
            for gone in stale:
                self.made.pop(gone, None)
        self._let_go(sorted(stale))

    def _let_go(self, dropped: list[str]) -> None:
        """Previews dropped: no page reads them from now on, the structure their readers kept of them is removed, and
        each slot no preview took since is removed, its reader asked to retire (the class docstring)."""
        if not dropped:
            return
        import shutil

        from cad._engine.giving import kept_structure
        from cad._engine.ids import structure_id

        self.server.drop_previews(dropped)
        freed = []
        with self.lock:  # a slot is removed only while no preview is written to it
            gone = [self.files.pop(held) for held in dropped if held in self.files]
            used = {os.path.dirname(path) for path, _version in self.files.values()}
            for path, _version in gone:
                slot = os.path.dirname(path)
                if slot in used or path in freed:
                    continue
                freed.append(path)
                shutil.rmtree(slot, ignore_errors=True)
                try:
                    os.rmdir(os.path.dirname(slot))  # the page's, once its last slot is gone
                except OSError:
                    pass
        try:
            from cad._engine.render.kept import Parts

            parts = Parts()
        except Exception:  # noqa: BLE001 - no reader in this install: it kept nothing
            parts = None
        for path, version in gone:
            if parts is not None:
                parts.drop(kept_structure(structure_id(path, version)))
        if freed:
            threading.Thread(target=_retire, args=(freed,), name="cad-previews", daemon=True).start()


def _keep_structure(name: str, structure: bytes) -> None:
    """A preview's structure kept where the viewer's store answers a page (``kept.Parts``, as ``giving.write`` keeps a
    build's); nothing where this install has no reader: a page's read makes it."""
    try:
        from cad._engine.render.kept import Parts

        Parts().put(name, structure, {})
    except Exception:  # noqa: BLE001 - nothing kept: a page's read makes it
        pass


def _retire(paths: list[str]) -> None:
    """The reader of each of ``paths`` asked to retire, where one is alive: a slot removed, which nobody reads again."""
    from cad._engine import readers

    for path in paths:
        try:
            readers.retire(path)
        except OSError:
            pass


def _sweep(root: Any, own: Any) -> None:
    """The folders of previews under ``root`` of processes that no longer run removed (each named ``<pid>-<when it
    started>``, ``Previews.folder``); one whose process cannot be told is left."""
    import shutil

    from cad._engine import workers

    try:
        found = list(root.iterdir())
    except OSError:
        return
    for folder in found:
        pid, _dash, mark = folder.name.partition("-")
        if folder == own or not pid.isdigit() or not mark.isdigit():
            continue
        if workers.runs(int(pid), int(mark) or None) is False:
            shutil.rmtree(folder, ignore_errors=True)


def _since(stamp: Any, now: float) -> float | None:
    """Seconds from ``stamp`` (a state's time) to ``now``; None for no time (nothing after the epoch)."""
    if not isinstance(stamp, (int, float)) or isinstance(stamp, bool) or not stamp > 0:
        return None
    return round(max(0.0, now - float(stamp)), 1)
