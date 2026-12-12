"""What public sharing is held to on AWS (apps/hosted/service/cad_fun/moderation.py, reports.py, limits.py): a
report from the form, told to the operator and bounded; a takedown and its restore, as visitors, the owner and other
accounts see them; a suspension; the operator's record; and each caller's limits. Over the stand-ins for S3,
DynamoDB and SNS."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import importlib.util
import io
import os
import re
import sys
import types
import unittest
from typing import Any
from unittest import mock
from urllib.parse import urlencode

from tests.python.hosted.aws_service import BUCKET, MODERATION, ORIGIN, Service, payload
from tests.python.hosted.test_aws_documents import GUARD, MESH, XBF, Api, sha
from tests.python.support.paths import REPO_ROOT

from cad_fun.limits import (ACCOUNT_A_MINUTE, NOTICES_A_DAY, REGISTRATIONS_AN_HOUR, REPORTS_AN_HOUR,  # noqa: E402
                            VISITOR_A_MINUTE, WAIT_WINDOW, WAITS_HELD, WAITS_HELD_BY_ALL, waits_held_by_all)
from cad_fun import documents  # noqa: E402
from cad_fun.moderation import HELD, REASONS, held_key  # noqa: E402
from cad_fun.reports import MARKS, document_of  # noqa: E402

SCRIPT = REPO_ROOT / "scripts" / "deploy" / "hosted_aws.py"
OPERATOR = "arn:aws:iam::000000000000:user/operator"
FORM = {"content-type": "application/x-www-form-urlencoded"}
JSON_SAME = {"content-type": "application/json", "origin": ORIGIN}


class Reporting(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        self.alice = Api(self.service, self.service.account("alice"))
        self.shared = payload(self.alice.commit("arm.xbf", {"arm.xbf": XBF}, shared=True))
        self.private = payload(self.alice.commit("lid.xbf", {"lid.xbf": MESH}))

    def report(self, viewer: str = "203.0.113.7", **fields: str) -> dict:
        given = {"link": self.shared["link"], "reason": "copyright", "words": "my part", **fields}
        return self.service.call("POST", "/report", headers=FORM, body=urlencode(given).encode(), viewer=viewer)

    def test_the_form_is_anyones_and_carries_the_link_it_was_opened_with(self) -> None:
        opened = self.service.call("GET", "/report", query={"link": self.shared["link"]})
        self.assertEqual(opened["statusCode"], 200)
        self.assertIn(f'value="{self.shared["link"]}"', opened["body"])
        self.assertNotIn("{{", opened["body"])
        self.assertIn("frame-ancestors 'none'", opened["headers"]["content-security-policy"])
        self.assertIn('value=""', self.service.call("GET", "/report", query={"link": "https://x.example/"})["body"])
        self.assertEqual(self.service.call("DELETE", "/report")["statusCode"], 405)

    def test_the_forms_policy_allows_the_pages_one_stylesheet_by_its_hash_and_no_other_style(self) -> None:
        # The site's page is not deployed here: the bare form has no style, and its policy allows none.
        bare = self.service.call("GET", "/report")["headers"]["content-security-policy"]
        self.assertEqual(bare, "default-src 'none'; style-src 'none'; img-src 'self'; frame-ancestors 'none'; "
                               "base-uri 'none'; form-action 'self'")
        # The site's page, filled in: the stylesheet in its head is named by its SHA-256, whatever was typed.
        style = "body{margin:0}\n.refusal{color:red}"
        page = f"<!doctype html><title>Report</title><style>{style}</style>" + "".join(MARKS)
        self.service.s3.put_object(Bucket=BUCKET, Key="site/report", Body=page.encode(), ContentType="text/html")
        digest = base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()
        for answered in (self.service.call("GET", "/report"),
                         self.report(link="https://x.example/", words="<style>*{display:none}</style>")):
            with self.subTest(status=answered["statusCode"]):
                self.assertEqual(answered["headers"]["content-security-policy"], bare.replace(
                    "style-src 'none'", f"style-src 'sha256-{digest}'"))
                self.assertNotIn("unsafe-inline", answered["headers"]["content-security-policy"])
                self.assertEqual(answered["body"].count("<style>"), 1)

    def test_a_report_is_kept_told_and_answered_alike_whatever_the_link_names(self) -> None:
        answers = []
        for link in (self.shared["link"], self.private["link"], f"{ORIGIN}/p/00000000-0000-4000-8000-000000000000",
                     f"cad.fun/p/{self.shared['id']}"):
            answered = self.report(link=link, address="me@example.com")
            answers.append((answered["statusCode"], answered["headers"].get("location"), answered.get("body")))
        self.assertEqual(set(answers), {(303, "/report-sent", "")})
        kept = self.service.moderation.reports()
        self.assertEqual([each["document"] for each in kept][::-1], [self.shared["id"], self.private["id"],
                                                                     "00000000-0000-4000-8000-000000000000",
                                                                     self.shared["id"]])
        self.assertEqual({each["reason"] for each in kept}, {"copyright"})
        self.assertEqual(kept[0]["address"], "me@example.com")
        # The operator is told of the shared document alone (no one can see the others), and of it once today.
        told = self.service.sns.sent
        self.assertEqual(len(told), 1)
        self.assertIn(kept[-1]["id"], told[0]["message"])
        self.assertIn("my part", told[0]["message"])
        self.assertLessEqual(len(told[0]["subject"]), 100)
        # A notice that fails keeps the report.
        other = payload(self.alice.commit("cap.xbf", {"cap.xbf": XBF + b"cap"}, shared=True))
        self.service.sns.fails = True
        with contextlib.redirect_stderr(io.StringIO()) as logged:
            self.assertEqual(self.report(viewer="203.0.113.8", link=other["link"])["statusCode"], 303)
        self.assertIn("the topic refused the message", logged.getvalue())
        self.assertEqual(len(self.service.moderation.reports()), 5)

    def test_a_report_not_taken_says_why_and_keeps_what_was_given(self) -> None:
        for fields, said in (({"link": "https://cad.fun/about"}, "Give the document"), ({"reason": "spite"}, "Choose why"),
                             ({"address": "not an address"}, "no email address")):
            with self.subTest(fields=fields):
                answered = self.report(**fields)
                self.assertEqual(answered["statusCode"], 400)
                self.assertIn(said, answered["body"])
                self.assertIn("my part", answered["body"])
        self.assertEqual(self.report(words="x" * 20_000)["statusCode"], 413)
        self.assertEqual(self.service.moderation.reports(), [])

    def test_a_length_that_is_not_a_number_is_answered_400_not_failed(self) -> None:
        said = {"content-length": "many"}
        refused = self.service.call("POST", "/report", headers={**FORM, **said}, body=b"link=x")
        self.assertEqual(refused["statusCode"], 400)
        self.assertIn("could not be read", refused["body"])
        self.assertEqual(self.service.moderation.reports(), [])
        # And so wherever else a body's length is read: the documents API, the settings and the MCP server.
        for method, path in (("POST", "/api/documents"), ("PUT", "/api/settings")):
            with self.subTest(path=path):
                answered = self.service.call(method, path, token=self.alice.token, body=b"{}",
                                             headers={**GUARD, "content-type": "application/json", **said})
                self.assertEqual((answered["statusCode"], payload(answered)["error"]),
                                 (400, "the request's Content-Length is not a number"))
        mcp = self.service.call("POST", "/mcp", token=self.alice.token, body=b'{"jsonrpc":"2.0","id":1,"method":"ping"}',
                                headers={"content-type": "application/json", "accept": "application/json", **said})
        self.assertEqual(mcp["statusCode"], 400)
        self.assertIn("Content-Length is not a number", mcp["body"])

    def test_reports_are_bounded_by_address_alone_and_never_by_the_days_total(self) -> None:
        for _ in range(REPORTS_AN_HOUR):
            self.assertEqual(self.report()["statusCode"], 303)
        refused = self.report()
        self.assertEqual((refused["statusCode"], refused["headers"]["retry-after"]), (429, "3600"))
        self.assertEqual(self.report(viewer="203.0.113.9")["statusCode"], 303)  # another address
        # Whoever is reported cannot silence the form: however many addresses report, the next is taken.
        for at in range(300):
            self.assertEqual(self.report(viewer=f"198.18.{at // 200}.{at % 200}")["statusCode"], 303)
        self.assertEqual(self.report(viewer="192.0.2.1", link=self.private["link"])["statusCode"], 303)
        self.assertEqual(len(self.service.moderation.reports(1000)), REPORTS_AN_HOUR + 302)
        # And the flood of one document tells the operator of it once today.
        self.assertEqual(len(self.service.sns.sent), 1)
        self.service.clock.now += 86_400
        self.assertEqual(self.report(viewer="192.0.2.1")["statusCode"], 303)
        self.assertEqual(len(self.service.sns.sent), 2)

    def test_the_operator_is_told_of_each_shared_document_once_a_day_within_the_mailboxs_guard(self) -> None:
        links = [payload(self.alice.commit(f"part{at}.xbf", {f"part{at}.xbf": XBF + str(at).encode()},
                                           shared=True))["link"] for at in range(NOTICES_A_DAY + 1)]
        for at, link in enumerate(links):
            self.assertEqual(self.report(viewer=f"198.18.0.{at}", link=link)["statusCode"], 303)
        told = self.service.sns.sent
        self.assertEqual(len(told), NOTICES_A_DAY)
        self.assertIn("the day's last notice", told[-1]["message"])
        self.assertNotIn("the day's last notice", told[-2]["message"])
        self.assertEqual(len(self.service.moderation.reports(1000)), NOTICES_A_DAY + 1)  # every one kept

    def test_what_a_reporter_typed_never_reaches_the_operator_as_given(self) -> None:
        # The notice names the document by the service's own link, whatever address the report gave for it.
        lure = f"https://evil.example/p/{self.shared['id']}"
        controls = "\x1b\x9b\u202e\u2028\x07"
        self.assertEqual(self.report(link=lure + controls, address=f"me{controls}@example.com",
                                     words=f"see{controls} this\nline two")["statusCode"], 303)
        kept, = self.service.moderation.reports()
        self.assertEqual((kept["link"], kept["address"], kept["words"]),
                         (lure, "me@example.com", "see this\nline two"))
        told, = self.service.sns.sent
        self.assertIn(f"Link: {ORIGIN}/p/{self.shared['id']}\n", told["message"])
        self.assertNotIn("evil.example", told["message"])
        self.assertFalse(re.search("[\x00-\x09\x0b-\x1f\x7f-\x9f\u202e\u2028]", told["message"]))
        # The operator's commands print a report's link built from its id, and escape any control character.
        spec = importlib.util.spec_from_file_location("hosted_aws_reports", SCRIPT)
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)
        shown = script._report_shown({**kept, "words": "a\x9bb\u202ec"}, ORIGIN + "/")
        self.assertEqual(shown["link"], f"{ORIGIN}/p/{self.shared['id']}")
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            script._printed(shown)
        self.assertIn("a\\u009bb\\u202ec", printed.getvalue())
        self.assertFalse(re.search("[\x7f-\x9f\u202e]", printed.getvalue()))

    def test_the_reasons_and_the_marks_are_the_site_pages(self) -> None:
        page = (REPO_ROOT / "apps" / "hosted" / "site" / "pages" / "report.ts").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'^  \["([a-z]+)", "', page, re.M), list(REASONS))
        for mark in MARKS:
            self.assertTrue(mark.startswith("{{reason:") or f'"{mark}"' in page, mark)
        self.assertEqual(document_of("https://cad.fun/p/0e5a2c4e-9d7c-4a1e-8f0b-2b3c4d5e6f70?x=1#y"),
                         "0e5a2c4e-9d7c-4a1e-8f0b-2b3c4d5e6f70")
        self.assertIsNone(document_of("https://cad.fun/p/0e5a2c4e-9d7c-4a1e-8f0b-2b3c4d5e6f70x"))


class Takedown(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        self.alice = Api(self.service, self.service.account("alice"))
        self.bob = Api(self.service, self.service.account("bob"))
        self.made = payload(self.alice.commit("arm.xbf", {"arm.xbf": XBF, "lib/part.xbf": MESH}, shared=True))
        self.ident = self.made["id"]

    def visit(self, path: str, token: str | None = None) -> int:
        return self.service.call("GET", path, token=token)["statusCode"]

    def test_a_document_taken_down_is_its_owners_alone_and_its_bytes_are_shared_by_no_one(self) -> None:
        moderation = self.service.moderation
        self.assertEqual(self.visit(f"/api/documents/{self.ident}"), 200)
        taken = moderation.takedown(self.ident, "copyright", OPERATOR, report="r-1")
        self.assertEqual((taken["account"], taken["digests"], taken["by"]),
                         (self.alice.account, sorted([sha(XBF), sha(MESH)]), OPERATOR))
        # Its link is dead for a visitor and for another account; its owner reads it, told why.
        self.assertEqual(self.visit(f"/api/documents/{self.ident}"), 401)
        self.assertEqual(self.visit(f"/api/documents/{self.ident}", self.bob.token), 404)
        read = payload(self.alice.send("GET", f"/api/documents/{self.ident}"))
        self.assertEqual((read["shared"], read["takenDown"]["reason"]), (False, "copyright"))
        row, = payload(self.alice.send("GET", "/api/home", query={"place": "recents"}))["rows"]
        self.assertEqual(row["takenDown"]["reason"], "copyright")
        # Nothing is held for a reason the law asks nothing kept for: the record's digests are what block.
        self.assertEqual(taken["held"], [])
        self.assertFalse([key for _bucket, key in self.service.s3.objects if key.startswith(HELD)])
        # Shared again by its owner, as a new version, or the same bytes by another account: refused.
        refused = self.alice.send("POST", f"/api/documents/{self.ident}/share", {"shared": True})
        self.assertEqual((refused["statusCode"], payload(refused)["code"]), (403, "taken_down"))
        self.assertEqual(self.alice.commit("arm.xbf", {"arm.xbf": XBF + b"2"}, shared=True)["statusCode"], 403)
        bobs = payload(self.bob.commit("copy.xbf", {"copy.xbf": XBF}))
        self.assertEqual(self.bob.commit("other.xbf", {"other.xbf": b"else", "asset.xbf": MESH},
                                         shared=True)["statusCode"], 403)
        refused = self.bob.send("POST", f"/api/documents/{bobs['id']}/share", {"shared": True})
        self.assertEqual((refused["statusCode"], payload(refused)["code"]), (403, "taken_down"))
        self.assertEqual(payload(self.bob.commit("fine.xbf", {"fine.xbf": b"fine"}, shared=True))["shared"], True)
        with self.assertRaisesRegex(ValueError, "taken down already"):
            moderation.takedown(self.ident, "copyright", OPERATOR)
        # Restored: shared again as it was, its bytes free, its held copies gone; a record of each act.
        restored = moderation.restore(self.ident, OPERATOR)
        self.assertEqual(restored["restored_by"], OPERATOR)
        self.assertEqual(self.visit(f"/api/documents/{self.ident}"), 200)
        self.assertNotIn("takenDown", payload(self.alice.send("GET", f"/api/documents/{self.ident}")))
        self.assertEqual(payload(self.bob.send("POST", f"/api/documents/{bobs['id']}/share", {"shared": True}))["shared"],
                         True)
        self.assertFalse([key for _bucket, key in self.service.s3.objects if key.startswith(HELD)])
        self.assertEqual([(each["what"], each["target"], each["by"]) for each in moderation.actions()],
                         [("restore", self.ident, OPERATOR), ("takedown", self.ident, OPERATOR)])
        with self.assertRaises(LookupError):
            moderation.restore(self.ident, OPERATOR)

    def test_its_owner_still_reads_exports_commits_to_and_deletes_a_document_taken_down(self) -> None:
        self.service.moderation.takedown(self.ident, "copyright", OPERATOR)
        path = f"/api/documents/{self.ident}"
        self.assertEqual(self.alice.send("GET", f"{path}/file", query={"name": "arm.xbf"})["statusCode"], 307)
        exported = self.alice.send("GET", f"{path}/export",
                                   query={"format": "stl", "version": self.made["files"][0]["version"]})
        self.assertEqual(exported["statusCode"], 501)  # as any document's where no CAD function writes it: not withheld
        own = self.alice.send("GET", f"{path}/export", query={"format": "xbf", "version": self.made["files"][0]["version"]})
        self.assertEqual(own["statusCode"], 307)  # its own format is its own file
        # Its next version, not shared: kept, and still taken down; the same bytes too.
        for data in (XBF + b"2", XBF):
            committed = payload(self.alice.commit("arm.xbf", {"arm.xbf": data}))
            self.assertEqual((committed["id"], committed["shared"]), (self.ident, False))
        self.assertEqual(payload(self.alice.send("GET", path))["takenDown"]["reason"], "copyright")
        self.assertEqual(self.visit(path), 401)
        self.assertEqual(self.alice.send("DELETE", path)["statusCode"], 200)
        self.assertEqual(self.service.moderation.takedown_of(self.ident)["reason"], "copyright")  # the record stays

    def test_deleting_the_document_and_its_account_keeps_the_takedown_and_its_held_files(self) -> None:
        taken = self.service.moderation.takedown(self.ident, "illegal", OPERATOR)
        # Held for a reason the law asks it kept for: its files copied, apart from the account's.
        self.assertEqual(taken["held"], sorted([sha(XBF), sha(MESH)]))
        for data in (XBF, MESH):
            self.assertEqual(self.service.s3.objects[(BUCKET, held_key(self.ident, sha(data)))]["Body"], data)
        self.assertEqual(self.service.call("DELETE", "/v1/account", cookies=[self.service.session(self.alice.account)],
                                           headers=JSON_SAME, body=b'{"confirm": "alice@example.com"}')["statusCode"], 204)
        self.service.sweeps()
        self.assertIsNone(self.service.store.document(self.ident))
        self.assertEqual(self.service.moderation.takedown_of(self.ident)["reason"], "illegal")
        self.assertTrue(self.service.s3.objects.get((BUCKET, held_key(self.ident, sha(XBF)))))
        self.assertEqual(self.bob.commit("copy.xbf", {"copy.xbf": XBF}, shared=True)["statusCode"], 403)
        # Restored with no document left: its bytes free again, and nothing else to undo.
        self.service.moderation.restore(self.ident, OPERATOR)
        self.assertEqual(payload(self.bob.commit("copy.xbf", {"copy.xbf": XBF}, shared=True))["shared"], True)
        self.assertFalse([key for _bucket, key in self.service.s3.objects if key.startswith(HELD)])

    def test_a_commit_between_the_takedowns_read_and_its_mark_is_held_and_blocked_too(self) -> None:
        store, newer = self.service.store, b"newer bytes, committed as the takedown ran"
        change = store.change

        def committed_first(*args: Any, **kwargs: Any) -> dict:
            store.change = change  # once: the owner's commit lands between the takedown's read and its mark
            self.assertEqual(self.alice.commit("arm.xbf", {"arm.xbf": newer, "lib/part.xbf": MESH},
                                               shared=True)["statusCode"], 200)
            return change(*args, **kwargs)

        store.change = committed_first
        taken = self.service.moderation.takedown(self.ident, "illegal", OPERATOR)
        self.assertEqual(taken["digests"], sorted([sha(XBF), sha(MESH), sha(newer)]))
        self.assertEqual(taken["held"], sorted([sha(XBF), sha(MESH), sha(newer)]))
        self.assertEqual(self.service.s3.objects[(BUCKET, held_key(self.ident, sha(newer)))]["Body"], newer)
        self.assertEqual(self.bob.commit("copy.xbf", {"copy.xbf": newer}, shared=True)["statusCode"], 403)
        read = payload(self.alice.send("GET", f"/api/documents/{self.ident}"))
        self.assertEqual((read["shared"], read["takenDown"]["reason"]), (False, "illegal"))

    def test_a_share_in_flight_as_a_takedown_is_written_does_not_land_on_it(self) -> None:
        # The owner shares while the operator takes the document down: the takedown is written between the share's
        # check (the document not taken down yet) and its write. The share reads it again and is refused.
        unshared = self.alice.send("POST", f"/api/documents/{self.ident}/share", {"shared": False})
        self.assertEqual(payload(unshared)["shared"], False)
        store, check, took = self.service.store, self.service.store.share_check, []

        def checked(record: dict) -> None:
            check(record)
            if not took:
                took.append(self.service.moderation.takedown(self.ident, "illegal", OPERATOR))

        store.share_check = checked
        try:
            shared = self.alice.send("POST", f"/api/documents/{self.ident}/share", {"shared": True})
        finally:
            store.share_check = check
        self.assertEqual(len(took), 1)
        self.assertEqual((shared["statusCode"], payload(shared)["code"]), (403, "taken_down"))
        now = store.document(self.ident)
        self.assertEqual((bool(now["shared"]), now["taken_down"]["reason"]), (False, "illegal"))
        visitor = self.service.call("GET", f"/api/documents/{self.ident}/file", query={"name": "arm.xbf"})
        self.assertEqual(visitor["statusCode"], 401)

    def test_a_record_that_says_taken_down_is_refused_every_visitor_whatever_it_says_of_its_share(self) -> None:
        # The second wall: were a record ever both (a write no check saw), no visitor's path answers it.
        store, path = self.service.store, f"/api/documents/{self.ident}"
        store.change(self.alice.account, self.ident, {"taken_down": {"reason": "illegal", "at": 0}}, ["recents"])
        self.assertTrue(store.document(self.ident)["shared"])
        for each, query in ((path, None), (f"{path}/file", {"name": "arm.xbf"}), (f"{path}/thumbnail", None)):
            with self.subTest(path=each):
                self.assertEqual(self.service.call("GET", each, query=query)["statusCode"], 401)
                self.assertEqual(self.service.call("GET", each, query=query, token=self.bob.token)["statusCode"], 404)
        self.assertEqual(self.service.call("GET", f"/p/{self.ident}")["statusCode"], 404)  # the page that shows nothing
        self.assertIsNone(documents.named(self.service.app, self.bob.account, self.made["link"], ORIGIN))
        self.assertIsNone(documents.named(self.service.app, self.bob.account, self.ident, ORIGIN))
        # Its owner still reads it.
        self.assertEqual(self.alice.send("GET", path)["statusCode"], 200)

    def test_a_suspension_and_its_lifting_are_the_operators_and_recorded(self) -> None:
        tables = self.service.store.tables
        self.service.moderation.suspend(tables.accounts, self.alice.account, "Breaks the rules", OPERATOR)
        refused = self.alice.send("GET", "/api/home", query={"place": "recents"})
        self.assertEqual(refused["statusCode"], 403)
        self.assertIn("Breaks the rules", payload(refused)["error"])
        self.assertEqual(self.visit(f"/api/documents/{self.ident}"), 401)
        self.service.moderation.unsuspend(tables.accounts, self.alice.account, OPERATOR)
        self.assertEqual(self.alice.send("GET", "/api/home", query={"place": "recents"})["statusCode"], 200)
        self.assertEqual(self.visit(f"/api/documents/{self.ident}"), 200)
        with self.assertRaises(LookupError):
            self.service.moderation.suspend(tables.accounts, "no-such-account", "x", OPERATOR)
        with self.assertRaises(ValueError):
            self.service.moderation.suspend(tables.accounts, self.alice.account, "x" * 201, OPERATOR)
        self.assertEqual([each["what"] for each in self.service.moderation.actions()], ["unsuspend", "suspend"])
        kept = self.service.dynamodb.items[MODERATION]
        self.assertTrue(all(each["expires"] for each in kept.values() if each["pk"]["S"] == "action"))


class Limits(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        self.alice = Api(self.service, self.service.account("alice"))

    def test_an_account_is_answered_429_past_its_requests_a_minute(self) -> None:
        for _ in range(ACCOUNT_A_MINUTE):
            self.assertEqual(self.alice.send("GET", "/api/settings")["statusCode"], 200)
        refused = self.alice.send("GET", "/api/settings")
        self.assertEqual((refused["statusCode"], refused["headers"]["retry-after"], payload(refused)["code"]),
                         (429, "60", "rate_limited"))
        mcp = self.service.call("POST", "/mcp", token=self.alice.token, headers={
            "content-type": "application/json", "accept": "application/json"},
            body=b'{"jsonrpc":"2.0","id":1,"method":"ping"}')
        self.assertEqual((mcp["statusCode"], mcp["headers"]["retry-after"]), (429, "60"))
        self.service.clock.now += 61
        self.assertEqual(self.alice.send("GET", "/api/settings")["statusCode"], 200)

    def test_a_visitor_is_counted_by_address_and_a_registration_too(self) -> None:
        shared = payload(self.alice.commit("arm.xbf", {"arm.xbf": XBF}, shared=True))
        for _ in range(VISITOR_A_MINUTE):
            self.assertEqual(self.service.call("GET", f"/api/documents/{shared['id']}")["statusCode"], 200)
        refused = self.service.call("GET", f"/api/documents/{shared['id']}")
        self.assertEqual((refused["statusCode"], refused["headers"]["retry-after"]), (429, "60"))
        self.assertEqual(self.service.call("GET", f"/p/{shared['id']}")["statusCode"], 429)
        self.assertEqual(self.service.call("GET", f"/api/documents/{shared['id']}", viewer="192.0.2.5")["statusCode"], 200)
        self.assertEqual(self.alice.send("GET", f"/api/documents/{shared['id']}")["statusCode"], 200)  # its owner's own
        body = b'{"redirect_uris":["https://app.example/callback"],"client_name":"x"}'
        for _ in range(REGISTRATIONS_AN_HOUR):
            self.assertNotEqual(self.service.call("POST", "/oauth/register", body=body, headers={
                "content-type": "application/json"})["statusCode"], 429)
        refused = self.service.call("POST", "/oauth/register", body=body, headers={"content-type": "application/json"})
        self.assertEqual((refused["statusCode"], refused["headers"]["retry-after"]), (429, "3600"))

    def test_the_template_throttles_the_stage_alone_and_reserves_the_functions_concurrency(self) -> None:
        # The stage's throttle is everyone's together: the cost ceiling. A lower one on a route would be no caller's
        # limit but a lever, one caller at its rate taking the route from everyone; callers are counted in the
        # function instead (by account, or by address where no credential comes).
        template = (REPO_ROOT / "apps" / "hosted" / "template.yaml").read_text(encoding="utf-8")
        stage = re.search(r"\n  HttpApiStage:.*?\n  (?=\S)", template, re.S).group(0)
        self.assertIn("ThrottlingRateLimit: !Ref ThrottleRate", stage)
        self.assertNotIn("RouteSettings:", stage.replace("DefaultRouteSettings:", ""))
        http_api = template[template.index("\n  HttpApi:"):template.index("\n  HttpApiInvoke:")]
        self.assertEqual(re.findall(r"RouteKey: (\S+)", template[:template.index("\n  EventsApi:")]), ["$default"])
        self.assertIn("RouteKey: $default", http_api)
        api = re.search(r"\n  Api:.*?\n  (?=\S)", template, re.S).group(0)
        self.assertIn("ReservedConcurrentExecutions: !If [HasApiConcurrency, !Ref ApiConcurrency, !Ref AWS::NoValue]",
                      api)
        self.assertIn("API_CONCURRENCY: !Ref ApiConcurrency", api)  # one number: the waits are counted from it
        self.assertRegex(template, r"\n  ApiConcurrency:\n    Type: Number\n    Default: 50\n")
        operator = re.search(r"\n  OperatorPolicy:.*?\n  (?=\S)", template, re.S).group(0)
        self.assertNotIn("*\"\n", operator.replace("/*\"", ""))
        self.assertNotIn("dynamodb:Scan", operator)
        self.assertNotIn("dynamodb:DeleteItem]\n            Resource: [!GetAtt Accounts", operator)



class Waits(unittest.TestCase):
    """A wait for a task's end holds an API instance: those begun in a window are counted, an account's and
    everyone's, and one past either is answered at once."""

    def setUp(self) -> None:
        from tests.python.hosted.aws_tasks import TaskService
        from tests.python.hosted.test_aws_tasks import BUILD

        self.service = TaskService()
        self.tokens, self.tasks = {}, {}
        for name in ("alice", "bob", "carol"):
            self.tokens[name] = self.service.token(self.service.account(name))
            self.tasks[name] = self.service.started(self.tokens[name], BUILD)

    def waited(self, name: str) -> tuple[dict, int]:
        """``name``'s task read with ``?wait=20``: the read, and how long it held, in whole seconds. The next begins at
        the same moment, as it would on another instance."""
        at = self.service.clock.now
        read = self.service.read(self.tokens[name], self.tasks[name], query={"wait": "20"})
        held, self.service.clock.now = round(self.service.clock.now - at), at
        return read, held

    def test_the_counts_are_what_the_api_functions_instances_allow(self) -> None:
        from cad_fun.tasks import MAX_WAIT

        self.assertGreaterEqual(WAIT_WINDOW, MAX_WAIT)  # a wait outlasts no window: two windows' waits at most at once
        self.assertEqual((WAITS_HELD, WAITS_HELD_BY_ALL, waits_held_by_all(0), waits_held_by_all(100)), (6, 15, 15, 30))
        self.assertLessEqual(2 * WAITS_HELD_BY_ALL, 50 * 0.6)

    def test_an_accounts_waits_past_its_count_are_answered_at_once_with_the_tasks_state(self) -> None:
        for _ in range(WAITS_HELD):
            read, held = self.waited("alice")
            self.assertEqual((read["state"], held), ("queued", 20))
        read, held = self.waited("alice")
        self.assertEqual((read["state"], read["id"], held), ("queued", self.tasks["alice"], 0))
        self.assertEqual(self.waited("bob")[1], 20)  # another account's
        # A wait that would not hold counts nothing: wait=0, or a task already ended.
        self.service.built(self.service.account("alice"), self.tasks["alice"])
        self.assertEqual(self.waited("alice")[0]["state"], "done")
        self.service.clock.now += WAIT_WINDOW
        self.assertEqual(self.waited("bob")[1], 20)  # the next window's

    def test_everyones_waits_past_their_count_are_answered_at_once(self) -> None:
        for name in ("alice", "bob"):
            for _ in range(WAITS_HELD):
                self.assertEqual(self.waited(name)[1], 20)
        for _ in range(WAITS_HELD_BY_ALL - 2 * WAITS_HELD):
            self.assertEqual(self.waited("carol")[1], 20)
        read, held = self.waited("carol")
        self.assertEqual((read["state"], held), ("queued", 0))
        # The MCP server's cad_wait is the same wait, and so is a task's POST with ?wait.
        from tests.python.hosted.test_aws_mcp import Agent

        at = self.service.clock.now
        waited = Agent(self.service, self.service.account("carol")).tool("cad_wait", {"task": self.tasks["carol"]})
        self.assertEqual(round(self.service.clock.now - at), 0)  # answered at once
        self.assertFalse(waited.get("isError"), waited)
        from tests.python.hosted.test_aws_tasks import BUILD

        posted = self.service.post(self.tokens["carol"], {**BUILD, "name": "robots/leg.py"}, query={"wait": "20"})
        self.assertEqual((posted["statusCode"], round(self.service.clock.now - at)), (202, 0))
        self.service.clock.now += WAIT_WINDOW
        self.assertEqual(self.waited("carol")[1], 20)


