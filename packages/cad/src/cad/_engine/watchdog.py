"""A member's watchdog: the process that holds a script's worker, or a document's reader, to its memory ceiling
(``worker.memory_ceiling_mb``) from outside it -- and the member's side of it (``Watch``).

A call of the kernel holds the interpreter for as long as it lasts (one boolean, one mesh, one STEP read: seconds to
minutes, and gigabytes), so no thread of the member's own runs during one, and a call that runs away on memory would
take the machine before the member could look. So each member starts a watchdog beside itself as its door opens: this
file, run by the member's own Python with the standard library alone (``python -P -S watchdog.py``: no site, no
``PYTHONPATH``, nothing of cad's imported), about 15 MB resident of which 6 MB its own (the rest the interpreter's
pages, shared), started in about 20 ms while the member already serves. It is no member of the record: it counts
against no cap and is listed nowhere beside its member (its member's state names its process, ``watchdog``).

**Its leash.** Its standard input is the member's pipe to it: what the member does comes as one JSON line per change
(``Watch.tell``: whether its work is watched now, what it held before the model did anything, the files its build was
writing and had written), and when the member goes -- leaving, ended, crashed -- the pipe ends, and so does the
watchdog. It looks at the member itself each time it would read its memory too (on POSIX whether the member is still
its parent; on Windows a handle on it), so a process the model forked, which holds the pipe open, keeps no watchdog
after its member. A member ended with its group (``workers.end``, ``cad stop``) takes it along: it is of that group.

**A ceiling passed.** While the member says its work is watched, its footprint (``footprint_mb``, the one measure its
ceiling is judged by) is read every ``CEILING_SECONDS``; past the ceiling at two reads in a row, the watchdog writes
why in the member's folder (``record.CEILING``: what it held, the ceiling, what it held before the model did anything,
``held_before``, and the files its build was writing and had written), says so in the member's log, and only then
ends it (``SIGKILL``, with its group; on Windows ``TerminateProcess``, exit ``OVER_MEMORY``). A run blocked on its
answer reads the end of its connection the moment the member is gone, and finds why it went (``workers.lost``). A
build is not watched while it writes its ``.xbf`` (libcad's save of the document it holds) nor once its files are
written (``worker.Serving.watching``), so no run is told its build was stopped where its document on disk is that
build's; one stopped while it writes another of its files says which it had written.

**Exactly one watch.** Where no watchdog can start (no interpreter to run it, a system that refuses the start) or one
goes while its member lives, the member watches itself from a thread of its own (``worker.watch_ceiling``), which runs
only between two of the kernel's calls (``Watch.absent``). With no ceiling, neither watches.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from typing import Any

# How often a member whose work is watched has its memory read: past its ceiling at two reads in a row it is ended.
CEILING_SECONDS = 1.0
# The member's exit where its watchdog ends it on Windows, as a member's that stops itself (``worker.OVER_MEMORY``);
# POSIX ends it by a signal.
OVER_MEMORY = 70
# How long a member that goes waits for its watchdog to end once its leash is cut, before it kills it.
END_SECONDS = 2.0
# Windows: the access a watchdog asks of its member's process -- to wait for its end, read its memory, end it.
SYNCHRONIZE, TERMINATE, QUERY_LIMITED = 0x00100000, 0x0001, 0x1000


def footprint_mb(pid: int) -> float | None:
    """The memory the system charges process ``pid`` now, in MiB, its compressed and swapped pages
    with it -- what Activity Monitor shows on macOS, resident and swapped on Linux, the private
    commit on Windows; None where the platform will not say. Read from outside the process: a busy
    one says its own memory only when it answers (``Supervisor.overrun``)."""
    try:
        if sys.platform == "darwin":
            import ctypes

            class Usage(ctypes.Structure):  # rusage_info_v0
                _fields_ = [("uuid", ctypes.c_uint8 * 16),
                            *((name, ctypes.c_uint64) for name in (
                                "user_time", "system_time", "pkg_idle_wkups", "interrupt_wkups", "pageins",
                                "wired_size", "resident_size", "phys_footprint", "proc_start_abstime",
                                "proc_exit_abstime"))]

            usage = Usage()
            system = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
            if system.proc_pid_rusage(pid, 0, ctypes.byref(usage)) != 0:  # RUSAGE_INFO_V0
                return None
            return usage.phys_footprint / 2**20
        if sys.platform.startswith("linux"):
            with open(f"/proc/{pid}/status", encoding="ascii") as handle:
                held = [line.split() for line in handle if line.startswith(("VmRSS:", "VmSwap:"))]
            return sum(int(row[1]) for row in held) / 2**10 if held else None  # kB
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):  # PROCESS_MEMORY_COUNTERS
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            *((name, ctypes.c_size_t) for name in (
                                "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                                "PagefileUsage", "PeakPagefileUsage"))]

            kernel = ctypes.windll.kernel32
            kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel.OpenProcess.restype = wintypes.HANDLE
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                return None
            try:
                counters = Counters()
                counters.cb = ctypes.sizeof(Counters)
                info = ctypes.windll.psapi.GetProcessMemoryInfo
                info.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
                info.restype = wintypes.BOOL
                return counters.PagefileUsage / 2**20 if info(handle, ctypes.byref(counters), counters.cb) else None
            finally:
                kernel.CloseHandle(handle)
    except Exception:  # noqa: BLE001 - a platform that will not say has no ceiling
        return None
    return None


def held_before(used: float, ready: bool, before: int | None, loaded: int | None) -> int | None:
    """What a worker held before the model did anything, as a stop at ``used`` MiB says it (``workers.over_memory``):
    passed while its kernel still loads (not ``ready``), ``used`` itself; else the more of what it held as its work
    began (``before``) and once its kernel was in (``loaded``). Never the first alone: a fresh worker's first build
    begins while its kernel loads, and a stop that comes once the kernel is in, however soon, would take what it held
    then for all a worker holds."""
    if not ready:
        return round(used)
    known = [held for held in (before, loaded) if held is not None]
    return max(known) if known else None


class Watched:
    """A member's flag (a worker's ``busy``, a reader's ``busy`` and ``taking``) whose every change the member says to
    its watchdog (``member.watching``) once it has one (``member.watch``): on the thread that changes it, before that
    thread can enter a call of the kernel."""

    def __set_name__(self, owner: type, name: str) -> None:
        self.name = name

    def __get__(self, member: Any, owner: type | None = None) -> Any:
        return self if member is None else member.__dict__.get(self.name, False)

    def __set__(self, member: Any, value: Any) -> None:
        member.__dict__[self.name] = value
        if "watch" in member.__dict__:
            member.watching()


class Watch:
    """A member's side of its watchdog (the module docstring): ``start`` it as the door opens, ``tell`` it what the
    member does, ``end`` it as the member goes. ``absent`` is set where none watches -- none could start, or it went
    while the member lives --, and the member then watches itself (``worker.watch_ceiling``). ``member`` is ``worker``
    or ``reader``, as its stop is said; ``folder`` is the member's own in the record."""

    def __init__(self, folder: str | os.PathLike[str], ceiling: float | None, member: str) -> None:
        self.folder, self.ceiling, self.member = os.fspath(folder), ceiling, member
        self.lock = threading.Lock()  # what is said, and the pipe it is said on
        self.said: dict[str, Any] = {"watched": False}
        self.process: Any = None
        self.absent = threading.Event()
        self.ended = False

    @property
    def watched(self) -> bool:
        """Whether the member's work is watched now, as it last said."""
        with self.lock:
            return bool(self.said.get("watched"))

    def start(self, cwd: str) -> int | None:
        """The watchdog started (this file, by this process's Python, standing in ``cwd``: never the member's own
        folder, which Windows would not remove while it stands there) and told what the member does now: its process
        id. None where there is no ceiling, or none could start (``absent`` set)."""
        import subprocess

        from cad._engine.record import CEILING, STDERR
        from cad._state.places import windowless

        if self.ceiling is None:
            return None
        command = [sys.executable, "-P", "-S", os.path.abspath(__file__), str(os.getpid()), repr(float(self.ceiling)),
                   os.path.join(self.folder, CEILING), os.path.join(self.folder, STDERR), self.member]
        # Its imports are the standard library's alone: no PYTHONPATH a run or a project set shadows one of them.
        env = {name: value for name, value in os.environ.items() if name != "PYTHONPATH"}
        try:
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, cwd=cwd, env=env, **windowless())
        except (OSError, ValueError):
            self.absent.set()
            return None
        with self.lock:
            self.process = process
            self._send()
        threading.Thread(target=self._gone, args=(process,), name="cad-watchdog", daemon=True).start()
        return process.pid

    def tell(self, **said: Any) -> None:
        """What the member does now (``watched``, and what its stop would say), sent where it changed: on the thread
        that changed it, so the watchdog knows before that thread enters a call of the kernel."""
        with self.lock:
            if said == self.said:
                return
            self.said = said
            self._send()

    def _send(self) -> None:
        """What is said now, written on the pipe; with ``lock`` held. A watchdog that takes it no longer (gone, or its
        pipe broken) is ended, and the member watches itself."""
        if self.process is None or self.ended:
            return
        try:
            self.process.stdin.write((json.dumps(self.said, separators=(",", ":")) + "\n").encode("utf-8"))
            self.process.stdin.flush()
        except (OSError, ValueError):
            process, self.process = self.process, None
            try:
                process.kill()
            except OSError:
                pass
            self.absent.set()

    def _gone(self, process: Any) -> None:
        """Its exit collected; one that went while the member lives and keeps it is no watch: ``absent``."""
        process.wait()
        with self.lock:
            if not self.ended:
                self.absent.set()

    def end(self) -> None:
        """The member goes: its leash cut, and the watchdog awaited gone, ``END_SECONDS`` at most, then killed, so
        nothing of the member's outlives it."""
        import subprocess

        with self.lock:
            self.ended = True
            process, self.process = self.process, None
        if process is None:
            return
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(END_SECONDS)
        except subprocess.TimeoutExpired:
            process.kill()
            try:
                process.wait(END_SECONDS)
            except subprocess.TimeoutExpired:
                pass


