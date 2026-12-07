"""A check of a document's file, measured by its document's reader's kernel process or by the process that asks it,
and the results kept on disk, so the same check of an unchanged file measures nothing (``Disk``).

**Measured by its reader, else its caller.** A manufacturing check or an interference check of a STEP or an ``.xbf``
(``api.check``) is measured by the kernel process of the document's reader (``readers.kernel``, ``kernel_child``),
warm and holding the file's version it last read; where no reader can be had, in a process its caller starts
(``manufacturing._watched``). Either is held to a check's limits from outside and reads the file with the kernel and
measures it in memory (``measure``): in the caller's own Python where it holds the kernel, else the Python of an
environment that does (``api.KERNEL``: for the ``cad`` command, the installation's base). A check of a new version
measures the whole document: no part's result is kept from one version to the next.

**On disk** (``Disk``): each clean result is written in the cache folder, under its document's folder there as
every view derived from a document is (``<cache>/documents/<id>/checks/``: the file's id, ``ids.file_id``), beside
the file's note, and the same check of the same bytes is answered from it by any process, of any caller. A result
is kept under its document's version, the digest of the file's bytes (``digest``), and the check itself
(``key``): the document type, the process, the resolved options, the candidates flag and, with no process, the
options given, the release of the library that measured it and the digest of that library's code
(``contract.measuring``'s ``code``), so a checkout's edited copy of a release and the published one never share a
result. What measured it -- that code and the versions of the libraries a check measures with, the measuring
process's ``contract.measuring`` -- is kept with the result (``by``), and the result is served to a caller that
process measures for (``contract.measures_for``: one of other library versions is measured again, the new result
in the old one's place; a caller with no kernel, which names no library, is served whatever its code measured).
Only a clean result is kept: never a document that did not read, a refusal, or a family not measured.

A file's name is the digest of that version and of the check; it holds both, the result and what measured it.
Each is written whole, a document keeps one version's (a result of another version is removed as one of the new
is written), and the whole store is held to ``DISK_LIMIT`` results and ``DISK_BYTES``, the least recently used
(by its time on disk, set again by each read) going first. One that does not read -- not JSON, not the shape
written, another version's or check's under its name -- is removed, never served, and a document's ``checks/``
folder left empty goes with its last. The files are listed once, at the store's first use in a process (the
half-written ones a stopped writer left, ``*.json.*.tmp``, swept then); one found gone since -- its folder wiped
-- leaves the list as it is asked for. A cache folder that cannot be written keeps nothing on disk: each result
kept tries its own write, and nothing is remembered of the failure. Several processes share the folder: each
writes whole and reads what is there, and a result two of them measured at once is the same result.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Callable

__all__ = ["DISK_BYTES", "DISK_LIMIT", "DOCUMENTS", "FORMAT", "STOPPED", "Disk", "clean", "digest", "disk", "key",
           "measure", "stopped"]

# At most this many results kept on disk, and this many bytes of them.
DISK_LIMIT = 1024
DISK_BYTES = 256 * 2**20
# The format of a result's file on disk: another is a file that does not read.
FORMAT = 1
# The cache folder's folder of what is derived of each document, by its id (the server's library's notes beside).
DOCUMENTS = "documents"
#: What a caller is told of a check stopped, or lost, by the reason it is not checked for: the process that measured
#: it -- its own (``cad._internal.manufacturing._watched``) or its document's reader's (``kernel_child``) -- held to a
#: check's limits from outside.
STOPPED = {
    "over_time": "the manufacturing check was stopped after {seconds:.0f} s, over a check's time limit of "
                 "{limit:g} s: nothing was measured. Check a smaller part or fewer samples, or raise the limit "
                 "(CAD_CHECK_SECONDS, in this environment; 0 for none)",
    "over_memory": "the manufacturing check was stopped with its process at {resident:.0f} MB, over a check's "
                   "memory limit of {limit:.0f} MB: nothing was measured. The part may be too large to check on "
                   "this machine; check a smaller part, or raise the limit (CAD_CHECK_RSS_MB, in this "
                   "environment; 0 for none)",
    "process_lost": "the process measuring the manufacturing check exited ({code}) before it answered{why}: "
                    "nothing was measured",
}


def stopped(reason: str, **said: Any) -> dict[str, Any]:
    """A check not measured for ``reason`` (``STOPPED``), as a check answers it: ``{"unmeasured": {"code",
    "message"}}``."""
    if reason == "process_lost":
        killed = said.pop("killed", False)
        said.setdefault("why", " (killed by the system, usually for memory -- the part may be too large to check on "
                               "this machine)" if killed else "")
    return {"unmeasured": {"code": reason, "message": STOPPED[reason].format(**said)}}


def digest(path: Path | str) -> str | None:
    """A file's version as a check's key holds it: the digest of its bytes; None when it does not read (a file a build
    is renaming over at that moment is read once the rename is done: ``atomic_replace.open_read``)."""
    from cad._engine.atomic_replace import open_read

    found = hashlib.blake2b(digest_size=20)
    try:
        with open_read(path) as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                found.update(block)
    except OSError:
        return None
    return found.hexdigest()


def key(check: dict[str, Any], release: str, code: Any = None) -> str:
    """The check's half of a key: what it asks, which library answers it and the digest of that library's code
    (``contract.measuring``'s ``code``) -- never a token, nor the caller's ``measures``, nor the libraries'
    versions, which the result is kept with (``by``) and served by (``Disk.get``'s caller)."""
    asked = {name: value for name, value in check.items() if name not in ("token", "measures")}
    return json.dumps({"check": asked, "release": release, "code": code}, sort_keys=True, separators=(",", ":"))


class _Place:
    """A folder of the cache, its files written whole (beside their target, then renamed over it)."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)

    def path(self, inside: str) -> Path:
        if Path(inside).is_absolute() or ".." in Path(inside).parts:
            raise ValueError(f"{inside} is not a path inside the cache folder")
        return self.root / inside

    def write(self, inside: str, data: bytes) -> Path:
        from cad._engine.atomic_replace import replace_atomic

        target = self.path(inside)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f"{target.name}.{os.getpid()}.{os.urandom(4).hex()}.tmp")
        try:
            temporary.write_bytes(data)
            replace_atomic(temporary, target)
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
        return target

    def read(self, inside: str) -> bytes | None:
        try:
            return self.path(inside).read_bytes()
        except OSError:
            return None

    def remove(self, inside: str) -> None:
        target = self.path(inside)
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target, ignore_errors=True)
            return
        try:
            target.unlink()
        except FileNotFoundError:
            pass

    def names(self, inside: str) -> list[str]:
        try:
            return sorted(os.listdir(self.path(inside)))
        except OSError:
            return []


def _place(held: Any) -> Any:
    """What ``Disk``'s folder gives, as a place: a path (``_Place``), or a folder object of the same five methods
    (``path``, ``write``, ``read``, ``remove``, ``names``) as it is."""
    if held is None:
        return None
    if isinstance(held, (str, os.PathLike)):
        return _Place(held)
    if all(callable(getattr(held, name, None)) for name in ("path", "write", "read", "remove", "names")):
        return held
    root = getattr(held, "root", None)
    return _Place(root) if root is not None else None


class Disk:
    """The kept results on disk (the module's **On disk**), in ``folder()``'s ``documents/``: the cache folder (a
    path, or an object naming its ``root``); None: nothing is kept on disk."""

    def __init__(self, folder: Callable[[], Any], limit: int = DISK_LIMIT, budget: int = DISK_BYTES) -> None:
        self.folder, self.limit, self.budget = folder, limit, budget
        self.lock = threading.Lock()
        # Each result's file, by its place in the cache folder: its size and its time, listed at the first use
        # of a cache folder (``root``: the one listed).
        self.index: dict[str, tuple[int, float]] | None = None
        self.root: Any = None
        self.bytes = 0

    @staticmethod
    def _name(version: str, check: str) -> tuple[str, str]:
        found = [hashlib.blake2b(text.encode("utf-8"), digest_size=10).hexdigest() for text in (version, check)]
        return found[0], f"{found[0]}-{found[1]}.json"

    @staticmethod
    def _inside(ident: str, name: str = "") -> str:
        from cad._engine.ids import is_id

        if not is_id(ident):
            raise ValueError(f"{ident!r} is not a document id")
        return f"{DOCUMENTS}/{ident}/checks" + (f"/{name}" if name else "")

    def _indexed(self, held: _Place) -> dict[str, tuple[int, float]]:
        """The index (call with the lock held): every result's file, listed and stated once per cache folder,
        nothing read, the half-written files there swept."""
        if self.index is not None and held.root == self.root:
            return self.index
        from cad._engine.ids import is_id

        self.index, self.bytes, self.root = {}, 0, held.root
        for ident in held.names(DOCUMENTS):
            if not is_id(ident):
                continue
            for name in held.names(self._inside(ident)):
                inside = self._inside(ident, name)
                if ".json." in name and name.endswith(".tmp"):
                    try:
                        held.remove(inside)  # a write a stopped writer left half done
                    except OSError:
                        pass
                    continue
                if not name.endswith(".json"):
                    continue
                try:
                    stat = held.path(inside).stat()
                except OSError:
                    continue
                self.index[inside] = (stat.st_size, stat.st_mtime)
                self.bytes += stat.st_size
        return self.index

    def _remove(self, held: _Place, inside: str) -> None:
        try:
            held.remove(inside)
        except OSError:
            pass
        self._remove_entry(inside)
        try:
            os.rmdir(held.path(inside.rsplit("/", 1)[0]))  # the document's ``checks/``, gone with its last result
        except (OSError, ValueError):
            pass  # not empty, or gone already

    def _remove_entry(self, inside: str) -> None:
        found = (self.index or {}).pop(inside, None)
        if found is not None:
            self.bytes -= found[0]

    def get(self, ident: str, version: str, check: str) -> tuple[dict[str, Any], Any] | None:
        """The result kept on disk of ``check`` of document ``ident`` at ``version`` and what measured it
        (``by``), or None; a file that does not read as one is removed, and one gone leaves the index."""
        held = _place(self.folder())
        if held is None:
            return None
        _prefix, name = self._name(version, check)
        inside = self._inside(ident, name)
        with self.lock:
            data = held.read(inside)
            if data is None:
                self._remove_entry(inside)  # gone with its folder since it was listed
                return None
            try:
                found = json.loads(data.decode("utf-8"))
                good = (isinstance(found, dict) and found.get("format") == FORMAT and found.get("version") == version
                        and found.get("check") == check and isinstance(found.get("result"), dict)
                        and isinstance(found.get("by"), dict))
            except (UnicodeDecodeError, ValueError):
                good = False
            if not good:
                self._indexed(held)
                self._remove(held, inside)  # never served: the next check measures and writes it again
                return None
            now = time.time()
            try:
                os.utime(held.path(inside), (now, now))  # read: the most recently used
            except OSError:
                pass
            index = self._indexed(held)
            if inside in index:
                index[inside] = (index[inside][0], now)
            return found["result"], found["by"]

    def keep(self, ident: str, version: str, check: str, result: dict[str, Any], by: Any = None) -> None:
        """``result`` written as ``check``'s of document ``ident`` at ``version``, measured ``by``, whole; the
        document's results of any other version removed, the store held to its bounds. A folder that cannot be
        written keeps nothing."""
        held = _place(self.folder())
        if held is None:
            return
        prefix, name = self._name(version, check)
        data = json.dumps({"format": FORMAT, "version": version, "check": check, "result": result,
                           "by": by if isinstance(by, dict) else {}}, separators=(",", ":")).encode("utf-8")
        if len(data) > self.budget:
            return
        inside = self._inside(ident, name)
        with self.lock:
            index = self._indexed(held)
            for other in held.names(self._inside(ident)):
                if other.endswith(".json") and not other.startswith(f"{prefix}-"):
                    self._remove(held, self._inside(ident, other))
            try:
                held.write(inside, data)
            except OSError:
                return
            self._remove_entry(inside)
            index[inside] = (len(data), time.time())
            self.bytes += len(data)
            while index and (len(index) > self.limit or self.bytes > self.budget):
                self._remove(held, min(index, key=lambda place: index[place][1]))

    def status(self) -> dict[str, Any]:
        with self.lock:
            return {"held": None if self.index is None else len(self.index), "bytes": self.bytes}


def _cache() -> Path | None:
    from cad._state.places import cache_dir

    try:
        return cache_dir()
    except OSError:
        return None


def clean(checked: dict[str, Any]) -> bool:
    """Whether a check's answer is a result to keep: one fully measured -- never a document that did not read,
    a refusal, or a family not measured, which the next check may measure."""
    report = (checked.get("measured") or {}).get("report")
    return isinstance(report, dict) and not report.get("partial") and not report.get("partial_sections")


_DISK: list[Disk] = []


def disk() -> Disk:
    """This process's store of kept results, in the cache folder (``places.cache_dir``)."""
    if not _DISK:
        _DISK.append(Disk(_cache))
    return _DISK[0]


def measure(path: str, check: dict[str, Any]) -> dict[str, Any]:
    """``check`` of the STEP or the ``.xbf`` at ``path``, measured in this process, which holds the kernel: the file
    read (``document.load``: the version this process holds where the file's bytes are the ones it read), then
    checked in memory by its family's integration (an interference check's,
    ``registry.interference_check``; else a manufacturing one's, ``registry.manufacturing_check``). Plain data: the
    integration's answer (``{"measured"}``, ``{"unmeasured"}`` or ``{"refused"}``) with the digest of the bytes it
    measured (``digest``) and what measures here (``by``: ``contract.measuring``) -- or, where the bytes changed
    while they were read, ``changed`` and nothing measured: no version of the file is what was read. A file of the
    format before that its read converted in place (``document.opened``) is measured as the bytes its read wrote."""
    from cad._engine import document, export
    from cad._engine.contract import measuring
    from cad._engine.ids import stamp
    from cad.registry import interference_check, manufacturing_check

    where = Path(path)
    before = digest(where)
    try:
        loaded = document.load(where, before)
        source = export.Source.from_loaded(loaded)
    except Exception as error:  # noqa: BLE001 - a document that does not read is the check's answer
        return {"unmeasured": {"code": "document_unreadable", "message": f"failed to read {os.path.abspath(where)}: {error}"},
                "digest": before, "by": measuring()}
    after = digest(where)
    if after != before and loaded.converted is not None:
        try:
            found = where.stat()
        except OSError:
            found = None
        if found is not None and (stamp(found), found.st_size) == loaded.version:
            before = loaded.digest = after  # the bytes it wrote, which it holds
    if before is None or after != before:
        return {"changed": True, "digest": None, "by": measuring()}
    measurer = interference_check() if check.get("process") == "interference" else manufacturing_check()
    return {**measurer.held(source, check, where.name), "digest": before, "by": measuring()}
