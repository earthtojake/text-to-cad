"""The manufacturing checks' results the daemon keeps, so the same check of an unchanged document
measures nothing (``Checks``, ``Disk``), and the checks processes that measure every check (``Pool``). A
check's life -- asked, waiting, measuring, answered or stopped -- is ``checks_runner.Runner``'s.

A result is kept under its document and the version of it that was measured: a model document by its
id and its generation (``models.Models``' ``version``: a token of its build's own, kept by a run that
changed nothing in the worker that holds it, new for anything else), a file by its path and the digest of
its bytes. Beside that, the check itself: the document type, the process, the resolved options, the
candidates flag and, with no process, the options given, the release of the library that measured it, the
caller's (the engine measures nothing in another's), and the digest of that library's code
(``contract.measuring``'s ``code``), so a checkout's edited copy of a release and the published one never share
a result. What measured it -- that code and the versions of the libraries a check measures with, the measuring
process's ``contract.measuring`` -- is kept with the result (``by``), and the result is served to a caller that
process measures for (``contract.measures_for``: one of other library versions is measured again, the new
result in the old one's place; a caller with no kernel, which names no library, is served whatever its code
measured), so who asks -- a command with no kernel, a script, a restarted engine that has heard from no
process yet -- never decides whether a kept result is found. Only a clean result is kept: never a
document that did not read, a refusal, or a family not measured. A document holds the
results of one version alone: a result of another version is dropped the moment one of the new version
is kept or asked for, so none outlives the document it describes. In memory the store is bounded by
``LIMIT`` results and ``BYTES`` of them (their JSON), the least recently used going first. A part of an
assembly left untouched by an edit is measured again with the rest: a check measures the document whole (its
findings, build volume and rules are the document's), so per-part reuse would be a second, finer key, not
this one.

**On disk** (``Disk``): the library's store of kept results (``cad.engine.checks``, whose **On disk** says it), in
the cache folder under each document's folder, which a check its caller measured fills too: a restarted engine,
and a caller, answer the same check of the same document from it.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections import OrderedDict
from typing import Any, Callable

__all__ = ["BYTES", "DISK_BYTES", "DISK_LIMIT", "LIMIT", "POOL", "Checks", "Disk", "Pool", "Withdrawn", "digest",
           "pool_size"]

# At most this many results kept in memory, and this many bytes of them (their JSON).
LIMIT = 128
BYTES = 64 * 2**20
# The results on disk, and a file's version as a check's key holds it, are the library's
# (``cad.engine.checks``): any process that measures a check keeps them there too.
from cad.engine.checks import DISK_BYTES, DISK_LIMIT, FORMAT, Disk, digest  # noqa: E402,F401


class Checks:
    def __init__(self, limit: int = LIMIT, budget: int = BYTES, folder: Callable[[], Any] | None = None) -> None:
        self.limit, self.budget = limit, budget
        self.lock = threading.Lock()
        # (document, check) -> (version, the result's JSON, the document id it is kept on disk under or None, and
        # what measured it), least recently used first.
        self.kept: "OrderedDict[tuple[str, str], tuple[str, str, str | None, Any]]" = OrderedDict()
        self.bytes = 0
        self.measured = 0
        self.reused = 0
        self.restored = 0
        self.read = 0
        self.waited = 0
        # The results on disk, in the engine's cache folder (``folder()``), or none.
        self.disk = Disk(folder) if folder is not None else None

    @staticmethod
    def key(check: dict[str, Any], release: str, code: Any = None) -> str:
        """The check's half of a key: what it asks, which library answers it and the digest of that library's
        code (``contract.measuring``'s ``code``) -- never its token, the caller's ``measures`` it carries, nor the
        libraries' versions, which the result is kept with (``by``) and served by (``get``'s ``serves``)."""
        from cad.engine.checks import key

        return key(check, release, code)

    def _drop(self, document: str, version: str | None = None) -> None:
        for held in [held for held, (kept, _text, _ident, _by) in self.kept.items()
                     if held[0] == document and (version is None or kept != version)]:
            self.bytes -= len(self.kept.pop(held)[1])

    def get(self, document: str, version: str, check: str, durable: tuple[str, str] | None = None,
            serves: Callable[[Any], bool] = lambda _by: True) -> dict[str, Any] | None:
        """The result kept of ``check`` of ``document`` at ``version`` whose measuring process measures for the
        caller (``serves(by)``), or None; results of any other version of it dropped. ``durable``: the document's
        id and the version of it that outlives the engine (the module's **On disk**), where a result is looked
        for when memory holds none, and taken into it."""
        with self.lock:
            self._drop(document, version)
            found = self.kept.get((document, check))
            if found is not None:
                self.kept.move_to_end((document, check))
                if not serves(found[3]):
                    return None  # measured with other libraries than the caller's: measured again, in its place
                self.reused += 1
                return json.loads(found[1])
        if durable is None or self.disk is None:
            return None
        kept = self.disk.get(durable[0], durable[1], check)
        if kept is None:
            return None
        result, by = kept
        self._memory(document, version, check, result, durable[0], by)
        if not serves(by):
            return None
        with self.lock:
            self.reused += 1
            self.restored += 1
        return result

    def keep(self, document: str, version: str, check: str, result: dict[str, Any],
             durable: tuple[str, str] | None = None, by: Any = None) -> None:
        """``result`` kept as ``check``'s of ``document`` at ``version``, measured ``by`` (the measuring process's
        ``contract.measuring``), the store held to its bounds; on disk too under ``durable`` (``get``'s), where
        one is given."""
        self._memory(document, version, check, result, durable[0] if durable is not None else None, by)
        if durable is not None and self.disk is not None:
            self.disk.keep(durable[0], durable[1], check, result, by)

    def _memory(self, document: str, version: str, check: str, result: dict[str, Any], ident: str | None,
                by: Any = None) -> None:
        text = json.dumps(result, separators=(",", ":"))
        with self.lock:
            if len(text) > self.budget:
                return
            self._drop(document, version)
            old = self.kept.pop((document, check), None)
            if old is not None:
                self.bytes -= len(old[1])
            self.kept[(document, check)] = (version, text, ident, by)
            self.bytes += len(text)
            while self.kept and (len(self.kept) > self.limit or self.bytes > self.budget):
                self.bytes -= len(self.kept.popitem(last=False)[1][1])

    def counted(self, read: bool = False) -> None:
        """One check measured in a process, kept or not; ``read``: it read its document, none held."""
        with self.lock:
            self.measured += 1
            self.read += int(read)

    def attached(self) -> None:
        """One check that waited for the same one running, measuring nothing."""
        with self.lock:
            self.waited += 1

    def status(self) -> dict[str, Any]:
        with self.lock:
            found = {"held": len(self.kept), "bytes": self.bytes, "measured": self.measured, "reused": self.reused,
                     "restored": self.restored, "read": self.read, "waited": self.waited}
        found["disk"] = None if self.disk is None else self.disk.status()
        return found


# --- the checks processes ---------------------------------------------------------------------------


# The most checks processes a pool holds by default (``pool_size``).
POOL = 4


def pool_size() -> tuple[int, str | None]:
    """How many checks processes measure at once, and the line said when ``CAD_ENGINE_CHECKS`` was held to its
    bounds: ``CAD_ENGINE_CHECKS`` (one to the machine's cores), else half the machine's cores, one at least and
    ``POOL`` at most -- a small pool, as each is a kernel process of its own."""
    cores = os.cpu_count() or 1
    given = os.environ.get("CAD_ENGINE_CHECKS", "").strip()
    if not given:
        return min(POOL, max(1, cores // 2)), None
    try:
        asked = int(given)
    except ValueError:
        size = min(POOL, max(1, cores // 2))
        return size, f"CAD_ENGINE_CHECKS={given!r} is no number: {size} checks processes"
    size = min(cores, max(1, asked))
    if size != asked:
        return size, f"CAD_ENGINE_CHECKS={asked} held to {size}: one at least, and at most this machine's {cores} cores"
    return size, None


# The key of the checks process of a pool's first slot; the others' are it and their number (``checks-2``).
SLOT = "checks"
# How often a check waiting for a slot asks whether it still waits (``Pool.take``'s ``gave_up``).
GAVE_UP_SECONDS = 0.2


class Withdrawn(Exception):
    """A check that stopped waiting for a slot (``Pool.take``'s ``gave_up``)."""


class Pool:
    """The checks processes (``services.CHECKS``): ``size`` slots, each a process of its own key, leased one
    check at a time (``take``, ``give``), so as many checks run at once as there are slots. A check takes a free
    slot whose process last measured its document (what it read is still held there: ``worker._file``,
    ``_document``), else a free slot whose process is alive, else a free slot whose process is to start -- where
    the engine's memory has room for one more of a checks process's size beside those being started, and the
    system is not under memory pressure; with no room, it waits for a busy one, as it does when every slot is busy,
    saying so once. While it can take no slot, for either reason, a check whose caller is still there asks its
    ``reap`` each time it wakes: a check whose callers have all gone gives up its slot, and the memory its process
    holds, to it (``checks_runner.Runner``). An idle process is started, held to the memory caps and shed by the
    supervisor as every service's is, retired for memory with the render processes; one measuring is held to its
    check's own limits by the runner.

    What measures in them (``known``, ``learn``: ``contract.measuring``'s code and libraries) is the base's: the
    server's own, read at each ask, where the engine's kernel environment is the server's; else what the latest
    checks process started since the base was made said in an answer -- unknown until one has, and again once the
    base is made again, which retires them all (``rebased``)."""

    def __init__(self, supervisor: Any, size: int, note: str | None = None) -> None:
        self.supervisor, self.size, self.note = supervisor, max(1, size), note
        self.lock = threading.Condition()
        self.busy: dict[str, float] = {}  # each slot measuring, since when (``time.time``)
        self.last: dict[str, str] = {}  # each slot's last document
        self.rss = 0.0  # the last resident memory a checks process said, in MiB (``size_of``)
        self.measures: dict[str, Any] | None = None  # the base's, as a checks process started since ``since`` said
        self.since = time.time()  # when the base was last made

    def known(self, said: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """What measures in a checks process started now: the server's own, read now (``contract.measure``: a
        checkout's edits included, its code hashed again only once a source file's size or time changed), where
        the engine's kernel environment is the server's; else the base's as a checks process started since it
        was last made said it (``said``: one such process's, kept), None until one has."""
        from cad.engine import places

        try:
            own = bool((places.kernel(make=False) or {}).get("own"))
        except Exception:  # noqa: BLE001 - no base to tell: nothing known
            own = False
        if own:
            from cad.engine.contract import measure

            return measure()
        with self.lock:
            if said is not None:
                self.measures = said
            return self.measures

    def learn(self, process: Any, answer: dict[str, Any]) -> None:
        """What measures in ``process``, as its answer to a check says it: the base's, once a process started
        since the base was last made says it; a process unlike the base as it is now (one started before it was
        made again) is retired as its check lets it go, so the next check starts a fresh one."""
        done = answer.get("done") if isinstance(answer, dict) else None
        if not isinstance(done, dict):
            return
        said = (done.get("checked") or {}).get("measures") if isinstance(done.get("checked"), dict) else done.get("measures")
        if not isinstance(said, dict):
            return
        current = self.known(said if getattr(process, "started", 0.0) >= self.since else None)
        if current is not None and said != current:
            self.supervisor.retire(process, "base")

    def rebased(self) -> None:
        """The base made again: what measures in it is unknown until a fresh checks process says, and every
        checks process of the base before it is retired -- an idle one now, a busy one as its check ends."""
        with self.lock:
            self.since, self.measures = time.time(), None
        for process in self.supervisor.processes("checks"):
            self.supervisor.retire(process, "base")

    def slots(self) -> list[str]:
        return [SLOT if number == 1 else f"{SLOT}-{number}" for number in range(1, self.size + 1)]

    def _free(self, document: str) -> str | None:
        """The slot a check of ``document`` takes now, or None (call with the lock held)."""
        free = [slot for slot in self.slots() if slot not in self.busy]
        if not free:
            return None
        live = {process.key: process for process in self.supervisor.processes("checks")
                if process.alive() and not process.retired}
        for slot in free:
            if slot in live and self.last.get(slot) == document:
                return slot
        for slot in free:
            if slot in live:
                return slot
        if self.busy and not self._room(live):
            return None
        return free[0]

    def size_of(self, live: dict[str, Any]) -> float:
        """A checks process's resident memory, as the engine knows it (MiB): the largest a live one said, else
        the last one any said (``rss``, kept after it is gone), else the standby's -- a kernel process with the
        kernel loaded and nothing built, what a fresh checks process is -- else the smallest a live worker said;
        0 when no kernel process has said its memory."""
        said = [float(process.rss) for process in live.values() if process.rss]
        if said:
            self.rss = max(said)
            return self.rss
        if self.rss:
            return self.rss
        spare = self.supervisor.standby("worker") if hasattr(self.supervisor, "standby") else None
        if spare is not None and spare.rss:
            return float(spare.rss)
        workers = [float(process.rss) for process in self.supervisor.processes("worker")
                   if process.rss and process.alive() and not process.retired]
        return min(workers, default=0.0)

    def _room(self, live: dict[str, Any]) -> bool:
        """Whether the engine's memory has room for another checks process beside those being started (a busy
        slot whose process is not live yet), each of a checks process's size (``size_of``)."""
        if self.supervisor.pressed():
            return False
        cap = self.supervisor.memory()
        if cap is None:
            return True
        starting = sum(1 for slot in self.busy if slot not in live)
        return self.supervisor.resident() + self.size_of(live) * (starting + 1) <= cap

    def take(self, document: str, gave_up: Callable[[], bool] | None = None,
             waiting: Callable[[str], None] | None = None, reap: Callable[[], None] | None = None,
             defer: Callable[[], bool] | None = None) -> str:
        """A slot for a check of ``document``, waiting for one as long as it takes; ``waiting`` told once, at
        once, what it waits for. ``gave_up``, asked while it waits: true, it waits no more (``Withdrawn``).
        ``reap``, called each time it wakes with no slot to take -- every one busy, or no room in the engine's
        memory for another process: an abandoned check's process killed, its slot and its memory made free.
        ``defer``, asked before it takes a free slot: true (its callers have gone, and a check someone waits for
        waits too), it leaves the slot to that one and waits on."""
        told = False
        while True:
            deferring = defer is not None and defer()
            with self.lock:
                slot = None if deferring else self._free(document)
                if slot is not None:
                    self.busy[slot] = time.time()
                    self.last[slot] = document
                    return slot
                if gave_up is not None and gave_up():
                    raise Withdrawn
                full = len(self.busy) >= self.size
                said = None
                if not told and waiting is not None:
                    ago = max(0.0, time.time() - min(self.busy.values(), default=time.time()))
                    said = (f"waiting for another manufacturing check, started {ago:.0f} s ago: "
                            + (f"the {self.size} checks processes are all busy" if full else
                               "the engine's memory has no room for another checks process"))
            if said is not None:
                told = True
                assert waiting is not None
                waiting(said)
            if reap is not None and not deferring:
                # No slot it can take -- every one busy, or the memory has no room for another process: an abandoned
                # check's process frees both.
                reap()
            with self.lock:
                if deferring or self._free(document) is None:
                    self.lock.wait(GAVE_UP_SECONDS)

    def give(self, slot: str) -> None:
        """A slot free again."""
        with self.lock:
            self.busy.pop(slot, None)
            self.lock.notify_all()

    def status(self) -> dict[str, Any]:
        with self.lock:
            busy = dict(self.busy)
        processes = [{"slot": process.key, "pid": process.pid, "alive": process.alive() and not process.retired,
                      "rssMb": None if process.rss is None else round(process.rss), "busy": process.key in busy}
                     for process in self.supervisor.processes("checks")]
        return {"size": self.size, "busy": len(busy), "processes": processes,
                **({"note": self.note} if self.note else {})}
