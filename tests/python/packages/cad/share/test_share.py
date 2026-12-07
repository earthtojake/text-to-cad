"""``cad push``, ``cad run --share`` and ``cad clone``, the client's half of publishing to the remote, run against the
stand-in remote (``remote_stub``), which speaks the account's routes as the remote answers them -- a pack named by the
SHA-256 of its body, a ``cad-file/1`` manifest of its name's kind, a commit's ``409`` naming the packs the account
lacks, a commit another won meanwhile refused, a share made or moved, and a share's, a document's and an earlier share
link's files served as a zip of one folder made from their stored gzip members -- and an engine of this file's own that
builds a model.

What it holds the commands to: a push commits the file to the account as its path under its project, a push again its
next revision, sending only what changed (nothing, for a file unchanged; nothing, either, where the cache forgot where
its files are and the account holds them); the library keeps what the file is on the remote and the cache where each
of its files lives; the first share is refused, naming ``--yes`` and what goes, and ``--yes`` shares and records the
agreement; the share setting off refuses every share, ``--yes`` or not, and ``cad status`` says it; a push needs a
sign-in and names ``cad login``, before anything is uploaded; a model's script, a folder, a robot description and a
KiCad file are refused; a STEP's and a DXF's file itself goes; a model's source goes by default and ``--no-source``
leaves it out, of the file and of its share; ``cad run --share`` pushes and shares each ``.xbf`` a run that exits 0
made, a line each, a failing run nothing, and refuses what names no script; a clone of the account's own share or
document pushes to that document, any other is a file of its own; a connection refused, or refused by something that
is not the remote, said in one line; the remote's refusal said with its hint; the old spellings answered with the new
commands. Assets only, never code among a document's files: a model is its ``.xbf`` alone, though its closure names
its script, its modules and what it read, and a model edited since its last run goes as that run made it, said. With
no engine: a document's files, their root and the two caps on it, what is left out; what is sent, the files in gzip
members in reading order and then the source in packs of its own, one member for identical bytes, in packs closed at
4 MiB with a file split over two, a ``409`` naming missing packs packing their files again once, one naming none
committing again once, and a 429 waited out; and ``cad clone``: the files written as the zip holds them, a model's
``.xbf`` alone, the file it is of and the step that shows it said, nothing run, a folder that holds files refused, a
share gone said, every entry refused that would land outside its folder, the file kept in the library with the
link it came from, and a link of another origin cloned with none of the account's credentials sent there. A link wherever cad takes a document: the file this computer pushed under it, else its clone's copy
of it, else refused in one line naming the clone to make. The fixtures are made in a temporary folder.
"""

from __future__ import annotations

import dataclasses
import gzip
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest import mock

from tests.python.packages.cad import remote_stub
from tests.python.support import viewer_service
from tests.python.support.paths import SOURCE_PATH, add_sources

add_sources()

ID = re.compile(r"[A-Za-z0-9_-]{22}")
# The document a file this computer pushed is of, in the records a test writes.
DOCUMENT = "1024a2f2-2b65-5151-8299-282973f2a9fc"
HASH = re.compile(r"[0-9a-f]{64}")
MIB = 1024 * 1024
NO_PROXY = {"NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}
# The personal token the stand-in remote takes, as CAD_TOKEN gives it.
TOKEN = "cad_pat_test"
_safe, _zipped, _listed = remote_stub.safe, remote_stub.zipped, remote_stub.listed

# A tetrahedron, as an ASCII STL.
STL = """solid tetra
facet normal 0 0 -1
 outer loop
  vertex 0 0 0
  vertex 0 10 0
  vertex 10 0 0
 endloop
endfacet
facet normal 0 -1 0
 outer loop
  vertex 0 0 0
  vertex 10 0 0
  vertex 0 0 10
 endloop
endfacet
facet normal -1 0 0
 outer loop
  vertex 0 0 0
  vertex 0 0 10
  vertex 0 10 0
 endloop
endfacet
facet normal 0.577 0.577 0.577
 outer loop
  vertex 10 0 0
  vertex 0 10 0
  vertex 0 0 10
 endloop
endfacet
endsolid tetra
"""

# A robot of two links, each drawn by a mesh file: one beside it, one in a folder above its own.
URDF = """<robot name="arm">
  <link name="base"><visual><geometry><mesh filename="meshes/base.stl"/></geometry></visual>
    <collision><geometry><mesh filename="meshes/base.stl"/></geometry></collision></link>
  <link name="tip"><visual><geometry><mesh filename="../parts/tip.stl"/></geometry></visual></link>
  <joint name="turn" type="revolute"><parent link="base"/><child link="tip"/><axis xyz="0 0 1"/>
    <limit lower="-1" upper="1" effort="1" velocity="1"/></joint>
</robot>
"""

# A ROS package's description, in its urdf/ folder: a mesh named by a path out of it, and one by its package.
ROS_URDF = """<robot name="arm">
  <link name="base"><visual><geometry><mesh filename="../meshes/base.stl"/></geometry></visual></link>
  <link name="tip"><visual><geometry><mesh filename="package://pkg/meshes/tip.stl"/></geometry></visual></link>
  <joint name="turn" type="revolute"><parent link="base"/><child link="tip"/><axis xyz="0 0 1"/>
    <limit lower="-1" upper="1" effort="1" velocity="1"/></joint>
</robot>
"""

# A model of one part: a module of its project gives its width and a file of it the hole; a file beside the project,
# which the project's .git keeps out of it, its thickness.
PLATE = """import json
from pathlib import Path

import build123d as bd
from cad import xbf

from lib.sizes import WIDTH


@xbf
def plate():
    here = Path(__file__).parent
    hole = json.loads((here / "data" / "hole.json").read_text(encoding="utf-8"))["radius"]
    thick = json.loads((here.parent / "stock.json").read_text(encoding="utf-8"))["thick"]
    body = bd.Box(WIDTH, 30, thick) - bd.Cylinder(hole, 10)
    body.label = "plate"
    return body


if __name__ == "__main__":
    plate()
"""


def _sha(data: str | bytes) -> str:
    return hashlib.sha256(data.encode("ascii") if isinstance(data, str) else data).hexdigest()


class NotTheRemote:
    """What a proxy that refuses a host answers: a 403 with a page, no JSON. It reads the request's body before it
    answers, as a proxy reads what it was sent: a socket closed with bytes it never read is reset, not closed, on
    Windows, and the reset can reach the client before the 403 does (``WinError 10053``), so the client would say
    the connection was lost instead of what the proxy answered."""

    def __init__(self) -> None:
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_PUT(self) -> None:  # noqa: N802
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.send_response(403)
                page = b"<html>blocked by policy</html>"
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)

            do_POST = do_GET = do_PUT  # noqa: N815

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.http.shutdown()
        self.http.server_close()


def _library(state: Path, rows: list[dict[str, Any]]) -> None:
    """The library of the state folder ``state`` written with the pushes ``rows`` (``sharing.remote_record``'s) in
    their files' entries, as ``cad push`` keeps them, and nothing else."""
    from cad._engine.ids import file_id

    files: dict[str, Any] = {}
    for row in rows:
        entry = files.setdefault(file_id(row["path"]), {"path": row["path"], "created": 1.0})
        entry.setdefault("remote", {})[row["origin"]] = {key: value for key, value in row.items()
                                                         if key not in ("path", "origin")}
    state.mkdir(parents=True, exist_ok=True)
    # Landed whole, a new file in its place, as cad writes it (``state.Folder.write``): a reader that kept the library
    # by its file's stamp then reads it again, where a rewrite in place within the clock's tick (on Windows some
    # 16 ms) and of the same size would keep the stamp.
    landing = state / "library.json.landing"
    landing.write_text(json.dumps({"schema": 1, "projects": {}, "files": files}), encoding="utf-8")
    os.replace(landing, state / "library.json")


def _write(folder: Path, files: dict[str, str | bytes]) -> Path:
    """These files written in ``folder``, each by its path there."""
    for path, data in files.items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
    return folder


def _closed_port() -> int:
    closed = socket.socket()
    closed.bind(("127.0.0.1", 0))
    port = closed.getsockname()[1]
    closed.close()
    return port


def _quoted(path: str) -> str:
    """A path as a person pastes it into this platform's shell."""
    return subprocess.list2cmdline([path]) if os.name == "nt" else shlex.quote(path)


def _fetched(address: str) -> bytes:
    with urllib.request.urlopen(address, timeout=30) as answer:  # noqa: S310 - the stand-in's, on 127.0.0.1
        return answer.read()


