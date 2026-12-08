"""What public sharing is held to on AWS (apps/hosted/aws/service/cad_fun/moderation.py, reports.py, limits.py): a
report from the form, told to the operator and bounded; a takedown and its restore, as visitors, the owner and other
accounts see them; a suspension; the operator's record; and each caller's limits. Over the stand-ins for S3,
DynamoDB and SNS."""

from __future__ import annotations

import contextlib
import io
import re
import unittest
from urllib.parse import urlencode

from tests.python.hosted.aws_service import BUCKET, MODERATION, ORIGIN, Service, payload
from tests.python.hosted.test_aws_documents import MESH, XBF, Api, sha
from tests.python.support.paths import REPO_ROOT

from cad_fun.limits import (ACCOUNT_A_MINUTE, NOTICES_A_DAY, REGISTRATIONS_AN_HOUR, REPORTS_AN_HOUR,  # noqa: E402
                            REPORTS_A_DAY, VISITOR_A_MINUTE)
from cad_fun.moderation import HELD, REASONS, held_key  # noqa: E402
from cad_fun.reports import MARKS, document_of  # noqa: E402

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
        told = self.service.sns.sent
        self.assertEqual(len(told), 4)
        self.assertIn(kept[-1]["id"], told[0]["message"])
        self.assertIn("my part", told[0]["message"])
        self.assertLessEqual(len(told[0]["subject"]), 100)
        # A notice that fails keeps the report.
        self.service.sns.fails = True
        with contextlib.redirect_stderr(io.StringIO()) as logged:
            self.assertEqual(self.report(viewer="203.0.113.8")["statusCode"], 303)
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

    def test_reports_are_bounded_from_an_address_and_from_everyone_and_so_are_the_notices(self) -> None:
        for _ in range(REPORTS_AN_HOUR):
            self.assertEqual(self.report()["statusCode"], 303)
        refused = self.report()
        self.assertEqual((refused["statusCode"], refused["headers"]["retry-after"]), (429, "3600"))
        self.assertEqual(self.report(viewer="203.0.113.9")["statusCode"], 303)  # another address
        # The day's: every address together; and the operator is told the first of them alone.
        for at in range(REPORTS_A_DAY - REPORTS_AN_HOUR - 1):
            self.assertEqual(self.report(viewer=f"198.18.{at // 200}.{at % 200}")["statusCode"], 303)
        self.assertEqual(self.report(viewer="192.0.2.1")["statusCode"], 429)
        self.assertEqual(len(self.service.moderation.reports(1000)), REPORTS_A_DAY)
        self.assertEqual(len(self.service.sns.sent), NOTICES_A_DAY)
        self.assertIn("the day's last notice", self.service.sns.sent[-1]["message"])
        self.service.clock.now += 86_400
        self.assertEqual(self.report(viewer="192.0.2.1")["statusCode"], 303)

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
        # Its files are held, apart from the account's.
        for data in (XBF, MESH):
            self.assertEqual(self.service.s3.objects[(BUCKET, held_key(self.ident, sha(data)))]["Body"], data)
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

    def test_deleting_the_document_and_its_account_keeps_the_takedown_and_its_held_files(self) -> None:
        self.service.moderation.takedown(self.ident, "illegal", OPERATOR)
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

    def test_the_template_throttles_the_stage_and_its_cheapest_routes_and_reserves_the_functions_concurrency(self) -> None:
        template = (REPO_ROOT / "apps" / "hosted" / "aws" / "template.yaml").read_text(encoding="utf-8")
        stage = re.search(r"\n  HttpApiStage:.*?\n  (?=\S)", template, re.S).group(0)
        self.assertIn("ThrottlingRateLimit: !Ref ThrottleRate", stage)
        self.assertEqual(sorted(re.findall(r'"(\S+ \S+)": \{Throttling', stage)), sorted(
            re.findall(r"RouteKey: (\S+ \S+), Target", template)))
        self.assertRegex(template, r"\n      ReservedConcurrentExecutions: \d+\n")
        operator = re.search(r"\n  OperatorPolicy:.*?\n  (?=\S)", template, re.S).group(0)
        self.assertNotIn("*\"\n", operator.replace("/*\"", ""))
        self.assertNotIn("dynamodb:Scan", operator)
        self.assertNotIn("dynamodb:DeleteItem]\n            Resource: [!GetAtt Accounts", operator)


if __name__ == "__main__":
    unittest.main()
