"""Read-only viewer exports of a specified document, never a source build.

Only the worker imports this module's helpers. The HTTP job declares one output in managed
temporary storage; nothing is inspected before it: a format the document cannot be written in
is refused by its writer.
"""
from __future__ import annotations

import shutil
from pathlib import Path


def check(source, expected: dict) -> None:
    """Refused unless ``source`` is the file at the version a page showed (``expected["version"]``: its state,
    ``mtime_ns-size``), as read and as it is now."""
    from cad.engine.export import ExportRefused

    path = source.path
    stat = path.stat() if path else None
    if not (stat is not None and f"{stat.st_mtime_ns}-{stat.st_size}" == expected.get("version")
            and source.structure.get("version") == expected.get("version")):
        raise ExportRefused("The source changed. Open Export again to use the displayed revision.")


def original(source, target: Path, expected: dict) -> int:
    from cad.engine.export import ExportRefused

    if "version" not in expected or source.path is None or source.path.suffix.lower() != ".xbf":
        raise ExportRefused("Only an existing XBF has original XBF bytes to download.")
    check(source, expected)
    try:
        shutil.copyfile(source.path, target)
        check(source, expected)
        return target.stat().st_size
    except BaseException:
        target.unlink(missing_ok=True)
        raise
