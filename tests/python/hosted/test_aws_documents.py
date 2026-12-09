"""The account's documents API on AWS (apps/hosted/service/cad_fun/documents.py, preferences.py and app.py's
changes): uploads by signed links, commits, a delete, a share and what a visitor of a shared document reaches, the
home's changes and the account's settings, over the stand-ins for S3 and DynamoDB."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import unittest
from typing import Any
from unittest import mock

from tests.python.hosted.aws_service import ORIGIN, Service, payload
from tests.python.hosted.test_aws_events import Sockets
from tests.python.support.paths import REPO_ROOT

from cad_fun.app import OWNER_ONLY  # noqa: E402 -- the service is on the path once aws_service is imported
from cad_fun.storage import (ACCOUNT_BYTES, DOCUMENT_FILES, OverBudget, Store, blob_key, claim_key,  # noqa: E402
                             item)

XBF = b"xbf model bytes"
MESH = b"solid mesh\nendsolid\n"
SCRIPT = b"from cad import Box\nmodel = Box(1, 2, 3)\n"
GUARD = {"x-cad-viewer": "1"}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def entry(name: str, data: bytes) -> dict[str, Any]:
    return {"name": name, "sha256": sha(data), "size": len(data)}


class Api:
    """A client of the documents API: ``service``'s routes, as an account's token calls them."""

    def __init__(self, service: Service, account: str) -> None:
        self.service, self.account = service, account
        self.token = service.token(account)

    def send(self, method: str, path: str, body: Any = None, *, token: str | None = "", raw: bytes | None = None,
             **options: Any) -> dict[str, Any]:
        data = raw if raw is not None else None if body is None else json.dumps(body).encode()
        return self.service.call(method, path, token=self.token if token == "" else token, body=data,
                                 headers={**GUARD, "content-type": "application/json"}, **options)

    def upload(self, files: dict[str, bytes]) -> dict[str, Any]:
        """Every file's bytes sent as the service asks: an upload, then a PUT to each link it gives."""
        answered = self.send("POST", "/api/uploads", {"files": [entry(name, data) for name, data in files.items()]})
        assert answered["statusCode"] == 200, answered
        said = payload(answered)
        by_sha = {sha(data): data for data in files.values()}
        for each in said["uploads"]:
            assert self.service.s3.put(each["url"], by_sha[each["sha256"]], each["headers"]) == 200
        return said

    def commit(self, name: str, files: dict[str, bytes], source: dict[str, bytes] | None = None,
               **more: Any) -> dict[str, Any]:
        self.upload({**files, **(source or {})})
        kind = more.pop("kind", name.rsplit(".", 1)[-1])
        body = {"name": name, "kind": kind, "files": [entry(each, data) for each, data in files.items()], **more}
        if source:
            body["source"] = [entry(each, data) for each, data in source.items()]
        return self.send("POST", "/api/documents", body)


class UploadTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        self.api = Api(self.service, self.service.account("alice"))

    def test_an_upload_links_the_bytes_the_account_lacks_and_names_those_it_holds(self) -> None:
        self.service.store.put_blob(self.api.account, XBF)
        answered = self.api.send("POST", "/api/uploads", {"files": [entry("arm.xbf", XBF), entry("lib/part.xbf", MESH)]})
        self.assertEqual(answered["statusCode"], 200)
        said = payload(answered)
        self.assertEqual(said["held"], [sha(XBF)])
        link, = said["uploads"]
        self.assertEqual((link["sha256"], link["method"]), (sha(MESH), "PUT"))
        self.assertEqual(link["headers"], {"content-type": "application/octet-stream", "content-length": str(len(MESH)),
                                           "x-amz-checksum-sha256": base64.b64encode(hashlib.sha256(MESH).digest()).decode(),
                                           "if-none-match": "*"})
        self.assertGreater(said["expires"], self.service.clock.now)
        s3 = self.service.s3
        # S3 takes the bytes only with the headers signed, of their length and digest, and once.
        self.assertEqual(s3.put(link["url"], MESH, {**link["headers"], "if-none-match": ""}), 403)
        self.assertEqual(s3.put(link["url"], MESH + b"x", link["headers"]), 400)
        self.assertEqual(s3.put(link["url"], MESH[::-1], link["headers"]), 400)
        self.assertEqual(s3.put(link["url"], MESH, link["headers"]), 200)
        self.assertEqual(s3.put(link["url"], MESH, link["headers"]), 412)
        self.assertEqual(s3.objects[("t-bucket", blob_key(self.api.account, sha(MESH)))]["Body"], MESH)
        again = payload(self.api.send("POST", "/api/uploads", {"files": [entry("lib/part.xbf", MESH)]}))
        self.assertEqual((again["uploads"], again["held"]), ([], [sha(MESH)]))

    def test_an_upload_is_refused_what_it_cannot_be(self) -> None:
        self.service.store.put_blob(self.api.account, XBF)
        for body, status in (({"files": [{"sha256": "x" * 64, "size": 1}]}, 400),
                             ({"files": [{"sha256": sha(MESH), "size": -1}]}, 400),
                             ({"files": [{"sha256": sha(MESH), "size": 5 * 1024 ** 3}]}, 400),
                             ({"files": [entry("a", MESH), {**entry("b", MESH), "size": 1}]}, 400),
                             ({"files": [{**entry("a", XBF), "size": 1}]}, 400),  # held, of another size
                             ({"files": [entry("a", MESH)], "more": 1}, 400),
                             ({"files": [entry(str(n), str(n).encode()) for n in range(DOCUMENT_FILES + 1)]}, 413)):
            with self.subTest(body=str(body)[:80]):
                self.assertEqual(self.api.send("POST", "/api/uploads", body)["statusCode"], status)
        self.assertEqual(self.api.send("POST", "/api/uploads", {"files": []}, token=None)["statusCode"], 401)
        reader = self.service.token(self.api.account, ["cad:read"])
        self.assertEqual(self.api.send("POST", "/api/uploads", {"files": []}, token=reader)["statusCode"], 403)
        self.assertEqual(self.service.call("POST", "/api/uploads", token=self.api.token,
                                           body=b'{"files": []}')["statusCode"], 403)  # no x-cad-viewer


class CommitTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        self.api = Api(self.service, self.service.account("alice"))

    def test_a_commit_makes_the_document_of_a_name_and_then_its_next_version(self) -> None:
        answered = self.api.commit("parts/arm.xbf", {"arm.xbf": XBF}, {"arm.py": SCRIPT}, facts={"units": "mm"},
                                   parameters=[{"name": "w", "value": 1, "kind": "int", "min": None, "max": None,
                                                "step": None, "unit": None}])
        self.assertEqual(answered["statusCode"], 201)
        made = payload(answered)
        self.assertEqual((made["kind"], made["name"], made["location"], made["shared"], made["facts"]),
                         ("xbf", "arm.xbf", "parts/arm.xbf", False, {"units": "mm"}))
        self.assertEqual(made["link"], f"{ORIGIN}/p/{made['id']}")
        self.assertEqual(made["files"], [{"name": "arm.xbf", "size": len(XBF), "version": sha(XBF)}])
        self.assertEqual(made["source"], [{"name": "arm.py", "size": len(SCRIPT), "version": sha(SCRIPT)}])
        self.assertEqual(made["parameters"][0]["reason"], "no_worker")
        self.assertEqual(payload(self.api.send("GET", f"/api/documents/{made['id']}")), made)
        # The next version of that name is the same document, numbered next in the feed.
        before = self.service.store.feed(self.api.account)["seq"]
        answered = self.api.commit("parts/arm.xbf", {"arm.xbf": XBF + b"2", "lib/part.xbf": MESH}, kind="xbf",
                                   expect=made["version"])
        self.assertEqual(answered["statusCode"], 200)
        moved = payload(answered)
        self.assertEqual((moved["id"], moved["location"]), (made["id"], "parts/arm.xbf"))
        self.assertNotEqual(moved["version"], made["version"])
        self.assertEqual([each["name"] for each in moved["files"]], ["arm.xbf", "lib/part.xbf"])
        self.assertNotIn("source", moved)
        self.assertEqual(self.service.store.feed(self.api.account)["seq"], before + 1)
        # A commit sent again changes nothing; one of another version than it read is refused.
        again = self.api.commit("parts/arm.xbf", {"arm.xbf": XBF + b"2", "lib/part.xbf": MESH}, kind="xbf")
        self.assertEqual((again["statusCode"], payload(again)["version"]), (200, moved["version"]))
        self.assertEqual(self.service.store.feed(self.api.account)["seq"], before + 1)
        stale = self.api.commit("parts/arm.xbf", {"arm.xbf": XBF}, expect=made["version"])
        self.assertEqual((stale["statusCode"], payload(stale)["code"]), (409, "conflict"))
        # Another name is another document; a row's name is its own file's, its folder in its location.
        other = payload(self.api.commit("old/arm.xbf", {"arm.xbf": XBF}))
        self.assertNotEqual(other["id"], made["id"])
        rows = payload(self.api.send("GET", "/api/home", query={"place": "recents"}))["rows"]
        self.assertEqual([(row["name"], row["location"]) for row in rows],
                         [("arm.xbf", "old/arm.xbf"), ("arm.xbf", "parts/arm.xbf")])
        found = payload(self.api.send("GET", "/api/home", query={"place": "recents", "q": "parts"}))["rows"]
        self.assertEqual([row["id"] for row in found], [made["id"]])

    def test_a_commit_of_bytes_the_account_lacks_names_them(self) -> None:
        body = {"name": "a.stl", "kind": "stl", "files": [entry("a.stl", MESH)]}
        answered = self.api.send("POST", "/api/documents", body)
        self.assertEqual(answered["statusCode"], 409)
        self.assertEqual((payload(answered)["code"], payload(answered)["missing"]), ("missing", [sha(MESH)]))
        self.api.upload({"a.stl": MESH})
        wrong = self.api.send("POST", "/api/documents", {**body, "files": [{**entry("a.stl", MESH), "size": 2}]})
        self.assertEqual(wrong["statusCode"], 400)
        self.assertEqual(self.api.send("POST", "/api/documents", body)["statusCode"], 201)

    def test_a_commit_holds_what_a_push_sends_and_nothing_else(self) -> None:
        self.api.upload({"a": XBF, "b": MESH, "c": SCRIPT})
        model = {"name": "arm.xbf", "kind": "xbf", "files": [entry("arm.xbf", XBF)]}
        for body in ({**model, "kind": "urdf"}, {**model, "kind": "step"},
                     {**model, "files": [entry("arm.stl", MESH)]},  # its own file first, of its kind
                     {**model, "files": [entry("arm.xbf", XBF), entry("build.py", SCRIPT)]},  # code is source
                     {**model, "source": [entry(".env", SCRIPT)]},
                     {**model, "source": [entry("lib/x.pyc", SCRIPT)]},
                     {**model, "source": [entry(".git/config", SCRIPT)]},
                     {**model, "source": [entry("ARM.XBF", SCRIPT)]},  # one file where case is not compared
                     {**model, "source": [entry("arm.py", SCRIPT), entry("arm.py", SCRIPT)]},
                     {"name": "a.stl", "kind": "stl", "files": [entry("a.stl", MESH)], "source": [entry("a.py", SCRIPT)]},
                     {**model, "name": "../arm.xbf"}, {**model, "name": "/arm.xbf"}, {**model, "shared": "yes"},
                     {"name": "-arm.xbf", "kind": "xbf", "files": [entry("-arm.xbf", XBF)]},  # read as an option
                     {"name": "ball.gsl", "kind": "gsl", "files": [entry("ball.gsl", SCRIPT)]},  # a GSL model stays home
                     {**model, "source": [entry("-rf.py", SCRIPT)]},
                     {**model, "facts": []}, {**model, "parameters": {}}, {**model, "more": 1}, {"name": "arm.xbf"}):
            with self.subTest(body=body):
                answered = self.api.send("POST", "/api/documents", body)
                self.assertEqual(answered["statusCode"], 400, payload(answered))
        self.assertEqual(self.service.store.documents(self.api.account, 10)[0], [])
        three = payload(self.api.send("POST", "/api/documents", {"name": "box.3mf", "kind": "3mf",
                                                                  "files": [entry("box.3mf", MESH)]}))
        self.assertEqual(three["kind"], "3mf")

    def test_a_document_past_a_ceiling_is_refused(self) -> None:
        self.api.upload({"a": XBF})
        many = [entry(f"m{n}.xbf", XBF) for n in range(DOCUMENT_FILES)]
        answered = self.api.send("POST", "/api/documents", {"name": "arm.xbf", "kind": "xbf",
                                                             "files": [entry("arm.xbf", XBF), *many]})
        self.assertEqual(answered["statusCode"], 413)
        big = {"name": "arm.xbf", "kind": "xbf", "files": [entry("arm.xbf", XBF)], "facts": {"x": "y" * 400_000}}
        self.assertEqual(self.api.send("POST", "/api/documents", big)["statusCode"], 413)
        self.assertEqual(self.api.send("POST", "/api/documents", raw=b"{" + b" " * (5 * 2 ** 20) + b"}")["statusCode"],
                         413)


