"""A model's parameters, the daemon's half: a page's look at other values of them (``preview``).

A build's report says where each parameter its model's script declares is spelled in the code
(``cad.engine.parameters.rows``: the file, the line, the bytes of the default and the digest of the file
they were found in). The book keeps those rows beside the model's record, in memory alone, while the
worker that recorded them is live (``models.Models.live``): a worker retired, or a build that records
others, and they are gone. A page hears through them which of the parameters its document records it may
preview at other values, with the document's version (``serve.Server.live_parameters``: writable only where a
live worker recorded the bytes of the value the document holds), and so does an inspection
(``serve.Server.structure``). Nothing here writes a script: a person's values go to the agent in a prompt, and the
agent sets them in the code.

``preview`` (``Previewing``) is what the page's Parameters tab asks as a person moves a value (``POST
/api/documents/<id>/preview``, and ``/api/v1/documents/xbf/<id>/preview``): the model on screen at those values,
built in its warm worker with nothing written. The values are checked against the rows (``parameters.changes``)
and the script's bytes against its last run's (``standing``); then the worker loads the script with those values
in place of the defaults its own script declares and builds that one model (``cad.engine.build.preview``), which
serialises it as an ``.xbf``'s bytes. Those are held in the server's memory for the page that asked (``serve.Server.keep_preview``, under an id
of its own, ``<id>~preview-<token>``, which only that page is told and reads as its ``source``) and are nothing
else: not the document, its version, its ``.xbf`` or the worker's last run. Per document one preview builds at a
time and one waits, the newest: a request that comes while one waits takes its place, and the one it replaces is
answered ``superseded``, never built. A build of the script comes first (``Builds``): a preview asked while one runs
is refused ``busy``, and one waiting when one begins is answered ``busy``, never run before it; one already building
finishes (a kernel call is not cut short), and the build waits that long for the worker's lease. A page holds two
previews at most (the one shown and the next), the server sixteen; a page's are dropped by its next answer, by
values equal to the document's (Reset, a new version that holds them), by a new version of the document, and once
nobody has read them for ``PREVIEW_IDLE`` seconds. The engine never reads a script outside a run but here, asked by
a person; nothing runs on its own.
"""

from __future__ import annotations

import contextlib
import re
import secrets
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Iterator

from cad.engine import parameters as declared
from cad.engine.parameters import ParameterRefused

__all__ = ["LAST_RUN", "PREVIEW_IDLE", "Builds", "Previewing", "ran"]

# Where a worker keeps where its last run ran (``Process.state``): the working folder and the environment a preview
# loads the script in.
LAST_RUN = "last_run"


def ran(worker: Any, request: dict[str, Any]) -> None:
    """A build ``worker`` ran for ``request``: its working folder and its environment kept, which a preview of its
    model loads the script in, as the run did."""
    worker.state[LAST_RUN] = {key: request[key] for key in ("cwd", "env") if key in request}


def _last_line(text: str) -> str:
    """A build's error as one line: the last line of its traceback, which says the error and its words."""
    lines = [line.strip() for line in str(text).splitlines() if line.strip()]
    return lines[-1] if lines else "the build failed"


class Builds:
    """The builds of each script under way, from request to answer (``building``, which the daemon's build path
    enters), by its canonical path or a worker's label: what a preview of the script waits behind (``under_way``)."""

    def __init__(self, daemon: Any) -> None:
        self.daemon = daemon
        self.lock = threading.Lock()
        self.counts: dict[str, int] = {}

    @contextlib.contextmanager
    def building(self, key: str | None) -> Iterator[None]:
        """A build of the script ``key`` names, from its request to its answer: counted, and a preview of it waiting
        is answered ``busy`` (``Previewing.yield_to``)."""
        if not key:
            yield
            return
        with self.lock:
            self.counts[key] = self.counts.get(key, 0) + 1
        previewing = getattr(self.daemon, "previewing", None)
        if previewing is not None:
            previewing.yield_to(key)
        try:
            yield
        finally:
            with self.lock:
                left = self.counts.get(key, 1) - 1
                if left > 0:
                    self.counts[key] = left
                else:
                    self.counts.pop(key, None)

    def under_way(self, *keys: str | None) -> bool:
        """Whether a build of any of the scripts ``keys`` names is under way."""
        with self.lock:
            return any(key and self.counts.get(key) for key in keys)


# How long a preview is held with nothing reading it, in seconds: a page that closed without dropping its own.
PREVIEW_IDLE = 120.0
# The previews held per page (the one on screen and the next) and pages held at once, the least recent dropped.
PREVIEWS_PER_PAGE = 2
PAGES_HELD = 8
# A page names itself with a token of its own making: what keeps one page's previews from another's.
_PAGE = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")


class _Ticket:
    """One preview asked: its document, the worker's label its script is built by, and how it ended while it
    waited (``outcome``: ``go``, ``superseded`` or a refusal), told by ``event``."""

    def __init__(self, ident: str, label: str | None) -> None:
        self.ident, self.label = ident, label
        self.event = threading.Event()
        self.outcome: Any = None


