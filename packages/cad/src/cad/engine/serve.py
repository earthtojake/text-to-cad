"""The engine's documents: held in memory for the engine's own reads, by id, and what a page waits on.

A page reads a kernel document's bytes itself (an ``.xbf``'s or a STEP's file, a preview's ``.xbf``,
``cad_server.viewer``'s ``source``) and derives what it draws from them; what it asks of this module is the
document's version, which it waits on (``wait``), and the look's environment image. The engine's own clients -- ``cad inspect``
through the daemon's door (``read``), a snapshot, an export's check -- read the document here, where it is held
(``Served``) and measured. In this module's own vocabulary: ``GET /api/docs`` lists the documents served, each by
its id (``ids.file_id``: a file's, and so a model's, its ``.xbf``'s, by which every map here is keyed);
``GET /api/doc/<id>`` is one document's structure (``document.Loaded.structure``): its parts with their names,
keys, colours, materials and element names, its instances with world matrices, its tree, and its version, and
for each part already meshed (a snapshot's) the faces its mesher left without triangles (``unmeshed``) with
``BRepCheck``'s verdict on each (``unmeshedCheck``);
``GET /api/doc/<id>/version?after=V&progress=N&wait=S`` answers ``{"version",
"building", "failed", "progress", "parameters"}`` once the version is not ``V``, or the count ``progress`` is
not ``N`` (without ``progress=``, the version alone is waited on), or after ``S`` seconds, with nothing read
(``version_of``): ``building`` is the last progress frame of the build of a model's document now
(``progress.py``; null when none is, and always for a file, which names no model), ``failed`` the last build
of it that failed (``{"model", "error", "progress"}``: its error and where it was; null once one succeeds or
another begins), ``progress`` a count that moves whenever either does (``building``, ``built``), which the
page sends back to wait for the next, and ``parameters`` what only the live worker that built that version
knows of the parameters its document records (``live_parameters``);
``GET /api/doc/<id>/part/<key>/face|edge|vertex/<ordinal>`` is what the kernel measures
of that element, now (cad-occt's, ``_topology_fact``), and, of a model's document, ``made_by``: the
element's name, the feature that made it, its operation, and the function, file and line of
that feature's call, asked of the worker that built the document (``provenance``) -- never read
from a file, so a document served cold, with no live worker that built it, answers null; a file's
answers no ``made_by``, since a file names no model, whichever model's run wrote it;
``GET /api/doc/<id>/volumes[?keys=K,...]`` is every part's facts as a whole (or those named), by key -- its
volume in cubic millimetres, what its mass is weighed from, its solids and its box in its own frame
(cad-occt's ``vc_measure``) -- each measured once and kept by its geometry key (``FactCache``), a document's parts
measured together in batches (``Server.measure``). The structure carries the document's mechanism as
``kinematics`` (``mechanism.block``). ``GET /api/v1/look/environment`` is the image the environment of
the look the regular display modes draw a document in (``render/look.py``) is, at the path the record
names, the engine's API's own: a page holds the record itself, and a page with no copy of the image reads it here. The server binds no listener of its own: these routes are answered in
process (``route``), and the page's (the version, the look) reached over HTTP only through the daemon's
listener, which relays them.

**A file follows its disk.** A file is read when the engine's own reads first ask for it (``document``;
known by its id, ``add``, nothing is read), and again whenever its modification time or size is not what was
read: they are compared each time the document is asked for. A page waiting on its version compares them twice a
second (``_wait``) and reads nothing. That is all that moves a file's version: whatever program wrote the file -- a model's run writing the xbf it
declares among them -- nothing is sent of it, and a file names no model. A part whose geometry
key the new version shares with the old keeps its tessellation (one cache, by key).

**A STEP is read in a reader process, held by its bytes.** OCCT's XCAF reader works in many
times the memory of what it makes and its allocator keeps most of it, so the server never
parses a ``.step``/``.stp`` itself: a reader process of its own does (``_read_foreign``, cad-occt's read of the
file's bytes, as every read of a pool's process is: the section below the pools; one
read per process, the next one started and warm meanwhile) and answers the structure and each
part's shape bytes, which are all the server keeps. Reads asked while one is under way (a board's
part models, many small files at once) are read beside it, by at most ``READERS - 1`` helper
processes, each of which reads up to ``HELPER_READS`` files before it goes (a warm reader parses a
small file in a tenth of the time a fresh one takes to start): only files of at most
``HELPER_BYTES`` (what a parse leaves in a helper's memory stays small), never under memory
pressure, and the helpers go once no read has been under way for ``HELPERS_LINGER`` seconds; a
larger file waits for the one reader, as every read did before. The read is held by the file's bytes
(``FOREIGN_HELD`` of them): the same bytes served again -- the file touched, copied, or put
back -- are not parsed again while the server lives, and their parts' keys (and so their
meshes) are the same. A STEP is read outside the server's lock, so every other document is
served meanwhile; one rewritten while it is served is read again in the background, and an
inspection that does not wait for it keeps the old version until the new one is in. A page reads a STEP's
bytes itself (``cad_server.viewer``'s ``source``): opening one for a page reads nothing here. Its structure says how long the parse
took and which process made it (``read``). While a page's first open of a STEP runs, its import
says where it is on the build's own channel (``importing``, read by ``build_of`` and the
version route): progress events of kind ``import`` (``progress.py``) -- ``read`` while the reader
parses the file, its detail the file and its size, then ``collect`` with ``done`` of ``total`` as
the parts' shapes are collected (the reader writes its counts to a file the server reads while it
waits) -- and nothing once the document is in, or what failed.

**A DXF's still draws what cad-occt reads of it, read in a reader process too** (``drawing``,
``_read_drawing``): by the reader, or by a helper beside a read under way, by the same rules as a STEP's
read; its answer is the drawing's JSON (``vc_drawing``) and the file's state, handed to what draws it
(``render/drawing.py``), and nothing of it is held here.

Meshing runs off the request's thread (``Mesher``), for a snapshot (``mesh_all``) and a part's
``unmeshed`` faces: by default on a pool of processes started as an inspection's facts or a snapshot need
them (never by a build alone, nor by a page, which meshes in itself), and kept warm, each handed one part's
shape bytes, which it meshes with cad-occt (``_meshed``); or ``inline`` (``CAD_ENGINE_MESH=inline``, a kernel
process's own server), one part after another on one thread, each spread over the kernel's own threads. A
document's parts go to the pool largest first, by their shape bytes (of face count, bounding diagonal and bytes, the
bytes predicted a part's mesh time best), each meshed on one thread of its process: a whole document's wall is set
by its largest part, which the kernel's face parallelism, measured, moved within the noise. The pool takes its jobs
from two queues
(``Mesher.run``): facts (inspection measurements, picked elements, and an inspected document's measurement
after its next build) before every mesh still waiting.
"""

from __future__ import annotations

import collections
import concurrent.futures
import hashlib
import itertools
import json
import math
import os
import re
import sys
import tempfile
import threading
import time
import weakref
from collections import OrderedDict
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlparse

from cad.engine.atomic_replace import replace_atomic
from cad.engine.render.look import LOOK
from cad.engine.said import plain

__all__ = ["FactCache", "MeshCache", "NotHeld", "Pressure", "Served", "Server", "memory_budget"]

from cad.engine.addresses import document_id, key as document_key
from cad.engine.ids import canonical, file_id, is_id, stamp

# How long a version request waits for a new version at most, in seconds.
WAIT_LIMIT = 60.0
# A page remains connected between successive version reads, including a suspended poll.
LIVE = 90.0
# How long a browser opened on a document's page counts as showing it before the page reads it.
PAGE_OPENING = 30.0
# A file this engine did not write, read by a reader process (the module docstring).
FOREIGN = (".step", ".stp")
# How many STEP reads are held by their bytes: a read a served document holds stays in memory
# with it whatever this says; past it, the least recently served read goes.
FOREIGN_HELD = 8
# Reads at once (the module docstring): the reader and its helpers, at most four and never all of
# the machine's cores; the largest file a helper reads, how many it reads before it goes, and how
# long the helpers stay once no read is under way.
READERS = max(1, min(4, (getattr(os, "process_cpu_count", os.cpu_count)() or 2) - 1))
HELPER_BYTES = 8 << 20
HELPER_READS = 16
HELPERS_LINGER = 10.0


class MeshCache:
    """Part tessellations in memory, by geometry key; with each, the faces its mesher left
    without triangles and why. On its own (a worker's, a render process's) the least recently
    used is dropped past ``cap`` bytes. The daemon's server holds it under its one memory budget
    instead (``cap`` None, ``Server.trim``), told of every buffer put (``grown``)."""

    def __init__(self, cap: int | None = 2 << 30) -> None:
        self.cap = cap
        self.items: "OrderedDict[str, bytes]" = OrderedDict()
        self.notes: dict[str, dict[int, str]] = {}
        self.size = 0
        self.lock = threading.Lock()
        self.pending: dict[str, concurrent.futures.Future] = {}
        self.grown: Callable[[], None] | None = None

    def get(self, key: str) -> bytes | None:
        with self.lock:
            found = self.items.get(key)
            if found is not None:
                self.items.move_to_end(key)
            return found

    def keys(self) -> list[str]:
        with self.lock:
            return list(self.items)

    def unmeshed(self, key: str) -> dict[int, str] | None:
        """The faces of a held part its mesher left without triangles, by ordinal: their
        ``BRepCheck`` verdicts. None for a part not held."""
        with self.lock:
            return self.notes.get(key) if key in self.items else None

    def drop(self, keys: Any) -> None:
        """Forget these parts' tessellations (``POST .../mesh?drop=1``: mesh them again)."""
        with self.lock:
            for key in keys:
                found = self.items.pop(key, None)
                self.notes.pop(key, None)
                if found is not None:
                    self.size -= len(found)

    def put(self, key: str, data: bytes, unmeshed: dict[int, str] | None = None) -> None:
        with self.lock:
            if key in self.items:
                self.items.move_to_end(key)
                return
            self.items[key] = data
            self.notes[key] = dict(unmeshed or {})
            self.size += len(data)
            while self.cap is not None and self.size > self.cap and len(self.items) > 1:
                old, dropped = self.items.popitem(last=False)
                self.notes.pop(old, None)
                self.size -= len(dropped)
        grown = self.grown
        if grown is not None:
            grown()

    def oldest(self) -> list[str]:
        """The keys held, the least recently used first."""
        with self.lock:
            return list(self.items)

    def evict(self, key: str) -> int:
        """Forget one part's tessellation: the bytes it held."""
        with self.lock:
            found = self.items.pop(key, None)
            self.notes.pop(key, None)
            if found is None:
                return 0
            self.size -= len(found)
            return len(found)


# The process's one mesh cache: the daemon's server serves from it, and in a worker a
# build's exports and a snapshot it draws take a part's buffer from it.
MESHES = MeshCache()

# A document's parts measured as one batch takes about this many of their shape bytes (``Server.measure``):
# a light document is one job, a heavy one is spread over the pool (the bytes predict a part's time best).
FACT_BYTES = 1 << 20
# How many batches a document's facts take at most while no snapshot has warmed the pool: each starts a
# process, and each holds a kernel's memory for as long as the engine runs -- an inspection starts these few,
# never the whole pool.
FACT_PROCESSES_COLD = 2
# How often a build's documents waiting to be measured ask whether its worker has settled (``measure_later``).
MEASURE_POLL = 0.1


class FactCache:
    """What the kernel measures of each part as a whole, by geometry key (cad-occt's ``vc_measure``: its volume, how many
    solids it has, its box in its own frame; plain numbers, ``Server.facts``). Each is made once by the pool and
    shared by every document and version that holds
    the part, as its tessellation is. Held under the daemon's one memory budget (``size``, each entry
    counted as its JSON) and evicted with the tessellations (``Server.trim``): it is made again when
    asked."""

    def __init__(self) -> None:
        self.items: "OrderedDict[str, Any]" = OrderedDict()
        self.sizes: dict[str, int] = {}
        self.size = 0
        self.lock = threading.Lock()
        self.pending: dict[str, concurrent.futures.Future] = {}  # each key being made now

    def get(self, key: str) -> Any:
        with self.lock:
            found = self.items.get(key)
            if found is not None:
                self.items.move_to_end(key)
            return found

    def put(self, key: str, facts: Any) -> None:
        with self.lock:
            self._put(key, facts)

    def _put(self, key: str, facts: Any) -> None:
        if key in self.items:
            self.items.move_to_end(key)
            return
        self.items[key] = facts
        self.sizes[key] = len(key) + (len(facts) if isinstance(facts, bytes) else
                                      len(json.dumps(facts, separators=(",", ":"))))
        self.size += self.sizes[key]

    def oldest(self) -> list[str]:
        """The keys held, the least recently used first."""
        with self.lock:
            return list(self.items)

    def evict(self, key: str) -> int:
        """Forget one part's facts: the bytes they were counted as."""
        with self.lock:
            if self.items.pop(key, None) is None:
                return 0
            size = self.sizes.pop(key, 0)
            self.size -= size
            return size


