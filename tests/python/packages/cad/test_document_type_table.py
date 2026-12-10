"""What each document type does, beside what the registry says it is: one table, held as it is.

The registry (``cad.registry``) says what a type is: its id, its extensions, its view, its operations' names. What cad
does of a file of each type is this table (``TABLE``), a row a type: the files a page reads of it, what a backend
derives of it for a page, who draws its picture for the home, what it is exported as, whether a remote keeps it and
with which files, what runs its operations, and the apps Open in offers of it. The table is the behaviour as it
stands; each column is read here from the code that decides it today (``read_...``), so a change that moves a
behaviour to another place changes how the column is read, and never the table.

The files are read from a small document of each type this test writes (``written``); what is derived, through the
viewer's own route of a document whose reader is held still, so nothing is read of the files.
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any, NamedTuple
from unittest import mock
from urllib.parse import quote

from tests.python.support.paths import add_sources

add_sources()

from cad.registry import DOCUMENT_TYPES  # noqa: E402

__all__ = ["TABLE", "Row", "written"]

_KERNEL_EXPORTS = ("step", "stl", "threemf", "glb", "xbf")
_KERNEL_OPERATIONS = ("export", "snapshot", "inspect", "dfm", "interference", "solve", "ranges")
_CAD_APPS = ("fusion", "solidworks", "solidedge", "rhino", "plasticity", "freecad", "bambu", "orca", "prusa")
_SLICERS = ("bambu", "orca", "prusa", "freecad")
_ROBOT_FACTS = ("packages", "references", "unsent", "urdf")
_MESHES = (".stl", ".dae", ".obj", ".3mf", ".glb", ".gltf", ".ply")
_KICAD_APPS = ("kicad", "kicad-nightly")


class Row(NamedTuple):
    """What cad does of one type's files (the module docstring)."""

    #: The files a page reads of the document ``written`` makes of the type, its own first, and its facts' keys.
    files: tuple[str, ...]
    facts: tuple[str, ...]
    #: The pieces a backend makes of it for a page (``/api/derived``'s kinds).
    artifacts: tuple[str, ...]
    #: Who draws its picture for the home: the ``backend``, its ``page``, or no one (None).
    picture: str | None
    #: What a page downloads it as, and which of those is its own file as it is.
    exports: tuple[str, ...]
    own: str | None
    #: Whether a remote keeps it, what a line calls one, and the files a share of it holds (suffixes and names).
    remote: bool
    noun: str
    assets: tuple[str, ...]
    #: Its operations, in the registry's order, and those its own code runs in place of the engine's verb.
    operations: tuple[str, ...]
    own_operations: tuple[str, ...]
    #: The apps Open in offers of its file.
    apps: tuple[str, ...]


#: Every document type's row, by its id.
TABLE: dict[str, Row] = {
    "xbf": Row(("part.xbf",), (), ("structure", "mesh", "elements"), "backend", _KERNEL_EXPORTS, "xbf",
               True, "a model", (".xbf",), _KERNEL_OPERATIONS, (), ()),
    "step": Row(("part.step",), (), ("structure", "mesh", "elements"), "backend", _KERNEL_EXPORTS, "step",
                True, "a STEP", (".step", ".stp"), _KERNEL_OPERATIONS, (), _CAD_APPS),
    "stl": Row(("part.stl",), (), (), "backend", ("threemf", "glb"), None,
               True, "an STL", (".stl",), ("export", "snapshot", "dfm"), (), (*_SLICERS, "blender")),
    "glb": Row(("part.glb", "part.bin"), (), (), "backend", ("stl", "threemf"), None,
               True, "a GLB", (".glb",), ("export", "snapshot", "inspect", "dfm"), (), ("blender",)),
    "threemf": Row(("part.3mf",), (), (), "backend", ("stl", "glb"), None,
                   True, "a 3MF", (".3mf",), ("export", "snapshot", "dfm"), (), _SLICERS),
    "dxf": Row(("part.dxf",), (), ("drawing",), "backend", (), None,
               True, "a DXF", (".dxf",), ("snapshot", "dfm", "validate"), (), ()),
    "urdf": Row(("robot.urdf", "mesh.stl"), _ROBOT_FACTS, (), "backend", (), None,
                False, "a URDF", (".urdf", *_MESHES), ("snapshot", "validate"), (), ()),
    "srdf": Row(("robot.srdf", "arm.urdf", "mesh.stl"), _ROBOT_FACTS, (), "backend", (), None,
                False, "an SRDF", (".srdf", ".urdf", *_MESHES), ("snapshot", "validate"), (), ()),
    "kicad_pcb": Row(("board.kicad_pcb", "board.kicad_pro"), (), (), "page", (), None,
                     False, "a KiCad board",
                     (".kicad_pcb", ".kicad_pro", ".kicad_dru", "fp-lib-table", "sym-lib-table", ".kicad_mod",
                      ".kicad_sym", ".lib", ".dcm", ".step", ".stp", ".wrl", ".wrz", ".igs", ".iges"),
                     ("export",), ("export",), _KICAD_APPS),
    "kicad_sch": Row(("sheet.kicad_sch", "sheet.kicad_pro"), (), (), "page", (), None,
                     False, "a KiCad schematic",
                     (".kicad_sch", ".kicad_pro", "sym-lib-table", ".kicad_sym", ".lib", ".dcm"),
                     ("export",), ("export",), _KICAD_APPS),
    "gsl": Row(("part.gsl", "body.stl"), (), ("field", "texture"), None, (), None,
               False, "a GSL model", (".gsl", ".stl", ".step", ".stp", ".hodge", ".json"),
               ("export", "snapshot", "validate"), ("export", "snapshot", "validate"), ()),
}