class Previewing:
    """The daemon's ``preview``: the steps of the module's docstring. ``slots``: per document id, the ticket
    building and the one waiting (a build of the script under way is ``Builds``' to say);
    ``pages``: by ``(document, page)``, the preview ids that page holds, the newest last."""

    def __init__(self, daemon: Any) -> None:
        self.daemon = daemon
        self.lock = threading.Lock()
        self.slots: dict[str, dict[str, _Ticket | None]] = {}
        self.pages: "OrderedDict[tuple[str, str], list[str]]" = OrderedDict()
        self.made: dict[str, float] = {}  # each preview id held, when it was made

    # --- a real run first ----------------------------------------------------------------------------

    def yield_to(self, label: str | None) -> None:
        """A build of the script ``label`` names begins: each preview of it waiting is answered ``busy``."""
        if not label:
            return
        with self.lock:
            for slot in self.slots.values():
                waiting = slot.get("waiting")
                if waiting is not None and waiting.label == label:
                    slot["waiting"] = None
                    waiting.outcome = _busy("a build of the script came first")
                    waiting.event.set()

    def _busy(self, worker: Any, script: str) -> bool:
        """Whether a build of ``worker``'s script, or of the file the values are in, is under way (``Builds``): it
        comes first."""
        from cad.engine.ids import canonical

        builds = getattr(self.daemon, "builds", None)
        if builds is not None and builds.under_way(getattr(worker, "label", None), canonical(script)):
            return True
        return bool(getattr(worker, "leased", False) and getattr(worker, "op", None) == "build")

    # --- one preview ---------------------------------------------------------------------------------

    def preview(self, ident: str, values: Any, page: Any) -> dict[str, Any]:
        """Model document ``ident`` at ``values`` (``{name: number}``), for the page ``page`` names: ``{"id",
        "preview": {"id", "version", "basis", "values", "seconds", "memo"}}``; ``{"id", "preview": null}`` where
        the values are the document's (that page's previews dropped, nothing built); ``{"id", "superseded":
        true}`` where a newer request took its place before it built. ``ParameterRefused`` (``cad.engine.parameters
        .CODES``); ``serve.NotHeld`` for a document the engine does not hold."""
        if not isinstance(values, dict) or not all(isinstance(name, str) for name in values):
            raise ValueError('a preview is {"values": {name: number, ...}, "page": token}')
        if not isinstance(page, str) or not _PAGE.match(page):
            raise ValueError("a preview names its page by a token of letters, digits, - and _ (at most 64)")
        live, found = self._checked(ident, values)
        if not found:
            self.drop(ident, page)
            return {"id": ident, "preview": None}
        script = str(found[0][0]["file"])
        if self._busy(live["worker"], script):
            raise _busy(f"{Path(script).name} is building now")
        ticket = _Ticket(ident, getattr(live["worker"], "label", None))
        with self.lock:
            slot = self.slots.setdefault(ident, {"running": None, "waiting": None})
            if slot["running"] is None:
                slot["running"] = ticket
            else:
                replaced = slot["waiting"]
                if replaced is not None:
                    replaced.outcome = "superseded"
                    replaced.event.set()
                slot["waiting"] = ticket
        if slot["running"] is not ticket:
            ticket.event.wait()
            if ticket.outcome == "superseded":
                return {"id": ident, "superseded": True}
            if isinstance(ticket.outcome, BaseException):
                raise ticket.outcome
        try:
            return self._built(ident, values, page)
        finally:
            with self.lock:
                following = slot["waiting"]
                slot["waiting"], slot["running"] = None, following
                if following is not None:
                    following.outcome = "go"
                    following.event.set()
                elif self.slots.get(ident) is slot:
                    del self.slots[ident]

    def _checked(self, ident: str, values: dict[str, Any]) -> tuple[dict[str, Any], list]:
        """The model's live rows and what the values change of them (``parameters.changes``): ``no_worker``,
        ``unknown_parameter``, ``not_writable``, ``not_a_number``, ``out_of_range``."""
        models = self.daemon.models
        live = models.live(ident)
        if live is None:
            if models.held(ident) is None and models.locate(ident) is None:
                raise models.not_held(ident)
            name = (models.row(ident) or {}).get("source", {}).get("name") or ident
            raise ParameterRefused(f"{name} ({ident}) has no live worker that recorded where its parameters are in "
                                   "the code", "no_worker", "run the model's script again, then change its parameters")
        return live, declared.changes(live["rows"], values)

    def _built(self, ident: str, values: dict[str, Any], page: str) -> dict[str, Any]:
        """The preview built, once it is this document's turn: checked again (a run may have landed while it
        waited), then asked of the model's worker under a lease of its own, and held for ``page``."""
        live, found = self._checked(ident, values)
        if not found:
            self.drop(ident, page)
            return {"id": ident, "preview": None}
        worker, name = live["worker"], live["name"]
        script = Path(str(found[0][0]["file"]))
        if self._busy(worker, str(script)):
            raise _busy(f"{script.name} is building now")
        try:
            data = script.read_bytes()
        except OSError as error:
            raise ParameterRefused(f"{script} cannot be read ({error.strerror or error})", "script_changed",
                                   "run the script first, then change the parameters") from None
        declared.standing(data, [row for row, _value in found], script.name)
        last = worker.state.get(LAST_RUN) or {}
        basis = (self.daemon.models.row(ident) or {}).get("version")
        server = getattr(self.daemon, "server", None)
        asked = {row["name"]: value for row, value in found}
        order = {"id": 1, "op": "preview", "script": live["script"], "name": name, "values": asked,
                 "digest": found[0][0].get("digest"), "cwd": last.get("cwd"),
                 "env": last.get("env") or getattr(worker, "environment", None) or {}}
        answer = self._asked(worker, order)
        if "failed" in answer:
            refused = ParameterRefused(f"{name}: the preview's build failed: {_last_line(str(answer['failed']))}",
                                       "build_failed", "try other values, or run the script again")
            refused.detail = str(answer["failed"])  # type: ignore[attr-defined]
            raise refused
        done = answer.get("done") or {}
        if not done.get("ok"):
            if done.get("code"):
                raise ParameterRefused(str(done.get("error")), str(done["code"]), done.get("hint"))
            refused = ParameterRefused(f"{name} does not build at these values: {_last_line(str(done.get('error')))}",
                                       "build_failed", "try other values, or fix the model's code for these")
            refused.detail = str(done.get("error"))  # type: ignore[attr-defined]
            raise refused
        # The previewed document as an .xbf's bytes, which the worker serialised: what its page reads.
        xbf = (answer.get("payload") or b"")[:int(done.get("xbf") or 0)]
        token = secrets.token_hex(8)
        held = f"{ident}~preview-{token}"
        if server is not None:
            server.keep_preview(held, token, xbf)
        self._hold(ident, page, held)
        return {"id": ident, "preview": {"id": held, "version": token, "basis": basis, "values": asked,
                                         "seconds": (done.get("timings") or {}).get("total"), "memo": done.get("memo")}}

    def _asked(self, worker: Any, order: dict[str, Any]) -> dict[str, Any]:
        """``order`` asked of ``worker`` itself, under a lease (a worker answers one request at a time, and a
        build waits for the lease): one that is no longer the live process of its script holds neither the
        rows nor the memo of its last run: ``no_worker``."""
        daemon = self.daemon
        python_key = getattr(worker, "python_key", None)
        gone = ParameterRefused("the model's worker is gone", "no_worker",
                                "run the model's script again, then change its parameters")
        if daemon.supervisor.live("worker", worker.label, python_key) is not worker:
            raise gone
        with daemon.busy_lock:
            daemon.busy += 1
        try:
            leased = daemon.lease(worker.label, worker.environment, None,
                                  python=worker.python if python_key else None, python_key=python_key)
            try:
                if leased is not worker:
                    raise gone
                return leased.request(order, lambda _message: None)
            finally:
                daemon.release(leased)
        except ParameterRefused:
            raise
        except Exception as error:  # noqa: BLE001 - the worker gone mid-request, a kernel environment missing
            return {"failed": f"{type(error).__name__}: {error}"}
        finally:
            with daemon.busy_lock:
                daemon.busy -= 1
                daemon.worked = time.monotonic()

    # --- what is held ----------------------------------------------------------------------------------

    def held(self, ident: str, page: str) -> list[str]:
        """The preview ids ``page`` holds of document ``ident``, the newest last."""
        with self.lock:
            return list(self.pages.get((ident, page)) or [])

    def _hold(self, ident: str, page: str, held: str) -> None:
        """``held`` kept for ``page``: its older ones beyond ``PREVIEWS_PER_PAGE`` and the least recent pages
        beyond ``PAGES_HELD`` dropped."""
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
        """Document ``ident``'s previews dropped: ``page``'s, else every page's (a new version of it)."""
        with self.lock:
            places = [place for place in self.pages if place[0] == ident and (page is None or place[1] == page)]
            dropped = [held for place in places for held in self.pages.pop(place)]
            for gone in dropped:
                self.made.pop(gone, None)
        self._let_go(dropped)

    def expire(self, now: float | None = None) -> None:
        """Previews no page has read for ``PREVIEW_IDLE`` seconds dropped (the daemon's ``tend``)."""
        now = time.monotonic() if now is None else now
        server = getattr(self.daemon, "server", None)
        with self.lock:
            stale = {held for held, made in self.made.items()
                     if now - max(made, server.preview_read(held) if server is not None else 0.0) > PREVIEW_IDLE}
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
        server = getattr(self.daemon, "server", None)
        if dropped and server is not None:
            server.drop_previews(dropped)


def _busy(text: str) -> ParameterRefused:
    """A preview refused because a build of its script comes first."""
    return ParameterRefused(text, "busy", "change the value again once the build is done")
