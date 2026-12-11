"""The hosted service's routes (apps/hosted/service/cad_fun/app.py), called through its function's adapter
(``function.answer``) as its URL calls it: each answer held to the local viewer service's shape."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import http.server
import io
import json
import os
import sys
import threading
import types
import unittest
from unittest import mock

from tests.python.hosted.aws_service import FACTS, HOST, ORIGIN, Service, payload
from tests.python.support.tmp_root import temporary_directory

from cad._viewer.home import row as local_row
from cad_fun.function import request_of
from cad_fun.storage import item

STEP = b"ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
GLB = b"glTF-and-more"
PAGE = b"<!doctype html><html><head><title>CAD</title></head><body></body></html>"
PARAMETERS = [{"name": "width", "value": 40, "kind": "float", "min": 10, "max": 80, "step": None, "unit": "mm"}]


class ServerTest(unittest.TestCase):
    def test_who_this_service_is_and_what_it_lacks(self) -> None:
        answered = Service().call("GET", "/api/server")
        self.assertEqual(answered["statusCode"], 200)
        self.assertEqual(answered["headers"]["cache-control"], "no-store")
        server = payload(answered)
        self.assertEqual({key: server[key] for key in ("instance", "identityToken", "release", "update", "notices")},
                         {"instance": FACTS.instance, "identityToken": FACTS.identity, "release": FACTS.release,
                          "update": None, "notices": []})
        self.assertIsNone(server["platform"])
        # The features it has: an account's documents, with the addresses its page reaches the account at; none of
        # a computer's, and no tasks where no function runs them.
        self.assertEqual(server["features"], {"account": {
            "home": "/home", "manage": "/account", "read": "/v1/account", "signin": "/signin", "signout": "/signout",
            "report": "/report", "contact": "contact@cad.fun", "guide": "/site/connect.json", "install": "/install"}})

    def test_the_families_it_lacks_say_so_and_others_are_no_route(self) -> None:
        service = Service()
        token = service.token("alice")
        # A route of what a deployment has none of is the API's one refusal of it; this deployment has no CAD
        # functions, so tasks are one.
        for method, path in (("POST", "/api/projects"), ("GET", "/api/local/link"), ("POST", "/api/local/update"),
                             ("POST", "/api/tasks"), ("GET", "/api/tasks/00000000-0000-4000-8000-000000000000")):
            with self.subTest(path=path):
                answered = service.call(method, path, token=token, headers={"x-cad-viewer": "1"})
                self.assertEqual(answered["statusCode"], 501)
                self.assertEqual((payload(answered)["error"], payload(answered)["code"]),
                                 (f"{path} is not offered by this service", "absent"))
        # The look's environment is the package's own image, anyone's to read.
        self.assertEqual(service.call("GET", "/api/look/environment")["statusCode"], 200)
        answered = service.call("GET", "/api/nothing")
        self.assertEqual((answered["statusCode"], set(payload(answered))), (404, {"error", "hint"}))
        answered = service.call("DELETE", "/api/server", headers={"x-cad-viewer": "1"})
        self.assertEqual((answered["statusCode"], answered["headers"]["allow"]), (405, "GET, HEAD"))
        answered = service.call("POST", "/api/server")  # a change without the guard: refused before any route
        self.assertEqual(answered["statusCode"], 403)
        self.assertIn("x-cad-viewer", payload(answered)["error"])


    def test_a_failure_of_ours_is_a_500_that_names_nothing_of_the_backend(self) -> None:
        service = Service()
        token = service.token("alice")

        def fails(_ident):
            raise RuntimeError("arn:aws:iam::000000000000:role/the-functions-role may not read it")

        service.store.document = fails
        with contextlib.redirect_stderr(io.StringIO()) as logged:
            answered = service.call("GET", "/api/documents/00000000-0000-4000-8000-000000000000", token=token)
        self.assertEqual(answered["statusCode"], 500)
        self.assertNotIn("arn:", answered["body"])
        self.assertIn("RuntimeError", payload(answered)["error"])
        self.assertIn("arn:aws:iam", logged.getvalue())  # the log has it whole


class FeedbackTest(unittest.TestCase):
    """A person's feedback: offered to an account where the stage names its own API (its stack's ``API_URL``) and sent
    there; to a visitor, or on a stage that names none, not offered at all."""

    REPORT = json.dumps({"kind": "idea", "message": "Bolts.", "include_context": True}).encode()
    SEND = {"x-cad-viewer": "1", "content-type": "application/json"}

    def test_a_visitor_is_not_offered_it_and_an_account_is(self) -> None:
        service = Service()
        alice = service.account("alice")
        shared = service.document(alice, {"plate.step": STEP}, shared=True)
        # A shared document's page, read by no one signed in: it reads the document, and what it is told of the
        # service names no feedback, so it shows no Feedback; a report sent anyway is refused as every route refuses
        # no one.
        self.assertEqual(service.call("GET", f"/api/documents/{shared['id']}")["statusCode"], 200)
        self.assertNotIn("feedback", payload(service.call("GET", "/api/server"))["features"])
        self.assertEqual(service.call("POST", "/api/feedback", headers=self.SEND, body=self.REPORT)["statusCode"], 401)
        # The account, by its browser's session or a token, one that only reads among them: offered.
        for asked in ({"cookies": [service.session(alice)]}, {"token": service.token(alice)},
                      {"token": service.token(alice, ["cad:read"])}):
            with self.subTest(asked=sorted(asked)):
                self.assertEqual(payload(service.call("GET", "/api/server", **asked))["features"]["feedback"], {})
                self.assertEqual(payload(service.call("GET", "/api/feedback", **asked)),
                                 {"source": "viewer", "version": FACTS.release})

    def test_a_stage_that_names_no_api_offers_none(self) -> None:
        service = Service(api="")
        token = service.token("alice")
        self.assertNotIn("feedback", payload(service.call("GET", "/api/server", token=token))["features"])
        for method, body in (("GET", None), ("POST", self.REPORT)):
            with self.subTest(method=method):
                answered = service.call(method, "/api/feedback", token=token, headers=self.SEND, body=body)
                self.assertEqual((answered["statusCode"], payload(answered)["code"]), (501, "absent"))
        # An address that is not http(s) is none.
        self.assertNotIn("feedback", payload(Service(api="api.example/v1").call("GET", "/api/server",
                                                                                 token=token))["features"])

    def test_a_report_goes_to_the_stages_own_api(self) -> None:
        received: list[tuple[str, dict]] = []

        class Api(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                received.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                answer = b'{"id": "0b8f2c1e-6a4d-4c1b-9d7e-2f3a4b5c6d7e"}'
                self.send_response(201)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            def log_message(self, *args) -> None:
                pass

        api = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Api)
        threading.Thread(target=api.serve_forever, daemon=True).start()
        self.addCleanup(api.server_close)
        self.addCleanup(api.shutdown)
        service = Service(api=f"http://127.0.0.1:{api.server_address[1]}/stage/v1/")
        token = service.token("alice")
        # CAD_API_URL, which points a computer's cad at another API, is not the stage's.
        with mock.patch.dict(os.environ, {"CAD_API_URL": "http://127.0.0.1:9/elsewhere"}):
            answered = service.call("POST", "/api/feedback", token=token, headers=self.SEND, body=self.REPORT)
        self.assertEqual((answered["statusCode"], payload(answered)), (201, {"id": "0b8f2c1e-6a4d-4c1b-9d7e-2f3a4b5c6d7e"}))
        self.assertEqual(received, [("/stage/v1/feedback", {"schema": 1, "kind": "idea", "message": "Bolts.",
                                                            "source": "viewer", "version": FACTS.release})])

    def test_a_report_past_what_can_arrive_is_the_services_own_413_and_nothing_is_sent(self) -> None:
        # The same ceilings as a computer's service (``cad._service.feedback``): a body within 6 MB less the event's
        # wrapping and what the service adds, a screenshot within that less the text, as base64.
        from cad.hosted import feedback

        service = Service()
        token = service.token("alice")
        self.assertEqual((feedback.MAX_BODY_BYTES, feedback.MAX_SCREENSHOT_BYTES), (5_933_440, 4_376_352))
        large = base64.b64encode(b"\0" * (feedback.MAX_SCREENSHOT_BYTES + 1)).decode("ascii")
        body = json.dumps({"kind": "bug", "message": "Hi", "include_context": True,
                           "screenshots": [{"type": "image/png", "data": large}]}).encode()
        answered = service.call("POST", "/api/feedback", token=token, headers=self.SEND, body=body)
        self.assertEqual((answered["statusCode"], payload(answered)["error"]),
                         (413, f"a screenshot is over {feedback.MAX_SCREENSHOT_BYTES} bytes"))
        answered = service.call("POST", "/api/feedback", token=token, headers=self.SEND,
                                body=b" " * (feedback.MAX_BODY_BYTES + 1))
        self.assertEqual((answered["statusCode"], payload(answered)["error"]),
                         (413, f"the request's body is over {feedback.MAX_BODY_BYTES} bytes"))

    def test_the_function_reads_the_address_its_stack_names(self) -> None:
        from cad_fun import function

        boto3, botocore, config = (types.ModuleType(name) for name in ("boto3", "botocore", "botocore.config"))
        boto3.client = lambda *args, **kwargs: mock.MagicMock(name=str(args[:1]))
        config.Config = lambda **kwargs: kwargs
        botocore.config = config
        environ = {"AWS_REGION": "us-east-2", "BUCKET": "b", "ACCOUNTS_TABLE": "a", "DOCUMENTS_TABLE": "d",
                   "FEED_TABLE": "f", "TOKENS_TABLE": "t", "IDENTITIES_TABLE": "i", "SESSIONS_TABLE": "s",
                   "CODES_TABLE": "c", "OAUTH_TABLE": "o"}
        with mock.patch.dict(sys.modules, {"boto3": boto3, "botocore": botocore, "botocore.config": config}):
            self.assertEqual(function.app_of_environment({**environ, "API_URL": "https://api.example/v1/"}).api,
                             "https://api.example/v1")
            self.assertEqual(function.app_of_environment({**environ, "API_URL": ""}).api, "")
            self.assertIsNone(function.app_of_environment(environ).backend.feedback)


class HomeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        self.token = self.service.token("alice")
        self.bracket = self.service.document("alice", {"parts/bracket.step": STEP})
        self.arm = self.service.document("alice", {"arm.glb": GLB, "arm.bin": b"buffer"})
        self.service.document("bob", {"secret.step": STEP})

    def home(self, place: str, **query: str) -> dict:
        answered = self.service.call("GET", "/api/home", token=self.token, query={"place": place, **query})
        self.assertEqual(answered["statusCode"], 200, answered["body"])
        return payload(answered)

    def test_recents_are_the_accounts_documents_in_the_local_rows(self) -> None:
        read = self.home("recents")
        self.assertEqual(set(read), {"place", "q", "rows", "recent", "projects", "truncated", "revision"})
        self.assertEqual((read["place"], read["q"], read["recent"], read["projects"], read["truncated"]),
                         ("recents", None, [], [], False))
        self.assertEqual([row["id"] for row in read["rows"]], [self.arm["id"], self.bracket["id"]])
        arm = read["rows"][0]
        self.assertEqual(arm["path"], f"https://d123.cloudfront.example/p/{self.arm['id']}")
        self.assertEqual((arm["kind"], arm["name"], arm["size"], arm["version"]),
                         ("glb", "arm.glb", len(GLB), hashlib.sha256(GLB).hexdigest()))
        self.assertEqual((arm["folder"], arm["gone"], arm["project"], arm["starred"], arm["picture"]),
                         (False, False, None, False, None))
        # A row has the local row's keys, every one, and the account's name of the document and whether it is shared.
        with temporary_directory(prefix="cad-hosted-row-") as folder:
            path = os.path.join(folder, "bracket.step")
            with open(path, "wb") as written:
                written.write(STEP)
            self.assertEqual(set(arm), {*local_row(path, self.bracket["id"], os.stat(path)), "location", "shared"})
        self.assertEqual(self.home("recents")["revision"], read["revision"])
        self.service.document("alice", {"parts/bracket.step": STEP + b"\n"}, document=self.bracket["id"])
        moved = self.home("recents")
        self.assertNotEqual(moved["revision"], read["revision"])
        self.assertEqual(moved["rows"][0]["id"], self.bracket["id"])

    def test_starred_search_and_projects(self) -> None:
        stored = self.service.dynamodb.items["t-documents"]
        key = next(key for key, value in stored.items() if value["id"] == {"S": self.bracket["id"]})
        stored[key] = {**stored[key], **item({"starred": True})}
        self.assertEqual([row["id"] for row in self.home("starred")["rows"]], [self.bracket["id"]])
        self.assertEqual([row["id"] for row in self.home("recents")["rows"]], [self.bracket["id"], self.arm["id"]])
        found = self.home("recents", q="  BRACKET ")
        self.assertEqual(([row["id"] for row in found["rows"]], found["q"], found["revision"]),
                         ([self.bracket["id"]], "BRACKET", None))
        self.assertEqual(self.home("projects")["rows"], [])

    def test_places_that_are_none_or_name_nothing(self) -> None:
        for query, status in (({"place": "project/" + self.bracket["id"]}, 404), ({"place": "elsewhere"}, 400),
                              ({}, 400), ({"place": "projects", "q": "x"}, 400)):
            with self.subTest(query=query):
                answered = self.service.call("GET", "/api/home", token=self.token, query=query)
                self.assertEqual(answered["statusCode"], status)
                self.assertEqual(set(payload(answered)), {"error", "hint"})

    def test_the_home_is_an_accounts(self) -> None:
        for token in (None, "cad_nobody"):
            answered = self.service.call("GET", "/api/home", token=token, query={"place": "recents"})
            self.assertEqual(answered["statusCode"], 401)
            self.assertEqual(answered["headers"]["www-authenticate"], "Bearer")
        # How to sign in: to this stage by its origin, which cad login is told; to cad.fun as it always said.
        for host, hint in ((HOST, f"sign in to {ORIGIN} first: cad login {ORIGIN}, or a token in CAD_TOKEN "
                                  "(Authorization: Bearer <token>)"),
                           ("cad.fun", "sign in to cad.fun first: cad login, or a token in CAD_TOKEN (Authorization: "
                                       "Bearer <token>)")):
            with self.subTest(host=host):
                said = self.service.call("GET", "/api/home", query={"place": "recents"}, host=host)
                self.assertEqual(payload(said)["hint"], hint)
        bob = self.service.call("GET", "/api/home", token=self.service.token("bob"), query={"place": "recents"})
        self.assertEqual([row["name"] for row in payload(bob)["rows"]], ["secret.step"])

    def test_a_token_past_its_time_admits_no_one(self) -> None:
        old = self.service.auth.tokens.make("alice", {"name": "old", "days": 30})["token"]
        self.service.clock.now += 31 * 86400
        answered = self.service.call("GET", "/api/home", token=old, query={"place": "recents"})
        self.assertEqual(answered["statusCode"], 401)


class DocumentTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        self.token = self.service.token("alice")
        self.model = self.service.document("alice", {"bracket.step": STEP, "notes/readme.step": STEP + b"2"},
                                           parameters=PARAMETERS)

    def get(self, route: str, token: str | None = "", **query: str) -> dict:
        return self.service.call("GET", route, token=self.token if token == "" else token, query=query)

    def test_a_documents_read_is_the_local_shape(self) -> None:
        answered = self.get(f"/api/documents/{self.model['id']}")
        self.assertEqual(answered["statusCode"], 200)
        read = payload(answered)
        # The local read's keys, and beside them what only its owner reads: the account's name of it, whether it is
        # shared, its link.
        self.assertEqual(set(read), {"id", "kind", "name", "version", "files", "artifacts", "exports", "parameters",
                                     "location", "shared", "link"})
        self.assertEqual(read["artifacts"], {"kinds": ["structure", "mesh", "elements"],
                                             "version": read["files"][0]["version"]})
        self.assertEqual(read["exports"], {"formats": ["step", "stl", "threemf", "glb", "xbf"], "own": "step"})
        self.assertEqual((read["id"], read["kind"], read["name"], read["version"]),
                         (self.model["id"], "step", "bracket.step", self.model["version"]))
        self.assertEqual(read["files"], [{"name": "bracket.step", "size": len(STEP), "version": hashlib.sha256(STEP).hexdigest()},
                                         {"name": "notes/readme.step", "size": len(STEP) + 1,
                                          "version": hashlib.sha256(STEP + b"2").hexdigest()}])
        # As the local service answers a model no live worker holds.
        self.assertEqual([(row["name"], row["writable"], row["reason"], row["source"]) for row in read["parameters"]],
                         [("width", False, "no_worker", None)])
        plain = self.service.document("alice", {"plate.step": STEP})
        self.assertNotIn("parameters", payload(self.get(f"/api/documents/{plain['id']}")))

    def test_a_document_is_its_accounts(self) -> None:
        bob = self.service.token("bob")
        for path in (f"/api/documents/{self.model['id']}", f"/api/documents/{self.model['id']}/thumbnail"):
            with self.subTest(path=path):
                self.assertEqual(self.get(path, token=bob)["statusCode"], 404)  # as one that is not there
                self.assertEqual(self.get(path, token=None)["statusCode"], 401)
        answered = self.get(f"/api/documents/{self.model['id']}/file", token=bob, name="bracket.step")
        self.assertEqual(answered["statusCode"], 404)
        for ident in ("00000000-0000-4000-8000-000000000000", "not-an-id"):
            answered = self.get(f"/api/documents/{ident}")
            self.assertEqual((answered["statusCode"], set(payload(answered))), (404, {"error", "hint"}))
        self.assertEqual(self.get("/api/documents")["statusCode"], 400)  # a document is read by its id
        by_path = self.get("/api/documents", path="/home/me/a.step")  # a computer's: no file here has a path
        self.assertEqual((by_path["statusCode"], payload(by_path)["code"]), (501, "absent"))
        self.assertEqual(self.get(f"/api/documents/{self.model['id']}/other")["statusCode"], 404)

    def test_a_file_is_a_short_lived_link_to_its_bytes(self) -> None:
        answered = self.get(f"/api/documents/{self.model['id']}/file", name="notes/readme.step")
        self.assertEqual(answered["statusCode"], 307)
        self.assertEqual(answered["headers"]["cache-control"], "no-store")
        self.assertEqual(answered["headers"]["x-cad-version"], hashlib.sha256(STEP + b"2").hexdigest())
        self.assertEqual(self.service.s3.fetch(answered["headers"]["location"]), (STEP + b"2", "model/step"))
        self.assertEqual(self.get(f"/api/documents/{self.model['id']}/file", name="other.step")["statusCode"], 404)
        answered = self.get(f"/api/documents/{self.model['id']}/file")
        self.assertEqual(answered["statusCode"], 400)
        self.assertIn("?name=", payload(answered)["error"])

    def test_no_picture_and_no_preview(self) -> None:
        answered = self.get(f"/api/documents/{self.model['id']}/thumbnail")
        self.assertEqual((answered["statusCode"], set(payload(answered))), (404, {"error", "hint"}))
        path = f"/api/documents/{self.model['id']}/preview"
        body = json.dumps({"values": {"width": 50}, "page": "p"}).encode()
        answered = self.service.call("POST", path, token=self.token, body=body, headers={"x-cad-viewer": "1"})
        self.assertEqual(answered["statusCode"], 409)
        self.assertEqual(payload(answered)["code"], "no_worker")
        self.assertEqual(self.get(path)["statusCode"], 405)

    def test_an_export_and_what_a_page_draws_are_asked_as_locally_and_made_by_the_cad_functions(self) -> None:
        # The local route's guard and reads first (test_aws_pieces.py says the rest); a deployment without the CAD
        # functions writes nothing and draws nothing, and says so: its own format is the file itself, a link.
        path = f"/api/documents/{self.model['id']}/export"
        query = {"format": "stl", "version": self.model["files"][0]["version"]}
        answered = self.get(path, **query)
        self.assertEqual(answered["statusCode"], 403)
        self.assertIn("x-cad-viewer", payload(answered)["error"])
        answered = self.service.call("GET", path, token=self.token, query=query, headers={"x-cad-viewer": "1"})
        self.assertEqual((answered["statusCode"], set(payload(answered))), (501, {"error", "hint"}))
        self.assertIn("not offered by this deployment", payload(answered)["error"])
        own = self.service.call("GET", path, token=self.token, query={**query, "format": "step"},
                                headers={"x-cad-viewer": "1"})
        self.assertEqual((own["statusCode"], own["headers"]["x-cad-version"]),
                         (307, self.model["files"][0]["version"]))
        drawn = self.service.call("GET", "/api/derived", token=self.token, query={
            "kind": "mesh", "id": "part@1", "doc": self.model["id"], "version": self.model["files"][0]["version"]})
        self.assertEqual(drawn["statusCode"], 501)
        self.assertIn("/api/derived is not offered by this deployment", payload(drawn)["error"])
        bob = self.service.token("bob")
        answered = self.service.call("GET", path, token=bob, query=query, headers={"x-cad-viewer": "1"})
        self.assertEqual(answered["statusCode"], 404)  # another account's, as one that is not there
        self.assertEqual(self.service.call("POST", path, token=self.token, headers={"x-cad-viewer": "1"})["statusCode"], 405)


class PageTest(unittest.TestCase):
    INLINE = b"globalThis.chunks={};"
    BUILT = (b"<!doctype html><html><head><script>" + INLINE + b"</script><script type=\"module\" src=\"./assets/i.js\">"
             b"</script><title>CAD</title></head><body></body></html>")

    def setUp(self) -> None:
        self.service = Service()
        self.alice = self.service.account("alice")
        self.bob = self.service.account("bob")
        self.mine = self.service.document(self.alice, {"arm.step": STEP})
        self.shared = self.service.document(self.alice, {"plate.step": STEP}, shared=True)

    def deployed(self) -> None:
        self.service.s3.put_object(Bucket="t-bucket", Key="site/index.html", Body=self.BUILT)

    def test_the_page_is_the_viewers_with_its_base_and_its_policy(self) -> None:
        cookie = [self.service.session(self.alice)]
        answered = self.service.call("GET", f"/p/{self.mine['id']}", cookies=cookie)
        self.assertEqual(answered["statusCode"], 404)  # no page deployed
        self.deployed()
        answered = self.service.call("GET", f"/p/{self.mine['id']}", cookies=cookie)
        self.assertEqual(answered["statusCode"], 200)
        headers = answered["headers"]
        self.assertEqual(headers["content-type"], "text/html; charset=utf-8")
        self.assertEqual(answered["body"], self.BUILT.decode().replace("<head>", '<head><base href="/">'))
        policy = dict(part.split(" ", 1) for part in headers["content-security-policy"].split("; "))
        digest = base64.b64encode(hashlib.sha256(self.INLINE).digest()).decode()
        # Its inline script by its hash, the module by its origin; never 'unsafe-inline' for a script.
        self.assertEqual(policy["script-src"], f"'self' 'wasm-unsafe-eval' 'sha256-{digest}'")
        self.assertEqual(policy["connect-src"], "'self' wss://d123.cloudfront.example data: blob: https://t-bucket.s3.example")
        self.assertEqual((policy["frame-ancestors"], policy["base-uri"], policy["form-action"]), ("'none'", "'self'", "'none'"))
        self.assertEqual((headers["x-frame-options"], headers["referrer-policy"], headers["x-content-type-options"]),
                         ("DENY", "same-origin", "nosniff"))
        self.assertEqual((headers["cache-control"], headers["vary"]), ("private, no-cache", "Cookie"))
        head = self.service.call("HEAD", f"/p/{self.mine['id']}", cookies=cookie)
        self.assertEqual((head["statusCode"], head["body"]), (200, ""))
        self.assertEqual(self.service.call("GET", "/elsewhere")["statusCode"], 404)

    def test_the_home_is_for_a_browser_signed_in(self) -> None:
        self.deployed()
        # Signed in to no one, the site's front page, and a cookie whose session is over ended with the answer:
        # CloudFront sends a browser that carries one from / to the home, so without this the two would send it round.
        for cookies in (None, ["cad_session=over"]):
            away = self.service.call("GET", "/home", cookies=cookies)
            self.assertEqual((away["statusCode"], away["headers"]["location"], away["headers"]["cache-control"]),
                             (302, "/", "no-store"))
            self.assertEqual(away["cookies"], ["cad_session=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0"])
        home = self.service.call("GET", "/home", cookies=[self.service.session(self.alice)])
        self.assertEqual(home["statusCode"], 200)
        self.assertIn('<base href="/">', home["body"])
        self.assertEqual(self.service.call("POST", "/home", headers={"x-cad-viewer": "1"},
                                           cookies=[self.service.session(self.alice)])["statusCode"], 405)

    def test_what_the_static_site_has_no_file_for_is_its_redirect_or_its_page_for_nothing(self) -> None:
        from cad_fun import function

        function._site_kept.clear()
        self.addCleanup(function._site_kept.clear)
        missing = self.service.call("GET", "/site-missing/docs/nowhere")
        self.assertEqual((missing["statusCode"], missing["body"], missing["headers"]["content-type"]),
                         (404, "Not found\n", "text/plain; charset=utf-8"))
        function._site_kept.clear()
        put = self.service.s3.put_object
        put(Bucket="t-bucket", Key="site/404.html", Body=b"<!DOCTYPE html><title>404</title>")
        put(Bucket="t-bucket", Key="site/redirects.json", Body=json.dumps([
            {"source": "/docs/reference/commands", "destination": "/docs/reference/cli", "status": 308},
            {"source": "/go/printer", "destination": "https://store.example/printer", "status": 307}]).encode())
        missing = self.service.call("GET", "/site-missing/docs/nowhere", cookies=[self.service.session(self.alice)])
        self.assertEqual((missing["statusCode"], missing["body"]), (404, "<!DOCTYPE html><title>404</title>"))
        self.assertEqual(missing["headers"], {"x-content-type-options": "nosniff", "cache-control": "public, max-age=60",
                                              "content-type": "text/html; charset=utf-8"})
        self.assertNotIn("cookies", missing)
        for asked, status, location in (
                ("/docs/reference/commands", 308, "/docs/reference/cli"),
                ("/go/printer", 307, "https://store.example/printer"),
                ("/docs/install/", 308, "/docs/install"), ("/docs/install.html", 308, "/docs/install"),
                ("/docs/", 308, "/docs"), ("//evil.example/", 308, "/evil.example"),
                ("//evil.example/x.html", 308, "/evil.example/x")):
            moved = self.service.call("GET", f"/site-missing{asked}")
            self.assertEqual((moved["statusCode"], moved["headers"]["location"], moved["headers"]["cache-control"]),
                             (status, location, "public, max-age=300"), asked)
        # A path of the function's own under it is the site's still: no route answers there.
        self.assertEqual(self.service.call("GET", "/site-missing/api/server")["statusCode"], 404)
        self.assertEqual(self.service.call("GET", "/site-missing")["statusCode"], 404)
        # Only through CloudFront, as every path is.
        self.assertEqual(self.service.call("GET", "/site-missing/docs/nowhere", direct=True)["statusCode"], 403)

    def test_a_documents_page_is_shown_to_who_reads_it_and_nothing_else_says_what_is_there(self) -> None:
        self.deployed()
        alice, bob = [self.service.session(self.alice)], [self.service.session(self.bob)]
        self.assertEqual(self.service.call("GET", f"/p/{self.mine['id']}", cookies=alice)["statusCode"], 200)
        # A shared document's page, for anyone: signed in to no one, or to another account.
        self.assertEqual(self.service.call("GET", f"/p/{self.shared['id']}")["statusCode"], 200)
        self.assertEqual(self.service.call("GET", f"/p/{self.shared['id']}", cookies=bob)["statusCode"], 200)
        # Another account's document that is not shared, and an id that is no document's: one page, the same.
        unknown = "00000000-0000-4000-8000-000000000000"
        theirs, nothing = (self.service.call("GET", f"/p/{ident}", cookies=bob) for ident in (self.mine["id"], unknown))
        self.assertEqual((theirs["statusCode"], nothing["statusCode"]), (404, 404))
        self.assertEqual(theirs["body"], nothing["body"])
        self.assertNotIn("/signin", theirs["body"])
        # Signed in to no one: the same for both, with the way to sign in and come back.
        theirs, nothing = (self.service.call("GET", f"/p/{ident}") for ident in (self.mine["id"], unknown))
        self.assertEqual((theirs["statusCode"], nothing["statusCode"]), (404, 404))
        self.assertEqual(theirs["body"].replace(self.mine["id"], unknown), nothing["body"])
        self.assertIn(f'href="/signin?next=%2Fp%2F{self.mine["id"]}"', theirs["body"])
        self.assertEqual(theirs["headers"]["cache-control"], "no-store")
        # A shared document of a suspended account is no one's to visit.
        self.service.dynamodb.update_item(TableName="t-accounts", Key=item({"id": self.alice}),
                                          UpdateExpression="SET #s = :s", ExpressionAttributeNames={"#s": "suspended"},
                                          ExpressionAttributeValues=item({":s": True}))
        self.assertEqual(self.service.call("GET", f"/p/{self.shared['id']}")["statusCode"], 404)


class AdapterTest(unittest.TestCase):
    def test_a_function_urls_request_as_the_local_services(self) -> None:
        event = {"rawPath": "/api/documents/x/file", "rawQueryString": "name=a%20b.step&name=c",
                 "headers": {"Authorization": "Bearer t", "x-cad-viewer": "1"}, "cookies": ["a=1", "b=2"],
                 "requestContext": {"http": {"method": "head"}}, "isBase64Encoded": True,
                 "body": base64.b64encode(b"\x00body").decode()}
        request = request_of(event)
        self.assertEqual((request.method, request.is_head, request.path), ("GET", True, "/api/documents/x/file"))
        self.assertEqual(request.query.get("name"), "a b.step")  # the first, as URLSearchParams
        self.assertEqual((request.header("authorization"), request.header("cookie")), ("Bearer t", "a=1; b=2"))
        self.assertEqual(request.body(), b"\x00body")


if __name__ == "__main__":
    unittest.main()
