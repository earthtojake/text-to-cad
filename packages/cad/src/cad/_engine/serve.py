"""The engine's documents: held in memory for the engine's own reads, by id.

A page reads a document's bytes itself (an ``.xbf``'s or a STEP's file, a preview's ``.xbf``: ``cad_server.viewer``'s
document routes) and derives what it draws from them; it asks nothing of this module, whose server the viewer's
application holds to know each file by its id (``remember``, ``file_of``), each build (``build_of``), each preview
(``preview_source``) and each document a page shows (``watch``, ``in_page``). The engine's own reads of a document's
file -- an inspection, a still, an export -- are its reader's (``cad._engine.readers``), and nothing of the package
reaches the reads below any more (``route``, ``read``, ``document``, ``measure``, ``mesh_all``, the STEP and DXF
reader processes, ``Mesher``): they stay, with their tests, until they are removed. They read the document here, where
it is held (``Served``) and measured, each by its id (``ids.file_id``: a file's, and so a model's, its ``.xbf``'s, by
which every map here is keyed). In this module's own vocabulary, ``GET /api/doc/<id>`` is one document's structure (``document.Loaded.structure``): its parts with their names,
keys, colours, materials and element names, its instances with world matrices, its tree, and its version, and
for each part already meshed (a snapshot's) the faces its mesher left without triangles (``unmeshed``) with
``BRepCheck``'s verdict on each (``unmeshedCheck``);
``GET /api/doc/<id>/part/<key>/face|edge|vertex/<ordinal>`` is what the kernel measures
of that element, now (libcad's, ``_topology_fact``), and, of an ``.xbf``, ``made_by``: the
element's name, the feature that made it, its operation, and the function, file and line of
that feature's call, read from the record the model's build wrote in the file (``provenance.made_by``),
whether or not a worker that built it lives -- null for an element of a file no build of this
release wrote;
``GET /api/doc/<id>/volumes[?keys=K,...]`` is every part's facts as a whole (or those named), by key -- its
volume in cubic millimetres, what its mass is weighed from, its solids and its box in its own frame
(libcad's ``cad_measure``) -- each measured once and kept by its geometry key (``FactCache``), a document's parts
measured together in batches (``Server.measure``). The structure carries the document's mechanism as
``kinematics`` (``mechanism.block``). The server binds no listener of its own: these routes are answered in
process (``route``), through the door alone.

**A file follows its disk.** A file is read when the engine's own reads first ask for it (``document``;
known by its id, ``add``, nothing is read), and again whenever its modification time or size is not what was
read: they are compared each time the document is asked for. That is all that moves a file's version: whatever
program wrote the file -- a model's run writing the xbf it declares among them -- nothing is sent of it, and a file
names no model. A part whose geometry key the new version shares with the old keeps its tessellation (one cache, by
key).

**A STEP is read in a reader process, held by its bytes.** OCCT's XCAF reader works in many
times the memory of what it makes and its allocator keeps most of it, so the server never
parses a ``.step``/``.stp`` itself: a reader process of its own does (``_read_foreign``, libcad's read of the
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
bytes itself (``cad_server.viewer``'s document routes): opening one for a page reads nothing here. Its structure says
how long the parse took and which process made it (``read``). While a read of a STEP runs, its import says where it
is on the build's own channel (``importing``, read by ``build_of``): progress events of kind ``import`` (``progress.py``) -- ``read`` while the reader
parses the file, its detail the file and its size, then ``collect`` with ``done`` of ``total`` as
the parts' shapes are collected (the reader writes its counts to a file the server reads while it
waits) -- and nothing once the document is in, or what failed.

**A DXF's still draws what libcad reads of it, read in a reader process too** (``drawing``,
``_read_drawing``): by the reader, or by a helper beside a read under way, by the same rules as a STEP's
read; its answer is the drawing's JSON (``cad_drawing``) and the file's state, handed to what draws it
(``render/drawing.py``), and nothing of it is held here.

Meshing runs off the request's thread (``Mesher``), for a snapshot (``mesh_all``) and a part's
``unmeshed`` faces: by default on a pool of processes started as an inspection's facts or a snapshot need
them (never by a build alone, nor by a page, which meshes in itself), and kept warm, each handed one part's
shape bytes, which it meshes with libcad (``_meshed``); or ``inline`` (``CAD_ENGINE_MESH=inline``, a kernel
process's own server), one part after another on one thread, each spread over the kernel's own threads. A
document's parts go to the pool largest first, by their shape bytes (of face count, bounding diagonal and bytes, the
bytes predicted a part's mesh time best), each meshed on one thread of its process: a whole document's wall is set
by its largest part, which the kernel's face parallelism, measured, moved within the noise. The pool takes its jobs
from two queues
(``Mesher.run``): facts (inspection measurements, picked elements, and an inspected document's measurement
after its next build) before every mesh still waiting.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import re
import sys
import threading
import time
import weakref
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable

from cad._engine.said import plain

__all__ = ["MeshCache", "NotHeld", "Pressure", "Server", "memory_budget"]

from cad._engine.addresses import document_id, key as document_key
from cad._engine.ids import canonical, file_id

# How long a document stays watched after its last watch ended or its last sync: a page's stream reconnecting, an
# app's view between two syncs.
LIVE = 90.0
# How long a browser opened on a document's page counts as showing it before the page reads it.
PAGE_OPENING = 30.0


class MeshCache:
    """Part tessellations in memory, by geometry key; with each, the faces its mesher left
    without triangles and why. On its own (a worker's, a still's) the least recently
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