# --- the watchdog's own process ---------------------------------------------------------------------------------


def _write(path: str, value: dict[str, Any]) -> None:
    """``value`` as JSON at ``path``, whole or not at all (``record.write_json``'s way, with the standard library
    alone)."""
    staged = os.path.join(os.path.dirname(path), f".{os.path.basename(path)}.{os.getpid()}.tmp")
    try:
        with open(staged, "w", encoding="utf-8") as file:
            json.dump(value, file, separators=(",", ":"))
            file.flush()
            os.fsync(file.fileno())
        # A scanner reading the file just written refuses its rename for a moment, as cad's rename helper waits out
        # (this file imports the standard library alone); the run reads the file only once the member is ended.
        for wait in (0.05, 0.1, 0.2, 0.4, None):
            try:
                os.replace(staged, path)
                break
            except PermissionError:
                if wait is None:
                    raise
                time.sleep(wait)
    finally:
        try:
            os.unlink(staged)
        except OSError:
            pass


def _say(log: str, line: str) -> None:
    """``line`` appended to the member's log, which its last lines are read from."""
    try:
        with open(log, "ab") as handle:
            handle.write(line.encode("utf-8", "replace") + b"\n")
    except OSError:
        pass


class _Member:
    """The process a watchdog watches: whether it is gone, and its end. On Windows a handle on it, taken as the
    watchdog starts, so its number never names another process."""

    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.handle: Any = None
        if os.name == "nt":
            import _winapi

            self.handle = _winapi.OpenProcess(SYNCHRONIZE | TERMINATE | QUERY_LIMITED, False, pid)

    def gone(self) -> bool:
        if self.handle is not None:
            import _winapi

            return _winapi.WaitForSingleObject(self.handle, 0) == 0  # WAIT_OBJECT_0: it ended
        return os.getppid() != self.pid  # it went, and this process was handed to another parent

    def end(self) -> None:
        """Ended at once; on POSIX with every process of its group where it leads one, as ``workers.end`` ends a
        member (a reader's kernel process, what a model started), this watchdog of that group too, last."""
        try:
            if self.handle is not None:
                import _winapi

                _winapi.TerminateProcess(self.handle, OVER_MEMORY)
            elif not self.gone():
                import signal

                (os.killpg if os.getpgid(self.pid) == self.pid else os.kill)(self.pid, signal.SIGKILL)
        except OSError:  # gone meanwhile
            pass


