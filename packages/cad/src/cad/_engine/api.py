"""The engine's verbs as functions, one per command; ``cli`` is a thin argparse over them.

    export(source, *destinations) -> list[Written]
    snapshot(source, out, *, display=None, camera=None, grid=False, pose=None,
             width=None, height=None, annotation=None, measurements=None) -> Drawn
    snapshot(source=None, *, job, the same flags) -> list[Drawn]
    inspect(source, ref=None) -> Facts (the build closure without a ref)
    check(source, check) -> dict (a manufacturing check, measured by its caller from the file)
    params(source, **values) -> dict (a model's parameters written into its script, the model built again)
    status() / stop()

A build goes to the script's own worker (``workers``), which does the work and keeps what it made in memory for the
next call; ``export``, ``inspect`` and ``check`` read the document's file in the calling
process (libcad), and run what needs the kernel in a process of the kernel's environment. No verb builds
source text: a script's models build when called by the script (``python model.py``), each call
returning the document's handle (``Document``), or from Python by ``Model.build()`` (``build_script``,
the debug seam), a ``Report``. ``hand_over`` makes a document of a shape a program holds
(``xbf(shape, name=...)``). Each verb takes a handle or a file path. A build writes the model as its
joints place it, and ``export`` writes that document as it is: a posed or partial file is a
function in the model's code. A picture, and the state a mechanism is drawn in, are
``snapshot``'s, never cached.

The engine counts nothing. After each build, ``export`` and ``snapshot`` it calls every
function in ``observers``, in the verb's thread, with one plain dict of what the verb did
(``_facts``): kinds, counts, times, the warm worker's part, and an error's type and frames --
never a name, a path or a message of the person's but the frames' files as Python has them. An
observer that raises is passed over, and the verb returns or raises as it would have. The server's
telemetry is one, appended by the server's own package in the processes that import it (law 3:
nothing here imports it); a model's own process, where only the library is, has none.
"""

from __future__ import annotations

import functools
import json
import math
import os
import re
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator, Protocol, TypeVar, cast

__all__ = ["Document", "Drawn", "EngineError", "Facts", "IN_CALLER", "IN_ENGINE", "NoDaemon", "Outdated", "Report",
           "Stopped", "Unanswered", "Unreached", "Written", "check", "export", "hand_over", "observers",
           "snapshot", "status", "stop", "inspect"]

class EngineError(RuntimeError):
    """A request the engine refused or could not run: its words; ``raised``: the type the engine failed with
    (``module.Name``), where its answer said (``type``: a failure, never a refusal), which the verb's facts
    tell its observers (``_error``); ``reason``: why a manufacturing check did not complete, one short word
    (``check``), None for any other failure; ``refusal``: whether one of no ``raised`` type is the request
    refused (its words say why), False for one its class says is the system's state, not the request's
    (``NoDaemon``, ``Outdated``, ``Stopped``, ``Unanswered``): what the facts' ``refused`` says (``_error``)."""

    raised: str | None = None
    reason: str | None = None
    refusal: bool = True
    lost: bool = False  # the worker that ran it went under it (``workers.WorkerLost``)


class NoDaemon(EngineError):
    """No process answered the request: never raised by this release, whose verbs run in the asking process and
    the script's worker; kept by name for code that catches it (law 14's tier 2). The system's state, no
    refusal."""

    refusal = False


class Outdated(EngineError):
    """Another release did the work without an option this library asked of it (an export's ``tolerance``,
    ``angle`` or ``zero``): never raised by this release, which does its exports itself; kept by name for code
    that catches it (law 14's tier 2). The system's state, no refusal."""

    refusal = False


def _files(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Every file a model's build wrote or kept: the model's own, then each child model's
    (``child_models``, the models its run ran, each of which writes its own files)."""
    found = dict(report.get("files") or {})
    for child in (report.get("child_models") or {}).values():
        found.update(child.get("files") or {})
    return found


@dataclass
class Report:
    """A build of one script: each model's report (``models``), in order; each holds the
    reports of the child models its run ran (``child_models``), each of which wrote its own
    files."""

    models: list[dict[str, Any]]
    wall: float = 0.0
    fresh: bool | None = None  # whether the worker was started for it; None built in this process

    @property
    def ok(self) -> bool:
        return all(report.get("ok") for report in self.models)

    @property
    def files(self) -> dict[str, dict[str, Any]]:
        return {path: row for report in self.models for path, row in _files(report).items()}

    def __iter__(self) -> Iterator[dict[str, Any]]:
        return iter(self.models)

    def __len__(self) -> int:
        return len(self.models)


@dataclass
class Written:
    """One file an export wrote, or found holding its bytes already and left as it was
    (``written`` False); a robot description's (an MJCF, a URDF) with what it holds (``robot``:
    ``Description.summary``, with the notes it was written with), None for any other file."""

    path: Path
    kind: str
    bytes: int
    seconds: float
    written: bool = True
    robot: dict[str, Any] | None = None


@dataclass
class Drawn:
    """A snapshot: the PNG and what the page drew (``report``)."""

    path: Path
    width: int
    height: int
    report: dict[str, Any]


Facts = dict


_UNSET: Any = object()


class Document:
    """A document's handle: what a model call returns, never a bare shape and never a report.

    ``id``, ``url`` (always None: a document has no page of its own; kept for code that reads it),
    ``name``, ``shape`` and the verbs ``export(*paths)`` and ``snapshot(out, **picture_options)``, which are
    ``export(handle, ...)`` and ``snapshot(handle, ...)``. ``shape`` is the built result as a build123d compound tree -- every assembly a
    ``Compound`` of its components, every part placed, named, coloured and given its material as the
    document has them -- read into this process from the document's ``.xbf`` (``_transferred``), and the
    kernel loaded, on its first access, never before. A child's handle, inside the body that
    calls it, holds the result itself: ``.shape`` is the shape this process made. A shape handed
    over (``hand_over``) holds the shape it was given. ``report`` is the build's report of it."""

    def __init__(self, name: str, script: Path, report: dict[str, Any], cwd: Path, *, shape: Any = _UNSET,
                 inside: bool = False) -> None:
        self.name = name
        self.script = Path(script)
        self.report = report
        self.cwd = Path(cwd)
        self._shape = shape
        self._inside = inside

    @classmethod
    def inside(cls, model: Any, shape: Any) -> "Document":
        """A child's handle inside the build that runs it: its id, and its result in this process."""
        report = {"ok": True, "id": model.id, "source": {"script": str(model.script), "name": model.name}}
        return cls(model.name, model.script, report, Path.cwd(), shape=shape, inside=True)

    @property
    def id(self) -> str:
        return str(self.report["id"])

    @property
    def url(self) -> str | None:
        return self.report.get("url")

    @property
    def ok(self) -> bool:
        return bool(self.report.get("ok"))

    @property
    def files(self) -> dict[str, dict[str, Any]]:
        """Every file the build wrote or kept: the model's, then each child model's."""
        return _files(self.report)

    def __repr__(self) -> str:
        return f"<document {self.name} {self.id}>"

    @property
    def shape(self) -> Any:
        if self._shape is _UNSET:
            from cad._engine.mechanism import TRANSFERRED

            shape = self._transferred().shape()
            shape.__dict__[TRANSFERRED] = self.name  # no joints came with it: ``posed`` says to pass the handle
            self._shape = shape
        return self._shape

    def _transferred(self) -> Any:
        """The document as an ``export.Source`` of this process: a model's read from its ``.xbf``, which its build
        wrote (law 10); a function with file decorators alone, which is no document, built here (``_built_here``).
        Nothing else is built."""
        from cad._engine import build as engine_build

        xbf = (self.report.get("source") or {}).get("xbf")
        if xbf:
            path = Path(str(xbf))
            path = path if path.is_absolute() else self.cwd / path
            return engine_build.held_source(path.read_bytes(), self.name)
        return self._built_here()

    def _built_here(self) -> Any:
        """A function with file decorators alone, built in this process to hand its shape over."""
        from cad._engine import build as engine_build

        reports = engine_build.build(self.script, [self.name], log=lambda _text: None, cwd=self.cwd)
        failed = next((report for report in reports if not report.get("ok")), None)
        if failed is not None:
            raise EngineError(str(failed.get("error") or f"{self.name} did not build"))
        found = engine_build.held(self.script, self.name)
        if found is None:
            raise EngineError(f"no model named {self.name!r} is built in this process")
        return found

    def _outside(self, verb: str) -> None:
        if self._inside:
            raise TypeError(f"{verb} of {self.name}: the body that calls it is building it; {verb} the "
                            "document the model call returns, once the build is done")

    def export(self, *destinations: Any, tolerance: float | None = None, angle: float | None = None,
               zero: str | None = None) -> list[Written]:
        """``export(handle, *destinations)``: the document written to each destination; a GLB, an STL or a
        3MF meshed to within ``tolerance`` (mm) and ``angle`` (degrees) when either is given, a robot
        description taken at the mechanism state ``zero`` when one is given, as ``export`` does."""
        self._outside("export")
        return _said(_exporting(self, destinations, tolerance=tolerance, angle=angle, zero=zero), destinations)

    def snapshot(self, out: Any, *, display: Any = None, camera: Any = None, grid: bool = False,
                 preview: bool = False, pose: Any = None, width: int | None = None, height: int | None = None,
                 size_profile: str | None = None, daemon: bool = True, annotation: Any = None,
                 measurements: Any = None) -> Drawn:
        """``snapshot(handle, out, ...)``: the document drawn into ``out`` (a ``.png``); every option is
        the ``snapshot`` verb's, about the picture."""
        self._outside("snapshot")
        return cast(Drawn, snapshot(self, out, display=display, camera=camera, grid=grid, preview=preview,
                                    pose=pose, width=width, height=height, size_profile=size_profile, daemon=daemon,
                                    annotation=annotation, measurements=measurements))


def _handed_bytes(shape: Any, name: str, animations: Any) -> bytes:
    """A shape handed over as the bytes of its document (``document.saved_bytes``), made in this
    process: its parts, names, colours, materials, placements and the declarations on it -- joints,
    mechanism states, sequences, couplings -- and its animations (``animations=``: the ``animation()``
    builders, each on the shape or a shape below it)."""
    import build123d as bd

    from cad._engine import document
    from cad._engine.animations import ANIMATIONS, Animation

    if not isinstance(shape, bd.Shape):
        raise TypeError(f"a shape saved or exported is a build123d shape, not {type(shape).__name__}")
    if shape.__dict__.get("_wrapped") is None:
        raise ValueError(f"the shape {name!r} is empty")
    given = list(animations or [])
    if given:
        below: list[Any] = []
        stack = [shape]
        while stack:
            node = stack.pop()
            below.append(node)
            stack.extend(getattr(node, "children", None) or ())
        for found in given:
            if not isinstance(found, Animation):
                raise TypeError(f"animations= takes animation() builders, not {type(found).__name__}")
            if not any(node is found.assembly for node in below) or \
                    found.name not in (found.assembly.__dict__.get(ANIMATIONS) or {}):
                raise ValueError(f"animation {found.name!r} is on no shape of {name!r}: make it on the shape handed "
                                 "over, or on a part of it")
    tree = document.collect(shape, name)
    for part in tree.parts:
        part.shape = document.direct(part.shape)
        part.key = document.part_key(part.shape)
    document.merge(tree)
    return document.saved_bytes(tree, name)


def _occurrences(data: bytes, stem: str) -> int | None:
    """The part occurrences of the document ``data`` (an ``.xbf``'s bytes), as libcad's structure of it lists them;
    None where it cannot be read."""
    import cad._libcad

    try:
        with cad._libcad.open(data, format="xbf", stem=stem) as document:
            return len(json.loads(document.structure()).get("instances") or [])
    except Exception:  # noqa: BLE001 - a count left unsaid, never a failed save
        return None


def _beside(frame: Any, path: Any) -> Path:
    """``path`` as a shape's file is written: relative to the calling script's folder (``frame``'s file), or the working
    folder where there is no script."""
    filename = frame.f_code.co_filename if frame is not None else ""
    base = Path(filename).parent if filename and os.path.isfile(filename) else Path.cwd()
    return Path(os.path.abspath(base / os.fspath(path)))


def write_shape(shape: Any, kind: str, out: Any, name: Any, frame: Any = None, tolerance: float | None = None,
                angle: float | None = None) -> Path:
    """``cad.export(shape, "crate.step")`` (and ``step(shape, "crate.step")``, its earlier spelling, and its siblings):
    that one file of a shape this program holds, written now, in this
    process, as a declared file is (``export.translate`` of the shape's document: ``_handed_bytes``), at ``out``, else
    ``<name>`` and the kind's suffix, relative to the calling script's folder, or the working folder (``_beside``). No
    ``.xbf``, no record, nothing of the engine's: the path written."""
    from cad._engine import export
    from cad._engine.model import SUFFIXES

    if out is None and not name:
        raise TypeError(f"cad.export(shape, 'part{SUFFIXES[kind]}'): a file of a shape takes its path")
    path = _beside(frame, out if out is not None else name + SUFFIXES[kind])
    label = name or path.stem
    export.translate(export.Held(_handed_bytes(shape, label, None), label), kind, path, tolerance, None, angle)
    return path


