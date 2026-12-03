"""The models live workers hold, as the viewer reads them: from the record every worker keeps
(``cad._engine.record``), never from a build of its own. The viewer loads no kernel and builds nothing.

A script's worker writes, in its ``state.json``, each model document its last runs built (``documents``: the
document's id, its ``.xbf`` and the state its build left it in, its name and its generation) and how its last build
ended (``outcome``). A document id a live worker lists is that worker's while that ``.xbf`` is in that state (another
process's rewrite of it makes the document that file): its file is the ``.xbf`` it names, which a page reads as it
reads any file
(``file_of``), and a page that shows it keeps the worker alive by a lease in the worker's ``watch/`` folder
(``watch``, renewed while the page shows it). A document no live worker lists is its file alone, found where a build
said its id (``record.ids_lookup``) or where the library knows it.

A build under way and a build that failed are read from the same record (``builds``): a worker building says, in its
``state.json``, its last progress frame (``progress.py``), whose ``outputs`` name the ``.xbf`` of the model it is at,
and none while its script loads, when every document it lists is being built again; once it has answered, a document
its run failed is listed with what failed (``failed``), until a build of it succeeds. Nothing is written for the
viewer: a worker that dies is gone from the record (its lock let go), and what it said with it.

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
from typing import Any, Iterable

from cad._engine import record

__all__ = ["LIVE", "LiveModels", "PREVIEW_IDLE", "Previews", "builds"]

# How long a preview is held with nothing reading it, in seconds: a page that closed without dropping its own.
PREVIEW_IDLE = 120.0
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
        self.stopping = threading.Event()
        self.renewer: threading.Thread | None = None

    # --- what the record says -----------------------------------------------------------------------------------

    @staticmethod
    def holding(ident: str) -> tuple[record.Seen, dict[str, Any]] | None:
        """The live worker that lists document ``ident`` and its row there (``{xbf, version, name, generation}``), or
        None. A document is its worker's while its ``.xbf`` is the file that worker's build wrote (``version``): once
        another process rewrote it, the document is that file, as a page that follows the file on disk shows it, until
        its script's next run writes it again."""
        for seen in record.alive():
            if seen.state.get("state") == record.RETIRING:
                continue
            row = (seen.state.get("documents") or {}).get(ident)
            if isinstance(row, dict) and isinstance(row.get("xbf"), str) and _written(row):
                return seen, row
        return None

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

    def model(self, ident: str) -> dict[str, Any] | None:
        """What a live worker holds of model document ``ident`` (the library's ``api.LIVE``): ``{"id", "state",
        "builtAt", "source": {"script", "name", "xbf"}, "generation"}``; None where none does. Its state is ``failed``
        where its last run failed (the document is the ``.xbf`` its previous good build wrote), else ``live``."""
        found = self.holding(ident)
        if found is None:
            return None
        seen, row = found
        outcome = seen.state.get("outcome") or {}
        script = (seen.entry.record() or {}).get("script")
        return {"id": ident, "state": "failed" if row.get("failed") else "live", "builtAt": outcome.get("at"),
                "source": {"script": script, "name": row.get("name"), "xbf": row.get("xbf")},
                "generation": row.get("generation")}

    def models(self) -> list[dict[str, Any]]:
        """Every live worker, as ``cad status`` lists it: its script and Python, state, memory, how long since it was
        used, whether a page watches it, and the documents it holds."""
        now = time.time()
        found = []
        for seen in record.alive(now):
            made = seen.entry.record() or {}
            found.append({"key": seen.entry.key, "pid": made.get("pid"), "script": made.get("script"),
                          "python": made.get("python"), "release": made.get("release"), "state": seen.state.get("state"),
                          "rssMb": seen.state.get("rssMb"), "builds": seen.state.get("builds"),
                          "watched": seen.watched,
                          "idle": round(max(0.0, now - float(seen.state.get("lastUsed") or now)), 1),
                          "progress": seen.state.get("progress"),
                          "documents": sorted(seen.state.get("documents") or {})})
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
            lease = self.leases.pop(ident, None)
        if lease is not None:
            lease.drop()

    def renew(self, ident: str) -> None:
        """The lease of a watched document renewed on the worker that holds it now (another, after a run in a
        new worker); nothing for a document no live worker holds."""
        found = self.holding(ident)
        lease = record.Lease(found[0].entry.folder, self.holder) if found is not None else None
        with self.lock:
            if ident not in self.watching:
                return
            old = self.leases.pop(ident, None)
            if lease is not None:
                self.leases[ident] = lease
        if old is not None and (lease is None or old.path != lease.path):
            old.drop()
        if lease is not None:
            try:
                lease.renew()
            except OSError:
                pass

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
            leases, self.leases, self.watching = list(self.leases.values()), {}, {}
        for lease in leases:
            lease.drop()


