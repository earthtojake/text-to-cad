"""The documents a process holds for reading, and the reads it answers of them: what a document's reader serves at
its door (``cad._engine.reading``), kept apart from the door so that whatever holds a document answers the same
reads by the same code.

**What is held** (``Holding``): each document as ``render.kept.Kept`` holds it (libcad alone: no kernel is loaded
here), by a name of the holder's choosing (``hold``); the last export's bytes of each (``_export``); and one kernel
process for the documents' kernel work (``kernel_child.Child``: in the kernel's environment, started on the first
such read and kept until its holder ends it).

**A read** (``Holding.answer``) is one of ``READS``, by the request's ``op``, answered as a frame and the bytes
after it: ``snapshot`` (``{"stills": [Still.as_json()...]}``) each still's report, and the PNGs' bytes after it, end
to end (``lengths``); ``inspect`` (``{"what", ...}``: ``inspect``) what an inspection reads -- the structure, the
parts' volumes and boxes, an element's facts, the summary ``cad inspect`` says (kept for the version) -- its JSON
after it; ``export`` (``{"destinations"}``) each file's bytes at the default mesh; ``pieces`` (``{"version",
"structure", "meshes", "elements"}``) what a page draws and asks of the document, kept where the holder keeps its
parts, for a service to answer (``cad._viewer.making``); ``kernel`` (``{"python",
"limits", "job"}``) a job of the document's kernel work, run by the kernel process. Its stages are ``progress``
frames, given to the request's ``send`` as they come. Reads run one at a time: the holder sees to that. What cannot
be read is ``failed`` with ``code`` ``refused`` (and the refusal's ``part``), a part or an element the document does
not hold ``missing``; what a read hits otherwise, ``code`` ``error`` (``failed``).

**Idle** (``Holding.idle``): what the stills allocated is given back (``Kept.idle``: the renderer's frame samples
and the process's light), with the last exports' bytes and the parts the facts opened.
"""

from __future__ import annotations

import json
import traceback
from pathlib import Path
from typing import Any, Callable

__all__ = ["READS", "RELEASE_SECONDS", "Holding", "failed", "inspect"]

# Idle this long, a holder gives back what its stills allocated (``Holding.idle``); the next still allocates it again.
RELEASE_SECONDS = 5.0


class Holding:
    """The documents a process holds for reading, by name, and the reads it answers of them (the module docstring).
    ``stop``: called where a read ends on an interrupt of the process (``KeyboardInterrupt``, ``SystemExit``), which
    is answered as a failure all the same: the holder goes once it has answered. Not for two threads at once."""

    def __init__(self, stop: Callable[[], None] = lambda: None) -> None:
        from cad._engine.kernel_child import Child

        self.kept: dict[str, Any] = {}  # each document held (``render.kept.Kept``), by its name
        self.child = Child()  # the kernel process, none until a kernel read needs it (``_kernel``)
        # The last export of each document, by its name: what was asked of which state, and its bytes (``_export``).
        self.exports: dict[str, dict[tuple[str, str, str], tuple[bytes, dict[str, Any]]]] = {}
        self.stop = stop

    def hold(self, name: str, kept: Any) -> Any:
        """``kept`` (a ``render.kept.Kept``) held as ``name`` from now on: ``kept``."""
        self.kept[name] = kept
        return kept

    def answer(self, name: str, request: dict[str, Any], payload: bytes,
               send: Callable[..., None]) -> tuple[dict[str, Any], bytes]:
        """``request`` (one of ``READS``, by its ``op``) read of the document held as ``name``: its answer and the
        bytes after it, each stage a ``progress`` frame to ``send`` first. A read that fails is its answer too
        (``failed``): every request is answered."""
        try:
            return READS[request.get("op")](self, name, request, payload, send)
        except BaseException as error:  # noqa: BLE001 - every request is answered
            if isinstance(error, (KeyboardInterrupt, SystemExit)):
                self.stop()
            return failed(error), b""

    def idle(self) -> None:
        """What the reads allocated given back (the module docstring); every document stays held, its read, its
        meshes and its scene with it."""
        from cad._engine.serve import _let_go_parts

        for kept in self.kept.values():
            kept.idle()
        self.exports = {}
        _let_go_parts()  # the parts its elements' facts opened: each opened again from its bytes