class BudgetTest(unittest.TestCase):
    """What an account's documents may hold together (storage's budget): counted on the account's item, checked
    where upload links are signed and where a commit is written, given back by a delete."""

    def setUp(self) -> None:
        self.service = Service()
        self.api = Api(self.service, self.service.account("alice"))
        self.service.store.account_bytes = 100

    def stored(self) -> int:
        return int(self.service.store._account(self.api.account).get("stored") or 0)

    def commit(self, name: str, data: bytes) -> dict:
        """A commit of bytes the account holds already (copied, or a task's): the commit's own check."""
        self.service.store.put_blob(self.api.account, data)
        return self.api.send("POST", "/api/documents", {"name": name, "kind": "xbf", "files": [entry(name, data)]})

    def test_a_commit_past_the_budget_is_refused_413_with_the_numbers_and_a_delete_makes_room(self) -> None:
        first = payload(self.commit("a.xbf", b"a" * 60))
        self.assertEqual(self.stored(), 60)
        refused = self.commit("b.xbf", b"b" * 50)
        self.assertEqual(refused["statusCode"], 413)
        self.assertIn("hold 60 bytes of its 100 bytes, and this commit needs 50 bytes more", payload(refused)["error"])
        self.assertEqual(self.stored(), 60)
        # A new version is counted for what it adds or gives back.
        self.assertEqual(self.commit("a.xbf", b"c" * 30)["statusCode"], 200)
        self.assertEqual(self.stored(), 30)
        self.assertEqual(self.api.send("DELETE", f"/api/documents/{first['id']}")["statusCode"], 200)
        self.assertEqual(self.stored(), 0)
        self.assertEqual(self.commit("b.xbf", b"b" * 50)["statusCode"], 201)
        self.assertEqual(self.stored(), 50)
        # And upload links for more than is left are refused before any is signed.
        refused = self.api.send("POST", "/api/uploads", {"files": [entry("c.xbf", b"c" * 60)]})
        self.assertEqual(refused["statusCode"], 413)
        self.assertIn("hold 50 bytes of its 100 bytes, and this upload needs 60 bytes more", payload(refused)["error"])

    def test_a_tasks_commit_goes_through_the_same_check(self) -> None:
        # documents.commit and Store.commit are what a task's settled output is committed by: held to it there.
        held = self.service.store.put_blob(self.api.account, b"t" * 120)
        with self.assertRaises(OverBudget):
            self.service.store.commit(self.api.account, [("big.xbf", held)])

    def test_upload_links_are_held_to_what_is_left_and_to_one_budgets_worth_a_day(self) -> None:
        def ask(*sizes: int) -> dict:
            return self.api.send("POST", "/api/uploads", {"files": [
                {"sha256": hashlib.sha256(str((size, at, self.service.clock.now)).encode()).hexdigest(), "size": size}
                for at, size in enumerate(sizes)]})

        refused = ask(60, 50)
        self.assertEqual(refused["statusCode"], 413)
        self.assertIn("this upload needs 110 bytes more", payload(refused)["error"])
        self.assertEqual(ask(60)["statusCode"], 200)
        self.assertEqual(ask(40)["statusCode"], 200)
        refused = ask(10)  # nothing committed, but a day's links are one budget's worth
        self.assertEqual(refused["statusCode"], 413)
        self.assertIn("past the day's uploads", payload(refused)["error"])
        self.service.clock.now += 86_400
        self.assertEqual(ask(10)["statusCode"], 200)

    def test_the_budget_is_a_stack_parameter_given_to_every_function_that_commits(self) -> None:
        template = (REPO_ROOT / "apps" / "hosted" / "template.yaml").read_text(encoding="utf-8")
        # No budget by default: the parameter and the functions' reading of it stay, for a deployment that sets one.
        self.assertRegex(template, r"\n  AccountBytes:\n    Type: Number\n    Default: 0\n    MinValue: 0\n")
        self.assertIsNone(ACCOUNT_BYTES)
        made = lambda **given: Store(self.service.s3, self.service.dynamodb, self.service.store.bucket,  # noqa: E731
                                     self.service.store.tables, **given).account_bytes
        for said, budget in (("", None), ("0", None), ("1048576", 1048576)):
            with mock.patch.dict(os.environ, {"ACCOUNT_BYTES": said}):
                self.assertEqual(made(), budget)
                self.assertEqual(made(account_bytes=7), 7)
        for function in ("Api", "Finish"):
            body = re.search(rf"\n  {function}:\n.*?\n  (?=\S)", template, re.S).group(0)
            self.assertIn("ACCOUNT_BYTES: !Ref AccountBytes", body)

    def test_with_no_budget_nothing_is_refused_and_no_link_is_counted(self) -> None:
        self.service.store.account_bytes = None
        self.assertEqual(self.commit("a.xbf", b"a" * 600)["statusCode"], 201)
        self.assertEqual(self.stored(), 600)  # counted as ever
        asked = self.api.send("POST", "/api/uploads", {"files": [entry("c.xbf", b"c" * 6000)]})
        self.assertEqual(asked["statusCode"], 200)
        self.assertNotIn("signed", self.service.store._account(self.api.account))
        self.service.store.making(self.api.account, 10 ** 12, "a pack")  # nor is what is made of them


