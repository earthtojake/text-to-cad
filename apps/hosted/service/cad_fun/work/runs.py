"""A run: one command started in a scratch folder, watched until it ends, is asked to stop or runs out of time, and
every process it started found again to be killed.

**The folders** (``Scratch``, under one root: ``/tmp/cad`` in a function): ``work``, the run's own, emptied before
each run, where an account's files are placed by their names and a command writes; and ``home``, ``state``,
``cache``, ``run`` and ``tmp``, the command's own (``HOME``, ``CAD_STATE_DIR``, ``CAD_CACHE_DIR``,
``CAD_RUNTIME_DIR``, ``TMPDIR``), kept while the instance lives: an instance serves one account, so what an earlier
run left there is that account's.

**The environment** a command is given is made here, never inherited: its folders, its calls home off, and none of
the function's own settings. That is tidiness, not a wall: an account's code runs as the function's user and can
read the function's process, which is why that process holds nothing but the task's own links (``carry``).
``PASSED`` names what is passed on as it is.

**Every process a run starts carries the scratch's mark** (``MARK`` in its environment, a word no other instance
has): the engine's workers leave their run's session and its process group on purpose, so a group's kill does not
reach them, and the mark does (``marked``, by ``/proc``). ``kill`` ends them all: the run's group, then every marked
process, until none is left; ``sweep``, in a function, then ends whatever else its user still runs but the function
itself (a process that dropped its mark by starting another with an environment of its own).

**A run that is stopped leaves nothing**: its processes killed, then every folder of the scratch emptied (``wipe``;
with ``sweep``, everything beside the scratch too: in a function that is all of ``/tmp``, the one place that is
written), so the account's next run in this instance starts as its first did. A run that ends by itself leaves the
command's own folders as they are, and the engine's worker warm.
"""

from __future__ import annotations

import contextlib
import os
import secrets
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

__all__ = ["MARK", "PASSED", "Ran", "Scratch", "tail"]

#: The name of a scratch's mark in the environment of every process its runs start.
MARK = "CAD_FUN_RUN"
#: What a command's environment takes from the function's as it is; nothing else is passed on.
PASSED = ("PATH", "LANG", "LD_LIBRARY_PATH", "PYTHONPYCACHEPREFIX")
#: The most of a command's output that is read, in bytes, and the most of it a failure records, in characters.
MAX_OUTPUT = 16 * 2**20
TAIL = 20_000
#: How often a run is looked at: whether it ended, was asked to stop or ran out of time.
TICK = 0.25
#: How often a run asks whether it was asked to stop (a read of the task).
ASK = 1.0


def tail(text: str, most: int = TAIL) -> str:
    """The last ``most`` characters of a command's output: where it failed is at its end."""
    return text if len(text) <= most else "..." + text[-most:]


@dataclass(frozen=True)
class Ran:
    """A command that ran: its exit status (None where it was stopped), what it wrote on its two streams, how long
    it took, and why it was stopped (``"canceled"``, ``"timeout"``) where it did not end by itself."""

    exit: int | None
    stdout: str
    stderr: str
    seconds: float
    stopped: str | None


