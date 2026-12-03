"""A document reader's kernel process: the one process in the kernel's environment a reader (``cad._engine.reading``)
asks a document's kernel work of -- a manufacturing check, an interference check, the joint stops, an export by the
kernel's writers -- started on the first such request and kept warm for the next (``Child``). The reader itself loads
no kernel; this module starts and watches a process that does, and imports nothing of it.

**The process** is the library's own runner of one operation kept serving (``python -P -m cad._internal.operation
--serve``), in the Python its caller names (the kernel's environment, ``api.kernel_python``): each job a line on its
standard input, its log lines, progress frames and answer lines on its standard output. It holds the document's
version it last read (``document.load``) and no other, so a second check of a file unchanged reads nothing, and a new
version is read once. Its standard input is its leash: when the reader goes, however it goes -- killed too, on every
platform -- the pipe closes and the process exits.

**Watched** from outside as a caller's own check process is (``worker.check_limits``, the limits its caller sends: a
check's; an export and the joint stops are sent none, as they had none in a process of their own): past its time or
its memory, the process is killed and the job answered ``stopped`` with the reason (``over_time``, ``over_memory``);
one that exits with no answer, ``process_lost``. The next job starts another.

**Memory** is what it costs: the kernel loaded and one document read, about half a gigabyte for a small model (more
for a large one, the document's shapes with it). The reader ends it ``reading.KERNEL_IDLE_SECONDS`` after its last
job (its own idle, where that is shorter; the renderer's light goes after ``holding.RELEASE_SECONDS``), when it goes, and
first under the memory rule (``record.shed_order`` counts a reader's process's memory apart, and a reader gives it
back before any reader is retired).

**What a check still costs** with it: the kernel's start and the file's read are paid once per version, not the
measure. A check measures the whole document each time it is asked of a new version (a manufacturing check's
process, an interference check's pairs, a sweep's joints): no part's result is kept from one version to the next.
The same check of the same bytes is answered from disk (``checks.Disk``) before any process is asked.
"""

from __future__ import annotations

import json
import queue
import subprocess
import threading
import time
from typing import Any, Callable

__all__ = ["RUNNER", "WATCH_SECONDS", "Child"]

# What the process runs: the library's runner of one operation, serving.
RUNNER = "cad._internal.operation"
# How often the reader looks at the process that runs a job.
WATCH_SECONDS = 1.0
# The lines that end a job.
LAST = ("done", "failed")


class Child:
    """The reader's one kernel process (the module docstring): none until a job needs it (``ask``), ended by
    ``end``. One job at a time: the reader asks them in turn. ``started`` counts the processes it started."""

    def __init__(self) -> None:
        self.process: subprocess.Popen[bytes] | None = None
        self.python: str | None = None
        self.lines: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self.started = 0
        self.used = time.monotonic()  # when its last job ended (``reading.KERNEL_IDLE_SECONDS`` counts from it)

    def alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def resident(self) -> float | None:
        """Its resident memory in MiB now (``worker.resident_of``), None with no process."""
        from cad._engine.worker import resident_of

        return resident_of(self.process.pid) if self.alive() and self.process is not None else None

    def _start(self, python: str) -> subprocess.Popen[bytes]:
        from cad._state.places import windowless
        from cad._engine.workers import child_environment

        self.end()
        process = subprocess.Popen([python, "-P", "-m", RUNNER, "--serve"], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, env=child_environment(), **windowless())
        lines: queue.Queue[dict[str, Any] | None] = queue.Queue()

        def heard() -> None:
            assert process.stdout is not None
            for raw in process.stdout:
                try:
                    said = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(said, dict):
                    lines.put(said)
            lines.put(None)  # its output ended: it exited

        threading.Thread(target=heard, name="cad-kernel-child", daemon=True).start()
        self.process, self.python, self.lines = process, python, lines
        self.started += 1
        return process

    def ask(self, python: str, job: dict[str, Any], limits: dict[str, Any],
            told: Callable[[dict[str, Any]], None] = lambda _line: None) -> dict[str, Any]:
        """``job`` run by the process (``_asked``), the time it ended kept (``used``)."""
        try:
            return self._asked(python, job, limits, told)
        finally:
            self.used = time.monotonic()

    def _asked(self, python: str, job: dict[str, Any], limits: dict[str, Any],
               told: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
        """``job`` run by the process (started first where there is none, or it runs another Python): each of its
        lines before the last given to ``told`` (``{"log"}``, ``{"frame"}``), its last answered -- ``{"done"}`` or
        ``{"failed"}``, with ``loaded`` -- or ``{"stopped": {"reason", ...}}`` where it was stopped at a limit
        (``limits``: ``seconds``, ``memory`` in MiB, either None for none) or exited with no answer."""
        from cad._engine.worker import resident_of

        process = self.process if self.alive() and self.python == python else None
        if process is None:
            try:
                process = self._start(python)
            except OSError as error:
                return {"stopped": {"reason": "process_lost", "code": None,
                                    "message": f"cannot run {python}: {error.strerror or error}"}}
        assert process.stdin is not None
        try:
            process.stdin.write((json.dumps(job, separators=(",", ":")) + "\n").encode("utf-8"))
            process.stdin.flush()
        except OSError:
            pass  # gone already: its output's end says so below
        began = time.monotonic()
        seconds, memory = limits.get("seconds"), limits.get("memory")
        while True:
            try:
                line = self.lines.get(timeout=WATCH_SECONDS)
            except queue.Empty:
                elapsed = time.monotonic() - began
                if seconds is not None and elapsed > seconds:
                    self.end()
                    return {"stopped": {"reason": "over_time", "seconds": elapsed, "limit": seconds}}
                resident = resident_of(process.pid) if memory is not None else None
                if memory is not None and resident is not None and resident > memory:
                    self.end()
                    return {"stopped": {"reason": "over_memory", "resident": resident, "limit": memory}}
                continue
            if line is None:
                code = process.wait()
                self.end()
                return {"stopped": {"reason": "process_lost", "code": code, "killed": code is not None and code < 0}}
            if any(key in line for key in LAST):
                return line
            told(line)

    def end(self) -> None:
        """The process ended, where there is one: killed, waited for, its pipes closed."""
        process, self.process = self.process, None
        if process is None:
            return
        if process.poll() is None:
            process.kill()
        try:
            process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            pass
        if process.stdin is not None:  # its output the thread that reads it closes, at its end
            try:
                process.stdin.close()
            except OSError:
                pass