class DeleteTest(unittest.TestCase):
    def test_a_delete_takes_the_document_its_name_and_its_link_and_a_watcher_hears_it(self) -> None:
        service = Sockets()
        api = Api(service, service.account("alice"))
        made = payload(api.commit("parts/arm.xbf", {"arm.xbf": XBF}, shared=True))
        connection = service.opened(api.account)
        service.watch(connection, [made["id"]], ["recents"])
        service.publish()
        answered = api.send("DELETE", f"/api/documents/{made['id']}")
        self.assertEqual((answered["statusCode"], payload(answered)), (200, {"id": made["id"], "gone": True}))
        told = service.publish()[connection]
        self.assertEqual([(each["event"], each["data"].get("gone")) for each in told[0]["events"]],
                         [("document", True), ("home", None)])
        for path in (f"/api/documents/{made['id']}", f"/api/documents/{made['id']}/file"):
            self.assertEqual(api.send("GET", path, query={"name": "arm.xbf"})["statusCode"], 404)
        self.assertEqual(service.call("GET", f"/api/documents/{made['id']}")["statusCode"], 401)  # its link is gone
        self.assertEqual(api.send("DELETE", f"/api/documents/{made['id']}")["statusCode"], 404)
        self.assertNotIn((repr(item({"id": claim_key(api.account, "parts/arm.xbf")})["id"]),),
                         service.dynamodb.items["t-documents"])
        # Its bytes are kept (a sweep's to take); its name is free for a new document.
        self.assertIsNotNone(service.store.held(api.account, sha(XBF)))
        again = payload(api.commit("parts/arm.xbf", {"arm.xbf": XBF}))
        self.assertNotEqual(again["id"], made["id"])

    def test_only_its_owner_deletes_a_document(self) -> None:
        service = Service()
        alice, bob = Api(service, service.account("alice")), Api(service, service.account("bob"))
        made = payload(alice.commit("arm.xbf", {"arm.xbf": XBF}, shared=True))
        self.assertEqual(bob.send("DELETE", f"/api/documents/{made['id']}")["statusCode"], 404)
        self.assertEqual(alice.send("DELETE", f"/api/documents/{made['id']}", token=None)["statusCode"], 401)
        self.assertEqual(alice.send("GET", f"/api/documents/{made['id']}")["statusCode"], 200)


class ShareTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        self.alice = Api(self.service, self.service.account("alice"))
        self.bob = Api(self.service, self.service.account("bob"))
        self.made = payload(self.alice.commit("parts/arm.xbf", {"arm.xbf": XBF, "lib/part.xbf": MESH}, {"arm.py": SCRIPT}))
        self.other = payload(self.alice.commit("plate.stl", {"plate.stl": MESH}))
        self.ident = self.made["id"]

    def share(self, on: bool, api: Api | None = None) -> dict[str, Any]:
        return (api or self.alice).send("POST", f"/api/documents/{self.ident}/share", {"shared": on})

    def visit(self, path: str, token: str | None = None, **options: Any) -> dict[str, Any]:
        return self.service.call("GET", path, token=token, **options)

    def test_a_shared_document_is_read_by_anyone_with_its_link_and_nothing_else_of_the_account(self) -> None:
        self.assertEqual(self.visit(f"/api/documents/{self.ident}")["statusCode"], 401)
        answered = self.share(True)
        self.assertEqual((answered["statusCode"], payload(answered)["shared"]), (200, True))
        for token in (None, self.bob.token, "cad_pat_not-a-token"):
            with self.subTest(token=token):
                read = payload(self.visit(f"/api/documents/{self.ident}", token))
                self.assertEqual(read, {key: value for key, value in self.made.items() if key not in OWNER_ONLY})
                for name, data in (("arm.xbf", XBF), ("lib/part.xbf", MESH), ("arm.py", SCRIPT)):
                    found = self.visit(f"/api/documents/{self.ident}/file", token, query={"name": name})
                    self.assertEqual(found["statusCode"], 307)
                    self.assertEqual(self.service.s3.fetch(found["headers"]["location"])[0], data)
                self.assertEqual(self.visit(f"/api/documents/{self.ident}/thumbnail", token)["statusCode"], 404)
        self.assertEqual(self.visit(f"/p/{self.ident}")["statusCode"], 404)  # the page (none deployed here): public
        # Nothing else of the account: no home, no other document, no change.
        self.assertEqual(self.visit("/api/home", query={"place": "recents"})["statusCode"], 401)
        self.assertEqual(self.visit(f"/api/documents/{self.other['id']}")["statusCode"], 401)
        self.assertEqual(self.visit(f"/api/documents/{self.other['id']}", self.bob.token)["statusCode"], 404)
        bobs = payload(self.bob.send("GET", "/api/home", query={"place": "recents"}))["rows"]
        self.assertEqual(bobs, [])
        for method, path, body in (("DELETE", f"/api/documents/{self.ident}", None),
                                   ("POST", f"/api/documents/{self.ident}/share", {"shared": False}),
                                   ("POST", "/api/home", {"action": "star", "id": self.ident}),
                                   ("POST", f"/api/documents/{self.ident}/preview", {"values": {}, "page": "p"})):
            with self.subTest(method=method, path=path):
                self.assertEqual(self.bob.send(method, path, body, token=None)["statusCode"], 401)
                self.assertEqual(self.bob.send(method, path, body)["statusCode"], 404)
        self.assertEqual(payload(self.alice.send("GET", f"/api/documents/{self.ident}"))["shared"], True)

    def test_a_document_unshared_is_refused_to_a_visitor_and_its_next_version_is_what_they_read(self) -> None:
        self.share(True)
        moved = payload(self.alice.commit("parts/arm.xbf", {"arm.xbf": XBF + b"2"}))
        self.assertTrue(moved["shared"])  # a commit keeps it shared
        self.assertEqual(payload(self.visit(f"/api/documents/{self.ident}"))["version"], moved["version"])
        self.assertEqual(self.visit(f"/api/documents/{self.ident}/file", query={"name": "lib/part.xbf"})["statusCode"], 404)
        before = self.service.store.feed(self.alice.account)["seq"]
        self.assertEqual(payload(self.share(False))["shared"], False)
        self.assertEqual(payload(self.share(False))["shared"], False)  # said again: nothing changes
        self.assertEqual(self.service.store.feed(self.alice.account)["seq"], before + 1)
        self.assertEqual(self.visit(f"/api/documents/{self.ident}")["statusCode"], 401)
        self.assertEqual(self.visit(f"/api/documents/{self.ident}", self.bob.token)["statusCode"], 404)
        self.assertEqual(self.visit(f"/api/documents/{self.ident}/file", query={"name": "arm.xbf"})["statusCode"], 401)

    def test_only_its_owner_shares_a_document_and_a_suspended_accounts_is_no_ones(self) -> None:
        self.assertEqual(self.share(True, self.bob)["statusCode"], 404)
        for body in ({"shared": "yes"}, {}, {"shared": True, "more": 1}):
            self.assertEqual(self.alice.send("POST", f"/api/documents/{self.ident}/share", body)["statusCode"], 400)
        self.share(True)
        self.service.dynamodb.update_item(TableName="t-accounts", Key=item({"id": self.alice.account}),
                                          UpdateExpression="SET #s = :s", ExpressionAttributeNames={"#s": "suspended"},
                                          ExpressionAttributeValues=item({":s": True}))
        self.assertEqual(self.visit(f"/api/documents/{self.ident}")["statusCode"], 401)
        self.assertEqual(self.visit(f"/api/documents/{self.ident}", self.bob.token)["statusCode"], 404)

    def test_a_clone_reads_everything_through_the_read_and_the_file_route(self) -> None:
        """What ``cad clone`` writes: the document's files, its own first, and its source, each by its name."""
        self.share(True)
        for token in (self.alice.token, None):
            read = payload(self.visit(f"/api/documents/{self.ident}", token))
            names = [each["name"] for each in read["files"] + read["source"]]
            self.assertEqual(names, ["arm.xbf", "lib/part.xbf", "arm.py"])
            for each in read["files"] + read["source"]:
                found = self.visit(f"/api/documents/{self.ident}/file", token, query={"name": each["name"]})
                data = self.service.s3.fetch(found["headers"]["location"])[0]
                self.assertEqual((sha(data), len(data), found["headers"]["x-cad-version"]),
                                 (each["version"], each["size"], each["version"]))


class HomeChangeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        self.api = Api(self.service, self.service.account("alice"))
        self.made = payload(self.api.commit("arm.xbf", {"arm.xbf": XBF}))

    def change(self, body: Any) -> dict[str, Any]:
        return self.api.send("POST", "/api/home", body)

    def test_star_and_unstar_are_kept_and_the_rest_checked_as_the_local_service_checks_them(self) -> None:
        ident = self.made["id"]
        answered = self.change({"action": "star", "id": ident})
        self.assertEqual(answered["statusCode"], 200)
        self.assertTrue(payload(answered)["row"]["starred"])
        change = self.service.store.changes(self.api.account, 0)[-1]
        self.assertEqual((change["document"], change["places"]), (ident, ["recents", "starred"]))
        starred = payload(self.api.send("GET", "/api/home", query={"place": "starred"}))["rows"]
        self.assertEqual([row["id"] for row in starred], [ident])
        self.assertFalse(payload(self.change({"action": "unstar", "id": ident}))["row"]["starred"])
        png = base64.b64encode(b"\x89PNG\r\n\x1a\nrest").decode()
        answered = self.change({"action": "opened", "id": ident})
        self.assertEqual((answered["statusCode"], payload(answered)["row"]["id"]), (200, ident))
        # A picture is the page's to send only of a kind its own reader draws (a board, a schematic), none of which
        # the service keeps: the viewer draws a model's, so a page's picture of one is refused, as locally.
        refused = self.change({"action": "picture", "id": ident, "png": png, "version": "v"})
        self.assertEqual(refused["statusCode"], 400)
        self.assertIn("the viewer draws the picture of a xbf itself", payload(refused)["error"])
        for body, status in (({"action": "pin", "id": ident}, 400), ({"action": "star"}, 400),
                             ({"action": "star", "id": ident, "more": 1}, 400),
                             ({"action": "picture", "id": ident, "png": png}, 400),
                             ({"action": "count", "id": ident, "parts": 1, "version": "v"}, 400),
                             ({"action": "star", "id": "0" * 8 + "-0000-4000-8000-" + "0" * 12}, 404)):
            with self.subTest(body=body):
                self.assertEqual(self.change(body)["statusCode"], status)
        bob = Api(self.service, self.service.account("bob"))
        self.assertEqual(bob.send("POST", "/api/home", {"action": "star", "id": ident})["statusCode"], 404)


class SettingsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        self.api = Api(self.service, self.service.account("alice"))

    def get(self, api: Api | None = None) -> dict[str, Any]:
        return payload((api or self.api).send("GET", "/api/settings"))

    def put(self, body: Any) -> dict[str, Any]:
        return self.api.send("PUT", "/api/settings", body)

    def test_the_settings_are_the_local_wire_kept_per_account(self) -> None:
        self.assertEqual(self.get(), {
            "background": {"mode": "system"}, "community": {"donate": True, "discord": True}, "grid": {"show": True},
            "language": {"locale": None},
            "navigation": {"gizmo": "axes"}, "theme": {"mode": None}, "telemetry": None, "auto_update": None,
            "share": None, "whats_new": {"seen": ["0.0"], "release": "0.0"}, "notices": {"dismissed": []}})
        answered = self.put({"background": {"mode": "dark"}, "grid": {"show": False}, "language": {"locale": "ja"},
                             "navigation": {"gizmo": "cube"}, "theme": {"mode": "light"},
                             "whats_new": {"seen": ["0.9"], "release": "0.0"}, "notices": {"dismissed": ["a-1"]}})
        self.assertEqual(answered["statusCode"], 200)
        now = payload(answered)
        self.assertEqual(now, self.get())
        self.assertEqual((now["background"], now["grid"], now["language"], now["navigation"], now["theme"]),
                         ({"mode": "dark"}, {"show": False}, {"locale": "ja"}, {"gizmo": "cube"}, {"mode": "light"}))
        self.assertEqual((now["whats_new"]["seen"], now["notices"]["dismissed"]), (["0.0", "0.9"], ["a-1"]))
        # Settings' Community: one button hidden, the other kept as it was.
        self.assertEqual(payload(self.put({"community": {"discord": False}}))["community"],
                         {"donate": True, "discord": False})
        self.assertEqual(payload(self.put({"community": {"donate": False}}))["community"],
                         {"donate": False, "discord": False})
        self.assertEqual(payload(self.put({"community": {"donate": True, "discord": True}}))["community"],
                         {"donate": True, "discord": True})
        now = self.get()
        # What a read answered, put back with one value changed, changes that value; seen and dismissed are added to.
        back = payload(self.put({**{key: now[key] for key in ("background", "grid", "theme", "whats_new", "notices")},
                                 "language": {"locale": None}, "telemetry": None, "auto_update": None, "share": None,
                                 }))
        self.assertEqual(back, {**now, "language": {"locale": None}})
        self.assertEqual(payload(self.put({"theme": {"mode": None}}))["theme"], {"mode": "light"})
        bob = Api(self.service, self.service.account("bob"))
        self.assertEqual(self.get(bob)["background"], {"mode": "system"})

    def test_what_only_a_computer_does_is_refused_as_the_local_service_refuses_it(self) -> None:
        before = self.get()
        for body, status in (({"telemetry": {"share": True}}, 409), ({"auto_update": {"on": True}}, 409),
                             ({"share": {"on": True}}, 409), ({"background": {"mode": "pink"}}, 400),
                             ({"grid": {"show": False}, "language": {"locale": "xx"}}, 400),
                             ({"theme": {"mode": "pink"}}, 400), ({"whats_new": {"seen": ["x"]}}, 400),
                             ({"notices": {"dismissed": ["Bad Id"]}}, 400), ({"community": {"donate": "no"}}, 400),
                             ({"community": {}}, 400), ({"colour": {}}, 400), ([], 400)):
            with self.subTest(body=body):
                self.assertEqual(self.put(body)["statusCode"], status)
        self.assertEqual(self.get(), before)  # a change refused changes nothing
        self.assertEqual(self.api.send("PUT", "/api/settings", raw=b"{" + b" " * 5000 + b"}")["statusCode"], 413)
        self.assertEqual(self.api.send("GET", "/api/settings", token=None)["statusCode"], 401)


if __name__ == "__main__":
    unittest.main()