# --- the memory budget ---------------------------------------------------------------------
#
# Everything the daemon holds -- every served document's structure, shape bytes and data, and
# the tessellations -- is held under one budget (the engine's **Document lifetime**). Past it,
# what is held is evicted down to ``TRIM`` of it; on the operating system's memory-pressure
# signal, down to the low-water mark, ``LOW_WATER`` of it.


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
    from cad._engine.worker import _physical_mb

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

        from cad._engine.worker import _memory_status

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
    from cad._state.places import kernel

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
            from cad._engine import windows_spawn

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


# --- what a pool's process answers: libcad -------------------------------------------------
#
# A pool's process -- the reader, its helpers, the meshing pool -- answers through libcad (``cad._libcad``), the one
# implementation of what is read from a kernel file or a drawing, which the viewer's page runs too: a document's read,
# a part's mesh, an element's facts, a part's measures and a DXF's drawing, each from bytes. It imports libcad and no kernel; the server
# never loads libcad's library itself (law 3), so a file whose read ends a process natively (OCCT on damaged
# bytes) costs that process alone, which its pool reports. Every answer is plain data, with libcad's refusals
# made the server's own (``_unread``, ``_element``): no object of libcad's crosses into the server.


def no_native_reader(*, load: bool = False) -> str | None:
    """Why this install reads no kernel file natively, in the server's one line, or None where it does. A platform no
    ``libcad`` wheel of its own serves installs the wheel of the page's module alone; a checkout has none before its
    ``scripts/library.sh`` runs; a library may not load here (another architecture, a system library missing) or be a
    build from an earlier core (another ABI). Then every read of an ``.xbf`` or a STEP, and of a DXF for its still, is
    refused in these words, of the install and never of a file, and the server's start and ``cad doctor`` say it once. The library is found, never
    loaded in this process (law 3: a library that ends the process that loads it ends a pool's): ``load``, the start's
    and doctor's, loads it in a fresh interpreter of this one's (``_loads``); without it, a load that failed in this
    process (a pool's, as it read) is said."""
    try:
        import cad._libcad
    except ImportError as error:
        return f"no native reader of kernel files in this install (libcad does not import: {plain(error)})"
    reason = cad._libcad.unavailable() or (_loads(Path(cad._libcad.__file__).parent.parent) if load else None)
    if reason is None:
        return None
    return (f"no native reader of kernel files in this install ({reason}): the server refuses every read of an .xbf "
            "or a STEP and every still of a DXF, and the viewer's page still reads them itself")


# What a fresh interpreter runs to load libcad's library (``_loads``), the folder it is imported from last on its
# path: its one line, or nothing.
_LOADS = "import sys\nsys.path.append(sys.argv[1])\nimport cad._libcad\nprint(cad._libcad.unavailable(load=True) or '')"