_ROBOT = ('<robot name="arm"><link name="base"><visual><geometry><mesh filename="mesh.stl"/></geometry></visual>'
          "</link></robot>")


def written(folder: Path, type_id: str) -> Path:
    """A small document of ``type_id`` in ``folder``, with what a page reads beside it and a file it does not
    (``other.bin``): its own file's path. A file's bytes are what a listing reads of it, never a model."""
    from cad._engine.export.glb import JSON_CHUNK, MAGIC

    folder.mkdir(parents=True, exist_ok=True)
    (folder / "other.bin").write_bytes(b"\0")
    entry = DOCUMENT_TYPES[type_id]
    if type_id in ("urdf", "srdf"):
        (folder / "mesh.stl").write_bytes(b"solid")
        (folder / ("robot.urdf" if type_id == "urdf" else "arm.urdf")).write_text(_ROBOT, encoding="utf-8")
        if type_id == "srdf":
            (folder / "robot.srdf").write_text('<robot name="arm"></robot>', encoding="utf-8")
        return folder / f"robot{entry.suffix}"
    if type_id in ("kicad_pcb", "kicad_sch"):
        stem = "board" if type_id == "kicad_pcb" else "sheet"
        (folder / f"{stem}.kicad_pro").write_text("{}", encoding="utf-8")
        (folder / f"{stem}{entry.suffix}").write_text(f"({type_id} (version 20240101))", encoding="utf-8")
        return folder / f"{stem}{entry.suffix}"
    own = folder / f"part{entry.suffix}"
    if type_id == "glb":
        (folder / "part.bin").write_bytes(b"\0" * 4)
        said = json.dumps({"asset": {"version": "2.0"}, "buffers": [{"uri": "part.bin", "byteLength": 4}]}).encode()
        said += b" " * (-len(said) % 4)
        own.write_bytes(struct.pack("<IIIII", MAGIC, 2, 20 + len(said), len(said), JSON_CHUNK) + said)
    elif type_id == "gsl":
        (folder / "body.stl").write_bytes(b"solid")
        own.write_text('@scene(-1, 1);\nbody = importMesh("body.stl");\n', encoding="utf-8")
    else:
        own.write_bytes(b"\0" * 8)
    return own


# --- how each column is read today ---------------------------------------------------------------------------------


def read_files(path: Path, type_id: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The names of the files a page reads of the document at ``path``, and its facts' keys."""
    from cad._viewer.document_files import listing

    found = listing(str(path), DOCUMENT_TYPES[type_id].wire)
    return tuple(name for name, _path, _version in found.files), tuple(sorted(found.facts))


def read_picture(type_id: str) -> str | None:
    from cad._documents import of

    return of(type_id).pictured()


def read_exports(type_id: str) -> tuple[tuple[str, ...], str | None]:
    from cad._documents import of

    formats = of(type_id).exports()
    return formats, next((format for format in formats if of(type_id).own(format)), None)


def read_remote(type_id: str) -> tuple[bool, str, tuple[str, ...]]:
    from cad import registry
    from cad._documents import of
    from cad._share import sharing

    kept = registry.keeps("hosted", type_id)
    # Every list of what the remote keeps says what the one table says.
    assert (type_id in sharing.KINDS) is kept, type_id
    assert registry.keeps("local", type_id), type_id
    return kept, DOCUMENT_TYPES[type_id].noun, tuple(sorted(of(type_id).assets()))


def read_operations(type_id: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    from cad._cli import document_types

    entry = DOCUMENT_TYPES[type_id]
    ran = tuple(name for owner, name in document_types.OPERATIONS if owner == type_id)
    assert sorted(ran) == sorted(entry.operation_names), (type_id, ran)
    # Its own code's: a runner that is neither the engine's verb nor a check every type's function is run by.
    own = ("kicad_runner", "omega_runner", "run_gsl_snapshot")
    return entry.operation_names, tuple(name for name in entry.operation_names
                                        if document_types.OPERATIONS[(type_id, name)].__qualname__.startswith(own))


def read_apps(type_id: str) -> tuple[str, ...]:
    from cad._viewer import open_in

    from cad._documents import of

    every = {app: f"/apps/{app}" for app in open_in.APPS}
    offered = tuple(app["id"] for app in open_in.apps_for(DOCUMENT_TYPES[type_id].wire, every))
    assert offered == of(type_id).apps(), (type_id, offered)
    return offered


class TheTableHoldsEveryType(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="cad-type-table-")))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def test_every_type_has_a_row(self) -> None:
        self.assertEqual(list(TABLE), list(DOCUMENT_TYPES))

    def test_the_files_a_page_reads(self) -> None:
        for type_id, row in TABLE.items():
            with self.subTest(type=type_id):
                path = written(self.folder / type_id, type_id)
                self.assertEqual(read_files(path, type_id), (row.files, row.facts))

    def test_a_document_whose_file_is_gone_has_no_files(self) -> None:
        for type_id in TABLE:
            with self.subTest(type=type_id):
                path = written(self.folder / type_id, type_id)
                path.unlink()
                with self.assertRaises(FileNotFoundError):
                    read_files(path, type_id)

    def test_who_draws_its_picture(self) -> None:
        for type_id, row in TABLE.items():
            with self.subTest(type=type_id):
                self.assertEqual(read_picture(type_id), row.picture)

    def test_what_it_is_exported_as(self) -> None:
        for type_id, row in TABLE.items():
            with self.subTest(type=type_id):
                self.assertEqual(read_exports(type_id), (row.exports, row.own))

    def test_whether_a_remote_keeps_it_and_with_which_files(self) -> None:
        for type_id, row in TABLE.items():
            with self.subTest(type=type_id):
                self.assertEqual(read_remote(type_id), (row.remote, row.noun, tuple(sorted(row.assets))))

    def test_what_runs_its_operations(self) -> None:
        for type_id, row in TABLE.items():
            with self.subTest(type=type_id):
                self.assertEqual(read_operations(type_id), (row.operations, row.own_operations))

    def test_the_apps_open_in_offers(self) -> None:
        for type_id, row in TABLE.items():
            with self.subTest(type=type_id):
                self.assertEqual(read_apps(type_id), row.apps)