def hand_over(shape: Any, name: Any, *, animations: Any = None, frame: Any = None, out: Any = None) -> Document:
    """``cad.save(shape, "crate.xbf")`` (and ``xbf(shape, ...)``, its earlier spelling): a document made of a shape
    this program holds -- from a script or a REPL, no function, no body -- written by this process as its
    ``.xbf``, which a page serves and every verb exports as any other document's: there is no command that builds it
    again. A model's document is its ``.xbf`` (law 10): at ``out`` where given, else ``<name>.xbf``, resolved as
    every path is (``_beside``), written only where it differs or is missing; its id is that file's
    (``ids.file_id``). The handle's ``shape`` is ``shape`` itself."""
    from cad._engine import model as declaring
    from cad._engine.ids import canonical, check_name, file_id
    from cad._engine.said import shown

    if getattr(declaring._CONTEXT, "build", None) is not None:
        raise TypeError("cad.save(shape, 'part.xbf') saves a shape from a script or a REPL; a model's body returns "
                        "its shape, and calls its children")
    if name is None and out is None:
        raise TypeError("cad.save(shape, 'part.xbf'): a shape saved takes its path")
    if name is None:  # named by its file, as a file of a shape is (``write_shape``)
        name = Path(os.fspath(out)).stem
    check_name(name)
    filename = frame.f_code.co_filename if frame is not None else ""
    scope = canonical(filename if filename and os.path.isfile(filename) else os.getcwd())
    # Its .xbf: at ``out`` where given, else ``<name>.xbf``, resolved as every path is (``_beside``).
    saved = _beside(frame, out if out is not None else f"{name}.xbf")
    ident = file_id(saved)
    data = _handed_bytes(shape, name, animations)
    # Written here, as a build's .xbf is, only where it differs or is missing.
    from cad._engine.atomic_replace import put

    saved.parent.mkdir(parents=True, exist_ok=True)
    put(saved, lambda temporary: temporary.write_bytes(data), compare=True)
    _record_ids([{"ok": True, "id": ident, "source": {"xbf": str(saved)},
                  "delta": {"parts": {"now": _occurrences(data, saved.stem)}}}])
    report = {"ok": True, "model": name, "id": ident, "url": None,
              "source": {"script": scope, "name": name, "xbf": str(saved)}, "kind": "shape", "bytes": len(data)}
    if frame is not None and frame.f_globals.get("__name__") == "__main__":
        print(f"{name}: handed over ({len(data) / 1e6:.1f} MB)")
        print(f"  {shown(saved)}")
        if sys.stdout is not None:  # None: a program started with it closed
            sys.stdout.flush()  # read now, as a model call's report is (``cli._reported``)
    return Document(name, Path(scope), report, Path.cwd(), shape=shape)


# --- another process's answer ----------------------------------------------------------------


def _failed(answer: dict[str, Any]) -> Exception:
    """What a request that failed in the engine raises here: a refusal as the type it was raised
    as there (``worker.refusal``: an ``ExportRefused``, a ``SnapshotRefused``, a ``KinematicsError``,
    any ``ValueError`` of the engine's), so a caller tells it from a failure as it does with
    ``daemon=False`` and the CLI exits 2 for it; anything else an ``EngineError``, its words."""
    import importlib

    text = str(answer["failed"])
    if answer.get("stopped"):
        return Stopped(text)  # the engine stopping under it (``checks_runner.Runner``): run it again
    module, _, name = str(answer.get("kind") or "").partition(":")
    kind: Any = None
    if module == "builtins" or module == "cad._engine" or module.startswith("cad._engine."):
        try:
            kind = getattr(importlib.import_module(module), name, None)
        except ImportError:
            kind = None
    if not (isinstance(kind, type) and issubclass(kind, ValueError)):
        if module:
            return ValueError(text)
        failed = EngineError(text)
        if isinstance(answer.get("type"), str):
            failed.raised = answer["type"]  # what the engine failed with: the facts' type (``_error``)
        if isinstance(answer.get("reason"), str):
            failed.reason = answer["reason"]  # why a check did not complete (``check``)
        return failed
    try:
        error = kind(text)
    except TypeError:  # a refusal whose type takes more than its words
        error = ValueError(text)
    # A snapshot's refusal: the part it refused; a change of parameters refused: why, by one word, what to do,
    # and a parameter's own reason.
    for key in ("part", "code", "hint", "reason"):
        if key in answer and hasattr(error, key):
            setattr(error, key, answer[key])
    error._engine_refusal = True  # type: ignore[attr-defined]  # the worker's, not this process's (``_error``)
    return error


def _program() -> str | None:
    """The program this process runs, ``__main__``'s file, which an order to the engine names; None where
    it has no file."""
    found = getattr(sys.modules.get("__main__"), "__file__", None)
    return os.path.abspath(found) if isinstance(found, str) and os.path.isfile(found) else None


def _umask() -> int | None:
    """This process's file mode mask, read without changing it where the system says it (Linux); elsewhere set
    and set back at once, the one way Python has to read it. None on Windows, which has none to carry."""
    if os.name == "nt":
        return None
    try:
        with open("/proc/self/status", encoding="ascii") as status:
            for line in status:
                if line.startswith("Umask:"):
                    return int(line.split()[1], 8)
    except (OSError, ValueError, IndexError):
        pass
    mask = os.umask(0o077)
    os.umask(mask)
    return mask


_RUN: list[str] = []


def _run() -> str:
    """This process's run: its pid and a token of its own (a pid is used again), made on its
    first build; a forked child makes its own. The worker serves one run's calls of a script
    from one load while its files stand as they were (``build.build``)."""
    if not _RUN or not _RUN[0].startswith(f"{os.getpid()}:"):
        _RUN[:] = [f"{os.getpid()}:{os.urandom(8).hex()}"]
    return _RUN[0]


def _built(script: Path, functions: list[str] | None, *, verify: bool = False, profile: bool = False,
           log: Callable[[str], None] | None = None, daemon: bool = True,
           progress: Any = None) -> tuple[list[dict[str, Any]], Any, float]:
    """One build of a script's models in the script's worker (``workers.reach``), or in this process: its reports,
    whether the worker was started for it (None built here), and its wall time. Where no worker can be had, or
    ``daemon=False``, the build runs here, and a build that wanted a worker says once, on stderr, why it had none
    (``_alone``). Where the build is goes, frame by frame, to ``progress`` (``progress.py``): by default a bar on
    stderr when it is a terminal and nowhere when it is not; ``False`` nowhere; a callable takes each frame. Each
    model's report holds its last (``progress``)."""
    from cad._engine import progress as progressing

    frames, bar = progressing.sink(progress)
    shown = log or (lambda _text: None)
    if bar is not None:
        shown = bar.around(shown)  # a line of the log goes above the bar
    cwd = Path.cwd()
    started = time.perf_counter()

    def told(text: str) -> None:
        print(text, file=sys.stderr)

    waiting = bar.around(told) if bar is not None else told
    try:
        answer = _in_worker(script, functions, cwd, verify, profile, shown, waiting, frames) if daemon else None
        if answer is None:
            if daemon:
                _alone(waiting)
            reports, fresh = _here(script, functions, cwd, verify, profile, shown, frames), None
        else:
            reports, fresh = answer["done"], (answer.get("worker") or {}).get("fresh")
    finally:
        if bar is not None:
            bar.close()
    _record_ids(reports)
    return reports, fresh, time.perf_counter() - started


def _record_ids(reports: list[dict[str, Any]]) -> None:
    """Each document a build or a save wrote, its id beside its file (``record.ids_append``), where a later command
    finds its file by the id (``LOCATE``: a page of the viewer's, a handle's) with nothing running. Never fails."""
    from cad._engine import record
    from cad._engine.ids import stamp

    def each(rows: list[dict[str, Any]]):
        for row in rows or []:
            if isinstance(row, dict):
                yield row
                yield from each(row.get("children") or [])

    for report in each(reports):
        xbf = (report.get("source") or {}).get("xbf")
        if report.get("ok") and report.get("id") and isinstance(xbf, str) and os.path.isabs(xbf):
            parts = ((report.get("delta") or {}).get("parts") or {}).get("now")
            try:
                version = stamp(os.stat(xbf)) if type(parts) is int else None
                record.ids_append(report["id"], xbf, parts if version else None, version)
            except (OSError, ValueError):
                pass


def _here(script: Path, functions: list[str] | None, cwd: Path, verify: bool, profile: bool,
          shown: Callable[[str], None], frames: Any) -> list[dict[str, Any]]:
    """The build in this process."""
    from cad._engine import build as engine_build
    from cad._engine import progress as progressing
    from cad._engine.build import BuildError

    said = progressing.Progress(frames or (lambda _frame: None), script=script, cwd=cwd)
    try:
        with progressing.building(said):
            said.load()
            reports = engine_build.build(script, functions, log=shown, cwd=cwd, verify=verify, profile=profile)
    except BuildError as error:
        raise EngineError(str(error)) from None
    said.attach(reports)
    return reports


def _in_worker(script: Path, functions: list[str] | None, cwd: Path, verify: bool, profile: bool,
               shown: Callable[[str], None], waiting: Callable[[str], None], frames: Any) -> dict[str, Any] | None:
    """The build asked of the script's worker (``_asked``): its answer, or None where no worker can take it, why kept
    in ``workers.last_reason``. A worker that refuses it because it goes took nothing of it, so the script's worker
    is reached again -- the one going waited for where it is still at work, then a fresh one started
    (``workers.reach``) -- and asked, once more at most: this build never runs in this process beside an older one of
    the same script still under way in a worker that goes, which would write its files over this one's. One that
    goes because what an earlier load ran may remain in it (``build.Unsettled``) said so before it built anything:
    this build runs in this process, and the next run starts a fresh worker."""
    from cad._engine import workers

    for _again in range(2):
        answer = _asked(script, functions, cwd, verify, profile, shown, waiting, frames)
        if answer is None or answer.get("code") != workers.RETIRING:
            return answer
        if answer.get("unsettled"):
            break
    workers.last_reason = str(answer["failed"])
    return None  # each worker reached was going, or the one reached built nothing of it


def _asked(script: Path, functions: list[str] | None, cwd: Path, verify: bool, profile: bool,
           shown: Callable[[str], None], waiting: Callable[[str], None], frames: Any) -> dict[str, Any] | None:
    """The build asked of the script's worker, its frames relayed as they come: its answer -- the refusal of a
    worker that goes among them (``workers.RETIRING``) --, or None where no worker can take it (none can be had, or
    the one reached is another environment's), why kept in ``workers.last_reason``. A worker gone under the build is
    an ``EngineError`` that says why (``workers.WorkerLost``), never built again here."""
    from cad._engine import workers
    from cad._engine.client import environment

    told: list[str] = []

    def say(text: str) -> None:  # of a worker met that does not greet: why this run waits, or what became of it
        told.append(text)
        waiting(f"cad: {text}")

    worker = workers.reach(script, say=say)
    if worker is None:
        return None
    from cad._engine import record

    busy = None if told else workers.busy_with(script, record.entry(worker.key))  # a worker's key names its entry
    if busy is not None:  # an earlier build under way, an interrupted run's maybe: this one waits behind it
        waiting(f"cad: {busy}")

    def relay(message: dict[str, Any]) -> None:
        if "progress" in message:
            if frames is not None:
                frames(message["progress"])
            return
        if "log" not in message:
            return
        if message.get("stream") in ("waiting", "notice"):  # said whoever logs: the worker's first load of the
            waiting(message["log"])  # kernel (``worker.kernel``), its cache moved (``Serving.cache``)
            return
        shown(message["log"] if message.get("stream") == "model" else f"  {message['log']}")

    # The run's context, which the worker builds in as its own (``worker.adopt``, ``build._as_the_run``): its
    # folder, its environment, its arguments and its file mode mask.
    order = {"op": "build", "key": worker.key, "script": str(script), "functions": functions, "cwd": str(cwd),
             "verify": verify, "profile": profile, "run": _run(), "program": _program(), "env": environment(),
             "argv": [str(each) for each in sys.argv], "umask": _umask()}
    began = time.perf_counter()
    with worker:
        try:
            answer, _payload = worker.request(order, relay)
        except KeyboardInterrupt as interrupted:
            # The run stops waiting; its build goes on in the worker, which outlives it. Said in one line where the
            # program is ``cad run``'s (``cad._internal.program``), and beside the traceback elsewhere.
            line = (f"cad: interrupted; the build of {script.name} goes on in its worker (pid {worker.pid}): "
                    "`cad stop` ends it")
            interrupted.add_note(line)
            interrupted.cad_said = line  # type: ignore[attr-defined]
            raise
        except workers.WorkerLost as lost:
            failed = EngineError(str(lost))
            failed.reason, failed.refusal = lost.reason, False  # the worker's state, not the request's
            failed.lost = True
            _died(order["env"], failed, time.perf_counter() - began)
            raise failed from None
    _heard("worker", answer.get("worker"))
    if "exit" in answer:  # the model's ``sys.exit``: this process exits so, as under ``python SCRIPT``
        raise SystemExit(answer["exit"])
    if "failed" in answer:
        if answer.get("code") == workers.RETIRING:
            return answer
        if answer.get("code") == workers.OTHER_ENV:
            workers.last_reason = str(answer["failed"])
            return None
        raise _failed(answer)
    return answer


