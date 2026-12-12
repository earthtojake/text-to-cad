"""A file whose opens are refused, as Windows refuses one for the moment another process renames over it."""

from __future__ import annotations

import builtins
import contextlib
import io
import os
from pathlib import Path
from typing import Iterator
from unittest import mock


@contextlib.contextmanager
def refused(path: Path | str, times: int | None) -> Iterator[list[int]]:
    """Each open of the file at ``path`` refused (``PermissionError``) for its first ``times`` opens (None: every one),
    however it is opened (``open``, ``Path.read_bytes``); the list yielded holds the count of opens tried."""
    real, tried, target = builtins.open, [0], os.path.abspath(path)

    def opening(file, *args, **kwargs):
        if isinstance(file, (str, os.PathLike)) and os.path.abspath(file) == target:
            tried[0] += 1
            if times is None or tried[0] <= times:
                raise PermissionError(13, "Permission denied", os.fspath(file))
        return real(file, *args, **kwargs)

    with mock.patch.object(builtins, "open", opening), mock.patch.object(io, "open", opening):
        yield tried