class WhatABackendDerives(unittest.TestCase):
    """The pieces the viewer makes of each type's document for a page: read through ``/api/derived`` of a document
    whose reader is held still, so a piece it would make is answered for later and one it makes none of is none."""

    def setUp(self) -> None:
        from cad._viewer import making
        from tests.python.packages.cad.viewer.test_derived_route import Served

        self.release = threading.Event()
        self.asked: list[dict[str, Any]] = []

        def held(_path: Path, request: dict[str, Any], _told: Any) -> tuple[dict[str, Any], bytes]:
            self.asked.append(request)
            self.release.wait(30)
            return {"failed": "this test's reader reads nothing", "code": "error"}, b""

        def written_later(_model: Path, _out: Path) -> dict[str, Any]:  # omega's gsl, held still as the reader is
            self.release.wait(30)
            return {}

        from cad._documents import field

        for target, name, value in ((making, "ask", held), (making, "WAIT_SECONDS", 0.0),
                                    (field, "version", lambda: "gsl 0 /stand-in"), (field, "_gsl", None),
                                    (field, "shader", written_later)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.served = Served()
        self.addCleanup(self.served.close)
        self.addCleanup(self.release.set)

    def read_artifacts(self, path: Path, row: Row) -> tuple[str, ...]:
        from cad._documents import of
        from cad._engine.giving import drawing_id, structure_id
        from cad._engine.mesh_format import TESSELLATION
        from cad._viewer import derived
        from tests.python.packages.cad.viewer.test_derived_route import pieces

        status, _headers, body = self.served.request("GET", f"/api/documents?path={quote(str(path))}", guard=False)
        self.assertEqual(status, 200, body[:300])
        document = json.loads(body)
        ident, version = document["id"], document["files"][0]["version"]
        if of(document["kind"]).whole():  # its pieces are named by the version of the document, its files' together
            version = document["version"]
        # The read says what a page may ask of it: the pieces, of that version, and the formats it is written as.
        self.assertEqual(document.get("artifacts"),
                         {"kinds": list(row.artifacts), "version": version} if row.artifacts else None)
        self.assertEqual(document.get("exports"),
                         {"formats": list(row.exports), **({"own": row.own} if row.own else {})} if row.exports
                         else None)
        names = {"structure": structure_id(path, version), "drawing": drawing_id(path, version),
                 "mesh": f"{'0' * 32}@{TESSELLATION}", "elements": f"{'0' * 32}@{TESSELLATION}",
                 "field": version, "texture": f"{version}/noise.bin"}
        self.assertEqual(sorted(names), sorted(derived.KINDS))
        made = []
        for kind in derived.KINDS:
            status, _headers, body = self.served.request(
                "GET", f"/api/derived?kind={kind}&id={quote(names[kind], safe='')}&doc={ident}"
                       f"&version={quote(version)}", guard=False)
            self.assertEqual(status, 200, body[:300])
            if pieces(body, 1) == [derived.LATER]:
                made.append(kind)
        return tuple(made)

    def test_the_pieces_made_of_each_type(self) -> None:
        from cad._documents import of

        for type_id, row in TABLE.items():
            with self.subTest(type=type_id):
                path = written(self.served.base / type_id, type_id)
                self.assertEqual(self.read_artifacts(path, row), row.artifacts)
                self.assertEqual(of(type_id).pieces_made(), row.artifacts)


if __name__ == "__main__":
    unittest.main()