def _died(env: dict[str, str], failed: EngineError, seconds: float) -> None:
    """The facts of a build whose worker died under it, left in the record (``cad._engine.facts``) by the process that
    saw it die, as the worker leaves those of every build it answers: a worker gone keeps none of its own, and the
    viewer or the next ``cad`` command counts them for the person who asked (``engine_telemetry.drain_facts``)."""
    try:
        from cad._engine import facts

        facts.spool("build", env=env, facts=_facts("build", (), {}, {}, None, failed, seconds))
    except Exception:  # noqa: BLE001 - a count never fails the build it counts
        pass


# Whether this process said why it builds alone (``_alone``): once, per process.
_ALONE: dict[str, Any] = {"pid": None}


def _alone(say: Callable[[str], None]) -> None:
    """The one line a process that builds with no worker says, once: why (``workers.last_reason``)."""
    from cad._engine import workers

    if _ALONE["pid"] == os.getpid():
        return
    _ALONE["pid"] = os.getpid()
    say(f"cad: built in this process, with no worker ({workers.last_reason or 'none could start'}): each run "
        "loads the script again")


def build_script(script: Path, functions: list[str] | None = None, *, verify: bool = False, profile: bool = False,
                 log: Callable[[str], None] | None = None, daemon: bool = True, progress: Any = None) -> Report:
    """A script's models -- ``functions``, or every one it defines -- each built as its
    decorators declare, and every child model each calls as its own declare (law 10): what
    explicit ``Model.build()`` requests ask. A script takes no file
    flags: its decorators are the whole definition of what it writes (law 11). ``progress`` as
    ``_built`` has it."""
    reports, fresh, wall = _built(Path(script).resolve(), functions, verify=verify, log=log, daemon=daemon,
                                  progress=progress, profile=profile)
    return Report(reports, round(wall, 4), fresh)


def _source(source: Any) -> dict[str, Any]:
    """What an export or a snapshot reads: a document's handle (``Document``: ``{"id"}``, the document the
    engine holds, read as it is and never built), a ``Model`` this Python program names (``daemon=False`` only:
    built in this process, cold; through the engine the model is called first, ``_called``), or an on-disk
    document's or mesh file's path."""
    from cad._engine.export import MESHES, SOURCES, ExportRefused
    from cad._engine.model import Model

    if isinstance(source, Model):
        return {"script": str(source.script), "function": source.name}
    if isinstance(source, Document):
        return {"id": source.id}
    from cad._engine.addresses import web_link

    text = os.fspath(source)
    if web_link(text) is not None:
        raise ExportRefused(f"{web_link(text)} is a link: name its file here (the cad command reads a link)")
    path = Path(text).resolve()
    if path.suffix.lower() not in SOURCES + MESHES:
        raise ExportRefused(f"{path.name} is no document: an export reads an .xbf, a .step or a mesh "
                            f"({', '.join(MESHES)}){_run_first(text, 'export')}")
    if not path.is_file():
        raise ExportRefused(f"no document {path}")
    return {"path": str(path)}


def export(source: Any, *destinations: Any, tolerance: float | None = None, angle: float | None = None,
           zero: str | None = None,
           log: Callable[[str], None] | None = None, daemon: bool = True,
           progress: Callable[[dict], None] | None = None) -> list[Written]:
    """Write a document to each destination, its kind from its suffix (``.xbf``, ``.step``,
    ``.glb``, ``.stl``, ``.3mf``, ``.dxf`` of a planar document, and ``.xml`` or ``.mjcf``: an MJCF, the
    document's robot description as MuJoCo reads one, its meshes in an ``assets`` folder beside it,
    ``export/mjcf.py``; ``.urdf``: the same description as ROS reads one, its meshes in a ``meshes``
    folder beside it, ``export/urdf.py``): the document of an
    ``.xbf``, of a ``.step`` read into one, of a handle (``Document``: its file, read as it is and never built), or
    of a ``Model`` (called first, as this program's own call of it builds it); or a mesh file (``.glb``,
    ``.stl``, ``.3mf``) to the other two mesh kinds, each file holding what its format carries,
    with no CAD kernel loaded (a mesh has no B-rep: no xbf, STEP, DXF, MJCF or URDF is made from one). Several
    destinations read the document once. The file holds what the code built: no option selects a part or a state
    (``README``, the law of options). It is done by this process, which reads the file (``_exported``). A GLB
    carries every configuration sequence the document defines, as a clip. A GLB, an STL and a 3MF are
    meshed at the engine's one tolerance, the viewer's (a quarter per cent of each part and 28.5
    degrees), unless ``tolerance`` gives an absolute ceiling in millimetres (at least
    ``export.MIN_TOLERANCE``), for a print whose fits are finer or a picture whose curves are, or
    ``angle`` a ceiling in degrees (``export.MIN_ANGLE`` to ``export.MAX_ANGLE``): each part is then
    meshed again at the finer of each for these files, and each file says it; every destination is
    then a GLB, an STL or a 3MF. An MJCF and a URDF are the robot description at the as-built state,
    unless ``zero`` names a mechanism state to take every joint's zero at (``describe``'s **The zero**:
    the bodies posed there, each joint's value there its zero, its limits and the other states around
    it); every destination is then an MJCF or a URDF. Each robot file's ``Written.robot`` says what it
    holds, and the program's own call says it on stderr after the file's line (``said.robot``). A call
    the program's own
    code makes (``python exports.py``) says each file, as ``cad export`` does. Where the export is
    goes, frame by frame, to ``progress`` (``progress.py``: its ``read`` of a file source, each
    destination's ``write``), as ``_built`` takes it: by default a bar on stderr when it is a
    terminal and nowhere when it is not, ``False`` nowhere, a callable each frame."""
    from cad._engine import progress as progressing

    frames, bar = progressing.sink(progress)
    if bar is not None:
        log = bar.around(log or (lambda _text: None))  # a line of the log goes above the bar
    try:
        return _said(_exporting(source, destinations, log, daemon, frames, tolerance, angle, zero), destinations)
    finally:
        if bar is not None:
            bar.close()


def _said(written: list[Written], destinations: tuple) -> list[Written]:
    """``written``, a line said of each file when the call is the program's own (the first frame
    outside this module and the library's dispatch of it -- a verb's, ``cad.export``, and a document type's --,
    past the verb's observer, is ``__main__``'s), as a model call's report is said (``Model.__call__``)."""
    frame = sys._getframe(1)
    while frame is not None and frame.f_globals.get("__name__") in (__name__, "cad._internal.verbs",
                                                                     "cad._internal.document_type"):
        frame = frame.f_back
    if frame is not None and frame.f_globals.get("__name__") == "__main__":
        from cad._engine.said import written as said_written

        said_written(written, destinations)
    return written


def _exporting(source: Any, destinations: tuple, log: Callable[[str], None] | None = None, daemon: bool = True,
               progress: Callable[[dict], None] | None = None, tolerance: float | None = None,
               angle: float | None = None, zero: str | None = None) -> list[Written]:
    from cad._engine.export import ExportRefused, angle_of, kind_of, tolerance_of, zero_of

    if not destinations:
        raise ExportRefused("export names at least one destination")
    resolved = [Path(os.fspath(destination)).resolve() for destination in destinations]
    from cad._engine.atomic_replace import unwritable

    for destination in resolved:
        kind_of(destination)
        why = unwritable(destination)  # a path no file can be written at: refused before anything runs
        if why:
            raise ExportRefused(why)
    tolerance, angle = tolerance_of(tolerance, resolved), angle_of(angle, resolved)
    zero = zero_of(zero, resolved)
    source = _called(source, daemon)
    spec = _source(source)
    if "path" in spec:
        from cad._engine.export import refused

        for destination in resolved:  # every one, before anything is written
            why = refused(spec["path"], destination)
            if why:
                raise ExportRefused(why)
    cwd = str(source.cwd) if isinstance(source, Document) else os.getcwd()
    shown = log or (lambda _text: None)
    order = {"op": "export", "source": spec, "destinations": [str(path) for path in resolved], "cwd": cwd,
             **({"tolerance": tolerance} if tolerance is not None else {}),
             **({"angle": angle} if angle is not None else {}),
             **({"zero": zero} if zero is not None else {})}
    done = _exported(order, spec, shown, progress, held=source if isinstance(source, Document) else None)
    return [Written(Path(row["path"]), row["kind"], row["bytes"], row["seconds"], row.get("written", True),
                    row.get("robot")) for row in done["files"]]


def _called(source: Any, daemon: bool) -> Any:
    """A ``Model`` source through the engine is its call's document: the model is built as a call
    of it builds -- its run, its program, its ``.xbf`` and the served documents with it, so
    an unchanged model is taken from its key or replayed by the program's one memo pass -- and the
    export or the snapshot reads that document by its handle. Any other source as it is."""
    from cad._engine.model import Model

    if not (daemon and isinstance(source, Model)):
        return source
    called = source()
    heard = getattr(_HEARD, "facts", None)
    if heard is not None:
        heard.pop("worker", None)  # its build's, which its answer counts: the verb's worker is the one it runs in
    return called


def _exported(order: dict[str, Any], spec: dict[str, Any], shown: Callable[[str], None],
              progress: Callable[[dict], None] | None = None, *, held: Any = None) -> dict:
    """An ``export`` request (``worker._export``'s) answered by this process, reading the file: a document named by
    its handle is its file (``_file_of``), read as it is and never built. A STEP, an STL, a 3MF or a GLB of
    an ``.xbf`` or a STEP at the default mesh, and nothing drawn, is written by libcad in this process
    (``_by_occt``), the bytes the engine's own export of the document writes by libcad too (``export._by_libcad``);
    every other export by the kernel's writers -- in this process
    where it holds the kernel (or needs none: a mesh file's), else in a process of the kernel's environment
    (``_by_kernel``: for the ``cad`` command, the installation's base). A still (an order with ``draw``) is of a
    document that is no file. Its progress frames go to ``progress`` where one is given (``progress.py``)."""
    if "id" in spec:
        path = _file_of(spec["id"], held)
        if path is None:
            # A handle whose document is no file (a shape a program holds, a function with file decorators alone):
            # its document as this process holds it, translated here.
            return _export_held(order, held, shown, progress)
        spec = {"path": str(path)}
        order = {**order, "source": spec}
        for destination in order["destinations"]:  # every one, before anything is written
            from cad._engine.export import ExportRefused, refused

            why = refused(spec["path"], destination)
            if why:
                raise ExportRefused(why)
    done = _by_occt(order, shown, progress) if "path" in spec else None
    if done is None:
        done = _here_or_kernel(order, shown, progress)
    _heard("reports", done.get("reports"))
    if WROTE is not None:
        for row in done.get("files") or []:
            try:
                WROTE(row)
            except Exception:  # noqa: BLE001 - what a listener makes of a file never fails the export
                pass
    failed = [report for report in done.get("reports") or [] if not report.get("ok")]
    if failed:
        raise EngineError(failed[0].get("error") or f"the build of {failed[0].get('model')} failed")
    return done


class _Live(Protocol):
    """``LIVE``'s shape: a document id, and whether what the worker recorded of its parameters is wanted too."""

    def __call__(self, ident: str, parameters: bool = False) -> dict[str, Any] | None: ...


#: Where the file of a document id is, in a process that knows more than the id itself: the ``cad`` command's
#: (``cad._cli.engine_verbs``: the library's files and its projects' folders), set as it starts; None elsewhere,
#: where a handle names its file itself (``_file_of``).
LOCATE: Callable[[str], str | None] | None = None
#: What a live worker holds of the model a document id names (``{"state", "builtAt", "source", "files", ...}``),
#: where something in this process can tell; None: nothing tells, and every document is its file.
LIVE: _Live | None = None
#: The Python of an environment that holds the CAD kernel, for a process whose own holds none: the ``cad``
#: command's (``cad._cli.engine_verbs``: the installation's base, made on first need, saying so). None, or a
#: process that holds the kernel: this interpreter.
KERNEL: Callable[[], str] | None = None
#: Told each file an export wrote (its row: ``path``, ``kind``, ``bytes``, an xbf's ``parts``), where something in
#: this process keeps what it knows of files: the ``cad`` command's (the library's note of an xbf's part count).
WROTE: Callable[[dict[str, Any]], None] | None = None


def _live(ident: str, parameters: bool = False) -> dict[str, Any] | None:
    """What a live worker holds of model document ``ident`` (``LIVE``), or None; with ``parameters``, also what it
    recorded of the document's parameters (``"parameters"``: ``{"script", "rows"}``, or None)."""
    if LIVE is None:
        return None
    try:
        found = LIVE(ident, parameters=True) if parameters else LIVE(ident)
    except Exception:  # noqa: BLE001 - what a worker says never fails a verb
        return None
    return found if isinstance(found, dict) else None


