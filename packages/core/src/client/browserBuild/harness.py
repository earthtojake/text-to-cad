"""harness.py: the in-browser build's Python side (experimental, behind the page's ``?browser-build`` flag).

Runs in Pyodide in a Worker (``worker.js``), on the CAD kernel's binding built for WebAssembly, build123d and cad's
own library: a model's preview at other parameter values is ``cad.engine.build.preview``, the function the engine's
worker answers a page's ``POST /api/documents/<id>/preview`` with -- the script loaded with ``param`` returning the
values asked (``parameters.recording``'s ``values``), the one model built in a run of the memo, its document's
``.xbf`` bytes answered and nothing written. One process for the page's life, so a value tried before, and every
stage the values do not reach, is a memo hit, as in the engine's warm worker.
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

# The binding here is one extension module, not a package (the native wheel's ``OCP`` is a folder). cad's lazy
# import of the kernel (``cad/_internal/lazy_kernel.py``) would leave ``from OCP.BRep import ...`` with a parent that
# is no package yet; imported first, it is an ordinary loaded module.
import OCP  # noqa: F401

WORK = Path("/work")


def warm() -> str:
    """Import what a preview imports (build123d, the kernel's modules, cad's build), once: seconds by stage."""
    said = {}
    started = time.perf_counter()
    import build123d

    build123d.Box  # the lazy module's first attribute loads it
    said["build123d"] = round(time.perf_counter() - started, 3)
    clock = time.perf_counter()
    from cad.engine import build as _build, document as _document, parameters as _parameters  # noqa: F401
    from cad.engine.kernel import memo

    memo.install()
    said["cad"] = round(time.perf_counter() - clock, 3)
    return json.dumps(said)


def place(files_json: str) -> str:
    """The model's source, as the share carries it (``{path: text}``, paths from the share's root), under ``WORK``:
    what was there before is let go, so the source is the share's alone."""
    if WORK.exists():
        shutil.rmtree(WORK)
    files = json.loads(files_json)
    for name, text in files.items():
        target = WORK / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return json.dumps({"files": len(files)})


def preview(request_json: str):
    """``{script, model, values, digest}`` -> the report (``build.preview``'s, with ``seconds``) and the preview's
    ``.xbf`` bytes; a refusal (``parameters.ParameterRefused``) or a build error as ``{ok: false, code, error, hint}``."""
    from cad.engine.build import BuildError, preview as cad_preview
    from cad.engine.parameters import ParameterRefused

    request = json.loads(request_json)
    script = WORK / request["script"]
    started = time.perf_counter()
    try:
        report, data = cad_preview(script, request["model"], request["values"], cwd=script.parent,
                                   digest=request.get("digest"))
    except ParameterRefused as error:
        return json.dumps({"ok": False, "code": error.code, "hint": error.hint, "error": str(error)}), b""
    except BuildError as error:
        return json.dumps({"ok": False, "code": "build_failed", "error": str(error)}), b""
    report["seconds"] = round(time.perf_counter() - started, 4)
    if not report.get("ok"):
        report.setdefault("code", "build_failed")
    return json.dumps(report, default=str), data
