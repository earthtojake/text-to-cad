"""What a page draws of a document on the hosted service (apps/hosted/aws/service/cad_fun/pieces.py): ``GET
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

from cad import _libcad
from cad._engine.mesh_format import TESSELLATION
from cad._viewer import derived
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
        self.assertEqual(started, [("f-read", self.alice, "pieces", "draw"), ("f-read", self.alice, "pieces",
                                                                              "elements")])
        self.assertEqual(self.service.invoked, [])
        # Being made: each piece the version holds is for later, as a computer's viewer answers one its reader makes.
        named = self.structure(document)
        self.assertEqual(self.read("structure", [named], document), [LATER])
        self.assertEqual(self.read("mesh", [mesh("part-a")], document), [LATER])
        self.assertEqual(self.read("elements", [mesh("part-a")], document), [LATER])
        self.assertEqual(self.read("structure", ["step:0:other"], document), [NONE], "no name of this version")
        self.assertEqual(len(self.service.making), 2, "a read of what is being made starts nothing")
        self.assertEqual(self.make(), 2)
        structure, = self.read("structure", [named], document)
        self.assertEqual(json.loads(structure)["prototypes"], [{"index": 0, "key": "part-a"},
                                                               {"index": 1, "key": "part-b"}])
        self.assertEqual(self.read("mesh", [mesh("part-a"), mesh("no-part"), mesh("part-b")], document),
                         [b"mesh of part-a" + MODEL[:8], NONE, b"mesh of part-b" + MODEL[:8]])
        table, other = self.read("elements", [mesh("part-b"), mesh("no-part")], document)
        self.assertEqual((json.loads(table), other), ({"faces": {"1": {"of": "part-b"}}}, NONE))
        # What the function ran: its own program, on the document's own file, told the service's name of the bytes.
        ran = starts(self.log)
        self.assertEqual([each["module"] for each in ran], ["pieces", "pieces"])
        self.assertEqual(ran[0]["argv"][0], "bracket.step")
        self.assertEqual(json.loads(ran[0]["argv"][1]), {"what": "draw", "version": document["files"][0]["version"],
                                                         "maker": pieces.maker()})
        # Kept under the account, beside its bytes and never among them, by the bytes they were made of.
        base = pieces.folder(self.alice, document["files"][0]["version"], "bracket.step")
        self.assertTrue(base.startswith(f"accounts/{self.alice}/derived/{document['files'][0]['version']}/"))
        self.assertEqual(self.held(pieces.prefix(self.alice)),
                         [base + name for name in ("draw.json", "draw.pack", "elements.json", "elements.pack")])
        # Read from the bucket by any instance: one that never read this index reads it.
        pieces._INDEXES.clear()
        self.assertEqual(self.read("mesh", [mesh("part-b")], document), [b"mesh of part-b" + MODEL[:8]])

    def test_what_is_made_of_a_document_is_not_counted_among_the_accounts_documents(self) -> None:
        # The account's budget is of its documents (Store.commit): the pieces a page draws are the service's own.
        document = self.commit("bracket.step", MODEL)
        self.assertEqual(self.make(), 2)
        self.assertNotEqual(self.read("structure", [self.structure(document)], document), [LATER])
        kept = [key for bucket, key in self.service.s3.objects if key.startswith(f"accounts/{self.alice}/derived/")]
        self.assertEqual(len(kept), 4, kept)  # the two packs and their indexes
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
                               "elements, drawing: 'picture' is none"))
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
        # A document no page draws from pieces holds none, and nothing is made of it.
        picture = self.commit("part.stl", b"solid part\nendsolid part\n")
        self.assertEqual(self.read("mesh", [mesh("part-a")], picture), [NONE])
        self.assertEqual(self.service.making, [])

    def test_a_drawing_is_made_as_one_piece_and_has_no_element_tables(self) -> None:
        document = self.commit("plan.dxf", b"0\nSECTION\n")
        self.assertEqual([sent["request"]["arguments"] for _f, _a, sent in self.service.making],
                         [{"what": "draw", "version": document["files"][0]["version"], "maker": pieces.maker(True)}])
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
                         ["draw", "elements"])
        self.assertEqual([row["kind"] for row in self.rows("run:")], ["pieces", "pieces"])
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
    def test_a_visitor_reads_what_is_made_and_starts_nothing(self) -> None:
        document = self.service.document(self.alice, {"bracket.step": MODEL}, location="bracket.step", shared=True)
        document = {"id": document["id"], "files": document["files"]}
        bob = self.service.token(self.service.account("bob"))
        for token in (None, bob):
            refused = self.ask("structure", [self.structure(document)], document, token=token)
            self.assertEqual((refused["statusCode"], payload(refused)["error"]),
                             (501, "bracket.step is not drawn here yet: its owner's page draws it"))
            self.assertEqual(self.ask("elements", [mesh("part-a")], document, token=token)["statusCode"], 501)
        self.assertEqual(self.service.making, [], "a visitor's read starts no work its owner did not")
        # Its owner's page starts both, and a visitor then waits for them and reads them.
        self.assertEqual(self.read("structure", [self.structure(document)], document), [LATER])
        self.assertEqual(len(self.service.making), 2)
        self.assertEqual(self.read("mesh", [mesh("part-a")], document, token=None), [LATER])
        self.assertEqual(self.read("elements", [mesh("part-a")], document, token=bob), [LATER])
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
        self.assertEqual([self.service.stopping(self.alice, ident) for ident in was], [True, True])
        for _ in was:  # its functions, reached after the commit, make nothing
            self.service.run(self.scratch, self.python, making=True)
        self.assertEqual(starts(self.log), [])
        self.assertEqual(self.held(pieces.prefix(self.alice)), [])
        # The page of the version before asks by that version's names: none, and nothing is made of it.
        self.assertEqual(self.read("structure", [self.structure(first)], first), [NONE])
        self.assertEqual(self.read("mesh", [mesh("part-a")], first), [NONE])
        self.assertEqual(self.make(), 2)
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
        stale = new.replace(f"/{pieces.maker()}/", "/0123456789abcdef/") + "draw.pack"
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
                         ["draw", "elements"])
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
        self.assertEqual(len(self.service.making), 2)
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
        self.assertEqual(ACCOUNT_MAKINGS, 4)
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
        self.assertEqual(self.make(), 2)
        self.assertNotEqual(self.read("structure", [self.structure(third)], third), [LATER])
        self.assertEqual(self.rows("run:pieces"), [])

    def test_makings_run_on_the_accounts_reads_of_the_hour(self) -> None:
        clock = self.service.clock
        document = self.commit("bracket.step", MODEL)
        self.assertEqual([sent["seconds"] for _f, _a, sent in self.service.making], [SECONDS["read"]] * 2)
        clock.now += 20
        self.assertEqual(self.make(), 2)
        self.assertNotEqual(self.read("structure", [self.structure(document)], document), [LATER])
        spent = self.service.tasks.table.get(account=self.alice, sk=f"spent:read:{int(clock() // 3600)}")
        self.assertAlmostEqual(int(spent["seconds"]), 40, delta=2)  # two makings, twenty seconds each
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
        self.assertEqual(len(self.service.making), 2)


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
        self.assertEqual(len(self.service.making), 1)
        self.service.clock.now += pieces.RETRY_SECONDS
        self.assertEqual(self.read("elements", [mesh("part-a")], document), [LATER])
        self.assertEqual([sent["request"]["arguments"]["what"] for _f, _a, sent in self.service.making],
                         ["draw", "elements"])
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
        self.assertEqual(len(self.service.making), 1, "nothing is started again of what could not be read")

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
        self.assertEqual(self.held(pieces.prefix(self.alice)), [], "an index that names past its pack keeps nothing")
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
                                                      "maker": pieces.maker()})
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


class SameTest(unittest.TestCase):
    def test_the_service_and_its_functions_name_what_they_make_alike(self) -> None:
        self.assertEqual((pieces.MADE, pieces.maker(), pieces.maker(True)),
                         (program.MADE, program.maker(), program.maker(True)))
        self.assertNotEqual(pieces.maker(), pieces.maker(True))
        self.assertEqual(pieces.kept(f"{'a' * 64}/{pieces.maker()}/0123/draw.pack"), ("a" * 64, True))
        self.assertEqual(pieces.kept(f"{'a' * 64}/{'0' * 16}/0123/draw.pack"), ("a" * 64, False))
        self.assertIsNone(pieces.kept("something/else"))


class TemplateTest(unittest.TestCase):
    def test_the_stack_lets_the_service_keep_and_read_what_it_draws_and_no_function_of_an_accounts_code(self) -> None:
        template = (REPO_ROOT / "apps" / "hosted" / "aws" / "template.yaml").read_text(encoding="utf-8")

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
        said = run({"what": "draw", "version": version, "maker": program.maker()})
        self.assertEqual((said["pieces"], said["parts"]), (1 + len(meshes), len(meshes)))
        self.assertEqual(left("draw"), {("structure", f"xbf:{version}:plate"): structure,
                                        **{("mesh", mesh(key)): data for key, data in meshes.items()}})
        run({"what": "elements", "version": version, "maker": program.maker()})
        self.assertEqual(left("elements"), {("elements", mesh(key)): data for key, data in tables.items()})
        # Written as another file by the viewer's own export; and a request of another build's makes nothing.
        run({"what": "export", "format": "step", "document": "00000000-0000-4000-8000-000000000001",
             "version": version, "maker": program.maker()})
        self.assertTrue((root / "work" / ".out" / "export").read_bytes().startswith(b"ISO-10303-21"))
        other = subprocess.run([sys.executable, program.__file__, "plate.xbf",
                                json.dumps({"what": "draw", "version": version, "maker": "0" * 16})],
                               cwd=root / "work", env=environment, capture_output=True, text=True, timeout=120)
        self.assertEqual((other.returncode, json.loads(other.stdout.strip().splitlines()[-1])["reason"]),
                         (1, "other_build"))


if __name__ == "__main__":
    unittest.main()