def _leash() -> Any:
    """Its standard input, the member's pipe, taken aside on a descriptor of its own, and standard input the null
    device from here, as ``places.standard_input_aside`` takes a worker's: on Windows a thread blocked reading a pipe
    holds every other call on it, the load of a library among them."""
    kept = os.dup(0)
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)
    return os.fdopen(kept, "rb")


def watch(pid: int, ceiling: float, passed: str, log: str, member: str) -> int:
    """The watchdog of member ``pid`` (the module docstring): its memory read while it says its work is watched; past
    ``ceiling`` at two reads in a row, why written at ``passed``, said in ``log``, and the member ended. Returns once
    the member is gone, its leash cut, or it is ended."""
    target = _Member(pid)
    footprint_mb(pid)  # what reading the memory loads, loaded before the leash is read
    said: dict[str, Any] = {"watched": False}
    lock = threading.Lock()
    cut = threading.Event()
    pipe = _leash()

    def listen() -> None:
        for line in pipe:
            try:
                told = json.loads(line)
            except ValueError:
                continue
            if isinstance(told, dict):
                with lock:
                    said.clear()
                    said.update(told)
        cut.set()

    threading.Thread(target=listen, name="cad-leash", daemon=True).start()
    over = 0
    while not cut.wait(CEILING_SECONDS) and not target.gone():
        with lock:
            watched = bool(said.get("watched"))
        used = footprint_mb(pid) if watched else None
        over = over + 1 if used is not None and used > ceiling else 0
        if over >= 2 and used is not None:
            if _stop(target, used, ceiling, passed, log, member, said, lock):
                return 0
            over = 0  # it came off its work as it was judged: its next work is read from nothing
    return 0


