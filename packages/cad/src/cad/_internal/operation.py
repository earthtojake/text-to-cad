"""``python -m cad._internal.operation``: one operation of a document type, or of an integration on a file of
its tool's own, run for the ``cad`` command in an environment of the library that holds the integration the
operation needs.

The ``cad`` command runs in its installation's environment, which holds no integration but the ones it was
installed with; an operation that needs another (a 3D type's ``dfm``: a mesh's the trimesh integration's,
a STEP's, an xbf's, a model's and a DXF's build123d's; a board's ``drc``, the kicad integration's) runs
here instead, in the environment cad made for that integration (``cad[<integration>]`` at its own
release). It reads one request on stdin -- ``{"type", "operation", "args", "kwargs"}``, plain JSON -- calls
the type's operation (``cad._internal.verbs.operation``, what ``cad.<type>.<operation>`` is an alias of, saying
nothing of being deprecated) or an integration's own (``type`` its name: ``cad.mujoco.check``) with
``(*args, **kwargs)``, and writes one line on stdout: ``{"result": ...}``, the result
dataclass as data (a ``Path`` as text), or ``{"error": ...}``, the exception's words, with ``"reason"``
where the exception is the caller's mistake rather than the work's (``REASONS``: an argument refused by name
``invalid_argument``, a document the engine does not hold ``not_found``), so the ``cad`` command says it
as its own call would (exit 2), not as a failure. Anything else the operation says goes to stderr, untouched.

One more job is the library's own: ``{"job": "export", "order"}``, an export a process with no kernel asks of the
kernel's environment (``cad._engine.api._by_kernel``), run by the kernel's writers here (``worker._export``). Its
lines on stdout are JSON, each as it comes: ``{"log"}`` a line of the export's log, ``{"frame"}`` a progress
frame (``progress.py``), and last ``{"done"}``, what was written, or ``{"failed"}``, its words, with the type a
refusal was raised as (``worker.refusal``: ``kind``) and a failure's (``type``), as ``api._failed`` reads them.

``python -m cad._internal.operation --serve`` is the same work kept warm: a document's kernel process, which its
reader starts on its first kernel request and keeps (``cad._engine.kernel_child``). Each line on its standard input is
one job, answered in turn in lines on its standard output: an operation (``{"type", "operation", "args",
"kwargs"}``) and an export (``{"job": "export", "order"}``) as above, and a check of a file (``{"job": "check",
"path", "check"}``, what ``cad._engine.checks.measure`` measures, answered as ``cad._internal.manufacturing``'s own
process answers it). Each job's last line is ``{"done"}`` or ``{"failed"}`` with ``loaded``, the documents it read
from their files (0 where the version it holds was the file as it is: ``cad._engine.document.load``); it holds one
document's version at a time. What a job prints to ``sys.stderr`` is said to its caller line by line (``{"log"}``,
``_told``), as the one-job runner's caller sees it on its own: an ``.xbf`` its read converted in place, one.
Its standard input is its leash: at its end -- its reader gone, however it went --
this process exits at once, a job it was running left unanswered.
"""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path
from typing import Any

__all__ = ["REASONS", "main"]

#: The exceptions that are the caller's mistake, by ``(module, class)``, and the reason the server's command
#: says each by (``cad._cli.errors.REASONS``): told by name, nothing of the engine imported.
REASONS: dict[tuple[str, str], str] = {
    ("cad._internal.refused", "ArgumentRefused"): "invalid_argument",
    ("cad._engine.serve", "NotHeld"): "not_found",
    ("cad._engine.snapshot", "NoSuchFile"): "not_found",
    ("cad._engine.document", "NoXbf"): "invalid_argument",
    ("cad._engine.document", "DocumentCompatibilityError"): "invalid_argument",
}


def _reason(error: BaseException) -> str | None:
    return next((REASONS[(kind.__module__, kind.__name__)] for kind in type(error).__mro__
                 if (kind.__module__, kind.__name__) in REASONS), None)