def _snapshot(holding: Holding, name: str, request: dict[str, Any], _payload: bytes,
              send: Callable[..., None]) -> tuple[dict[str, Any], bytes]:
    """``snapshot``: each still asked drawn of the document as it is now (``Kept.update``, then ``Kept.draw``)."""
    from cad._engine.snapshot import Still

    kept = holding.kept[name]
    stills = [Still.from_json(each) for each in request.get("stills") or []]
    send({"progress": {"stage": "scene", "detail": kept.path.name}})
    update = kept.update()
    drawn: list[tuple[bytes, dict[str, Any]]] = []
    for index, still in enumerate(stills):
        send({"progress": {"stage": "draw", **({"count": [index, len(stills)]} if len(stills) > 1 else {})}})
        drawn.extend(kept.draw([still]))
    stages = {key: update[key] for key in ("readMs", "keyMs", "meshMs", "sceneMs") if key in update}
    stages.update(meshed=update["meshed"], reused=update["reused"])
    reports = [{**report, "timings": {**stages, **report["timings"]}} for _data, report in drawn]
    return ({"done": {"update": update, "reports": reports, "lengths": [len(data) for data, _report in drawn]}},
            b"".join(data for data, _report in drawn))


def _inspect(holding: Holding, name: str, request: dict[str, Any], _payload: bytes,
             send: Callable[..., None]) -> tuple[dict[str, Any], bytes]:
    """``inspect`` (``{"what", "version", ...}``): what an inspection reads of the document now (``inspect``):
    its JSON after the answer. ``counted``: each part's facts, as they are measured, a progress frame
    (``{"counted": [done, total, key]}``)."""
    def counted(done: int, total: int, key: str) -> None:
        send({"progress": {"counted": [done, total, key]}})

    found = inspect(holding.kept[name], request, counted if request.get("counted") else None)
    return {"done": {}}, json.dumps(found, separators=(",", ":")).encode()


def inspect(kept: Any, request: dict[str, Any], counted: Callable[[int, int, str], None] | None = None) -> Any:
    """What an inspection reads of the document ``kept`` holds (``render.kept.Kept``), by ``request["what"]``:
    ``structure``, ``volumes`` (of ``keys``, else every part), ``summary`` (``measured``: ``Kept.summary``) or
    ``element`` (``key``, ``kind``, ``ordinal``); a
    holder's answer and the asking process's own alike."""
    what, version = request.get("what"), request.get("version")
    if what == "structure":
        return kept.inspected(version)
    if what == "volumes":
        return kept.measured(request.get("keys"), version, counted)
    if what == "summary":
        return kept.summary(version, bool(request.get("measured", True)), counted)
    if what == "element":
        return kept.fact(str(request["key"]), str(request["kind"]), int(request["ordinal"]), version)
    raise ValueError(f"no inspection reads {what!r}")


def _export(holding: Holding, name: str, request: dict[str, Any], _payload: bytes,
            send: Callable[..., None]) -> tuple[dict[str, Any], bytes]:
    """``export`` (``{"destinations"}``): the document written as each destination at the default mesh
    (``Kept.export``, from the document it read): each one's row (``kind``, ``seconds``, ``told``, ``length``), the bytes end to end after
    it. A mesh file (STL, 3MF, GLB) is written from the parts' meshes the holder holds (``Kept.mesh``: those it
    meshed for a still or an export before, else kept on disk, the new parts alone meshed now), each row with what
    that did (``mesh``: ``meshed``, ``reused``); a STEP meshes nothing. Its stages are progress frames. The last
    export's bytes are kept for the document's state they were made of, so the same export of a document unchanged
    writes nothing again; given back when idle."""
    def tell(stage: str, **where: Any) -> None:
        send({"progress": {"stage": stage, **where}})

    from cad._engine.export import kind_of

    kept = holding.kept[name]
    destinations = [Path(target) for target in request.get("destinations") or []]
    state = kept.state()
    asked = [(state, kind_of(target), target.name) for target in destinations]
    last = holding.exports.get(name) or {}
    if all(each in last for each in asked):
        found = [(last[each][0], {**last[each][1], "seconds": 0.0}) for each in asked]
    else:
        tell("read", detail=kept.path.name)
        found, done = kept.export(destinations, tell)
        if done is not None:
            mesh = {"meshed": done["meshed"], "reused": done["reused"]}
            found = [(data, {**row, "mesh": mesh} if row["kind"] != "step" else row) for data, row in found]
        holding.exports[name] = dict(zip(asked, found))
    rows = [{**row, "length": len(data)} for data, row in found]
    return {"done": {"rows": rows}}, b"".join(data for data, _row in found)


