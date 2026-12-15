"""``cad push``, ``cad clone``, ``cad list --remote`` and ``cad delete LINK``, the client's half of the account's
documents on the remote, run against the hosted service's own code in this process (``remote_service``: its API
behind one local server, the store its signed links name behind another, at another origin) and an engine of this
file's own that builds a model.

What it holds the commands to: a push commits the file to the account as its path under its project, a push again its
next version, sending only the files the account lacks (none, for a file unchanged); the library keeps what the file
is on the remote; the first share is refused, naming ``--yes`` and what goes, and ``--yes`` shares and records the
agreement; a shared document's link is its own, a later push changes what it shows, and so a push to a document shared
already is held to the same yes; the share setting off refuses every share, ``--yes`` or not, and ``cad status`` says
it; a push needs a sign-in and names ``cad login``, before anything is uploaded; a model's script, a folder, a robot
description and a KiCad file are refused; a STEP's and a DXF's file itself goes; a model's source goes by default and
``--no-source`` leaves it out; a clone of the account's own document pushes to that document, any other to a name of
its own; a connection refused, or refused by something that is not the remote, said in one line; the remote's refusal
said with its hint. Assets only, never code among a document's files: a model is its ``.xbf`` alone, though its
closure names its script, its modules and what it read, and a model edited since its last build goes as that build
made it, said. With no engine: a document's files, their root and the two caps on it, what is left out; what is sent,
each file by a signed link with the headers it was signed with and no bearer, one upload for identical bytes, the
document's own file first in the commit, a ``409`` naming missing bytes uploading them again once, a conflict
committing again once, a link whose time ran out asked for again, and a 429 waited out; and ``cad clone``: the files
written as the document's read lists them, each by the redirect its file route answers, followed with no bearer, a
model's ``.xbf`` alone, the file it is of and the step that shows it said, nothing run, a folder that holds files
refused, a document gone said, every name refused that would land outside its folder, a file that arrives as other
bytes writing nothing, the file kept in the library with the link it came from, and a link of another origin cloned
with none of the account's credentials sent there. A link is on the remote, on the computer that pushed its
document and on one that cloned it too: what works on a file of this computer's refuses it, naming the clone
(``test_remote_work.py`` holds the verbs that run there). ``cad list --remote`` prints the account's home as the
local list prints this computer's, and ``cad delete LINK`` deletes the account's document once it has a yes, and
drops this computer's record of the push. The fixtures are made in a temporary folder.
"""

from __future__ import annotations

import hashlib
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest import mock

from tests.python.packages.cad import remote_service
from tests.python.support import viewer_service
from tests.python.support.paths import SOURCE_PATH, add_sources

