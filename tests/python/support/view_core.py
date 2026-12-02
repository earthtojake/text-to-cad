"""The view core's modules as cad-occt lays out their folder (``cad_occt._modules``), for a test that serves the page's
view core (``cad_server.viewer.view_core``) from a folder of its own."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from unittest import mock

import cad_occt
from cad_server.viewer import view_core

TEXTS = ("NOTICE.txt", "LICENSE_LGPL_21.txt", "OCCT_LGPL_EXCEPTION.txt")


def modules_folder(folder: Path, module: bytes = b"\0asm\1\0\0\0", texts=TEXTS) -> Path:
    """A folder as cad-occt lays out its modules' (``cad_occt._modules``): the module, its manifest, the texts."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "cad-occt.wasm").write_bytes(module)
    listed = [{"wasm": "cad-occt.wasm", "sha256": hashlib.sha256(module).hexdigest(), "bytes": len(module)}]
    (folder / "manifest.json").write_text(json.dumps({"modules": listed}), encoding="utf-8")
    for text in texts:
        (folder / text).write_bytes(f"the text of {text}\n".encode())
    return folder


def served_from(folder: Path):
    """``cad_occt.modules()`` answering ``folder``, and nothing kept of another."""
    return mock.patch.object(cad_occt, "modules", return_value=folder), mock.patch.object(view_core, "_held", None)