def _file_of(ident: str, held: Any = None) -> Path | None:
    """The file of document ``ident``: the ``.xbf`` a handle names (``held``: its report's ``source.xbf``, a model's
    build's or a shape's ``hand_over``, a relative one beside the handle's ``cwd``), else where this process finds the
    id (``LOCATE``) -- None for a handle whose document is no file; ``serve.NotHeld`` for an id that names no file
    that is there (``no document <id> is held``)."""
    from cad._engine.serve import NotHeld

    if isinstance(held, Document):
        named = (held.report.get("source") or {}).get("xbf") or held.report.get("path")
        if isinstance(named, str) and named:
            path = Path(named) if os.path.isabs(named) else held.cwd / named
            if path.is_file():
                return path
        if held._shape is not _UNSET:
            return None
    found = LOCATE(ident) if LOCATE is not None else None
    if found and os.path.isfile(found):
        return Path(found)
    if isinstance(held, Document) and held._shape is not _UNSET:
        return None
    raise NotHeld(f"no document {held.name if isinstance(held, Document) else ident} is held")


def _carries_kernel() -> bool:
    """Whether this process's environment holds the CAD kernel (found, none loaded)."""
    import importlib.util

    try:
        return importlib.util.find_spec("OCP") is not None and importlib.util.find_spec("build123d") is not None
    except (ImportError, ValueError):
        return False


def kernel_python() -> str:
    """The Python that runs kernel work for this process: its own where it holds the kernel, else ``KERNEL``'s."""
    if KERNEL is None or _carries_kernel():
        return sys.executable
    return KERNEL()


def _by_occt(order: dict[str, Any], shown: Callable[[str], None],
             progress: Callable[[dict], None] | None) -> dict | None:
    """An export of a file libcad writes (``cad._libcad.Document.export``): an ``.xbf``'s or a STEP's, to STEP, STL, 3MF
    or GLB, at the default mesh, nothing drawn. Every export of a document at that mesh is libcad's, the engine's own
    too (``export._by_libcad``: a build's declared files, ``cad.export`` of a shape, ``worker._export``), so these are
    their bytes; the kernel's writers place parts as the kernel reads the file, which can differ from libcad's
    canonical placements and points in last bits. Read once and written by the file's reader
    (``readers.export``: else by the same component here, ``occt_exports``), which answers the bytes; each destination
    landed here whole and only where its bytes differ (``atomic_replace.put``). What each file's writer says of it is
    said as the kernel's export says it (``export.Prepared.land``). None for any other export, or where libcad does
    not read here: the kernel's."""
    from cad._engine.export import SOURCES, kind_of

    path = Path(order["source"]["path"])
    destinations = [Path(destination) for destination in order["destinations"]]
    if (path.suffix.lower() not in SOURCES or not destinations or any(key in order for key in (
            "tolerance", "angle", "zero", "draw", "check"))
            or any(kind_of(target) not in _OCCT for target in destinations)):
        return None
    try:
        import cad._libcad
    except ImportError:
        return None
    if cad._libcad.unavailable() is not None:
        return None
    from cad._engine import progress as progressing
    from cad._engine import readers
    from cad._engine.atomic_replace import put
    from cad._engine.export import ExportIncomplete
    from cad._engine.worker import job_progress

    said = job_progress(progress or (lambda _frame: None), order)
    files: list[dict[str, Any]] = []
    with progressing.building(said):
        found = readers.export(path, destinations)
        for index, (target, (data, row)) in enumerate(zip(destinations, found)):
            clock = time.perf_counter()
            for line in row["told"]:
                shown(line)
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                written, size = put(target, lambda temporary, data=data: temporary.write_bytes(data))
            except Exception as error:
                if not index:
                    raise
                raise ExportIncomplete([each.name for each in destinations[:index]], target.name,
                                       [each.name for each in destinations[index + 1:]], error) from error
            files.append({"path": str(target), "kind": row["kind"], "bytes": size,
                          "seconds": round(row["seconds"] + time.perf_counter() - clock, 4), "written": written,
                          **({"mesh": row["mesh"]} if "mesh" in row else {})})
    return {"reports": [], "files": files, "drawn": None}


def occt_exports(path: Path, destinations: list[Path], tell: Callable[..., None] | None = None,
                 document: Any = None) -> list[tuple[bytes, dict[str, Any]]]:
    """The file at ``path`` (an ``.xbf`` or a STEP) read once by libcad and written as each of ``destinations``
    (``cad._libcad.Document.export``, the bytes the engine's export writes: ``export._by_libcad``): each one's bytes,
    and its ``kind``, the ``seconds`` it took (the read with the first) and what its writer says of it (``told``: the
    faces of a part meshed without triangles, the parts whose texture maps a look leaves out, as
    ``export.Prepared.land`` says them). Its stages go to ``tell`` (``tell(stage, **where)``), else to this
    process's job (``progress.say``). A reader's answer and the asking process's own alike. ``document``: the file
    as libcad read it already, left open (a document's reader's, ``Kept.export``, its parts given their meshes), written from and not read again (its read said by whoever read it)."""
    import contextlib

    import cad._libcad

    from cad._engine.export import LOOKS, kind_of, told_meshed
    from cad._engine.progress import say
    from cad._engine.serve import _unread

    tell = tell or say
    clock = time.perf_counter()
    held = contextlib.nullcontext(document)
    if document is None:
        tell("read", detail=path.name)
        try:
            document = cad._libcad.open(path.read_bytes(), format="step" if path.suffix.lower() != ".xbf" else "xbf",
                                     stem=path.stem)
        except cad._libcad.Refused as error:
            raise _unread(path, error) from None
        held = document
    found: list[tuple[bytes, dict[str, Any]]] = []
    with held:
        structure = json.loads(document.structure())
        read = time.perf_counter() - clock
        for index, target in enumerate(destinations):
            clock = time.perf_counter()
            tell("write", detail=target.name, count=[index, len(destinations)])
            kind = kind_of(target)
            told: list[str] = []
            written = document.export(_OCCT[kind])
            if kind != "step":
                told_meshed(document, structure, target, kind in LOOKS, told.append)
            found.append((written, {"kind": kind, "told": told,
                                    "seconds": (read if not index else 0.0) + time.perf_counter() - clock}))
    return found


# What libcad writes, by the export's kind: its own name for each.
_OCCT = {"step": "step", "stl": "stl", "threemf": "3mf", "glb": "glb"}


def _here_or_kernel(order: dict[str, Any], shown: Callable[[str], None],
                    progress: Callable[[dict], None] | None) -> dict:
    """An export by the kernel's writers (``worker._export``): a document's file by its reader's kernel process
    (``_kernel_export``); with no reader, or of no document's file, in this process where it holds the kernel, or
    the export needs none (a mesh file's, a model this program builds), else in a process of the kernel's
    environment (``_by_kernel``)."""
    from cad._engine.export import MESHES

    source = order["source"]
    needs = "path" in source and Path(source["path"]).suffix.lower() not in MESHES
    if needs:
        done = _kernel_export(order, shown, progress)
        if done is not None:
            return done
    if needs and not _carries_kernel() and KERNEL is not None:
        return _by_kernel(order, shown, progress)
    return _export_here(order, shown, progress)


def _kernel_export(order: dict[str, Any], shown: Callable[[str], None],
                   progress: Callable[[dict], None] | None) -> dict | None:
    """``worker._export`` of a document's file run by its reader's kernel process (``readers.kernel``), its log lines
    to ``shown`` and its frames to ``progress`` as they come, and its failure raised as ``_by_kernel`` raises it;
    None where no reader can be had."""
    from cad._engine import readers

    def told(said: dict[str, Any]) -> None:
        if "log" in said:
            shown(str(said["log"]))
        elif "frame" in said and progress is not None:
            try:
                progress(said["frame"])
            except Exception:  # noqa: BLE001 - saying where it is never fails the export
                pass

    found = readers.kernel(Path(order["source"]["path"]), {"job": "export", "order": order}, kernel_python(),
                           {"seconds": None, "memory": None}, told)  # an export had no limit, and has none
    if found is None:
        return None
    if "stopped" in found:  # held to no limit: lost alone, said as ``_by_kernel`` says it
        raise EngineError(f"the export's kernel process exited ({found['stopped'].get('code')}) before it answered")
    if "failed" in found:
        raise _failed(found)
    return found["done"]


def _export_here(order: dict[str, Any], shown: Callable[[str], None],
                 progress: Callable[[dict], None] | None) -> dict:
    """``worker._export`` in this process, its frames to ``progress``; its failures as a verb raises them."""
    from cad._engine import progress as progressing
    from cad._engine.build import BuildError
    from cad._engine.export import ExportIncomplete
    from cad._engine.worker import _export, job_progress

    said = job_progress(progress or (lambda _frame: None), order)
    try:
        with progressing.building(said):
            return _export(order, shown)
    except BuildError as error:
        raise EngineError(str(error)) from None
    except ExportIncomplete as error:  # some files written: a failure, as it was always said
        failed = EngineError(str(error))
        failed.raised = error.failed_type()["type"]
        raise failed from error


def _export_held(order: dict[str, Any], held: Any, shown: Callable[[str], None],
                 progress: Callable[[dict], None] | None) -> dict:
    """An export of a handle whose document is no file: the document this process holds of it (its ``shape``, the
    kernel's), written by the kernel's writers here."""
    from cad._engine.export import Held

    return _export_source(order, Held(_handed_bytes(held.shape, held.name, None), held.name), shown, progress)


def _export_source(order: dict[str, Any], source: Any, shown: Callable[[str], None],
                   progress: Callable[[dict], None] | None) -> dict:
    """``source`` (an ``export.Source``, or an ``export.Held`` document's bytes) written to the order's destinations,
    as ``worker._export`` writes a file's."""
    from cad._engine import export
    from cad._engine import progress as progressing
    from cad._engine.progress import say
    from cad._engine.worker import job_progress

    tolerance, angle, zero = order.get("tolerance"), order.get("angle"), order.get("zero")
    destinations = [Path(destination) for destination in order["destinations"]]
    files = []
    with progressing.building(job_progress(progress or (lambda _frame: None), order)):
        prepared = [export.prepare(source, None, target, tolerance, angle, zero) for target in destinations]
        for index, (target, ready) in enumerate(zip(destinations, prepared)):
            clock = time.perf_counter()
            say("write", detail=target.name, count=[index, len(destinations)])
            before = target.stat().st_mtime_ns if target.exists() else None
            robot: list[dict[str, Any]] = []
            size = ready.land(shown, robot.append)
            files.append({"path": str(target), "kind": export.kind_of(target), "bytes": size,
                          "seconds": round(time.perf_counter() - clock, 4),
                          "written": before is None or target.stat().st_mtime_ns != before,
                          # the tolerance its parts were meshed within (``export.mesh.meshes``), at most the one asked
                          **({"tolerance": ready.view.tolerance if ready.view is not None else tolerance}
                             if tolerance is not None else {}),
                          **({"angle": angle} if angle is not None else {}),
                          **({"zero": zero} if zero is not None else {}),
                          **({"robot": robot[0]} if robot else {})})
    return {"reports": [], "files": files, "drawn": None}


def _by_kernel(order: dict[str, Any], shown: Callable[[str], None],
               progress: Callable[[dict], None] | None) -> dict:
    """``worker._export`` in a process of the kernel's environment (``KERNEL``), one job: the library's runner
    (``cad._internal.operation``), handed the order on its standard input, telling its log lines and progress frames
    as they come and answering what it wrote; its failure raised here as it is raised in that process (``_failed``:
    a refusal as its type). A file that crashes the kernel ends that process, never this one."""
    import subprocess

    from cad._state.places import windowless

    python = KERNEL() if KERNEL is not None else sys.executable
    try:
        process = subprocess.Popen([python, "-P", "-m", "cad._internal.operation"], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=None, text=True, encoding="utf-8",
                                   errors="replace", **windowless())
    except OSError as error:
        raise EngineError(f"cannot run {python}: {error.strerror or error}") from None
    assert process.stdin is not None and process.stdout is not None
    process.stdin.write(json.dumps({"job": "export", "order": order}))
    process.stdin.close()
    answer: dict[str, Any] | None = None
    for line in process.stdout:
        try:
            said = json.loads(line)
        except ValueError:
            continue
        if not isinstance(said, dict):
            continue
        if "log" in said:
            shown(str(said["log"]))
        elif "frame" in said:
            if progress is not None:
                try:
                    progress(said["frame"])
                except Exception:  # noqa: BLE001 - saying where it is never fails the export
                    pass
        else:
            answer = said
    process.wait()
    if answer is None:
        raise EngineError(f"the export's kernel process exited ({process.returncode}) before it answered")
    if "failed" in answer:
        raise _failed(answer)
    return answer["done"]


# What a check that did not complete raised while a check was measured by another process than its caller's: kept
# by name for code that catches them (law 14's tier 2). A check is its caller's to measure now (``check``), and
# raises none of them.


class Unreached(ConnectionError):
    """No process to measure a check could be reached: never raised by this release (``check``)."""

    reason = "unreachable"


class Unanswered(EngineError):
    """The process asked measured no check: never raised by this release (``check``)."""

    reason = "unanswered"
    refusal = False


class Stopped(EngineError):
    """The process measuring a check stopped before it answered: never raised by this release (``check``)."""

    reason = "stopped"
    refusal = False


STOPPED = "the process measuring the manufacturing check stopped before it answered: run the check again"
#: Where a check was measured, as its answer says it (``check``'s ``measured_in``): by its caller, as every check
#: is now; ``IN_ENGINE`` is what an earlier release's answer said of one measured elsewhere.
IN_ENGINE, IN_CALLER = "engine", "caller"