add_sources()

ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
# A document's id that names none, in the links a test makes.
NOBODY = "1024a2f2-2b65-4151-8299-282973f2a9fc"
HASH = re.compile(r"[0-9a-f]{64}")
NO_PROXY = {"NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}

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



class PushTest(unittest.TestCase):
    """The commands, run as a person runs them, with an engine and a state and cache of this file's own, against the
    service, signed in by ``CAD_TOKEN``: each test as an account of its own."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.given = viewer_service.isolate(cls.addClassCleanup)  # an engine, a state and a cache of this file's own
        cls.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="push-")))
        cls.addClassCleanup(shutil.rmtree, cls.base, True)
        cls.remote = remote_service.start(cls.addClassCleanup)
        patch = mock.patch.dict(os.environ, NO_PROXY)
        patch.start()
        cls.addClassCleanup(patch.stop)
        (cls.base / "other.stl").write_bytes(STL.replace("tetra", "other").encode())
        (cls.base / "parts").mkdir()
        cls.state = Path(cls.given["CAD_STATE_DIR"])
        cls.name = f"{cls.base.name}/tetra.stl"  # tetra.stl's name in the account: its path under its folder
        cls.accounts = 0

    def setUp(self) -> None:
        from cad._state.settings import write_section

        (self.base / "tetra.stl").write_bytes(STL.encode())  # bytes: Windows writes text with \r\n
        (self.state / "library.json").unlink(missing_ok=True)
        write_section("share", None, path=self.state / "settings.json")
        type(self).accounts += 1
        self.account, self.token = self.remote.account(f"ada{self.accounts}")
        self.remote.clear()
        self.host = self.remote.url.split("//", 1)[1]

    def env(self, **more: str) -> dict[str, str]:
        return {**os.environ, "PYTHONPATH": SOURCE_PATH, "CAD_REMOTE_URL": self.remote.url, "CAD_TOKEN": self.token,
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

    def storage(self) -> list[tuple[str, str]]:
        """The requests of the account's documents and of the store seen: none for a command refused before it
        pushes."""
        return [seen for seen in self.remote.paths() if seen[1].startswith("/api")] + self.remote.paths("store")

    def read(self, ident: str, token: str | None = "") -> dict[str, Any]:
        """The document's read: its owner's, or with ``token`` None anyone's."""
        return self.remote.read(ident, self.token if token == "" else token)

    def bytes_of(self, read: dict[str, Any], name: str, kept: str = "files") -> bytes:
        """The bytes the store holds of the file ``name`` a read lists."""
        (entry,) = [entry for entry in read[kept] if entry["name"] == name]
        data = self.remote.blob(entry["version"])
        self.assertEqual((len(data), _sha(data)), (entry["size"], entry["version"]))
        return data

    def elsewhere(self) -> dict[str, str]:
        """Another computer's state, cache and engine folders: no viewer service runs there, so a clone's record is
        kept by the command, and none of this computer's pushes is in its library."""
        other = Path(tempfile.mkdtemp(prefix="elsewhere-", dir=self.base))
        return {"CAD_STATE_DIR": str(other / "state"), "CAD_CACHE_DIR": str(other / "cache"),
                "CAD_RUNTIME_DIR": str(other / "engine")}

    def unplaced(self, read: dict[str, Any]) -> None:
        """The document names no place of this computer's -- no folder of it, and not the id this computer names the
        file by, a digest of its path that anyone could test guesses against -- in its read."""
        from cad._engine.ids import file_id

        said = json.dumps(read)
        self.assertNotIn(str(self.base), said)
        self.assertNotIn(file_id(self.base / read["files"][0]["name"]), said)
        self.assertTrue(ID.fullmatch(read["id"]))

    # --- a push ---------------------------------------------------------------------------------------------------

    def test_a_push_commits_the_document_and_again_its_next_version_sending_only_what_the_account_lacks(self) -> None:
        done = self.cad("push", "tetra.stl")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        tetra = re.escape(str(self.base / "tetra.stl"))  # given relative, named absolute
        self.assertRegex(lines[0], rf"^Pushed {tetra} to {re.escape(self.host)} as {re.escape(self.name)} \(a new "
                                   r"document\): the file itself; 1 file, [\d.]+ (B|KiB) uploaded\.$")
        self.assertEqual(lines[1], f"Its files, from {self.base}: tetra.stl")
        (row,) = self.remote.documents(self.account)
        link = f"{self.remote.url}/p/{row['id']}"
        self.assertEqual(lines[2:], [f"Link: {link}   (only you, signed in)"])
        # The document: the file itself, its own, which is all a page reads. Nothing derived of it; not shared, so
        # no one else reads it.
        read = self.read(row["id"])
        self.assertEqual((read["kind"], read["name"], read["location"], read["shared"],
                          [entry["name"] for entry in read["files"]], read.get("source")),
                         ("stl", "tetra.stl", self.name, False, ["tetra.stl"], None))
        self.assertEqual(self.bytes_of(read, "tetra.stl"), STL.encode())
        self.assertEqual(self.read(row["id"], None), {"status": 401})
        self.unplaced(read)
        # What went: one ask of what the account holds, the file's bytes by its link, one commit.
        self.assertEqual([seen for seen in self.remote.paths() if seen[1].startswith("/api")],
                         [("POST", "/api/uploads"), ("POST", "/api/documents")])
        self.assertEqual([method for method, _path in self.remote.paths("store")], ["PUT"])
        # The library keeps what the file is on the remote, in its entry, and nothing else of a push is kept.
        self.assertEqual(self.entry(self.base / "tetra.stl")["remote"],
                         {self.remote.url: {"id": row["id"], "name": self.name, "version": read["version"]}})
        self.assertFalse((Path(self.given["CAD_CACHE_DIR"]) / "documents").exists())
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE((self.state / "library.json").stat().st_mode), 0o600)

        # Again: the same document, unchanged, and nothing travels.
        again = self.push()
        self.assertEqual((again["link"], again["id"], again["name"], again["version"], again["made"], again["changed"]),
                         (link, row["id"], self.name, read["version"], False, False))
        self.assertEqual(again["sent"], {"what": "the file itself", "files": 0, "bytes": 0})
        self.assertEqual(len(self.remote.paths("store")), 1)
        unchanged = self.cad("push", "tetra.stl").stdout.splitlines()
        self.assertRegex(unchanged[0], r"\(unchanged\): the file itself; nothing uploaded, the account holds every "
                                       r"file of it\.$")

        # An edit of the file: its next version, its new bytes travel; nothing else.
        (self.base / "tetra.stl").write_bytes(STL.replace("vertex 10 0 0", "vertex 12 0 0").encode())
        edited = self.cad("push", "tetra.stl")
        self.assertEqual(edited.returncode, 0, edited.stdout + edited.stderr)
        self.assertRegex(edited.stdout.splitlines()[0], r"\(its next version\): the file itself; 1 file, [\d.]+ "
                                                        r"(B|KiB) uploaded\.$")
        now = self.read(row["id"])
        self.assertIn("vertex 12 0 0", self.bytes_of(now, "tetra.stl").decode())
        self.assertNotEqual(now["version"], read["version"])
        self.assertEqual(len(self.remote.documents(self.account)), 1)

        # Its document's id names no file: refused as any word that is none is. Where this computer forgot the push
        # (another computer, a library lost), the account has the document of that name still: its next version.
        from cad._engine.ids import file_id

        for word in (file_id(self.base / "tetra.stl"), "tetra"):
            bare = self.cad("push", word, "--json")
            self.assertEqual(bare.returncode, 2, bare.stdout + bare.stderr)
            self.assertEqual(json.loads(bare.stdout)["error"], f"no such file: {word}")
        (self.state / "library.json").unlink()
        forgot = self.push()
        self.assertEqual((forgot["id"], forgot["made"], forgot["changed"], forgot["sent"]["files"]),
                         (row["id"], False, None, 0))

    def test_the_json_answers_shape(self) -> None:
        found = self.push()
        self.assertEqual(set(found), {"path", "name", "id", "version", "link", "made", "changed", "shared", "sent",
                                      "files", "left_out", "source", "edited", "kept"})
        (row,) = self.remote.documents(self.account)
        self.assertEqual((found["path"], found["link"], found["shared"], found["source"], found["kept"], found["made"],
                          found["changed"]),
                         (str(self.base / "tetra.stl"), f"{self.remote.url}/p/{row['id']}", False, None, True, True,
                          True))
        self.assertEqual(found["sent"], {"what": "the file itself", "files": 1, "bytes": len(STL)})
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
                     "each later push of the file changes what anyone with the link sees, for as long as it is shared",
                     "anyone with the link can open it and download what goes, with no sign-in",
                     "until the person stops sharing it or deletes it", "Ask the person"):
            self.assertIn(said, words)
        self.assertNotIn("Its code does not go", words)  # a model's line alone
        self.assertEqual(self.storage(), [])
        # As its help says: the first share never asks, and is refused without --yes, wherever it runs.
        self.assertIn("never asks, and without it is refused", " ".join(self.cad("push", "--help").stdout.split()))
        as_json = json.loads(self.cad("push", "tetra.stl", "--share", "--json").stdout)
        self.assertEqual((as_json["ok"], as_json["reason"], as_json["userActionRequired"], as_json["next"]),
                         (False, "confirmation_required", True, ["cad push tetra.stl --share --json --yes"]))
        self.assertEqual(self.storage(), [])

        done = self.cad("push", "tetra.stl", "--share", "--yes")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        (row,) = self.remote.documents(self.account)
        link = f"{self.remote.url}/p/{row['id']}"
        self.assertEqual(done.stdout.splitlines()[2:],
                         [f"Link: {link}   (shared: anyone with the link opens and downloads it)"])
        # Shared is a flag on the document: its link is its own, and anyone reads it now, with no sign-in.
        anyone = self.read(row["id"], None)
        self.assertEqual(([entry["name"] for entry in anyone["files"]], "location" in anyone), (["tetra.stl"], False))
        self.assertTrue(self.read(row["id"])["shared"])
        self.assertNotIn("share", self.entry(self.base / "tetra.stl")["remote"][self.remote.url])
        # Agreed once: another file needs no --yes.
        again = self.cad("push", "other.stl", "--share")
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertEqual(sorted(row["shared"] for row in self.remote.documents(self.account)), [True, True])
        # A later push, --share or not, changes what anyone with the link sees, and leaves it shared.
        (self.base / "tetra.stl").write_bytes(STL.replace("vertex 10 0 0", "vertex 12 0 0").encode())
        moved = self.push()
        self.assertEqual((moved["link"], moved["shared"], moved["changed"]), (link, True, True))
        self.assertEqual(self.read(row["id"], None)["version"], moved["version"])

    def test_a_push_to_a_document_shared_already_is_a_share_and_is_held_to_the_same_yes(self) -> None:
        from cad._share import sharing
        from cad._state.settings import write_section

        link = self.shared()["link"]
        write_section("share", None, path=self.state / "settings.json")  # as on a computer that never agreed
        (self.base / "tetra.stl").write_bytes(STL.replace("vertex 10 0 0", "vertex 12 0 0").encode())
        self.remote.clear()
        refused = self.cad("push", "tetra.stl", "--json")
        said = json.loads(refused.stdout)
        self.assertEqual((refused.returncode, said["reason"], said["next"]),
                         (2, "confirmation_required", ["cad push tetra.stl --json --yes"]))
        self.assertIn(f"{self.base / 'tetra.stl'} is shared already, so a push changes what anyone with the link sees",
                      said["error"])
        # Read, and nothing sent: no upload, no commit.
        self.assertEqual(self.storage(), [("GET", f"/api/documents/{link.rsplit('/', 1)[1]}")])
        sharing.change({"set": "off"})
        off = json.loads(self.cad("push", "tetra.stl", "--yes", "--json").stdout)
        self.assertEqual(off["reason"], "declined")
        self.assertIn("sharing is off on this computer, so nothing was uploaded", off["error"])
        self.assertIn("or stops sharing the document on its page", off["error"])
        sharing.change({"set": "on"})
        agreed = self.push("--yes")
        self.assertEqual((agreed["link"], agreed["shared"], agreed["changed"]), (link, True, True))
        self.assertTrue(sharing.settings()["agreed"])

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
        self.assertFalse(self.push()["shared"])  # a push alone shares nothing: the setting holds it not
        sharing.change({"set": "on"})
        self.assertTrue(self.shared()["shared"])
        self.assertEqual(json.loads(self.cad("status", "--json").stdout)["sharing"], {"on": True, "agreed": True})

    def test_the_viewer_service_keeps_a_change_asked_with_the_words_of_its_request(self) -> None:
        # A Windows client sends its token in each request: the service's change is the rest, as this process's is.
        from cad._share import sharing

        self.assertEqual(sharing.answer({"op": "share", "token": "t", "set": "sideways"}),
                         {"failed": "sharing is set on or off"})
        self.assertEqual(sharing.answer({"op": "share", "token": "t", "set": "off"})["ok"], True)
        self.assertEqual(sharing.settings()["on"], False)
        self.assertEqual(sharing.answer({"op": "share", "set": "on", "agree": True}),
                         {"failed": "a change of what sharing keeps is one of set, agree, remote, origin or forget"})
        self.assertEqual(sharing.answer({"op": "share", "remote": {"path": "/a.stl", "origin": "https://cad.fun",
                                                                   "id": "A" * 22, "name": "a.stl", "revision": 1}}),
                         {"failed": "not a push's record"})  # an earlier protocol's: no document's id, no version

    def test_a_push_needs_a_sign_in_and_names_cad_login_before_anything_goes(self) -> None:
        for args in (("tetra.stl",), ("tetra.stl", "--share", "--yes")):
            with self.subTest(args=args):
                refused = self.cad("push", *args, "--json", CAD_TOKEN="")
                self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
                said = json.loads(refused.stdout)
                self.assertEqual(said["reason"], "signin_required")
                self.assertIn("cad login", said["error"])
        self.assertEqual(self.remote.seen, [])
        # The yes was not kept: nothing was shared, and none is agreed to.
        from cad._share import sharing

        self.assertFalse(sharing.settings()["agreed"])

    # --- what is refused -----------------------------------------------------------------------------------------

    def test_what_stays_on_this_computer_and_what_is_no_file_are_refused(self) -> None:
        _write(self.base, {"plate.py": PLATE, "arm.urdf": URDF, "board.kicad_pcb": "(kicad_pcb (version 20241229))\n",
                           "ball.gsl": "@scene(24)\nreturn sphere(8);\n", "notes.json": "{}\n"})
        for target, said, reason in (
                ("parts", "is a folder: push one of its files", "wrong_type"),
                ("notes.json", "notes.json is no CAD file: cad push takes a model (.xbf), a STEP (.step, .stp), an STL "
                               "(.stl), a 3MF (.3mf), a GLB (.glb) or a DXF (.dxf)", "wrong_type"),
                ("nothere.stl", "no such file: nothere.stl", "not_found"),
                ("plate.py", "plate.py is a model's script, not a CAD file: build the model (`cad build "
                             "plate.py::MODEL`), then push the .xbf that writes", "wrong_type"),
                ("plate.py::plate", "build the model (`cad build plate.py::plate`), then push", "wrong_type"),
                ("arm.urdf", "arm.urdf is a URDF, which stays on this computer: the remote keeps a model (.xbf), a "
                             "STEP (.step, .stp), an STL (.stl), a 3MF (.3mf), a GLB (.glb) and a DXF (.dxf)",
                 "wrong_type"),
                ("board.kicad_pcb", "board.kicad_pcb is a KiCad board, which stays on this computer", "wrong_type"),
                # A GSL model's field and mesh are omega-core's, which the remote does not run.
                ("ball.gsl", "ball.gsl is a GSL model, which stays on this computer", "wrong_type")):
            with self.subTest(target=target):
                done = self.cad("push", target, "--json")
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                found = json.loads(done.stdout)
                self.assertEqual(found["reason"], reason)
                self.assertIn(said, found["error"])
                self.assertNotIn("\n", found["error"])
                self.assertNotIn("--share", found["error"])
        for args, said in ((("tetra.stl", "other.stl", "--name", "a.stl"), "--name names one FILE's file"),
                           (("tetra.stl", "--name", "parts/tetra.step"), "a stl file's name ends in .stl"),
                           (("tetra.stl", "--name", "../tetra.stl"), "no name a document of the account takes")):
            with self.subTest(args=args):
                done = self.cad("push", *args)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertIn(said, done.stderr)
        self.assertEqual(self.storage(), [])

    # --- a file's own -------------------------------------------------------------------------------------------

    def test_a_step_and_a_dxf_push_the_file_itself(self) -> None:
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
                read = self.read(found["id"])
                # The file itself, its document's own, its page's to read. Nothing converted, nothing derived.
                file = Path(target).name
                self.assertEqual((found["name"], read["location"], read["kind"],
                                  [entry["name"] for entry in read["files"]]), (name, name, kind, [file]))
                self.assertEqual(self.bytes_of(read, file), (self.base / target).read_bytes())
                self.unplaced(read)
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

    def build_model(self, project: Path, target: str = "plate.py::plate", **more: str) -> Any:
        """``cad build TARGET`` in ``project``, against this file's engine."""
        return viewer_service.run([sys.executable, "-m", "cad._cli", "build", target], env=self.env(**more),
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
        built = self.build_model(project)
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
        read = self.read(found["id"])
        named = sorted(Path(os.path.relpath(entry["path"], project)).as_posix()
                       for entry in previous.recipe(record, project, project)["files"])
        self.assertEqual(sorted(entry["name"] for entry in read["source"]), named)
        self.assertTrue({"plate.py", "lib/sizes.py", "data/hole.json", "pyproject.toml"} <= set(named), named)
        self.assertNotIn("draft.py", named)
        self.assertEqual((read["kind"], [entry["name"] for entry in read["files"]]), ("xbf", ["plate.xbf"]))
        self.assertEqual(found["source"], {"count": len(named), "bytes": sum(
            len((project / path).read_bytes()) for path in named), "root": str(project), "script": "plate.py",
            "paths": named, "left_out": [{"path": str(workspace / "stock.json"), "reason": "outside"}],
            "withheld": None})
        for path in named:
            self.assertEqual(self.bytes_of(read, path, "source"), (project / path).read_bytes(), path)
        self.assertIn(f", and its source ({len(named)} files)", found["sent"]["what"])

        # Cloned on another computer, by anyone with the link: the .xbf and its source where the project held them,
        # byte for byte, checked against the record, the build that makes it again said, and nothing run.
        place = Path(tempfile.mkdtemp(prefix="clone-", dir=self.base))
        cloned = self.clone(found["link"], "copy", "--json", cwd=place, CAD_TOKEN="", **self.elsewhere())
        self.assertEqual(cloned.returncode, 0, cloned.stdout + cloned.stderr)
        told = json.loads(cloned.stdout)
        copy = place / "copy"  # given relative, every file named absolute
        self.assertEqual(sorted(path.relative_to(copy).as_posix() for path in copy.rglob("*") if path.is_file()),
                         sorted(["plate.xbf", *named]))
        for path in ["plate.xbf", *named]:
            self.assertEqual((copy / path).read_bytes(), (project / path).read_bytes(), path)
        self.assertEqual((told["file"], told["owned"], told["link"]), (str(copy / "plate.xbf"), False, found["link"]))
        self.assertEqual({key: told["source"][key] for key in ("count", "script", "function", "build")},
                         {"count": len(named), "script": str(copy / "plate.py"), "function": "plate",
                          "build": f"cad build {_quoted(str(copy / 'plate.py') + '::plate')}"})
        self.assertEqual(told["source"]["differs"], [{"path": str(place / "stock.json"), "why": "outside"}])
        self.assertIn("any command run in that folder runs it", told["source"]["warning"])
        self.assertIn("the `cad build` below", told["source"]["warning"])
        self.assertEqual(list(copy.rglob("__pycache__")), [], "nothing was run")
        # What an .xbf says of how to build it again: the build of its script's model.
        inspected = self.cad("inspect", str(copy / "plate.xbf"), **self.elsewhere())
        self.assertIn(f"rebuild     cad build {_quoted(str(copy / 'plate.py') + '::plate')}", inspected.stdout)

        # Edited and not built again: the .xbf goes as its last build made it, and of its source only what made it;
        # the file edited since is left out, said with the build that makes the model again.
        (project / "lib" / "sizes.py").write_bytes(b"WIDTH = 44.0\n")  # bytes: Windows writes text with \r\n
        stale = self.shared(target="plate.xbf", cwd=project)
        self.assertEqual((stale["name"], stale["id"], stale["edited"]),
                         ("plate/plate.xbf", found["id"], [str(project / "lib" / "sizes.py")]))
        self.assertIn({"path": str(project / "lib" / "sizes.py"), "reason": "changed"}, stale["source"]["left_out"])
        self.assertNotIn("lib/sizes.py", [entry["name"] for entry in self.read(found["id"])["source"]])
        words = "\n".join(self.cad("push", "plate.xbf", "--no-source", cwd=project).stdout.splitlines())
        self.assertIn(f"Its code changed after {project / 'plate.xbf'} was last made ({project / 'lib' / 'sizes.py'}): "
                      "the push holds the model as that build made it", words)
        self.assertIn(f"to push the edit, build it (`cad build {_quoted(str(project / 'plate.py') + '::plate')}`), "
                      "then push it again", words)

        # With no source: the .xbf alone.
        alone = self.push("--no-source", target="plate.xbf", cwd=project)
        self.assertEqual((alone["source"], self.read(found["id"]).get("source")), (None, None))
        # Its source is said before anything is uploaded, on every push that sends any, the first agreed long ago: a
        # commit the remote refuses has said what was to go.
        self.remote.fault("api", "POST", "/api/documents", remote_service.refusal(
            413, "a document is at most 10 bytes", "commit a smaller one"))
        failed = self.cad("push", "plate.xbf", cwd=project)
        self.assertEqual(failed.returncode, 1, failed.stdout + failed.stderr)
        self.assertIn(f"the remote refused the commit of {project / 'plate.xbf'} (413): a document is at most 10 "
                      "bytes; commit a smaller one", failed.stderr)
        self.assertIn(f"Its source, from {project}: ", failed.stdout)

    def test_a_clone_of_your_own_pushes_to_it_and_any_other_goes_to_a_name_of_its_own(self) -> None:
        found = self.shared()
        link = found["link"]
        place = Path(tempfile.mkdtemp(prefix="clone-", dir=self.base))
        mine = self.elsewhere()
        # Signed in, on another computer: the document is the account's own, as its read says; a push of the copy
        # commits to that document.
        cloned = self.clone(link, "mine", "--json", cwd=place, **mine)
        self.assertEqual(cloned.returncode, 0, cloned.stdout + cloned.stderr)
        told = json.loads(cloned.stdout)
        self.assertEqual((told["owned"], told["location"], told["shared"]), (True, self.name, True))
        copy = place / "mine" / "tetra.stl"
        library = json.loads((Path(mine["CAD_STATE_DIR"]) / "library.json").read_text(encoding="utf-8"))
        (entry,) = library["files"].values()
        self.assertEqual((entry["path"], entry["origin"]), (str(copy), {
            "link": link, "owned": True, "id": found["id"], "name": self.name}))
        copy.write_bytes(STL.replace("vertex 10 0 0", "vertex 12 0 0").encode())
        # The document is shared, so the push is one anyone with the link sees: this computer's first, with its yes.
        pushed = self.push("--yes", target=str(copy), cwd=place, **mine)
        self.assertEqual((pushed["link"], pushed["name"], pushed["made"], pushed["changed"]),
                         (link, self.name, False, True))
        # Not signed in: anyone's, by its link; a push of the copy, as another account, goes to a name of its own,
        # the original unchanged.
        theirs = self.elsewhere()
        stranger = self.clone(link, "theirs", "--json", cwd=place, CAD_TOKEN="", **theirs)
        self.assertEqual(stranger.returncode, 0, stranger.stdout + stranger.stderr)
        self.assertFalse(json.loads(stranger.stdout)["owned"])
        _account, other = self.remote.account(f"other{self.accounts}")
        forked = self.push(target=str(place / "theirs" / "tetra.stl"), cwd=place, CAD_TOKEN=other, **theirs)
        self.assertNotEqual(forked["link"], link)
        self.assertEqual((forked["name"], forked["made"], self.read(found["id"])["version"]),
                         ("theirs/tetra.stl", True, pushed["version"]))
        # Once its sharing is stopped, its link is its owner's alone again.
        self.remote.service.call("POST", f"/api/documents/{found['id']}/share", token=self.token,
                                 headers={"content-type": "application/json", "x-cad-viewer": "1"},
                                 body=b'{"shared": false}')
        unsigned = self.clone(link, "unsigned", "--json", cwd=place, CAD_TOKEN="", **self.elsewhere())
        said = json.loads(unsigned.stdout)
        self.assertEqual((unsigned.returncode, said["reason"]), (2, "not_found"))
        self.assertIn("cloned by its owner, signed in: cad login", said["error"])
        another = self.clone(link, "another", "--json", cwd=place, CAD_TOKEN=other, **self.elsewhere())
        self.assertEqual((another.returncode, json.loads(another.stdout)["reason"]), (2, "not_found"))
        nobody = self.clone(f"{self.remote.url}/p/{NOBODY}", "nobody", "--json", cwd=place, **mine)
        self.assertEqual((nobody.returncode, json.loads(nobody.stdout)["reason"]), (2, "not_found"))
        self.assertFalse(any((place / name).exists() for name in ("unsigned", "another", "nobody")))
        # On the computer that pushed it too, a clone is a clone: its files written, into a folder of its own.
        here = self.clone(link, "--json", cwd=place)
        self.assertEqual(here.returncode, 0, here.stdout + here.stderr)
        self.assertEqual(json.loads(here.stdout)["file"], str(place / "tetra" / "tetra.stl"))

    def test_a_link_is_no_file_of_the_computer_that_pushed_or_cloned_it(self) -> None:
        """A document's link is on the remote, on the computer that pushed the document and on one that cloned it
        too: a command that works on a file of this computer's refuses it in one line naming the clone, and reads
        nothing of this computer's in its place."""
        link = self.shared()["link"]
        place = Path(tempfile.mkdtemp(prefix="linked-", dir=self.base))
        cloned = self.clone(link, "copy", cwd=place)
        self.assertEqual(cloned.returncode, 0, cloned.stdout + cloned.stderr)
        self.remote.clear()
        for words, takes in ((("push", link), "cad push takes a file of this computer's"),
                             (("fea", link), "cad fea takes a file of this computer's, which it solves here")):
            with self.subTest(words=words):
                refused = self.cad(*words, "--json")
                found = json.loads(refused.stdout)
                self.assertEqual((refused.returncode, found["reason"], found["next"]),
                                 (2, "wrong_type", [f"cad clone {link}"]), refused.stdout + refused.stderr)
                self.assertIn(f"{link} is a document on {self.host}, not a file of this computer's: {takes}",
                              found["error"])
        self.assertEqual(self.storage(), [])
        # The viewer of a link is the link, as it is: its page on the remote, and no page of this computer's.
        shown = self.cad("viewer", link, "--json")
        self.assertEqual((shown.returncode, json.loads(shown.stdout)["url"]), (0, link), shown.stderr)

    # --- the account's home, and a delete ------------------------------------------------------------------------

    def test_list_remote_prints_the_accounts_home_as_the_local_list_prints_this_computers(self) -> None:
        first = self.push()
        second = self.shared(target="other.stl")
        listed = self.cad("list", "--remote")
        self.assertEqual(listed.returncode, 0, listed.stdout + listed.stderr)
        lines = listed.stdout.splitlines()
        self.assertEqual(lines[0], f"Recents on {self.host}: 2 files")
        # A row a line, the last changed first: its name, its kind, when it changed, its link, then its name in
        # the account, and that it is shared where it is.
        when = r"\d{4}-\d\d-\d\d \d\d:\d\d"
        self.assertRegex(lines[1], rf"^   other\.stl  stl  {when}  {re.escape(second['link'])}  "
                                   rf"{re.escape(self.base.name)}/other\.stl  shared$")
        self.assertRegex(lines[2], rf"^   tetra\.stl  stl  {when}  {re.escape(first['link'])}  "
                                   rf"{re.escape(self.name)}$")
        # --json: the remote's own read, unchanged, the shape the local read has.
        from cad._viewer import home

        read = json.loads(self.cad("list", "--remote", "--json").stdout)
        local = home.read(home.State(), "recents", "").answer
        self.assertEqual(set(read), set(local))
        self.assertEqual([(row["id"], row["location"], row["shared"]) for row in read["rows"]],
                         [(second["id"], second["name"], True), (first["id"], first["name"], False)])
        self.assertEqual(self.remote.paths()[-1], ("GET", "/api/home"))
        # A search of it, a place with nothing in it, and what is no place of an account's.
        found = self.cad("list", "--remote", "-q", "OTHER")
        self.assertEqual(found.stdout.splitlines()[0], f'Recents on {self.host} matching "OTHER": 1 file')
        self.assertEqual(self.cad("list", "--remote", "starred").stdout, f"Starred on {self.host}: no files\n")
        self.assertEqual(self.cad("list", "--remote", "projects").stdout, f"Projects on {self.host}: none\n")
        for place, reason in ((str(self.base), "not_found"), ("project/" + NOBODY, "not_found")):
            with self.subTest(place=place):
                refused = self.cad("list", "--remote", place, "--json")
                self.assertEqual((refused.returncode, json.loads(refused.stdout)["reason"]), (2, reason))
        searched = self.cad("list", "--remote", "projects", "-q", "x", "--json")
        self.assertEqual((searched.returncode, json.loads(searched.stdout)["reason"]), (2, "invalid_argument"))
        unsigned = self.cad("list", "--remote", "--json", CAD_TOKEN="")
        self.assertEqual((unsigned.returncode, json.loads(unsigned.stdout)["reason"]), (2, "signin_required"))
        # The local list is this computer's still, and asks no one.
        self.remote.seen.clear()
        here = self.cad("list")
        self.assertEqual(here.returncode, 0, here.stdout + here.stderr)
        self.assertIn((self.base / "tetra.stl").as_posix(), here.stdout)  # a path is printed with /
        self.assertEqual(self.remote.seen, [])

    def test_a_delete_of_a_link_needs_a_yes_and_deletes_the_accounts_document(self) -> None:
        found = self.shared()
        link, tetra = found["link"], self.base / "tetra.stl"
        # No terminal: nothing without --yes, the same command named with it.
        refused = self.cad("delete", link, "--json")
        said = json.loads(refused.stdout)
        self.assertEqual((refused.returncode, said["reason"], said["userActionRequired"], said["next"]),
                         (2, "confirmation_required", True, [f"cad delete {link} --json --yes"]))
        self.assertIn(f"deleting {self.name} ({link}) from {self.host}, which cannot be undone", said["error"])
        self.assertEqual(len(self.remote.documents(self.account)), 1)
        # Another account's, though shared with it, and a link that names none: not this account's to delete.
        _account, other = self.remote.account(f"other{self.accounts}")
        theirs = self.cad("delete", link, "--yes", "--json", CAD_TOKEN=other)
        said = json.loads(theirs.stdout)
        self.assertEqual((theirs.returncode, said["reason"]), (2, "not_found"))
        self.assertIn("it is another account's, shared by its link, and its owner's to delete", said["error"])
        none = self.cad("delete", f"{self.remote.url}/p/{NOBODY}", "--yes", "--json")
        self.assertEqual((none.returncode, json.loads(none.stdout)["reason"]), (2, "not_found"))
        for text in (f"{self.remote.url}/nope", f"{self.remote.url}/p/{found['id']}.zip"):
            wrong = self.cad("delete", text, "--yes", "--json")
            self.assertEqual((wrong.returncode, json.loads(wrong.stdout)["reason"]), (2, "invalid_argument"))
        unsigned = self.cad("delete", link, "--yes", "--json", CAD_TOKEN="")
        self.assertEqual((unsigned.returncode, json.loads(unsigned.stdout)["reason"]), (2, "signin_required"))
        self.assertEqual(len(self.remote.documents(self.account)), 1)

        done = self.cad("delete", link, "--yes")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(done.stdout, f"deleted {self.name} from {self.host}: {link} opens nothing now, for anyone it "
                                      f"was shared with too; this computer's record of pushing {tetra} as it is "
                                      "dropped (the file is untouched, and a push of it makes a new document)\n")
        self.assertEqual(self.remote.documents(self.account), [])
        self.assertEqual(self.read(found["id"], None), {"status": 401})
        self.assertEqual(tetra.read_bytes(), STL.encode())
        # The library's record of that push went with the document; the file's entry, and all else in it, stays.
        entry = self.entry(tetra)
        self.assertEqual((entry["path"], "remote" in entry), (str(tetra), False))
        again = self.cad("delete", link, "--yes", "--json")
        self.assertEqual((again.returncode, json.loads(again.stdout)["reason"]), (2, "not_found"))
        # A push of the file makes a new document, of another link.
        anew = self.push()
        self.assertEqual((anew["made"], anew["name"]), (True, self.name))
        self.assertNotEqual(anew["link"], link)
        told = json.loads(self.cad("delete", anew["link"], "--yes", "--json").stdout)
        self.assertEqual(told, {"ok": True, "deleted": "document", "remote": self.remote.url, "id": anew["id"],
                                "link": anew["link"], "name": self.name, "shared": False, "forgot": [str(tetra)]})
        # A document this computer pushed no file as: nothing of this computer's to say.
        other = self.remote.service.document(self.account, {"loose.stl": STL.encode()}, location="loose.stl")
        told = json.loads(self.cad("delete", f"{self.remote.url}/p/{other['id']}", "--yes", "--json").stdout)
        self.assertEqual((told["ok"], told["forgot"]), (True, []))

    def test_a_delete_of_a_path_deletes_the_file_here_and_says_the_document_stays(self) -> None:
        found = self.push()
        tetra = self.base / "tetra.stl"
        # Nothing without a yes where nobody can be asked: the file and the document stay.
        asked = self.cad("delete", "tetra.stl", "--json")
        self.assertEqual((asked.returncode, json.loads(asked.stdout)["reason"]), (2, "confirmation_required"))
        self.assertEqual(tetra.read_bytes(), STL.encode())
        done = self.cad("delete", "tetra.stl", "--yes")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(f"this computer's record of its push to {self.remote.url} too (the document there stays: `cad "
                      f"delete {found['link']}` deletes it)", done.stdout)
        self.assertTrue(done.stdout.startswith(f"deleted {tetra.as_posix()}: the file is removed from this "
                                               "computer's disk"))
        self.assertEqual((len(self.remote.documents(self.account)), tetra.exists()), (1, False))
        # The document stays, and since one name is one document, a push of a file of that name is its next version.
        tetra.write_bytes(STL.encode())
        self.assertEqual((self.push()["id"]), found["id"])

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
        self.remote.fault("api", "POST", "/api/uploads", remote_service.refusal(
            403, "this token may not change anything", "sign in again asking for cad:build"))
        done = self.cad("push", "tetra.stl")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn(f"the remote refused the files' upload of {self.base / 'tetra.stl'} (403): this token may not "
                      "change anything; sign in again asking for cad:build", done.stderr)
        library = self.state / "library.json"
        self.assertNotIn('"remote"', library.read_text(encoding="utf-8") if library.exists() else "")


class PushProtocolTest(unittest.TestCase):
    """What is sent of a document's files, with no engine: its uploads, its commit, and the recoveries, in this
    process (``sharing.push``, as the account signed in by ``CAD_TOKEN``); and the one refusal of a document whose
    files would hold code, before anything is sent."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.remote = remote_service.start(cls.addClassCleanup)
        cls.accounts = 0

    def setUp(self) -> None:
        type(self).accounts += 1
        self.account, self.token = self.remote.account(f"grace{self.accounts}")
        # CAD_TOKEN is the configured remote's credential alone: the service is that remote.
        patch = mock.patch.dict(os.environ, {**NO_PROXY, "CAD_REMOTE_URL": self.remote.url, "CAD_TOKEN": self.token})
        patch.start()
        self.addCleanup(patch.stop)
        self.remote.clear()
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

    def send(self, sources: Any, source: Any = None, *, name: str = "arm/plate.xbf", waiting: Any = None,
             shared: bool | None = None) -> Any:
        from cad._share import sharing

        return sharing.push(sharing.Account(self.remote.url, waiting), name, sources, source, shared=shared)

    def commits(self) -> list[dict[str, Any]]:
        return [json.loads(body) for body in self.bodies("/api/documents")]

    def bodies(self, path: str) -> list[bytes]:
        return [body for method, target, body in self.remote.sent if method == "POST" and target == path]

    def test_files_go_by_signed_links_with_no_bearer_one_upload_for_identical_bytes_the_own_file_first(self) -> None:
        big = os.urandom(300_000)
        files = {"robot/arm.glb": b"glTF" + bytes(200), "robot/textures/skin.glb": big, "robot/a.glb": b"glTF-a",
                 "robot/b.glb": b"glTF-a"}  # two of the same bytes
        sources = self.files(files, kind="glb", shared="robot/arm.glb")
        pushed = self.send(sources, name="robot/arm.glb")
        self.assertTrue(pushed.made)
        # Asked once which bytes the account lacks, each by its SHA-256 and size: each other one answered a link.
        (asked,) = [json.loads(body) for body in self.bodies("/api/uploads")]
        self.assertEqual(sorted((each["sha256"], each["size"]) for each in asked["files"]),
                         sorted({(_sha(data), len(data)) for data in files.values()}))
        puts = [(path, headers) for method, path, headers in self.remote.stored if method == "PUT"]
        self.assertEqual(len(puts), 3)  # identical bytes go once
        self.assertEqual(pushed.travelled, {"files": 3, "bytes": sum(len(data) for data in set(files.values()))})
        for _path, headers in puts:
            # With the headers the link was signed with, and nothing of the account's: the link is the credential.
            self.assertNotIn("authorization", headers)
            self.assertEqual((headers["content-type"], headers["if-none-match"]), ("application/octet-stream", "*"))
            self.assertIn("x-amz-checksum-sha256", headers)
        self.assertEqual({headers.get("authorization") for _method, _path, headers in self.remote.seen},
                         {f"Bearer {self.token}"})
        self.assertEqual({headers.get("x-cad-viewer") for _method, _path, headers in self.remote.seen}, {"1"})
        # One commit: the document's own file first, then the others by their paths, each by SHA-256 and size.
        (commit,) = self.commits()
        self.assertEqual((commit["name"], commit["kind"], [entry["name"] for entry in commit["files"]]),
                         ("robot/arm.glb", "glb", ["robot/arm.glb", "robot/a.glb", "robot/b.glb",
                                                   "robot/textures/skin.glb"]))
        self.assertEqual(commit["files"][0], {"name": "robot/arm.glb", "sha256": _sha(files["robot/arm.glb"]),
                                              "size": len(files["robot/arm.glb"])})
        self.assertNotIn("shared", commit)  # as the account has it: a new one's is not
        self.assertNotIn("source", commit)
        self.assertEqual(set(commit), {"name", "kind", "files"})  # no facts and no parameters of the document's go
        read = self.remote.read(pushed.read["id"], self.token)
        self.assertEqual({entry["name"]: entry["version"] for entry in read["files"]},
                         {name: _sha(data) for name, data in files.items()})
        self.assertEqual(self.remote.blob(_sha(big)), big)

        # Again: the account holds every file, so none is sent; a file changed alone goes.
        self.remote.stored.clear()
        again = self.send(sources, name="robot/arm.glb")
        self.assertEqual((again.read["id"], again.read["version"], again.travelled, self.remote.stored),
                         (pushed.read["id"], pushed.read["version"], {"files": 0, "bytes": 0}, []))
        files["robot/a.glb"] = b"glTF-edited"
        self.remote.service.clock.now += 10
        edited = self.send(self.files(files, kind="glb", shared="robot/arm.glb"), name="robot/arm.glb")
        self.assertEqual((edited.made, edited.travelled), (False, {"files": 1, "bytes": len(b"glTF-edited")}))
        self.assertNotEqual(edited.read["version"], pushed.read["version"])

    def test_a_models_source_is_committed_beside_its_files_and_shared_only_where_asked(self) -> None:
        sources = self.files({"plate.xbf": b"an xbf's bytes"})
        source = self.source({"plate.py": b"print('plate')\n", "lib/sizes.py": b"WIDTH = 40.0\n"})
        pushed = self.send(sources, source, shared=True)
        (commit,) = self.commits()
        self.assertEqual(([entry["name"] for entry in commit["files"]], [entry["name"] for entry in commit["source"]],
                          commit["shared"]), (["plate.xbf"], ["lib/sizes.py", "plate.py"], True))
        anyone = self.remote.read(pushed.read["id"])
        self.assertEqual([entry["name"] for entry in anyone["source"]], ["lib/sizes.py", "plate.py"])
        # A push that says nothing of sharing leaves it as the account has it.
        self.send(sources, source)
        self.assertNotIn("shared", self.commits()[-1])
        self.assertTrue(self.remote.read(pushed.read["id"], self.token)["shared"])

    def test_a_document_whose_files_would_hold_code_is_refused_before_anything_is_sent(self) -> None:
        from cad._share import sharing

        for name, sources, source in (
                ("code among its files", self.files({"plate.xbf": b"x", "plate.py": b"print()"}), None),
                ("a source of a file that is no model", self.files({"part.stl": b"solid"}, kind="stl"),
                 self.source({"plate.py": b"print()"})),
                ("a file Python runs at start-up as source", self.files({"plate.xbf": b"x"}),
                 self.source({"sitecustomize.py": b"print()"}))):
            with self.subTest(name), self.assertRaises(sharing.Unsharable) as refused:
                self.send(sources, source, name="arm/plate.xbf" if sources.kind == "xbf" else "arm/part.stl")
            self.assertIn("which is no asset of", str(refused.exception))
        many = self.files({"plate.xbf": b"x"})
        with mock.patch.object(sharing, "MOST_FILES", 2), self.assertRaises(sharing.Unsharable) as refused:
            self.send(many, self.source({"plate.py": b"1", "a.py": b"2"}))
        self.assertIn("more than the 2 a document holds", str(refused.exception))
        self.assertEqual((self.remote.seen, self.remote.stored), ([], []))

    def test_a_409_naming_missing_bytes_uploads_them_again_once(self) -> None:
        from cad._share import sharing

        data = b"an xbf's bytes"
        sources = self.files({"plate.xbf": data})
        self.send(sources)
        # As where the store lost them since: the account said it holds them, the commit finds it does not.
        key = next(key for key in self.remote.service.s3.objects if key[1].endswith(_sha(data)))
        del self.remote.service.s3.objects[key]
        self.remote.stored.clear()
        self.remote.fault("api", "POST", "/api/documents", remote_service.refusal(
            409, "the account does not hold every file's bytes", "upload them, then commit again", code="missing",
            missing=[_sha(data)]))
        pushed = self.send(sources)
        self.assertEqual((pushed.travelled, [method for method, _path in self.remote.paths("store")]),
                         ({"files": 1, "bytes": len(data)}, ["PUT"]))
        self.assertEqual(self.remote.blob(_sha(data)), data)
        # Twice: the remote's refusal is the push's.
        for _ in range(2):
            self.remote.fault("api", "POST", "/api/documents", remote_service.refusal(
                409, "the account does not hold every file's bytes", code="missing", missing=[_sha(data)]))
        with self.assertRaises(sharing.Refused) as refused:
            self.send(sources)
        self.assertEqual((refused.exception.status, refused.exception.code), (409, "missing"))
        self.remote._faults.clear()

    def test_a_409_of_a_commit_another_won_against_commits_again_once(self) -> None:
        from cad._share import sharing

        sources = self.files({"plate.xbf": b"an xbf's bytes"})
        self.remote.fault("api", "POST", "/api/documents", remote_service.refusal(
            409, "another commit of this document won", "commit again", code="conflict"))
        pushed = self.send(sources)
        self.assertEqual([seen for seen in self.remote.paths() if seen[1] == "/api/documents"],
                         [("POST", "/api/documents")] * 2)
        self.assertTrue(ID.fullmatch(pushed.read["id"]))
        for _ in range(2):
            self.remote.fault("api", "POST", "/api/documents", remote_service.refusal(
                409, "another commit of this document won", code="conflict"))
        with self.assertRaises(sharing.Refused):
            self.send(sources)
        self.remote._faults.clear()

    def test_a_link_whose_time_ran_out_is_asked_for_again_and_bytes_held_since_are_not_sent_twice(self) -> None:
        from cad._share import sharing

        data = b"an xbf's bytes"
        sources = self.files({"plate.xbf": data})
        expired = (403, {"content-type": "application/xml"},
                   b"<Error><Code>AccessDenied</Code><Message>Request has expired</Message></Error>")
        self.remote.fault("store", "PUT", "/", expired)
        pushed = self.send(sources)
        self.assertEqual((pushed.travelled["files"], [method for method, _path in self.remote.paths("store")],
                          [seen for seen in self.remote.paths() if seen[1] == "/api/uploads"]),
                         (1, ["PUT", "PUT"], [("POST", "/api/uploads")] * 2))
        # Refused twice: the store's refusal, in its words.
        other = self.files({"plate.xbf": b"other bytes"})
        self.remote.fault("store", "PUT", "/", expired)
        self.remote.fault("store", "PUT", "/", expired)
        with self.assertRaises(sharing.Refused) as refused:
            self.send(other)
        self.assertEqual((refused.exception.status, refused.exception.hint), (403, "Request has expired"))
        self.assertIn("AccessDenied", refused.exception.error)
        # Another upload of the same bytes landed first (412): held, and committed, sent by no one twice.
        third = self.files({"plate.xbf": b"third bytes"})
        self.remote.service.store.put_blob(self.account, b"third bytes")
        self.remote.fault("store", "PUT", "/", (412, {"content-type": "application/xml"},
                                                b"<Error><Code>PreconditionFailed</Code></Error>"))
        self.remote.fault("api", "POST", "/api/uploads", (200, {"content-type": "application/json"}, json.dumps({
            "uploads": [{"sha256": _sha(b"third bytes"), "url": f"{self.remote.store_url}/t/k?x=1", "method": "PUT",
                         "headers": {"content-type": "application/octet-stream"}}], "held": []}).encode()))
        held = self.send(third)
        self.assertEqual(held.travelled, {"files": 0, "bytes": 0})

    def test_a_429_waits_for_its_retry_after(self) -> None:
        self.remote.fault("api", "POST", "/api/uploads", remote_service.refusal(
            429, "too many requests", headers={"retry-after": "1"}))
        waits: list[float] = []
        with mock.patch("time.sleep"):
            pushed = self.send(self.files({"plate.xbf": b"an xbf's bytes"}), waiting=waits.append)
        self.assertEqual((waits, pushed.made), ([1.0], True))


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
        from cad._documents import of
        from cad._documents.robot import MESHES
        from cad._share import sharing

        # Every document type has its list, its type's own (law 15), and a file of no type has none.
        assets = {entry.id: of(entry.id).assets() for entry in DOCUMENT_TYPES.values()}
        for entry in DOCUMENT_TYPES.values():
            self.assertTrue(set(entry.extensions) <= assets[entry.id], entry.id)  # the file itself goes
        self.assertFalse(sharing.asset("pdf", "plate.pdf"))
        self.assertEqual(MESHES, KNOWN_MESH_SUFFIXES)  # a robot's meshes, as cad.urdf knows them
        code = (".py", ".pyw", ".pyi", ".pyc", ".ipynb", ".sh", ".js", ".mjs", ".ts", ".rb", ".pl", ".lua", ".bat",
                ".ps1", ".scad", ".fcmacro", "")
        for kind, allowed in assets.items():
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
                                           f"({project / 'lib' / 'parts.py'}): the push holds the model as that build "
                                           "made it; to push the edit, build it (`cad build "), said)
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
        # As a shared document's version takes a path, and as an import judges what it writes.
        for path in (".git/config", ".Git /HEAD", "a/GIT~1/b", ".svn/wc.db", "_darcs/x", ".jj/repo/config.toml"):
            self.assertFalse(sharing.sharable(path), path)
        self.assertEqual(sharing.controlled(["a.py", "x/HEAD", "x/Objects/1", "x/refs/heads/main"]), "x/HEAD")
        self.assertIsNone(sharing.controlled(["a.py", "HEAD", "objects/1", ".github/x", "git/HEAD", "a.git"]))


class CloneTest(unittest.TestCase):
    """``cad clone``, run as a person runs it, against a document this test pushes to the service with no engine and
    shares: a model's, its ``.xbf`` alone, whose build closure names a script, modules and a file it read."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.remote = remote_service.start(cls.addClassCleanup)
        patch = mock.patch.dict(os.environ, {**NO_PROXY, "CAD_REMOTE_URL": cls.remote.url})
        patch.start()
        cls.addClassCleanup(patch.stop)
        cls.accounts = 0

    def setUp(self) -> None:
        from cad._share import sharing

        type(self).accounts += 1
        self.account, self.token = self.remote.account(f"lin{self.accounts}")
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
        with mock.patch.dict(os.environ, {"CAD_TOKEN": self.token}):
            self.pushed = sharing.push(sharing.Account(self.remote.url), "project/plate.xbf", sources, shared=True)
        self.ident = self.pushed.read["id"]
        self.link = f"{self.remote.url}/p/{self.ident}"
        self.project = project
        self.here = self.base / "here"
        self.here.mkdir()
        # This computer's state: no record of the push, until a test writes one (``recorded``).
        self.state = self.base / "state"
        self.remote.clear()

    def clone(self, *args: str, **more: str) -> Any:
        return subprocess.run([sys.executable, "-m", "cad._cli", "clone", *args], cwd=self.here,
                              env={**os.environ, "PYTHONPATH": SOURCE_PATH, "CAD_REMOTE_URL": self.remote.url,
                                   "CAD_TOKEN": "", "CAD_TELEMETRY": "0", "CAD_UPDATE_CHECK": "0",
                                   "PYTHONIOENCODING": "utf-8", "CAD_STATE_DIR": str(self.state),
                                   "CAD_RUNTIME_DIR": str(self.base / "engine"), **NO_PROXY, **more},
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                              timeout=viewer_service.TIMEOUT_SECONDS)

    def recorded(self, path: Path | str, *, origin: str | None = None) -> None:
        """This computer's push, as ``cad push`` keeps it in the library: of the file at ``path``, to ``origin`` (the
        service's by default)."""
        _library(self.state, [{"path": str(path), "origin": origin or self.remote.url, "id": self.ident,
                               "name": "project/plate.xbf", "version": self.pushed.read["version"]}])

    def asked(self) -> list[tuple[str, str]]:
        return [seen for seen in self.remote.paths() if seen[1].startswith("/api")]

    def assert_written(self, folder: Path) -> None:
        self.assertEqual(sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()),
                         sorted(self.files))
        for path, data in self.files.items():
            self.assertEqual((folder / path).read_bytes(), data.encode(), path)

    def origins(self) -> list[dict[str, Any]]:
        """The files the library keeps with the link they came from (``origin``), each with its path, in a file this
        user alone may read or write."""
        path = self.state / "library.json"
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        found = json.loads(path.read_text(encoding="utf-8"))
        return [{"path": entry["path"], **entry["origin"]} for entry in found["files"].values() if "origin" in entry]

    def test_a_clone_writes_the_xbf_alone_says_what_it_is_and_runs_nothing(self) -> None:
        size = sum(len(data.encode()) for data in self.files.values())
        done = self.clone(self.link)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assert_written(self.here / "plate")  # its folder, named as its file is, less its suffix
        # The file it wrote is in the library, this user's alone, with the link it came from, by which the link names
        # it here; not signed in, it is anyone's.
        xbf = self.here / "plate" / "plate.xbf"  # every file by its absolute path
        self.assertEqual(self.origins(), [{"path": str(xbf), "link": self.link, "owned": False}])
        self.assertEqual(done.stdout.splitlines(), [
            f"Cloned plate.xbf into {self.here / 'plate'}: 1 file, {size} B; it is {xbf}",
            f"The document holds no source: {xbf} is the model as its last build made it, to open, inspect, measure "
            "and export, with nothing to build or run",
            f"Next: cad viewer {_quoted(str(xbf))}"])
        # No project, and of its files the one it is of alone: a clone writes its files, and its entry. Nothing is
        # looked for of the code its closure names, nor run.
        library = json.loads((self.state / "library.json").read_text(encoding="utf-8"))
        self.assertEqual((library["projects"], len(library["files"])), ({}, 1))
        self.assertEqual(list(self.here.rglob("__pycache__")), [])
        # What it asked: the document's read, then its one file, whose bytes the store answered, by the redirect.
        self.assertEqual(self.asked(), [("GET", f"/api/documents/{self.ident}"),
                                        ("GET", f"/api/documents/{self.ident}/file")])
        self.assertEqual([method for method, _path in self.remote.paths("store")], ["GET"])
        # Into a folder named, with a selector after the link: the same file, and --json's one object.
        named = self.clone(f"{self.link}#plate", str(self.here / "named"), "--json")
        self.assertEqual(named.returncode, 0, named.stdout + named.stderr)
        self.assert_written(self.here / "named")
        self.assertEqual(json.loads(named.stdout), {
            "ok": True, "link": self.link, "owned": False, "version": self.pushed.read["version"],
            "folder": str(self.here / "named"), "name": "plate.xbf",
            "files": {"count": 1, "bytes": size, "paths": [str(self.here / "named" / "plate.xbf")]},
            "file": str(self.here / "named" / "plate.xbf"), "source": None,
            "next": [f"cad viewer {_quoted(str(self.here / 'named' / 'plate.xbf'))}"]})
        # One entry a link: the latest clone of it.
        self.assertEqual(self.origins(), [{"path": str(self.here / "named" / "plate.xbf"), "link": self.link,
                                           "owned": False}])
        # Signed in as the account that pushed it: its own document, the same link.
        mine = self.clone(self.link, "owned", "--json", CAD_TOKEN=self.token)
        self.assertEqual(mine.returncode, 0, mine.stdout + mine.stderr)
        told = json.loads(mine.stdout)
        self.assertEqual((told["owned"], told["location"], told["shared"], told["link"]),
                         (True, "project/plate.xbf", True, self.link))
        self.assert_written(self.here / "owned")
        (entry,) = [row for row in self.origins() if row["link"] == self.link]
        self.assertEqual(entry, {"path": str(self.here / "owned" / "plate.xbf"), "link": self.link, "owned": True,
                                 "id": self.ident, "name": "project/plate.xbf"})
        self.assertIn(f"It is your own document, project/plate.xbf: a push of {self.here / 'again' / 'plate.xbf'} "
                      "commits its next version", self.clone(self.link, "again", CAD_TOKEN=self.token).stdout)
        # A record of a push from this computer changes nothing: a clone is a clone, into a folder of its own.
        self.recorded(self.project / "plate.xbf")
        self.assertEqual(self.clone(self.link, "pushed here").returncode, 0)
        self.assert_written(self.here / "pushed here")

    def test_the_bearer_goes_to_its_own_origin_alone_never_along_the_redirect_to_a_files_bytes(self) -> None:
        """``CAD_TOKEN`` is the configured remote's credential, a sign-in the origin it was made with. The file route
        answers a redirect to the store, another origin: it is followed with no ``Authorization``. A document of
        another origin is cloned as anyone's, nothing of the account sent there."""
        ours = self.clone(self.link, "ours", "--json", CAD_TOKEN=self.token)
        self.assertEqual(ours.returncode, 0, ours.stdout + ours.stderr)
        self.assertEqual({headers.get("authorization") for _method, _path, headers in self.remote.seen},
                         {f"Bearer {self.token}"})
        self.assertEqual([(method, headers.get("authorization")) for method, _path, headers in self.remote.stored],
                         [("GET", None)])
        self.assertNotIn(self.token, json.dumps(self.remote.stored))
        # The redirect is the service's own: a 307 to the store's origin, for the file the read names.
        answered = self.remote.service.call("GET", f"/api/documents/{self.ident}/file", query={"name": "plate.xbf"})
        self.assertEqual(answered["statusCode"], 307)
        self.assertTrue(answered["headers"]["location"].startswith(self.remote.store_url + "/"))

        other = remote_service.start(self.addCleanup)
        account, token = other.account("elsewhere")
        ident = other.service.document(account, {"plate.xbf": self.files["plate.xbf"].encode()},
                                       location="theirs/plate.xbf", shared=True)["id"]
        elsewhere = f"{other.url}/p/{ident}"
        # A sign-in kept for the configured remote, as ``cad login`` keeps it where no keychain answers.
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / "account.json").write_text(json.dumps({self.remote.url: {
            "account": {"id": "acct_ada", "email": "ada@example.com", "name": "Ada", "via": "github"},
            "store": "file", "tokens": {"access": "at_kept", "expires": "2999-01-01T00:00:00Z",
                                        "refresh": "rt_kept"}}}), encoding="utf-8")
        for name, given in (("by CAD_TOKEN", {"CAD_TOKEN": self.token}), ("by a sign-in", {"CAD_TOKEN": ""})):
            with self.subTest(name):
                other.clear()
                self.remote.clear()
                done = self.clone(elsewhere, f"theirs {name}", "--json", **given)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertFalse(json.loads(done.stdout)["owned"])
                self.assert_written(self.here / f"theirs {name}")
                self.assertEqual(other.paths(), [("GET", f"/api/documents/{ident}"),
                                                 ("GET", f"/api/documents/{ident}/file")])
                self.assertEqual([headers for _method, _path, headers in [*other.seen, *other.stored]
                                  if "authorization" in headers], [])
                self.assertEqual(self.remote.seen, [])  # and the configured remote is asked nothing

    def test_an_unshared_document_is_its_owners_alone_and_a_refused_token_is_said(self) -> None:
        self.remote.service.call("POST", f"/api/documents/{self.ident}/share", token=self.token,
                                 headers={"content-type": "application/json", "x-cad-viewer": "1"},
                                 body=b'{"shared": false}')
        _account, other = self.remote.account(f"other{self.accounts}")
        for name, token, reason, said in (
                ("signed out", "", "not_found", "A document that is not shared is cloned by its owner, signed in: "
                                                "cad login"),
                ("another account", other, "not_found", "names no document of this account's, and none that is "
                                                        "shared"),
                ("a token refused", "cad_pat_not_this_one", "signin_required",
                 f"CAD_TOKEN was refused: make a new one at {self.remote.url}/account")):
            with self.subTest(name):
                refused = self.clone(self.link, name, "--json", CAD_TOKEN=token)
                self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
                answer = json.loads(refused.stdout)
                self.assertEqual(answer["reason"], reason)
                self.assertIn(said, answer["error"])
                self.assertFalse((self.here / name).exists())
        self.assertEqual(self.remote.paths("store"), [])
        mine = self.clone(self.link, "mine", "--json", CAD_TOKEN=self.token)
        self.assertEqual(mine.returncode, 0, mine.stdout + mine.stderr)
        self.assertEqual((json.loads(mine.stdout)["owned"], json.loads(mine.stdout)["shared"]), (True, False))

    def test_a_documents_link_is_one_of_this_remote_or_of_cad_fun_and_a_delete_forgets_its_push(self) -> None:
        """A document's link wherever cad takes a document: of the remote this computer uses or of cad.fun, a
        selector after it kept; any other text is none. It names no file of this computer's: the library says only
        which files were pushed as it, which is what a delete of the document drops, every other field kept."""
        from cad._share import sharing

        link = self.link
        with mock.patch.dict(os.environ, {"CAD_REMOTE_URL": self.remote.url, "CAD_STATE_DIR": str(self.state)}):
            parsed = sharing.link_of(link)
            self.assertEqual((sharing.document_link(link), sharing.document_link(f"{link}#plate/face 1")),
                             ((parsed, None), (parsed, "plate/face 1")))
            self.assertEqual(sharing.document_link(f"https://cad.fun/p/{self.ident}#plate"),
                             (sharing.Link("https://cad.fun", self.ident), "plate"))
            for named in (f"https://elsewhere.example/p/{self.ident}", f"{link}.zip", "plate.step#plate", NOBODY,
                          f"{self.remote.url}/p/{'A' * 22}", None):
                self.assertIsNone(sharing.document_link(named), named)

            xbf = self.project / "plate.xbf"
            self.recorded(xbf)
            self.assertEqual(sharing.pushed_as(parsed), [str(xbf)])
            self.assertEqual(sharing.pushed_as(sharing.Link("https://cad.fun", self.ident)), [])  # another remote's
            copy = _write(self.here / "copy", self.files)
            sharing.change({"origin": sharing.origin_record(parsed, copy / "plate.xbf")})
            self.assertEqual(sharing.pushed_as(parsed), [str(xbf)])  # a clone is no push
            self.assertEqual(sharing.change({"forget": "not a link"}), {"failed": "not a document's link"})
            self.assertEqual(sharing.change({"forget": link})["ok"], True)
            self.assertEqual((sharing.pushed_as(parsed), sharing.pushed(str(xbf), self.remote.url)), ([], None))
            self.assertEqual(self.origins(), [{"path": str(copy / "plate.xbf"), "link": link, "owned": False}])
            self.assertEqual(sharing.change({"forget": link})["ok"], True)  # nothing kept of it: nothing to drop

    def test_a_file_that_arrives_as_other_bytes_or_not_at_all_writes_nothing(self) -> None:
        data = self.files["plate.xbf"].encode()
        binary = {"content-type": "application/octet-stream"}
        for name, fault, code, said in (
                ("other bytes of its size", (200, binary, bytes(len(data))), 1,
                 "plate.xbf did not arrive as the bytes its read names"),
                ("more than its size", (200, binary, data + b"more"), 1, "plate.xbf is more than the"),
                ("less than its size", (200, binary, data[:-9]), 1, f"plate.xbf is {len(data) - 9} bytes; its read says "
                                                                    f"{len(data)}"),
                ("a link whose time ran out", (403, {"content-type": "application/xml"},
                                               b"<Error><Code>AccessDenied</Code><Message>Request has expired"
                                               b"</Message></Error>"), 1, "the remote's store refused the bytes "
                                                                          "(HTTP 403, AccessDenied)")):
            with self.subTest(name):
                self.remote.fault("store", "GET", "/", fault)
                refused = self.clone(self.link, name, "--json")
                self.assertEqual(refused.returncode, code, refused.stdout + refused.stderr)
                self.assertIn(said, json.loads(refused.stdout)["error"])
                self.assertEqual(list(self.here.iterdir()), [])
        # The document deleted between its read and its file: said, and nothing written.
        self.remote.fault("api", "GET", f"/api/documents/{self.ident}/file", remote_service.refusal(
            404, "no such document"))
        gone = self.clone(self.link, "--json")
        self.assertEqual((gone.returncode, json.loads(gone.stdout)["reason"]), (2, "not_found"))
        self.assertIn("changed or was deleted while it was cloned", json.loads(gone.stdout)["error"])
        self.assertEqual(list(self.here.iterdir()), [])
        self.assertEqual(self.clone(self.link).returncode, 0)

    def test_a_folder_that_holds_files_is_refused_and_a_document_gone_is_said(self) -> None:
        (self.here / "taken").mkdir()
        (self.here / "taken" / "mine.txt").write_text("mine", encoding="utf-8")
        (self.here / "a file").write_text("mine", encoding="utf-8")
        for folder in ("taken", "a file"):
            with self.subTest(folder=folder):
                refused = self.clone(self.link, folder, "--json")
                self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
                self.assertEqual(json.loads(refused.stdout)["reason"], "invalid_argument")
        self.assertEqual(self.asked(), [], "refused before anything was asked")
        self.assertEqual(sorted(path.name for path in (self.here / "taken").iterdir()), ["mine.txt"])
        (self.here / "empty").mkdir()
        self.assertEqual(self.clone(self.link, "empty").returncode, 0)
        self.assert_written(self.here / "empty")
        gone = self.clone(f"{self.remote.url}/p/{NOBODY}", "--json")
        self.assertEqual(gone.returncode, 2, gone.stdout + gone.stderr)
        self.assertEqual(json.loads(gone.stdout), {
            "ok": False, "reason": "not_found",
            "error": f"{self.remote.url}/p/{NOBODY} names no document anyone can clone: it was deleted, its sharing "
                     "was stopped, or its link names none. A document that is not shared is cloned by its owner, "
                     "signed in: cad login"})
        # A document's link is <origin>/p/<id>, and no other path of its id.
        for link in ("https://cad.fun/nope", "not a link", self.ident, f"{self.link}?x=1", f"{self.link}.zip",
                     f"{self.remote.url}/s/{self.ident}", f"{self.remote.url}/p/{'A' * 22}"):
            self.assertEqual(json.loads(self.clone(link, "--json").stdout)["reason"], "invalid_argument")

    def test_a_read_that_names_a_file_outside_its_folder_or_no_file_of_its_kind_is_refused_and_nothing_is_left(self) -> None:
        """Whoever answers for the remote, nothing a read lists is written unless it is what a push sends: judged
        before any file is asked for."""
        version, size = _sha(self.files["plate.xbf"].encode()), len(self.files["plate.xbf"].encode())
        own = {"name": "plate.xbf", "size": size, "version": version}
        for name, files, source, said in (
                ("a path that leaves the folder", [own, {**own, "name": "../evil.xbf"}], [], "is no path inside its "
                                                                                             "folder"),
                ("an absolute path", [own, {**own, "name": "/tmp/evil.xbf"}], [], "is no path inside its folder"),
                ("a version control's file", [own], [{**own, "name": ".git/config"}], "of a version control's folder"),
                ("code among its files", [own, {**own, "name": "run.py"}], [], "run.py, which is no file of a model"),
                ("a hidden file as source", [own], [{**own, "name": ".env"}], ".env, which is no file of a model"),
                ("a file Python runs at start-up", [own], [{**own, "name": "sitecustomize.py"}],
                 "sitecustomize.py, which is no file of a model"),
                ("one name twice by its case", [own, {**own, "name": "Plate.XBF"}], [], "names one file twice"),
                ("a document of no kind", [{**own, "name": "plate.exe"}], [], "is of no kind this release of cad "
                                                                              "clones"),
                ("no size", [{"name": "plate.xbf", "version": version}], [], "is not a name, a size and the SHA-256")):
            with self.subTest(name):
                self.remote.clear()
                self.remote.fault("api", "GET", f"/api/documents/{self.ident}", (
                    200, {"content-type": "application/json"},
                    json.dumps({"id": self.ident, "kind": "xbf", "name": "plate.xbf", "version": "v",
                                "files": files, "source": source}).encode()))
                refused = self.clone(self.link, "--json")
                self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
                error = json.loads(refused.stdout)["error"]
                self.assertIn(said, error)
                self.assertIn("nothing was written", error)
                self.assertEqual((list(self.here.iterdir()), list(self.base.glob(".cad-clone-*"))), ([], []))
                self.assertEqual(self.remote.paths("store"), [], "judged before any file was asked for")

    def test_a_source_the_build_record_does_not_name_is_refused_once_its_bytes_are_here_and_nothing_is_left(self) -> None:
        from cad._share import sharing

        extra = _write(self.base / "extra", {"extra.py": "print('not of the record')\n"}) / "extra.py"
        data = extra.read_bytes()
        source = sharing.Sources((sharing.File("extra.py", _sha(data), len(data), extra),), "xbf", str(extra.parent),
                                 shared="extra.py")
        with mock.patch.dict(os.environ, {"CAD_TOKEN": self.token}):
            sharing.push(sharing.Account(self.remote.url), "project/plate.xbf",
                         sharing.file_sources(str(self.project / "plate.xbf"), "xbf"), source, shared=True)
        self.remote.clear()
        refused = self.clone(self.link, "--json")
        self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
        error = json.loads(refused.stdout)["error"]
        self.assertIn("which the build record of the document it is the source of does not name", error)
        self.assertIn("nothing was written", error)
        self.assertEqual((list(self.here.iterdir()), list(self.base.glob(".cad-clone-*"))), ([], []))


if __name__ == "__main__":
    unittest.main()