class EveryStore(unittest.TestCase):
    """The takedowns are the store's: every place a store is made from a function's environment holds its shares to
    them, and every path that commits says a refusal as its own."""

    ENVIRON = {"AWS_REGION": "us-east-2", "BUCKET": "b", "ACCOUNTS_TABLE": "a", "DOCUMENTS_TABLE": "d",
               "FEED_TABLE": "f", "TOKENS_TABLE": "t", "IDENTITIES_TABLE": "i", "SESSIONS_TABLE": "s",
               "CODES_TABLE": "c", "OAUTH_TABLE": "o", "VIEWS_TABLE": "v", "CONNECTIONS_TABLE": "n",
               "EVENTS_ENDPOINT": "https://events.example", "TASKS_TABLE": "k", "MODERATION_TABLE": "the-moderation"}

    @staticmethod
    def _boto3() -> dict[str, Any]:
        """boto3 and botocore as the functions import them, each client a stand-in that is never called here."""
        boto3, botocore, config = (types.ModuleType(name) for name in ("boto3", "botocore", "botocore.config"))
        boto3.client = lambda *args, **kwargs: mock.MagicMock(name=str(args[:1]))
        config.Config = lambda **kwargs: kwargs
        botocore.config = config
        return {"boto3": boto3, "botocore": botocore, "botocore.config": config}

    def held(self, store: Any) -> None:
        self.assertEqual(store.tables.moderation, "the-moderation")
        self.assertIsNotNone(store.share_check)

    def test_each_functions_store_and_the_operators_is_held_to_the_takedowns(self) -> None:
        from cad_fun import event_socket, function, sweeper, tasks

        with mock.patch.dict(sys.modules, self._boto3()):
            self.held(function.app_of_environment(self.ENVIRON).store)
            self.held(event_socket.socket_of_environment(self.ENVIRON).app.store)
            self.held(sweeper.sweeper_of_environment(self.ENVIRON).store)
            with mock.patch.dict(os.environ, self.ENVIRON), mock.patch.object(tasks, "_FINISHER", None), \
                    mock.patch.object(tasks, "settled", lambda *_: {}), contextlib.redirect_stdout(io.StringIO()):
                tasks.finished({}, None)
                self.held(tasks._FINISHER.store)
            spec = importlib.util.spec_from_file_location("hosted_aws_moderation", SCRIPT)
            script = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(script)
            found = {"AccountsTable": "a", "DocumentsTable": "d", "FeedTable": "f", "TokensTable": "t", "Bucket": "b",
                     "ModerationTable": "the-moderation"}
            with mock.patch.object(script, "outputs", lambda stage: found):
                self.held(script._store("staging")[0])
        # Without the table named, nothing is held: a stack from before moderation.
        bare = {key: value for key, value in self.ENVIRON.items() if key != "MODERATION_TABLE"}
        with mock.patch.dict(sys.modules, self._boto3()):
            self.assertIsNone(sweeper.sweeper_of_environment(bare).store.share_check)

    def test_the_finish_function_is_given_the_table_and_may_read_it(self) -> None:
        template = (REPO_ROOT / "apps" / "hosted" / "template.yaml").read_text(encoding="utf-8")
        finish = re.search(r"\n  Finish:.*?\n  (?=\S)", template, re.S).group(0)
        self.assertIn("MODERATION_TABLE: !Ref Moderation", finish)
        self.assertIn("Role: !GetAtt ApiRole.Arn", finish)
        policy = re.search(r"\n  ModerationPolicy:.*?\n  (?=\S)", template, re.S).group(0)
        self.assertIn("RoleName: !Ref ApiRole", policy)
        self.assertIn("dynamodb:BatchGetItem", policy)

    def test_a_builds_commit_of_bytes_taken_down_is_the_tasks_refusal(self) -> None:
        from tests.python.hosted.aws_tasks import TaskService
        from tests.python.hosted.test_aws_tasks import BUILD

        service = TaskService()
        alice, bob = service.account("alice"), service.account("bob")
        taken = service.document(alice, {"arm.xbf": XBF}, location="arm.xbf", shared=True)
        service.moderation.takedown(taken["id"], "copyright", OPERATOR)
        # Bob's shared document of the build's name: the build's next version of it would share the same bytes.
        service.document(bob, {"arm.xbf": b"before"}, location="robots/arm.xbf", shared=True)
        token = service.token(bob)
        ident = service.started(token, BUILD)
        service.left(bob, ident, "done", files={"robots/arm.xbf": XBF}, result={"built": {"name": "robots/arm.xbf"}})
        read = service.read(token, ident)
        self.assertEqual((read["state"], read["error"]["reason"]), ("failed", "taken_down"), read)
        # Built into a document that is not shared, the same bytes are kept: they are withheld from sharing alone.
        service.store.change(bob, service.store.claimed(bob, "robots/arm.xbf"), {"shared": False}, ["recents"])
        again = service.started(token, BUILD)
        service.left(bob, again, "done", files={"robots/arm.xbf": XBF}, result={"built": {"name": "robots/arm.xbf"}})
        self.assertEqual(service.read(token, again)["state"], "done")

    def test_an_mcp_push_into_a_shared_document_of_bytes_taken_down_is_the_tools_refusal(self) -> None:
        from tests.python.hosted.test_aws_mcp import Agent

        service = Service()
        alice, bob = service.account("alice"), service.account("bob")
        taken = service.document(alice, {"arm.xbf": XBF}, location="arm.xbf", shared=True)
        service.moderation.takedown(taken["id"], "copyright", OPERATOR)
        service.document(bob, {"part.xbf": b"before"}, location="part.xbf", shared=True)
        refused = Agent(service, bob).tool("cad_push", {"name": "part.xbf", "content": base64.b64encode(XBF).decode()})
        self.assertTrue(refused.get("isError"), refused)
        self.assertIn("taken down", refused["content"][0]["text"])
        kept = Agent(service, bob).tool("cad_push", {"name": "other.xbf", "content": base64.b64encode(XBF).decode()})
        self.assertFalse(kept.get("isError"), kept)  # a document of its own, not shared

if __name__ == "__main__":
    unittest.main()
