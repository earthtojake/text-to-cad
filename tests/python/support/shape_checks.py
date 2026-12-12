"""A manufacturing check of a shape a test holds, with no file: the shape read as the document the engine would make
of it and measured and finished by what ``cad dfm FILE`` measures and finishes a STEP's or a model's with
(``cad.build123d._dfm_check``, ``cad._internal.manufacturing``), in this process.

The library has no function for a manufacturing check (it is the ``cad`` command's, of a file): this is for a test
of what a process measures of a shape, which need not write a file to ask; a test of the command's line runs the
command, and one of a file's check calls it (``tests.python.support.operations.dfm``)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tests.python.support.paths import add_sources

add_sources()


def checked(shape: Any, process: str | None, given: dict[str, Any], *, candidates: bool = False,
            name: str | None = None, strict: bool = False) -> Any:
    """The check of a build123d shape, as a ``CheckResult``: its options resolved as a STEP's are, its findings at
    refs of the document the engine would make of it. With no ``process``, the one its parts declare."""
    from cad._internal import manufacturing
    from cad._internal.dfm import Unmeasured, _common
    from cad.build123d import _dfm_brep, _dfm_check

    _common.require_bool("strict", strict)
    if process is None:
        # A shape keeps its parts' materials, as a model's document does (a STEP does not): read as a model's.
        manufacturing.options("xbf", None, given, candidates=candidates)
        snapshot = manufacturing.default_printer("xbf", None, given)
        document = _dfm_brep.parts_of(shape, name=name)
        label = Path(document.name or "shape")
        try:
            process, resolved, measured = _dfm_check._declared(document, "step", given, candidates, "shape",
                                                               printer_snapshot=snapshot)
        except Unmeasured as failure:
            return manufacturing.not_checked(label, failure.message, failure.code)
        return manufacturing.finish(label, {"process": process, **measured}, process, resolved, candidates, strict)
    resolved = manufacturing.options("step", process, given, candidates=candidates,
                                     printer_snapshot=manufacturing.default_printer("step", process, given))
    assert resolved is not None
    document = _dfm_brep.parts_of(shape, name=name)
    label = Path(document.name or "shape")
    try:
        report = {"process": process, **_dfm_check._measured(document, "shape", process, resolved, candidates)}
    except Unmeasured as failure:
        return manufacturing.not_checked(label, failure.message, failure.code)
    return manufacturing.finish(label, report, process, resolved, candidates, strict)


def dfm(shape: Any, *, process: str | None = None, candidates: bool = False, strict: bool = False,
        **options: Any) -> Any:
    """The check of ``shape`` for ``process`` (with none, the one its parts declare), its options by the names
    ``cad dfm``'s flags have (``tools=[3, 6]``, ``pull="z"``)."""
    return checked(shape, process, options, candidates=candidates, strict=strict)


def cnc(shape: Any, **options: Any) -> Any:
    """CNC machining's check of ``shape``."""
    return dfm(shape, process="cnc", **options)


def sheet_metal(shape: Any, **options: Any) -> Any:
    """Sheet metal's check of ``shape``."""
    return dfm(shape, process="sheet", **options)


def molding(shape: Any, **options: Any) -> Any:
    """Injection molding's check of ``shape``."""
    return dfm(shape, process="molding", **options)


def printing(shape: Any, **options: Any) -> Any:
    """3D printing's check of ``shape``."""
    return dfm(shape, process="printing", **options)