def _batches(parts: list[tuple[str, bytes]], most: int) -> list[list[tuple[str, bytes]]]:
    """Parts (``(key, shape bytes)``) in batches of about ``FACT_BYTES`` each, at most ``most`` of them,
    the largest dealt first to the lightest batch."""
    total = sum(len(data) for _key, data in parts)
    count = max(1, min(most, len(parts), -(-total // FACT_BYTES)))
    batches: list[list[tuple[str, bytes]]] = [[] for _ in range(count)]
    sizes = [0] * count
    for key, data in sorted(parts, key=lambda part: -len(part[1])):
        at = sizes.index(min(sizes))
        batches[at].append((key, data))
        sizes[at] += len(data)
    return [batch for batch in batches if batch]


# --- the memory budget ---------------------------------------------------------------------
#
# Everything the daemon holds -- every served document's structure, shape bytes and data, and
# the tessellations -- is held under one budget (the engine's **Document lifetime**). Past it,
# what is held is evicted down to ``TRIM`` of it; on the operating system's memory-pressure
# signal, down to the low-water mark, ``LOW_WATER`` of it.

TRIM = 0.8
LOW_WATER = 0.5
# How often the pressure signal is asked, in seconds.
PRESSURE_PERIOD = 2.0


def _cgroup_limit() -> int | None:
    """The memory limit of this process's cgroup (v2), in bytes; None where it has none."""
    try:
        with open("/proc/self/cgroup", encoding="utf-8") as handle:
            group = next((line.split(":", 2)[2].strip() for line in handle if line.startswith("0::")), None)
        if group is None:
            return None
        with open(f"/sys/fs/cgroup{group}/memory.max", encoding="utf-8") as handle:
            text = handle.read().strip()
    except (OSError, IndexError):
        return None
    return int(text) if text.isdigit() else None


def memory_budget() -> int:
    """The daemon's memory budget, in bytes: ``CAD_ENGINE_MEMORY_MB``, else a quarter of the
    machine's physical memory (of its cgroup's limit, when that is less), else 4 GiB where neither
    can be read."""
    try:
        given = float(os.environ.get("CAD_ENGINE_MEMORY_MB", "").strip() or 0)
    except ValueError:
        given = 0.0
    if given > 0:
        return int(given * 2**20)
    from cad.engine.worker import _physical_mb

    physical = _physical_mb()
    total = None if physical is None else int(physical * 2**20)
    limit = _cgroup_limit() if sys.platform.startswith("linux") else None
    if limit is not None:
        total = limit if total is None else min(total, limit)
    return total // 4 if total else 4 << 30


class Pressure:
    """The operating system's memory-pressure signal, polled (``under``): macOS's
    ``kern.memorystatus_vm_pressure_level`` (``sysctlbyname``: 1 normal, 2 warning, 4 critical),
    Windows' low-memory resource notification (``CreateMemoryResourceNotification``, asked with
    ``QueryMemoryResourceNotification``) or the system's commit nearly spent (``GlobalMemoryStatusEx``:
    less than ``COMMIT_HEADROOM`` of the commit limit left), Linux's pressure stall information (the
    cgroup's ``memory.pressure``, else ``/proc/pressure/memory``: ``some avg10`` past ``PSI_SOME``).
    None of them anywhere else, or unreadable: never under pressure, and the budget alone applies.
    ``simulate`` is the test hook: it answers in place of the system's signal and wakes the poller.
    ``CAD_ENGINE_PRESSURE`` is its form for a daemon in another process (``from_environment``):
    ``0`` never under pressure, ``1`` always, unset measured; any other value is refused."""

    PSI_SOME = 10.0
    # Windows: the share of the system's commit limit left below which it is under pressure. The
    # physical-memory notification misses a system out of commit while RAM is free (an idle worker's
    # pages written out still hold their commit), and there an allocation fails rather than waits.
    COMMIT_HEADROOM = 0.1
    ENVIRONMENT = "CAD_ENGINE_PRESSURE"

    def __init__(self) -> None:
        self.simulated: bool | None = None
        self.wake = threading.Event()
        self._windows: Any = None

    def simulate(self, under: bool | None) -> None:
        self.simulated = under
        self.wake.set()

    @classmethod
    def from_environment(cls, environ: Any = None) -> "Pressure":
        """A daemon's signal: ``simulate``d as ``CAD_ENGINE_PRESSURE`` says (``override``)."""
        found = cls()
        found.simulate(cls.override(os.environ if environ is None else environ))
        return found

    @classmethod
    def override(cls, environ: Any) -> bool | None:
        """``CAD_ENGINE_PRESSURE``'s answer: False for ``0``, True for ``1``, None (measured) unset
        or empty. ``ValueError``, in one line, for anything else."""
        text = (environ.get(cls.ENVIRONMENT) or "").strip()
        if text in ("", "0", "1"):
            return None if not text else text == "1"
        raise ValueError(f"{cls.ENVIRONMENT} is {text!r}: 0 (never under memory pressure), 1 (always), or unset "
                         "(measured)")

    def under(self) -> bool:
        if self.simulated is not None:
            return self.simulated
        try:
            if sys.platform == "darwin":
                return self._darwin()
            if os.name == "nt":
                return self._windows_low()
            if sys.platform.startswith("linux"):
                return self._linux()
        except (AttributeError, OSError, ValueError):
            return False
        return False

    @staticmethod
    def _darwin() -> bool:
        import ctypes

        system = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
        level, length = ctypes.c_int(0), ctypes.c_size_t(ctypes.sizeof(ctypes.c_int))
        if system.sysctlbyname(b"kern.memorystatus_vm_pressure_level", ctypes.byref(level), ctypes.byref(length),
                               None, 0) != 0:
            return False
        return level.value >= 2

    def _windows_low(self) -> bool:
        import ctypes
        from ctypes import wintypes

        from cad.engine.worker import _memory_status

        kernel = ctypes.windll.kernel32
        if self._windows is None:
            kernel.CreateMemoryResourceNotification.argtypes = [ctypes.c_int]
            kernel.CreateMemoryResourceNotification.restype = wintypes.HANDLE
            kernel.QueryMemoryResourceNotification.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
            kernel.QueryMemoryResourceNotification.restype = wintypes.BOOL
            self._windows = kernel.CreateMemoryResourceNotification(0) or False  # LowMemoryResourceNotification
        if self._windows:
            state = wintypes.BOOL(0)
            if kernel.QueryMemoryResourceNotification(self._windows, ctypes.byref(state)) and state.value:
                return True
        try:
            status = _memory_status()
        except Exception:  # noqa: BLE001 - a commit that cannot be read is no pressure
            return False
        return (status is not None and status.ullTotalPageFile > 0
                and status.ullAvailPageFile < self.COMMIT_HEADROOM * status.ullTotalPageFile)

    def _linux(self) -> bool:
        paths = []
        try:
            with open("/proc/self/cgroup", encoding="utf-8") as handle:
                group = next((line.split(":", 2)[2].strip() for line in handle if line.startswith("0::")), None)
            if group:
                paths.append(f"/sys/fs/cgroup{group}/memory.pressure")
        except (OSError, IndexError):
            pass
        paths.append("/proc/pressure/memory")
        for path in paths:
            try:
                with open(path, encoding="utf-8") as handle:
                    for line in handle:
                        if line.startswith("some "):
                            fields = dict(item.split("=", 1) for item in line.split()[1:])
                            return float(fields.get("avg10", 0)) > self.PSI_SOME
            except OSError:
                continue
        return False


class NotHeld(ValueError):
    """An id that names no document: no worker holds one of it, and no file of it is there."""


# --- the pools ---------------------------------------------------------------------------
#
# The kernel's mesher holds the interpreter's lock for the whole of a call (measured: ten
# threads mesh no faster than one), so parts are meshed in parallel two ways: ``inline``,
# one part after another, each call spreading that part's faces over the kernel's own
# threads; or ``processes``, a pool started on its first job -- never
# with the server, which every build starts -- and kept warm, each job one
# part's shape handed over as the kernel's binary shape bytes -- no process reads a
# document, so a large document costs its parts' bytes, not one read per process.


class KernelProcessesUnavailable(RuntimeError):
    """The engine could not start the processes its kernel work runs in: the environment they run in
    could not be made (``places.kernel``), or Python refused what a process pool needs -- on Windows,
    most often the loader refusing ``_multiprocessing.pyd`` (``DLL load failed while importing ...``).
    It is a ``RuntimeError``, as ``api.EngineError`` is, and not the ``ImportError`` it wraps: no model
    is missing a module. Its message carries the original error's type and words, and ``__cause__`` the
    error itself; ``cause`` is a word saying which failure it was, never read from the words (``import``:
    the pool's own modules did not import, the loader's refusal among them; ``pool``: Python refused the
    pool otherwise; ``broken``: the pool's processes died as it started them, in a new pool too; else the
    word the server gave the environment's failure). There is no in-process fallback, because kernel work
    never runs in the engine's threads (law 19). A refused or broken pool is tried again by the next
    request; a failed making of the environment is remembered by the server that made it, which says what
    clears it."""

    def __init__(self, message: str = "", cause: str = "other") -> None:
        super().__init__(message)
        self.cause = cause

    def __reduce__(self) -> tuple[Any, ...]:
        return type(self), (str(self), self.cause)


def _process_pool(workers: int, **options: Any) -> concurrent.futures.ProcessPoolExecutor:
    """A spawn pool of ``workers`` kernel processes, or ``KernelProcessesUnavailable``. Its processes run
    the engine's kernel environment (``places.kernel``: the base, made first when it is not): this
    interpreter, or another environment's Python (``_spawn_in``). On Windows the attribute read below is
    what imports ``multiprocessing.connection`` (and so ``_multiprocessing``), which is why it sits
    inside the ``try``."""
    from cad.engine.places import kernel

    found = kernel()
    assert found is not None  # made, or refused
    try:
        import multiprocessing

        context = multiprocessing.get_context("spawn")
        if not found["own"]:
            context = _spawn_in(context, found["python"], found["path"])
        pool = concurrent.futures.ProcessPoolExecutor(workers, mp_context=context, **options)
    except (ImportError, OSError, NotImplementedError, ValueError) as error:
        where = "" if found["own"] else f" in {found['python']}"
        raise KernelProcessesUnavailable(
            f"The CAD engine could not start its kernel processes{where} ({type(error).__name__}: {error})",
            "import" if isinstance(error, ImportError) else "pool") from error
    if options.get("max_tasks_per_child"):
        _replaces_none_once_let_go(pool)
    return pool


def _replaces_none_once_let_go(pool: Any) -> None:
    """``pool``, whose workers leave after their tasks (``max_tasks_per_child``: the readers'), made to start none in
    their place once it is shut down. Its manager thread replaces each worker that left (``_adjust_process_count``);
    shut down without waiting (``shutdown(wait=False)``, ``_end``), the pool has let go of its processes by then, and
    on Python 3.11 and 3.12 that thread dies of it (``TypeError: object of type 'NoneType' has no len()``: CPython's
    gh-132969, fixed from 3.13 as here). The pool is held weakly, so it goes as any pool does."""
    replace = getattr(type(pool), "_adjust_process_count", None)
    if replace is None:  # a pool of no such thread
        return
    held = weakref.ref(pool)

    def adjust() -> None:
        found = held()
        if found is not None and getattr(found, "_processes", None) is not None:
            replace(found)

    pool._adjust_process_count = adjust


# The import path the pool's processes start with when they run another environment's Python than this
# one (``_spawn_in``): that environment's own, as its marker records it.
_SPAWN_PATH: list[str] | None = None
_PREPARATION: Callable[[str], dict[str, Any]] | None = None


def _end(pool: concurrent.futures.ProcessPoolExecutor) -> None:
    """A process pool shut down now: its queued jobs cancelled and each of its processes ended, a busy one
    too. ``ProcessPoolExecutor.terminate_workers`` from Python 3.14; before it (the packages' floor is 3.11), the
    same steps here: the processes noted, the pool shut down without waiting, each one still alive terminated."""
    if hasattr(pool, "terminate_workers"):
        pool.terminate_workers()
        return
    processes = list((getattr(pool, "_processes", None) or {}).values())
    pool.shutdown(wait=False, cancel_futures=True)
    for process in processes:
        try:
            if process.is_alive():
                process.terminate()
        except (ValueError, ProcessLookupError):
            continue  # exited already


def _spawn_in(context: Any, python: str, path: Any) -> Any:
    """The spawn pools' processes started with ``python``, another environment's (the base), importing
    from that environment's ``path``: the context to start them with. ``multiprocessing`` hands a
    spawned process its parent's import path (``spawn.get_preparation_data``), which here is the
    engine's, not the kernel environment's: the path it is handed is the environment's own. Both are the
    process's for every spawn pool: the engine's spawned processes are all kernel processes. On Windows
    the process is the environment's real interpreter (``windows_spawn``)."""
    global _SPAWN_PATH, _PREPARATION
    import multiprocessing.spawn as spawn

    if not isinstance(path, list) or not all(isinstance(item, str) for item in path):
        raise ValueError(f"the kernel environment of {python} names no import path: make it again")
    context.set_executable(python)
    _SPAWN_PATH = list(path)
    if _PREPARATION is None:
        _PREPARATION = spawn.get_preparation_data
        spawn.get_preparation_data = _prepared
    if sys.platform == "win32":
        real = _venv_interpreter(python)
        if real is not None:
            from cad.engine import windows_spawn

            return windows_spawn.context(python, real)
    return context


def _venv_interpreter(python: str) -> str | None:
    """The real interpreter behind a virtual environment's ``python`` (its ``pyvenv.cfg``'s ``home``), or
    None for one that is no virtual environment's."""
    config = Path(python).parent.parent / "pyvenv.cfg"
    try:
        lines = config.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        key, _, value = line.partition("=")
        if key.strip().lower() == "home":
            real = Path(value.strip()) / Path(python).name
            return str(real) if real.is_file() else None
    return None


def _prepared(name: str) -> dict[str, Any]:
    """What a spawned process is handed (``multiprocessing.spawn.get_preparation_data``), its import path
    the kernel environment's (``_SPAWN_PATH``) -- and not the parent's main module to import first: the
    server's, which the kernel environment does not hold (it holds the library alone); every function a
    kernel process runs is the library's, imported by its own name."""
    assert _PREPARATION is not None
    data = _PREPARATION(name)
    if _SPAWN_PATH is not None:
        data["sys_path"] = list(_SPAWN_PATH)
        data.pop("init_main_from_name", None)
        data.pop("init_main_from_path", None)
    return data


def _timed(shape: Any, parallel: bool) -> tuple[bytes, dict[int, str], float]:
    """One part meshed (a shape, or its ``mesh.shape_bytes``) by the kernel in this process: its buffer, its unmeshed
    faces, and the seconds it took. ``inline`` meshing's, in a kernel process's own thread; a pool's process meshes
    with cad-occt (``_meshed``)."""
    from cad.engine.mesh import mesh_shape

    started = time.perf_counter()
    found = mesh_shape(shape, parallel=parallel)
    return found.to_bytes(), found.unmeshed, time.perf_counter() - started


# --- what a pool's process answers: cad-occt -------------------------------------------------
#
# A pool's process -- the reader, its helpers, the meshing pool -- answers through cad-occt (``cad_occt``), the one
# implementation of what is read from a kernel file or a drawing, which the viewer's page runs too: a document's read,
# a part's mesh, an element's facts, a part's measures and a DXF's drawing, each from bytes. It imports cad-occt and no kernel; the server
# never loads cad-occt's library itself (law 3), so a file whose read ends a process natively (OCCT on damaged
# bytes) costs that process alone, which its pool reports. Every answer is plain data, with cad-occt's refusals
# made the server's own (``_unread``, ``_element``): no object of cad-occt's crosses into the server.


def no_native_reader(*, load: bool = False) -> str | None:
    """Why this install reads no kernel file natively, in the server's one line, or None where it does. A platform no
    ``cad-occt`` wheel of its own serves installs the wheel of the page's module alone; a checkout has none before its
    ``scripts/library.sh`` runs; a library may not load here (another architecture, a system library missing) or be a
    build from an earlier core (another ABI). Then every read of an ``.xbf`` or a STEP, and of a DXF for its still, is
    refused in these words, of the install and never of a file, and the server's start and ``cad doctor`` say it once. The library is found, never
    loaded in this process (law 3: a library that ends the process that loads it ends a pool's): ``load``, the start's
    and doctor's, loads it in a fresh interpreter of this one's (``_loads``); without it, a load that failed in this
    process (a pool's, as it read) is said."""
    try:
        import cad_occt
    except ImportError as error:
        return f"no native reader of kernel files in this install (cad-occt does not import: {plain(error)})"
    reason = cad_occt.unavailable() or (_loads(Path(cad_occt.__file__).parent.parent) if load else None)
    if reason is None:
        return None
    return (f"no native reader of kernel files in this install ({reason}): the server refuses every read of an .xbf "
            "or a STEP and every still of a DXF, and the viewer's page still reads them itself")


# What a fresh interpreter runs to load cad-occt's library (``_loads``), the folder it is imported from last on its
# path: its one line, or nothing.
_LOADS = "import sys\nsys.path.append(sys.argv[1])\nimport cad_occt\nprint(cad_occt.unavailable(load=True) or '')"


def _loads(found: Path) -> str | None:
    """Why cad-occt's library does not load, as a fresh interpreter of this one's finds by loading it
    (``cad_occt.unavailable(load=True)``), the package found as this process finds it, else in ``found`` (the folder
    this process imported it from), or None where it loads or could not be asked (no process started, or one that took too long): a library
    that ends the process that loads it is said by how that process ended."""
    import subprocess

    try:
        done = subprocess.run([sys.executable, "-P", "-B", "-c", _LOADS, str(found)], capture_output=True, text=True,
                              encoding="utf-8", errors="backslashreplace", stdin=subprocess.DEVNULL,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode == 0:
        return done.stdout.strip().splitlines()[-1] if done.stdout.strip() else None
    lines = [line.strip() for line in done.stderr.splitlines() if line.strip()]
    return (f"cad-occt's native library ended the process that loaded it "
            f"({lines[-1] if lines else f'exit status {done.returncode}'})")


class NoNativeReader(ValueError):
    """A read refused because this install has no native reader (``no_native_reader``): the install's, not the
    file's."""


def _meshed(data: bytes) -> tuple[bytes, dict[int, str], float]:
    """One part meshed from its shape bytes by cad-occt: its buffer (``mesh_format``'s XBM2), the faces it left
    without triangles with what is said of each (``mesh.Mesh.unmeshed``), and the seconds it took. A pool process's
    job."""
    import cad_occt

    started = time.perf_counter()
    try:
        with cad_occt.open_shape(data) as part:
            buffer = part.mesh(0)
            unmeshed = {int(ordinal): said for ordinal, said in json.loads(part.unmeshed(0)).items()}
    except cad_occt.Unavailable:
        raise NoNativeReader(no_native_reader()) from None
    except cad_occt.Refused as error:
        raise RuntimeError(str(error)) from None
    finally:
        if len(data) > GIVE_BACK_BYTES // 8:  # a mesh takes tens of times its part's bytes, all freed by now
            _give_back()
    return buffer, unmeshed, time.perf_counter() - started


def exit_with_parent() -> None:
    """A pool process's start (meshing, reading): it exits once the process that started it is
    gone, however that one ended -- ``cad server stop``, a signal, a crash -- so no pool process
    outlives its engine (or its worker) holding the kernel's memory."""
    import multiprocessing

    parent = multiprocessing.parent_process()
    if parent is None:
        return

    def watch() -> None:
        parent.join()
        os._exit(0)

    threading.Thread(target=watch, name="cad-parent-watch", daemon=True).start()


def _helper_ready() -> None:
    """A pool process's start (reading, meshing): it exits with its parent (``exit_with_parent``) and imports
    cad-occt, so its first job waits on nothing."""
    exit_with_parent()
    import cad_occt  # noqa: F401


def _ready() -> bool:
    """A meshing process's first job, every process of a warm pool started at once: cad-occt imported."""
    import cad_occt  # noqa: F401

    return True


MODES = ("inline", "processes")
# The most processes a pool holds on Windows, where the standard library refuses more
# (``concurrent.futures.process._MAX_WINDOWS_WORKERS``, 61 in every Python cad runs on: its wait takes 64
# handles, three of them its own) with a ``ValueError``: a machine of 62 logical processors or more has more
# cores than a pool may hold. Not read from that module, whose import here would import the pool's own
# modules with the server's, which a refused ``_multiprocessing`` must fail only where a pool starts.
WINDOWS_POOL = 61
# A free process takes a fact before any queued mesh, an inspected document's measurement after its build too.
# At most one job per process is handed over, so facts can wait for running meshes only.
FACT, MESH = 0, 1


class _Job:
    __slots__ = ("fn", "args", "priority", "future")

    def __init__(self, fn: Callable, args: tuple, priority: int) -> None:
        self.fn, self.args, self.priority = fn, args, priority
        self.future: concurrent.futures.Future = concurrent.futures.Future()


class Mesher:
    def __init__(self, mode: str | None = None, workers: int | None = None) -> None:
        self.mode = mode or os.environ.get("CAD_ENGINE_MESH", "processes")
        if self.mode not in MODES:
            raise ValueError(f"CAD_ENGINE_MESH is one of {', '.join(MODES)}")
        self.workers = workers or max(1, (os.cpu_count() or 2))
        if sys.platform == "win32":
            self.workers = min(self.workers, WINDOWS_POOL)
        # One thread runs inline meshing: the kernel's threads are its parallelism.
        self._inline = concurrent.futures.ThreadPoolExecutor(1, thread_name_prefix="mesh")
        self._processes: concurrent.futures.ProcessPoolExecutor | None = None
        self._warm = False  # every process started and its kernel loaded (``processes``)
        self.lock = threading.Lock()
        # The jobs waiting for a process, by queue (``FACT``, ``MESH``), and how many the pool
        # holds now: at most ``workers``, handed over by one dispatching thread (``_dispatch``).
        self._queued: dict[int, collections.deque[_Job]] = {FACT: collections.deque(), MESH: collections.deque()}
        self._running = 0
        self._wake = threading.Condition()
        self._dispatcher: threading.Thread | None = None
        self._stopped = False

    def processes(self, warm: bool = True) -> concurrent.futures.ProcessPoolExecutor:
        """The pool, started on its first use: a build serves its document with no page open,
        and a pool started then would hold ``workers`` kernels nobody asked for. ``warm`` (a mesh, a
        snapshot's): every process started at once, its kernel loaded; else (a fact) a process
        starts only for a job no started one is free for, so an inspection that meshes nothing
        starts the few its batches take. A pool whose processes died is replaced, and one whose
        processes die as it starts them (``BrokenProcessPool`` as it is handed their first jobs) is
        replaced once: a second that breaks so is ``KernelProcessesUnavailable`` (``broken``), and the
        next use tries a new one."""
        with self.lock:
            broke: BaseException | None = None
            for _ in range(2):
                if self._processes is not None and getattr(self._processes, "_broken", False):
                    self._processes.shutdown(wait=False, cancel_futures=True)  # a child died; rebuild on next use
                    self._processes = None
                if self._processes is None:
                    self._processes = _process_pool(self.workers, initializer=_helper_ready)
                    self._warm = False
                if not warm or self._warm:
                    return self._processes
                try:
                    for _ in range(self.workers):
                        self._processes.submit(_ready)
                except concurrent.futures.BrokenExecutor as error:  # a process died as it started
                    broke = error
                    self._processes.shutdown(wait=False, cancel_futures=True)
                    self._processes = None
                    continue
                self._warm = True
                return self._processes
            raise KernelProcessesUnavailable(
                "The CAD engine's kernel processes exited as they started, in a new pool too "
                f"({type(broke).__name__}: {broke}); the model was not the cause. "
                "`cad doctor` says whether the CAD kernel loads, and the next request tries again", "broken") from broke

    @property
    def warm(self) -> bool:
        """Whether every process of the pool was started (a mesh asked for them)."""
        with self.lock:
            return self._processes is not None and self._warm

    def submit(self, data: bytes, mode: str | None = None) -> concurrent.futures.Future:
        """One part meshed from its ``shape_bytes``: a future of its buffer, its unmeshed
        faces and the seconds it took. On the pool, after every fact waiting (``MESH``)."""
        if (mode or self.mode) == "processes":
            self.processes()
            return self.run(_meshed, data, priority=MESH)
        return self._inline.submit(_timed, data, True)

    def run(self, fn: Callable, *args: Any, priority: int = FACT) -> concurrent.futures.Future:
        """``fn(*args)`` in a pool process, in its queue (``FACT``, ``MESH``): a future of
        what it returns. Cancelled while it waits, it never runs."""
        job = _Job(fn, args, priority)
        with self._wake:
            if self._stopped:
                job.future.cancel()
                return job.future
            self._queued[priority].append(job)
            if self._dispatcher is None:
                self._dispatcher = threading.Thread(target=self._dispatch, name="cad-pool-dispatch", daemon=True)
                self._dispatcher.start()
            self._wake.notify_all()
        return job.future

    def _dispatch(self) -> None:
        """Hands the next job (``FACT`` first, then ``MESH``) to the pool whenever it
        holds fewer than ``workers``."""
        while True:
            with self._wake:
                while not self._stopped and (self._running >= self.workers
                                             or not any(self._queued.values())):
                    self._wake.wait()
                if self._stopped:
                    return
                job = next(queue for queue in self._queued.values() if queue).popleft()
                if not job.future.set_running_or_notify_cancel():
                    continue  # cancelled while it waited
                self._running += 1
            try:
                pool = self.processes(warm=False)
                handed = pool.submit(job.fn, *job.args)
            except BaseException as error:  # noqa: BLE001 - a pool shut down or broken: the job's answer
                self._settle(job, None, error)
                continue
            handed.add_done_callback(lambda done, job=job: self._settle(job, done))

    def _settle(self, job: _Job, done: concurrent.futures.Future | None, error: BaseException | None = None) -> None:
        """A job the pool answered (``done``), or could not take (``error``): its slot free again."""
        with self._wake:
            self._running -= 1
            self._wake.notify_all()
        if done is not None and done.cancelled():
            error = concurrent.futures.CancelledError()
        elif done is not None:
            error = done.exception()
        if error is not None:
            job.future.set_exception(error)
        else:
            assert done is not None
            job.future.set_result(done.result())

    def stop(self) -> None:
        """Every job waiting cancelled and the pool's processes ended, a busy one too: a pool process
        hears its engine gone only when its watch thread runs (``exit_with_parent``), which a load of the
        kernel, holding the interpreter, keeps from running for as long as the load takes."""
        with self._wake:
            self._stopped = True
            waiting = [job for queue in self._queued.values() for job in queue]
            for queue in self._queued.values():
                queue.clear()
            self._wake.notify_all()
        for job in waiting:
            job.future.cancel()
        self._inline.shutdown(wait=False, cancel_futures=True)
        if self._processes is not None:
            _end(self._processes)  # shut down, its queued jobs cancelled, and each process ended


def _triangles(data: bytes) -> int:
    from cad.engine.mesh_format import HEADER

    return HEADER.unpack_from(data)[3] // 3


# Kernel jobs return only serializable values. Daemon request threads never own kernel objects. The parts a pool
# process holds open in cad-occt, by what it opened (a digest of the shape bytes it was given, never the key it was
# asked by: where a file's key claims fail, ``document._checked_keys`` gives several geometries one derived key), the
# most recent last (``_part``): a part's picks and its measures share one read of its bytes. Each is held with its shape bytes' size: an open part with its facts asked takes about 8.2
# times its shape bytes resident (measured: 159 MB for 19.4 MB, 80 MB for 9.7 MB), so the parts held are bounded by
# count and by those bytes (``PARTS_BYTES``, about 260 MB resident a process at most, and the meshing pool runs one
# process a core), and under the system's memory pressure (``Pressure``) a process holds only the part it answers.
# The most recent part is held whatever its size: its next pick needs it.
_PARTS: OrderedDict = OrderedDict()
PARTS_HELD = 32
PARTS_BYTES = 32 << 20
# A process's allocator keeps what it freed (glibc's: 709 MB resident after one 19.4 MB part's mesh, freed, measured),
# so what a process lets go past this much is handed back to the system (``_give_back``).
GIVE_BACK_BYTES = 4 << 20
_PRESSURE: "Pressure | None" = None


def _give_back() -> None:
    """What this process's allocator freed, handed back to the system: glibc's ``malloc_trim`` (709 MB resident to
    54 MB after a large part's mesh, measured). Elsewhere nothing: macOS's and Windows' heaps return large blocks
    themselves."""
    if not sys.platform.startswith("linux"):
        return
    import ctypes

    try:
        ctypes.CDLL(None).malloc_trim(0)
    except (AttributeError, OSError):  # not glibc (musl has none)
        return


def shape_bytes(shape, **kwargs):
    # Only worker jobs and the standalone snapshot server can own live shapes.
    from cad.engine.mesh import shape_bytes as encode
    return encode(shape, **kwargs)


def _unread(path: Path, error: Exception) -> ValueError:
    """cad-occt's refusal of a file (``cad_occt.Refused``, its core's one line) as the server says it, in the words
    and the type the engine's own reader said it in (``document.NoXbf``, a refusal of the caller's input, its module
    the standard library's alone; ``document._read``), and a document of another format as the engine's reader
    refuses it (``document.DocumentCompatibilityError``, in ``document.unsupported``'s words): what a page and
    ``cad inspect`` show. A refusal of the install (``cad_occt.Unavailable``) is said of it, never of the file."""
    import cad_occt

    if isinstance(error, cad_occt.Unavailable):
        return NoNativeReader(no_native_reader())
    said = str(error)
    if said.startswith("cannot read the xbf: it was written in "):  # a document of another format: the engine's words
        from cad.engine.document import DocumentCompatibilityError

        return DocumentCompatibilityError(f"{plain(path.name)} was written in "
                                          + said.removeprefix("cannot read the xbf: it was written in "))
    if said.startswith("cannot read the xbf: "):
        from cad.engine.document import NoXbf

        rest = said.removeprefix("cannot read the xbf: ")
        return NoXbf(f"{plain(path)} is no .xbf cad wrote: "
                     + (f"it is cut short or damaged ({rest})" if rest.startswith("PCDM_RS_") else rest))
    if said.startswith("cannot read the STEP: "):
        return ValueError(f"cannot read {plain(path)}")
    if said.startswith("the STEP names another file"):
        return ValueError(f"cannot read {plain(path.name)}: it names another file to read (an external reference); the "
                          "engine reads a STEP's own geometry only")
    return ValueError(f"cannot read {plain(path)}: {plain(said)}")


def _as_loaded(found: dict[str, Any], path: Path, version: tuple[str, int]) -> dict[str, Any]:
    """cad-occt's structure of a file (``vc_structure``) as ``document.Loaded.structure()`` writes it: its name, where
    the file lives and the state read (``path``, ``version``) and its units first, then the rest in the core's order,
    which is the engine's; without the tessellation (the server's own, ``mesh_format.TESSELLATION``) and without the
    build closure, which the server reads from an ``.xbf``'s head (``_closed``)."""
    structure = {"name": found["name"], "path": str(path), "version": version[0],
                 "units": found["units"]}
    structure.update((key, value) for key, value in found.items()
                     if key not in ("name", "units", "tessellation", "closure"))
    return structure


def _read_document(path: str) -> tuple:
    """An ``.xbf`` read by cad-occt: its structure (``_as_loaded``), its version (the file's state, as it was when its
    bytes were read), each part's shape bytes by key, and each key's name. A reader process's job."""
    import cad_occt

    where = Path(path).resolve()
    stat = where.stat()
    data = where.read_bytes()
    shapes: dict[str, bytes] = {}
    names: dict[str, str] = {}
    try:
        with cad_occt.open(data, format="xbf", stem=where.stem) as doc:
            found = json.loads(doc.structure())
            for prototype in found["prototypes"]:
                shapes[prototype["key"]] = doc.shape_bytes(prototype["index"])
                names[prototype["key"]] = prototype["name"]
    except cad_occt.Refused as error:
        raise _unread(where, error) from None
    version = (stamp(stat), stat.st_size)
    return _as_loaded(found, where, version), version, shapes, names


def _part(key: str, data: bytes) -> Any:
    """Part ``key`` opened in cad-occt from its shape bytes, held for the next fact of the same bytes: the bytes
    identify it, not the key, so one key asked of two geometries answers each its own. ``PARTS_HELD`` parts and
    ``PARTS_BYTES`` of their shape bytes at most, the oldest let go first, and only this one under memory pressure."""
    import cad_occt

    global _PRESSURE
    opened = hashlib.blake2b(data, digest_size=16).digest()  # what it is, whatever key it was asked by
    found = _PARTS.get(opened)
    if found is None:
        found = _PARTS[opened] = (cad_occt.open_shape(data), len(data))
    _PARTS.move_to_end(opened)
    if _PRESSURE is None:
        _PRESSURE = Pressure.from_environment()
    under = _PRESSURE.under()
    freed = 0
    while len(_PARTS) > 1 and (under or len(_PARTS) > PARTS_HELD
                               or sum(size for _part, size in _PARTS.values()) > PARTS_BYTES):
        part, size = _PARTS.popitem(last=False)[1]
        part.close()
        freed += size
    if freed > GIVE_BACK_BYTES:
        _give_back()
    return found[0]


def _let_go_parts() -> None:
    """Every part this process holds, closed, and what they held handed back."""
    while _PARTS:
        _PARTS.popitem(last=False)[1][0].close()
    _give_back()


def _topology_fact(key: str, data: bytes, method: str, args: tuple) -> Any:
    """What cad-occt measures of a part from its shape bytes: one element's facts (``method`` face, edge or vertex,
    ``args`` its ordinal) or the part's as a whole (``measured``), as plain data. An ordinal past the part's elements
    is a ``KeyError`` saying so; another refusal a ``RuntimeError``. A pool process's job."""
    import cad_occt

    try:
        part = _part(key, data)
        answer = part.measure(0) if method == "measured" else part.fact(0, method, *args)
    except cad_occt.Unavailable:
        raise NoNativeReader(no_native_reader()) from None
    except cad_occt.Refused as error:
        said = str(error)
        raise (KeyError(said) if said.startswith("the part has no ") else RuntimeError(said)) from None
    return json.loads(answer)


# A geometry key (``document.geometry_key``): the digest of a part's shape bytes, or one a file's claims made of
# several (``document._checked_keys``).
_GEOMETRY_KEY = re.compile(r"[0-9a-f]{32}")


def _kept_by(key: str, data: bytes) -> str:
    """What the server keeps a part of a file's mesh and facts by (``MeshCache``, ``FactCache``), from its key and the
    shape bytes the document holds for it (``data``): its key, where the key is the digest of those bytes (a part
    keyed by its own geometry: every part of a good file but those below) or names no geometry by digest (a STEP's);
    else -- a key a file's claims made of several geometries (``document._checked_keys``) -- the key and the digest
    of the bytes held for it. So a key two crafted files give other geometries keeps each file its own mesh and
    facts, and the parts a file paints apart, of one geometry (the copy's bytes are not the first's, and the two
    share the key made of both), still share one of each."""
    if not _GEOMETRY_KEY.fullmatch(key):
        return key
    digest = hashlib.blake2b(data, digest_size=16).hexdigest()
    return key if digest == key else f"{key}~{digest}"


def _held(key: str) -> str:
    """What a part's facts are kept by (``FactCache``): what its mesh is kept by (``_kept_by``) and the rules they are
    made by (``mesh.FACTS_VERSION``), so facts made by other rules are never answered."""
    from cad.engine.mesh_format import FACTS_VERSION

    return f"{key}@facts{FACTS_VERSION}"


def _measured(batch: list[tuple[str, bytes]]) -> list[tuple[str, dict[str, Any]]]:
    """A batch of parts, each measured as a whole from its shape bytes by cad-occt (``vc_measure``): a pool
    process's job, one per batch of a document's parts (``Server.measure``). A part the process holds open (its
    picks') is measured from that read, its faces' boxes made once."""
    return [(key, _topology_fact(key, data, "measured", ())) for key, data in batch]


# --- a STEP's reader process ----------------------------------------------------------------


# How often a reader says how many parts it has collected, and how often the server looks.
IMPORT_PROGRESS_INTERVAL = 0.2
IMPORT_POLL_SECONDS = 0.25


class _ImportProgress:
    """A reader process's word on its read: ``{"done", "total"}`` written whole (by rename) to
    ``path`` as the parts are collected, at most every ``IMPORT_PROGRESS_INTERVAL`` seconds and
    always the first and the last; nothing without a path. The server reads it while it waits
    (``Server._await_import``)."""

    def __init__(self, path: str | None) -> None:
        self.path = path
        self.last = 0.0

    def say(self, done: int, total: int, *, final: bool = False) -> None:
        if not self.path:
            return
        now = time.monotonic()
        if done and not final and now - self.last < IMPORT_PROGRESS_INTERVAL:
            return
        self.last = now
        temporary = f"{self.path}.tmp"
        try:
            with open(temporary, "w", encoding="utf-8") as handle:
                json.dump({"done": done, "total": total}, handle)
            replace_atomic(temporary, self.path)
        except OSError:
            pass  # a count the reader could not say is said by the next


def _import_counts(path: str | None) -> dict[str, int] | None:
    """The counts a reader last said (``_ImportProgress``), or None: not yet, or not whole."""
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            said = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(said, dict) or not all(isinstance(said.get(key), int) for key in ("done", "total")):
        return None
    return {"done": said["done"], "total": said["total"]}


def _read_foreign(path: str, digest: str, progress: str | None = None) -> dict[str, Any]:
    """A STEP read into a document by cad-occt in a reader process (the module docstring): its structure
    (``_as_loaded``), named by the file's stem where its file names it by none (several free shapes), each part's
    shape bytes by a key made from the file's bytes and the part's label (``step-<digest>-<entry>``: cad-occt keys
    each part so from the bytes it read, which must be the bytes ``digest`` was made of), the seconds the read took
    and the process that made it. A reader process's job. ``progress``: where it says how many parts it has
    collected (``_ImportProgress``)."""
    import cad_occt

    started = time.perf_counter()
    where = Path(path).resolve()
    stat = where.stat()
    data = where.read_bytes()
    report = _ImportProgress(progress)
    shapes: dict[str, bytes] = {}
    try:
        with cad_occt.open(data, format="step", stem=where.stem) as doc:
            found = json.loads(doc.structure())
            prototypes = found["prototypes"]
            report.say(0, len(prototypes))
            for index, prototype in enumerate(prototypes, 1):
                shapes[prototype["key"]] = doc.shape_bytes(prototype["index"])
                report.say(index, len(prototypes), final=index == len(prototypes))
    except cad_occt.Refused as error:
        raise _unread(where, error) from None
    if any(not key.startswith(f"step-{digest[:20]}-") for key in shapes):
        raise ValueError(f"{where} changed while it was read; read it again")
    return {"structure": _as_loaded(found, where, (stamp(stat), stat.st_size)), "shapes": shapes,
            "seconds": round(time.perf_counter() - started, 4), "process": os.getpid()}


# --- a DXF's drawing ---------------------------------------------------------------------------


def _read_drawing(path: str) -> tuple[bytes, dict[str, tuple[int, int]]]:
    """A DXF drawn by cad-occt (``vc_drawing``: its modelspace flattened, schema 4, JSON, the bytes as the core wrote
    them) and the file's state when its bytes were read (``formats.files_of``'s, by its path): what a still of it draws
    (``render/drawing.py``). A reader process's job (``Server.drawing``). A file the core does not read as a DXF is a
    ``formats.FormatError`` in its one line; a refusal of the install is said of it (``NoNativeReader``)."""
    import cad_occt

    where = Path(path).resolve()
    stat = where.stat()
    data = where.read_bytes()
    try:
        with cad_occt.open(data, format="dxf") as drawing:
            payload = drawing.drawing()
    except cad_occt.Refused as error:
        if isinstance(error, cad_occt.Unavailable):
            raise NoNativeReader(no_native_reader()) from None
        from cad.engine.formats import FormatError

        raise FormatError(f"cannot read {plain(where.name)}: {plain(str(error))}") from None
    return payload, {str(where): (stat.st_mtime_ns, stat.st_size)}


def _megabytes(size: int) -> str:
    """A file's size as a person reads it: "48.2 MB", "325 KB"."""
    return f"{size / 1e6:.1f} MB" if size >= 1e6 else f"{max(1, round(size / 1e3))} KB"


def _digest(path: Path) -> str:
    """The file's bytes, digested: what a STEP's read is held by."""
    found = hashlib.blake2b(digest_size=20)
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            found.update(chunk)
    return found.hexdigest()


# --- the documents -----------------------------------------------------------------------


@dataclass
class Served:
    """One document as the server holds it: its structure (no meshing facts), its
    version, the file state it reflects, and each part's shape by key -- a live shape when
    the document was read from its file, the shape's bytes when a worker sent it."""

    ident: str
    path: Path | str
    structure: dict[str, Any]
    stat: tuple | None
    shapes: dict[str, Any]
    names: dict[str, str]
    data: dict[str, bytes] = field(default_factory=dict)  # shape bytes made from live shapes
    _size: int | None = field(default=None, repr=False, compare=False)
    # Whether its keys are a file's (its key records, which a reader checks: ``document._checked_keys``), not a
    # build's own; and what each part's mesh and facts are kept by (``Server.held_as``), by key, once found.
    claimed: bool = False
    held: dict[str, str] = field(default_factory=dict, repr=False, compare=False)

    @property
    def version(self) -> str:
        return self.structure["version"]

    @property
    def size(self) -> int:
        """The bytes it holds, as the memory budget counts them: its structure as JSON, its shape
        bytes and the bytes made from its live shapes (a live shape itself is not counted)."""
        if self._size is None:
            self._size = (len(json.dumps(self.structure, separators=(",", ":"), default=str))
                          + sum(len(shape) for shape in self.shapes.values() if isinstance(shape, (bytes, bytearray)))
                          + sum(len(made) for made in self.data.values()))
        return self._size

    def shape_data(self, key: str) -> bytes | None:
        """A part's shape bytes: made once from the shape its file read gave."""
        found = self.shapes.get(key)
        if found is None or isinstance(found, (bytes, bytearray)):
            return found
        made = self.data.get(key)
        if made is None:
            made = self.data[key] = shape_bytes(found, read=True)
            self._size = None
        return made


def _stat(path: Path | str) -> tuple | None:
    """A file's state (``ids.stamp``) and its size, from one ``stat``; None for a model's id or no file."""
    if isinstance(path, str):
        return None
    try:
        stat = path.stat()
    except OSError:
        return None
    return (stamp(stat), stat.st_size)


# --- the server --------------------------------------------------------------------------


def reachable_host(host: str) -> str:
    """Where a client on this machine reaches a listener bound on ``host``, as a URL spells it.

    A wildcard bind (every interface: ``0.0.0.0``, ``""``, ``::``) is reached at loopback: a
    browser refuses to open ``http://0.0.0.0:...``. The bind itself is unchanged."""
    if host in ("", "0.0.0.0"):
        return "127.0.0.1"
    if host == "::":
        return "[::1]"
    return f"[{host}]" if ":" in host else host


def _closed(structure: dict[str, Any], path: Path) -> dict[str, Any]:
    """An ``.xbf``'s structure with the build closure its file holds (``previous.scan``: its head alone), as a model's
    document served by its worker carries it: a model's ``.xbf`` no worker holds says what built it."""
    if path.suffix.lower() != ".xbf" or structure.get("closure") is not None:
        return structure
    from cad.engine import previous

    try:
        _writer, closure = previous.scan(path)
    except OSError:
        return structure
    return {**structure, "closure": json.loads(closure) if closure else None}


class Server:
    def __init__(self, port: int = 0, touch: Callable[[], None] = lambda: None,
                 host: str = "127.0.0.1", mesh_mode: str | None = None,
                 provenance: Callable[[str, str, str, int], dict[str, Any] | None] | None = None,
                 cache: MeshCache | None = None, isolated: bool = False, http_factory=None,
                 budget: int | None = None, token: str | None = None) -> None:
        # The page token its HTTP application admits (``daemon.bind``: the installation's, kept
        # across restarts), or None: the application makes one of its own.
        self.token = token
        # Every document by its id (``ids.file_id``: a file's, a model's its ``.xbf``'s). A model a worker holds,
        # registered but not opened yet is a loader (its name, its load and its version) until
        # a page asks for it.
        self.served: dict[str, Served] = {}
        self.model_loaders: dict[str, tuple[str, Callable, int]] = {}
        # Every on-disk file a page or a launcher opened, by its id: its canonical path (``remember``).
        # Process memory only: what a page's ``/<id>`` names and an evicted file is read again
        # from, under the same id; never a record on disk.
        self.files: dict[str, str] = {}
        self.model_versions: dict[str, int] = {}
        self.model_locks: dict[str, threading.Lock] = {}
        # The daemon's server and a worker's snapshot serve from the process's one cache
        # (``MESHES``); a server of its own (a test's) holds its own.
        self.cache = cache if cache is not None else MeshCache()
        # Each part's facts as a whole, by its key (``measure``): the server's own, under its budget.
        self.facts = FactCache()
        # The documents whose facts an inspection has asked for and waited on, by id (``measure``): a
        # later build of one has its new parts measured before anyone asks (``measure_later``); a
        # document none asked of is never read or measured after its build. In memory alone: an
        # engine started afresh measures a document again at its next inspection.
        self.inspected: set[str] = set()
        # The model documents waiting to be measured after their build (``measure_later``).
        self.measuring: set[str] = set()
        # The one memory budget (bytes) over the documents and the tessellations held, or None:
        # a server of its own (a worker's snapshot, a test's) keeps the cache's own cap.
        self.budget = budget
        self.used: dict[str, int] = {}  # each served document's last use, for least recently used
        self.uses = itertools.count(1)
        self.trim_lock = threading.Lock()
        self.evictions = 0
        self.pressure = Pressure()
        # Told after each trim under pressure: the daemon's supervisor sheds its processes too
        # (``Supervisor.shed``).
        self.pressed: Callable[[], Any] = lambda: None
        self.stopping = threading.Event()
        # The path of the file of an id this server was not named (its application's: the library's, a project
        # folder's), known as a file from then on (``remember``) and read when it is asked for; None for an id
        # that names nothing. A server of its own (a test's) knows the files it was named alone.
        self.locate: Callable[[str], str | None] = self.file_of
        # A document forgotten (the home's Remove): the daemon's ``models.Models.forget``, which drops what
        # the engine holds of it, then what the library and the cache keep; None for a server of
        # its own (a test's), whose application forgets those alone.
        self.forget: Callable[[str], Any] | None = None
        # Asked before a model is served from its worker (``document``): the daemon's ``models.Models.held``, which
        # lets go of a model whose ``.xbf`` is gone or another process wrote (``forget_model``), its file the document
        # from then on, read as any file is. A server of its own (a test's) serves a model while it is registered.
        self.model_held: Callable[[str], Any] = lambda _ident: None
        # What the live worker that built a model document recorded of its parameters at the generation served
        # (the daemon's ``models.Models.live``: where each is spelled in the code), else None: none for a server of
        # its own (a test's), whose documents no daemon built.
        self.parameters: Callable[[str, Any], dict[str, Any] | None] = lambda _ident, _version: None
        # The version (``ids.stamp``) of the ``.xbf`` a live model's run left (the daemon's ``models.Models``
        # row's ``written``), else None: the bytes of a model's document are its ``.xbf``'s at its generation
        # only while they are those (``source``).
        self.model_written: Callable[[str], str | None] = lambda _ident: None
        # A page's look at a model at other values of its parameters (the daemon's ``parameters.Previewing``),
        # None for a server of its own; and the previews it made, each held here for the page that asked
        # (``keep_preview``), by an id of its own (``<id>~preview-<token>``) that no listing, no version and no
        # export names: its version and its document as an ``.xbf``'s bytes, which its page reads
        # (``preview_source``) and nothing else, and when each was last read.
        self.preview_parameters: Callable[[str, Any, Any], dict[str, Any]] | None = None
        # A person's update of cad from the viewer's update button (the daemon's ``Daemon.update``, as ``cad update``
        # asks it; ``False``: begun nothing, where one waits to begin), None for a server of its own (a test's).
        self.update: Callable[[bool], dict[str, Any]] | None = None
        # What looks at this server's documents for the pages' event streams, its application's (the server's
        # ``viewer.watcher``), held here so it goes with the server; None until a page's stream needs one.
        self.watcher: Any = None
        self.previews: dict[str, str] = {}
        self.preview_xbf: dict[str, bytes] = {}
        self.preview_reads: dict[str, float] = {}
        if budget is not None:
            self.cache.cap = None
            self.cache.grown = self._grown
        self.isolated = isolated
        self.mesher = Mesher("processes" if isolated else mesh_mode,
                             workers=1 if isolated and (mesh_mode or os.environ.get("CAD_ENGINE_MESH")) == "inline" else None)
        self.touch = touch
        self.clients_active = lambda: False
        self.on_close = lambda: None
        # A hold's client gone (``Daemon.hold``), by the name it held with: its MCP sessions end.
        self.on_hold_end: Callable[[str], None] = lambda _holder: None
        # What a drain waits for beside the daemon's own work (``daemon.Daemon.working``): the application's
        # exports and agents' MCP calls in flight, as the distribution's application says.
        self.clients_working: Callable[[], bool] = lambda: False
        self.provenance = provenance
        self.load_lock = threading.RLock()
        self.changed = threading.Condition()
        self.watch_lock = threading.Lock()
        self.watchers: dict[str, int] = {}
        self.synced: dict[str, float] = {}
        # Per document, when a browser page last read its version, and when one was opened on it; and how many
        # browser pages watch it now (``watch``: a page's event stream, a version read waiting).
        self.paged: dict[str, float] = {}
        self.opening: dict[str, float] = {}
        self.shown: dict[str, int] = {}
        self.generation = 0
        # STEP reads (the module docstring): held by the file's bytes, each read once however
        # many ask for it at a time, by a reader process started on the first.
        self.foreign: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
        self.foreign_reads: dict[str, concurrent.futures.Future] = {}
        self.foreign_lock = threading.Lock()
        self.reader: concurrent.futures.ProcessPoolExecutor | None = None
        # The reader's helpers while reads come at once (``_reading``), the reads under way in the
        # reader and in all, and the let-go of the helpers the last read's end set off.
        self.helpers: concurrent.futures.ProcessPoolExecutor | None = None
        self.reading = {"reader": 0, "all": 0}
        self.helpers_idle: threading.Timer | None = None
        # A served STEP being read again in the background, and one whose file could not be read
        # as it stands (by its state): it is read again once the file changes.
        self.rereading: set[str] = set()
        self.unreadable: dict[str, tuple | None] = {}
        # Per served document (its id), its build: the last progress frame of the build writing it
        # now, the last build of it that failed, and a count that moves with either (``build_of``).
        self.builds: dict[str, dict[str, Any]] = {}
        # The listener a page reads the server over: the daemon's (``http_factory``, the engine's one
        # authenticated listener), or none -- a server of its own (a render process's, a test's)
        # binds nothing and is read in process (``route``, ``document``, ``read``).
        self.http: Any = None
        self.port: int | None = None
        self.url: str | None = None
        if http_factory is not None:
            try:
                self.http = http_factory(self, host, port)
            except BaseException:
                self.mesher.stop()  # a listener that could not bind leaves no meshing pool behind
                raise
            self.http.daemon_threads = True
            self.port = self.http.server_address[1]
            self.url = f"http://{reachable_host(host)}:{self.port}"
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        if self.http is not None:
            self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
            self.thread.start()
        if self.budget is not None:
            threading.Thread(target=self._pressured, name="cad-memory-pressure", daemon=True).start()

    def _pressured(self) -> None:
        """The pressure poller: each ``PRESSURE_PERIOD`` (or when woken), the system's signal; under
        pressure, what is held is evicted down to the low-water mark, and ``pressed`` is told."""
        while not self.stopping.is_set():
            self.pressure.wake.wait(PRESSURE_PERIOD)
            self.pressure.wake.clear()
            if self.stopping.is_set():
                return
            if self.pressure.under():
                self.trim(int(self.budget * LOW_WATER))
                try:
                    self.pressed()
                except Exception:  # noqa: BLE001 - the poller outlives what it tells
                    pass

    def stop(self) -> None:
        self.stopping.set()
        self.pressure.wake.set()
        self._changed()  # what waits on a change (a version read, the viewer's watcher) sees the stop at once
        if self.thread is not None:  # shutdown waits for a loop that runs
            self.http.shutdown()
        if self.http is not None:
            self.http.server_close()
        self.on_close()
        self.mesher.stop()
        with self.foreign_lock:
            pools, self.reader, self.helpers = (self.reader, self.helpers), None, None
            if self.helpers_idle is not None:
                self.helpers_idle.cancel()
        for pool in pools:
            if pool is not None:
                _end(pool)  # as the mesher's (``Mesher.stop``): a reader loading the kernel too

    # --- documents -------------------------------------------------------------------

    def add(self, path: Path) -> str:
        """The document at ``path`` (or a live model's id) known by its id from now on: its id. Nothing is read
        for it: a read of the engine's own (``document``: an inspection's, a snapshot's, an export's) reads it
        then, and a page reads the file's bytes (``source``)."""
        path = document_key(path)
        ident = document_id(path)
        if isinstance(path, str):
            if not self.holds(ident):
                raise ValueError(f"no document {path} is held")
            return ident
        self.remember(path)
        return ident

    def _load(self, ident: str, path: Path) -> None:
        """The file at ``path`` read and served as document ``ident``, unless it is served already. A STEP is
        read outside the lock (its parse is long, ``_foreign``), every other document served meanwhile;
        two first reads of one file share its one parse."""
        if path.suffix.lower() in FOREIGN:
            with self.load_lock:
                if ident in self.served:
                    return
            served = self._read(ident, path)  # a document that cannot be read is the caller's error
            with self.load_lock:
                if ident not in self.served:
                    self.served[ident] = served
                    self.used[ident] = next(self.uses)
        else:
            with self.load_lock:
                if ident not in self.served:
                    self.served[ident] = self._read(ident, path)  # a document that cannot be read is the caller's error
                    self.used[ident] = next(self.uses)
        self._grown(ident)

    def put(self, path: Path | str, structure: dict[str, Any], shapes: dict[str, Any], *, grow: bool = True) -> str:
        """Serve a document held in memory (a build's, which a worker draws), at ``path`` (a
        file, or a model's id): its structure and each part's shape (or shape bytes) by
        key. No file is read for it. Its id."""
        path = document_key(path)
        ident = document_id(path)
        with self.load_lock:
            self.served[ident] = Served(ident, path, structure, _stat(path), dict(shapes),
                                        {p["key"]: p["name"] for p in structure["prototypes"]})
            self.used[ident] = next(self.uses)
        self._changed()
        if grow:
            self._grown(ident)
        return ident

    def keep_preview(self, ident: str, version: str, xbf: bytes) -> None:
        """A preview of a model at other values (``parameters.Previewing``), held for the page that asked under its
        own id: its version and its document as an ``.xbf``'s bytes, which the worker that built it serialised and
        its page reads (``preview_source``); never the model's document, its version or its record."""
        with self.load_lock:
            self.previews[ident] = version
            self.preview_xbf[ident] = xbf

    def drop_previews(self, idents: Any) -> None:
        """Previews let go (``parameters.Previewing``): what a page reads of them from now on is not found."""
        with self.load_lock:
            for ident in idents:
                self.previews.pop(ident, None)
                self.preview_xbf.pop(ident, None)
                self.preview_reads.pop(ident, None)

    def preview_read(self, ident: str) -> float:
        """When a page last read preview ``ident`` (``time.monotonic``), 0 for never."""
        with self.load_lock:
            return self.preview_reads.get(ident, 0.0)

    def holds(self, ident: str) -> bool:
        """Whether a document of this id is served, or registered to be (a live model's), or is a
        file this server read once, read again when asked (``document``)."""
        return ident in self.served or ident in self.model_loaders or ident in self.files

    def holds_read(self, ident: str) -> bool:
        """Whether this server holds a read of document ``ident`` now: served, or a live model's (registered); asked
        without starting one."""
        with self.load_lock:
            return ident in self.served or ident in self.model_loaders

    def path_of(self, ident: str) -> Path | str:
        """The path of a file served, or the id of a model served or registered."""
        with self.load_lock:
            found = self.served.get(ident)
            if found is not None:
                return found.path
            if ident in self.model_loaders:
                return ident
            raise KeyError(ident)

    def remember(self, path: Path | str) -> str:
        """An on-disk file a page or a launcher opens, known by its id from now on: its id."""
        found = canonical(path)
        ident = file_id(found)
        with self.load_lock:
            self.files[ident] = found
        return ident

    def file_of(self, ident: str) -> str | None:
        """The canonical path of the on-disk file of id ``ident`` this server knows, else None."""
        with self.load_lock:
            found = self.files.get(ident)
            served = self.served.get(ident)
        if found is None and served is not None and not isinstance(served.path, str):
            found = str(served.path)
        return found

    def register_model(self, ident: str, label: str, load: Callable, version: int) -> str:
        """A live model's document, by its id, opened on demand: ``load`` asks its worker.
        ``label`` names it (its function's name)."""
        with self.load_lock:
            self.model_loaders[ident] = (label, load, version)
            self.model_locks.setdefault(ident, threading.Lock())
        self._changed()
        return ident

    def forget_model(self, ident: str) -> None:
        """What this server holds of document ``ident`` forgotten: its served copy, its loader, the file it knew it by."""
        with self.load_lock:
            self.files.pop(ident, None)
            self.served.pop(ident, None)
            self.inspected.discard(ident)
            self.model_loaders.pop(ident, None)
            self.model_versions.pop(ident, None)
            self.used.pop(ident, None)
        self._changed()

    def listing(self, every: bool = False) -> list[dict[str, Any]]:
        """The documents served, each its id and path; ``every``: with each the bytes it holds, and
        the files it read and evicted too (``state`` ``held`` or ``evicted``)."""
        with self.load_lock:
            if not every:
                return [{"id": ident, "path": str(doc.path)} for ident, doc in self.served.items()]
            found = [{"id": ident, "path": str(doc.path), "state": "held", "bytes": doc.size}
                     for ident, doc in self.served.items()]
            found += [{"id": ident, "path": path, "state": "evicted", "bytes": 0}
                      for ident, path in self.files.items() if ident not in self.served]
            return found

    def memory(self) -> dict[str, Any]:
        """What the budget counts: the documents' bytes, the tessellations', the parts' facts' and the budget's."""
        with self.load_lock:
            documents = sum(doc.size for doc in self.served.values())
        return {"budget": self.budget, "documents": documents, "meshes": self.cache.size,
                "facts": self.facts.size, "evictions": self.evictions}

    # --- the memory budget -------------------------------------------------------------

    def holding(self) -> int:
        """The bytes held under the budget: every served document's, every tessellation's and every part's
        facts'."""
        with self.load_lock:
            documents = sum(doc.size for doc in self.served.values())
        return documents + self.cache.size + self.facts.size

    def _grown(self, spare: str | None = None) -> None:
        """Something was put: past the budget, what is held is evicted (``trim``), never ``spare``
        (the document being served now)."""
        if self.budget is not None and self.holding() > self.budget:
            self.trim(int(self.budget * TRIM), spare)

    def trim(self, target: int, spare: str | None = None) -> list[str]:
        """Evict from memory until what is held is ``target`` bytes or less (the engine's **Document
        lifetime**): tessellations first, least recently used first, then the parts' facts, then documents,
        least recently used first -- never a document a page watches, nor its tessellations or facts, nor
        ``spare``.
        Every document is read again from where it is kept (a file from its file, a model's from its worker,
        or its ``.xbf`` once no worker holds it). The ids evicted."""
        evicted: list[str] = []
        with self.trim_lock:
            watched = self.watched()
            with self.load_lock:
                kept = {ident for ident in watched if ident in self.served}
                if spare is not None:
                    kept.add(spare)
                spared = {self.served[ident].held.get(key, key) for ident in kept if ident in self.served
                          for key in self.served[ident].shapes}
            total = self.holding()
            for held in (self.cache, self.facts):
                for key in held.oldest():
                    if total <= target:
                        break
                    if key.split("@", 1)[0] not in spared:  # a part's facts' key names the part first (``_held``)
                        total -= held.evict(key)
            with self.load_lock:
                order = sorted((ident for ident in self.served if ident not in kept),
                               key=lambda ident: self.used.get(ident, 0))
                for ident in order:
                    if total <= target:
                        break
                    doc = self.served.pop(ident)
                    self.model_versions.pop(ident, None)
                    self.used.pop(ident, None)
                    self.evictions += 1
                    total -= doc.size
                    evicted.append(ident)
                if evicted:
                    # A STEP read is held by its bytes for the documents served of it: theirs go with them.
                    with self.foreign_lock:
                        self.foreign.clear()
        if evicted:
            self._changed()
        return evicted

    def _read(self, ident: str, path: Path) -> Served:
        if path.suffix.lower() in FOREIGN:
            return self._read_step(ident, path)
        if self.isolated:
            try:
                structure, version, shapes, names = self._readers().submit(_read_document, str(path)).result()
            except concurrent.futures.BrokenExecutor:  # the reader died mid-read
                with self.foreign_lock:
                    self.reader = None  # the next read starts a reader afresh
                raise ValueError(f"the reader exited reading {plain(path.name)}") from None
            return Served(ident, path, _closed(structure, path), version, shapes, names, claimed=True)
        from cad.engine.document import Loaded

        loaded = Loaded(path)
        return Served(ident, path, _closed(loaded.structure(), path), loaded.version,
                      {p.key: p.shape for p in loaded.prototypes}, {p.key: p.name for p in loaded.prototypes},
                      claimed=True)

    def _read_step(self, ident: str, path: Path) -> Served:
        """A STEP served: its read (``_foreign``), named and versioned as this file."""
        read, stat = self._foreign(path, ident)
        structure = {**read["structure"], "path": str(path), "version": stat[0],
                     "read": {"seconds": read["seconds"], "process": read["process"]}}
        return Served(ident, path, structure, stat, dict(read["shapes"]),
                      {prototype["key"]: prototype["name"] for prototype in structure["prototypes"]})

    def drawing(self, path: Path | str) -> tuple[bytes, dict[str, tuple[int, int]]]:
        """The DXF at ``path`` drawn by cad-occt in a reader process (``_read_drawing``), as a STEP is read: by the
        reader, or beside a read under way by a helper (``_reading``). Its drawing's JSON and the file's state read,
        for a still of it (``render/drawing.py``); nothing is kept here."""
        path = Path(path)
        stat = _stat(path)
        if stat is None:
            raise FileNotFoundError(f"no drawing {path}")
        lane = self._reading(stat[1])
        try:
            pool = self._readers() if lane == "reader" else self._helpers()
            return pool.submit(_read_drawing, str(path)).result()
        except concurrent.futures.BrokenExecutor:  # the reader died mid-read
            with self.foreign_lock:
                setattr(self, lane, None)  # the next read starts one afresh
            raise ValueError(f"the reader exited reading {plain(path.name)}") from None
        finally:
            self._read_done(lane)

    def _readers(self) -> concurrent.futures.ProcessPoolExecutor:
        """The reader processes: one at a time, each gone after its read (with what the parse
        left in its memory), the next started and warm meanwhile."""
        with self.foreign_lock:
            if self.reader is not None and getattr(self.reader, "_broken", False):
                self.reader.shutdown(wait=False, cancel_futures=True)  # a child died; it serves no one now
                self.reader = None
            if self.reader is None:
                self.reader = _process_pool(1, initializer=_helper_ready, max_tasks_per_child=1)
            return self.reader

    def _helpers(self) -> concurrent.futures.ProcessPoolExecutor:
        """The reader's helpers (the module docstring): ``READERS - 1`` processes, started as reads
        need them, each gone after ``HELPER_READS`` reads."""
        with self.foreign_lock:
            if self.helpers is not None and getattr(self.helpers, "_broken", False):
                self.helpers.shutdown(wait=False, cancel_futures=True)
                self.helpers = None
            if self.helpers is None:
                self.helpers = _process_pool(max(1, READERS - 1), initializer=_helper_ready,
                                             max_tasks_per_child=HELPER_READS)
            return self.helpers

    def _reading(self, size: int) -> str:
        """Where a read of a file of ``size`` bytes goes, counted as under way: the reader when it is
        free, a file too large for a helper, or under memory pressure; else a helper."""
        under = READERS > 1 and size <= HELPER_BYTES and self.pressure.under()
        with self.foreign_lock:
            lane = "helpers" if READERS > 1 and self.reading["reader"] and size <= HELPER_BYTES and not under else "reader"
            if lane == "reader":
                self.reading["reader"] += 1
            self.reading["all"] += 1
            if self.helpers_idle is not None:
                self.helpers_idle.cancel()
                self.helpers_idle = None
        return lane

    def _read_done(self, lane: str) -> None:
        """A read's end: once none is under way, the helpers go ``HELPERS_LINGER`` seconds later unless
        another read comes first."""
        with self.foreign_lock:
            if lane == "reader":
                self.reading["reader"] -= 1
            self.reading["all"] -= 1
            if self.reading["all"] or self.helpers is None or self.stopping.is_set():
                return
            self.helpers_idle = threading.Timer(HELPERS_LINGER, self._let_helpers_go)
            self.helpers_idle.daemon = True
            self.helpers_idle.start()

    def _let_helpers_go(self) -> None:
        with self.foreign_lock:
            if self.reading["all"]:
                return
            helpers, self.helpers, self.helpers_idle = self.helpers, None, None
        if helpers is not None:
            helpers.shutdown(wait=False, cancel_futures=True)

    def _foreign(self, path: Path, ident: str | None = None) -> tuple[dict[str, Any], tuple]:
        """The read of the STEP at ``path`` and the file state it is of: held by the file's
        bytes, else read by a reader process -- once, however many ask for it meanwhile. With
        ``ident``, the document the read is for hears the import's stages (``importing``)."""
        stat = _stat(path)
        if stat is None:
            raise FileNotFoundError(f"no document {path}")
        digest = _digest(path)
        with self.foreign_lock:
            found = self.foreign.get(digest)
            if found is not None:
                self.foreign.move_to_end(digest)
                return found, stat
            reading = self.foreign_reads.get(digest)
            owner = reading is None
            if owner:
                reading = self.foreign_reads[digest] = concurrent.futures.Future()
        if not owner:
            return reading.result(), stat
        started = time.monotonic()
        last: dict[str, Any] | None = None
        counts = os.path.join(tempfile.gettempdir(), f"cadgen-import-{digest[:16]}-{os.getpid()}.json") if ident else None
        if ident is not None:
            last = self._import_frame(path, started, "read", f"{path.name} ({_megabytes(stat[1])})")
            self.importing(ident, last)
        try:
            lane = self._reading(stat[1])
            try:
                pool = self._readers() if lane == "reader" else self._helpers()
                future = pool.submit(_read_foreign, str(path), digest, counts)
                read, last = self._await_import(future, ident, path, started, counts, last)
            except concurrent.futures.BrokenExecutor:  # the reader died mid-read
                with self.foreign_lock:
                    setattr(self, lane, None)  # the next read starts one afresh
                raise ValueError(f"the STEP reader exited reading {plain(path.name)}") from None
            finally:
                self._read_done(lane)
        except BaseException as error:
            with self.foreign_lock:
                self.foreign_reads.pop(digest, None)
            reading.set_exception(error)
            if ident is not None:
                self.importing(ident, None, failed={"model": path.name, "error": str(error), "progress": last})
            raise
        finally:
            for name in (counts, f"{counts}.tmp") if counts else ():
                try:
                    os.remove(name)
                except OSError:
                    pass
        with self.foreign_lock:
            self.foreign_reads.pop(digest, None)
            if _stat(path) == stat:  # held only when the bytes read are the bytes digested
                self.foreign[digest] = read
                while len(self.foreign) > FOREIGN_HELD:
                    self.foreign.popitem(last=False)
        reading.set_result(read)
        if ident is not None:
            self.importing(ident, None)
        return read, stat

    def _await_import(self, future: "concurrent.futures.Future[dict[str, Any]]", ident: str | None, path: Path,
                      started: float, counts: str | None, last: dict[str, Any] | None) -> tuple[dict[str, Any], dict[str, Any] | None]:
        """The reader's result, and the last frame said meanwhile: every ``IMPORT_POLL_SECONDS``
        the counts the reader wrote (``_import_counts``) become a frame, ``collecting parts``,
        ``done`` of ``total``, when they moved."""
        said: dict[str, int] | None = None
        while True:
            try:
                return future.result(timeout=IMPORT_POLL_SECONDS), last
            except concurrent.futures.TimeoutError:
                if ident is None:
                    continue
                now = _import_counts(counts)
                if now is not None and now != said:
                    said = now
                    last = self._import_frame(path, started, "collect", "", said["done"], said["total"])
                    self.importing(ident, last)

    @staticmethod
    def _import_frame(path: Path, started: float, stage: str, detail: str = "", done: int = 0,
                      total: int | None = None) -> dict[str, Any]:
        """A frame of a STEP's import: the progress event (``progress.py``) of kind ``import``, its
        ``job`` the file's name, its ``stage`` ``read`` (the file and its size the detail) or
        ``collect`` (counted where the parts are), its time since the import began."""
        from cad.engine.progress import event

        return event("import", stage, job=path.name, detail=detail, done=done, total=total,
                     elapsed_ms=int((time.monotonic() - started) * 1000))

    def importing(self, ident: str, frame: dict[str, Any] | None, failed: dict[str, Any] | None = None) -> None:
        """A STEP's import, as the document's page hears it on the build's channel (``build_of``):
        its last frame (a progress event of kind ``import``, ``_import_frame``) while it runs, None
        once the document is in, or ``failed`` (``{"model", "error", "progress"}``) when the reader
        could not read it. Its pages are woken."""
        with self.load_lock:
            state = self.builds.setdefault(ident, {"building": None, "failed": None, "progress": 0})
            state.update(building=frame, failed=failed, progress=state["progress"] + 1)
        self._changed()

    def document(self, ident: str, *, fresh: bool = False) -> Served:
        """The document as the server holds it, read from its file again only when some
        other process rewrote the file (and no build is writing it now). A STEP is read
        again in the background (the module docstring): until it is in, this is the last.
        A fresh read for inspection waits for a changed STEP instead. A model's ``.xbf`` that is not the one its
        run left is that file from then on (``model_held``)."""
        if ident in self.model_loaders:
            self.model_held(ident)
        if ident in self.model_loaders:
            # No kernel work on the HTTP thread: the loader asks the owning worker, and one no
            # worker holds any more says so (``NotHeld``): nothing is run to bring it back.
            with self.model_locks[ident]:
                _label, load, version = self.model_loaders[ident]
                with self.load_lock:
                    doc = self.served.get(ident) if self.model_versions.get(ident) == version else None
                    if doc is not None:
                        self.used[ident] = next(self.uses)
                if doc is None:
                    structure, shapes = load()
                    with self.load_lock:  # held at its version before it can be evicted
                        doc = self.served[self.put(ident, structure, shapes, grow=False)]
                        self.model_versions[ident] = version
                    self._grown(ident)
            return doc
        if ident not in self.served and ident in self.files:
            self._load(ident, Path(self.files[ident]))  # a file first read, or evicted and read again: reading runs no code
        with self.load_lock:
            if ident not in self.served and ident in self.files:  # evicted again meanwhile, by another's trim
                self.served[ident] = self._read(ident, Path(self.files[ident]))
            doc = self.served[ident]
            self.used[ident] = next(self.uses)
            path = doc.path
            if not isinstance(path, Path):
                return doc
            stat = _stat(path)
            step = path.suffix.lower() in FOREIGN
            if stat is None:
                if fresh and step:
                    raise ValueError(f"cannot read {plain(path)}")
                return doc
            if stat == doc.stat:
                return doc
            if step:
                if not fresh:
                    if ident not in self.rereading and self.unreadable.get(ident, ()) != stat:
                        self.rereading.add(ident)
                        threading.Thread(target=self._reread, args=(ident, doc, stat), daemon=True).start()
                    return doc
            else:
                doc = self.served[ident] = self._read(ident, path)
        if step:
            # The reader shares an import of the same bytes with any background read.
            doc = self._read_step(ident, path)
            with self.load_lock:
                if doc.stat != _stat(path):
                    raise ValueError(f"{path} changed during inspection; inspect it again")
                self.served[ident] = doc
        self._changed()
        self._grown(ident)
        return doc

    # --- what a page reads: a document's bytes and its version ------------------------------

    def version_of(self, ident: str) -> str:
        """The version of document ``ident`` as its page is shown it, with nothing read: a live model's its
        generation (asked of no worker); a file's -- an ``.xbf``, a STEP -- its state now (``ids.stamp``, one
        ``stat``); a document held in memory alone (a build's, drawn) its own. ``NotHeld`` for an id
        that names nothing."""
        if ident in self.model_loaders:
            self.model_held(ident)
        with self.load_lock:
            loader = self.model_loaders.get(ident)
            if loader is not None:
                return str(loader[2])
            path = self.files.get(ident)
            doc = self.served.get(ident)
        if path is None:
            if doc is None:
                raise NotHeld(f"no document {ident} is held")
            return doc.version
        try:
            return stamp(os.stat(path))
        except OSError:
            raise NotHeld(f"no document {ident} is held") from None

    def source_version(self, ident: str, stat: os.stat_result) -> str:
        """The version of the bytes of document ``ident``'s file in the state ``stat`` (the opened file's): a live
        model's generation while they are the ``.xbf`` its run left (``model_written``), else that file state
        (``ids.stamp``): bytes another process wrote since, or a build writes now, are no generation's yet."""
        found = stamp(stat)
        with self.load_lock:
            loader = self.model_loaders.get(ident)
        if loader is not None and self.model_written(ident) == found:
            return str(loader[2])
        return found

    def preview_source(self, ident: str) -> tuple[bytes, str]:
        """A preview's document as an ``.xbf``'s bytes (the worker that built it serialised it,
        ``keep_preview``) and its version; ``NotHeld`` for one let go, or never made."""
        with self.load_lock:
            data = self.preview_xbf.get(ident)
            version = self.previews.get(ident)
            if data is not None:
                self.preview_reads[ident] = time.monotonic()
        if data is None or version is None:
            raise NotHeld("no such preview: the page's values were reset, or the document changed since")
        return data, version

    def live_parameters(self, ident: str, version: str) -> list[dict[str, Any]] | None:
        """What only the live worker that built model document ``ident`` at ``version`` knows of its parameters,
        each by name: whether the page may change it (``writable``), why not (``reason``) and the file that
        spells it (``source``) -- ``parameters.served`` of that worker's rows; None where no live worker built
        that version (every parameter the document records is then read-only, ``no_worker``)."""
        if ident not in self.model_loaders:
            return None
        from cad.engine import parameters

        try:
            live = self.parameters(ident, version)
        except Exception:  # noqa: BLE001 - what no worker can say is said not writable, never a failed read
            live = None
        if not live or not isinstance(live.get("rows"), list):
            return None
        return [{key: row[key] for key in ("name", "writable", "reason", "source")}
                for row in parameters.served(live["rows"], live=live)]

    def _reread(self, ident: str, doc: Served, stat: tuple) -> None:
        """A served STEP whose file changed, read again and put in place of ``doc``: the page
        waiting on the version is answered then. A file that cannot be read as it stands (a
        writer midway, garbage) is tried again once it changes."""
        fresh = None
        try:
            fresh = self._read(ident, doc.path)
        except Exception:  # noqa: BLE001 - the page keeps the version it has
            pass
        with self.load_lock:
            self.rereading.discard(ident)
            if fresh is None:
                self.unreadable[ident] = stat
            else:
                self.unreadable.pop(ident, None)
                if self.served.get(ident) is doc:
                    self.served[ident] = fresh
        self._changed()

    def _ids(self, texts: Any) -> list[str]:
        """The served documents among ``texts`` (ids or paths), by id."""
        found = []
        for text in texts:
            try:
                ident = document_id(text)
            except (OSError, ValueError):
                continue
            if self.holds(ident):
                found.append(ident)
        return found

    def _changed(self) -> None:
        with self.changed:
            self.generation += 1
            self.changed.notify_all()

    def held_as(self, doc: Served, key: str) -> str:
        """What part ``key`` of ``doc`` is meshed and measured as (``_kept_by``): its key, or for a key a file's
        claims made of several geometries the key and the digest of the bytes the document holds for it. Found once
        per document; a part the document does not hold is a ``KeyError``."""
        found = doc.held.get(key)
        if found is None:
            if key not in doc.shapes:
                raise KeyError(key)
            found = doc.held[key] = _kept_by(key, self.shape_of(doc, key)) if doc.claimed else key
        return found

    def _unmeshed(self, doc: Served, key: str) -> dict[int, str] | None:
        """The faces of part ``key`` of ``doc`` its mesher left without triangles (``MeshCache.unmeshed``), or None for
        a part not meshed: what it is held as found only where that costs no shape's bytes made for it, or a mesh is
        held under its key."""
        kept = doc.held.get(key)
        if kept is None:
            shape = doc.shapes.get(key)
            if shape is not None and not isinstance(shape, (bytes, bytearray)) and self.cache.unmeshed(key) is None:
                return None
            kept = self.held_as(doc, key)
        return self.cache.unmeshed(kept)

    def shape_of(self, doc: Served, key: str) -> Any:
        """A part's shape bytes, from the document, or -- for one no process sent -- from
        its file, read once to fill every shape it lacks."""
        found = doc.shape_data(key)
        if found is None:
            with self.load_lock:
                read = self._read(doc.ident, doc.path)
                for missing, shape in read.shapes.items():
                    doc.shapes.setdefault(missing, shape)
                    if doc.shapes[missing] is None:
                        doc.shapes[missing] = shape
                doc._size = None
            found = doc.shape_data(key)
        if found is None:
            raise KeyError(f"no shape for part {key}")
        return found

    def structure(self, doc: Served) -> dict[str, Any]:
        """The document's structure, each part held with the faces its mesher left
        without triangles (``unmeshed``, ordinals) and ``BRepCheck``'s verdict on each, and the
        parameters it records (``parameters.served``: ``[]`` for none), each said writable only where
        the live worker that built a model's document recorded where the code spells its value."""
        from cad.engine import parameters

        found = dict(doc.structure)
        model = doc.ident in self.model_loaders
        live = None  # a document served from its ``.xbf`` is a model's no live worker holds (``no_worker``)
        if model:
            try:
                live = self.parameters(doc.ident, doc.version)
            except Exception:  # noqa: BLE001 - what no worker can say is said not writable, never a failed read
                live = None
        found["parameters"] = parameters.served(doc.structure.get("parameters"), live=live)
        found["prototypes"] = prototypes = []
        for prototype in doc.structure["prototypes"]:
            unmeshed = self._unmeshed(doc, prototype["key"])
            if unmeshed is not None:
                prototype = {**prototype, "unmeshed": sorted(unmeshed),
                             "unmeshedCheck": {str(ordinal): text for ordinal, text in sorted(unmeshed.items())}}
            prototypes.append(prototype)
        return found

    def building(self, frame: dict[str, Any], documents: list[str]) -> None:
        """A build's progress frame (``progress.py``, a progress event of kind ``build``): each served
        model document among ``documents`` (the ones the build is building) is being built, as the
        frame says, and its pages are woken. A file the frame's ``outputs`` name is no document of
        the build's."""
        with self.load_lock:
            hit = self._ids(documents)
            for ident in hit:
                state = self.builds.setdefault(ident, {"building": None, "failed": None, "progress": 0})
                state.update(building=frame, failed=None, progress=state["progress"] + 1)
        if hit:
            self._changed()

    def built(self, outcomes: dict[str, dict[str, Any] | None]) -> None:
        """Builds that answered: per model document they built (its id), None when its model built,
        else what failed (``{"model", "error", "reportable", "progress"}``; ``reportable``: a mistake in
        cadgen's own code, the daemon's ``_reportable``). Those served are built
        no longer; their pages are woken."""
        hit = False
        with self.load_lock:
            for text, failed in outcomes.items():
                for ident in self._ids([text]):
                    state = self.builds.setdefault(ident, {"building": None, "failed": None, "progress": 0})
                    state.update(building=None, failed=failed, progress=state["progress"] + 1)
                    hit = True
        if hit:
            self._changed()

    def build_of(self, ident: str) -> dict[str, Any]:
        """A served document's build, by its id: ``building``, ``failed`` and their ``progress`` count."""
        with self.load_lock:
            return dict(self.builds.get(ident) or {"building": None, "failed": None, "progress": 0})

    def wait(self, ident: str, after: str | None, seconds: float, progress: int | None = None, *,
             page: bool = False) -> str:
        """The document's version (``version_of``: nothing is read for it) once it is not ``after``, or its
        build's ``progress`` count is not ``progress`` (when given), or after ``seconds``. ``page``: a browser
        page asks. The document is watched while it waits (``watch``)."""
        self.watch(ident, page)
        try:
            return self._wait(ident, after, seconds, progress)
        finally:
            self.unwatch(ident, page)

    def watch(self, ident: str, page: bool = False) -> None:
        """Document ``ident`` watched (law 18: its worker kept), until ``unwatch``: by a browser page (``page``),
        which shows it there (``in_page``), or by an app's view."""
        with self.watch_lock:
            self.watchers[ident] = self.watchers.get(ident, 0) + 1
            self.synced[ident] = time.monotonic()
            if page:
                self.shown[ident] = self.shown.get(ident, 0) + 1
                self.paged[ident] = self.synced[ident]

    def unwatch(self, ident: str, page: bool = False) -> None:
        """One ``watch`` of document ``ident`` over: it counts as watched for ``LIVE`` seconds more, as shown in a
        page where a page watched it."""
        with self.watch_lock:
            for counts in (self.watchers, self.shown) if page else (self.watchers,):
                left = counts.get(ident, 0) - 1
                if left > 0:
                    counts[ident] = left
                else:
                    counts.pop(ident, None)
            self.synced[ident] = time.monotonic()
            if page:
                self.paged[ident] = self.synced[ident]
        self.touch()

    def page_opening(self, document: str) -> None:
        """A browser was opened on ``document``'s page (its id or path): it counts as shown there
        for ``PAGE_OPENING`` seconds, until the page reads it."""
        try:
            ident = document_id(document)
        except (OSError, ValueError):
            return
        with self.watch_lock:
            self.opening[ident] = time.monotonic()

    def in_page(self, document: str) -> bool:
        """Whether a browser page shows ``document`` (its id or path) now: one watches it (``watch``), or read
        its version within ``LIVE`` seconds, or a browser was opened on it within ``PAGE_OPENING``. An MCP
        app's view is not a browser page (``Server.sync``)."""
        try:
            ident = document_id(document)
        except (OSError, ValueError):
            return False
        now = time.monotonic()
        with self.watch_lock:
            self.paged = {key: at for key, at in self.paged.items() if now - at < LIVE}
            self.opening = {key: at for key, at in self.opening.items() if now - at < PAGE_OPENING}
            return ident in self.shown or ident in self.paged or ident in self.opening

    def sync(self, document: str) -> None:
        """A connected app's heartbeat (its document's id, path or address), even when its
        document version has not changed."""
        for ident in self._ids([document]):
            with self.watch_lock:
                self.synced[ident] = time.monotonic()
            self.touch()

    def watched(self) -> set[str]:
        """The ids of documents watched now (``watch``: a page's event stream, a version read) or in the last LIVE
        seconds, or synced in them.

        This lock is independent of document loading and the worker pool: retirement must
        not wait for a document's reader, nor take their locks in the opposite order.
        """
        now = time.monotonic()
        with self.watch_lock:
            self.synced = {ident: at for ident, at in self.synced.items() if now - at < LIVE}
            return set(self.watchers) | self.synced.keys()

    def _wait(self, ident: str, after: str | None, seconds: float, progress: int | None) -> str:
        deadline = time.monotonic() + seconds
        while True:
            generation = self.generation
            version = self.version_of(ident)
            left = deadline - time.monotonic()
            if after is None or version != after or left <= 0 or (
                    progress is not None and self.build_of(ident)["progress"] != progress):
                return version
            with self.changed:
                # Woken by a document put in place or a build's progress; the file is looked at twice a second.
                self.changed.wait_for(lambda: self.generation != generation, timeout=min(left, 0.5))

    def element(self, key: str, data: bytes, method: str, args: tuple = ()) -> Any:
        """What cad-occt measures of a part from its shape bytes (``_topology_fact``): in a pool process, in its
        ``FACT`` queue ahead of every mesh waiting, for the daemon's server (no kernel work in its threads); in this
        process for a server of its own (a render process's, a test's)."""
        if self.isolated:
            return self.mesher.run(_topology_fact, key, data, method, args, priority=FACT).result()
        return _topology_fact(key, data, method, args)

    # --- the parts' facts --------------------------------------------------------------

    def measure(self, doc: Served, keys: Any = None, *, wait: bool = True,
                counted: Callable[[int, int, str], None] | None = None) -> dict[str, Any]:
        """Each part's facts as a whole (cad-occt's ``vc_measure``: its volume, solids and box in its own
        frame), by its key: of ``keys`` of ``doc``, else of every part it holds. From the memo by
        geometry key (``facts``); a part no one measures yet is measured now, the document's together
        in batches of about ``FACT_BYTES`` of shape bytes (``_batches``; at most ``FACT_PROCESSES_COLD``
        of them while no snapshot has warmed the pool) -- each a job in the pool's
        facts queue, ahead of every mesh, or in this process for a server of its
        own -- and each part once, however many ask. ``wait``: answered once every one is in, and
        ``counted(done, total, key)`` told as they come in: the ones held already at once, then each
        as the pool answers its batch (the summary's ``inspect-measure`` count) -- and the document is
        an inspected one from then on (``inspected``, ``measure_later``); else answered with those held
        now. A part the document does not hold is a ``KeyError``."""
        wanted = list(dict.fromkeys(doc.shapes if keys is None else keys))
        unknown = [key for key in wanted if key not in doc.shapes]
        if unknown:
            raise KeyError(f"no part {unknown[0]}")
        if wait:
            with self.load_lock:
                self.inspected.add(doc.ident)
        found: dict[str, Any] = {}
        waiting: dict[str, concurrent.futures.Future] = {}
        fresh: list[str] = []
        try:
            kept = {key: self.held_as(doc, key) for key in wanted}  # each part's facts by what it is (``_kept_by``)
        except KeyError as error:
            raise KeyError(f"no shape for part {error.args[0]}") from None
        with self.facts.lock:
            for key in wanted:
                held = self.facts.items.get(_held(kept[key]))
                if held is not None:
                    self.facts.items.move_to_end(_held(kept[key]))
                    found[key] = held
                    continue
                measuring = self.facts.pending.get(_held(kept[key]))
                if measuring is None:
                    measuring = self.facts.pending[_held(kept[key])] = concurrent.futures.Future()
                    fresh.append(key)
                waiting[key] = measuring
        if fresh:
            self._measure(doc, fresh)
        if not wait:
            return found

        def tell(key: str) -> None:
            nonlocal counted
            if counted is not None:
                try:
                    counted(len(found), len(wanted), key)
                except Exception:  # noqa: BLE001 - saying how far it is never fails the measurement
                    counted = None

        if found:
            tell(next(reversed(found)))
        by_future = {measuring: key for key, measuring in waiting.items()}
        for measuring in concurrent.futures.as_completed(by_future):
            found[by_future[measuring]] = measuring.result()
            tell(by_future[measuring])
        return {key: found[key] for key in wanted}

    def _measure(self, doc: Served, keys: list[str]) -> None:
        """Parts ``keys`` of ``doc``, which this call alone measures (``measure``): each one's future
        settled with its facts, or with why it could not be. Each is measured and held as what it is
        (``held_as``)."""
        try:
            parts = [(self.held_as(doc, key), self.shape_of(doc, key)) for key in keys]
        except BaseException as error:  # noqa: BLE001 - a part with no shape: every asker hears why
            self._measured([doc.held.get(key, key) for key in keys], None, error)
            return
        if not self.isolated:
            for key, data in parts:
                try:
                    facts = self.element(key, data, "measured")  # its faces' boxes made once, with its picks'
                except BaseException as error:  # noqa: BLE001 - the kernel's refusal is the asker's answer
                    self._measured([key], None, error)
                    continue
                self._measured([key], [(key, facts)])
            return
        spread = self.mesher.workers if self.mesher.warm else min(self.mesher.workers, FACT_PROCESSES_COLD)
        for batch in _batches(parts, spread):
            batch_keys = [key for key, _data in batch]
            future = self.mesher.run(_measured, batch, priority=FACT)

            def settle(done: concurrent.futures.Future, batch_keys: list[str] = batch_keys) -> None:
                if done.cancelled():
                    self._measured(batch_keys, None, concurrent.futures.CancelledError())
                elif done.exception() is not None:
                    self._measured(batch_keys, None, done.exception())
                else:
                    self._measured(batch_keys, done.result())

            future.add_done_callback(settle)

    def _measured(self, keys: list[str], found: list[tuple[str, dict[str, Any]]] | None,
                  error: BaseException | None = None) -> None:
        """A batch measured (``found``), or not (``error``): held by what each part is (``keys``: ``held_as``), and
        every asker answered."""
        facts = dict(found or [])
        with self.facts.lock:
            settled = [(key, self.facts.pending.pop(_held(key), None)) for key in keys]
            if error is None:
                for key in keys:
                    self.facts._put(_held(key), facts[key])
        for key, measuring in settled:
            if measuring is None:
                continue
            if error is None:
                measuring.set_result(facts[key])
            else:
                measuring.set_exception(error)
        self._grown()

    def measure_later(self, idents: list[str], settled: Callable[[], bool] | None = None) -> threading.Thread | None:
        """Model documents a build just registered (their ids) that an inspection has measured before
        (``inspected``), measured again before anyone asks: each one read at its new version off the
        build's thread (``document``: the read its page's next look makes), and its parts not
        measured yet -- those whose geometry key the build changed -- sent to the pool's facts queue,
        ahead of queued meshes (``measure``). A document no inspection measured is left alone:
        nothing is read or measured and no pool process starts for it; its first inspection measures
        what it asks for. It waits first until ``settled`` says so (the daemon's: the build's worker
        free a moment, no request waiting for it), so the read never delays the next build of a
        program calling its models one after another. A document already waiting here is measured
        once, at the version it has then. The thread that reads and measures them, or None when there
        are none."""
        with self.load_lock:
            known = [ident for ident in dict.fromkeys(idents) if ident in self.model_loaders
                     and ident in self.inspected and ident not in self.measuring]
            self.measuring.update(known)
        if not known or self.stopping.is_set():
            with self.load_lock:
                self.measuring.difference_update(known)
            return None

        def measure() -> None:
            try:
                while settled is not None and not settled():
                    if self.stopping.wait(MEASURE_POLL):
                        return
                for ident in known:
                    with self.load_lock:
                        self.measuring.discard(ident)  # a build from now on waits for its own turn
                    try:
                        self.measure(self.document(ident), wait=False)
                    except Exception:  # noqa: BLE001 - what is not measured now is measured when asked
                        continue
            finally:
                with self.load_lock:
                    self.measuring.difference_update(known)

        thread = threading.Thread(target=measure, name="cad-measure-later", daemon=True)
        thread.start()
        return thread

    # --- meshing ---------------------------------------------------------------------

    def _submit(self, key: str, data: bytes, mode: str | None) -> concurrent.futures.Future:
        """The part's mesh, running or started: a future of its buffer, unmeshed faces and
        seconds, whose result is held as soon as it is ready."""
        with self.cache.lock:
            future = self.cache.pending.get(key)
            if future is not None:
                return future
            future = self.cache.pending[key] = self.mesher.submit(data, "processes" if self.isolated else mode)

        def settle(done: concurrent.futures.Future) -> None:
            if not done.cancelled() and done.exception() is None:
                buffer, unmeshed, _seconds = done.result()
                self.cache.put(key, buffer, unmeshed)
            with self.cache.lock:
                if self.cache.pending.get(key) is done:
                    del self.cache.pending[key]

        future.add_done_callback(settle)
        return future

    def _jobs(self, doc: Served) -> list[tuple[str, str, bytes]]:
        """The document's parts not held, each once by what it is (``held_as``), largest first: each its key, what
        it is meshed as and its shape bytes."""
        jobs = {}
        for key in list(doc.shapes):
            kept = self.held_as(doc, key)
            if kept not in jobs and self.cache.get(kept) is None:
                jobs[kept] = (key, self.shape_of(doc, key))
        return sorted(((key, kept, data) for kept, (key, data) in jobs.items()), key=lambda item: -len(item[2]))

    def mesh_all(self, doc: Served, mode: str | None) -> dict[str, Any]:
        """Mesh every part of a document not held yet, all at once, largest first."""
        started = time.perf_counter()
        jobs = self._jobs(doc)
        futures = {(key, kept): self._submit(kept, data, mode) for key, kept, data in jobs}
        timings = []
        total_bytes = triangles = unmeshed_faces = 0
        for (key, kept), future in futures.items():
            data, unmeshed, seconds = future.result()
            # result() can wake before _submit's callback publishes the buffer.
            # mesh_all promises its callers every mesh is already in the cache.
            self.cache.put(kept, data, unmeshed)
            total_bytes += len(data)
            triangles += _triangles(data)
            unmeshed_faces += len(unmeshed)
            timings.append((seconds, doc.names.get(key, key)))
        timings.sort(reverse=True)
        each = [seconds for seconds, _name in timings]
        return {"parts": len(doc.shapes), "meshed": len(futures), "seconds": round(time.perf_counter() - started, 4),
                "bytes": total_bytes, "triangles": triangles, "unmeshed": unmeshed_faces,
                "mode": mode or self.mesher.mode, "workers": self.mesher.workers,
                "per_part": {"sum": round(sum(each), 4), "max": round(each[0], 4) if each else 0.0,
                             "median": round(each[len(each) // 2], 4) if each else 0.0,
                             "slowest": [[name, round(seconds, 4)] for seconds, name in timings[:5]]}}

    # --- routes ----------------------------------------------------------------------

    def route(self, handler: BaseHTTPRequestHandler, method: str) -> None:
        """A read in the engine's own vocabulary (the module docstring), answered onto ``handler``: what its page
        reads relayed (a document's version, the look), and what the engine's own clients read through the door
        (``read``: a document's structure, its parts' facts, an element's)."""
        parsed = urlparse(handler.path)
        parts = [unquote(part) for part in parsed.path.removeprefix("/").split("/")] if parsed.path != "/" else []
        query = parse_qs(parsed.query)
        try:
            if method not in ("GET", "HEAD"):
                handler.send_response(405)
                handler.send_header("Allow", "GET, HEAD")
                handler.send_header("Content-Type", "application/json")
                body = json.dumps({"error": "Method not allowed"}).encode()
                handler.send_header("Content-Length", str(len(body)))
                handler.end_headers()
                if handler.command != "HEAD":
                    handler.wfile.write(body)
                return
            if parts == ["api", "docs"]:
                return self.json(handler, self.listing())
            # The look's environment image, at the path its record advertises (``LOOK.json``'s
            # ``environment.url``): the engine's API's own, which the daemon's listener relays as it is.
            if parts == ["api", "v1", "look", "environment"]:
                return self.send(handler, 200, LOOK.environment_path.read_bytes(), "image/vnd.radiance")
            ident = parts[2] if len(parts) >= 3 else ""
            if parts[:2] == ["api", "doc"] and ident in self.files and not os.path.isfile(self.files[ident]):
                self.forget_model(ident)  # its file is gone: the id names nothing, whatever a worker holds
            if parts[:2] == ["api", "doc"] and is_id(ident) and not self.holds(ident) and self.locate(ident) is None:
                raise NotHeld(f"no document {ident} is held")
            if parts[:2] == ["api", "doc"] and self.holds(ident):
                if len(parts) == 4 and parts[3] == "version":
                    after = (query.get("after") or [None])[0]
                    seconds = float((query.get("wait") or ["0"])[0] or 0)
                    if not math.isfinite(seconds):  # a NaN would never time out, an infinity never end
                        raise ValueError("wait is a number of seconds")
                    seconds = min(max(seconds, 0.0), WAIT_LIMIT)
                    given = (query.get("progress") or [""])[0]
                    try:
                        version = self.wait(ident, after, seconds, int(given) if given.isdigit() else None,
                                            page=bool(getattr(handler, "page", False)))
                    except KeyError:
                        if self.holds(ident):
                            raise
                        # Forgotten while the page waited (the home's Remove): not held, as every read of it is now.
                        raise NotHeld(f"no document {ident} is held") from None
                    build = self.build_of(ident)
                    # What the page cannot read in the document's bytes: its parameters' live facts, of this version.
                    return self.json(handler, {"version": version, **build,
                                               "parameters": self.live_parameters(ident, version)})
                doc = self.document(ident, fresh=getattr(handler, "fresh", False))
                version = getattr(handler, "version", None)
                if version is not None and version != doc.version:
                    return self.error(handler, 409, f"{doc.path} changed during inspection; inspect it again")
                if len(parts) == 3:
                    return self.json(handler, self.structure(doc))
                if len(parts) == 4 and parts[3] == "volumes":
                    # Each part's facts as a whole, by key: every part's, or the ``keys`` named; a read
                    # through the door told how far it is as they come in (``read``'s ``counted``).
                    given = (query.get("keys") or [""])[0]
                    keys = [key for key in given.split(",") if key] if given else None
                    if keys is not None and any(key not in doc.shapes for key in keys):
                        return self.error(handler, 404, "no such part")
                    return self.json(handler, self.measure(doc, keys, counted=getattr(handler, "counted", None)))
                if len(parts) == 7 and parts[3] == "part" and parts[5] in ("face", "edge", "vertex") \
                        and parts[6].isdigit():
                    if parts[4] not in doc.shapes:
                        return self.error(handler, 404, "no such part")
                    return self.fact(handler, doc, parts[4], parts[5], int(parts[6]))
            self.error(handler, 404, "not found")
        except (BrokenPipeError, ConnectionResetError):
            pass
        except NotHeld as error:  # no worker, no file
            self.error(handler, 404, str(error))
        except ValueError as error:  # a body or query not of its shape, a document that does not read
            self.error(handler, 400, str(error))
        except Exception as error:  # noqa: BLE001 - a request's failure is its answer
            self.error(handler, 500, f"{type(error).__name__}: {error}")

    def fact(self, handler: BaseHTTPRequestHandler, doc: Served, key: str, kind: str, ordinal: int) -> None:
        """What the kernel measures of one face, edge or vertex of a part, now."""
        try:
            found = self.element(key, self.shape_of(doc, key), kind, (ordinal,))
        except KeyError as error:
            return self.error(handler, 404, str(error.args[0]))
        if kind == "face":
            unmeshed = self._unmeshed(doc, key)
            found["meshed"] = None if unmeshed is None else ordinal not in unmeshed
        if doc.ident in self.model_loaders:
            found["made_by"] = self.made_by(doc, key, kind, ordinal)  # a file names no model: none
        self.json(handler, found)

    def made_by(self, doc: Served, key: str, kind: str, ordinal: int) -> dict[str, Any] | None:
        """What made an element of a model's document, from the worker that built it
        (``provenance``), when the name it gives is the one the served document holds: None for a
        document no live worker built, or whose served version that worker's last build is not."""
        if self.provenance is None:
            return None
        try:
            found = self.provenance(doc.ident, key, kind, ordinal)
        except Exception:  # noqa: BLE001 - provenance never fails the facts
            return None
        prototype = next((p for p in doc.structure["prototypes"] if p["key"] == key), None)
        if not found or prototype is None or prototype.get(f"{kind}Names", {}).get(str(ordinal)) != found.get("name"):
            return None
        return found

    # --- responses -------------------------------------------------------------------

    def read(self, path: str, counted: Callable[[int, int, str], None] | None = None, *,
             fresh: bool = False, version: str | None = None) -> tuple[int, bytes]:
        """A document read (``GET /api/doc/<id>...``) answered in process: its status and body. What a
        client of the daemon asks through its door (``inspect``), so a shell that may not open a
        loopback socket reads it all the same. ``counted``: a read of the parts' facts
        (``.../volumes``) tells it each part's as it comes in (``measure``). ``fresh`` waits for a
        rewritten STEP, and ``version`` refuses to read facts from a different revision."""
        import io

        class Reading:
            command = "GET"
            headers: dict[str, str] = {}

            def __init__(self) -> None:
                self.path = path
                self.counted = counted
                self.fresh, self.version = fresh, version
                self.status = 200
                self.rfile = io.BytesIO()
                self.wfile = io.BytesIO()

            def send_response(self, status: int) -> None:
                self.status = status

            def send_header(self, _name: str, _value: str) -> None:
                pass

            def end_headers(self) -> None:
                pass

        reading = Reading()
        self.touch()
        self.route(reading, "GET")  # type: ignore[arg-type]
        return reading.status, reading.wfile.getvalue()

    def json(self, handler: BaseHTTPRequestHandler, payload: Any) -> None:
        self.send(handler, 200, json.dumps(payload, separators=(",", ":")).encode(), "application/json")

    def error(self, handler: BaseHTTPRequestHandler, status: int, text: str) -> None:
        self.send(handler, status, json.dumps({"error": text}).encode(), "application/json")

    def send(self, handler: BaseHTTPRequestHandler, status: int, data: bytes, kind: str, *, cache: bool = False) -> None:
        handler.send_response(status)
        handler.send_header("Content-Type", kind)
        handler.send_header("Content-Length", str(len(data)))
        handler.send_header("Cache-Control", "max-age=31536000, immutable" if cache else "no-store")
        # No Access-Control-* header: the viewer's relay of these routes answers every page
        # (``cad_server.viewer.engine_app``).
        handler.end_headers()
        if handler.command != "HEAD":
            handler.wfile.write(data)
