"""``cad build --json SCRIPT [MODEL]`` for an installed ``cad`` that has no such command yet: the program a build
runs in its place (``build.program``), with the same answer, and deleted the day the package brings its own.

Run as a program, by its path (``python -P -m cad._internal.program build_program.py SCRIPT [MODEL]``): the script
is imported as a module, never run as a program (a module that calls nothing under ``__main__`` builds nothing that
way), its folder last on the module search path; the model named, or the one model the script declares, is built in
the script's worker; and each report is printed, one JSON object a line -- the engine's own report with the build's
``wall`` and ``fresh`` (whether its worker was started for it), and ``reason`` ``failed`` on one that failed. What
stops it before a build is one object, ``{"ok": false, "error", "reason"}``: no model or an unknown one
(``invalid_argument``), several and none named (``usage``, with their addresses in ``models``), exit 2; the
script's own error at its import, or the worker's (``failed``), exit 1, Python's own words for it on stderr.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import os
import sys
import traceback
import types
from pathlib import Path


def _answer(found: dict) -> None:
    print(json.dumps(found, separators=(",", ":")), flush=True)


def _refused(words: str, reason: str, models: list[str] | None = None) -> int:
    _answer({"ok": False, "error": words, "reason": reason, **({"models": models} if models else {})})
    return 2


def _names_another(name: str, path: Path) -> bool:
    """Whether ``name`` is another module's than the script at ``path``: the standard library's, a package's."""
    if name in sys.modules:
        return True
    try:
        spec = importlib.util.find_spec(name)
    except (ImportError, ValueError):
        return False
    return spec is not None and Path(spec.origin or "").resolve() != path


def _imported(path: Path):
    """The script as the module Python's import system makes of it (``cad._engine.model.module_of``), its folder
    and its package's root last on the module search path."""
    from cad._engine.model import module_of, seat

    name, package, root = module_of(path)
    seat(path, root)
    if package is not None:
        return importlib.import_module(name)
    if _names_another(name, path):
        name = f"_cad_build_.{name}"  # the script bears another module's name: that one stays what it is
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def _said(error: BaseException) -> None:
    """``error`` on stderr as Python says it, from the script's own first frame."""
    here = os.path.abspath(__file__)
    trace = error.__traceback__
    while trace is not None and (os.path.abspath(trace.tb_frame.f_code.co_filename) == here
                                 or trace.tb_frame.f_code.co_filename.startswith("<frozen importlib")):
        trace = trace.tb_next
    traceback.print_exception(type(error), error, trace, file=sys.stderr)


def main(argv: list[str]) -> int:
    if len(argv) not in (1, 2):
        raise SystemExit("usage: build_program.py SCRIPT [MODEL]")
    here = os.path.dirname(os.path.abspath(__file__))
    while here in sys.path:  # this program's own folder is none of the script's
        sys.path.remove(here)
    script, name = argv[0], (argv[1] if len(argv) == 2 else None)
    path = Path(os.path.abspath(script))
    shown = Path(os.path.relpath(path)).as_posix()
    sys.argv = [script]
    try:
        from cad._engine import api
        from cad._engine.model import models_in
        from cad._engine.said import log

        module = _imported(path)
    except Exception as error:  # noqa: BLE001 - the one answer a caller reads
        _said(error)
        _answer({"ok": False, "error": f"{type(error).__name__}: {error}", "reason": "failed"})
        return 1
    # Not the modules the script imported: asking what one is (``isinstance`` reads its ``__class__``) loads a
    # kernel module that is still only bound, in this process, which hands the build to the worker and needs none.
    models = models_in({name: value for name, value in vars(module).items()
                        if not issubclass(type(value), types.ModuleType)}, path)
    addresses = [f"{shown}::{model.name}" for model in models]
    if not models:
        return _refused(f"{shown} declares no model: a model is a function its decorators declare (@xbf, @step, ...)",
                        "invalid_argument")
    if name is None and len(models) > 1:
        return _refused(f"{shown} declares {len(models)} models: name one, cad build {shown}::MODEL", "usage",
                        addresses)
    chosen = next((model for model in models if name in (None, model.name)), None)
    if chosen is None:
        return _refused(f"{shown} has no model {name}: its models are {', '.join(addresses)}", "invalid_argument")
    try:
        built = chosen.build(log=log)
    except (ConnectionError, api.EngineError) as error:
        print(f"cad: {error}", file=sys.stderr)
        _answer({"ok": False, "error": f"{type(error).__name__}: {error}", "reason": "failed"})
        return 1
    for report in built.models:
        _answer({**report, "wall": round(built.wall, 4), "fresh": built.fresh,
                 **({} if report.get("ok") else {"reason": "failed"})})
        if not report.get("ok"):
            print(report.get("error", ""), file=sys.stderr)
    return 0 if built.ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