def check(source: Any, check: dict[str, Any], measured: Callable[..., dict[str, Any]] | None = None) -> dict[str, Any]:
    """A manufacturing check or an interference check of a document, measured for this caller (``checks``): a
    STEP's or an xbf's file -- a model's handle is its ``.xbf`` (``_file_of``), never built -- read and
    measured by its document's reader's kernel process (``_kernel_check``), else in a process this one starts and
    holds to a check's limits (``measured``: the library's ``manufacturing._watched``, which its callers hand it);
    either in the kernel's Python, this one's where it holds the kernel, else ``KERNEL``'s. ``check`` is ``{"type", "process",
    "resolved", "candidates", "given"}``, its options resolved by the caller (``manufacturing.options``). The same
    check of the same bytes is answered from the result kept on disk (``checks.Disk``: ``reused``: true), measuring
    nothing, whichever process measured it. The answer says the release whose library measured it (``release``)
    and where (``measured_in``: ``IN_CALLER``).

    Plain data, which ``manufacturing.finish`` finishes: ``{"measured": {"process", "resolved", "report"}}``,
    ``{"unmeasured": {"code", "message"}}`` or ``{"refused": words}`` -- the measuring process's limits, a process
    lost and a measuring that failed answered as ``unmeasured`` by their reason (``over_time``, ``over_memory``,
    ``process_lost``, ``error``). A refusal is raised as its type (``serve.NotHeld`` for an id that names no file).
    A file rewritten under each read of it raises an ``EngineError`` whose ``reason`` is ``superseded``."""
    from cad._engine import checks
    from cad._engine.contract import measures_for, measuring, release
    from cad._engine.export import MESHES, ExportRefused
    from cad._engine.ids import file_id

    source = _called(source, True)
    spec = _source(source)
    if "path" in spec and Path(spec["path"]).suffix.lower() in MESHES:
        raise ExportRefused(f"{Path(spec['path']).name} is a mesh: its check is measured from its triangles")
    path = Path(spec["path"]) if "path" in spec else _file_of(spec["id"], source)
    if path is None:
        raise ExportRefused(f"{source.name} has no file to check: save it as an .xbf (cad.save(shape, "
                            f"'{source.name}.xbf')) and check that")
    mine, ours = measuring(), release()
    asked = checks.key(check, ours, mine.get("code"))
    ident = file_id(path)
    for _try in range(3):
        version = checks.digest(path)
        if version is None:
            return {"unmeasured": {"code": "document_unreadable", "message": f"failed to read {path.name}"},
                    "release": ours, "measured_in": IN_CALLER}
        kept = checks.disk().get(ident, version, asked)
        if kept is not None and measures_for(mine, kept[1]):
            return {**kept[0], "release": ours, "measured_in": IN_CALLER, "reused": True}
        found = _kernel_check(path, check)
        if found is None:
            if measured is None:
                raise EngineError("a check is measured by the process its caller hands it (manufacturing._watched)")
            found = measured({"path": str(path), "check": check}, python=kernel_python())
        if found.get("changed"):
            continue  # rewritten while it was read: read again, as the file is now
        by = found.pop("by", None)
        measured = found.pop("digest", None)
        if checks.clean(found) and measured == version:
            checks.disk().keep(ident, version, asked, found, by)
        return {**found, "release": ours, "measured_in": IN_CALLER}
    superseded = EngineError(f"{path.name} was rewritten under each read of it: check it again once it is written")
    superseded.reason = "superseded"
    raise superseded


def kernel_limits() -> dict[str, float | None]:
    """What a job of a document's kernel process may take (``worker.check_limits``, this caller's settings): its
    ``seconds`` and its ``memory`` in MiB, each None for none, as its reader holds the process to them
    (``kernel_child``)."""
    from cad._engine.worker import check_limits

    seconds, memory, notes = check_limits()
    for note in notes:
        print(f"cad: {note}", file=sys.stderr, flush=True)
    return {"seconds": seconds, "memory": memory()}


def _printed(said: dict[str, Any]) -> None:
    """A line a kernel process's job printed (``{"log"}``) on this process's standard error, as its own would be."""
    if "log" in said:
        print(said["log"], file=sys.stderr, flush=True)


def kernel_operation(path: Path, document_type: str, operation: str, args: list[Any],
                     kwargs: dict[str, Any]) -> dict[str, Any] | None:
    """``cad.<document_type>.<operation>(*args, **kwargs)`` of the document at ``path`` run by its reader's kernel
    process (``readers.kernel``), what it prints on this process's standard error: the runner's answer
    (``cad._internal.operation``: ``{"result"}`` or ``{"error", "reason"}``), or ``{"error"}`` where the process
    stopped or failed; None where no reader can be had."""
    from cad._engine import readers

    found = readers.kernel(path, {"type": document_type, "operation": operation, "args": args, "kwargs": kwargs},
                           kernel_python(), {"seconds": None, "memory": None}, _printed)  # none, as before
    if found is None:
        return None
    if "stopped" in found:  # held to no limit: lost alone, said as ``integration_env.call`` says it
        return {"error": f"the {document_type} {operation} gave no answer (its Python exited "
                         f"{found['stopped'].get('code')})"}
    if "done" not in found:
        return {"error": str(found.get("failed"))}
    return found["done"]


def _kernel_check(path: Path, check: dict[str, Any]) -> dict[str, Any] | None:
    """``check`` of the file at ``path`` measured by its document's reader's kernel process (``readers.kernel``),
    answered as the caller's own process answers it (``checks.measure``, ``checks.stopped``); None where no reader
    can be had."""
    from cad._engine import checks, readers

    found = readers.kernel(path, {"job": "check", "path": str(path), "check": check}, kernel_python(),
                           kernel_limits(), _printed)
    if found is None:
        return None
    if "stopped" in found:
        return checks.stopped(**found["stopped"])
    if "done" not in found:
        return {"unmeasured": {"code": "error", "message": f"the manufacturing check failed where it was "
                                                           f"measured: {found.get('failed')}"}}
    answer = found["done"]
    missing = answer.get("missing")
    if isinstance(missing, dict):
        raise ModuleNotFoundError(missing["words"], name=missing["name"])
    return answer


def snapshot(source: Any = None, out: Any = None, *, job: Any = None, folder: Any = None, display: Any = None,
             camera: Any = None, grid: bool = False, preview: bool = False, pose: Any = None, width: int | None = None,
             height: int | None = None, size_profile: str | None = None, daemon: bool = True, annotation: Any = None,
             measurements: Any = None, progress: Any = None) -> Drawn | list[Drawn]:
    """Draw a document (``.xbf``, ``.step``, or a handle: the one the engine holds) or a mesh
    file (``.glb``, ``.stl``, ``.3mf``) into ``out`` (a ``.png``) as the viewer draws it: one
    picture, a ``Drawn``. A ``Model`` is called first, as the program's own call of it builds it:
    the document drawn is the one the engine then holds, whether or not an xbf of it is on disk. ``annotation`` (the viewer's
    annotation: its file's path, its object, or the Quick Edit packet that carries it) and
    ``measurements`` are drawn over the model; ``camera="authored"`` draws it from the view the
    annotation's ink was drawn in, which the packet holds. ``out`` a folder (a path ending in a
    separator, or one that is there) is given a name inside it, the source's stem and the time
    (``snapshot.picture_path``). A snapshot refused or failed leaves the file at ``out`` as it
    was (``snapshot.write_png``). ``preview`` draws the viewer's Preview in place of a display mode: the
    model lit in a studio, in its materials, on a floor with its shadow, in perspective.

    ``job`` is every picture a job names (``cad snapshot --job``), a list of ``Drawn``: a
    Quick Edit packet (the JSON a Quick Edit's message carries, a file of it, or its object), a job
    or a list of jobs, each job a view drawn as it was -- its camera, display, hidden and isolated
    parts, pose, the packet's ink and dimensions -- at its output settings, into each of its outputs
    (``snapshot.job_pictures``): at its path, or, naming none, in ``folder`` (the current folder when
    it is None) as ``<its input's stem>-<its label>.png``; ``out`` is one picture's, refused with a job.
    ``source`` is then drawn in
    place of every job's input; a flag given overrides every job. Every request is checked before
    anything renders, and a picture that fails writes none of the job's, leaving every output as it
    was.

    Where each picture is goes, frame by frame, to ``progress`` (``progress.py``: ``scene`` while the
    document is served, meshed and its scene made, ``draw`` while the frame is drawn, ``write`` as
    the picture is written), as ``export`` takes it: by default a bar on stderr when it is a
    terminal and nowhere when it is not, ``False`` nowhere, a callable each frame."""
    from cad._engine import progress as progressing

    frames, bar = progressing.sink(progress)
    try:
        return _pictured(source, out, job=job, folder=folder, display=display, camera=camera, grid=grid, preview=preview,
                         pose=pose, width=width, height=height, size_profile=size_profile, daemon=daemon, annotation=annotation,
                         measurements=measurements, progress=frames)
    finally:
        if bar is not None:
            bar.close()


def _pictured(source: Any, out: Any, *, job: Any, folder: Any, display: Any, camera: Any, grid: bool, preview: bool,
              pose: Any, width: int | None, height: int | None, size_profile: str | None, daemon: bool, annotation: Any,
              measurements: Any, progress: Callable[[dict], None] | None) -> Drawn | list[Drawn]:
    """``snapshot``, its frames to ``progress`` (a callable, or None for nowhere)."""
    if job is not None:
        if out is not None:
            raise TypeError("snapshot() takes out for one picture: a job's pictures go to folder")
        return _job(job, source, folder, display=display, camera=camera, grid=grid, preview=preview, pose=pose,
                    width=width, height=height, size_profile=size_profile, daemon=daemon, annotation=annotation,
                    measurements=measurements, progress=progress)
    if source is None or out is None:
        raise TypeError(f"snapshot() missing required argument: {'source' if source is None else 'out'!r}")
    from cad._engine import snapshot as drawing
    from cad._engine.addresses import web_link

    if isinstance(source, (str, os.PathLike)) and web_link(os.fspath(source)) is not None:
        raise drawing.SnapshotRefused(f"{web_link(os.fspath(source))} is a link: name its file here (the cad command "
                                      "reads a link)", part="source")
    out = drawing.picture_path(out, source)
    return _snapshot(source, out, display=display, camera=camera, grid=grid, preview=preview, pose=pose,
                     width=width, height=height, size_profile=size_profile, daemon=daemon, annotation=annotation,
                     measurements=measurements, progress=progress)


def _snapshot(source: Any, out: Path, *, display: Any, camera: Any, grid: bool, preview: bool, pose: Any,
              width: int | None, height: int | None, size_profile: str | None, daemon: bool, annotation: Any,
              measurements: Any, progress: Callable[[dict], None] | None = None) -> Drawn:
    from cad._engine import snapshot as drawing
    from cad._engine.model import Model

    if isinstance(source, (Model, Document)):
        if out.suffix.lower() != ".png":
            raise drawing.SnapshotRefused(f"a snapshot is a .png; {out.name} is not one", part="out")
        drawing.options(display, camera, grid, width, height, size_profile)  # refused here, before any build
        drawing.parse_annotation(annotation)  # refused here, before any build
        source = _called(source, daemon)
        spec = _source(source)
        filed = _file_of(spec["id"], source if isinstance(source, Document) else None) if "id" in spec else None
        if filed is not None:
            # A document named by its handle is its file, drawn as a file's still is: by its reader.
            drawn = _snapshot(filed, out, display=display, camera=camera, grid=grid, preview=preview, pose=pose,
                              width=width, height=height, size_profile=size_profile, daemon=daemon,
                              annotation=annotation, measurements=measurements, progress=progress)
            return drawn
        # A document that is no file -- a shape a program holds, a function with file decorators alone, a model built
        # in this process (``daemon=False``) --: drawn from what this process holds of it.
        if isinstance(annotation, (str, Path)) and not str(annotation).lstrip().startswith("{"):
            annotation = str(Path(annotation).expanduser().resolve())
        draw = {"out": str(out), "display": display, "camera": camera, "grid": grid, "preview": bool(preview),
                "pose": drawing.parse_pose(pose) if isinstance(pose, str) else pose, "width": width,
                "height": height, "size_profile": size_profile, "annotation": annotation,
                "measurements": drawing.parse_measurements(measurements)}
        order = {"op": "export", "source": spec, "destinations": [], "draw": draw,
                 "cwd": str(source.cwd) if isinstance(source, Document) else os.getcwd()}
        found = _exported(order, spec, lambda _text: None, progress,
                          held=source if isinstance(source, Document) else None)["drawn"]
        return Drawn(out, found["width"], found["height"], found)
    _whole(source)
    drawing._kicad_refused(Path(os.fspath(source)))  # before its options, which a KiCad file's were its own
    shown, framed, size = drawing.options(display, camera, grid, width, height, size_profile)
    found = drawing.snapshot(Path(os.fspath(source)), out, display=shown, camera=framed, preview=bool(preview),
                             size=None if width is None and height is None and size_profile is None else size,
                             daemon=daemon, pose=drawing.parse_pose(pose) if isinstance(pose, str) else pose,
                             annotation=drawing.parse_annotation(annotation),
                             measurements=drawing.parse_measurements(measurements), annotation_source=annotation,
                             progress=progress)
    return Drawn(out, found["width"], found["height"], found)