def _stop(target: _Member, used: float, ceiling: float, passed: str, log: str, member: str, said: dict[str, Any],
          lock: threading.Lock) -> bool:
    """The member past its ceiling ended, why written first (``passed``) and said in its log: whether it was. One that
    came off its work meanwhile -- its build answered, its ``.xbf`` begun -- is not, and what was written is taken
    back."""
    while True:
        with lock:
            now = dict(said)
        if not now.get("watched"):
            try:
                os.unlink(passed)
            except OSError:
                pass
            return False
        before = None
        if member == "worker":
            before = held_before(used, bool(now.get("ready")), now.get("before"), now.get("loaded"))
        written = now.get("written") if isinstance(now.get("written"), list) else []
        _write(passed, {"member": member, "used": round(used), "ceiling": round(ceiling), "before": before,
                        "writing": now.get("writing") or None, "written": [str(name) for name in written if name],
                        "at": time.time()})
        with lock:
            if said == now:  # nothing said meanwhile: what was written is what it does
                break
    if member == "reader":
        _say(log, f"cad: the reader passed the memory ceiling ({used:.0f} MB of {ceiling:.0f} MB, "
                  "CAD_WORKER_CEILING_MB): it stops")
    else:
        _say(log, f"cad: the build passed the memory ceiling ({used:.0f} MB of {ceiling:.0f} MB, "
                  "CAD_WORKER_CEILING_MB): the worker stops")
    target.end()
    return True


def main(argv: list[str]) -> int:
    """``python -P -S watchdog.py PID CEILING PASSED LOG MEMBER``: a member's watchdog, started by the member alone
    (``Watch.start``). What fails in it goes to the member's log, and the member then watches itself."""
    if len(argv) != 5:
        print("usage: python -P -S watchdog.py PID CEILING PASSED LOG MEMBER (a member's watchdog, started by the "
              "member itself)", file=sys.stderr)
        return 2
    try:
        return watch(int(argv[0]), float(argv[1]), argv[2], argv[3], argv[4])
    except Exception as error:  # noqa: BLE001 - said where the member's last lines are read
        _say(argv[3], f"cad: the memory watchdog stopped: {type(error).__name__}: {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