def _pieces(holding: Holding, name: str, request: dict[str, Any], _payload: bytes,
            send: Callable[..., None]) -> tuple[dict[str, Any], bytes]:
    """``pieces`` (``{"version", "structure", "meshes", "elements"}``): what a page draws and asks of the document,
    made and kept where the holder keeps its parts (``Kept.parts``), by the names a page asks for them by
    (``cad._viewer.derived``): its structure (``giving.structure_name``), as libcad answers it of the document it read,
    each part's mesh (``Kept.mesh``: those held already kept as they are, the new ones meshed on threads, each kept as
    its thread has it), and the whole element table of each part ``elements`` names, or, where it is ``true``, of
    every part (``giving.kept_elements``, by what the part's mesh is kept by: libcad's ``elements``, every face's,
    edge's and vertex's facts, what a pick asks).
    Of the file's ``version`` alone: where the file is another now, nothing is made and the answer says so
    (``{"done": {"stale": true, "version"}}``). Its first progress frame says the version's parts (``keys``) and what
    the mesh of each a file's claims made of several geometries is kept by (``claimed``: ``serve._kept_by``); then one
    a piece made (``made``: ``structure``, or ``mesh`` or ``elements`` and its ``key``). The answer says ``keys`` and
    ``claimed`` again. A part ``elements`` names that the version does not hold is passed over."""
    from cad._engine.giving import kept_elements, structure_name
    from cad._engine.serve import _kept_by

    kept = holding.kept[name]
    parts = kept.parts
    if parts is None:
        raise RuntimeError("nothing keeps this holder's parts")
    kept.read()
    version = str(request.get("version") or "")
    if kept.version != version:
        return {"done": {"stale": True, "version": kept.version}}, b""
    for key in kept.shapes:
        if key not in kept.kept_by:
            kept.kept_by[key] = _kept_by(key, kept.shapes[key])
    by = {key: kept.kept_by[key] for key in kept.shapes}
    claimed = {key: kept_by for key, kept_by in by.items() if kept_by != key}
    send({"progress": {"keys": list(by), "claimed": claimed}})
    if request.get("structure"):
        named = structure_name(kept.path, version)
        if not parts.has(named) and kept.document is not None:
            parts.put(named, kept.document.structure(), {})
        send({"progress": {"made": "structure"}})
    if request.get("meshes"):
        kept.mesh(lambda key: send({"progress": {"made": "mesh", "key": key}}))
        for key, mesh in (kept.made or {}).items():
            if not parts.has(by[key]):  # held in memory, and not on disk (a cache pruned since)
                parts.put(by[key], *mesh)
    tables = request.get("elements")
    for key in list(by) if tables is True else [str(each) for each in tables or [] if str(each) in by]:
        named = kept_elements(by[key])
        if not parts.has(named):
            parts.put(named, kept.elements(key), {})
        send({"progress": {"made": "elements", "key": key}})
    return {"done": {"version": version, "keys": list(by), "claimed": claimed}}, b""


def _kernel(holding: Holding, _name: str, request: dict[str, Any], _payload: bytes,
            send: Callable[..., None]) -> tuple[dict[str, Any], bytes]:
    """``kernel`` (``{"python", "limits", "job"}``): the job run by the holder's kernel process (``kernel_child``),
    started first where there is none: each of its log lines and frames a progress frame (``{"kernel": line}``),
    and its last line the answer (``answer``: ``done`` or ``failed`` with ``loaded``, or ``stopped``), with the
    processes started for it (``started``) and the one that answered (``pid``, None where it was stopped)."""
    started = holding.child.started
    answer = holding.child.ask(str(request["python"]), dict(request["job"]), dict(request.get("limits") or {}),
                               lambda line: send({"progress": {"kernel": line}}))
    process = holding.child.process
    return {"done": {"answer": answer, "started": holding.child.started - started,
                     "pid": process.pid if process is not None else None}}, b""


# What is read of a document held, by a request's ``op``: each one at a time, the document looked at first.
READS: dict[str, Callable[..., tuple[dict[str, Any], bytes]]] = {"snapshot": _snapshot, "inspect": _inspect,
                                                                 "export": _export, "pieces": _pieces,
                                                                 "kernel": _kernel}


def failed(error: BaseException) -> dict[str, Any]:
    """A read's failure as its answer: a refusal of the document's (``snapshot.SnapshotRefused``, ``formats``'
    ``FormatError``, a file gone), in its words, ``code`` ``refused``; anything else with its traceback, ``error``."""
    from cad._engine.formats import FormatError
    from cad._engine.snapshot import SnapshotRefused

    if isinstance(error, SnapshotRefused):
        return {"failed": str(error), "code": "refused", "part": error.part}
    if isinstance(error, FormatError):
        return {"failed": str(error), "code": "refused", "part": "source"}
    if isinstance(error, KeyError):
        return {"failed": str(error.args[0]) if error.args else "not found", "code": "missing"}
    if isinstance(error, ValueError):
        return {"failed": str(error), "code": "refused", "part": "source"}
    if isinstance(error, FileNotFoundError):
        return {"failed": f"no document {error.filename}", "code": "refused", "part": "source"}
    return {"failed": "".join(traceback.format_exception(type(error), error, error.__traceback__)), "code": "error"}