def builds(idents: Iterable[str]) -> dict[str, dict[str, Any]]:
    """Each model document of ``idents`` (ids), its build as the live workers' record says it (the module):
    ``{"id", "state": "building" | "failed" | "idle", "progress", "failure"}``. ``building`` while a live worker's
    build is at it, ``progress`` its last frame; ``failed`` where the worker that listed it last failed to build it and
    its ``.xbf`` is the one that worker's build left, ``failure`` what failed (``{"model", "error", "progress",
    "reportable"}``: ``reportable``, whether the error is a mistake in cad's own code); ``idle`` otherwise. A worker
    building says no failure of its documents until it answers."""
    from cad._engine.ids import file_id

    found = {ident: {"id": ident, "state": "idle", "progress": None, "failure": None} for ident in idents}
    if not found:
        return found
    failed: dict[str, dict[str, Any]] = {}
    for seen in record.alive():
        documents = seen.state.get("documents")
        documents = documents if isinstance(documents, dict) else {}
        if seen.state.get("state") == "building":
            frame = seen.state.get("progress")
            frame = frame if isinstance(frame, dict) and frame.get("kind") == "build" else None
            outputs = [file_id(path) for path in (frame or {}).get("outputs") or ()
                       if isinstance(path, str) and path.endswith(".xbf")]
            for ident in outputs or documents:
                if ident in found:
                    found[ident] = {"id": ident, "state": "building", "progress": frame, "failure": None}
            continue
        for ident, row in documents.items():
            if ident in found and isinstance(row, dict) and isinstance(row.get("failed"), dict) and _written(row):
                failed[ident] = row["failed"]
    for ident, said in failed.items():
        if found[ident]["state"] == "idle":
            found[ident] = {"id": ident, "state": "failed", "progress": None, "failure": _failure(said)}
    return found


def _failure(said: dict[str, Any]) -> dict[str, Any]:
    """What failed, as a page says it (``builds``): the error, told as the verbs tell it, judged a mistake in cad's
    own code or the model's by the rule telemetry counts a crash by (``analytics.told_signature``)."""
    from cad._telemetry import recorder as analytics

    told = said.get("told")
    reportable = isinstance(told, dict) and analytics.told_signature(told, "build") is not None
    return {"model": said.get("model"), "error": said.get("error"), "progress": said.get("progress"),
            "reportable": reportable}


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


def _written(row: dict[str, Any]) -> bool:
    """Whether the ``.xbf`` a worker's row names is the file its build wrote: the same state (``ids.stamp``), or no
    file there at all (a model document whose file went is still its worker's)."""
    from cad._engine.ids import stamp

    try:
        return stamp(os.stat(row["xbf"])) == row.get("version")
    except OSError:
        return True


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
    model with nothing written. The ``.xbf`` bytes it sends back are held in ``server``'s memory for the page that
    asked (``serve.Server.keep_preview``, under an id of its own, ``<id>~preview-<token>``), and are nothing else. A
    page holds two at most, the viewer sixteen; a page's are dropped by its next answer, by values equal to the
    document's, and once nobody has read them for ``PREVIEW_IDLE`` seconds."""

    def __init__(self, server: Any, live: LiveModels = LIVE) -> None:
        self.server, self.live = server, live
        self.lock = threading.Lock()
        self.pages: "OrderedDict[tuple[str, str], list[str]]" = OrderedDict()
        self.made: dict[str, float] = {}

    def preview(self, ident: str, values: Any, page: Any) -> dict[str, Any]:
        """Model document ``ident`` at ``values`` (``{name: number}``), for the page ``page`` names: ``{"id",
        "preview": {"id", "version", "basis", "values", "seconds", "memo"}}``; ``{"id", "preview": null}`` where the
        values are the document's; ``{"id", "superseded": true}`` where a newer request took its place.
        ``ParameterRefused`` as the worker refuses it, ``no_worker`` where none holds the document."""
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
        xbf = payload[:int(done.get("xbf") or 0)] if done.get("xbf") else payload
        token = secrets.token_hex(8)
        held = f"{ident}~preview-{token}"
        self.server.keep_preview(held, token, xbf)
        self._hold(ident, page, held)
        return {"id": ident, "preview": {"id": held, "version": token, "basis": done.get("generation"),
                                         "values": done.get("values"),
                                         "seconds": (done.get("timings") or {}).get("total"), "memo": done.get("memo")}}

    def _hold(self, ident: str, page: str, held: str) -> None:
        dropped: list[str] = []
        with self.lock:
            kept = self.pages.pop((ident, page), [])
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
        if dropped:
            self.server.drop_previews(dropped)