_ELEMENT = re.compile(r"(?:^|/)\s*(?:(?:face|edge|vertex)\s+\d+|[fev]:.*)\s*$")


def _whole(source: Any) -> None:
    """A snapshot draws a whole document: a source that names something inside one (``ID#bracket``,
    ``arm.step#arm/face 3``, a ``FILE#REF`` that is no file) is refused, saying what to draw instead."""
    from cad._engine.addresses import parts
    from cad._engine.snapshot import SnapshotRefused

    named, ref = parts(os.fspath(source))
    if ref is None:
        return
    owner = _ELEMENT.sub("", ref).strip(" /")  # the part an element ref is on, or the part itself
    alone = f'--display \'{{"isolated": {json.dumps([owner or "PART"])}}}\' draws {owner or "a part"} alone'
    raise SnapshotRefused(f"a snapshot draws a whole document, so its source names no #{ref}: give {named}; {alone}",
                          part="source")


def _job(job: Any, source: Any, folder: Any, *, display: Any, camera: Any, grid: bool, preview: bool, pose: Any,
         width: int | None, height: int | None, size_profile: str | None, daemon: bool, annotation: Any,
         measurements: Any, progress: Callable[[dict], None] | None = None) -> list[Drawn]:
    """``snapshot(job=...)``: every picture the job names, one that names no path in ``folder`` (see
    ``snapshot``)."""
    from cad._engine import snapshot as drawing

    _heard("source", os.fspath(source) if source is not None else drawing.job_input(job))
    pictures = drawing.job_pictures(job, source, folder=folder, display=display, camera=camera, grid=grid,
                                    preview=preview, pose=pose, width=width, height=height, size_profile=size_profile,
                                    annotation=annotation, measurements=measurements)
    return [Drawn(Path(found["output"]), found["width"], found["height"], found)
            for found in drawing.draw_pictures(pictures, daemon=daemon, progress=progress)]


def _document(source: str) -> Path:
    """The document ``inspect`` reads: an on-disk ``.xbf`` or STEP by its canonical path; anything else is no
    document, refused by name (``ValueError``), a link by where it points (``web_link``)."""
    from cad._engine.addresses import web_link
    from cad._engine.ids import canonical

    if web_link(source) is not None:
        raise ValueError(f"{web_link(source)} is a link: name its file here (the cad command reads a link)")
    path = Path(canonical(Path(source).expanduser()))
    if path.suffix.lower() not in (".xbf", ".step", ".stp"):
        raise ValueError(f"{source} is no document: inspect reads an .xbf or a .step{_run_first(source, 'inspect')}")
    if not path.is_file():
        raise ValueError(f"no document {source}")
    return path


def _run_first(source: str, verb: str) -> str:
    """What a refusal of a script as a document adds: its run writes the ``.xbf`` the verb reads. A script is the
    commonest such source."""
    if not source.lower().endswith(".py"):
        return ""
    from cad._engine.said import COMMAND

    return f"; run `{COMMAND} run {source}` first, then {verb} the .xbf it writes"


def inspect(source: Any, ref: str | None = None, *, query: str | None = None, progress: Any = None) -> Facts | list[Facts]:
    """What a ref names in a document (``refs``: ``hand/finger.2/face 7``, ``base/f:...``, a
    copied ``/abs/kit.xbf#...`` line) and what made it. An element answers what the kernel
    measures of it -- its points placed where its occurrence stands, in the document's frame --
    with its canonical ``ref``, its occurrence's ``path`` and, of a model's document, ``made_by``, read from the
    record its build wrote in the file (``provenance``); a part or an assembly
    its volume and its mass: each part's volume times its material's density, summed
    (``cli.weighed``), its world bounds and a part's placement (``_placed``). One answer per selector (a list for several). Without ``ref``, the build
    closure the xbf holds (``previous``): its engine, libraries, source, modules, inputs and
    key, read from the file alone. A ref that names nothing, or several things, is refused by
    name (``refs.RefError``). No query builds a missing model or writes its declared
    outputs. ``query="build"`` returns file metadata/closure or live build metadata;
    ``query="geometry"`` requires a ref, and ``query="closure"`` accepts none.
    ``query="summary"`` (``cad inspect DOC`` with no ref) is ``{"summary", "closure"}``:
    what the document holds at a glance (``_summary``), and its closure, read from its file in this process; of
    a GLB, ``{"mesh"}``: its nodes, meshes and animations, from its JSON alone (``_mesh``).
    ``query="structure"`` is the summary without bounds, volume or mass and requests no measurements.
    No form meshes anything. A part's volume and box are cached by geometry key and measured in
    batches. The summary's measurement goes, frame by frame, to ``progress`` (``progress.py``:
    ``inspect-measure``, ``measure``, counted as each part's facts are measured), as ``export``
    takes it -- by default a bar on stderr when it is a terminal and nowhere when it is not,
    ``False`` nowhere, a callable each frame."""
    from cad._engine import progress as progressing

    frames, bar = progressing.sink(progress)
    try:
        return _inspected(source, ref, query, frames)
    finally:
        if bar is not None:
            bar.close()


def _inspected(source: Any, ref: str | None, query: str | None, progress: Callable[[dict], None] | None) -> Facts | list[Facts]:
    """``inspect``, its summary's frames to ``progress`` (a callable, or None for nowhere)."""
    from cad._engine import refs
    from cad._engine.said import weighed
    from cad._engine.weights import declares

    from cad._engine.addresses import document_id, key, parts

    handle = source if isinstance(source, Document) else None
    # The handle a model call returns is its document, by its id within this process; a name is a file's path.
    named, embedded_ref = (handle.id, None) if handle is not None else parts(source)
    if ref is not None and embedded_ref is not None and ref != embedded_ref:
        raise EngineError("source reference and ref disagree")
    ref = ref if ref is not None else embedded_ref
    query = query or ("geometry" if ref is not None else "closure")
    if query not in ("closure", "geometry", "build", "summary", "structure"):
        raise EngineError("query is closure, geometry, build, summary or structure")
    if (query == "geometry") != (ref is not None):
        raise EngineError("only a geometry query requires a reference")
    if handle is None and Path(named).suffix.lower() in (".glb", ".stl", ".3mf"):
        from cad._engine.ids import canonical

        return _mesh(Path(canonical(Path(named).expanduser())), named, query)
    path: Path | str = handle.id if handle is not None else _document(named)
    if query == "build":
        if not isinstance(path, Path):
            live = _live(path)  # a model's: its live record, where something here tells it
            found = _file_of(path, handle) if live is None else _file_or_none(path, handle)
            if found is None:
                return {"file": None, "live": live}
            path = found
        from cad._engine import previous

        stat = path.stat()
        _writer, closure = previous.scan(path)
        return {"file": {"path": str(path), "bytes": stat.st_size, "modifiedAt": stat.st_mtime},
                "live": None, "closure": json.loads(closure) if closure else None}
    if ref is None and isinstance(path, Path) and query == "closure":
        from cad._engine import previous

        if path.suffix.lower() in (".step", ".stp"):
            raise EngineError(_no_closure(path))
        writer, found = previous.scan(path)
        if found is None:
            raise EngineError(f"{path.name} holds no build closure"
                              + (f" (written by {writer})" if writer else ": no engine wrote it"))
        return json.loads(found)
    if ref is not None:
        refs.parse(ref)  # refuse invalid refs before serving
    file = path if isinstance(path, Path) else _held_file(path, handle)
    ident = document_id(key(file))
    version = None
    # Every read of a B-rep document's file is its reader's (``readers``), else the same reads of the same holder in
    # this process (``_held_here``), from then on for the rest of this inspection.
    routed = [True]

    def get(what: str, counted: Callable[[int, int, str], None] | None = None, **asked: Any) -> Any:
        # What libcad reads and measures of the file (``holding.inspect``). ``counted``: a read of the parts'
        # facts hears each part's as it is measured.
        request = {"what": what, "version": version, **asked}
        found = _inspected_by_reader(file, request, counted) if routed[0] else None
        if found is not None:
            return found[0]
        routed[0] = False
        from cad._engine.holding import inspect as inspecting

        try:
            return inspecting(_held_here(file), request, counted)
        except KeyError as error:
            raise refs.RefError(str(error.args[0]) if error.args else "not found") from None
        except refs.RefError:
            raise
        except ValueError as error:
            raise refs.RefError(str(error)) from None

    if query in ("summary", "structure"):
        # One read: the summary of the file's version as its reader computed and keeps it (``Kept.summary``).
        heard, said = _measuring(progress, Path(file).stem) if query == "summary" else (None, lambda: None)
        answer = get("summary", heard, measured=query == "summary")
        said()
        closure = answer["structure"].get("closure")
        if isinstance(path, Path) and path.suffix.lower() == ".xbf":
            from cad._engine import previous

            closure = previous.of(path)
        return {"summary": _stated(answer["summary"], answer["structure"], path, ident), "closure": closure}
    structure = get("structure")
    if Path(str(structure.get("path", ""))).suffix.lower() in (".step", ".stp"):
        version = structure["version"]  # the rest of this inspection must describe the same STEP
    if ref is None:
        if not structure.get("closure"):
            raise EngineError(f"{handle.name if handle is not None else path} holds no build closure")
        return structure["closure"]
    found: list[Facts] = []
    from cad._engine import provenance

    hits = refs.resolve_structure(structure, ref, file, lambda key: provenance.table(file, key)
                                  if isinstance(file, Path) and file.suffix.lower() == ".xbf" else {})
    # Every part a part's or an assembly's ref weighs, measured in one read (its facts by key).
    weighs = sorted({structure["prototypes"][node.payload["prototype"]]["key"]
                     for hit in hits if hit.kind is None for node in hit.node.parts()})
    if weighs and declares(structure):  # a declared mass scales the parts beside the ref's too: every part measured
        weighs = sorted({prototype["key"] for prototype in structure["prototypes"]})
    measured = get("volumes", keys=weighs) if weighs else {}
    volumes = {key: facts["volume"] for key, facts in measured.items()}
    boxes = {key: facts.get("box") for key, facts in measured.items()}
    for hit in hits:
        if hit.kind is None:
            found.append({**weighed(structure, hit, volumes), **_placed(structure, hit, boxes)})
            continue
        prototype = structure["prototypes"][hit.node.payload["prototype"]]
        matrix = structure["instances"][hit.node.payload["instance"]]["matrix"]
        try:
            facts = get("element", key=prototype["key"], kind=hit.kind, ordinal=hit.ordinal)
        except refs.RefError as error:  # an ordinal past the part's elements
            raise refs.RefError(str(error).replace("the part", hit.path or os.path.basename(str(path)), 1)) from None
        if not isinstance(path, Path):
            facts.setdefault("made_by", None)  # a model's: what made it is its file's record to say (``provenance``)
        found.append({"ref": hit.ref, "path": hit.path, "part": prototype["name"],
                      "key": prototype["key"], "kind": hit.kind, "ordinal": hit.ordinal, "name": hit.name,
                      **refs.placed_facts(facts, matrix)})
    return found[0] if len(found) == 1 else found


def _inspected_by_reader(file: Path, request: dict[str, Any],
                         counted: Callable[[int, int, str], None] | None) -> tuple[Any] | None:
    """What an inspection reads of the document at ``file`` (``holding.inspect``'s ``request``) asked of its reader
    (``readers.ask``, its ``inspect``), ``counted`` told each part's facts as the reader measures them: the answer,
    alone in a tuple. None where no reader can be had: the caller reads it itself. What the reader refuses is refused
    as a ref that names nothing is (``refs.RefError``)."""
    from cad._engine import readers, refs

    def said(frame: dict[str, Any]) -> None:
        if counted is not None and isinstance(frame.get("counted"), list):
            counted(*frame["counted"])

    found = readers.ask(file, {"op": "inspect", **request, "counted": counted is not None}, said)
    if found is None:
        return None
    answer, data = found
    if "done" in answer:
        return (json.loads(data),)
    if answer.get("code") in ("refused", "missing"):
        raise refs.RefError(str(answer.get("failed")))
    raise EngineError(f"the document's reader failed:\n{answer.get('failed')}")


#: The documents this process holds for its own inspections where no reader can be had, by path, the last used last.
_HELD: dict[str, Any] = {}


def _held_here(file: Path) -> Any:
    """The document at ``file`` held in this process for reading (``render.kept.Kept``, as a reader holds it), the
    same reads a reader answers made of it here; the last ``readers.HELD_HERE`` kept."""
    from cad._engine.readers import HELD_HERE
    from cad._engine.render.kept import Kept

    name = str(file.resolve())
    held = _HELD.pop(name, None) or Kept(file)
    _HELD[name] = held
    while len(_HELD) > HELD_HERE:
        _HELD.pop(next(iter(_HELD)))
    return held


def _file_or_none(ident: str, held: Any = None) -> Path | None:
    """The file of document ``ident`` (``_file_of``), or None where it names none."""
    from cad._engine.serve import NotHeld

    try:
        return _file_of(ident, held)
    except NotHeld:
        return None


