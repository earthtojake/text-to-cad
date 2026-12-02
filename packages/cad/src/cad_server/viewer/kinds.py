"""The kinds of documents the engine's HTTP API names (a read's ``kind``, a row's), and the formats each exports.

Every document the pages read is of a kind, a lower-case word: a model's document is its ``.xbf``, kind
``xbf``, whether a live worker holds the build that wrote it or not; any other file's is named by its extension
(``FILE_KINDS``: a ``.stp`` is a ``step``). The kind is in no address: a document is read by its id (``http_app``,
``document_files``), and its kind says which reader its page reads it with. Open in names a file it offers by its
kind too (``export:<kind>``, and the apps that take it).
"""
from __future__ import annotations

import os

from cad.registry import DOCUMENT_TYPES

# A file's kind is its document type as the API spells it (``cad.registry``'s ``wire``: the id, but
# ``3mf`` for ``threemf``).
FILE_KINDS = {extension: entry.wire for entry in DOCUMENT_TYPES.values() for extension in entry.extensions}
# A model's document, its .xbf: built from code or opened from disk, one kind.
XBF = DOCUMENT_TYPES["xbf"].wire

# What each kind's Export offers (``packages/ui``'s ``export/formats.ts``), by its format name
# (``exports.FORMATS``); ``dxf`` only where the view draws the document flat. An ``.xbf`` exports its own bytes as the
# ``original``, whoever made it. A KiCad board's are KiCad's (``cad export --as``, ``exports.BOARD``).
_SOLID = ["step", "stl", "threemf", "glb", "dxf"]
EXPORTS = {"step": [*_SOLID, "xbf"], "xbf": [*_SOLID, "original"],
           "glb": ["stl", "threemf"], "stl": ["threemf", "glb"], "3mf": ["stl", "glb"],
           "dxf": [], "urdf": [], "srdf": [],
           "kicad_pcb": ["gerbers", "drill", "pos", "bom", "step", "glb", "odb", "ipc2581", "pdf", "dxf"]}
# A KiCad schematic's are KiCad's too (``cad export --as``, ``exports.SCHEMATIC``).
EXPORTS["kicad_sch"] = ["pdf", "svg", "netlist", "bom"]


def file_kind(path) -> str | None:
    """The kind of the file at ``path``, by its extension; None for a file no page reads."""
    return FILE_KINDS.get(os.path.splitext(str(path or ""))[1].lower())
