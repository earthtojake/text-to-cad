"""The folder of the page's WebAssembly modules, laid out one way wherever it is: each module (``*.wasm``), its
manifest (``manifest.json``: ``{"modules": [{"wasm", "sha256", "bytes"}, ...]}``, by name) and the texts that go with
them (OCCT's licence texts and the notice that the modules use OCCT, ``licenses/``'s files).

``scripts/release/wheel_contents.py build`` lays out cad's wheel's ``modules/`` with it (loaded by its file or run as
a script, ``python _modules.py FOLDER LICENSES``: it imports nothing of the package). In a checkout, ``cad._libcad.modules()`` lays out ``dist/`` with it, where
``scripts/core.sh`` builds the module: the manifest is made from the modules as they are, and a file is written only
where it is not already those bytes (atomically, so a reader never sees half of one).
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
from pathlib import Path

MANIFEST = "manifest.json"


def built(folder: Path) -> bool:
    """Whether ``folder`` holds a module."""
    return any(folder.glob("*.wasm"))


def manifest(folder: Path) -> bytes:
    """The manifest of the modules ``folder`` holds."""
    listed = []
    for module in sorted(folder.glob("*.wasm")):
        data = module.read_bytes()
        listed.append({"wasm": module.name, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
    return (json.dumps({"modules": listed}, indent=2) + "\n").encode("utf-8")


def lay_out(folder: Path, licenses: Path) -> Path:
    """``folder`` with its manifest and, beside its modules, the texts of ``licenses``."""
    for text in sorted(licenses.glob("*.txt")):
        _write(folder / text.name, text.read_bytes())
    _write(folder / MANIFEST, manifest(folder))
    return folder


def _write(path: Path, data: bytes) -> None:
    try:
        if path.read_bytes() == data:
            return
    except FileNotFoundError:
        pass
    partial = path.with_name(f".{path.name}.{os.getpid()}-{threading.get_ident()}.partial")
    partial.write_bytes(data)
    os.replace(partial, path)


if __name__ == "__main__":
    lay_out(Path(sys.argv[1]), Path(sys.argv[2]))