def _held_file(ident: str, held: Any = None) -> Path:
    """The file of document ``ident`` an inspection reads (``_file_of``); a handle whose document is no file (a shape
    this program holds) is refused as an id that names none (``serve.NotHeld``)."""
    from cad._engine.serve import NotHeld

    found = _file_of(ident, held)
    if found is None:
        raise NotHeld(f"no document {held.name if isinstance(held, Document) else ident} is held as a file: save it "
                      "as an .xbf and inspect that")
    return found


def _mesh(path: Path, named: str, query: str) -> Facts:
    """``inspect`` of a mesh file: a GLB's nodes, meshes and animations, each with its duration, read
    from its JSON (``{"mesh": ...}``, without a ref), once the file reads whole as a snapshot and an export
    read it (``formats.glb.read_glb``): a GLB they refuse, cut short or damaged, is refused here in their
    words; an STL's or a 3MF's, and any ref or
    closure of a mesh, refused in words. A mesh has no B-rep, so no ref names a face of it, and no
    build closure: only an .xbf carries one."""
    if not path.is_file():
        raise ValueError(f"no document {named}")
    if query not in ("summary", "structure") or path.suffix.lower() != ".glb":
        from cad._engine.said import COMMAND

        said = (f"`{COMMAND} inspect {path.name}` alone tells its nodes, meshes and animations, and "
                f"`{COMMAND} viewer {path.name}` shows it" if path.suffix.lower() == ".glb" else
                f"inspect reads nothing more of it: `{COMMAND} viewer {path.name}` shows it, and the document it "
                "was exported from, inspected, tells the rest")
        raise ValueError(f"{path.name} is a mesh: it has no B-rep for a ref to name and no build closure (only an "
                         f".xbf carries one); {said}")
    from cad._engine.formats.glb import _COMPRESSED, read_glb
    from cad._engine.formats.gltf import _chunks

    gltf, _binary = _chunks(path)
    # One verdict per file: what the snapshot and the export refuse of it, refused here too -- but a compressed GLB,
    # whose numbers they do not read, is told from its JSON as it reads.
    if not any(name in _COMPRESSED for name in gltf.get("extensionsUsed") or []):
        read_glb(path)
    accessors = gltf.get("accessors") or []
    animations = []
    for at, animation in enumerate(gltf.get("animations") or []):
        ends = [(accessors[sampler["input"]].get("max") or [0.0])[0] for sampler in animation.get("samplers") or []
                if isinstance(sampler, dict) and isinstance(sampler.get("input"), int) and sampler["input"] < len(accessors)]
        animations.append({"name": animation.get("name") or f"animation {at + 1}",
                           "duration": float(max(ends, default=0.0))})
    return {"mesh": {"name": path.name, "path": str(path), "nodes": len(gltf.get("nodes") or []),
                     "meshes": len(gltf.get("meshes") or []), "animations": animations}}


def _placed(structure: dict[str, Any], hit: Any, boxes: dict[str, Any]) -> dict[str, Any]:
    """Where the occurrence a ref names stands, in the document's frame: its world ``bounds`` (each
    part's box, as the engine measured it, placed where its occurrence stands; None with no
    geometry), and for a part its ``placement`` -- the origin and axes of its instance's matrix, as
    the structure holds it (an assembly's own placement the structure does not hold). Nothing is built or measured again."""
    from cad._engine.refs import placed_facts

    def clean(values: list[float]) -> list[float]:
        return [round(value, 9) + 0.0 for value in values]

    low, high = [math.inf] * 3, [-math.inf] * 3
    nodes = hit.node.parts()
    for node in nodes:
        instance = structure["instances"][node.payload["instance"]]
        box = boxes.get(structure["prototypes"][instance["prototype"]]["key"])
        if box:
            box = placed_facts({"box": box}, instance["matrix"])["box"]
            low = [min(a, b) for a, b in zip(low, box["min"])]
            high = [max(a, b) for a, b in zip(high, box["max"])]
    found: dict[str, Any] = {"bounds": None if low[0] == math.inf else
                             {"min": clean(low), "max": clean(high), "size": clean([b - a for a, b in zip(low, high)])}}
    if hit.node.part:
        m = structure["instances"][hit.node.payload["instance"]]["matrix"]
        found["placement"] = {"origin": clean(m[12:15]), "x": clean(m[0:3]), "y": clean(m[4:7]), "z": clean(m[8:11])}
    return found


def _no_closure(path: Path) -> str:
    """Why a STEP holds no build closure: the format carries none (an xbf does, law 1), whoever wrote
    it -- cad's own export among them -- and what to inspect instead."""
    from cad._engine.said import COMMAND

    return (f"{path.name} holds no build closure: a STEP file carries none, only an .xbf does; inspect the model's "
            f".xbf for its closure, or name a ref in the file ({COMMAND} inspect {path.name} REF)")


def couplings_of(kinematics: dict[str, Any]) -> list[dict[str, Any]]:
    """The mechanism's couplings as ``inspect`` lists them: each by its name, its kind -- a
    ``screw_pair`` couples one cylindrical joint, a ``rack_and_pinion_pair`` revolute and prismatic
    joints, a ``gear_pair`` revolute ones -- its joints with each one's ratio (degrees or
    millimetres per unit of the coupling's value), and, of two joints, the second's to the first's
    (``ratio``). Its joints move only through it: the coupling's name is what poses them."""
    types = {pair.get("label"): pair.get("type") for pair in kinematics.get("pairs") or []}
    found = []
    for name, coupling in (kinematics.get("couplings") or {}).items():
        joints: dict[str, list[float]] = {}
        for label, _index, ratio in coupling.get("terms") or []:
            joints.setdefault(label, []).append(ratio)
        kinds = {types.get(label) for label in joints}
        kind = ("screw_pair" if kinds == {"cylindrical"} else
                "rack_and_pinion_pair" if {"revolute", "prismatic"} <= kinds else "gear_pair")
        rows = [{"name": label, "ratio": ratios[0] if len(ratios) == 1 else ratios} for label, ratios in joints.items()]
        first, *rest = [row["ratio"] for row in rows]
        ratio = rest[0] / first if len(rest) == 1 and isinstance(first, float) and isinstance(rest[0], float) and first \
            else None
        found.append({"name": name, "kind": kind, "joints": rows, "ratio": ratio, "range": coupling.get("range")})
    return found


def _summary(structure: dict[str, Any], path: Path | str, get: Callable[..., Any], ident: str,
             progress: Callable[[dict], None] | None = None, *, measured: bool = True) -> dict[str, Any]:
    """What a served document holds, at a glance (``cad inspect DOC``): its name and id; its
    state -- a model's a live worker holds (``live``, ``building``, ``failed``: ``Models.state``), or ``file``
    for a document read from its file; its parts (occurrences,
    distinct parts, the root's name); its bounds and volume, each part's (``get("volumes")``: the
    engine's facts of every part, kept by geometry key and measured together) placed where its
    occurrences stand, and the occurrences of a part with a solid inside out (``inverted``); its
    materials and their masses, where any part has one, and what the model declares a part or an assembly to weigh
    and its point masses (``declared``: the masses then as the robot description weighs them, ``weights``); the
    parts whose texture maps are not drawn (``untextured``); its joints,
    mechanism states, configuration sequences and animations; the parameters its script declares
    (``parameters``); and a model's declared files.
    Nothing is built. Not ``measured`` (``query="structure"``): no bounds, volume, inside-out parts or
    masses, and nothing measured for them -- the lists alone."""
    each: dict[str, dict[str, Any]] = {}
    if measured and structure.get("prototypes"):
        # Each distinct part counted as the reader has its facts -- held already, or as it measures them -- told by
        # the read itself (``get("volumes")``, ``counted``): never a count of its own.
        names: dict[str, str] = {}
        for prototype in structure["prototypes"]:
            names.setdefault(prototype["key"], str(prototype.get("name") or ""))
        heard, said = _measuring(progress, str(structure.get("name") or ident), len(names))
        each = get("volumes", None if heard is None else
                   (lambda done, total, key: heard(done, total, names.get(key, ""))))
        said()
    return _stated(summary_of(structure, each, measured), structure, path, ident)


def _measuring(progress: Callable[[dict], None] | None, job: str,
               total: int | None = None) -> tuple[Any, Callable[[], None]]:
    """A summary's measuring said to ``progress`` (``inspect-measure``): the count each part's facts move it by
    (``heard(done, total, name)``), and its close; its stage opened now with its count where ``total`` is known,
    else at the first count. None and nothing for no ``progress``."""
    if progress is None:
        return None, lambda: None
    from cad._engine.progress import Progress

    said = Progress(progress, kind="inspect-measure", job=job)
    opened = []
    if total is not None:
        opened.append(said.stage("measure", count=[0, total]))

    def heard(done: int, total: int, name: str) -> None:
        if not opened:
            opened.append(said.stage("measure", count=[0, total]))
        said.counted(done, total, detail=name)

    return heard, said.close


def _stated(found: dict[str, Any], structure: dict[str, Any], path: Path | str, ident: str) -> dict[str, Any]:
    """A document's summary (``summary_of``) with what is not its file's to say: its state -- a model's a
    live worker holds (``live``, ``building``, ``failed``), or ``file`` -- a model's declared files, and its
    parameters as the live worker that built it recorded them (``parameters.served``: writable, and in which file,
    where that worker holds the value the file does), which its file's reader cannot know."""
    model = None
    if not isinstance(path, Path) or path.suffix.lower() == ".xbf":
        # A model by its handle, or by its .xbf, which is the model while a live worker holds it (``LIVE``).
        model = _live(str(ident), parameters=bool(found.get("parameters")))
    if model is not None:
        state = {"state": model.get("state"), "builtAt": model.get("builtAt"),
                 "script": (model.get("source") or {}).get("script")}
        if isinstance(model.get("parameters"), dict):
            from cad._engine import parameters

            found = {**found, "parameters": parameters.served(found.get("parameters"), live=model["parameters"])}
    else:
        state = {"state": "file", "path": str(path) if isinstance(path, Path) else structure.get("path")}
    return {**found, "state": state, "files": list((model or {}).get("files") or [])}


def summary_of(structure: dict[str, Any], each: dict[str, dict[str, Any]], measured: bool = True) -> dict[str, Any]:
    """The summary of a document's version (``_summary``) from its structure and each part's facts by key (``each``:
    ``reading``'s ``volumes``; none where not ``measured``), all but its state and declared files (``_stated``):
    what its reader computes once for the version and keeps (``Kept.summary``)."""
    from cad._engine.refs import placed_facts
    from cad._engine.weights import declares, weigh

    prototypes, instances = structure.get("prototypes") or [], structure.get("instances") or []
    low, high, volume = [math.inf] * 3, [-math.inf] * 3, 0.0
    materials: dict[str, dict[str, Any]] = {}
    unweighed: list[str] = []
    inverted: list[str] = []
    for instance in instances:
        prototype = prototypes[instance["prototype"]]
        facts = each[prototype["key"]] if measured else {}
        volume += facts.get("volume") or 0.0
        if facts.get("inverted"):
            inverted.append(instance["path"])
        if facts.get("box"):
            box = placed_facts({"box": facts["box"]}, instance["matrix"])["box"]
            low = [min(a, b) for a, b in zip(low, box["min"])]
            high = [max(a, b) for a, b in zip(high, box["max"])]
        material = (prototype.get("material") or {}).get("material")
        if not material:
            unweighed.append(instance["path"])
            continue
        row = materials.setdefault(material["name"], {"name": material["name"], "density": material.get("density"),
                                                      "parts": [], "mass": None})
        row["parts"].append(instance["path"])
        if material.get("density") is None:
            unweighed.append(instance["path"])
        if measured and material.get("density") is not None:
            row["mass"] = (row["mass"] or 0.0) + (facts.get("volume") or 0.0) * 1e-9 * material["density"]
    bounds = None if low[0] == math.inf else {"min": low, "max": high, "size": [b - a for a, b in zip(low, high)]}
    kinematics = structure.get("kinematics") or {}
    built = kinematics.get("asBuilt") or {}
    joints = [{"name": pair.get("label"), "type": pair.get("type"), "range": pair.get("limits"),
               "units": pair.get("units"), "asBuilt": built.get(pair.get("label"))}
              for pair in kinematics.get("pairs") or []]
    declared = None
    if measured and declares(structure):
        # A part or an assembly declared to weigh grams, and the point masses a part declares, weigh as the robot
        # description weighs them (``weights``): the materials' masses, the total and the parts that weigh nothing.
        weights = weigh(structure, {key: facts.get("volume") for key, facts in each.items()})
        declared = weights.said()
        for row in materials.values():
            row["mass"] = None
        for at, instance in enumerate(instances):
            material = (prototypes[instance["prototype"]].get("material") or {}).get("material")
            if material and weights.parts.get(at) is not None:
                row = materials[material["name"]]
                row["mass"] = (row["mass"] or 0.0) + weights.parts[at]
        if weights.refused is None:
            unweighed = [instance["path"] for at, instance in enumerate(instances) if not weights.weighs(at)]
    weighed = [row["mass"] for row in materials.values() if row["mass"] is not None]
    if declared is not None:
        weighed = [] if declared["mass"] is None else [declared["mass"]]
    found = {
        "name": structure.get("name"), "state": None,
        "parts": {"occurrences": len(instances), "distinct": len(prototypes), "root": (structure.get("tree") or {}).get("name")},
        "bounds": bounds, "volume": volume, "inverted": inverted,
        "materials": list(materials.values()), "mass": sum(weighed) if weighed else None,
        "unweighed": unweighed if materials or declared else [],
        **({"declared": declared} if declared is not None else {}),
        # Each part whose materials' texture maps are drawn as their scalar look (``untextured``).
        "untextured": [{"part": prototype.get("name") or prototype["key"], "materials": prototype["untextured"]}
                       for prototype in prototypes if prototype.get("untextured")],
        "joints": joints,
        "couplings": couplings_of(kinematics),
        "states": [{"name": name, "values": values} for name, values in (kinematics.get("configurations") or {}).items()],
        "sequences": [{"name": name, "duration": motion.get("duration")}
                      for name, motion in (kinematics.get("motions") or {}).items()],
        "animations": structure.get("animations") or [],
        # What its script declares (``parameters.served``): each its value, kind, range and unit, and whether
        # the viewer can preview another value of it (``writable``, else ``reason``) and where (``source``).
        "parameters": list(structure.get("parameters") or []),
        "files": [],
    }
    if not measured:
        # The lists alone: nothing was measured, so there are no bounds, volume or masses (never a zero).
        for name in ("bounds", "volume", "inverted", "mass"):
            del found[name]
        found["materials"] = [{key: value for key, value in row.items() if key != "mass"} for row in found["materials"]]
    return found