def _plain(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _answer(request: dict[str, Any]) -> dict[str, Any]:
    import importlib

    from cad.registry import DOCUMENT_TYPES, INTEGRATIONS

    document_type, operation = request.get("type"), request.get("operation")
    entry = DOCUMENT_TYPES.get(str(document_type)) or INTEGRATIONS.get(str(document_type))
    if entry is None or operation not in entry.operation_names:
        return {"error": f"no operation {operation!r} of a document type or an integration {document_type!r}"}
    if str(document_type) in DOCUMENT_TYPES:
        # The type's operation itself (``verbs.operation``), never its alias, ``cad.<type>.<operation>``: this module
        # runs as ``__main__``, no module of the library's by its name, so the alias would say it is deprecated.
        from cad._internal.verbs import operation as of_type

        function = of_type(str(document_type), str(operation))
    else:
        function = getattr(importlib.import_module(f"cad.{document_type}"), str(operation))
    try:
        result = function(*request.get("args") or [], **request.get("kwargs") or {})
    except Exception as error:  # noqa: BLE001 - the server's command reports it, as its own call would
        reason = _reason(error)
        return {"error": str(error).strip() or type(error).__name__, **({"reason": reason} if reason else {})}
    return {"result": _plain(dataclasses.asdict(result))}


def _answers() -> Any:
    """The answer's own channel, standard output taken aside: what the kernel and a library print goes to stderr from
    then on, never between its lines. Each line is written whole (``said``)."""
    import os
    import threading

    sys.stdout.flush()
    answers = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    lock = threading.Lock()

    def said(line: dict[str, Any]) -> None:
        text = json.dumps(line, separators=(",", ":"), default=str)
        with lock:
            answers.write(text + "\n")
            answers.flush()

    return said


def _export(order: dict[str, Any]) -> int:
    """``{"job": "export"}`` (the module): the order run here, each line of its log, frame and answer on stdout."""
    _exported(order, _answers())
    return 0


def _exported(order: dict[str, Any], said: Any, last: Any = dict) -> None:
    """The export ``order`` run here, each line of its log and frame said as it comes, and last its answer (what
    ``last()`` says with it)."""
    from cad._engine import progress as progressing
    from cad._engine.build import BuildError
    from cad._engine.export import ExportIncomplete
    from cad._engine.worker import _export as export, job_progress, refusal

    try:
        with progressing.building(job_progress(lambda frame: said({"frame": frame}), order)):
            done = export(order, lambda text: said({"log": text}))
    except BuildError as error:
        said({"failed": str(error), **last()})
    except ExportIncomplete as error:
        said({"failed": str(error), **error.failed_type(), **last()})
    except Exception as error:  # noqa: BLE001 - the caller raises it as its own call would
        said({"failed": str(error).strip() or type(error).__name__, **refusal(error),
              **({} if isinstance(error, ValueError) else {"type": f"{type(error).__module__}.{type(error).__qualname__}"}),
              **last()})
    else:
        said({"done": done, **last()})


def _plain_line(answer: dict[str, Any]) -> dict[str, Any]:
    """An operation's answer as JSON takes it: a figure that is no finite number is no JSON."""
    try:
        json.dumps(answer, allow_nan=False)
    except ValueError as error:
        return {"error": f"the result is not JSON: {error}"}
    return answer


def serve() -> int:
    """``--serve`` (the module): each job on standard input run in turn, its lines on standard output; at the input's
    end, gone (the module docstring)."""
    import os
    import queue
    import threading

    from cad._engine import document
    from cad._state.places import standard_input_aside

    said = _answers()
    caller = standard_input_aside()
    lines: "queue.Queue[bytes]" = queue.Queue()

    def heard() -> None:
        pending = b""
        while True:
            try:
                read = os.read(caller, 65536)  # a descriptor: no lock of a file object's is held as this process ends
            except OSError:
                read = b""
            if not read:
                os._exit(0)  # its reader is gone: so is this process, whatever it was running
            pending += read
            while b"\n" in pending:
                line, _, pending = pending.partition(b"\n")
                lines.put(line)

    threading.Thread(target=heard, name="cad-kernel-caller", daemon=True).start()
    while True:
        try:
            job = json.loads(lines.get())
        except ValueError as error:
            said({"failed": f"no job: {error}", "loaded": 0})
            continue
        path = job.get("path") or (job.get("order") or {}).get("source", {}).get("path") or next(
            iter(job.get("args") or []), None)
        held = {key: id(value) for key, value in document._LOADED.items()}
        try:
            if job.get("job") == "export":
                with _told(said):
                    _exported(job["order"], said, lambda: {"loaded": _loaded(held, path)})
            elif job.get("job") == "check":
                from cad._internal.manufacturing import _measured_line

                with _told(said):
                    line = _measured_line({"path": job["path"], "check": job["check"]})
                said({"done": json.loads(line), "loaded": _loaded(held, path)})
            else:
                with _told(said):
                    answer = _plain_line(_answer(job))
                said({"done": answer, "loaded": _loaded(held, path)})
        except Exception as error:  # noqa: BLE001 - a job that is no job is answered, and the next one taken
            said({"failed": f"{type(error).__name__}: {error}", "loaded": 0})
        # One document's version at a time: what it read of any other file is let go.
        keep = Path(path).resolve() if path else None
        for other in [key for key in document._LOADED if key != keep]:
            del document._LOADED[other]


class _told:
    """What a job prints to ``sys.stderr`` said to its caller line by line (``{"log"}``) while it runs, as the one-job
    runner's caller sees it on its own standard error."""

    def __init__(self, said: Any) -> None:
        self.said, self.pending, self.before = said, "", sys.stderr

    def write(self, text: str) -> int:
        self.pending += text
        while "\n" in self.pending:
            line, _, self.pending = self.pending.partition("\n")
            self.said({"log": line})
        return len(text)

    def flush(self) -> None:
        pass

    def __enter__(self) -> "_told":
        sys.stderr = self  # type: ignore[assignment]
        return self

    def __exit__(self, *_exc: Any) -> None:
        sys.stderr = self.before
        if self.pending:
            self.said({"log": self.pending})
            self.pending = ""


def _loaded(held: dict[Any, int], path: Any) -> int:
    """Whether the job just run read ``path``'s document from its file (1), or found the version it held (0)."""
    from cad._engine import document

    if not path:
        return 0
    found = document._LOADED.get(Path(path).resolve())
    return int(found is not None and held.get(Path(path).resolve()) != id(found))


def main() -> int:
    if sys.argv[1:] == ["--serve"]:
        return serve()
    try:
        request = json.loads(sys.stdin.read() or "{}")
    except ValueError as error:
        request = {"error": f"no request: {error}"}
    if isinstance(request, dict) and request.get("job") == "export" and isinstance(request.get("order"), dict):
        return _export(request["order"])
    answer = {"error": request["error"]} if "error" in request else _answer(request)
    try:
        line = json.dumps(answer, separators=(",", ":"), allow_nan=False)
    except ValueError as error:  # a figure that is no finite number is no JSON
        line = json.dumps({"error": f"the result is not JSON: {error}"})
    sys.stdout.write(line + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
