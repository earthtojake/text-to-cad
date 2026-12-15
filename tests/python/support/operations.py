"""What the ``cad`` command runs of a file, for a test that holds one: each operation's function, found from the
file's type by the library's one lookup (``cad._internal.verbs.operation``), as the command finds it.

The library has no public name for these (what is done to a file is the command's): a test of what an operation
measures or answers calls it here, and a test of the command's line -- its options, its refusals, its exit status
-- runs the command."""

from __future__ import annotations

import os
from typing import Any

from tests.python.support.paths import add_sources

add_sources()


def of(source: Any, name: str) -> Any:
    """The function that does operation ``name`` of the file ``source``, its type by its suffix."""
    from cad._internal.verbs import operation
    from cad.registry import type_of

    found = type_of(os.fspath(source))
    if found is None:
        raise ValueError(f"{source!r} is a file of no document type")
    return operation(found.id, name)


def dfm(source: Any, **options: Any) -> Any:
    """``cad dfm FILE``'s check of ``source``: a ``CheckResult``."""
    return of(source, "dfm")(source, **options)


def interference(source: Any, **options: Any) -> Any:
    """``cad inspect FILE --interference``'s check of ``source``: a ``CheckResult``."""
    return of(source, "interference")(source, **options)


def ranges(source: Any, **options: Any) -> Any:
    """``cad inspect FILE --ranges``'s joint stops of ``source``: a ``CheckResult``."""
    return of(source, "ranges")(source, **options)


def solve(source: Any, **options: Any) -> Any:
    """``cad fea FILE``'s stress study of ``source``: a ``FeaResult``."""
    return of(source, "solve")(source, **options)


def validate(source: Any, **options: Any) -> Any:
    """``cad inspect FILE``'s check of a robot description or a DXF: a ``CheckResult``."""
    return of(source, "validate")(source, **options)
