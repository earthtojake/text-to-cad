"""What a page draws of a document on the hosted service (apps/hosted/service/cad_fun/pieces.py): ``GET
/api/derived`` and a document's export answered as a computer's viewer answers them, from pieces a commit starts the
making of, the ``read`` function makes and the bucket keeps. The command a run starts is a stand-in that leaves what
the functions' own program leaves (``aws_tasks.stub_python``); where this checkout has the kernel, that program runs
for real on a model of the engine's fixtures (``RealTest``), and its pieces are held to what libcad makes of the file."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import struct
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from tests.python.hosted.aws_service import BUCKET, ORIGIN, payload
from tests.python.hosted.aws_tasks import GUARD, TaskService, starts, stub_python
from tests.python.support.paths import REPO_ROOT
from tests.python.support.tmp_root import temporary_directory

from cad import _documents as document_types
from cad import _libcad
from cad._engine.mesh_format import TESSELLATION
from cad._viewer import derived, pictures
from cad_fun import pieces
from cad_fun.tasks import ACCOUNT_MAKINGS, ACCOUNT_TASKS, HOUR_SECONDS, SECONDS
from cad_fun.work import pieces as program
from cad_fun.work.runs import Scratch

LINUX = sys.platform.startswith("linux")
WHY = "the CAD functions run on Linux: a run's processes are found by /proc"
FIXTURES = REPO_ROOT / "tests" / "python" / "packages" / "cad" / "engine" / "fixtures"
MODEL = b"ISO-10303-21; a bracket\n"
LATER, NONE = derived.LATER, None
JSON_SAME = {"content-type": "application/json", "origin": ORIGIN}


def frames(answered: dict, count: int) -> list:
    """An answer's pieces, in order: each its bytes, None where none is held, ``derived.LATER`` where it says so."""
    assert answered["statusCode"] == 200, answered
    assert answered["headers"]["content-type"] == "application/octet-stream", answered["headers"]
    return framed(base64.b64decode(answered["body"]), count)


def framed(body: bytes, count: int) -> list:
    found, at = [], 0
    for _ in range(count):
        (length,) = struct.unpack_from("<I", body, at)
        at += 4
        if length == derived.NONE:
            found.append(None)
        elif length == derived.LATER:
            found.append(LATER)
        else:
            found.append(body[at:at + length])
            at += length
    assert at == len(body), (at, len(body))
    return found


def mesh(key: str) -> str:
    return f"{key}@{TESSELLATION}"


@unittest.skipUnless(LINUX, WHY)
class Drawn(unittest.TestCase):
    """A service whose runs start the stand-in command, and an account with a token."""

    def setUp(self) -> None:
        folder = temporary_directory(prefix="pieces-")
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "stub").mkdir()
        self.python, self.log = stub_python(root / "stub")
        self.scratch = Scratch(root / "scratch", extra={"STUB_LOG": str(self.log)})
        self.addCleanup(self.scratch.kill)
        self.addCleanup(pieces._INDEXES.clear)
        self.service = TaskService()
        self.alice = self.service.account("alice")
        self.token = self.service.token(self.alice)

    def commit(self, name: str, data: bytes, token: str | None = None, account: str | None = None, **more) -> dict:
        """A document committed through the API, as a push commits it: its read."""
        sha = self.service.store.put_blob(account or self.alice, data)
        kind = name.rsplit(".", 1)[1]
        answered = self.service.call("POST", "/api/documents", token=token or self.token, headers=GUARD,
                                     body=json.dumps({"name": name, "kind": kind,
                                                      "files": [{"name": name.rsplit("/", 1)[-1], "sha256": sha}],
                                                      **more}).encode())
        self.assertIn(answered["statusCode"], (200, 201), answered)
        return payload(answered)

    def ask(self, kind: str, names: list[str], document: dict | None = None, *, token: str | None = "", **more):
        query = [("kind", kind), *(("id", each) for each in names)]
        if document is not None:
            query += [("doc", document["id"]), ("version", more.pop("version", document["files"][0]["version"]))]
        return self.service.call("GET", "/api/derived", token=self.token if token == "" else token, query=query,
                                 **more)

    def read(self, kind: str, names: list[str], document: dict | None = None, **more) -> list:
        return frames(self.ask(kind, names, document, **more), len(names))

    def make(self, **options) -> int:
        """Every making started and not yet run, run: how many."""
        ran = 0
        while self.service.making:
            self.assertEqual(self.service.run(self.scratch, self.python, making=True, **options)["ran"], True)
            ran += 1
        return ran

    def structure(self, document: dict, stem: str | None = None) -> str:
        own = document["files"][0]
        kind = "xbf" if own["name"].endswith(".xbf") else "step"
        return f"{kind}:{own['version']}:{stem or Path(own['name']).stem}"

    def held(self, prefix: str) -> list[str]:
        return sorted(key for bucket, key in self.service.s3.objects if bucket == BUCKET and key.startswith(prefix))

    def rows(self, start: str) -> list[dict]:
        return self.service.tasks.table.query("#account = :account AND begins_with(#sk, :start)",
                                              {"#account": "account", "#sk": "sk"},
                                              {":account": self.alice, ":start": start})


class ReadTest(Drawn):
    def test_a_commit_starts_what_its_page_draws_and_a_read_finds_each_piece_once_made(self) -> None:
        document = self.commit("parts/bracket.step", MODEL)
        started = [(function, account, sent["kind"], sent["request"]["arguments"]["what"])
                   for function, account, sent in self.service.making]
        self.assertEqual(started, [("f-read", self.alice, "pieces", what) for what in ("draw", "elements", "picture")])
        self.assertEqual(self.service.invoked, [])
        # Being made: each piece the version holds is for later, as a computer's viewer answers one its reader makes.
        named = self.structure(document)
        self.assertEqual(self.read("structure", [named], document), [LATER])
        self.assertEqual(self.read("mesh", [mesh("part-a")], document), [LATER])
        self.assertEqual(self.read("elements", [mesh("part-a")], document), [LATER])
        self.assertEqual(self.read("structure", ["step:0:other"], document), [NONE], "no name of this version")
        self.assertEqual(len(self.service.making), 3, "a read of what is being made starts nothing")
        self.assertEqual(self.make(), 3)
        structure, = self.read("structure", [named], document)
        self.assertEqual(json.loads(structure)["prototypes"], [{"index": 0, "key": "part-a"},
                                                               {"index": 1, "key": "part-b"}])
        self.assertEqual(self.read("mesh", [mesh("part-a"), mesh("no-part"), mesh("part-b")], document),
                         [b"mesh of part-a" + MODEL[:8], NONE, b"mesh of part-b" + MODEL[:8]])
        table, other = self.read("elements", [mesh("part-b"), mesh("no-part")], document)
        self.assertEqual((json.loads(table), other), ({"faces": {"1": {"of": "part-b"}}}, NONE))
        # What the function ran: its own program, on the document's own file, told the service's name of the bytes.
        ran = starts(self.log)
        self.assertEqual([each["module"] for each in ran], ["pieces", "pieces", "pieces"])
        self.assertEqual(ran[0]["argv"][0], "bracket.step")
        self.assertEqual(json.loads(ran[0]["argv"][1]), {"what": "draw", "version": document["files"][0]["version"],
                                                         "maker": pieces.maker("part.step")})
        # Kept under the account, beside its bytes and never among them, by the bytes they were made of.
        base = pieces.folder(self.alice, document["files"][0]["version"], "bracket.step")
        self.assertTrue(base.startswith(f"accounts/{self.alice}/derived/{document['files'][0]['version']}/"))
        drawn = pieces.folder(self.alice, document["files"][0]["version"], "bracket.step", "picture")
        self.assertEqual(sorted(self.held(pieces.prefix(self.alice))), sorted(
            [base + name for name in ("draw.json", "draw.pack", "elements.json", "elements.pack")]
            + [drawn + "picture"]))
        # Read from the bucket by any instance: one that never read this index reads it.
        pieces._INDEXES.clear()
        self.assertEqual(self.read("mesh", [mesh("part-b")], document), [b"mesh of part-b" + MODEL[:8]])

    def test_what_is_made_of_a_document_is_not_counted_among_the_accounts_documents(self) -> None:
        # The account's budget is of its documents (Store.commit): the pieces a page draws are the service's own.
        document = self.commit("bracket.step", MODEL)
        self.assertEqual(self.make(), 3)
        self.assertNotEqual(self.read("structure", [self.structure(document)], document), [LATER])
        kept = [key for bucket, key in self.service.s3.objects if key.startswith(f"accounts/{self.alice}/derived/")]
        self.assertEqual(len(kept), 5, kept)  # the two packs, their indexes and the picture
        self.assertEqual(int(self.service.store._account(self.alice).get("stored") or 0), len(MODEL))
        # And a commit that fits is not refused for what was made of the last.
        self.service.store.account_bytes = 2 * len(MODEL) + 1
        self.commit("second.step", MODEL + b" ")

    def test_a_read_is_asked_and_refused_as_a_computers_viewer_refuses_it(self) -> None:
        document = self.commit("bracket.step", MODEL)
        self.make()
        refused = self.ask("picture", ["x"], document)
        self.assertEqual((refused["statusCode"], payload(refused)["error"]),
                         (400, "an artifact the viewer needs to draw the document is one of structure, mesh, "
                               "elements, drawing, field, texture: 'picture' is none"))
        many = self.ask("mesh", [mesh(f"part-{at}") for at in range(derived.IDS + 1)], document)
        self.assertEqual((many["statusCode"], payload(many)["error"]),
                         (400, f"a read of the artifacts the viewer needs to draw the document names up to "
                               f"{derived.IDS} of them"))
        self.assertEqual(self.ask("mesh", ["x" * (derived.ID_LENGTH + 1)], document)["statusCode"], 400)
        for method in ("POST", "PUT", "DELETE"):
            answered = self.service.call(method, "/api/derived", token=self.token, headers=GUARD)
            self.assertEqual((answered["statusCode"], answered["headers"].get("allow")), (405, "GET, HEAD"), method)
        # A version the document is no longer in, and a read that names no document: none, and nothing made.
        self.assertEqual(self.read("structure", [self.structure(document)], document, version="0" * 64), [NONE])
        self.assertEqual(self.read("mesh", [mesh("part-a")], document, version="0" * 64), [NONE])
        self.assertEqual(self.read("mesh", [mesh("part-a")]), [NONE])
        self.assertEqual(self.service.making, [])
        # No credential, and another account's document: as its file is refused.
        self.assertEqual(self.ask("mesh", [mesh("part-a")], document, token=None)["statusCode"], 401)
        self.assertEqual(self.ask("mesh", [mesh("part-a")], token=None)["statusCode"], 401)
        bob = self.service.token(self.service.account("bob"))
        self.assertEqual(self.ask("mesh", [mesh("part-a")], document, token=bob)["statusCode"], 404)
        # A document no page draws from pieces holds none, and nothing but its picture is made of it.
        solid = self.commit("part.stl", b"solid part\nendsolid part\n")
        self.assertEqual(self.read("mesh", [mesh("part-a")], solid), [NONE])
        self.assertEqual([sent["request"]["arguments"]["what"] for _f, _a, sent in self.service.making], ["picture"])

    def test_a_drawing_is_made_as_one_piece_and_has_no_element_tables(self) -> None:
        document = self.commit("plan.dxf", b"0\nSECTION\n")
        self.assertEqual([sent["request"]["arguments"] for _f, _a, sent in self.service.making],
                         [{"what": "draw", "version": document["files"][0]["version"], "maker": pieces.maker("plan.dxf")},
                          {"what": "picture", "version": document["files"][0]["version"],
                           "maker": pieces.pictured()}])
        named = f"dxf:{document['files'][0]['version']}:plan"
        self.assertEqual(self.read("drawing", [named], document), [LATER])
        self.assertEqual(self.read("structure", [named], document), [NONE], "a drawing has no structure")
        self.make()
        self.assertEqual(self.read("drawing", [named, "dxf:0:plan"], document), [b'{"drawing": "0\nSECTION\n"}', NONE])

    def test_one_making_a_version_however_many_reads_and_none_counted_as_the_accounts(self) -> None:
        document = self.service.document(self.alice, {"bracket.step": MODEL}, location="bracket.step")
        document = {"id": document["id"], "files": document["files"]}
        self.assertEqual(self.service.making, [], "committed before the service drew any: nothing was started")
        for _ in range(5):  # its owner's pages, all at once
            self.assertEqual(self.read("structure", [self.structure(document)], document), [LATER])
            self.assertEqual(self.read("elements", [mesh("part-a")], document), [LATER])
        self.assertEqual([sent["request"]["arguments"]["what"] for _f, _a, sent in self.service.making],
                         ["draw", "elements", "picture"])
        self.assertEqual([row["kind"] for row in self.rows("run:")], ["pieces"] * 3)
        for _ in range(ACCOUNT_TASKS):  # and the account still runs as many as it may
            self.service.started(self.token, {"kind": "inspect", "source": document["id"]})
        self.make()
        self.assertEqual(self.read("mesh", [mesh("part-a")], document), [b"mesh of part-a" + MODEL[:8]])
        self.assertEqual(self.service.making, [])
        # The same bytes under the same name in another document: the pieces are those, and nothing is made.
        again = self.commit("copies/bracket.step", MODEL)
        self.assertEqual(self.service.making, [])
        self.assertEqual(self.read("mesh", [mesh("part-b")], again), [b"mesh of part-b" + MODEL[:8]])

    def test_a_task_started_for_pieces_is_no_callers_to_start(self) -> None:
        document = self.commit("bracket.step", MODEL)
        refused = self.service.post(self.token, {"kind": "pieces", "source": document["id"]})
        self.assertEqual(refused["statusCode"], 400)
        self.assertIn('"kind": "build"', payload(refused)["error"])


