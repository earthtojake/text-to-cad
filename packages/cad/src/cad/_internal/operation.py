"""``python -m cad._internal.operation``: one operation of a document type, or of an integration on a file of
its tool's own, run for the server's command in an environment of the library that holds the integration the
operation needs.

The ``cad`` command runs in the server's environment, which holds no integration but the ones it was
installed with; an operation that needs another (a 3D type's ``dfm``: a mesh's the trimesh integration's,
a STEP's, an xbf's, a model's and a DXF's build123d's; a board's ``drc``, the kicad integration's) runs
here instead, in the environment the server made for that integration (``cad[<integration>]`` at its own
release). It reads one request on stdin -- ``{"type", "operation", "args", "kwargs"}``, plain JSON -- calls
the type's operation (``cad._internal.verbs.operation``, what ``cad.<type>.<operation>`` is an alias of, saying
nothing of being deprecated) or an integration's own (``type`` its name: ``cad.mujoco.check``) with
``(*args, **kwargs)``, and writes one line on stdout: ``{"result": ...}``, the result
dataclass as data (a ``Path`` as text), or ``{"error": ...}``, the exception's words, with ``"reason"``
where the exception is the caller's mistake rather than the work's (``REASONS``: an argument refused by name
``invalid_argument``, a document the engine does not hold ``not_found``), so the server's command says it
as its own call would (exit 2), not as a failure. Anything else the operation says goes to stderr, untouched.

One more job is the library's own: ``{"job": "export", "order"}``, an export a process with no kernel asks of the
kernel's environment (``cad._engine.api._by_kernel``), run by the kernel's writers here (``worker._export``). Its
lines on stdout are JSON, each as it comes: ``{"log"}`` a line of the export's log, ``{"frame"}`` a progress
frame (``progress.py``), and last ``{"done"}``, what was written, or ``{"failed"}``, its words, with the type a
refusal was raised as (``worker.refusal``: ``kind``) and a failure's (``type``), as ``api._failed`` reads them.
"""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path
from typing import Any

__all__ = ["REASONS", "main"]

#: The exceptions that are the caller's mistake, by ``(module, class)``, and the reason the server's command
#: says each by (``cad_server._internal.cli_errors.REASONS``): told by name, nothing of the engine imported.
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


def _export(order: dict[str, Any]) -> int:
    """``{"job": "export"}`` (the module): the order run here, each line of its log, frame and answer on stdout."""
    import os
    import threading

    # The answer's own channel: what the kernel and a library print goes to stderr, never between its lines.
    sys.stdout.flush()
    answers = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    lock = threading.Lock()

    def said(line: dict[str, Any]) -> None:
        text = json.dumps(line, separators=(",", ":"), default=str)
        with lock:
            answers.write(text + "\n")
            answers.flush()

    from cad._engine import progress as progressing
    from cad._engine.build import BuildError
    from cad._engine.export import ExportIncomplete
    from cad._engine.worker import _export as export, job_progress, refusal

    try:
        with progressing.building(job_progress(lambda frame: said({"frame": frame}), order)):
            done = export(order, lambda text: said({"log": text}))
    except BuildError as error:
        said({"failed": str(error)})
    except ExportIncomplete as error:
        said({"failed": str(error), **error.failed_type()})
    except Exception as error:  # noqa: BLE001 - the caller raises it as its own call would
        said({"failed": str(error).strip() or type(error).__name__, **refusal(error),
              **({} if isinstance(error, ValueError) else {"type": f"{type(error).__module__}.{type(error).__qualname__}"})})
    else:
        said({"done": done})
    return 0


def main() -> int:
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