class Scratch:
    """The folders a function's runs work in, and the processes they start (the module)."""

    def __init__(self, root: Path, *, extra: dict[str, str] | None = None, mark: str | None = None) -> None:
        self.root = Path(root)
        self.work = self.root / "work"
        self.extra = dict(extra or {})
        self.mark = mark or secrets.token_hex(8)

    def fresh(self) -> Path:
        """The work folder, empty: what an earlier run placed and wrote there is gone."""
        if self.work.exists():
            for entry in self.work.iterdir():
                if entry.is_dir() and not entry.is_symlink():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
        for folder in (self.root, *(self.root / name for name in ("work", "home", "state", "cache", "run", "tmp"))):
            folder.mkdir(parents=True, exist_ok=True)
            folder.chmod(0o700)  # this user's alone, whatever the process's mask: cad's runtime folder must be
        return self.work

    def environment(self) -> dict[str, str]:
        """What a command of this scratch runs with (the module): none of the function's settings, the command's
        folders here, its calls home off, a document read in the command's own process, and the mark."""
        environment = {name: os.environ[name] for name in PASSED if os.environ.get(name)}
        environment.update({
            "HOME": str(self.root / "home"), "TMPDIR": str(self.root / "tmp"),
            "CAD_STATE_DIR": str(self.root / "state"), "CAD_CACHE_DIR": str(self.root / "cache"),
            "CAD_RUNTIME_DIR": str(self.root / "run"), "CAD_TELEMETRY": "0", "CAD_UPDATE_CHECK": "0",
            "CAD_READER": "0", "PYTHONUNBUFFERED": "1", "LANG": os.environ.get("LANG") or "C.UTF-8",
            **self.extra, MARK: self.mark})
        return environment

    def named(self, path: object) -> str | None:
        """A path's name under the work folder (``robots/arm.xbf``); None for one outside it."""
        try:
            return Path(self.work, str(path)).resolve().relative_to(self.work.resolve()).as_posix()
        except (ValueError, OSError):
            return None

    def neutral(self, text: str) -> str:
        """A command's words without the work folder's place on this machine: its files by their names."""
        return text.replace(f"{self.work.resolve()}{os.sep}", "").replace(f"{self.work}{os.sep}", "")

    # --- the processes -----------------------------------------------------------------------------------------

    def marked(self) -> list[int]:
        """The processes this scratch's runs started that still run, wherever they went: each carries the mark in
        its environment. ``/proc`` says it; where there is none, none."""
        needle = f"{MARK}={self.mark}".encode()
        found = []
        for entry in Path("/proc").glob("[0-9]*"):
            pid = int(entry.name)
            if pid == os.getpid():
                continue
            try:
                if needle in (entry / "environ").read_bytes().split(b"\0") and not _ended(entry):
                    found.append(pid)
            except OSError:
                continue
        return found

    def others(self) -> list[int]:
        """Every process of this user's that still runs, but this one and those it descends from: in a function,
        where nothing else is this user's, what a run left that carries no mark."""
        keep = {os.getpid()}
        pid = os.getpid()
        while pid > 1:
            try:
                status = (Path("/proc") / str(pid) / "stat").read_text(encoding="utf-8")
                pid = int(status[status.rfind(")") + 2:].split()[1])
            except (OSError, ValueError, IndexError):
                break
            keep.add(pid)
        found = []
        for entry in Path("/proc").glob("[0-9]*"):
            pid = int(entry.name)
            try:
                if pid not in keep and entry.stat().st_uid == os.getuid() and not _ended(entry):
                    found.append(pid)
            except OSError:
                continue
        return found

    def kill(self, process: subprocess.Popen | None = None, *, sweep: bool = False, seconds: float = 10.0) -> int:
        """Every process the runs started, killed: ``process``'s group, each marked one and, with ``sweep``, each
        other of this user's (``others``), again until none is left or ``seconds`` have passed. How many are left."""
        until = time.monotonic() + seconds
        if process is not None and process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        while True:
            if process is not None:
                process.poll()  # reaped, so it is not counted as running
            left = self.marked() + (self.others() if sweep else [])
            if not left or time.monotonic() > until:
                return len(left)
            for pid in left:
                try:
                    os.kill(pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
            time.sleep(0.02)

    def wipe(self, sweep: bool = False) -> None:
        """Every folder of the scratch emptied; with ``sweep``, everything beside the scratch as well."""
        for folder in ([self.root.parent] if sweep else []) + [self.root]:
            if not folder.is_dir():
                continue
            for entry in folder.iterdir():
                if entry == self.root:
                    continue
                if entry.is_dir() and not entry.is_symlink():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    with contextlib.suppress(OSError):
                        entry.unlink()

    def run(self, command: list[str], *, seconds: float, stopping: Callable[[], bool] | None = None,
            sweep: bool = False) -> Ran:
        """``command`` run in the work folder until it ends, ``stopping()`` says it was asked to stop, or
        ``seconds`` have passed. One that is stopped leaves no process and no file (``kill``, ``wipe``); one that
        ends by itself may leave the engine's worker, warm for the instance's next run."""
        out_path, err_path = self.root / "tmp" / "stdout", self.root / "tmp" / "stderr"
        started = time.monotonic()
        why = None
        with open(out_path, "wb") as out, open(err_path, "wb") as err:
            process = subprocess.Popen(command, cwd=self.work, env=self.environment(), stdin=subprocess.DEVNULL,
                                       stdout=out, stderr=err, start_new_session=True)
            asked = started
            while process.poll() is None:
                now = time.monotonic()
                if now - started > seconds:
                    why = "timeout"
                elif stopping is not None and now - asked >= ASK:
                    asked = now
                    if stopping():
                        why = "canceled"
                if why is not None:
                    self.kill(process, sweep=sweep)
                    process.wait()
                    break
                time.sleep(TICK if now - started > 2 else 0.02)
        said = [self.neutral(_read(path)) for path in (out_path, err_path)]
        if why is not None:
            self.wipe(sweep)
        return Ran(None if why else process.returncode, said[0], said[1], round(time.monotonic() - started, 3), why)


def _ended(entry: Path) -> bool:
    """Whether the process ``/proc/<pid>`` names has ended and only waits to be reaped."""
    status = (entry / "stat").read_text(encoding="utf-8")
    return status[status.rfind(")") + 2:][:1] == "Z"


def _read(path: Path) -> str:
    """A stream's file as text, its last ``MAX_OUTPUT`` bytes."""
    with open(path, "rb") as stream:
        size = stream.seek(0, os.SEEK_END)
        stream.seek(max(0, size - MAX_OUTPUT))
        return stream.read().decode("utf-8", errors="replace")
