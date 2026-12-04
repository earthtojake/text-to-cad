"""Read-only viewer exports of a specified document, never a source build.

Only the worker imports this module's helpers. The HTTP job declares one output in managed
temporary storage; nothing is inspected before it: a format the document cannot be written in
is refused by its writer.
"""
from __future__ import annotations

import shutil
from pathlib import Path


def check(source, expected: dict) -> None:
    """Refused unless ``source``'s file is still at the version a page showed (``expected["version"]``, its state:
    ``ids.stamp``). Checked after the file is read, against the state its export was asked at: a file written in
    between has another state (its change time moved), so the bytes read are the ones shown. A file of the format
    before that its read converted in place (``document.opened``) was read at the state it had before, which a page
    showed as well as the state its read wrote."""
    from cad._engine.export import ExportRefused
    from cad._engine.ids import stamp

    path = source.path
    try:
        found = stamp(path.stat()) if path else None
    except OSError:
        found = None
    loaded = getattr(source, "loaded", None)
    converted = getattr(loaded, "converted", None)
    if converted is not None and found == loaded.version[0] and converted[0] == expected.get("version"):
        return
    if found is None or found != expected.get("version"):
        raise ExportRefused("The source changed. Open Export again to use the displayed revision.")


def original(source, target: Path, expected: dict) -> int:
    from cad._engine.export import ExportRefused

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