def _loads(found: Path) -> str | None:
    """Why libcad's library does not load, as a fresh interpreter of this one's finds by loading it
    (``cad._libcad.unavailable(load=True)``), the package found as this process finds it, else in ``found`` (the folder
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
    return (f"libcad's native library ended the process that loaded it "
            f"({lines[-1] if lines else f'exit status {done.returncode}'})")


class NoNativeReader(ValueError):
    """A read refused because this install has no native reader (``no_native_reader``): the install's, not the
    file's."""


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
    libcad, so its first job waits on nothing."""
    exit_with_parent()
    import cad._libcad  # noqa: F401


# Kernel jobs return only serializable values. Daemon request threads never own kernel objects. The parts a pool
# process holds open in libcad, by what it opened (a digest of the shape bytes it was given, never the key it was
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


def _unread(path: Path, error: Exception) -> ValueError:
    """libcad's refusal of a file (``cad._libcad.Refused``, its core's one line) as the server says it, in the words
    and the type the engine's own reader said it in (``document.NoXbf``, a refusal of the caller's input, its module
    the standard library's alone; ``document._read``), and a document of another format as the engine's reader
    refuses it (``document.DocumentCompatibilityError``, in ``document.unsupported``'s words): what a page and
    ``cad inspect`` show. A refusal of the install (``cad._libcad.Unavailable``) is said of it, never of the file."""
    import cad._libcad

    if isinstance(error, cad._libcad.Unavailable):
        return NoNativeReader(no_native_reader())
    said = str(error)
    if said.startswith("cannot read the xbf: it was written in "):  # a document of another format: the engine's words
        from cad._engine.document import DocumentCompatibilityError

        return DocumentCompatibilityError(f"{plain(path.name)} was written in "
                                          + said.removeprefix("cannot read the xbf: it was written in "))
    if said.startswith("cannot read the xbf: "):
        from cad._engine.document import NoXbf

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
    """libcad's structure of a file (``cad_structure``) as ``document.Loaded.structure()`` writes it: its name, where
    the file lives and the state read (``path``, ``version``) and its units first, then the rest in the core's order,
    which is the engine's; without the tessellation (the server's own, ``mesh_format.TESSELLATION``) and without the
    build closure, which the server reads from an ``.xbf``'s head (``_closed``)."""
    structure = {"name": found["name"], "path": str(path), "version": version[0],
                 "units": found["units"]}
    structure.update((key, value) for key, value in found.items()
                     if key not in ("name", "units", "tessellation", "closure"))
    return structure


def _part(key: str, data: bytes) -> Any:
    """Part ``key`` opened in libcad from its shape bytes, held for the next fact of the same bytes: the bytes
    identify it, not the key, so one key asked of two geometries answers each its own. ``PARTS_HELD`` parts and
    ``PARTS_BYTES`` of their shape bytes at most, the oldest let go first, and only this one under memory pressure."""
    import cad._libcad

    global _PRESSURE
    opened = hashlib.blake2b(data, digest_size=16).digest()  # what it is, whatever key it was asked by
    found = _PARTS.get(opened)
    if found is None:
        found = _PARTS[opened] = (cad._libcad.open_shape(data), len(data))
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
    """What libcad measures of a part from its shape bytes: one element's facts (``method`` face, edge or vertex,
    ``args`` its ordinal) or the part's as a whole (``measured``), as plain data. An ordinal past the part's elements
    is a ``KeyError`` saying so; another refusal a ``RuntimeError``. A pool process's job."""
    import cad._libcad

    try:
        part = _part(key, data)
        answer = part.measure(0) if method == "measured" else part.fact(0, method, *args)
    except cad._libcad.Unavailable:
        raise NoNativeReader(no_native_reader()) from None
    except cad._libcad.Refused as error:
        said = str(error)
        raise (KeyError(said) if said.startswith("the part has no ") else RuntimeError(said)) from None
    return json.loads(answer)


# A geometry key (``document.geometry_key``): the digest of a part's shape bytes, or one a file's claims made of
# several (``document._checked_keys``).
_GEOMETRY_KEY = re.compile(r"[0-9a-f]{32}")