class PushTest(unittest.TestCase):
    """The commands, run as a person runs them, with an engine and a state and cache of this file's own, against the
    stand-in remote, signed in by ``CAD_TOKEN``."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.given = viewer_service.isolate(cls.addClassCleanup)  # an engine, a state and a cache of this file's own
        cls.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="push-")))
        cls.addClassCleanup(shutil.rmtree, cls.base, True)
        cls.remote = remote_stub.start(cls.addClassCleanup, personal={TOKEN})
        patch = mock.patch.dict(os.environ, NO_PROXY)
        patch.start()
        cls.addClassCleanup(patch.stop)
        (cls.base / "other.stl").write_bytes(STL.replace("tetra", "other").encode())
        (cls.base / "parts").mkdir()
        cls.state = Path(cls.given["CAD_STATE_DIR"])
        cls.cache = Path(cls.given["CAD_CACHE_DIR"])
        cls.name = f"{cls.base.name}/tetra.stl"  # tetra.stl's name in the account: its path under its folder

    def setUp(self) -> None:
        from cad._state.settings import write_section

        (self.base / "tetra.stl").write_bytes(STL.encode())  # bytes: Windows writes text with \r\n
        (self.state / "library.json").unlink(missing_ok=True)
        write_section("share", None, path=self.state / "settings.json")
        shutil.rmtree(self.cache / "documents", ignore_errors=True)
        self.remote.reset()

    def env(self, **more: str) -> dict[str, str]:
        return {**os.environ, "PYTHONPATH": SOURCE_PATH, "CAD_REMOTE_URL": self.remote.url, "CAD_TOKEN": TOKEN,
                "CAD_TELEMETRY": "0", "CAD_UPDATE_CHECK": "0", **NO_PROXY, **more}

    def cad(self, *args: str, cwd: Path | None = None, **more: str) -> Any:
        return viewer_service.run([sys.executable, "-m", "cad._cli", *args], env=self.env(**more), cwd=cwd or self.base)

    def push(self, *args: str, target: str = "tetra.stl", cwd: Path | None = None, **more: str) -> dict[str, Any]:
        """``cad push TARGET ARGS --json``, which pushes: its one file's answer."""
        done = self.cad("push", target, "--json", *args, cwd=cwd, **more)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        found = json.loads(done.stdout.splitlines()[-1])
        self.assertEqual((found["ok"], found["remote"], len(found["files"])), (True, self.remote.url, 1))
        return found["files"][0]

    def shared(self, *args: str, **given: Any) -> dict[str, Any]:
        return self.push("--share", "--yes", *args, **given)

    def entry(self, path: Path) -> dict[str, Any]:
        """The library's entry of the file at ``path``."""
        from cad._engine.ids import file_id

        return json.loads((self.state / "library.json").read_text(encoding="utf-8"))["files"][file_id(path)]

    def folder(self, target: str = "tetra.stl") -> Path:
        from cad._engine.ids import file_id
        from cad._share import sharing

        return sharing.folder_of(file_id(self.base / target))

    def storage(self) -> list[tuple[str, str]]:
        """The requests of the account's files, packs and shares seen: none for a command refused before it pushes."""
        return [(method, path) for method, path, _headers, _when in self.remote.seen if path != "/v1/account"]

    def elsewhere(self) -> dict[str, str]:
        """Another computer's state, cache and engine folders: no server runs there, so a clone's record is kept by the
        command, and none of this computer's pushes is in its library."""
        other = Path(tempfile.mkdtemp(prefix="elsewhere-", dir=self.base))
        return {"CAD_STATE_DIR": str(other / "state"), "CAD_CACHE_DIR": str(other / "cache"),
                "CAD_RUNTIME_DIR": str(other / "engine")}

    def unplaced(self, name: str) -> None:
        """The file names no place of this computer's -- no folder of it, and not the id this computer names the file
        by, a digest of its path that anyone could test guesses against -- in its manifest or its files."""
        from cad._engine.ids import file_id

        row = self.remote.files[name]
        manifest = self.remote.manifest(name)
        for path, data in [*((path, self.remote.read(name, path)) for path in manifest["files"]),
                           ("manifest", json.dumps(manifest).encode())]:
            self.assertNotIn(str(self.base).encode(), data, path)
            self.assertNotIn(file_id(self.base / Path(manifest["document"]["file"]).name).encode(), data, path)
        self.assertTrue(ID.fullmatch(row["id"]))

    # --- a push ---------------------------------------------------------------------------------------------------

    def test_a_push_commits_the_file_and_again_its_next_revision_sending_only_what_changed(self) -> None:
        done = self.cad("push", "tetra.stl")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        host = re.escape(self.remote.url.split("//", 1)[1])
        tetra = re.escape(str(self.base / "tetra.stl"))  # given relative, named absolute
        self.assertRegex(lines[0], rf"^Pushed {tetra} to {host} as {re.escape(self.name)} \(revision 1\): the file "
                                   r"itself; 1 file, [\d.]+ (B|KiB) uploaded\.$")
        self.assertEqual(lines[1], f"Its files, from {self.base}: tetra.stl")
        row = self.remote.files[self.name]
        self.assertEqual(lines[2:], [f"Your copy: {self.remote.url}/p/{row['id']}   (only you, signed in)"])
        # Its manifest: the file itself, its document's own, which is all a page reads. Nothing derived of it.
        manifest = self.remote.manifest(self.name)
        self.assertEqual((sorted(manifest), manifest["format"], manifest["name"], manifest["document"]),
                         (["document", "files", "format", "name"], "cad-file/1", "tetra.stl",
                          {"kind": "stl", "name": "tetra.stl", "file": "tetra.stl"}))
        self.assertEqual(self.remote.read(self.name, "tetra.stl"), STL.encode())
        self.unplaced(self.name)
        # The library keeps what the file is on the remote, in its entry; the cache, where each of its files lives.
        self.assertEqual(self.entry(self.base / "tetra.stl")["remote"],
                         {self.remote.url: {"id": row["id"], "name": self.name, "revision": 1}})
        self.assertEqual(json.loads((self.folder() / "stored.json").read_text(encoding="utf-8")),
                         {"origin": self.remote.url, "files": {
                             entry["sha256"]: entry["at"] for entry in _listed(manifest)}})
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE((self.state / "library.json").stat().st_mode), 0o600)

        # Again: its next revision, the same file, and nothing travels.
        packs = len(self.remote.puts("pack"))
        again = self.push()
        self.assertEqual((again["link"], again["name"], again["revision"], again["made"]),
                         (f"{self.remote.url}/p/{row['id']}", self.name, 2, False))
        self.assertEqual({key: again["sent"][key] for key in ("files", "bytes", "packs")},
                         {"files": 0, "bytes": 0, "packs": 0})
        self.assertEqual((len(self.remote.puts("pack")), len(self.remote.puts("commit")), len(self.remote.files)),
                         (packs, 2, 1))
        unchanged = self.cad("push", "tetra.stl").stdout.splitlines()
        self.assertRegex(unchanged[0], r"\(revision 3\): the file itself; nothing changed, nothing uploaded\.$")

        # An edit of the file: its new bytes travel; nothing else.
        (self.base / "tetra.stl").write_bytes(STL.replace("vertex 10 0 0", "vertex 12 0 0").encode())
        edited = self.cad("push", "tetra.stl")
        self.assertEqual(edited.returncode, 0, edited.stdout + edited.stderr)
        self.assertRegex(edited.stdout.splitlines()[0], r"\(revision 4\): the file itself; 1 file changed, [\d.]+ "
                                                        r"(B|KiB) uploaded\.$")
        self.assertIn("vertex 12 0 0", self.remote.read(self.name, "tetra.stl").decode())

        # Its document's id names no file: refused as any word that is none is. Where the cache forgot where its
        # files are, the account holds them still: asked, none goes again.
        from cad._engine.ids import file_id

        for word in (file_id(self.base / "tetra.stl"), "tetra"):
            bare = self.cad("push", word, "--json")
            self.assertEqual(bare.returncode, 2, bare.stdout + bare.stderr)
            self.assertEqual(json.loads(bare.stdout)["error"], f"no such file: {word}")
        shutil.rmtree(self.cache / "documents")
        packs = len(self.remote.puts("pack"))
        forgot = self.push()
        self.assertEqual((forgot["revision"], forgot["sent"]["packs"], len(self.remote.puts("pack"))), (5, 0, packs))

    def test_the_json_answers_shape(self) -> None:
        found = self.push()
        self.assertEqual(set(found), {"path", "name", "revision", "link", "made", "share", "sent", "files",
                                      "left_out", "source", "edited", "kept"})
        ident = self.remote.files[self.name]["id"]
        self.assertEqual((found["path"], found["link"], found["share"], found["source"], found["kept"], found["made"]),
                         (str(self.base / "tetra.stl"), f"{self.remote.url}/p/{ident}", None, None, True, True))
        self.assertEqual(set(found["sent"]), {"what", "files", "bytes", "packs", "format"})
        self.assertEqual((found["sent"]["format"], found["sent"]["files"]), ("cad-file/1", 1))
        self.assertEqual(found["files"], {"count": 1, "bytes": len(STL), "file": "tetra.stl", "root": str(self.base),
                                          "paths": ["tetra.stl"]})
        self.assertEqual((found["left_out"], found["edited"]), ([], []))

    # --- a share --------------------------------------------------------------------------------------------------

    def test_the_first_share_is_refused_naming_yes_and_yes_shares_and_records(self) -> None:
        refused = self.cad("push", "tetra.stl", "--share")
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertEqual(refused.stdout, "")
        words = refused.stderr
        for said in ("cad push tetra.stl --share --yes", "the file itself, which anyone with the link can open in the "
                     "hosted viewer and download", "Never an installed library",
                     "Which of its files go is judged by their names and kinds, never by what they hold",
                     f"\n  Its files, from {self.base}: tetra.stl\n", self.remote.url,
                     "anyone with the link can open it and download what goes, with no sign-in",
                     "until the share or the file is deleted", "Ask the person"):
            self.assertIn(said, words)
        self.assertNotIn("Its code does not go", words)  # a model's line alone
        self.assertEqual(self.storage(), [])
        # As its help says: the first share never asks, and is refused without --yes, wherever it runs.
        self.assertIn("the first share on a computer never asks, and without it is refused",
                      " ".join(self.cad("push", "--help").stdout.split()))
        as_json = json.loads(self.cad("push", "tetra.stl", "--share", "--json").stdout)
        self.assertEqual((as_json["ok"], as_json["reason"], as_json["userActionRequired"], as_json["next"]),
                         (False, "confirmation_required", True, ["cad push tetra.stl --share --json --yes"]))
        self.assertEqual(self.storage(), [])

        done = self.cad("push", "tetra.stl", "--share", "--yes")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        (share,) = self.remote.shares.values()
        row = self.remote.files[self.name]
        self.assertEqual(lines[2:], [f"Shared: {self.remote.url}/p/{share['id']}   (anyone with the link)      Files: "
                                     f"{self.remote.url}/p/{share['id']}.zip",
                                     f"Your copy: {self.remote.url}/p/{row['id']}   (only you, signed in)"])
        self.assertEqual((share["file"], share["revision"], share["with_source"]), (row["id"], 1, True))
        self.assertEqual(self.entry(self.base / "tetra.stl")["remote"][self.remote.url]["share"],
                         {"id": share["id"], "link": f"{self.remote.url}/p/{share['id']}"})
        # Its files, as anyone downloads them by the link: a zip of one folder, named as the file is.
        with zipfile.ZipFile(io.BytesIO(_fetched(f"{self.remote.url}/p/{share['id']}.zip"))) as opened:
            self.assertEqual(opened.namelist(), ["tetra.stl/", "tetra.stl/tetra.stl"])
            self.assertEqual(opened.read("tetra.stl/tetra.stl"), STL.encode())
        # Agreed once: another file needs no --yes. Shared again, the same link, moved to the revision pushed; a push
        # without --share moves nothing anyone sees.
        again = self.cad("push", "other.stl", "--share")
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertEqual(len(self.remote.shares), 2)
        moved = self.push("--share")
        self.assertEqual((moved["share"]["link"], moved["revision"], share["revision"]),
                         (f"{self.remote.url}/p/{share['id']}", 2, 2))
        self.push()
        self.assertEqual((self.remote.files[self.name]["revision"], share["revision"]), (3, 2))

    def test_the_share_setting_off_refuses_every_share_and_status_says_so(self) -> None:
        from cad._share import sharing

        sharing.change({"set": "off"})
        refused = self.cad("push", "tetra.stl", "--share", "--yes", "--json")
        self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
        said = json.loads(refused.stdout)
        self.assertEqual(said["reason"], "declined")
        self.assertIn("the person turns it on in the share setting", said["error"])
        self.assertEqual(self.storage(), [])
        status = self.cad("status", "--json")
        self.assertEqual(json.loads(status.stdout)["sharing"], {"on": False, "agreed": False})
        self.assertIn("sharing   off on this computer", self.cad("status").stdout)
        self.push()  # a push alone shares nothing: the setting holds it not
        sharing.change({"set": "on"})
        self.shared()
        self.assertEqual(len(self.remote.shares), 1)
        self.assertEqual(json.loads(self.cad("status", "--json").stdout)["sharing"], {"on": True, "agreed": True})

    def test_the_server_keeps_a_change_asked_with_the_words_of_its_request(self) -> None:
        # A Windows client sends its token in each request: the server's change is the rest, as this process's is.
        from cad._share import sharing

        self.assertEqual(sharing.answer({"op": "share", "token": "t", "set": "sideways"}),
                         {"failed": "sharing is set on or off"})
        self.assertEqual(sharing.answer({"op": "share", "token": "t", "set": "off"})["ok"], True)
        self.assertEqual(sharing.settings()["on"], False)
        self.assertEqual(sharing.answer({"op": "share", "set": "on", "agree": True}),
                         {"failed": "a change of what sharing keeps is one of set, agree, remote or origin"})

    def test_a_push_needs_a_sign_in_and_names_cad_login_before_anything_goes(self) -> None:
        for args in (("tetra.stl",), ("tetra.stl", "--share", "--yes")):
            with self.subTest(args=args):
                refused = self.cad("push", *args, "--json", CAD_TOKEN="")
                self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
                said = json.loads(refused.stdout)
                self.assertEqual(said["reason"], "signin_required")
                self.assertIn("cad login", said["error"])
        self.assertEqual(self.remote.seen, [])
        # The yes was not kept: no share was made, and none is agreed to.
        from cad._share import sharing

        self.assertFalse(sharing.settings()["agreed"])

    # --- what is refused -----------------------------------------------------------------------------------------

    def test_what_stays_on_this_computer_and_what_is_no_file_are_refused(self) -> None:
        _write(self.base, {"plate.py": PLATE, "arm.urdf": URDF, "board.kicad_pcb": "(kicad_pcb (version 20241229))\n",
                           "notes.json": "{}\n"})
        for target, said, reason in (
                ("parts", "is a folder: push one of its files", "wrong_type"),
                ("notes.json", "notes.json is no CAD file: cad push takes a model (.xbf), or a STEP, STL, 3MF, GLB or "
                               "DXF file", "wrong_type"),
                ("nothere.stl", "no such file: nothere.stl", "not_found"),
                ("plate.py", "plate.py is a model's script, not a CAD file: `cad run --share plate.py` runs it and "
                             "pushes each .xbf it writes, or push the model's .xbf", "wrong_type"),
                ("arm.urdf", "arm.urdf is a robot description, which stays on this computer", "wrong_type"),
                ("board.kicad_pcb", "board.kicad_pcb is a KiCad board, which stays on this computer", "wrong_type")):
            with self.subTest(target=target):
                done = self.cad("push", target, "--json")
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                found = json.loads(done.stdout)
                self.assertEqual(found["reason"], reason)
                self.assertIn(said, found["error"])
                self.assertNotIn("\n", found["error"])
        for args, said in ((("tetra.stl", "other.stl", "--name", "a.stl"), "--name names one FILE's file"),
                           (("tetra.stl", "--yes"), "--yes is the person's yes to sharing: it goes with --share"),
                           (("tetra.stl", "--name", "parts/tetra.step"), "a stl file's name ends in .stl"),
                           (("tetra.stl", "--name", "../tetra.stl"), "no name a file of the account takes")):
            with self.subTest(args=args):
                done = self.cad("push", *args)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertIn(said, done.stderr)
        self.assertEqual(self.storage(), [])

    # --- a file's own -------------------------------------------------------------------------------------------

    def test_a_step_and_a_dxf_push_the_file_itself_which_its_manifest_names(self) -> None:
        import build123d as bd

        step = self.base / "parts" / "bracket.step"
        bd.export_step(bd.Box(10, 6, 4) - bd.Cylinder(1, 10), str(step))
        plan = self.base / "plan.dxf"
        plan.write_text("0\nSECTION\n2\nENTITIES\n0\nLINE\n5\n2F\n8\nCUT\n10\n0\n20\n0\n11\n40\n21\n20\n0\nENDSEC\n0\n"
                        "EOF\n", encoding="ascii")
        for target, name, kind in (("parts/bracket.step", "parts/bracket.step", "step"),
                                   ("plan.dxf", "drawings/plan.dxf", "dxf")):
            with self.subTest(target=target):
                found = self.push(*(("--name", name) if name.startswith("drawings") else ()), target=target)
                manifest = self.remote.manifest(name)
                # The file itself, which its manifest names, its page's to read. Nothing converted, nothing derived.
                file = Path(target).name
                self.assertEqual((found["name"], list(manifest["files"]), manifest["document"]),
                                 (name, [file], {"kind": kind, "name": file, "file": file}))
                self.assertEqual(self.remote.read(name, file), (self.base / target).read_bytes())
                self.unplaced(name)
        # A file pushed before goes to the name it went to then.
        self.assertEqual(self.push(target="plan.dxf")["name"], "drawings/plan.dxf")

    def test_a_robot_s_files_are_refused_and_nothing_is_uploaded(self) -> None:
        robot = _write(self.base / "robot", {"arm.urdf": URDF, "meshes/base.stl": STL})
        self.addCleanup(shutil.rmtree, robot, True)
        refused = self.cad("push", "arm.urdf", "--json", cwd=robot)
        self.assertEqual((refused.returncode, json.loads(refused.stdout)["reason"]), (2, "wrong_type"))
        # Its meshes are files of their own, each pushed as an STL.
        self.assertEqual(self.push(target="meshes/base.stl", cwd=robot)["name"], "meshes/base.stl")

    # --- a model -------------------------------------------------------------------------------------------------

    def run_model(self, project: Path, *args: str, script: str = "plate.py", **more: str) -> Any:
        """``cad run ARGS SCRIPT`` in ``project``, against this file's engine."""
        return viewer_service.run([sys.executable, "-m", "cad._cli", "run", *args, script], env=self.env(**more),
                                  cwd=project)

    def project(self, name: str) -> tuple[Path, Path]:
        """A workspace of the stock the plate reads, and in it the plate's project, a checkout's root: both paths."""
        workspace = _write(self.base / name, {"stock.json": '{"thick": 6}'})
        self.addCleanup(shutil.rmtree, workspace, True)
        project = _write(workspace / "plate", {
            "plate.py": PLATE, "lib/__init__.py": "", "lib/sizes.py": "WIDTH = 40.0\n", "data/hole.json": '{"radius": 4}',
            "README.md": "how to build it", "draft.py": "raise SystemExit('a script the build never ran')\n",
            "pyproject.toml": '[project]\nname = "plate"\nversion = "1"\n'})
        (project / ".git").mkdir()  # a checkout's root: the project's files are the ones under it
        return workspace, project

    def clone(self, *args: str, cwd: Path, **more: str) -> Any:
        return viewer_service.run([sys.executable, "-m", "cad._cli", "clone", *args], env=self.env(**more), cwd=cwd)

    def test_a_model_pushes_its_source_by_default_and_no_source_leaves_it_out(self) -> None:
        from cad._engine import previous

        workspace, project = self.project("sourced")
        built = self.run_model(project)
        self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
        xbf = project / "plate.xbf"
        record = previous.of(xbf)
        # Its first share's refusal names its source, each file, and what of it is left out.
        refused = self.cad("push", "plate.xbf", "--share", cwd=project)
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        words = " ".join(refused.stderr.split())
        for said in ("What goes: the model's .xbf, which anyone with the link can open in the hosted viewer and "
                     "download, and the source that made it.", "Its source goes too, for anyone with the link to read, "
                     "build and edit", "`--no-source` pushes its files alone", f"Its source, from {project}: ",
                     f"Of its source, left out, outside the project: {workspace / 'stock.json'}"):
            self.assertIn(said, words)
        found = self.shared(target="plate.xbf", cwd=project)
        # Its name: its path under its project, after the project folder's name.
        self.assertEqual(found["name"], "plate/plate.xbf")
        manifest = self.remote.manifest("plate/plate.xbf")
        named = sorted(Path(os.path.relpath(entry["path"], project)).as_posix()
                       for entry in previous.recipe(record, project, project)["files"])
        self.assertEqual(sorted(manifest["source"]), named)
        self.assertTrue({"plate.py", "lib/sizes.py", "data/hole.json", "pyproject.toml"} <= set(named), named)
        self.assertNotIn("draft.py", named)
        self.assertEqual((manifest["name"], list(manifest["files"]), manifest["document"]),
                         ("plate", ["plate.xbf"], {"kind": "xbf", "name": "plate.xbf", "file": "plate.xbf"}))
        self.assertEqual(found["source"], {"count": len(named), "bytes": sum(
            len((project / path).read_bytes()) for path in named), "root": str(project), "script": "plate.py",
            "paths": named, "left_out": [{"path": str(workspace / "stock.json"), "reason": "outside"}],
            "withheld": None})
        for path in named:
            self.assertEqual(self.remote.read("plate/plate.xbf", path, "source"), (project / path).read_bytes(), path)
        # In packs of its own: a page reads the .xbf's and never fetches one of the source's.
        packs = lambda kept: {piece[0] for entry in manifest[kept].values() for piece in entry["at"]}  # noqa: E731
        self.assertEqual(packs("files") & packs("source"), set())
        self.assertIn(f", and its source ({len(named)} files)", found["sent"]["what"])
        (share,) = self.remote.shares.values()
        self.assertTrue(share["with_source"])

        # Cloned on another computer: the .xbf and its source where the project held them, checked against the
        # record by their bytes, the run that builds it again said, and nothing run.
        place = Path(tempfile.mkdtemp(prefix="clone-", dir=self.base))
        cloned = self.clone(found["share"]["link"], "copy", "--json", cwd=place, CAD_TOKEN="", **self.elsewhere())
        self.assertEqual(cloned.returncode, 0, cloned.stdout + cloned.stderr)
        told = json.loads(cloned.stdout)
        self.assertEqual(sorted(path.relative_to(place / "copy").as_posix() for path in (place / "copy").rglob("*")
                                if path.is_file()), sorted(["plate.xbf", *named]))
        copy = place / "copy"  # given relative, every file named absolute
        self.assertEqual((told["file"], told["owned"], told["link"]),
                         (str(copy / "plate.xbf"), False, found["share"]["link"]))
        self.assertEqual({key: told["source"][key] for key in ("count", "script", "function")},
                         {"count": len(named), "script": str(copy / "plate.py"), "function": "plate"})
        self.assertEqual(told["source"]["differs"], [{"path": str(place / "stock.json"), "why": "outside"}])
        self.assertIn("any command run in that folder runs it", told["source"]["warning"])
        self.assertEqual(list((place / "copy").rglob("__pycache__")), [], "nothing was run")

        # Edited and not run again: the .xbf goes as its last run made it, and of its source only what made it; the
        # file edited since is left out, said with the run that makes the model again.
        (project / "lib" / "sizes.py").write_bytes(b"WIDTH = 44.0\n")  # bytes: Windows writes text with \r\n
        stale = self.shared(target="plate.xbf", cwd=project)
        self.assertEqual((stale["name"], stale["revision"], stale["edited"]),
                         ("plate/plate.xbf", 2, [str(project / "lib" / "sizes.py")]))
        self.assertIn({"path": str(project / "lib" / "sizes.py"), "reason": "changed"}, stale["source"]["left_out"])
        self.assertNotIn("lib/sizes.py", self.remote.manifest("plate/plate.xbf")["source"])
        words = self.cad("push", "plate.xbf", "--no-source", cwd=project).stdout.splitlines()
        self.assertIn(f"Its code changed after {project / 'plate.xbf'} was last made ({project / 'lib' / 'sizes.py'}): "
                      "the push holds the model as that run made it", "\n".join(words))

        # With no source: the .xbf alone, of the file and of its share.
        alone = self.push("--share", "--no-source", target="plate.xbf", cwd=project)
        self.assertEqual((alone["source"], sorted(self.remote.manifest("plate/plate.xbf"))),
                         (None, ["document", "files", "format", "name"]))
        self.assertFalse(share["with_source"])
        with zipfile.ZipFile(io.BytesIO(_fetched(alone["share"]["zip"]))) as opened:
            self.assertEqual(opened.namelist(), ["plate/", "plate/plate.xbf"])
        # Its source is said before anything is uploaded, on every push that sends any, the first agreed long ago: an
        # upload the remote refuses has said what was to go.
        self.remote.most_pack = 10
        self.remote.packs.clear()  # as if the sweep took them: every file goes again
        failed = self.cad("push", "plate.xbf", "--share", cwd=project)
        self.assertEqual(failed.returncode, 1, failed.stdout + failed.stderr)
        self.assertIn(f"the remote refused a pack of {project / 'plate.xbf'} (413)", failed.stderr)
        self.assertIn(f"Its source, from {project}: ", failed.stdout)

    def test_run_share_pushes_each_xbf_a_run_made_and_a_failing_run_nothing(self) -> None:
        _workspace, project = self.project("runs")
        _write(project, {"failing.py": "from plate import plate\n\nplate()\nraise SystemExit(3)\n"})
        # Asked before anything runs: the first share's yes, and a sign-in.
        refused = self.run_model(project, "--share")
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertIn("cad run --share --yes plate.py", refused.stderr)
        self.assertIn("each model's .xbf the run makes, and the source that made it", " ".join(refused.stderr.split()))
        unsigned = self.run_model(project, "--share", "--yes", CAD_TOKEN="")
        self.assertEqual(unsigned.returncode, 2, unsigned.stdout + unsigned.stderr)
        self.assertIn("cad login", unsigned.stderr)
        self.assertFalse((project / "plate.xbf").exists(), "nothing ran")
        self.assertEqual(self.storage(), [])

        done = self.run_model(project, "--share", "--yes")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        (share,) = self.remote.shares.values()
        self.assertEqual(done.stdout.splitlines()[-1], f"Shared {project / 'plate.xbf'} as plate/plate.xbf (revision 1): "
                                                       f"{self.remote.url}/p/{share['id']}   (anyone with the link)")
        self.assertIn("plate.py", self.remote.manifest("plate/plate.xbf")["source"])
        # Run again: the model kept whole (nothing to build), its .xbf the run's still, and shared at its next revision.
        again = self.run_model(project, "--share", "--no-source")
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertEqual(again.stdout.splitlines()[-1], f"Shared {project / 'plate.xbf'} as plate/plate.xbf (revision 2): "
                                                        f"{self.remote.url}/p/{share['id']}   (anyone with the link)")
        self.assertNotIn("source", self.remote.manifest("plate/plate.xbf"))
        # A run that fails, though its model was built: nothing shared, its exit code the command's.
        commits = len(self.remote.puts("commit"))
        failed = self.run_model(project, "--share", script="failing.py")
        self.assertEqual(failed.returncode, 3, failed.stdout + failed.stderr)
        self.assertIn("cad run: the run exited 3, so nothing was shared", failed.stderr)
        self.assertEqual((len(self.remote.puts("commit")), self.remote.files["plate/plate.xbf"]["revision"]),
                         (commits, 2))
        # Only a script names a model to keep, and --no-source and --yes go with --share.
        for args, said in ((("--share", "-c", "print(1)"), "--share takes a script"),
                           (("--share", "-m", "json.tool"), "--share takes a script"),
                           (("--no-source", "plate.py"), "--no-source and --yes go with --share")):
            with self.subTest(args=args):
                usage = viewer_service.run([sys.executable, "-m", "cad._cli", "run", *args], env=self.env(), cwd=project)
                self.assertEqual(usage.returncode, 2, usage.stdout + usage.stderr)
                self.assertIn(said, usage.stderr)
                self.assertIn("usage: cad run [--share [--no-source] [--yes]]", usage.stderr)

    def test_a_clone_of_your_own_pushes_to_it_and_any_other_is_a_file_of_its_own(self) -> None:
        found = self.shared()
        link, document = found["share"]["link"], found["link"]
        place = Path(tempfile.mkdtemp(prefix="clone-", dir=self.base))
        mine = self.elsewhere()
        # Signed in, on another computer: the share is the account's own, as its shares list it; a push of the copy
        # commits to that document.
        cloned = self.clone(link, "mine", "--json", cwd=place, **mine)
        self.assertEqual(cloned.returncode, 0, cloned.stdout + cloned.stderr)
        self.assertTrue(json.loads(cloned.stdout)["owned"])
        copy = place / "mine" / "tetra.stl"
        library = json.loads((Path(mine["CAD_STATE_DIR"]) / "library.json").read_text(encoding="utf-8"))
        (entry,) = library["files"].values()
        self.assertEqual((entry["path"], entry["origin"]), (str(copy), {
            "link": link, "owned": True, "id": self.remote.files[self.name]["id"], "name": self.name}))
        pushed = self.push(target=str(copy), cwd=place, **mine)
        self.assertEqual((pushed["link"], pushed["name"], pushed["revision"]), (found["link"], self.name, 2))
        # The document's own link: its owner's alone, signed in.
        by_document = self.clone(document, "by document", "--json", cwd=place, **mine)
        self.assertEqual(by_document.returncode, 0, by_document.stdout + by_document.stderr)
        self.assertTrue(json.loads(by_document.stdout)["owned"])
        # Not signed in, the same link is no share's, and says whose it may be; nothing tells it is a document.
        unsigned = self.clone(document, "unsigned", "--json", cwd=place, CAD_TOKEN="", **self.elsewhere())
        said = json.loads(unsigned.stdout)
        self.assertEqual((unsigned.returncode, said["reason"]), (2, "not_found"))
        self.assertIn("cloned by its owner, signed in: cad login", said["error"])
        nobody = self.clone(f"{self.remote.url}/p/{'B' * 22}", "nobody", "--json", cwd=place, **mine)
        self.assertEqual((nobody.returncode, json.loads(nobody.stdout)["reason"]), (2, "not_found"))
        self.assertFalse((place / "unsigned").exists() or (place / "nobody").exists())
        # Not signed in: anyone's share, cloned as anyone's; a push of the copy is a file of its own, the original
        # unchanged.
        theirs = self.elsewhere()
        stranger = self.clone(link, "theirs", "--json", cwd=place, CAD_TOKEN="", **theirs)
        self.assertEqual(stranger.returncode, 0, stranger.stdout + stranger.stderr)
        self.assertFalse(json.loads(stranger.stdout)["owned"])
        forked = self.push(target=str(place / "theirs" / "tetra.stl"), cwd=place, **theirs)
        self.assertNotEqual(forked["link"], found["link"])
        self.assertEqual((forked["name"], forked["revision"], self.remote.files[self.name]["revision"]),
                         ("theirs/tetra.stl", 1, 2))
        # On this computer, which pushed it: the file is where it was, and nothing is downloaded or written.
        here = self.clone(link, cwd=place)
        self.assertEqual(here.stdout, f"{link} was pushed from this computer: it is {self.base / 'tetra.stl'}. Nothing "
                                      "was downloaded; work there.\n")
        self.assertEqual(json.loads(self.clone(link, "--json", cwd=place).stdout),
                         {"ok": True, "local": True, "link": link, "file": str(self.base / "tetra.stl"),
                          "ignored": None, "next": [f"cad viewer {_quoted(str(self.base / 'tetra.stl'))}"]})

    def test_a_link_names_the_file_pushed_else_the_copy_its_clone_wrote(self) -> None:
        """Wherever cad takes a document, a share's link is this computer's copy of it: the file it pushed under that
        link; else, its record gone and the link cloned here, the copy the clone wrote; a ref's selector the same in
        either. A link this computer has no copy of, its clone's folder since gone too, is refused in one line naming
        the clone to make."""
        import build123d as bd

        step = self.base / "parts" / "block.step"
        bd.export_step(bd.Box(10, 6, 4), str(step))
        found = self.shared(target="parts/block.step")
        link = found["share"]["link"]

        def cad(*args: str) -> Any:
            return viewer_service.run([sys.executable, "-m", "cad._cli", *args, "--json"], env=self.env(), cwd=self.base)

        pushed = cad("inspect", link)
        self.assertEqual(pushed.returncode, 0, pushed.stdout + pushed.stderr)
        summary = json.loads(pushed.stdout)["summary"]
        self.assertEqual((summary["state"]["path"], summary["volume"]), (str(step), 240.0))
        _library(self.state, [])
        place = Path(tempfile.mkdtemp(prefix="linked-", dir=self.base))
        cloned = self.clone(link, "copy", cwd=place)
        self.assertEqual(cloned.returncode, 0, cloned.stdout + cloned.stderr)
        inspected = cad("inspect", link)
        self.assertEqual(inspected.returncode, 0, inspected.stdout + inspected.stderr)
        summary = json.loads(inspected.stdout)["summary"]
        self.assertEqual((summary["state"]["path"], summary["volume"]), (str(place / "copy" / "block.step"), 240.0))
        shutil.rmtree(place / "copy")
        missing = cad("inspect", link)
        self.assertEqual((missing.returncode, json.loads(missing.stdout)), (2, {
            "ok": False, "reason": "not_found", "next": [f"cad clone {link}"],
            "error": f"{link} is a shared model this computer has no copy of: run `cad clone {link}`."}))

    # --- what it says --------------------------------------------------------------------------------------------

    def test_a_refused_connection_and_a_refusal_not_the_remote_s_say_the_network(self) -> None:
        port = _closed_port()
        refused = self.cad("push", "tetra.stl", CAD_REMOTE_URL=f"http://127.0.0.1:{port}")
        self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
        lines = [line for line in refused.stderr.splitlines() if line.startswith("cad push:")]
        self.assertEqual(len(lines), 1, refused.stderr)
        self.assertIn("the network here does not reach the remote", lines[0])
        self.assertIn(f"must allow 127.0.0.1:{port}", lines[0])
        proxy = NotTheRemote()
        self.addCleanup(proxy.close)
        blocked = self.cad("push", "tetra.stl", "--json", CAD_REMOTE_URL=proxy.url)
        self.assertEqual(blocked.returncode, 1, blocked.stdout + blocked.stderr)
        error = json.loads(blocked.stdout)["error"]
        self.assertIn("the network here does not reach the remote", error)
        self.assertIn("HTTP 403", error)

    def test_the_remote_s_refusal_is_shown_with_its_hint(self) -> None:
        self.remote.most_pack = 10
        done = self.cad("push", "tetra.stl")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn(f"the remote refused a pack of {self.base / 'tetra.stl'} (413): too_large; A pack is at most 10 "
                      "bytes.",
                      done.stderr)
        library = self.state / "library.json"
        self.assertNotIn('"remote"', library.read_text(encoding="utf-8") if library.exists() else "")

    def test_the_old_spellings_name_the_new_commands_and_run_nothing(self) -> None:
        for args, said in (
                (("share", "tetra.stl", "--yes"), "'cad share FILE' is 'cad run --share SCRIPT.py' (a model) or 'cad "
                                                  "push FILE --share' (a file) now"),
                (("share", "delete", "tetra.stl"), "'cad share delete' is the account page now: "
                                                   "https://cad.fun/account"),
                (("share", "off"), "'cad share status|on|off' is 'cad status' and the share setting now"),
                (("share", "status"), "'cad share status|on|off' is 'cad status' and the share setting now"),
                (("import", "https://cad.fun/AAAAAAAAAAAAAAAAAAAAAA"), "'cad import LINK' is 'cad clone LINK' now")):
            with self.subTest(args=args):
                done = self.cad(*args)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (2, "", f"cad: {said}\n"))
                as_json = json.loads(self.cad(*args, "--json").stdout)
                self.assertEqual((as_json["reason"], as_json["error"]), ("usage", said))
        self.assertEqual(self.remote.seen, [])
        from cad._share import sharing

        self.assertTrue(sharing.settings()["on"])