class VisitorTest(Drawn):
    def shared(self, name: str = "bracket.step", data: bytes = MODEL, shared: bool = True) -> dict:
        """A document nothing was ever made of: committed where no commit starts a making, as one committed before
        the service drew any, or before a build of it that makes other bytes."""
        document = self.service.document(self.alice, {name: data}, location=name, shared=shared)
        return {"id": document["id"], "files": document["files"]}

    def test_a_visitors_read_starts_what_the_commit_would_have_once(self) -> None:
        document = self.shared()
        bob = self.service.token(self.service.account("bob"))
        self.assertEqual(self.rows("pieces:"), [])
        # No one signed in opens the link: what the commit would have started is started, on its owner's account.
        self.assertEqual(self.read("structure", [self.structure(document)], document, token=None), [LATER])
        started = [(function, account, sent["kind"], sent["request"]["arguments"]["what"])
                   for function, account, sent in self.service.making]
        self.assertEqual(started, [("f-read", self.alice, "pieces", what) for what in ("draw", "elements", "picture")])
        self.assertEqual(sorted(row["sk"].split(":")[1] for row in self.rows("pieces:")),
                         ["draw", "elements", "picture"])
        self.assertEqual([row["kind"] for row in self.rows("run:")], ["pieces"] * 3, "its owner's makings")
        # Every read after it, a visitor's or another's, starts nothing: one making of each, however many ask.
        for token in (None, bob, None):
            self.assertEqual(self.read("structure", [self.structure(document)], document, token=token), [LATER])
            self.assertEqual(self.read("mesh", [mesh("part-a")], document, token=token), [LATER])
            self.assertEqual(self.read("elements", [mesh("part-a")], document, token=token), [LATER])
        self.assertEqual(len(self.service.making), 3)
        self.assertEqual(self.make(), 3)
        self.assertEqual(self.read("mesh", [mesh("part-a")], document, token=None), [b"mesh of part-a" + MODEL[:8]])
        spent = self.service.tasks.table.get(account=self.alice, sk=f"spent:read:{int(self.service.clock() // 3600)}")
        self.assertIsNotNone(spent, "run on its owner's seconds of the hour, as a commit's makings are")
        # A read of the element tables alone starts both as well: what is started is what the commit would have.
        other = self.shared("other.step", MODEL + b"other")
        self.assertEqual(self.read("elements", [mesh("part-a")], other, token=bob), [LATER])
        self.assertEqual([sent["request"]["arguments"]["what"] for _f, _a, sent in self.service.making],
                         ["draw", "elements", "picture"])

    def test_a_visitor_never_starts_again_what_was_tried(self) -> None:
        document = self.shared()
        named = self.structure(document)
        self.assertEqual(self.read("structure", [named], document, token=None), [LATER])
        # Lost: neither function ever took its task. Its owner's read would start them again a while on; a
        # visitor's finds their rows, and starts nothing however long it waits.
        for _function, _account, sent in self.service.making:
            self.service.ended(sent, {}, condition="RetriesExhausted")
        del self.service.making[:]
        self.service.clock.now += pieces.RETRY_SECONDS + 1
        for _ in range(3):
            refused = self.ask("structure", [named], document, token=None)
            self.assertEqual((refused["statusCode"], payload(refused)["error"]),
                             (501, "bracket.step is not drawn here yet: its owner's page draws it"))
            self.assertEqual(self.ask("elements", [mesh("part-a")], document, token=None)["statusCode"], 501)
        self.assertEqual(self.service.making, [])
        self.assertEqual(self.read("structure", [named], document), [LATER], "its owner's page starts them again")
        self.assertEqual(len(self.service.making), 3)
        # Canceled: the same.
        for _function, account, sent in self.service.making:
            self.service.tasks.cancel(account, sent["task"])
        del self.service.making[:]
        self.assertEqual(self.ask("structure", [named], document, token=None)["statusCode"], 501)
        self.assertEqual(self.ask("elements", [mesh("part-a")], document, token=None)["statusCode"], 501)
        self.assertEqual(self.service.making, [])
        # Failed, of a file its reader refuses: a visitor reads the reader's words, as its owner does, and what
        # was tried once is not tried again.
        broken = self.shared("broken.step", b"UNREADABLE")
        self.assertEqual(self.read("structure", [self.structure(broken)], broken, token=None), [LATER])
        self.assertEqual(self.make(), 3)
        for _ in range(2):
            refused = self.ask("structure", [self.structure(broken)], broken, token=None)
            self.assertEqual((refused["statusCode"], payload(refused)["error"]),
                             (422, "cannot read broken.step: it is no document"))
        self.assertEqual(self.service.making, [])
        # Made, and its rows gone with their day: what is kept is read, and nothing is made of it again.
        kept = self.shared("kept.step", MODEL + b"kept")
        self.assertEqual(self.read("mesh", [mesh("part-a")], kept, token=None), [LATER])
        self.make()
        for row in self.rows("pieces:"):
            self.service.tasks.table.delete({"account": self.alice, "sk": row["sk"]})
        self.assertEqual(self.read("mesh", [mesh("part-a")], kept, token=None), [b"mesh of part-a" + MODEL[:8]])
        self.assertEqual(self.read("elements", [mesh("no-part")], kept, token=None), [NONE])
        self.assertEqual(self.service.making, [])

    def test_a_visitor_of_a_document_that_is_not_shared_or_is_taken_down_starts_nothing(self) -> None:
        bob = self.service.token(self.service.account("bob"))
        private, down = self.shared("private.step", shared=False), self.shared("down.step", MODEL + b"down")
        self.service.moderation.takedown(down["id"], "copyright", "operator@example.com")
        # Who may read the document is asked before anything of it is looked at: no view of it is ever made.
        with mock.patch.object(pieces, "_View", side_effect=AssertionError("a document its asker may not read")), \
                mock.patch.object(pieces, "begin", side_effect=AssertionError("started for no reader")):
            for document in (private, down):
                for kind, name in (("structure", self.structure(document)), ("elements", mesh("part-a"))):
                    self.assertEqual(self.ask(kind, [name], document, token=None)["statusCode"], 401)
                    self.assertEqual(self.ask(kind, [name], document, token=bob)["statusCode"], 404)
        self.assertEqual(self.service.making, [])
        self.assertEqual(self.rows("pieces:") + self.rows("task:"), [])
        # Its owner reads the one taken down, and that starts it, as ever.
        self.assertEqual(self.read("structure", [self.structure(down)], down), [LATER])
        self.assertEqual(len(self.service.making), 3)

    def test_a_visitor_starts_nothing_where_its_owner_could_not_and_leaves_no_row(self) -> None:
        budget = mock.patch.dict(HOUR_SECONDS, {"build": 1200, "read": 1800})  # a deployment that gives an hour one
        budget.start()
        self.addCleanup(budget.stop)
        clock, hour = self.service.clock, f"spent:read:{int(self.service.clock() // 3600)}"
        document = self.shared()
        named = self.structure(document)
        refusal = (501, "bracket.step is not drawn here yet: its owner's page draws it")
        # Its owner's reads of the hour spent.
        self.service.tasks.table.put({"account": self.alice, "sk": hour, "seconds": HOUR_SECONDS["read"],
                                      "expires": int(clock()) + 7200})
        for _ in range(2):
            refused = self.ask("structure", [named], document, token=None)
            self.assertEqual((refused["statusCode"], payload(refused)["error"]), refusal)
        self.assertEqual((self.service.making, self.rows("pieces:")), ([], []))
        # As many makings as the account has at once.
        clock.now = (clock() // 3600 + 1) * 3600
        with contextlib.redirect_stderr(io.StringIO()):
            for n in range(ACCOUNT_MAKINGS // 3):
                self.commit(f"part{n}.step", MODEL + bytes([48 + n]))
        self.assertEqual(len(self.service.making), ACCOUNT_MAKINGS)
        refused = self.ask("elements", [mesh("part-a")], document, token=None)
        self.assertEqual((refused["statusCode"], payload(refused)["error"]), refusal)
        self.assertEqual(len(self.service.making), ACCOUNT_MAKINGS)
        self.assertEqual([row for row in self.rows("pieces:") if document["files"][0]["version"] in row["sk"]], [])
        # The account's budget of what is made full.
        self.make()
        self.service.store.account_bytes = self.service.store.made(self.alice)
        self.assertEqual(self.ask("structure", [named], document, token=None)["statusCode"], 501)
        self.assertEqual(self.service.making, [])
        # None of them left a row: once its owner can, the next visitor's read starts it.
        self.service.store.account_bytes = 2**30
        self.assertEqual(self.read("structure", [named], document, token=None), [LATER])
        self.assertEqual(len(self.service.making), 3)

    def test_a_visitor_reads_what_its_owners_page_started(self) -> None:
        document = self.shared()
        bob = self.service.token(self.service.account("bob"))
        self.assertEqual(self.read("structure", [self.structure(document)], document), [LATER])
        self.assertEqual(len(self.service.making), 3)
        self.assertEqual(self.read("mesh", [mesh("part-a")], document, token=None), [LATER])
        self.assertEqual(self.read("elements", [mesh("part-a")], document, token=bob), [LATER])
        self.assertEqual(len(self.service.making), 3)
        self.make()
        self.assertEqual(self.read("mesh", [mesh("part-a")], document, token=None), [b"mesh of part-a" + MODEL[:8]])
        self.assertEqual(json.loads(self.read("elements", [mesh("part-a")], document, token=bob)[0]),
                         {"faces": {"1": {"of": "part-a"}}})
        # Not shared any more: as its file.
        self.service.call("POST", f"/api/documents/{document['id']}/share", token=self.token, headers=GUARD,
                          body=b'{"shared": false}')
        self.assertEqual(self.ask("mesh", [mesh("part-a")], document, token=None)["statusCode"], 401)
        self.assertEqual(self.ask("mesh", [mesh("part-a")], document, token=bob)["statusCode"], 404)

    def test_a_commit_makes_a_shared_documents_pieces_for_its_visitors(self) -> None:
        document = self.commit("bracket.step", MODEL, shared=True)
        self.make()
        self.assertEqual(self.read("mesh", [mesh("part-b")], document, token=None), [b"mesh of part-b" + MODEL[:8]])

    def test_a_document_taken_down_is_drawn_for_its_owner_alone(self) -> None:
        document = self.commit("bracket.step", MODEL, shared=True)
        self.make()
        self.service.moderation.takedown(document["id"], "copyright", "operator@example.com")
        self.assertEqual(self.ask("mesh", [mesh("part-b")], document, token=None)["statusCode"], 401)
        self.assertEqual(self.read("mesh", [mesh("part-b")], document), [b"mesh of part-b" + MODEL[:8]])


class VersionTest(Drawn):
    def test_a_new_version_reads_no_piece_of_the_last_and_stops_its_making(self) -> None:
        first = self.commit("bracket.step", MODEL)
        was = [sent["task"] for _f, _a, sent in self.service.making]
        second = self.commit("bracket.step", b"ISO-10303-21; a longer bracket\n")
        self.assertEqual(second["id"], first["id"])
        self.assertEqual([self.service.stopping(self.alice, ident) for ident in was], [True, True, True])
        for _ in was:  # its functions, reached after the commit, make nothing
            self.service.run(self.scratch, self.python, making=True)
        self.assertEqual(starts(self.log), [])
        self.assertEqual(self.held(pieces.prefix(self.alice)), [])
        # The page of the version before asks by that version's names: none, and nothing is made of it.
        self.assertEqual(self.read("structure", [self.structure(first)], first), [NONE])
        self.assertEqual(self.read("mesh", [mesh("part-a")], first), [NONE])
        self.assertEqual(self.make(), 3)
        self.assertEqual(self.read("structure", [self.structure(first)], second), [NONE])
        structure, = self.read("structure", [self.structure(second)], second)
        self.assertEqual(json.loads(structure)["of"], "ISO-10303-21; a long")
        self.assertEqual(self.read("mesh", [mesh("part-a")], second), [b"mesh of part-aISO-1030"])
        self.assertEqual({key.split("/")[3] for key in self.held(pieces.prefix(self.alice))},
                         {second["files"][0]["version"]}, "what was made is of the new version's bytes alone")

    def test_a_making_that_ran_on_is_kept_by_its_own_bytes_and_read_by_its_version_alone(self) -> None:
        first = self.commit("bracket.step", MODEL)
        self.make()
        second = self.commit("bracket.step", b"ISO-10303-21; a longer bracket\n")
        self.assertEqual(self.read("mesh", [mesh("part-a")], second), [LATER], "the last version's is no piece of it")
        self.make()
        self.assertEqual(self.read("mesh", [mesh("part-a")], second), [b"mesh of part-aISO-1030"])
        self.assertEqual(self.read("mesh", [mesh("part-a")], first), [NONE])

    def test_the_sweep_takes_the_pieces_of_bytes_no_document_names_and_an_earlier_builds(self) -> None:
        first = self.commit("bracket.step", MODEL)
        self.make()
        old = pieces.folder(self.alice, first["files"][0]["version"], "bracket.step")
        second = self.commit("bracket.step", b"ISO-10303-21; a longer bracket\n")
        self.make()
        new = pieces.folder(self.alice, second["files"][0]["version"], "bracket.step")
        stale = new.replace(f"/{pieces.maker('part.step')}/", "/0123456789abcdef/") + "draw.pack"
        self.service.s3.put_object(Bucket=BUCKET, Key=stale, Body=b"what an earlier build made")
        self.assertEqual(len(self.held(old)), 4)
        self.service.clock.now += self.service.store.grace + 60
        self.service.scheduled()
        self.assertEqual(self.held(old), [], "the version a commit left behind: its pieces go with its bytes")
        self.assertEqual(len(self.held(new)), 4)
        self.assertNotIn(stale, self.held(pieces.prefix(self.alice)))
        self.assertEqual(self.read("mesh", [mesh("part-a")], second), [b"mesh of part-aISO-1030"])
        # A deleted document's go the same way; and an account's deletion takes everything of it.
        self.service.call("DELETE", f"/api/documents/{second['id']}", token=self.token, headers=GUARD)
        self.service.clock.now += self.service.store.grace + 60
        self.service.scheduled()
        self.assertEqual(self.held(pieces.prefix(self.alice)), [])

    def test_what_a_sweep_took_is_made_again_though_an_instance_still_knows_its_index(self) -> None:
        first = self.commit("bracket.step", MODEL, shared=True)
        self.make()
        self.assertEqual(self.read("mesh", [mesh("part-a")], first), [b"mesh of part-a" + MODEL[:8]])  # its index read
        self.service.call("DELETE", f"/api/documents/{first['id']}", token=self.token, headers=GUARD)
        self.service.clock.now += self.service.store.grace + 60
        self.service.scheduled()
        self.assertEqual(self.held(pieces.prefix(self.alice)), [])
        # The same bytes committed again, in an instance that read their index before the sweep: made again.
        again = self.commit("bracket.step", MODEL, shared=True)
        self.assertEqual([sent["request"]["arguments"]["what"] for _f, _a, sent in self.service.making],
                         ["draw", "elements", "picture"])
        self.assertEqual(self.read("mesh", [mesh("part-a")], again), [LATER])
        self.make()
        self.assertEqual(self.read("mesh", [mesh("part-a")], again), [b"mesh of part-a" + MODEL[:8]])
        # And where nothing was committed since: a read that meets the pack gone asks again how things stand, so a
        # visitor is told as of any document nothing was made of, and its owner's read starts it.
        for key in self.held(pieces.prefix(self.alice)):
            del self.service.s3.objects[(BUCKET, key)]
        self.assertEqual(self.ask("mesh", [mesh("part-a")], again, token=None)["statusCode"], 501)
        self.assertEqual(self.service.making, [])
        self.assertEqual(self.read("elements", [mesh("part-a")], again), [LATER])
        self.assertEqual(len(self.service.making), 3)
        self.make()
        self.assertEqual(self.read("mesh", [mesh("part-a")], again, token=None), [b"mesh of part-a" + MODEL[:8]])

    def test_an_accounts_deletion_takes_its_pieces_and_their_rows(self) -> None:
        self.commit("bracket.step", MODEL)
        self.make()
        self.commit("other.step", b"ISO-10303-21; another\n")
        self.assertTrue(self.held(pieces.prefix(self.alice)) and self.rows("pieces:") and self.rows("drawn:"))
        session = self.service.session(self.alice)
        gone = self.service.call("DELETE", "/v1/account", cookies=[session], headers=JSON_SAME,
                                 body=b'{"confirm": "alice@example.com"}')
        self.assertEqual(gone["statusCode"], 204, gone)
        self.service.sweeps()
        self.assertEqual(self.held(f"accounts/{self.alice}/"), [])
        self.assertEqual(self.rows("pieces:") + self.rows("drawn:") + self.rows("task:"), [])


class LimitsTest(Drawn):
    def test_an_account_has_so_many_makings_at_once_and_the_rest_wait_for_their_page(self) -> None:
        self.assertEqual(ACCOUNT_MAKINGS, 6)
        with contextlib.redirect_stderr(io.StringIO()) as logged:
            first, second, third = (self.commit(f"part{n}.step", MODEL + bytes([48 + n])) for n in range(3))
        # Two documents' pieces are being made: the third's commit stands, and started nothing.
        self.assertEqual(len(self.service.making), ACCOUNT_MAKINGS)
        self.assertIn(f"nothing made at the commit of {third['id']}", logged.getvalue())
        self.assertNotIn("Traceback", logged.getvalue())
        for _ in range(3):  # its owner's page is told "not yet" and asks again; nothing is started meanwhile
            self.assertEqual(self.read("structure", [self.structure(third)], third), [LATER])
            self.assertEqual(self.read("elements", [mesh("part-a")], third), [LATER])
        self.assertEqual(len(self.service.making), ACCOUNT_MAKINGS)
        # The account's own tasks are counted apart: as many as it may still run.
        for _ in range(ACCOUNT_TASKS):
            self.service.started(self.token, {"kind": "inspect", "source": first["id"]})
        del self.service.invoked[:]
        # Once the first documents are drawn, the page's next read starts the third's.
        self.assertEqual(self.make(), ACCOUNT_MAKINGS)
        self.assertEqual(self.read("structure", [self.structure(third)], third), [LATER])
        self.assertEqual(self.make(), 3)
        self.assertNotEqual(self.read("structure", [self.structure(third)], third), [LATER])
        self.assertEqual(self.rows("run:pieces"), [])

    def test_makings_run_on_the_accounts_reads_of_the_hour(self) -> None:
        budget = mock.patch.dict(HOUR_SECONDS, {"build": 1200, "read": 1800})  # a deployment that gives an hour one
        budget.start()
        self.addCleanup(budget.stop)
        clock = self.service.clock
        document = self.commit("bracket.step", MODEL)
        self.assertEqual([sent["seconds"] for _f, _a, sent in self.service.making], [SECONDS["read"]] * 3)
        clock.now += 20
        self.assertEqual(self.make(), 3)
        self.assertNotEqual(self.read("structure", [self.structure(document)], document), [LATER])
        spent = self.service.tasks.table.get(account=self.alice, sk=f"spent:read:{int(clock() // 3600)}")
        self.assertAlmostEqual(int(spent["seconds"]), 60, delta=3)  # three makings, twenty seconds each
        # With the hour's reads spent, a commit stands and starts nothing, and its owner's page is told when.
        self.service.tasks.table.update({"account": self.alice, "sk": spent["sk"]}, "SET #seconds = :all",
                                        {"#seconds": "seconds"}, {":all": HOUR_SECONDS["read"]})
        with contextlib.redirect_stderr(io.StringIO()) as logged:
            late = self.commit("late.step", MODEL + b"late")
        self.assertEqual(self.service.making, [])
        self.assertIn("this account's reads have run", logged.getvalue())
        refused = self.ask("structure", [self.structure(late)], late)
        self.assertEqual(refused["statusCode"], 429, refused)
        self.assertAlmostEqual(int(refused["headers"]["retry-after"]), 3600 - 20, delta=3)
        self.assertIn(f"this account's reads have run {HOUR_SECONDS['read']} seconds this hour", payload(refused)["error"])
        self.assertEqual(self.service.post(self.token, {"kind": "inspect", "source": late["id"]})["statusCode"], 429)
        # What is drawn already is read as ever: a read of what is kept runs nothing.
        self.assertNotEqual(self.read("structure", [self.structure(document)], document), [LATER])
        # The next hour, the page's read starts it.
        clock.now = (clock() // 3600 + 1) * 3600
        self.assertEqual(self.read("structure", [self.structure(late)], late), [LATER])
        self.assertEqual(len(self.service.making), 3)


class KeptTest(Drawn):
    """How much is kept of what is made: of one version, and of an account."""

    def sizes(self, prefix: str | None = None) -> int:
        return sum(len(held["Body"]) for (bucket, key), held in self.service.s3.objects.items()
                   if bucket == BUCKET and key.startswith(prefix or pieces.prefix(self.alice)))

    def made(self) -> int:
        return self.service.store.made(self.alice)

    def test_a_pack_larger_than_its_files_share_is_not_kept(self) -> None:
        self.assertEqual((pieces.PACK_LEAST, pieces.PACK_TIMES), (64 * 2**20, 8))
        big = b"ISO-10303-21;\nPARTS a=100 b=100 big=3000\n"
        # What a page draws of it is some 3,300 bytes: more than the least kept and than so many times the file.
        with mock.patch.object(pieces, "PACK_LEAST", 1000), mock.patch.object(pieces, "PACK_TIMES", 2):
            document = self.commit("big.step", big)
            self.make()
            refused = self.ask("mesh", [mesh("big")], document)
            self.assertEqual(refused["statusCode"], 422, refused)
            self.assertRegex(payload(refused)["error"], r"^what a page draws of big\.step is 3\d\d\d bytes: 1000 bytes "
                                                        r"at most are kept$")
            self.assertEqual(payload(refused)["hint"], "open it with cad on a computer")
            # The element tables are their own pack, and small: kept.
            self.assertEqual(sorted(key.rsplit("/", 1)[1] for key in self.held(pieces.prefix(self.alice))),
                             ["elements.json", "elements.pack", "picture"])
            self.assertEqual(self.made(), self.sizes())
            self.assertEqual(self.service.making, [], "what was too large once is not made again of the same bytes")
        # The file's own size moves the limit: a file an eighth of its pack is kept whole.
        with mock.patch.object(pieces, "PACK_LEAST", 1000), mock.patch.object(pieces, "PACK_TIMES", 100):
            larger = self.commit("larger.step", big + b"again")
            self.make()
            self.assertEqual(len(self.read("mesh", [mesh("big")], larger)[0]), 3008)

    def test_what_is_kept_is_counted_on_the_account_and_a_sweep_takes_off_what_it_deletes(self) -> None:
        store = self.service.store
        self.assertEqual(self.made(), 0)
        first = self.commit("bracket.step", MODEL)
        self.assertEqual(self.made(), 0, "counted as it is kept")
        self.make()
        old = pieces.folder(self.alice, first["files"][0]["version"], "bracket.step")
        self.assertEqual(len(self.held(old)), 4)
        self.assertEqual(self.made(), self.sizes())  # the two packs, their indexes and the picture
        # An export is counted with them.
        self.service.sleeping.append(lambda: self.make())
        sent = self.service.call("GET", f"/api/documents/{first['id']}/export", token=self.token, headers=GUARD,
                                 query={"format": "stl", "version": first["files"][0]["version"]})
        self.assertEqual(sent["statusCode"], 307, sent)
        self.service.sleeping.clear()
        self.assertEqual(len(self.held(old)), 5)
        self.assertEqual(self.made(), self.sizes())
        # Made again over what is there (its index lost, its pack not): counted once.
        index = (BUCKET, old + "draw.json")
        was = len(self.service.s3.objects.pop(index)["Body"])
        pieces._INDEXES.clear()
        for row in self.rows("pieces:draw"):
            self.service.tasks.table.delete({"account": self.alice, "sk": row["sk"]})
        self.assertEqual(self.read("mesh", [mesh("part-a")], first), [LATER])
        self.make()
        self.assertEqual(len(self.service.s3.objects[index]["Body"]), was)
        self.assertEqual(self.made(), self.sizes() + was, "the index that went uncounted is the sweep's to put right")
        # Its documents are counted apart, and unmoved by any of it.
        self.assertEqual(int(store._account(self.alice).get("stored") or 0), len(MODEL))
        # A new version: what was made of the last is taken by the sweep with its bytes, and off the count; and a
        # pass that reached every key while nothing was kept sets the count to what it listed.
        second = self.commit("bracket.step", b"ISO-10303-21; a longer bracket\n")
        self.make()
        new = f"{pieces.prefix(self.alice)}{second['files'][0]['version']}/"  # its pieces and its picture
        self.assertEqual(self.made(), self.sizes() + was)
        self.service.clock.now += store.grace + 60
        self.service.scheduled()
        self.assertEqual(self.held(old), [])
        self.assertEqual(len(self.held(new)), 5)
        self.assertEqual((self.made(), self.sizes()), (self.sizes(new), self.sizes(new)))
        # A deleted document's go the same way, and the count with them.
        self.service.call("DELETE", f"/api/documents/{second['id']}", token=self.token, headers=GUARD)
        self.service.clock.now += store.grace + 60
        self.service.scheduled()
        self.assertEqual((self.held(pieces.prefix(self.alice)), self.made()), ([], 0))
        self.assertIsNone(store._account(self.alice).get("sweep_made"))

    def test_a_sweep_under_which_something_was_kept_takes_off_what_it_deleted_and_sets_nothing(self) -> None:
        store = self.service.store
        first = self.commit("bracket.step", MODEL)
        self.make()
        old = self.sizes(pieces.folder(self.alice, first["files"][0]["version"], "bracket.step"))
        self.commit("bracket.step", b"ISO-10303-21; a longer bracket\n")
        self.make()
        store.count_made(self.alice, 1000, queue=False)  # the count gone wrong, as a delete never answered leaves it
        self.assertEqual(self.made(), self.sizes() + 1000)
        self.service.clock.now += store.grace + 60
        # Something is kept while the sweep runs (the account's mark moves): the pass does not know of it.
        self.service.s3.before_delete = lambda keys: store.count_made(self.alice, 7)
        self.service.scheduled()
        self.assertEqual(self.made(), self.sizes() + 1000 + 7, "what it deleted is off the count, and no more")
        self.assertEqual(self.sizes() + old, self.made() - 1007 + old)
        # The next pass, with nothing kept under it, sets the count to what is there.
        self.service.clock.now += store.grace + 60
        self.service.scheduled()
        self.assertEqual(self.made(), self.sizes())

    def test_a_making_is_refused_once_what_was_made_is_past_the_accounts_budget(self) -> None:
        store = self.service.store
        first = self.commit("bracket.step", MODEL)
        self.make()
        held = self.made()
        self.assertGreater(held, 0)
        # At its budget: nothing more is started, by a commit or by its owner's page, and what is kept is read.
        store.account_bytes = held
        with contextlib.redirect_stderr(io.StringIO()) as logged:
            second = self.commit("second.step", MODEL + b"2")
        self.assertEqual(self.service.making, [])
        self.assertIn(f"nothing made at the commit of {second['id']}: what was made of the account's documents",
                      logged.getvalue())
        refused = self.ask("structure", [self.structure(second)], second)
        self.assertEqual((refused["statusCode"], payload(refused)["code"]), (413, "too_large"), refused)
        self.assertEqual(payload(refused)["error"],
                         f"what was made of the account's documents for their pages holds {held} bytes of its {held} "
                         "bytes, so what a page draws of second.step is not made: delete documents it no longer "
                         "needs to make room")
        self.assertEqual(self.ask("elements", [mesh("part-a")], second)["statusCode"], 413)
        export = self.service.call("GET", f"/api/documents/{first['id']}/export", token=self.token, headers=GUARD,
                                   query={"format": "stl", "version": first["files"][0]["version"]})
        self.assertEqual((export["statusCode"], payload(export)["code"]), (413, "too_large"), export)
        self.assertIn("so bracket.step written as stl is not made", payload(export)["error"])
        self.assertEqual((self.service.making, self.rows("pieces:export")), ([], []))
        self.assertEqual(self.read("mesh", [mesh("part-a")], first), [b"mesh of part-a" + MODEL[:8]])
        # Room for a making to start, and not for what it leaves: what it left is not kept, and the making failed
        # in the budget's words.
        store.account_bytes = held + 10
        self.assertEqual(self.read("structure", [self.structure(second)], second), [LATER])
        self.assertEqual(self.make(), 3)
        self.assertEqual(self.made(), held)
        self.assertEqual(len(self.held(pieces.prefix(self.alice))), 5, "the first document's alone")
        refused = self.ask("structure", [self.structure(second)], second)
        self.assertEqual(refused["statusCode"], 422, refused)
        self.assertRegex(payload(refused)["error"],
                         rf"^what was made of the account's documents for their pages holds {held} bytes of its "
                         rf"{held + 10} bytes, and what a page draws of second\.step needs \d+ bytes more: delete "
                         r"documents it no longer needs to make room$")
        # With room, its next version is drawn.
        store.account_bytes = 2**30
        third = self.commit("second.step", MODEL + b"3")
        self.make()
        self.assertEqual(self.read("mesh", [mesh("part-a")], third), [b"mesh of part-a" + MODEL[:8]])
        self.assertEqual(self.made(), self.sizes())


class FailureTest(Drawn):
    def test_a_document_its_reader_refuses_is_answered_in_the_readers_words(self) -> None:
        document = self.commit("broken.step", b"UNREADABLE")
        self.make()
        for kind, name in (("structure", self.structure(document)), ("mesh", mesh("part-a")),
                           ("elements", mesh("part-a"))):
            refused = self.ask(kind, [name], document)
            self.assertEqual((refused["statusCode"], payload(refused)),
                             (422, {"error": "cannot read broken.step: it is no document",
                                    "hint": "fix the file, or build its model again"}), kind)
        self.assertEqual(self.service.making, [], "asked once: nothing is made again of bytes its reader refused")
        # Its next version is made again.
        fixed = self.commit("broken.step", MODEL)
        self.make()
        self.assertEqual(self.read("mesh", [mesh("part-a")], fixed), [b"mesh of part-a" + MODEL[:8]])

    def test_a_making_that_never_started_is_started_again_and_one_whose_function_was_lost_says_so(self) -> None:
        document = self.commit("bracket.step", MODEL)
        # The element tables' function never took its task: said once, and started again a while on.
        _function, _account, sent = self.service.making.pop(1)
        self.service.ended(sent, {}, condition="RetriesExhausted")
        refused = self.ask("elements", [mesh("part-a")], document)
        self.assertEqual((refused["statusCode"], payload(refused)["hint"]), (422, "open it again in a moment"))
        self.assertEqual(self.read("mesh", [mesh("part-a")], document), [LATER], "what is drawn is another making")
        self.assertEqual(len(self.service.making), 2)
        self.service.clock.now += pieces.RETRY_SECONDS
        self.assertEqual(self.read("elements", [mesh("part-a")], document), [LATER])
        self.assertEqual([sent["request"]["arguments"]["what"] for _f, _a, sent in self.service.making],
                         ["draw", "picture", "elements"])
        # The function that reads the model was lost while it read: the document is not drawn here, whatever is
        # asked of it, and nothing is started again of it.
        _function, _account, sent = self.service.making.pop(0)
        self.service.took(self.alice, sent["task"])
        self.service.ended(sent, {"errorType": "Runtime.OutOfMemory"}, condition="RetriesExhausted")
        self.service.clock.now += pieces.RETRY_SECONDS
        for kind, name in (("structure", self.structure(document)), ("mesh", mesh("part-a")),
                           ("elements", mesh("part-a"))):
            refused = self.ask(kind, [name], document)
            self.assertEqual((refused["statusCode"], payload(refused)),
                             (422, {"error": "bracket.step could not be read here: its reader ran out of memory or "
                                             "of time", "hint": "open it with cad on a computer"}), kind)
        self.assertEqual(len(self.service.making), 2, "nothing is started again of what could not be read")

    def test_a_file_too_large_to_read_is_refused_by_its_size_and_never_started(self) -> None:
        with mock.patch.object(pieces, "MAX_SOURCE", 10):
            document = self.commit("bracket.step", MODEL)
            self.assertEqual(self.service.making, [])
            refused = self.ask("structure", [self.structure(document)], document)
        self.assertEqual((refused["statusCode"], payload(refused)),
                         (422, {"error": f"bracket.step is {len(MODEL)} bytes: the hosted service draws a document "
                                         "of 10 bytes at most", "hint": "open it with cad on a computer"}))

    def test_what_a_function_left_is_checked_before_it_is_kept(self) -> None:
        document = self.commit("bracket.step", MODEL + b"OUTSIDE")
        self.make()
        self.assertEqual([key.rsplit("/", 1)[1] for key in self.held(pieces.prefix(self.alice))], ["picture"],
                         "an index that names past its pack keeps nothing")
        refused = self.ask("structure", [self.structure(document)], document)
        self.assertEqual(refused["statusCode"], 422, refused)
        self.assertIn("its index names what is no piece of its pack", payload(refused)["error"])

    def test_a_deployment_without_the_cad_functions_draws_nothing_and_says_so(self) -> None:
        document = self.commit("bracket.step", MODEL)
        self.service.app.tasks = None
        refused = self.ask("structure", [self.structure(document)], document)
        self.assertEqual(refused["statusCode"], 501, refused)
        self.assertIn("/api/derived is not offered by this deployment", payload(refused)["error"])


class AnswerTest(Drawn):
    """One answer's size: a function's answer is at most about 6 MB."""

    BIG = b"ISO-10303-21;\nPARTS a=100 b=100 big=3000 c=100\n"

    def test_an_answer_carries_as_much_as_it_may_and_leaves_the_rest_for_later(self) -> None:
        document = self.commit("big.step", self.BIG)
        self.make()
        names = [mesh(key) for key in ("a", "b", "big", "c")]
        with mock.patch.object(pieces, "ANSWER_BYTES", 2000):
            first = self.read("mesh", names, document)
            self.assertEqual([len(each) if isinstance(each, bytes) else each for each in first],
                             [108, 108, LATER, LATER], "what does not fit is for later, and every name after it")
            # A page asks for what was left first: one piece longer than an answer is read from the bucket, by a
            # link to the same answer written there.
            sent = self.ask("mesh", names[2:], document)
            self.assertEqual((sent["statusCode"], sent["headers"]["cache-control"]), (307, "no-store"))
            body, kind = self.service.s3.fetch(sent["headers"]["location"])
            self.assertEqual(kind, "application/octet-stream")
            big, rest = framed(body, 2)
            self.assertEqual((len(big), big[:11], rest), (3008, b"mesh of big", LATER))
            self.assertEqual(self.read("mesh", names[3:], document), [first[0].replace(b"of a", b"of c")])
            # The header a caller asks shorter answers with is honoured below that, as a computer's is.
            short = self.read("mesh", names[:2], document, headers={"x-cad-answer-bytes": "150"})
            self.assertEqual([len(each) if isinstance(each, bytes) else each for each in short], [108, LATER])
        self.assertEqual([len(each) for each in self.read("mesh", names, document)], [108, 108, 3008, 108])

    def test_a_long_piece_is_copied_within_the_bucket_where_s3_copies_a_part(self) -> None:
        document = self.commit("big.step", self.BIG)
        self.make()
        with mock.patch.object(pieces, "ANSWER_BYTES", 2000), mock.patch.object(pieces, "_PART", 1000):
            with mock.patch.object(self.service.s3, "complete_multipart_upload",
                                   side_effect=lambda **sent: self._completed(**sent)):
                alone = self.ask("mesh", [mesh("big")], document)
                both = self.ask("mesh", [mesh("big"), mesh("c")], document)
        for sent, count in ((alone, 1), (both, 2)):
            self.assertEqual(sent["statusCode"], 307)
            found = framed(self.service.s3.fetch(sent["headers"]["location"])[0], count)
            self.assertEqual((len(found[0]), found[1:]), (3008, [LATER] * (count - 1)))
        self.assertEqual(self.service.s3.uploads, {})
        self.assertTrue(all(key.startswith("tmp/answers/") for key in self.held("tmp/answers/")))

    def _completed(self, *, Bucket, Key, UploadId, MultipartUpload) -> dict:
        held = self.service.s3.uploads.pop(UploadId)
        self.service.s3.objects[(Bucket, Key)] = {
            "Body": b"".join(held["parts"][each["PartNumber"]] for each in MultipartUpload["Parts"]),
            "ContentType": held["type"], "LastModified": self.service.clock()}
        return {}


class ExportTest(Drawn):
    def export(self, document: dict, format_: str, *, token: str | None = "", guard: bool = True, **more):
        version = more.pop("version", document["files"][0]["version"])
        return self.service.call("GET", f"/api/documents/{document['id']}/export",
                                 token=self.token if token == "" else token, headers=GUARD if guard else {},
                                 query={"format": format_, **({"version": version} if version else {})}, **more)

    def test_an_export_is_written_once_by_the_read_function_and_answered_by_a_link(self) -> None:
        document = self.commit("parts/bracket.step", MODEL)
        self.make()
        self.service.sleeping.append(lambda: self.make())  # the function runs while the request waits
        sent = self.export(document, "stl")
        self.assertEqual((sent["statusCode"], sent["headers"]["x-cad-version"]),
                         (307, document["files"][0]["version"]))
        body, kind = self.service.s3.fetch(sent["headers"]["location"])
        self.assertEqual((body, kind), (b"written as stl: " + MODEL, "model/stl"))
        ran = starts(self.log)[-1]
        self.assertEqual(json.loads(ran["argv"][1]), {"what": "export", "format": "stl", "document": document["id"],
                                                      "version": document["files"][0]["version"],
                                                      "maker": pieces.maker("part.step")})
        # Kept: asked again, by its owner or a visitor, it is read and nothing is written.
        self.service.sleeping.clear()
        self.service.call("POST", f"/api/documents/{document['id']}/share", token=self.token, headers=GUARD,
                          body=b'{"shared": true}')
        for token in ("", None):
            self.assertEqual(self.export(document, "stl", token=token)["statusCode"], 307)
        self.assertEqual(self.service.making, [])
        # Its own format is its own file, which nothing writes.
        own = self.export(document, "step", token=None)
        self.assertEqual(own["statusCode"], 307)
        self.assertEqual(self.service.s3.fetch(own["headers"]["location"]), (MODEL, "model/step"))
        self.assertEqual(self.service.making, [])
        # A visitor's asking writes nothing its owner's did not.
        refused = self.export(document, "glb", token=None)
        self.assertEqual((refused["statusCode"], payload(refused)["error"]),
                         (403, "bracket.step is not written as glb here yet: its owner's page has it written"))
        self.assertEqual(self.service.making, [])

    def test_a_files_name_reaches_the_links_header_as_no_more_than_a_name(self) -> None:
        from urllib.parse import parse_qs, urlparse

        def said(document: dict, format_: str) -> str:
            sent = self.export(document, format_)
            self.assertEqual(sent["statusCode"], 307, sent)
            found, = parse_qs(urlparse(sent["headers"]["location"]).query)["response-content-disposition"]
            self.assertTrue(found.isascii() and found.isprintable() and found.count('"') == 2, found)
            return found

        # A quote, a semicolon and letters past ASCII, which a commit takes in a name.
        document = self.commit('we"ird; x=1 é部.step', MODEL)
        self.make()
        self.service.sleeping.append(lambda: self.make())
        for format_, suffix in (("stl", ".stl"), ("step", ".step")):  # written by the function, and its own file
            self.assertEqual(said(document, format_), 'attachment; filename="we_ird; x=1 __' + suffix + '"; '
                             "filename*=UTF-8''we%22ird%3B%20x%3D1%20%C3%A9%E9%83%A8" + suffix)
        # A line's end, which the documents API refuses in a name and the store itself does not: no header of its
        # own, whatever wrote the record.
        odd = self.service.document(self.alice, {"a\r\nSet-Cookie: y=2.step": MODEL + b"odd"}, location="odd.step")
        self.assertEqual(said({"id": odd["id"], "files": odd["files"]}, "step"),
                         'attachment; filename="a__Set-Cookie: y=2.step"; '
                         "filename*=UTF-8''a__Set-Cookie%3A%20y%3D2.step")

    def test_an_export_is_refused_as_a_computers_viewer_refuses_it(self) -> None:
        document = self.commit("bracket.step", MODEL)
        self.assertEqual(self.export(document, "stl", guard=False)["statusCode"], 403)
        refused = self.export(document, "dxf")
        self.assertEqual((refused["statusCode"], payload(refused)["error"]),
                         (400, "a step is exported as step, stl, threemf, glb, xbf, not dxf"))
        self.assertEqual(self.export(document, "stl", version="")["statusCode"], 400)
        moved = self.export(document, "stl", version="0" * 64)
        self.assertEqual((moved["statusCode"], payload(moved)["code"], payload(moved)["version"]),
                         (409, "moved", document["files"][0]["version"]))
        self.assertEqual(self.export(document, "stl", token=None)["statusCode"], 401)

    def test_an_export_not_written_in_time_says_to_ask_again_and_one_refused_says_why(self) -> None:
        document = self.commit("bracket.step", MODEL)
        self.make()
        waiting = self.export(document, "stl")
        self.assertEqual((waiting["statusCode"], waiting["headers"]["retry-after"]), (503, "2"))
        self.assertEqual(self.export(document, "stl")["statusCode"], 503)
        self.assertEqual(len(self.service.making), 1, "one writing however often it is asked")
        self.make()
        self.assertEqual(self.export(document, "stl")["statusCode"], 307)
        broken = self.commit("broken.step", b"UNREADABLE")
        self.service.making.clear()
        self.service.sleeping.append(lambda: self.make())
        refused = self.export(broken, "glb")
        self.assertEqual((refused["statusCode"], payload(refused)["error"]),
                         (422, "cannot read broken.step: it is no document"))


class PictureTest(Drawn):
    """A document's picture and its count of parts, for its row of the home: a making of its own beside what its
    page draws, kept with the bytes it was made of, and said by the document's record once it is."""

    SOLID = b"solid part\nendsolid part\n"

    def rows_of(self, place: str = "recents") -> dict:
        answered = self.service.call("GET", "/api/home", token=self.token, query={"place": place})
        self.assertEqual(answered["statusCode"], 200, answered)
        return payload(answered)

    def row(self, document: dict) -> dict:
        return next(row for row in self.rows_of()["rows"] if row["id"] == document["id"])

    def thumbnail(self, document: dict, token: str | None = "") -> dict:
        return self.service.call("GET", f"/api/documents/{document['id']}/thumbnail",
                                 token=self.token if token == "" else token)

    def change(self, body: dict, token: str | None = "") -> dict:
        return self.service.call("POST", "/api/home", token=self.token if token == "" else token, headers=GUARD,
                                 body=json.dumps(body).encode())

    def uncommitted(self, name: str, data: bytes, **options) -> dict:
        """A document nothing was made of at its commit (``VisitorTest.shared``)."""
        document = self.service.document(self.alice, {name: data}, location=name, **options)
        return {"id": document["id"], "files": document["files"]}

    def changes(self) -> list[tuple[str, list[str]]]:
        return [(each["document"], each["places"]) for each in self.service.store.changes(self.alice, 0)]

    def whats(self) -> list[str]:
        return [sent["request"]["arguments"]["what"] for _f, _a, sent in self.service.making]

    @staticmethod
    def png(data: bytes, size: tuple[int, int] = (480, 320)) -> bytes:
        """The picture the stand-in draws of a file."""
        return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", *size) \
            + b"\x08\x06\x00\x00\x00 of " + data[:24]

    def named(self, document: dict, since: float | None = None) -> str:
        """The token a row names the document's picture by: when its record noted the picture, in milliseconds."""
        at = self.service.store.document(document["id"])["pictured"]["at"]
        if since is not None:
            self.assertTrue(since <= at <= self.service.clock(), (since, at))
        return str(round(at * 1000))

    def failure(self, document: dict) -> dict:
        """Why the making of the document's picture failed."""
        row, = [row for row in self.rows("pieces:picture") if document["files"][0]["version"] in row["sk"]]
        return json.loads(self.service.tasks.get(self.alice, row["task"])["error"])

    def test_a_commit_draws_the_picture_and_the_row_says_it_and_the_parts_as_each_is_kept(self) -> None:
        clock = self.service.clock
        document = self.commit("parts/bracket.step", MODEL)
        sha = document["files"][0]["version"]
        self.assertEqual(self.service.making[2][2]["request"]["arguments"],
                         {"what": "picture", "version": sha, "maker": "picture-1"})
        told, first = len(self.changes()), self.rows_of()["revision"]
        self.assertEqual((self.row(document)["picture"], self.row(document)["parts"]), (None, None))
        none = self.thumbnail(document)
        self.assertEqual((none["statusCode"], payload(none)),
                         (404, {"error": f"no picture of {document['id']}",
                                "hint": "a document's picture is drawn when a page shows it"}))
        # What its page draws is kept: its structure says how many part occurrences it holds (two of each of the
        # stand-in's two parts), and the home is told, by a change of the document in the places that list it.
        self.service.run(self.scratch, self.python, making=True)
        self.assertEqual((self.row(document)["picture"], self.row(document)["parts"]), (None, 4))
        self.assertEqual(self.changes()[told:], [(document["id"], ["recents"])])
        counted = self.rows_of()["revision"]
        self.assertNotEqual(counted, first, "the place reads otherwise: a home's page reads its rows again")
        self.service.run(self.scratch, self.python, making=True)  # its element tables: nothing a row says
        self.assertEqual(len(self.changes()), told + 1)
        # Its picture is kept: the row names it by a token, and the home is told again.
        clock.now += 7
        since = clock()
        self.service.run(self.scratch, self.python, making=True)
        row = self.row(document)
        self.assertEqual((row["picture"], row["parts"]), (self.named(document, since), 4))
        self.assertEqual(self.changes()[told:], [(document["id"], ["recents"])] * 2)
        self.assertNotEqual(self.rows_of()["revision"], counted)
        # Kept under the account by the bytes it is of, under its own maker's name; and answered as a computer's
        # viewer answers a picture.
        key = f"accounts/{self.alice}/derived/{sha}/picture-1/"
        self.assertEqual([each for each in self.held(pieces.prefix(self.alice)) if "/picture-1/" in each],
                         [pieces.folder(self.alice, sha, "bracket.step", "picture") + "picture"])
        self.assertTrue(pieces.folder(self.alice, sha, "bracket.step", "picture").startswith(key))
        sent = self.thumbnail(document)
        self.assertEqual(sent["statusCode"], 200, sent)
        self.assertEqual({name: sent["headers"].get(name) for name in (
            "content-type", "cache-control", "x-content-type-options", "content-security-policy")},
            {"content-type": "image/png", "cache-control": "no-store", "x-content-type-options": "nosniff",
             "content-security-policy": "default-src 'none'; sandbox"})
        self.assertEqual(base64.b64decode(sent["body"]), self.png(MODEL))
        # Said once: a page that shows the document after tells the home nothing more, and starts nothing.
        self.assertNotEqual(self.read("structure", [self.structure(document)], document), [LATER])
        self.assertEqual(self.change({"action": "opened", "id": document["id"]})["statusCode"], 200)
        self.assertEqual((len(self.changes()), self.service.making), (told + 2, []))
        self.assertEqual(self.row(document)["picture"], row["picture"])

    def test_a_starred_documents_picture_tells_both_the_places_that_list_it(self) -> None:
        document = self.commit("part.stl", self.SOLID)
        self.change({"action": "star", "id": document["id"]})
        told = len(self.changes())
        self.make()
        self.assertEqual(self.changes()[told:], [(document["id"], ["recents", "starred"])])
        starred, = self.rows_of("starred")["rows"]
        self.assertIsNotNone(starred["picture"])

    def test_a_new_version_has_no_picture_until_its_own_is_kept(self) -> None:
        clock = self.service.clock
        first = self.commit("bracket.step", MODEL)
        self.make()
        was = self.row(first)
        self.assertEqual((was["picture"], was["parts"]), (self.named(first), 4))
        # A commit that leaves its own file the bytes it was keeps what its row says of them, and starts nothing.
        clock.now += 5
        same = self.commit("bracket.step", MODEL, shared=True)
        self.assertEqual((same["id"], self.service.making), (first["id"], []))
        self.assertEqual((self.row(first)["picture"], self.row(first)["parts"]), (was["picture"], 4))
        # Other bytes: the row says neither of them, though the last version's picture is still in the bucket, and
        # no one is answered that one.
        other = b"ISO-10303-21;\nPARTS a=10 b=10 c=10\n"
        second = self.commit("bracket.step", other)
        self.assertEqual(len(self.held(pieces.prefix(self.alice))), 5)
        self.assertEqual((self.row(second)["picture"], self.row(second)["parts"]), (None, None))
        kept = self.service.store.document(second["id"])
        self.assertEqual((kept.get("pictured"), kept.get("parts")), (None, None), "its record says nothing of them")
        self.assertEqual(self.thumbnail(second)["statusCode"], 404)
        clock.now += 5
        since = clock()
        self.make()
        now = self.row(second)
        self.assertEqual((now["picture"], now["parts"]), (self.named(second, since), 6))
        self.assertNotEqual(now["picture"], was["picture"], "a picture's address changes with it")
        self.assertEqual(base64.b64decode(self.thumbnail(second)["body"]), self.png(other))
        # The first bytes again, while what was made of them is kept: said at the commit, and nothing made.
        since = clock()
        third = self.commit("bracket.step", MODEL)
        self.assertEqual(self.service.making, [])
        self.assertEqual((self.row(third)["picture"], self.row(third)["parts"]), (self.named(third, since), 4))
        self.assertEqual(base64.b64decode(self.thumbnail(third)["body"]), self.png(MODEL))

    def test_another_document_of_the_same_bytes_is_said_at_its_commit_or_when_a_page_shows_it(self) -> None:
        self.commit("bracket.step", MODEL)
        self.make()
        told = len(self.changes())
        copy = self.commit("copies/bracket.step", MODEL)
        self.assertEqual(self.service.making, [])
        self.assertEqual((self.row(copy)["picture"] is not None, self.row(copy)["parts"]), (True, 4))
        self.assertEqual(len(self.changes()), told + 2, "its commit, then what is kept of it")
        self.assertEqual(self.changes()[-1], (copy["id"], ["recents"]))
        # One committed where no commit says it (before the service drew any): its row says it once a page shows
        # it, by its open or by its read of what it draws.
        for shows in (lambda each: self.change({"action": "opened", "id": each["id"]}),
                      lambda each: self.read("structure", [self.structure(each)], each)):
            with self.subTest(shows=shows):
                late = self.uncommitted(f"late{len(self.changes())}/bracket.step", MODEL)
                self.assertEqual((self.row(late)["picture"], self.row(late)["parts"]), (None, None))
                self.assertEqual(self.thumbnail(late)["statusCode"], 404, "as its row says: none yet")
                shows(late)
                self.assertEqual(self.thumbnail(late)["statusCode"], 200)
                self.assertEqual((self.row(late)["picture"] is not None, self.row(late)["parts"]), (True, 4))
                self.assertEqual(self.service.making, [])

    def test_a_page_that_opens_a_document_starts_its_picture_where_none_is_and_once(self) -> None:
        document = self.uncommitted("part.stl", self.SOLID)
        bob = self.service.token(self.service.account("bob"))
        self.assertEqual(self.change({"action": "opened", "id": document["id"]}, token=bob)["statusCode"], 404)
        self.assertEqual(self.service.making, [], "another account's page opens nothing of it")
        for _ in range(3):
            answered = self.change({"action": "opened", "id": document["id"]})
            self.assertEqual((answered["statusCode"], payload(answered)["row"]["picture"]), (200, None))
        self.assertEqual(self.whats(), ["picture"], "one making however often it is opened")
        self.assertEqual(self.make(), 1)
        answered = self.change({"action": "opened", "id": document["id"]})
        self.assertEqual(payload(answered)["row"]["picture"], self.row(document)["picture"])
        self.assertIsNotNone(self.row(document)["picture"])
        self.assertIsNone(self.row(document)["parts"], "a mesh says no count of parts")
        self.assertEqual(base64.b64decode(self.thumbnail(document)["body"]), self.png(self.SOLID))
        self.assertEqual(self.service.making, [])
        # A model opened starts its picture alone: what its page draws is started by the page's read of it.
        model = self.uncommitted("bracket.step", MODEL)
        self.change({"action": "opened", "id": model["id"]})
        self.assertEqual(self.whats(), ["picture"])
        self.assertEqual(self.read("structure", [self.structure(model)], model), [LATER])
        self.assertEqual(self.whats(), ["picture", "draw", "elements"])

    def test_a_page_sends_no_picture_of_a_document_here(self) -> None:
        sent = base64.b64encode(b"\x89PNG\r\n\x1a\nrest").decode()
        for name, data in (("bracket.step", MODEL), ("part.stl", self.SOLID), ("plan.dxf", b"0\nSECTION\n")):
            document = self.commit(name, data)
            self.make()
            was = self.thumbnail(document)["body"]
            refused = self.change({"action": "picture", "id": document["id"], "png": sent,
                                   "version": document["files"][0]["version"]})
            self.assertEqual(refused["statusCode"], 400, name)
            self.assertIn("the viewer draws the picture of a", payload(refused)["error"])
            self.assertEqual(self.thumbnail(document)["body"], was, "the service's own picture, unmoved")

    def test_every_kind_the_viewer_pictures_is_pictured_and_a_model_alone_is_counted(self) -> None:
        for name, data, whats, parts in (("bracket.step", MODEL, ["draw", "elements", "picture"], 4),
                                         ("bracket.xbf", MODEL + b"x", ["draw", "elements", "picture"], 4),
                                         ("plan.dxf", b"0\nSECTION\n", ["draw", "picture"], None),
                                         ("part.stl", self.SOLID, ["picture"], None),
                                         ("part.3mf", b"PK3", ["picture"], None),
                                         ("part.glb", b"glTF", ["picture"], None)):
            with self.subTest(name=name):
                document = self.commit(name, data)
                self.assertEqual(self.whats(), whats)
                self.make()
                row = self.row(document)
                self.assertEqual((row["picture"] is not None, row["parts"]), (True, parts))
                self.assertEqual(base64.b64decode(self.thumbnail(document)["body"]), self.png(data))

    def test_a_structure_too_long_to_read_for_a_row_is_no_count_and_is_asked_once(self) -> None:
        with mock.patch.object(pieces, "STRUCTURE_BYTES", 10):
            document = self.commit("bracket.step", MODEL)
            self.make()
            self.assertEqual((self.row(document)["picture"] is not None, self.row(document)["parts"]), (True, None))
        self.assertEqual(self.service.store.document(document["id"])["parts"],
                         {"version": document["files"][0]["version"], "count": None})
        told = len(self.changes())  # said once of these bytes: a page that shows it after asks nothing of it again
        self.assertEqual(self.change({"action": "opened", "id": document["id"]})["statusCode"], 200)
        self.assertEqual((self.row(document)["parts"], len(self.changes())), (None, told))

    def test_a_picture_is_read_by_whoever_reads_the_document_and_a_read_starts_nothing(self) -> None:
        bob = self.service.token(self.service.account("bob"))
        shared = self.commit("bracket.step", MODEL, shared=True)
        private = self.commit("private.stl", self.SOLID)
        down = self.commit("down.stl", self.SOLID + b"down", shared=True)
        self.make()
        self.service.moderation.takedown(down["id"], "copyright", "operator@example.com")
        with mock.patch.object(pieces, "begin", side_effect=AssertionError("a picture's read starts nothing")):
            for token in (None, bob, ""):
                sent = self.thumbnail(shared, token)
                self.assertEqual((sent["statusCode"], base64.b64decode(sent["body"])), (200, self.png(MODEL)))
            for document in (private, down):
                self.assertEqual(self.thumbnail(document, None)["statusCode"], 401)
                self.assertEqual(self.thumbnail(document, bob)["statusCode"], 404)
                self.assertEqual(self.thumbnail(document)["statusCode"], 200, "its owner's still")
            # One with none: 404 to whoever reads it, and nothing started by the asking.
            bare = self.uncommitted("bare.step", MODEL + b"bare", shared=True)
            for token in (None, bob, ""):
                self.assertEqual(self.thumbnail(bare, token)["statusCode"], 404)
        self.assertEqual(self.service.making, [])
        # Not shared any more: as its file.
        self.service.call("POST", f"/api/documents/{shared['id']}/share", token=self.token, headers=GUARD,
                          body=b'{"shared": false}')
        self.assertEqual(self.thumbnail(shared, None)["statusCode"], 401)
        self.assertEqual(self.thumbnail(shared, bob)["statusCode"], 404)
        for method in ("POST", "PUT", "DELETE"):
            answered = self.service.call(method, f"/api/documents/{shared['id']}/thumbnail", token=self.token,
                                         headers=GUARD)
            self.assertEqual(answered["statusCode"], 405, method)

    def test_a_visitors_page_starts_the_picture_once_as_it_starts_the_pieces(self) -> None:
        document = self.uncommitted("bracket.step", MODEL, shared=True)
        named = self.structure(document)
        self.assertEqual(self.read("structure", [named], document, token=None), [LATER])
        self.assertEqual(self.whats(), ["draw", "elements", "picture"])
        # Its picture lost (its function never took the task) while what its page draws was made: a visitor's read
        # finds the picture's row, and starts none however long after; its owner's page starts it again.
        _function, _account, sent = self.service.making.pop(2)
        self.service.ended(sent, {}, condition="RetriesExhausted")
        self.assertEqual(self.make(), 2)
        self.service.clock.now += pieces.RETRY_SECONDS + 1
        for _ in range(2):
            self.assertNotEqual(self.read("structure", [named], document, token=None), [LATER])
        self.assertEqual(self.service.making, [])
        self.assertEqual((self.row(document)["picture"], self.row(document)["parts"]), (None, 4))
        self.assertNotEqual(self.read("structure", [named], document), [LATER])
        self.assertEqual(self.whats(), ["picture"])
        self.make()
        self.assertEqual(self.thumbnail(document, None)["statusCode"], 200)
        # And where no row of it is there (nothing ever tried it, or its day is gone): a visitor's read of what the
        # page draws starts it, once, on its owner's account.
        other = self.uncommitted("other.step", MODEL + b"other", shared=True)
        self.assertEqual(self.read("structure", [self.structure(other)], other, token=None), [LATER])
        _function, _account, sent = self.service.making.pop(2)
        row, = [row for row in self.rows("pieces:picture") if other["files"][0]["version"] in row["sk"]]
        for sk in (row["sk"], f"run:{sent['task']}", f"task:{sent['task']}"):
            self.service.tasks.table.delete({"account": self.alice, "sk": sk})
        self.assertEqual(self.make(), 2)
        for _ in range(2):
            self.assertNotEqual(self.read("structure", [self.structure(other)], other, token=None), [LATER])
        self.assertEqual(self.whats(), ["picture"])
        self.assertEqual([row["kind"] for row in self.rows("run:")], ["pieces"])

    def test_what_a_function_left_as_a_picture_is_checked_before_it_is_kept(self) -> None:
        small = self.commit("small.stl", b"solid SMALLPICTURE\n")
        long = self.commit("long.stl", b"solid LONGPICTURE\n")
        refused = self.commit("refused.stl", b"solid UNPICTURED\n")
        self.assertEqual(self.make(), 3)
        self.assertEqual((self.held(pieces.prefix(self.alice)), self.service.store.made(self.alice)), ([], 0))
        self.assertEqual(self.failure(small), {
            "reason": "internal_error", "message": "the task's function left no answer to keep: its picture is no "
                                                   "PNG of a card's size"})
        size = len(self.png(b"solid LONGPICTURE\n")) + 2**20
        self.assertEqual(self.failure(long), {
            "reason": "too_large", "message": f"the picture of long.stl is {size} bytes: {pieces.PICTURE_BYTES} bytes "
                                              "at most are kept"})
        self.assertEqual(self.failure(refused)["reason"], "unreadable")
        for document in (small, long, refused):
            self.assertEqual((self.row(document)["picture"], self.thumbnail(document)["statusCode"]), (None, 404))
        # One its reader refused, or too long, is not drawn again of the same bytes; one the service could not keep
        # is, a while on, when a page shows it.
        self.service.clock.now += pieces.RETRY_SECONDS + 1
        for document in (long, refused):
            self.change({"action": "opened", "id": document["id"]})
        self.assertEqual(self.service.making, [])
        self.change({"action": "opened", "id": small["id"]})
        self.assertEqual(self.whats(), ["picture"])

    def test_a_pictures_bytes_are_counted_and_held_to_the_accounts_budget_of_what_is_made(self) -> None:
        store = self.service.store
        first = self.commit("part.stl", self.SOLID)
        self.make()
        held = len(self.png(self.SOLID))
        self.assertEqual(store.made(self.alice), held)
        # At its budget: no picture is started, by a commit or by a page that opens the document.
        store.account_bytes = held
        with contextlib.redirect_stderr(io.StringIO()) as logged:
            second = self.commit("second.stl", self.SOLID + b"2")
            answered = self.change({"action": "opened", "id": second["id"]})
        self.assertEqual((answered["statusCode"], payload(answered)["row"]["picture"]), (200, None))
        self.assertEqual(self.service.making, [])
        self.assertIn(f"nothing made at the commit of {second['id']}: what was made of the account's documents",
                      logged.getvalue())
        self.assertIn(f"no picture started of {second['id']}", logged.getvalue())
        self.assertIn("so the picture of second.stl is not made", logged.getvalue())
        self.assertNotIn("Traceback", logged.getvalue())
        # Room to start one, and not for what it leaves: not kept.
        store.account_bytes = held + 10
        self.change({"action": "opened", "id": second["id"]})
        self.assertEqual(self.make(), 1)
        self.assertEqual((store.made(self.alice), len(self.held(pieces.prefix(self.alice)))), (held, 1))
        self.assertEqual(self.failure(second)["reason"], "too_large")
        self.assertEqual(self.row(second)["picture"], None)
        self.assertIsNotNone(self.row(first)["picture"])

    def test_the_sweep_takes_a_picture_with_the_bytes_it_is_of_and_an_earlier_builds(self) -> None:
        store = self.service.store
        first = self.commit("part.stl", self.SOLID)
        self.make()
        old = pieces.folder(self.alice, first["files"][0]["version"], "part.stl", "picture") + "picture"
        second = self.commit("part.stl", self.SOLID + b"again")
        self.make()
        new = pieces.folder(self.alice, second["files"][0]["version"], "part.stl", "picture") + "picture"
        stale = new.replace("/picture-1/", "/picture-0/")
        self.service.s3.put_object(Bucket=BUCKET, Key=stale, Body=b"what an earlier build drew")
        self.assertEqual(self.held(pieces.prefix(self.alice)), sorted([old, new, stale]))
        self.service.clock.now += store.grace + 60
        self.service.scheduled()
        self.assertEqual(self.held(pieces.prefix(self.alice)), [new])
        self.assertEqual(store.made(self.alice), len(self.png(self.SOLID + b"again")))
        self.assertEqual(self.thumbnail(second)["statusCode"], 200)
        # A sweep that took a picture its record still says (the bytes left and committed again within the
        # grace is not that; this is a picture deleted under it): the read finds none, and says so.
        del self.service.s3.objects[(BUCKET, new)]
        self.assertEqual(self.thumbnail(second)["statusCode"], 404)

    def test_what_a_row_says_is_written_only_of_the_bytes_the_document_still_is(self) -> None:
        store = self.service.store
        first = self.commit("bracket.step", MODEL)
        self.make()
        stale = store.document(first["id"])
        second = self.commit("bracket.step", MODEL + b"next")
        told = len(self.changes())
        # A making of the last version that ends after the commit, or a page that still shows it: nothing is
        # said of the document as it is now.
        stale.pop("pictured"), stale.pop("parts")
        self.assertEqual(pieces.noted(self.service.tasks, stale), stale)
        now = store.document(second["id"])
        self.assertEqual((now.get("pictured"), now.get("parts"), len(self.changes())), (None, None, told))
        sha = second["files"][0]["version"]
        self.assertIsNone(store.change(self.alice, second["id"], {"parts": {"version": "0" * 64, "count": 9}},
                                       ["recents"], own="0" * 64))
        self.assertIsNone(store.change(self.alice, "00000000-0000-4000-8000-000000000000", {"parts": {}}, ["recents"],
                                       own=sha), "a document deleted meanwhile is no error")
        self.assertEqual(len(self.changes()), told)
        written = store.change(self.alice, second["id"], {"parts": {"version": sha, "count": 9}}, ["recents"], own=sha)
        self.assertEqual((written["parts"]["count"], len(self.changes())), (9, told + 1))
        self.assertEqual(self.row(second)["parts"], 9)

    def test_a_row_says_a_picture_and_a_count_of_the_bytes_the_document_is_and_of_this_builds_alone(self) -> None:
        sha = "a" * 64
        record = {"files": [{"name": "bracket.step", "version": sha}],
                  "pictured": {"version": sha, "by": pieces.pictured(), "at": 12.3456},
                  "parts": {"version": sha, "count": 7}}
        self.assertEqual(pieces.said(record), {"picture": "12346", "parts": 7})
        self.assertEqual(pieces.said({**record, "files": [{"name": "bracket.step", "version": "b" * 64}]}),
                         {"picture": None, "parts": None}, "of other bytes")
        self.assertEqual(pieces.said({**record, "pictured": {**record["pictured"], "by": "picture-0"}}),
                         {"picture": None, "parts": 7}, "a picture an earlier build drew, which nothing reads")
        self.assertEqual(pieces.said({"files": record["files"]}), {"picture": None, "parts": None})
        self.assertEqual(pieces.said({**record, "parts": {"version": sha, "count": None}})["parts"], None)

    def test_a_document_too_large_to_read_has_no_picture_started(self) -> None:
        with mock.patch.object(pieces, "MAX_SOURCE", 10):
            document = self.commit("part.stl", self.SOLID)
            self.change({"action": "opened", "id": document["id"]})
        self.assertEqual(self.service.making, [])

    def test_a_commit_that_starts_some_of_its_makings_knows_them_and_a_new_version_stops_them(self) -> None:
        self.commit("first.step", MODEL)
        self.commit("plan.dxf", b"0\nSECTION\n")
        self.assertEqual(len(self.service.making), ACCOUNT_MAKINGS - 1)
        # One making is left of those the account has at once: the next commit starts its first, and no more.
        with contextlib.redirect_stderr(io.StringIO()) as logged:
            third = self.commit("third.step", MODEL + b"3")
        self.assertEqual(self.whats()[ACCOUNT_MAKINGS - 1:], ["draw"])
        self.assertIn(f"not all made at the commit of {third['id']}", logged.getvalue())
        task = self.service.making[-1][2]["task"]
        with contextlib.redirect_stderr(io.StringIO()):
            self.commit("third.step", MODEL + b"4")
        self.assertTrue(self.service.stopping(self.alice, task), "what its last commit started, though not all of it")


class SameTest(unittest.TestCase):
    def test_the_service_and_its_functions_name_what_they_make_alike(self) -> None:
        self.assertEqual((pieces.MADE, pieces.maker("part.step"), pieces.maker("plan.dxf")),
                         (program.MADE, program.maker("part.step"), program.maker("plan.dxf")))
        self.assertNotEqual(pieces.maker("part.step"), pieces.maker("plan.dxf"))
        self.assertEqual(pieces.kept(f"{'a' * 64}/{pieces.maker('part.step')}/0123/draw.pack"), ("a" * 64, True))
        self.assertEqual(pieces.kept(f"{'a' * 64}/{'0' * 16}/0123/draw.pack"), ("a" * 64, False))
        # A picture is its own maker's, whatever makes the pieces: one number, the service's and its functions'.
        self.assertEqual((pieces.PICTURED, pieces.pictured()), (program.PICTURED, program.pictured()))
        self.assertEqual(pieces.kept(f"{'a' * 64}/{pieces.pictured()}/0123/picture"), ("a" * 64, True))
        self.assertEqual(pieces.kept(f"{'a' * 64}/picture-0/0123/picture"), ("a" * 64, False))
        self.assertIsNone(pieces.kept("something/else"))


class TemplateTest(unittest.TestCase):
    def test_the_stack_lets_the_service_keep_and_read_what_it_draws_and_no_function_of_an_accounts_code(self) -> None:
        template = (REPO_ROOT / "apps" / "hosted" / "template.yaml").read_text(encoding="utf-8")

        def resource(logical: str) -> str:
            return re.search(rf"\n  {logical}:.*?\n(?=  \S|\S)", template, re.S).group(0)

        policy = resource("TasksPolicy")
        self.assertIn('Action: [s3:GetObject, s3:PutObject]\n            Resource: [!Sub '
                      '"${Bucket.Arn}/accounts/*/derived/*", !Sub "${Bucket.Arn}/tmp/answers/*"]', policy)
        self.assertIn('Action: s3:AbortMultipartUpload\n            Resource: !Sub "${Bucket.Arn}/tmp/answers/*"',
                      policy)
        self.assertTrue(pieces.prefix("a").startswith("accounts/a/derived/") and pieces.COMPOSED == "tmp/answers/")
        # A build's document is committed by the finish function, which starts what its page draws: it knows the
        # CAD functions as the API does.
        finish = resource("Finish")
        self.assertIn('BUILD_FUNCTION: !Sub "cad-fun-${Stage}-build"', finish)
        self.assertIn('READ_FUNCTION: !Sub "cad-fun-${Stage}-read"', finish)
        # The sweeper, which deletes them, lists and deletes under an account; a CAD function's one way out reaches
        # none of them (it leaves what it made under its task's prefix, test_aws_tasks.py).
        sweeper = resource("SweeperRole")
        self.assertIn('Action: s3:DeleteObject\n                Resource: !Sub "${Bucket.Arn}/accounts/*"', sweeper)
        self.assertNotIn("derived", resource("WorkBucketEndpoint"))
        # A link's answer is read by a page from another origin, as a file's bytes are.
        self.assertIn("AllowedMethods: [GET, HEAD, PUT]", resource("Bucket"))


@unittest.skipUnless(LINUX and _libcad.library() is not None and importlib.util.find_spec("numpy"),
                     "this checkout has no native library, or this Python no numpy for the reader")
class RealTest(unittest.TestCase):
    """The functions' own program, run for real on a model of the engine's fixtures."""

    def test_the_program_leaves_what_libcad_makes_of_the_file_by_the_services_names(self) -> None:
        import cad._libcad

        folder = temporary_directory(prefix="pieces-real-")
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "work").mkdir()
        placed = root / "work" / "plate.xbf"
        placed.write_bytes((FIXTURES / "xbf9_plate.xbf").read_bytes())
        version = hashlib.sha256(placed.read_bytes()).hexdigest()
        environment = {name: os.environ[name] for name in ("PATH", "LD_LIBRARY_PATH") if os.environ.get(name)}
        environment.update({"HOME": str(root / "home"), "TMPDIR": str(root), "CAD_STATE_DIR": str(root / "state"),
                            "CAD_CACHE_DIR": str(root / "cache"), "CAD_RUNTIME_DIR": str(root / "run"),
                            "CAD_READER": "0", "CAD_TELEMETRY": "0", "CAD_UPDATE_CHECK": "0",
                            "PYTHONPATH": os.pathsep.join(sys.path)})

        def run(asked: dict) -> dict:
            ran = subprocess.run([sys.executable, program.__file__, "plate.xbf", json.dumps(asked)],
                                 cwd=root / "work", env=environment, capture_output=True, text=True, timeout=300)
            said = json.loads(ran.stdout.strip().splitlines()[-1])
            self.assertEqual((ran.returncode, said["ok"]), (0, True), f"{said} {ran.stderr[-2000:]}")
            return said

        def left(what: str) -> dict[tuple[str, str], bytes]:
            pack = (root / "work" / ".out" / f"{what}.pack").read_bytes()
            listed = json.loads((root / "work" / ".out" / f"{what}.json").read_text(encoding="utf-8"))["pieces"]
            for _kind, _name, offset, length in listed:
                self.assertEqual(struct.unpack_from("<I", pack, offset - 4), (length,), "each piece in its frame")
            return {(kind, name): pack[offset:offset + length] for kind, name, offset, length in listed}

        with cad._libcad.open(placed.read_bytes(), "xbf", "plate") as document:
            structure = document.structure()
            meshes, tables = {}, {}
            for prototype in json.loads(structure)["prototypes"]:
                meshes.setdefault(prototype["key"], document.mesh(prototype["index"]))
                tables.setdefault(prototype["key"], document.elements(prototype["index"]))
        said = run({"what": "draw", "version": version, "maker": program.maker("part.step")})
        self.assertEqual((said["pieces"], said["parts"]), (1 + len(meshes), len(meshes)))
        self.assertEqual(left("draw"), {("structure", f"xbf:{version}:plate"): structure,
                                        **{("mesh", mesh(key)): data for key, data in meshes.items()}})
        run({"what": "elements", "version": version, "maker": program.maker("part.step")})
        self.assertEqual(left("elements"), {("elements", mesh(key)): data for key, data in tables.items()})
        # Written as another file by the viewer's own export; and a request of another build's makes nothing.
        run({"what": "export", "format": "step", "document": "00000000-0000-4000-8000-000000000001",
             "version": version, "maker": program.maker("part.step")})
        self.assertTrue((root / "work" / ".out" / "export").read_bytes().startswith(b"ISO-10303-21"))
        for asked in ({"what": "draw", "maker": "0" * 16}, {"what": "picture", "maker": "picture-0"}):
            other = subprocess.run([sys.executable, program.__file__, "plate.xbf",
                                    json.dumps({**asked, "version": version})],
                                   cwd=root / "work", env=environment, capture_output=True, text=True, timeout=120)
            self.assertEqual((other.returncode, json.loads(other.stdout.strip().splitlines()[-1])["reason"]),
                             (1, "other_build"), asked)
        self.assertFalse((root / "work" / ".out" / "picture.png").exists())
        # Its picture: the one a computer's viewer draws of the file for its home, byte for byte, at a card's size.
        said = run({"what": "picture", "version": version, "maker": program.pictured()})
        drawn = (root / "work" / ".out" / "picture.png").read_bytes()
        self.assertEqual((said["bytes"], drawn[:8], drawn[12:16]), (len(drawn), b"\x89PNG\r\n\x1a\n", b"IHDR"))
        self.assertEqual(struct.unpack(">II", drawn[16:24]), tuple(pictures.SIZE))
        local = subprocess.run([sys.executable, "-c", "import sys; from pathlib import Path; from cad._viewer import "
                                "pictures; sys.stdout.buffer.write(pictures.draw(Path(sys.argv[1]), 'xbf'))",
                                str(placed)], cwd=root, env=environment, capture_output=True, timeout=300)
        self.assertEqual((local.returncode, local.stdout), (0, drawn), local.stderr[-2000:])
        # And the count a computer's home says of it is the one the service reads from what the program left.
        self.assertEqual(document_types.of("xbf").count(structure), len(json.loads(structure)["instances"]))


if __name__ == "__main__":
    unittest.main()