def _kept_by(key: str, data: bytes) -> str:
    """What a part of a file's mesh and facts are kept by (``MeshCache``, ``render.kept.Kept``'s facts), from its key and the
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
    """What a part's facts are kept by (``render.kept.Kept``'s): what its mesh is kept by (``_kept_by``) and the rules they are
    made by (``mesh.FACTS_VERSION``), so facts made by other rules are never answered."""
    from cad._engine.mesh_format import FACTS_VERSION

    return f"{key}@facts{FACTS_VERSION}"


# --- a STEP's reader process ----------------------------------------------------------------


# --- a DXF's drawing ---------------------------------------------------------------------------


def _read_drawing(path: str) -> tuple[bytes, dict[str, tuple[int, int]]]:
    """A DXF drawn by libcad (``cad_drawing``: its modelspace flattened, schema 4, JSON, the bytes as the core wrote
    them) and the file's state when its bytes were read (``formats.files_of``'s, by its path): what a still of it draws
    (``render/drawing.py``), in the process that draws it. A file the core does not read as a DXF is a
    ``formats.FormatError`` in its one line; a refusal of the install is said of it (``NoNativeReader``)."""
    import cad._libcad

    where = Path(path).resolve()
    stat = where.stat()
    data = where.read_bytes()
    try:
        with cad._libcad.open(data, format="dxf") as drawing:
            payload = drawing.drawing()
    except cad._libcad.Refused as error:
        if isinstance(error, cad._libcad.Unavailable):
            raise NoNativeReader(no_native_reader()) from None
        from cad._engine.formats import FormatError

        raise FormatError(f"cannot read {plain(where.name)}: {plain(str(error))}") from None
    return payload, {str(where): (stat.st_mtime_ns, stat.st_size)}


# --- the documents -----------------------------------------------------------------------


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
    from cad._engine import previous

    try:
        _writer, closure = previous.scan(path)
    except OSError:
        return structure
    return {**structure, "closure": json.loads(closure) if closure else None}


class Server:
    def __init__(self, port: int = 0, touch: Callable[[], None] = lambda: None,
                 host: str = "127.0.0.1", mesh_mode: str | None = None,
                 cache: MeshCache | None = None, isolated: bool = False, http_factory=None,
                 budget: int | None = None, token: str | None = None) -> None:
        # The page token its HTTP application admits (``daemon.bind``: the installation's, kept
        # across restarts), or None: the application makes one of its own.
        self.token = token
        # Every on-disk file a page or a launcher opened, by its id (``ids.file_id``): its canonical path
        # (``remember``). Process memory only: what a page's ``/<id>`` names; never a record on disk.
        self.files: dict[str, str] = {}
        # The daemon's server and a worker's snapshot serve from the process's one cache
        # (``MESHES``); a server of its own (a test's) holds its own.
        self.cache = cache if cache is not None else MeshCache()
        # The one memory budget (bytes) over the documents and the tessellations held, or None:
        # a server of its own (a worker's snapshot, a test's) keeps the cache's own cap.
        self.budget = budget
        self.pressure = Pressure()
        self.stopping = threading.Event()
        # The path of the file of an id this server was not named (its application's: the library's, a project
        # folder's), known as a file from then on (``remember``) and read when it is asked for; None for an id
        # that names nothing. A server of its own (a test's) knows the files it was named alone.
        self.locate: Callable[[str], str | None] = self.file_of
        # What the live worker that built a model document recorded of its parameters (the viewer's
        # ``engine.live.LiveModels.parameters``: where each is spelled in the code), else None: none for a server of
        # its own (a command's, a test's), which asks no worker.
        self.parameters: Callable[[str, Any], dict[str, Any] | None] = lambda _ident, _version: None
        # A page's look at a model at other values of its parameters (the viewer's ``engine.live.Previews``),
        # None for a server of its own; and the previews it made, each held here for the page that asked
        # (``keep_preview``), by an id of its own (``<id>~preview-<token>``) that no listing, no version and no
        # export names: its version and its document as an ``.xbf``'s bytes, which its page reads
        # (``preview_source``) and nothing else, and when each was last read.
        self.preview_parameters: Callable[[str, Any, Any], dict[str, Any]] | None = None
        # A person's update of cad from the viewer's update button (the viewer's ``Service.update``, as ``cad update``
        # asks it; ``False``: begun nothing, where one waits to begin), None for a server of its own (a test's).
        self.update: Callable[[bool], dict[str, Any]] | None = None
        # What looks at this server's documents for the pages' event streams, its application's (the server's
        # ``viewer.watcher``), held here so it goes with the server; None until a page's stream needs one.
        self.watcher: Any = None
        self.previews: dict[str, str] = {}
        self.preview_xbf: dict[str, bytes] = {}
        self.preview_reads: dict[str, float] = {}
        self.isolated = isolated
        self.touch = touch
        self.clients_active = lambda: False
        self.on_close = lambda: None
        # A hold's client gone (``Service.hold``), by the name it held with: its MCP sessions end.
        self.on_hold_end: Callable[[str], None] = lambda _holder: None
        # What a drain waits for beside the daemon's own work (``service.Service.working``): the application's
        # exports and agents' MCP calls in flight, as the distribution's application says.
        self.clients_working: Callable[[], bool] = lambda: False
        self.load_lock = threading.RLock()
        self.changed = threading.Condition()
        self.watch_lock = threading.Lock()
        self.watchers: dict[str, int] = {}
        self.synced: dict[str, float] = {}
        # Per document, when a browser page's stream last named it, and when one was opened on it; and how many
        # browser pages watch it now (``watch``: a page's event stream).
        self.paged: dict[str, float] = {}
        self.opening: dict[str, float] = {}
        self.shown: dict[str, int] = {}
        self.generation = 0
        # Per document (its id), its build: the last progress frame of the build writing it
        # now, the last build of it that failed, and a count that moves with either (``build_of``).
        self.builds: dict[str, dict[str, Any]] = {}
        # The listener a page reads the server over: the daemon's (``http_factory``, the engine's one
        # authenticated listener), or none: a server of its own (a test's) binds nothing.
        self.http: Any = None
        self.port: int | None = None
        self.url: str | None = None
        if http_factory is not None:
            self.http = http_factory(self, host, port)
            self.http.daemon_threads = True
            self.port = self.http.server_address[1]
            self.url = f"http://{reachable_host(host)}:{self.port}"
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        if self.http is not None:
            self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
            self.thread.start()

    def stop(self) -> None:
        self.stopping.set()
        self.pressure.wake.set()
        self._changed()  # what waits on a change (the viewer's watcher) sees the stop at once
        if self.thread is not None:  # shutdown waits for a loop that runs
            self.http.shutdown()
        if self.http is not None:
            self.http.server_close()
        self.on_close()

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
        """Whether a file of this id is known here (``remember``)."""
        return ident in self.files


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
            return self.files.get(ident)


    def listing(self, every: bool = False) -> list[dict[str, Any]]:
        """The files known here, each its id and path; ``every`` (the status's ``documents``): with each the state
        and bytes earlier releases said of a document held in memory, ``evicted`` and 0, since none is held here."""
        with self.load_lock:
            if not every:
                return [{"id": ident, "path": path} for ident, path in self.files.items()]
            return [{"id": ident, "path": path, "state": "evicted", "bytes": 0} for ident, path in self.files.items()]

    def memory(self) -> dict[str, Any]:
        """What the status's ``memory`` says, its keys as earlier releases wrote them: the budget's, and the bytes of
        documents, tessellations and facts held and evicted, none here (0)."""
        return {"budget": self.budget, "documents": 0, "meshes": self.cache.size, "facts": 0, "evictions": 0}

    # --- a preview's bytes, which a page reads as a document's file --------------------------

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


    def _ids(self, texts: Any) -> list[str]:
        """The known documents among ``texts`` (ids or paths), by id."""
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


    def build_of(self, ident: str) -> dict[str, Any]:
        """A document's build, by its id: ``building``, ``failed`` and their ``progress`` count."""
        with self.load_lock:
            return dict(self.builds.get(ident) or {"building": None, "failed": None, "progress": 0})

    def importing(self, ident: str, frame: dict[str, Any] | None, failed: dict[str, Any] | None = None) -> None:
        """What the document's page hears on the build's channel (``build_of``): a frame (a progress event,
        ``progress.py``) while a build or an import of it runs, None once it is done, or ``failed``
        (``{"model", "error", "progress"}``). Its pages are woken."""
        with self.load_lock:
            state = self.builds.setdefault(ident, {"building": None, "failed": None, "progress": 0})
            state.update(building=frame, failed=failed, progress=state["progress"] + 1)
        self._changed()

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
        """A connected app's heartbeat (its document's id, path or address), whether or not its document changed."""
        for ident in self._ids([document]):
            with self.watch_lock:
                self.synced[ident] = time.monotonic()
            self.touch()

    def watched(self) -> set[str]:
        """The ids of documents watched now (``watch``: a page's event stream, an app's view) or in the last LIVE
        seconds, or synced in them.

        This lock is independent of document loading and the worker pool: retirement must
        not wait for a document's reader, nor take their locks in the opposite order.
        """
        now = time.monotonic()
        with self.watch_lock:
            self.synced = {ident: at for ident, at in self.synced.items() if now - at < LIVE}
            return set(self.watchers) | self.synced.keys()