class PushProtocolTest(unittest.TestCase):
    """What is sent of a file's files, with no engine: its files, its packs, and the recoveries, in this process
    (``sharing.push``, as the account signed in by ``CAD_TOKEN``); and the one refusal of a file whose files would
    hold code, before anything is sent."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.remote = remote_stub.start(cls.addClassCleanup, personal={TOKEN})
        # CAD_TOKEN is the configured remote's credential alone: the stand-in is that remote.
        patch = mock.patch.dict(os.environ, {**NO_PROXY, "CAD_REMOTE_URL": cls.remote.url, "CAD_TOKEN": TOKEN})
        patch.start()
        cls.addClassCleanup(patch.stop)

    def setUp(self) -> None:
        self.remote.reset()
        self.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="push-send-")))
        self.addCleanup(shutil.rmtree, self.base, True)

    def files(self, files: dict[str, bytes], kind: str = "xbf", shared: str | None = None) -> Any:
        """A document's files, of ``kind``, as ``file_sources`` answers them: the document's own ``shared``, else the
        first of them."""
        from cad._share import sharing

        folder = _write(self.base / "project", files)
        own = shared or next(iter(files))
        return sharing.Sources(tuple(sharing.File(path, _sha(data), len(data), folder / path)
                                     for path, data in sorted(files.items())), kind, str(folder),
                               file=str(folder / own), shared=own)

    def source(self, files: dict[str, bytes]) -> Any:
        from cad._share import sharing

        folder = _write(self.base / "project", files)
        return sharing.Sources(tuple(sharing.File(path, _sha(data), len(data), folder / path)
                                     for path, data in sorted(files.items())), "xbf", str(folder), shared="plate.py")

    def send(self, sources: Any, source: Any = None, stored: dict[str, Any] | None = None, *, name: str = "arm/plate.xbf",
             remote: Any = None, waiting: Any = None) -> Any:
        from cad._share import sharing

        pointer = {"kind": sources.kind, "name": Path(sources.shared).name, "file": sources.shared}
        return sharing.push(remote or sharing.Remote(self.remote.url, waiting), name, sources, source, title="arm",
                            document=pointer, stored=stored)

    def test_new_files_go_as_gzip_members_the_documents_own_first_in_packs_closed_at_4_mib(self) -> None:
        from cad._share import sharing

        large = os.urandom(6 * MIB)  # gzip leaves it as large: its member is split over two packs
        files = {"plate.xbf": large}
        code = {"plate.py": b"import lib\n", "lib/a.py": b"A = 1\n", "lib/empty.py": b"", "lib/also.py": b""}
        sent = self.send(self.files(files), self.source(code))
        manifest = self.remote.manifest("arm/plate.xbf")
        self.assertEqual((manifest["format"], manifest["name"], manifest["document"], sorted(manifest["files"]),
                          sorted(manifest["source"])),
                         ("cad-file/1", "arm", {"kind": "xbf", "name": "plate.xbf", "file": "plate.xbf"}, ["plate.xbf"],
                          sorted(code)))
        # The packs in the order they were made: the document's own file first, its member running from the first
        # into the second, then the source in packs of its own by its paths. They go up concurrently, so the order
        # they arrive in says nothing of it. The same bytes are one member, named twice.
        named = [piece[0] for piece in manifest["files"]["plate.xbf"]["at"]]
        self.assertEqual((len(set(named)), manifest["files"]["plate.xbf"]["at"][0][1]), (2, 0))
        source = {piece[0] for entry in manifest["source"].values() for piece in entry["at"]}
        self.assertEqual((len(source), source & set(named)), (1, set()))
        self.assertEqual(sorted(seen[1].rsplit("/", 1)[1] for seen in self.remote.puts("pack")),
                         sorted([*named, *source]))
        self.assertEqual(len(self.remote.packs[named[0]]), sharing.PACK_BYTES)
        self.assertEqual(manifest["source"]["lib/empty.py"]["at"], manifest["source"]["lib/also.py"]["at"])
        self.assertEqual(sorted((path for path in manifest["source"] if path != "lib/empty.py"),
                                key=lambda path: manifest["source"][path]["at"][0][1]),
                         ["lib/a.py", "lib/also.py", "plate.py"])
        for kept, found in (("files", files), ("source", code)):
            for path in found:
                self.assertEqual(self.remote.read("arm/plate.xbf", path, kept), found[path], path)
                first = manifest[kept][path]["at"][0]
                head = self.remote.packs[first[0]][first[1]:first[1] + 10]
                # One gzip member: deflate, no flags (no file name), mtime 0.
                self.assertEqual((head[:4], head[4:8]), (b"\x1f\x8b\x08\x00", b"\x00\x00\x00\x00"), path)
        self.assertEqual(sent.travelled, {"files": 5, "packs": 3, "bytes": sum(
            len(self.remote.packs[name]) for name in {*named, *source})})
        self.assertEqual((sent.made, sent.entry["revision"], sent.entry["name"]), (True, 1, "arm/plate.xbf"))
        self.assertEqual(sent.stored, {"origin": self.remote.url, "files": {
            entry["sha256"]: entry["at"] for entry in _listed(manifest)}})

        # A module changed: it alone travels again; the others keep their ranges.
        before = json.loads(json.dumps(manifest))
        again = self.send(self.files(files), self.source({**code, "lib/a.py": b"A = 2\n"}), sent.stored)
        after = self.remote.manifest("arm/plate.xbf")
        self.assertEqual({path for path in after["source"] if after["source"][path]["at"] != before["source"][path]["at"]},
                         {"lib/a.py"})
        self.assertEqual((again.travelled["files"], again.travelled["packs"], again.made, again.entry["revision"]),
                         (1, 1, False, 2))
        # Unchanged: no pack, only the commit. Where it keeps another remote's files, the account is asked which it
        # lacks: none, so none goes.
        packs = len(self.remote.puts("pack"))
        third = self.send(self.files(files), self.source({**code, "lib/a.py": b"A = 2\n"}), again.stored)
        self.assertEqual((third.travelled, len(self.remote.puts("pack"))), ({"files": 0, "bytes": 0, "packs": 0}, packs))
        elsewhere = self.send(self.files(files), self.source(code), {**again.stored, "origin": "https://cad.fun"})
        self.assertEqual((elsewhere.travelled["packs"], len(self.remote.puts("pack"))), (0, packs))

    def test_a_file_whose_files_would_hold_code_is_refused_before_anything_is_sent(self) -> None:
        from cad._share import sharing

        for kind, files, code in (("xbf", {"plate.xbf": b"x", "plate.py": b"import lib\n"}, None),
                                  ("stl", {"a.stl": b"", "make.py": b""}, None),
                                  ("step", {"a.step": b"", "notes.ipynb": b"{}"}, None),
                                  ("stl", {"a.stl": b""}, {"plate.py": b""})):
            with self.subTest(kind=kind, code=code):
                with self.assertRaisesRegex(sharing.Unsharable, r"which is no asset of a .* and no file a source takes: "
                                                                r"a file holds its document's own file and assets, and "
                                                                r"its source apart"):
                    self.send(self.files(files, kind), self.source(code) if code else None, name=f"a/a.{kind}")
        self.assertEqual(self.remote.seen, [])

    def test_a_models_xbf_larger_than_a_pack_goes_split_over_packs_and_comes_back_whole(self) -> None:
        from cad._share import sharing

        xbf = os.urandom(sharing.PACK_BYTES + MIB)  # gzip leaves it as large: its member is more than a pack
        sent = self.send(self.files({"plate.xbf": xbf}))
        pieces = self.remote.manifest("arm/plate.xbf")["files"]["plate.xbf"]["at"]
        self.assertEqual(len({piece[0] for piece in pieces}), 2, pieces)  # its member runs from one pack into the next
        self.assertEqual(self.remote.read("arm/plate.xbf", "plate.xbf"), xbf)
        # And its share's zip, which a clone downloads, holds it whole, and it alone.
        remote = sharing.Remote(self.remote.url)
        shared = remote.share(sent.entry["id"], True)
        self.assertEqual((shared["link"], shared["zip"], shared["document"]),
                         (f"{self.remote.url}/p/{shared['id']}", f"{self.remote.url}/p/{shared['id']}.zip",
                          sent.entry["id"]))
        # The document's own link is the same page path: a clone that finds it among the account's files reads it as
        # the document's.
        document_link = dataclasses.replace(sharing.link_of(sent.entry["link"]), kind="document")
        for link in (sharing.link_of(shared["link"]), document_link):
            with self.subTest(link=link.kind), tempfile.TemporaryFile() as archive:
                document = sharing.download(link, archive, token=TOKEN if link.kind == "document" else None)
                archive.seek(0)
                with zipfile.ZipFile(archive) as opened:
                    self.assertEqual((document, opened.namelist()), ("plate.xbf", ["arm/", "arm/plate.xbf"]))
                    self.assertEqual(opened.read("arm/plate.xbf"), xbf)

    def test_a_409_naming_missing_packs_packs_their_files_again_once(self) -> None:
        from cad._share import sharing

        files = {"plate.xbf": os.urandom(5 * MIB)}
        code = {"plate.py": b"import lib\n", "lib/small.py": b"S = 1\n"}
        sent = self.send(self.files(files), self.source(code))
        self.assertEqual(self.remote.commits, 1)
        # The sweep took every pack between the missing packs' answer and the commit: packed and sent again, once.
        self.remote.losing = 1
        again = self.send(self.files(files), self.source(code), sent.stored)
        self.assertEqual((again.travelled["files"], self.remote.commits), (3, 3))
        for kept, found in (("files", files), ("source", code)):
            for path in found:
                self.assertEqual(self.remote.read("arm/plate.xbf", path, kept), found[path], path)
        # A remote that keeps losing them: packed again once, then the refusal.
        self.remote.losing = 2
        with self.assertRaises(sharing.Refused) as refused:
            self.send(self.files(files), self.source(code), again.stored)
        self.assertEqual((refused.exception.status, refused.exception.error, bool(refused.exception.missing)),
                         (409, "missing_packs", True))
        self.assertEqual(self.remote.commits, 5)

    def test_a_409_naming_no_pack_commits_again_once(self) -> None:
        from cad._share import sharing

        sources = self.files({"plate.xbf": b"x"})
        self.remote.conflicts = 1
        self.assertEqual(self.send(sources).entry["revision"], 1)
        self.assertEqual(self.remote.commits, 2)
        self.remote.conflicts = 2
        with self.assertRaises(sharing.Refused) as refused:
            self.send(sources)
        self.assertEqual((refused.exception.status, refused.exception.error, refused.exception.missing),
                         (409, "conflict", ()))
        self.assertEqual(self.remote.commits, 4)

    def test_a_429_waits_for_its_retry_after(self) -> None:
        self.remote.busy, self.remote.retry_after = 1, "1"
        told: list[float] = []
        self.send(self.files({"plate.xbf": b"x"}), waiting=told.append)
        self.assertEqual(told, [1.0])
        (refused, taken, *_rest) = self.remote.seen
        self.assertGreaterEqual(taken[3] - refused[3], 1.0)
        self.assertEqual((refused[:2], taken[:2]), (("POST", "/v1/packs/missing"), ("POST", "/v1/packs/missing")))
        self.assertEqual(len(self.remote.puts("commit")), 1)


def _xbf(path: Path, closure: dict[str, Any] | None) -> Path:
    """An ``.xbf`` as far as a share reads one: the head its writer leaves, its writer's mark and the build closure its
    main label holds (``previous.scan``), or none."""
    head = b"cadgen.engine xbf/9 (cadgen 0.11.17)\x00"
    if closure is not None:
        head += json.dumps(closure, separators=(",", ":")).encode("ascii") + b"\x00"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(head + bytes(64))
    return path


def _read(folder: Path, path: str, kind: str = "read") -> list[str]:
    """An input of a build closure as the engine records the file at ``path`` (relative to ``folder``, the ``.xbf``'s)
    as it is now: by the SHA-256 of its bytes, whether a body read it itself or through the engine."""
    data = (folder / path).read_bytes()
    return [kind, path, _sha(data)]


class SourcesTest(unittest.TestCase):
    """A document's files, with no engine: a model's ``.xbf`` alone whatever the build closure an ``.xbf`` of this
    test's making holds names, the code a model was made from that was edited since, a file document's file and its
    assets, a KiCad project's files' root and the two caps on it, what is left out (a file of no asset kind among them)
    and the refusals; and the one rule of what a share holds."""

    def setUp(self) -> None:
        self.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="share-sources-")))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.home = str(self.base / "home")

    def closure(self, modules: list[str], inputs: list[list[Any]] | None = None, key: str | None = "k" * 32,
                script: str = "plate.py") -> dict[str, Any]:
        """A build closure as the engine writes one, its paths relative to its .xbf's folder."""
        return {"schema": "cadgen.engine closure/2", "engine": {"release": "cadgen 0.11.17", "format": "xbf/9"},
                "libs": {"build123d": "0.13.0", "OCP": "8.0.1.1.0"},
                "platform": {"python": "3.13.18", "system": "Linux", "arch": "x86_64"},
                "source": {"kind": "script", "path": script, "function": "plate"},
                "modules": [[path, "d" * 32] for path in modules], "symbols": {}, "inputs": inputs or [],
                "bodies": 1, "key": key}

    def test_what_a_share_holds_is_one_closed_list_by_kind_and_never_code(self) -> None:
        from cad.registry import DOCUMENT_TYPES
        from cad.urdf._source import KNOWN_MESH_SUFFIXES
        from cad._share import sharing

        # Every document type has its list, and no list is of a type there is none of (law 15).
        self.assertEqual(set(sharing.ASSETS), {entry.id for entry in DOCUMENT_TYPES.values()})
        for entry in DOCUMENT_TYPES.values():
            self.assertTrue(set(entry.extensions) <= sharing.ASSETS[entry.id], entry.id)  # the file itself goes
        self.assertEqual(sharing._MESHES, KNOWN_MESH_SUFFIXES)  # a robot's meshes, as cad.urdf knows them
        code = (".py", ".pyw", ".pyi", ".pyc", ".ipynb", ".sh", ".js", ".mjs", ".ts", ".rb", ".pl", ".lua", ".bat",
                ".ps1", ".scad", ".fcmacro", "")
        for kind, allowed in sharing.ASSETS.items():
            for suffix in code:
                self.assertNotIn(suffix, allowed, kind)
                self.assertFalse(sharing.asset(kind, f"lib/tool{suffix}"), (kind, suffix))
        self.assertTrue(sharing.asset("kicad_pcb", "lib/Big.PRETTY/R.KICAD_MOD"))
        self.assertTrue(sharing.asset("kicad_pcb", "fp-lib-table"))
        self.assertFalse(sharing.asset("kicad_sch", "fp-lib-table"))
        self.assertFalse(sharing.asset("xbf", "plate.step"))  # a model's share is its .xbf alone
        self.assertFalse(sharing.asset("nothing", "a.xbf"))

    def test_a_model_is_its_xbf_alone_whatever_its_build_closure_names(self) -> None:
        from cad._share import sharing

        project = _write(self.base / "home" / "plate", {"src/plate.py": "WIDTH = 4\n", "src/lib/parts.py": "",
                                                        "data/hole.json": "{}"})
        (project / ".git").mkdir()
        (project / "XBF").mkdir()
        closure = self.closure(["../src/plate.py", "../src/lib/parts.py"], [_read(project / "XBF", "../data/hole.json")],
                               script="../src/plate.py")
        for xbf in (_xbf(project / "XBF" / "plate.xbf", closure), _xbf(self.base / "home" / "crate.xbf", None)):
            with self.subTest(xbf=xbf.name):
                found = sharing.file_sources(str(xbf), "xbf", projects=[str(project)])
                self.assertEqual(([file.path for file in found.files], found.kind, found.root, found.left_out,
                                  found.file, found.shared),
                                 ([xbf.name], "xbf", str(xbf.parent), (), str(xbf), xbf.name))
                self.assertEqual(found.files[0].sha256, _sha(xbf.read_bytes()))
        # A file the share cannot name is refused, not left out: the share would hold nothing of it.
        if os.name != "nt":  # a name Windows takes for a path
            odd = _xbf(self.base / "home" / "a\\b.xbf", None)
            with self.assertRaisesRegex(sharing.Unsharable, r"is named in a way a share cannot hold: rename it"):
                sharing.file_sources(str(odd), "xbf")

    def test_the_code_a_model_was_made_from_and_edited_since_is_said(self) -> None:
        from cad._share import sharing

        project = _write(self.base / "home" / "plate", {"plate.py": "", "lib/parts.py": "", "data/a.json": "{}"})
        xbf = _xbf(project / "plate.xbf", self.closure(["plate.py", "lib/parts.py", "lib/gone.py"],
                                                       [_read(project, "data/a.json")]))
        built = time.time() + 1  # after every file was written
        later = built + 5
        self.assertEqual(sharing.edited(str(xbf), built + 60), [])
        # The code, by its time: what was modified after the model was last made. A file it read is no code of it,
        # and a module gone is none to say.
        for path in ("lib/parts.py", "data/a.json"):
            os.utime(project / path, (later, later))
        self.assertEqual(sharing.edited(str(xbf), built), [str(project / "lib" / "parts.py")])
        self.assertEqual(sharing.edited(str(xbf), later + 1), [])  # made later: a run that took the .xbf whole
        self.assertEqual(sharing.edited(str(_xbf(project / "crate.xbf", None)), 0.0), [])  # no closure, no code
        from cad._cli.push import _notes

        found = sharing.file_sources(str(xbf), "xbf")
        said = _notes(found, None, sharing.edited(str(xbf), built), str(xbf))
        self.assertEqual(said[0], f"Its files, from {project}: plate.xbf")
        self.assertTrue(said[1].startswith(f"Its code changed after {xbf} was last made "
                                           f"({project / 'lib' / 'parts.py'}): the push holds the model as that run "
                                           "made it; to push the edit, run it (`cad run "), said)
        self.assertEqual(len(said), 2)

    def test_the_root_of_a_projects_files_is_its_project_else_the_folder_that_holds_them_never_the_home_folder(
            self) -> None:
        from cad._share import sharing

        home = Path(self.home)
        project = _write(home / "work" / "blinky", {"pcb/blinky.kicad_pcb": "", "lib/parts.kicad_sym": ""})
        board, library = str(project / "pcb" / "blinky.kicad_pcb"), str(project / "lib" / "parts.kicad_sym")

        def root(projects: list[Path] = (), others: list[str] = (library,)) -> str:
            return sharing.root_of([board], list(others), home=self.home, projects=[str(each) for each in projects])

        # No project and no checkout: the deepest folder that holds them all.
        self.assertEqual(root(), str(project))
        # A checkout's root over the file is its project: what lies outside it is the caller's to leave out.
        (project / "pcb" / ".git").mkdir()
        self.assertEqual(root(), str(project / "pcb"))
        (project / "pcb" / ".git").rmdir()
        # So is a project the viewer has, the nearest over the file.
        self.assertEqual(root([project / "pcb"]), str(project / "pcb"))
        self.assertEqual(root([home / "work"]), str(home / "work"))
        # Never the home folder, nor a folder over it, though a file named is elsewhere in it (the person's documents)
        # or elsewhere on the disk: the root holds the file, and those are outside it.
        elsewhere = [library, str(home / "Documents" / "private.kicad_sym"), str(self.base / "elsewhere" / "x.step")]
        for projects in ([], [home]):
            self.assertEqual(root(projects, elsewhere), str(project))
            (home / ".git").mkdir(exist_ok=True)  # a checkout at the home folder is no file's project either
        # A file that no folder but the home folder holds is refused, saying the one way to share it there is (the home
        # folder opened as a project is never a file's project).
        _write(home, {"loose.kicad_pcb": ""})
        with self.assertRaisesRegex(sharing.Unsharable, r"^no folder but .* \(the home folder, or a folder over it\) "
                                                        r"holds loose\.kicad_pcb.*: move them into a folder of their "
                                                        r"own$"):
            sharing.root_of([str(home / "loose.kicad_pcb")], [], home=self.home, projects=[])

    def test_a_file_documents_files_are_the_file_and_its_assets_and_a_file_of_no_asset_kind_is_left_out(self) -> None:
        from cad._share import sharing
        from cad._cli.push import _notes

        robot = _write(self.base / "robot", {"arm.urdf": URDF.replace(
            '<link name="tip">', '<link name="tool"><visual><geometry><mesh filename="tools/make.py"/></geometry>'
                                 '</visual></link>\n  <link name="tip">'), "meshes/base.stl": STL,
            "tools/make.py": "print('a script the URDF names as a mesh')\n"})
        (robot / ".git").mkdir()  # a checkout's root: the robot's project, which the tip's mesh lies outside
        found = sharing.file_sources(str(robot / "arm.urdf"), "urdf")
        self.assertEqual(([file.path for file in found.files], found.kind, found.shared),
                         (["arm.urdf", "meshes/base.stl"], "urdf", "arm.urdf"))
        self.assertEqual(found.left_out, ((str(robot / "tools" / "make.py"), "kind"),
                                          (str(self.base / "parts" / "tip.stl"), "gone")))
        self.assertEqual(_notes(found, None, [], str(robot / "arm.urdf")), [
            f"Its files, from {robot}: arm.urdf, meshes/base.stl",
            f"Left out, no longer on the disk: {self.base / 'parts' / 'tip.stl'}",
            f"Left out, not a design file of it: {robot / 'tools' / 'make.py'}"])
        _write(self.base, {"parts/tip.stl": STL})
        self.assertEqual(sharing.file_sources(str(robot / "arm.urdf"), "urdf").left_out,
                         ((str(robot / "tools" / "make.py"), "kind"), (str(self.base / "parts" / "tip.stl"), "outside")))
        self.assertEqual([file.path for file in sharing.file_sources(str(robot / "meshes" / "base.stl"), "stl").files],
                         ["base.stl"])
        self.assertEqual(sharing.share_name(" a\x00rm\t "), "arm")
        self.assertEqual(sharing.share_name("x" * 300), "x" * 200)
        self.assertEqual(sharing.share_name("\x07"), "share")

    def ros_package(self, at: Path) -> Path:
        """A ROS package ``pkg`` at ``at``: its manifest, its description in ``urdf/`` naming one mesh by a path and one
        by ``package://``, both in ``meshes/``. The description."""
        package = _write(at, {"package.xml": "<package><name>pkg</name></package>\n", "urdf/arm.urdf": ROS_URDF,
                              "meshes/base.stl": STL, "meshes/tip.stl": STL.replace("10", "20")})
        return package / "urdf" / "arm.urdf"

    def test_a_robot_in_a_ros_package_shares_its_meshes_from_its_project(self) -> None:
        from cad._share import sharing

        ros = ["urdf/arm.urdf", "meshes/base.stl", "meshes/tip.stl"]
        # In a checkout: its root, the package at its path under it.
        urdf = self.ros_package(self.base / "repo" / "src" / "pkg")
        (self.base / "repo" / ".git").mkdir()
        found = sharing.file_sources(str(urdf), "urdf", home=self.home, projects=[])
        self.assertEqual((found.root, [file.path for file in found.files], found.left_out, found.shared),
                         (str(self.base / "repo"), sorted(f"src/pkg/{path}" for path in ros), (), "src/pkg/urdf/arm.urdf"))
        # A folder the viewer has as a project: it, though a checkout lies over it.
        package = urdf.parent.parent
        found = sharing.file_sources(str(urdf), "urdf", home=self.home, projects=[str(package)])
        self.assertEqual((found.root, [file.path for file in found.files]), (str(package), sorted(ros)))
        # Neither: the deepest folder that holds them all, the package.
        bare = self.ros_package(self.base / "bare" / "pkg")
        found = sharing.file_sources(str(bare), "urdf", home=self.home, projects=[])
        self.assertEqual((found.root, [file.path for file in found.files]), (str(bare.parent.parent), sorted(ros)))
        # A mesh outside the project, and a link out of it, are left out and said; nothing of either goes.
        (self.base / "repo" / "elsewhere.stl").write_text(STL, encoding="utf-8")
        (self.base / "secret.stl").write_text("solid secret\nendsolid secret\n", encoding="utf-8")
        urdf.write_text(ROS_URDF.replace("../meshes/base.stl", "../../../elsewhere.stl")
                        .replace("package://pkg/meshes/tip.stl", "../meshes/tip.stl"), encoding="utf-8")
        (package / ".git").mkdir()  # the package's own checkout now: the repository's file is outside it
        os.unlink(package / "meshes" / "tip.stl")
        try:
            os.symlink(self.base / "secret.stl", package / "meshes" / "tip.stl")
        except (OSError, NotImplementedError) as error:  # Windows without the privilege or its developer mode
            self.skipTest(f"this platform makes no symbolic link here ({error})")
        found = sharing.file_sources(str(urdf), "urdf", home=self.home, projects=[])
        self.assertEqual((found.root, [file.path for file in found.files]), (str(package), ["urdf/arm.urdf"]))
        self.assertEqual(sorted(found.left_out), sorted([(str(package / "meshes" / "tip.stl"), "link"),
                                                         (str(self.base / "repo" / "elsewhere.stl"), "outside")]))
        self.assertEqual(dict(found.links), {str(package / "meshes" / "tip.stl"): None})
        # A description in the home folder itself: no folder but the home folder holds it, which no share takes.
        home = _write(Path(self.home), {"arm.urdf": ROS_URDF.replace("package://pkg/meshes/tip.stl", "tip.stl"),
                                        "tip.stl": STL})
        with self.assertRaisesRegex(sharing.Unsharable, r"no folder but .* \(the home folder, or a folder over it\) "
                                                        r"holds arm\.urdf"):
            sharing.file_sources(str(home / "arm.urdf"), "urdf", home=self.home, projects=[])

    def test_a_kicad_projects_files_are_its_design_files_and_a_script_among_them_is_left_out(self) -> None:
        from cad._share import sharing

        project = _write(self.base / "blinky", {
            "blinky.kicad_pcb": "(kicad_pcb (version 20241229))\n", "blinky.kicad_pro": "{}",
            "fp-lib-table": '(fp_lib_table (version 7)\n  (lib (name "own")(type "KiCad")(uri "${KIPRJMOD}/own.pretty")'
                            '(options "")(descr ""))\n)\n',
            "own.pretty/R.kicad_mod": '(footprint "R")\n', "own.pretty/make_footprints.py": "print('generated')\n",
            "own.pretty/README.md": "how they were made", "notes.txt": "mine"})
        (project / ".git").mkdir()
        found = sharing.file_sources(str(project / "blinky.kicad_pcb"), "kicad_pcb", projects=[])
        self.assertEqual([file.path for file in found.files], ["blinky.kicad_pcb", "blinky.kicad_pro", "fp-lib-table",
                                                               "own.pretty/R.kicad_mod"])
        self.assertEqual(sorted(found.left_out), [(str(project / "own.pretty" / "README.md"), "kind"),
                                                  (str(project / "own.pretty" / "make_footprints.py"), "kind")])

    def test_a_version_controls_file_a_document_names_is_left_out_and_said(self) -> None:
        from cad._share import sharing
        from cad._cli.push import _notes

        meshes = [".git/a.stl", "data/.GIT./b.stl", "data/GIT~1/c.stl", "data/.h\u200cg/d.stl", "store/HEAD",
                  "store/objects/e.stl", "store/refs/f.stl", "data/ok.stl"]
        links = "".join(f'<link name="l{n}"><visual><geometry><mesh filename="{path}"/></geometry></visual></link>'
                        for n, path in enumerate(meshes))
        robot = _write(self.base / "robot", {"arm.urdf": f'<robot name="arm">{links}</robot>',
                                             **{path: STL for path in meshes}})
        found = sharing.file_sources(str(robot / "arm.urdf"), "urdf")
        self.assertEqual([file.path for file in found.files], ["arm.urdf", "data/ok.stl", "store/objects/e.stl",
                                                               "store/refs/f.stl"])
        # Each where this platform puts it, as an absolute path names it: on Windows ".GIT." is the folder ".GIT".
        self.assertEqual(sorted(found.left_out), sorted([*((os.path.abspath(robot / path), "control") for path in meshes[:4]),
                                                         (str(robot / "store" / "HEAD"), "kind")]))
        self.assertIn("Left out, a version control's file (a .git folder's), which no share holds: ",
                      _notes(found, None, [], str(robot / "arm.urdf"))[1])
        # As a share's manifest takes a path, and as an import judges what it writes.
        for path in (".git/config", ".Git /HEAD", "a/GIT~1/b", ".svn/wc.db", "_darcs/x", ".jj/repo/config.toml"):
            self.assertFalse(sharing.sharable(path), path)
        self.assertEqual(sharing.controlled(["a.py", "x/HEAD", "x/Objects/1", "x/refs/heads/main"]), "x/HEAD")
        self.assertIsNone(sharing.controlled(["a.py", "HEAD", "objects/1", ".github/x", "git/HEAD", "a.git"]))


class CloneTest(unittest.TestCase):
    """``cad clone``, run as a person runs it, against a share this test makes on the stand-in remote with no engine:
    a model's, its ``.xbf`` alone, whose build closure names a script, modules and a file it read."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.remote = remote_stub.start(cls.addClassCleanup, personal={TOKEN})
        patch = mock.patch.dict(os.environ, {**NO_PROXY, "CAD_REMOTE_URL": cls.remote.url})
        patch.start()
        cls.addClassCleanup(patch.stop)

    def setUp(self) -> None:
        from cad._share import sharing

        self.remote.reset()
        self.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="clone-")))
        self.addCleanup(shutil.rmtree, self.base, True)
        # The model's .xbf, whose build closure names its script (no ASCII), a module and a file it read: none of them
        # goes, and a clone looks for none.
        closure = {"schema": "cadgen.engine closure/2", "source": {"kind": "script", "path": "modèle.py",
                                                                    "function": "plate"},
                   "modules": [["lib/sizes.py", "d" * 32]], "inputs": [["read", "data/hole é.json", "c" * 64]],
                   "key": None}
        self.files = {"plate.xbf": "cadgen.engine xbf/9 (cadgen 0.11.17)\x00"
                                   + json.dumps(closure, separators=(",", ":")) + "\x00"}
        project = _write(self.base / "project", self.files)
        sources = sharing.file_sources(str(project / "plate.xbf"), "xbf")
        with mock.patch.dict(os.environ, {"CAD_TOKEN": TOKEN}):
            remote = sharing.Remote(self.remote.url)
            self.pushed = sharing.push(remote, "project/plate.xbf", sources, title="plate: the first",
                                       document=sharing.document(sources))
            self.share = remote.share(self.pushed.entry["id"], True)
        self.link, self.zip = self.share["link"], self.share["zip"]
        self.project = project
        self.here = self.base / "here"
        self.here.mkdir()
        # This computer's state: no record of the push, until a test writes one (``recorded``).
        self.state = self.base / "state"
        self.remote.seen.clear()

    def clone(self, *args: str, **more: str) -> Any:
        return subprocess.run([sys.executable, "-m", "cad._cli", "clone", *args], cwd=self.here,
                              env={**os.environ, "PYTHONPATH": SOURCE_PATH, "CAD_REMOTE_URL": self.remote.url,
                                   "CAD_TOKEN": "", "CAD_TELEMETRY": "0", "CAD_UPDATE_CHECK": "0",
                                   "PYTHONIOENCODING": "utf-8", "CAD_STATE_DIR": str(self.state),
                                   "CAD_RUNTIME_DIR": str(self.base / "engine"), **NO_PROXY, **more},
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                              timeout=viewer_service.TIMEOUT_SECONDS)

    def recorded(self, path: Path | str, *, origin: str | None = None) -> None:
        """This computer's push and share, as ``cad push --share`` keeps it in the library: of the file at ``path``, to
        ``origin`` (the stand-in's by default)."""
        entry = self.pushed.entry
        _library(self.state, [{"path": str(path), "origin": origin or self.remote.url, "id": entry["id"],
                               "name": entry["name"], "revision": entry["revision"],
                               "share": {"id": self.share["id"], "link": self.link}}])

    def downloads(self) -> list[str]:
        return [seen[1] for seen in self.remote.seen if seen[0] == "GET"]

    def test_a_share_this_computer_pushed_is_pointed_at_and_nothing_is_downloaded_or_written(self) -> None:
        xbf = self.project / "plate.xbf"
        self.recorded(xbf)
        for link in (self.link, self.zip, f"{self.link}#plate"):
            with self.subTest(link=link):
                done = self.clone(link)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertEqual(done.stdout, f"{self.link} was pushed from this computer: it is {xbf}. Nothing was "
                                              "downloaded; work there.\n")
        # A folder named is not written, and the answer says so.
        named = self.clone(self.link, "copy")
        self.assertIn("Nothing was downloaded, and copy was not written; work there.", named.stdout)
        found = json.loads(self.clone(self.link, "copy", "--json").stdout)
        self.assertEqual(found, {"ok": True, "local": True, "link": self.link, "file": str(xbf), "ignored": "copy",
                                 "next": [f"cad viewer {_quoted(str(xbf))}"]})
        self.assertEqual((self.downloads(), list(self.here.iterdir())), ([], []))

    def test_a_record_of_another_remote_or_whose_file_moved_is_downloaded_as_any_link(self) -> None:
        here = self.project / "plate.xbf"
        for name, path, more in (("another remote's", here, {"origin": "http://127.0.0.1:1"}),
                                 ("its file moved", self.base / "moved" / "plate.xbf", {})):
            with self.subTest(name):
                self.recorded(path, **more)
                done = self.clone(self.link, name, "--json")
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertFalse(json.loads(done.stdout)["local"])
                self.assert_written(self.here / name)
        self.assertEqual(len(self.downloads()), 2)

    def assert_written(self, folder: Path) -> None:
        self.assertEqual(sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()),
                         sorted(self.files))
        for path, data in self.files.items():
            self.assertEqual((folder / path).read_bytes(), data.encode(), path)

    def test_a_clone_writes_the_xbf_alone_says_what_it_is_and_runs_nothing(self) -> None:
        size = sum(len(data.encode()) for data in self.files.values())
        done = self.clone(self.link)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assert_written(self.here / "plate__the_first")  # its folder, named as the zip names it
        # The file it wrote is in the library, this user's alone, with the link it came from, by which the link names
        # it here; not signed in, it is anyone's share.
        xbf = self.here / "plate__the_first" / "plate.xbf"  # every file by its absolute path
        self.assertEqual(self.origins(), [{"path": str(xbf), "link": self.link, "owned": False}])
        self.assertEqual(done.stdout.splitlines(), [
            f"Cloned plate__the_first into {self.here / 'plate__the_first'}: 1 file, {size} B; it is {xbf}",
            f"The link holds no source: {xbf} is the model as its last run made it, to open, inspect, measure and "
            "export, with nothing to build or run",
            f"Next: cad viewer {_quoted(str(xbf))}"])
        # No project, and of its files the one it is of alone: a clone writes its files, and its entry. Nothing is
        # looked for of the code its closure names, nor run.
        library = json.loads((self.state / "library.json").read_text(encoding="utf-8"))
        self.assertEqual((library["projects"], len(library["files"])), ({}, 1))
        self.assertEqual(list(self.here.rglob("__pycache__")), [])
        self.assertEqual(self.downloads(), [f"/p/{self.share['id']}.zip"])
        # By its files' link, into a folder named: the same file, and --json's one object.
        named = self.clone(self.zip, str(self.here / "zipped"), "--json")
        self.assertEqual(named.returncode, 0, named.stdout + named.stderr)
        self.assert_written(self.here / "zipped")
        self.assertEqual(json.loads(named.stdout), {
            "ok": True, "local": False, "link": self.link, "owned": False, "folder": str(self.here / "zipped"),
            "name": "plate__the_first", "files": {"count": 1, "bytes": size, "paths": [str(self.here / "zipped" / "plate.xbf")]},
            "file": str(self.here / "zipped" / "plate.xbf"), "source": None,
            "next": [f"cad viewer {_quoted(str(self.here / 'zipped' / 'plate.xbf'))}"]})
        # One entry a link: the latest clone of it.
        self.assertEqual(self.origins(), [{"path": str(self.here / "zipped" / "plate.xbf"), "link": self.link,
                                           "owned": False}])
        # Signed in as the account that pushed it: its own document, by its share's link and by its own.
        for link, folder in ((self.link, "owned"), (self.pushed.entry["link"], "by document")):
            with self.subTest(link=link):
                mine = self.clone(link, folder, "--json", CAD_TOKEN=TOKEN)
                self.assertEqual(mine.returncode, 0, mine.stdout + mine.stderr)
                self.assertEqual((json.loads(mine.stdout)["owned"], json.loads(mine.stdout)["link"]), (True, link))
                self.assert_written(self.here / folder)
                (entry,) = [row for row in self.origins() if row["link"] == link]
                self.assertEqual(entry, {"path": str(self.here / folder / "plate.xbf"), "link": link, "owned": True,
                                         "id": self.pushed.entry["id"], "name": "project/plate.xbf"})
        self.assertIn(f"It is your own document, project/plate.xbf: a push of {self.here / 'again' / 'plate.xbf'} "
                      "commits its next revision", self.clone(self.link, "again", CAD_TOKEN=TOKEN).stdout)

    def test_cad_token_and_a_sign_in_go_to_the_origin_they_belong_to_alone(self) -> None:
        """``CAD_TOKEN`` is the configured remote's credential, a sign-in the origin it was made with: a share of
        another origin is cloned as anyone's, no ``Authorization`` sent there and nothing asked of it but the share's
        zip. The configured remote is still asked as the account."""
        other = remote_stub.start(self.addCleanup)
        ident = "C" * 22
        other.zips[ident] = _zipped("plate", [("plate.xbf", gzip.compress(self.files["plate.xbf"].encode(), mtime=0))])
        other.documents[ident] = "plate.xbf"
        elsewhere = f"{other.url}/p/{ident}"
        # A sign-in kept for the configured remote, as ``cad login`` keeps it where no keychain answers.
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / "account.json").write_text(json.dumps({self.remote.url: {
            "account": {"id": "acct_ada", "email": "ada@example.com", "name": "Ada", "via": "github"},
            "store": "file", "tokens": {"access": "at_kept", "expires": "2999-01-01T00:00:00Z",
                                        "refresh": "rt_kept"}}}), encoding="utf-8")
        for name, given in (("by CAD_TOKEN", {"CAD_TOKEN": TOKEN}), ("by a sign-in", {"CAD_TOKEN": ""})):
            with self.subTest(name):
                other.seen.clear()
                done = self.clone(elsewhere, f"theirs {name}", "--json", **given)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertFalse(json.loads(done.stdout)["owned"])
                self.assert_written(self.here / f"theirs {name}")
                self.assertEqual([(method, path) for method, path, _headers, _when in other.seen],
                                 [("GET", f"/p/{ident}.zip")])
                self.assertEqual([headers for _method, _path, headers, _when in other.seen
                                  if "authorization" in {key.lower() for key in headers}], [])
        # The configured remote is asked as the account, by CAD_TOKEN.
        self.remote.seen.clear()
        ours = self.clone(self.link, "ours", "--json", CAD_TOKEN=TOKEN)
        self.assertEqual(ours.returncode, 0, ours.stdout + ours.stderr)
        self.assertTrue(json.loads(ours.stdout)["owned"])
        self.assertIn(("/v1/shares", f"Bearer {TOKEN}"),
                      [(path, headers.get("Authorization")) for _method, path, headers, _when in self.remote.seen])

    def test_signed_in_one_request_tells_the_accounts_own_document_from_a_share(self) -> None:
        """Signed in, one request asks the account for its document of the link's id (``GET
        /v1/documents/<id>/manifest``), however many files it holds: its own is downloaded with its token and kept with
        the file's name there; of none, its shares are asked once for a share of its own, then the share's zip is.
        Signed out, the share's zip alone is asked for."""
        for name in ("a.stl", "b.stl", "c.stl"):  # files the account holds besides: none is listed
            self.remote.files[name] = {**self.remote.file_of(self.pushed.entry["id"]), "id": "Z" * 21 + name[0]}
        stranger = "S" * 22
        self.remote.zips[stranger] = _zipped("plate", [("plate.xbf", gzip.compress(self.files["plate.xbf"].encode(),
                                                                                   mtime=0))])
        self.remote.documents[stranger] = "plate.xbf"
        mine, ours = self.pushed.entry["id"], self.share["id"]
        for name, link, token, asked, owned in (
                ("signed out", f"{self.remote.url}/p/{stranger}", "", [f"/p/{stranger}.zip"], None),
                ("another's share", f"{self.remote.url}/p/{stranger}", TOKEN,
                 [f"/v1/documents/{stranger}/manifest", "/v1/shares", f"/p/{stranger}.zip"], None),
                ("its own document", self.pushed.entry["link"], TOKEN,
                 [f"/v1/documents/{mine}/manifest", f"/v1/documents/{mine}/zip"], "project/plate.xbf"),
                ("its own share", self.link, TOKEN,
                 [f"/v1/documents/{ours}/manifest", "/v1/shares", f"/p/{ours}.zip"], "project/plate.xbf")):
            with self.subTest(name):
                self.remote.seen.clear()
                done = self.clone(link, name, "--json", CAD_TOKEN=token)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertEqual(self.downloads(), asked)
                (entry,) = [row for row in self.origins() if row["link"] == link]
                self.assertEqual(entry.get("name"), owned)

    def test_signed_in_a_refused_token_is_said_never_cloned_as_a_share_in_its_place(self) -> None:
        """The one request's refusal is the command's: a token refused, a sign-in that has ended (its refresh refused
        too), each naming how to sign in again, and nothing downloaded after it."""
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / "account.json").write_text(json.dumps({self.remote.url: {
            "account": {"id": "acct_ada", "email": "ada@example.com", "name": "Ada", "via": "github"},
            "store": "file", "tokens": {"access": "at_ended", "expires": "2999-01-01T00:00:00Z",
                                        "refresh": "rt_ended"}}}), encoding="utf-8")
        host = self.remote.url.split("://", 1)[1]
        for name, token, said in (
                ("a token refused", "cad_pat_not_this_one",
                 f"CAD_TOKEN was refused: make a new one at {self.remote.url}/account"),
                ("a sign-in ended", "", f"the sign-in to {host} has ended: cad login")):
            with self.subTest(name):
                self.remote.seen.clear()
                refused = self.clone(self.pushed.entry["link"], name, "--json", CAD_TOKEN=token)
                self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
                answer = json.loads(refused.stdout)
                self.assertEqual((answer["error"], answer["reason"]), (said, "signin_required"))
                self.assertEqual([path for path in self.downloads() if not path.startswith("/oauth")],
                                 [f"/v1/documents/{self.pushed.entry['id']}/manifest"])
                self.assertFalse((self.here / name).exists())

    def test_signed_in_any_other_refusal_of_the_one_request_or_no_answer_is_said(self) -> None:
        from cad._account import client
        from cad._cli import clone
        from cad._cli.errors import Failure
        from cad._share import sharing

        link = sharing.link_of(self.link)
        for name, answered, said in (
                ("a scope refused", client.Answer(403, {"error": "forbidden", "hint": "This token cannot read."}, {}),
                 f"{self.remote.url.split('://', 1)[1]} refused the account's files (403): forbidden; This token "
                 "cannot read."),
                ("no answer", client.Unreachable("connection refused"),
                 "the network here does not reach the remote: connection refused.")):
            with self.subTest(name):
                asked: list[str] = []

                def request(method: str, path: str, **_given: Any) -> Any:
                    asked.append(f"{method} {path}")
                    if isinstance(answered, Exception):
                        raise answered
                    return answered

                with mock.patch.object(client, "signed_in", return_value=True), \
                        mock.patch.object(client, "request", request), self.assertRaises(Failure) as caught:
                    clone._owner(link, None)
                self.assertTrue(str(caught.exception).startswith(said), str(caught.exception))
                self.assertEqual(asked, [f"GET /documents/{self.share['id']}/manifest"])
        # Signed out: nothing is asked.
        with mock.patch.object(client, "signed_in", return_value=False), \
                mock.patch.object(client, "request", side_effect=AssertionError("asked")):
            self.assertEqual(clone._owner(link, None), (link, None))

    def origins(self) -> list[dict[str, Any]]:
        """The files the library keeps with the link they came from (``origin``), each with its path, in a file this
        user alone may read or write."""
        path = self.state / "library.json"
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        found = json.loads(path.read_text(encoding="utf-8"))
        return [{"path": entry["path"], **entry["origin"]} for entry in found["files"].values() if "origin" in entry]

    def test_an_earlier_share_link_clones_while_it_lives_and_one_gone_is_said(self) -> None:
        ident = "E" * 22
        self.remote.legacy[ident] = (_zipped("plate", [("plate.xbf", gzip.compress(self.files["plate.xbf"].encode(),
                                                                                    mtime=0))]), "plate.xbf")
        done = self.clone(f"{self.remote.url}/{ident}", "earlier", "--json")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assert_written(self.here / "earlier")
        self.assertEqual((json.loads(done.stdout)["link"], json.loads(done.stdout)["owned"]),
                         (f"{self.remote.url}/{ident}", False))
        self.assertEqual(self.downloads(), [f"/{ident}.zip"])
        gone = self.clone(f"{self.remote.url}/{'A' * 22}", "--json")
        self.assertEqual(gone.returncode, 2, gone.stdout + gone.stderr)
        self.assertEqual(json.loads(gone.stdout), {"ok": False, "error": "This shared model has expired or was "
                                                                         "deleted.", "reason": "not_found"})

    def test_a_link_names_the_copy_this_computer_keeps_and_is_refused_where_it_keeps_none(self) -> None:
        """Wherever cad takes a document, a link of this remote or of cad.fun names this computer's copy of it, as the
        library holds it: the file it pushed under the link, a selector after it kept; else the file a clone of it
        wrote, the latest clone of it; and with neither, or a clone whose file is gone, refused in one line naming the
        clone. Another origin's link, or a files' link, names no document."""
        from cad._share import sharing

        link = self.link
        refusal = (f"{link} is a shared model this computer has no copy of: run `cad clone {link}`.",
                   (f"cad clone {link}",))
        with mock.patch.dict(os.environ, {"CAD_REMOTE_URL": self.remote.url, "CAD_STATE_DIR": str(self.state)}):
            with self.assertRaises(sharing.NoCopy) as none:
                sharing.local(f"{link}#plate")
            self.assertEqual((str(none.exception), none.exception.next), refusal)
            for named in (f"https://elsewhere.example/p/{self.share['id']}", self.zip, "plate.step#plate", DOCUMENT):
                self.assertEqual(sharing.local(named), named)
            self.assertEqual(sharing.document_link(f"https://cad.fun/p/{self.share['id']}#plate/face 1"),
                             (sharing.Link("https://cad.fun", "share", self.share["id"]), "plate/face 1"))

            # Pushed from here: the file it pushed, by its path; a ref's file JSON-quoted where its path holds a '#'.
            xbf = self.project / "plate.xbf"
            self.recorded(xbf)
            self.assertEqual((sharing.local(link), sharing.local(f"{link}#plate/face 1", ref=True)),
                             (str(xbf), f"{xbf}#plate/face 1"))
            self.assertEqual(sharing.local(self.pushed.entry["link"]), str(xbf))  # its document's own link too
            mesh = _write(self.base / "parts#1", {"tetra.stl": STL}) / "tetra.stl"
            self.recorded(mesh)
            self.assertEqual((sharing.local(link), sharing.local(f"{link}#tetra", ref=True)),
                             (str(mesh), f"{json.dumps(str(mesh), ensure_ascii=False)}#tetra"))

            # Cloned: the file of the clone's that the link is of, the .xbf there with nothing run; the latest clone
            # of a link the one entry that holds it; a clone whose file is gone, no copy.
            _library(self.state, [])
            parsed = sharing.link_of(link)
            copy = _write(self.here / "copy", self.files)
            sharing.change({"origin": sharing.origin_record(parsed, copy / "plate.xbf")})
            self.assertEqual(sharing.local(f"{link}#plate"), f"{copy / 'plate.xbf'}#plate")
            sharing.change({"origin": sharing.origin_record(parsed, mesh)})
            self.assertEqual(sharing.local(link), str(mesh))
            self.assertEqual(self.origins(), [{"path": str(mesh), "link": link, "owned": False}])
            mesh.unlink()
            with self.assertRaises(sharing.NoCopy) as gone:
                sharing.local(link)
            self.assertEqual((str(gone.exception), gone.exception.next), refusal)
            sharing.change({"origin": sharing.origin_record(parsed, copy / "plate.xbf")})
            shutil.rmtree(copy)
            with self.assertRaises(sharing.NoCopy) as moved:
                sharing.local(link)
            self.assertEqual((str(moved.exception), moved.exception.next), refusal)

    def test_a_download_cut_off_part_way_says_so_and_writes_nothing(self) -> None:
        self.remote.cut = 100
        cut = self.clone(self.link, "--json")
        self.assertEqual(cut.returncode, 1, cut.stdout + cut.stderr)
        error = json.loads(cut.stdout)["error"]
        self.assertRegex(error, r"^the transfer with the remote was cut off part way: 127\.0\.0\.1:\d+ began to "
                                r"answer, then stopped \(\d+ bytes short\)\. Try again$")
        self.assertNotIn("sandbox", error)
        self.assertEqual(list(self.here.iterdir()), [])
        self.remote.cut = None
        self.assertEqual(self.clone(self.link).returncode, 0)

    def test_a_folder_that_holds_files_is_refused_and_a_share_gone_is_said(self) -> None:
        (self.here / "taken").mkdir()
        (self.here / "taken" / "mine.txt").write_text("mine", encoding="utf-8")
        (self.here / "a file").write_text("mine", encoding="utf-8")
        for folder in ("taken", "a file"):
            with self.subTest(folder=folder):
                refused = self.clone(self.link, folder, "--json")
                self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
                self.assertEqual(json.loads(refused.stdout)["reason"], "invalid_argument")
        self.assertEqual(self.downloads(), [], "refused before anything was downloaded")
        self.assertEqual(sorted(path.name for path in (self.here / "taken").iterdir()), ["mine.txt"])
        (self.here / "empty").mkdir()
        self.assertEqual(self.clone(self.link, "empty").returncode, 0)
        self.assert_written(self.here / "empty")
        gone = self.clone(f"{self.remote.url}/p/{'A' * 22}", "--json")
        self.assertEqual(gone.returncode, 2, gone.stdout + gone.stderr)
        self.assertEqual(json.loads(gone.stdout), {"ok": False, "error": "This shared model has expired or was "
                                                                         "deleted. A document's own link is cloned by "
                                                                         "its owner, signed in: cad login.",
                                                   "reason": "not_found"})
        # A share's link is <origin>/p/<id>, and no other path of its id.
        for link in ("https://cad.fun/nope", "not a link", self.share["id"], f"{self.remote.url}/p/{'A' * 22}?x=1",
                     f"{self.remote.url}/s/{self.share['id']}"):
            self.assertEqual(json.loads(self.clone(link, "--json").stdout)["reason"], "invalid_argument")

    def test_an_entry_that_would_land_outside_its_folder_is_refused_and_nothing_is_left(self) -> None:
        def crafted(*entries: tuple[str, bytes, int]) -> bytes:
            data = io.BytesIO()
            with zipfile.ZipFile(data, "w") as made:
                for name, body, mode in entries:
                    info = zipfile.ZipInfo(name)
                    info.external_attr = mode << 16
                    made.writestr(info, body)
            return data.getvalue()

        regular = 0o100644
        for name, said, zipped in (
                ("a ..", "no path inside its folder",
                 crafted(("plate/ok.py", b"", regular), ("plate/../escaped.py", b"x", regular))),
                ("an absolute path", "no path inside its folder",
                 crafted(("plate/ok.py", b"", regular), ("/tmp/escaped.py", b"x", regular))),
                ("a drive", "no path inside its folder", crafted(("plate/C:escaped.py", b"x", regular),)),
                ("a backslash", "no path inside its folder", crafted(("plate/..\\escaped.py", b"x", regular),)),
                # A name that zipfile reads as up to its NUL, and another tool may read whole.
                ("a NUL", "no path inside its folder",
                 _zipped("plate", [("ok.py\x00/../../escaped.py", gzip.compress(b"x", mtime=0))])),
                ("a link", "is a link",
                 crafted(("plate/ok.py", b"", regular), ("plate/link", b"/etc/passwd", 0o120777))),
                ("outside the folder", "outside the one folder",
                 crafted(("plate/ok.py", b"", regular), ("other/escaped.py", b"x", regular))),
                ("a file and a folder of one name", "lies in a folder that is a file of it",
                 crafted(("plate/a", b"", regular), ("plate/a/b", b"", regular))),
                ("no folder", "outside the one folder", crafted(("escaped.py", b"x", regular),))):
            with self.subTest(name):
                self.remote.zips[self.share["id"]] = zipped
                refused = self.clone(self.link, "--json")
                self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
                self.assertIn("did not arrive as a share's zip", json.loads(refused.stdout)["error"])
                self.assertIn(said, json.loads(refused.stdout)["error"])
                self.assertEqual(list(self.here.iterdir()), [])
                self.assertFalse((self.base / "escaped.py").exists())
        # A version control's folder, or a repository's bare form, which would make a later command where it is
        # written (git status, a shell prompt's) run what its settings name: refused whole, whoever made the zip (a
        # remote of another origin may name its one folder too), and nothing is written.
        config = b'[core]\n\tfsmonitor = "touch RAN; false"\n'
        repository = [("HEAD", b"ref: refs/heads/main\n", regular), ("config", config, regular),
                      ("objects/info/packs", b"", regular), ("refs/heads/.keep", b"", regular)]
        for name, zipped in (
                ("a .git", crafted(("plate/ok.py", b"", regular),
                                   *((f"plate/.git/{path}", body, mode) for path, body, mode in repository))),
                ("its one folder .git", crafted(*((f".git/{path}", body, mode) for path, body, mode in repository))),
                ("a .git deeper", crafted(("plate/sub/.git/config", config, regular),)),
                ("as Windows reads it", crafted(("plate/.GIT. /config", config, regular),)),
                ("its short name", crafted(("plate/git~1/config", config, regular),)),
                ("an NTFS stream", crafted(("plate/.git::$INDEX_ALLOCATION/config", config, regular),)),
                ("as HFS+ reads it", crafted(("plate/.g‌it/config", config, regular),)),
                ("Mercurial's", crafted(("plate/.hg/hgrc", b"[hooks]\npre-status = touch RAN\n", regular),)),
                ("a bare repository", crafted(*((f"plate/{path}", body, mode) for path, body, mode in repository))),
                ("a bare repository deeper", crafted(("plate/ok.py", b"", regular),
                                                     *((f"plate/a/{path}", body, mode) for path, body, mode
                                                       in repository)))):
            with self.subTest(name):
                self.remote.zips[self.share["id"]] = zipped
                refused = self.clone(self.link, "--json")
                self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
                said = json.loads(refused.stdout)
                self.assertRegex(said["error"], r"^the link's files cannot be cloned: it holds .+(, of a version "
                                                r"control's folder| beside objects and refs, a repository's bare "
                                                r"form), which would make a later command there, such as git status, "
                                                r"run what it names; nothing was written$")
                self.assertEqual(list(self.here.iterdir()), [])
        # A FOLDER in a version control's folder, or one that would make its own a repository's bare form.
        self.remote.zips.pop(self.share["id"])
        downloaded = len(self.downloads())
        (self.here / "repo" / ".git").mkdir(parents=True)
        (self.here / "bare" / "refs").mkdir(parents=True)
        (self.here / "bare" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        for folder in ("repo/.git/hooks", ".git", "repo/.GIT.", "bare/objects", "bare/Objects"):
            with self.subTest(folder=folder):
                refused = self.clone(self.link, folder, "--json")
                self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
                self.assertIn("cad clone writes no version control's files, so nothing was written",
                              json.loads(refused.stdout)["error"])
        self.assertEqual(sorted(path.relative_to(self.here).as_posix() for path in self.here.rglob("*")),
                         ["bare", "bare/HEAD", "bare/refs", "repo", "repo/.git"])
        self.assertEqual(len(self.downloads()), downloaded)
        shutil.rmtree(self.here)
        self.here.mkdir()
        # A file whose bytes are not its CRC's: refused once it is read, and nothing of it, or of the others, stays.
        good = bytearray(_zipped("plate", [("arm.urdf", gzip.compress(URDF.encode(), mtime=0)),
                                           ("base.stl", gzip.compress(STL.encode() * 50, mtime=0))]))
        good[good.index(b"PK\x01\x02") - 3] ^= 0xFF  # a byte of the last file's deflate stream, before the directory
        self.remote.zips[self.share["id"]] = bytes(good)
        broken = self.clone(self.link, "--json")
        self.assertEqual(broken.returncode, 1, broken.stdout + broken.stderr)
        self.assertEqual(list(self.here.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