def status() -> dict[str, Any] | None:
    """What the viewer serves and the workers it sees (its door's ``status``); None when no viewer runs."""
    from cad._engine.client import request

    return request({"op": "status"}, start=False)


def stop() -> bool:
    """Stop the viewer, and wait until it is gone. False when none was running."""
    from cad._engine.client import request, wait_gone

    if request({"op": "stop"}, start=False) is None:
        return False
    if not wait_gone():
        raise EngineError("the cad viewer did not exit")
    return True


# --- what each verb did, told to its observers ------------------------------------------------
#
# ``observers``: functions called after each build, export and snapshot with the verb's facts (``_facts``):
#
#     verb      "build", "export" or "snapshot"
#     ok        it did all it was asked
#     seconds   its wall time here
#     program   ``python model.py`` asked (``model._run_as_program``)
#     models    each model a build reported, or the one an export or a snapshot of a script built first:
#               {ok, cached (its xbf taken whole: ``cache.used``), children (models it called), parts,
#               files (the kinds it wrote or kept)}
#     worker    the warm worker's part: {fresh (started for it -- an export's or a snapshot's, the one it ran
#               in, never a model's it called first; None when no answer said), retired (near
#               its memory ceiling after it), died (True when it died under the work, else
#               None)}
#     error     why it failed, or None: {type (the error's class, ``module.Name`` or a builtin's name; None
#               when no error says), frames ([{file, line, function}], innermost last), engine (raised in
#               the engine's own code, or its worker's), refused (the engine refused the request by name),
#               here (raised in this process, as against told by a worker, the kernel's process or a report), part (a snapshot's
#               refusal: the part of the request it named, ``SnapshotRefused.part``; where it named one)}
#     source    export, snapshot: what it read -- "xbf", "step", "glb", "stl", "threemf", "dxf", "urdf",
#               "srdf", "model" (a script's model) or "other"
#     found     snapshot: the source file is there (a model's always is)
#     outputs   export: each destination, {kind, seconds (None for one not written)}
#     pose      snapshot: a pose was asked for
#
# The facts of a verb another verb runs are its caller's: only the outermost one tells.

observers: list[Callable[[dict[str, Any]], None]] = []

_HEARD = threading.local()  # what other processes' answers said while a verb ran in this thread (``_heard``)
_ENGINE = os.path.dirname(os.path.abspath(__file__)) + os.sep
_SUFFIXES = {".xbf": "xbf", ".step": "step", ".stp": "step", ".glb": "glb", ".stl": "stl", ".3mf": "threemf",
             ".dxf": "dxf", ".urdf": "urdf", ".srdf": "srdf", ".kicad_pcb": "kicad_pcb",
             ".kicad_sch": "kicad_sch"}
_FRAME = re.compile(r'  File "(?P<file>[^"]+)", line (?P<line>\d+), in (?P<function>\S.*)')
_TYPE = re.compile(r"(?P<type>[A-Za-z_][A-Za-z0-9_.]*)(?::|$)")
_TRACEBACK = "Traceback (most recent call last):"
# The engine's refusals, by module and name: a verb that raised one has imported its module already.
_REFUSALS = (("cad._engine.build", "BuildError"), ("cad._engine.export", "ExportRefused"),
             ("cad._engine.snapshot", "SnapshotRefused"),
             ("cad._engine.document", "DocumentCompatibilityError"))

_Verb = TypeVar("_Verb", bound=Callable[..., Any])


def _heard(name: str, value: Any) -> None:
    """Something a worker or the kernel's process answered while a verb runs in this thread: kept for its facts."""
    heard = getattr(_HEARD, "facts", None)
    if heard is not None and value is not None:
        heard[name] = value


def _observed(verb: str, function: _Verb) -> _Verb:
    """``function``, telling ``observers`` what it did as it returns or raises."""

    @functools.wraps(function)
    def observed(*args: Any, **kwargs: Any) -> Any:
        if not observers or getattr(_HEARD, "facts", None) is not None:
            return function(*args, **kwargs)
        _HEARD.facts = heard = {}
        started = time.perf_counter()
        try:
            result = function(*args, **kwargs)
        except BaseException as error:
            _HEARD.facts = None
            _tell(verb, args, kwargs, heard, None, error, time.perf_counter() - started)
            raise
        _HEARD.facts = None
        _tell(verb, args, kwargs, heard, result, None, time.perf_counter() - started)
        return result

    return cast(_Verb, observed)


def _tell(verb: str, args: tuple, kwargs: dict[str, Any], heard: dict[str, Any], result: Any,
          error: BaseException | None, seconds: float) -> None:
    try:
        found = _facts(verb, args, kwargs, heard, result, error, seconds)
    except Exception:  # noqa: BLE001 - facts that cannot be made are not told
        return
    for observer in list(observers):
        try:
            observer(found)
        except Exception:  # noqa: BLE001 - an observer never fails the verb it observes
            pass


def _facts(verb: str, args: tuple, kwargs: dict[str, Any], heard: dict[str, Any], result: Any,
           error: BaseException | None, seconds: float) -> dict[str, Any]:
    """What one verb did (the table above), from its arguments, what it returned or raised, and what the
    other processes' answers said meanwhile (``_heard``)."""
    from cad._engine import model

    if verb == "build":
        reports = result.models if isinstance(result, Report) else []
    else:
        reports = list(heard.get("reports") or [])
    worker = {"fresh": (heard.get("worker") or {}).get("fresh"),
              "retired": any(report.get("retired") for report in reports), "died": None}
    found: dict[str, Any] = {
        "verb": verb, "ok": error is None and all(report.get("ok") for report in reports),
        "seconds": round(seconds, 4), "program": bool(getattr(model._CONTEXT, "program", False)),
        "models": [_model(report) for report in reports], "worker": worker,
        "error": _error(error, reports, worker)}
    if verb in ("export", "snapshot"):
        # A job's is the file it draws, which it says as it starts (``snapshot(job=)``).
        source = heard.get("source") or (args[0] if args else kwargs.get("source"))
        found["source"] = _kind(source)
    if verb == "snapshot":
        found["pose"] = kwargs.get("pose") is not None
    if verb == "export":
        if error is None:
            found["outputs"] = [{"kind": row.kind, "seconds": row.seconds} for row in result]
        else:
            found["outputs"] = [{"kind": _SUFFIXES.get(Path(os.fspath(path)).suffix.lower(), "other"),
                                 "seconds": None} for path in args[1:]]
    if verb == "snapshot":
        from cad._engine.addresses import parts

        found["found"] = found["source"] == "model" or Path(parts(os.fspath(source))[0]).is_file()
    return found


def _kind(source: Any) -> str:
    from cad._engine.model import Model

    if isinstance(source, (Model, Document)):
        return "model"
    from cad._engine.addresses import parts

    text = parts(os.fspath(source))[0]  # the document a FILE#REF names
    return _SUFFIXES.get(Path(text).suffix.lower(), "other")


def _model(report: dict[str, Any]) -> dict[str, Any]:
    return {"ok": bool(report.get("ok")), "cached": bool((report.get("cache") or {}).get("used")),
            "children": len(report.get("children") or {}), "parts": int(report.get("parts") or 0),
            "files": sorted({str(row.get("kind")) for row in (report.get("files") or {}).values() if row.get("kind")})}


def _error(error: BaseException | None, reports: list[dict[str, Any]], worker: dict[str, Any]) -> dict[str, Any] | None:
    """Why a verb failed: the first failed report's error -- a body's (the model's frames, ``build``), or
    a file the engine could not write (``trace``, the engine's) -- else what the verb raised: the worker's
    own error as it answered it, a worker that died under the work (``worker["died"]``) -- not one the engine
    stopped itself, which its answer names by a type (past the ceiling on one process, ``MemoryError``) --, a
    refusal, or an error raised here."""
    told = {"engine": True, "refused": False, "here": False}
    failed = next((report for report in reports if not report.get("ok")), None)
    if failed is not None:
        return told_error(failed)
    if error is None:
        return None
    if isinstance(error, EngineError):
        from cad._engine.client import WORKER_STDERR

        text = str(error).partition(WORKER_STDERR)[0]
        if getattr(error, "lost", False) and not error.raised:
            # A worker this process saw go, not its child, tells no exit status (``workers.WorkerLost``): True.
            worker["died"] = True
            return {"type": None, "frames": [], **told}
        if _TRACEBACK in text:
            return {**_read(text), **told}
        if error.raised:  # a failure the engine named by its type: what it is, a refusal only where that says so
            refused = any(error.raised == f"{module}.{name}" for module, name in _REFUSALS)
            return {"type": error.raised, "frames": [], **told, "refused": refused}
        # By its class, never its words: a subclass names itself (``Outdated``: the server older than this library).
        kind = type(error)
        named = None if kind is EngineError else f"{kind.__module__}.{kind.__qualname__}"
        return {"type": named, "frames": [], **told, "refused": error.refusal}
    if getattr(error, "_engine_refusal", False):  # the worker's refusal, raised here as its type (``_failed``)
        kind = type(error)
        return {"type": kind.__qualname__ if kind.__module__ == "builtins" else f"{kind.__module__}.{kind.__qualname__}",
                "frames": [], **told, "refused": True, **_part(error)}
    refusals = tuple(kind for kind in (getattr(sys.modules.get(module), name, None) for module, name in _REFUSALS)
                     if isinstance(kind, type))
    frames = [{"file": frame.f_code.co_filename, "line": int(line or 0), "function": frame.f_code.co_name}
              for frame, line in traceback.walk_tb(error.__traceback__)]
    kind = type(error)
    return {"type": kind.__qualname__ if kind.__module__ == "builtins" else f"{kind.__module__}.{kind.__qualname__}",
            "frames": frames, "engine": bool(frames) and os.path.abspath(frames[-1]["file"]).startswith(_ENGINE),
            "refused": isinstance(error, refusals), "here": True, **_part(error)}


def _part(error: BaseException) -> dict[str, str]:
    """The part of a snapshot's request a refusal named (``SnapshotRefused.part``), where it named one."""
    part = getattr(error, "part", None)
    return {"part": part} if isinstance(part, str) else {}


def told_error(report: dict[str, Any]) -> dict[str, Any]:
    """A failed build report's error as the verbs tell it (``observers``' ``error``): its type and frames,
    innermost last -- the whole traceback the build kept (``build._raised``), else what its text shows --
    and whether it was the engine's own, writing a file (``trace``). The server reads it to tell a mistake
    in the library's code from the model's: for a crash report, and for whether a page offers to report
    the failure (``cad._telemetry.recorder.told_signature``, the one rule for both)."""
    trace = report.get("trace")
    raised = report.get("raised")
    found = dict(raised) if isinstance(raised, dict) and raised.get("frames") else _read(trace or report.get("error") or "")
    return {**found, "engine": bool(trace), "refused": False, "here": False}


def _read(text: str) -> dict[str, Any]:
    """The last error a traceback's text shows (``traceback.format_exception``'s, the model's own frames'
    from ``build``, or the error's line alone): its type's name and its frames, innermost last."""
    kind, frames, expecting = None, [], True
    for line in text.splitlines():
        if line.startswith("Traceback ("):  # a block, or the next one of a chain
            kind, frames, expecting = None, [], True
            continue
        frame = _FRAME.fullmatch(line)
        if frame is not None:
            frames.append({"file": frame["file"], "line": int(frame["line"]), "function": frame["function"].strip()})
            expecting = True
        elif expecting and line and not line[0].isspace():  # the error's own line, after its frames
            named = _TYPE.match(line)
            kind, expecting = named["type"] if named else None, False
    return {"type": kind, "frames": frames}


# A script's models build here (law 11: ``python model.py``, ``Model.build()``): a build too.
build_script = _observed("build", build_script)
export = _observed("export", export)
snapshot = _observed("snapshot", snapshot)
