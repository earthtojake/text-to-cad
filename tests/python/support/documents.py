"""Documents a test crafts: one the kernel read, changed and saved again as the kernel saves it (``document.save``),
in memory."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any


def kernel_bytes(doc: Any) -> bytes:
    """``doc`` as ``document.save`` writes it: the kernel's own save, under the creation date cad fixes."""
    from cad._engine import document

    with tempfile.TemporaryDirectory(prefix="cad-kernel-saved-") as folder:
        path = Path(folder) / "saved.xbf"
        document.save(doc, path, compare=False)
        return path.read_bytes()
