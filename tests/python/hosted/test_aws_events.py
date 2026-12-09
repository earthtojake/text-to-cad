"""The hosted service's event socket (apps/hosted/service/cad_fun/event_socket.py, events.py, publisher.py),
called as API Gateway's WebSocket API and the feed table's stream call its functions: the handshake's gates, a
watch's answer, a change said to the sockets that watch it, and a cursor read again, each held to the local
socket's messages."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import unittest
from typing import Any
from unittest import mock

from tests.python.hosted.aws_fakes import MESSAGE_BYTES, ClientError, FakeSockets
from tests.python.hosted.aws_service import FACTS, VOUCH, Service, payload
from tests.python.support.paths import REPO_ROOT

from cad._service import wire
from cad._viewer.home import parse_place
from cad_fun import events
from cad_fun.app import Facts, HostedApp
from cad_fun.event_socket import LIFE, Connections, EventSocket, messages
from cad_fun.function import _settings
from cad_fun.publisher import Publisher

STEP = b"ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
HOST = "d123.cloudfront.example"
ENGINE = {"event": "engine", "data": {"instance": FACTS.instance, "identityToken": FACTS.identity,
                                      "release": FACTS.release, "update": None, "notices": []}}
NOWHERE = "00000000-0000-4000-8000-000000000000"


class Sockets(Service):
    """The service with its event socket: the WebSocket API's routes and the publisher over the same stand-ins,
    called as API Gateway and the feed's stream call them."""

    def __init__(self) -> None:
        super().__init__()
        self.dynamodb.table("connections", "t-connections")
        self.api = FakeSockets()
        self.connections = Connections(self.dynamodb, "t-connections", clock=self.clock)
        self.socket = EventSocket(self.app, self.connections, self.api)
        self.publisher = Publisher(self.app, self.connections, self.api)
        self.made = 0

    def connect(self, *, token: str | None = None, query: dict[str, str] | None = None,
                headers: dict[str, str] | None = None, host: str = HOST,
                direct: bool = False) -> tuple[str, dict[str, Any]]:
        """A handshake as API Gateway hands it over, come through CloudFront (the host it was asked for in
        ``X-Forwarded-Host``, the origin secret beside it), or with ``direct`` to the WebSocket API's own address: the
        connection's id and the function's answer. One it admits is open from then on."""
        self.made += 1
        connection = f"connection-{self.made}="
        sent = {"Host": "abc.execute-api.us-east-2.amazonaws.com", "X-Forwarded-Host": host,
                "Sec-WebSocket-Version": "13", "Sec-WebSocket-Key": "AAAAAAAAAAAAAAAAAAAAAA==",
                **({} if direct else {"X-Cad-Origin-Secret": VOUCH}), **(headers or {})}
        if token is not None:
            sent["Authorization"] = f"Bearer {token}"
        answered = self.socket.route({
            "headers": sent, "multiValueHeaders": {name: [value] for name, value in sent.items()},
            "queryStringParameters": query or None,
            "multiValueQueryStringParameters": {name: [value] for name, value in (query or {}).items()} or None,
            "requestContext": {"routeKey": "$connect", "eventType": "CONNECT", "connectionId": connection},
            "isBase64Encoded": False})
        if answered["statusCode"] == 200:
            self.api.open.add(connection)
        return connection, answered

    def opened(self, account: str, **options: Any) -> str:
        """A connection of ``account``'s, admitted by its token."""
        connection, answered = self.connect(token=self.token(account), **options)
        assert answered == {"statusCode": 200}, answered
        return connection

    def say(self, connection: str, message: Any, *, binary: bool = False) -> list[dict[str, Any]]:
        """Every batch a connection is told for a message it sends, in order: those said through the management
        client, then the route's response."""
        before = len(self.api.sent.get(connection, []))
        answered = self.socket.route({
            "requestContext": {"routeKey": "$default", "eventType": "MESSAGE", "connectionId": connection},
            "body": message if isinstance(message, str) else json.dumps(message), "isBase64Encoded": binary})
        assert answered["statusCode"] == 200, answered
        texts = [*self.api.sent.get(connection, [])[before:], answered["body"]]
        assert all(len(text.encode("utf-8")) <= MESSAGE_BYTES for text in texts)
        return [json.loads(text) for text in texts]

    def watch(self, connection: str, documents: list[str] = (), places: list[str] = (),
              cursor: str | None = None) -> dict[str, Any]:
        """A watch's one answer."""
        batch, = self.say(connection, {"watch": {"documents": list(documents), "places": list(places)},
                                       "cursor": cursor})
        return batch

    def disconnect(self, connection: str) -> None:
        self.api.open.discard(connection)
        self.socket.route({"requestContext": {"routeKey": "$disconnect", "eventType": "DISCONNECT",
                                              "connectionId": connection}})

    def publish(self) -> dict[str, list[dict[str, Any]]]:
        """The feed's stream read by the publisher: what each connection was told by it, in order."""
        before = {connection: len(told) for connection, told in self.api.sent.items()}
        self.publisher.publish(self.dynamodb.stream("t-feed"))
        return {connection: [json.loads(text) for text in told[before.get(connection, 0):]]
                for connection, told in self.api.sent.items() if len(told) > before.get(connection, 0)}

    def step(self, account: str, name: str = "arm.step", data: bytes = STEP, **options: Any) -> dict[str, Any]:
        return self.document(account, {name: data}, **options)

    def revision(self, account: str, place: str, host: str = HOST) -> str:
        """The revision the home's read of ``place`` answers ``account`` now, asked at ``host``."""
        return payload(self.call("GET", "/api/home", token=self.token(account), query={"place": place},
                                 host=host))["revision"]


def said(record: dict[str, Any]) -> dict[str, Any]:
    """A document's ``document`` event, as its read says it."""
    return {"event": "document", "data": {"id": record["id"], "version": record["version"], "files": [
        {"name": each["name"], "size": each["size"], "version": each["version"]} for each in record["files"]]}}


def home(service: Sockets, account: str, place: str, host: str = HOST) -> dict[str, Any]:
    return {"event": "home", "data": {"place": place, "revision": service.revision(account, place, host)}}


class HandshakeTest(unittest.TestCase):
    def test_a_handshake_is_held_to_who_is_asking(self) -> None:
        service = Sockets()
        _, answered = service.connect()
        self.assertEqual(answered["statusCode"], 401)
        self.assertEqual(answered["headers"]["www-authenticate"], "Bearer")
        self.assertEqual(set(json.loads(answered["body"])), {"error", "hint"})
        self.assertEqual(service.connect(token="cad_pat_nobody")[1]["statusCode"], 401)
        self.assertEqual(service.connect(query={"token": "cad_pat_nobody"})[1]["statusCode"], 401)
        self.assertEqual(service.dynamodb.items["t-connections"], {})  # a refused handshake is no connection
        token = service.token("alice")
        connection, answered = service.connect(token=token)
        self.assertEqual(answered, {"statusCode": 200})
        held = service.connections.get(connection)
        self.assertEqual((held["account"], held["via"], held["origin"]), ("alice", "bearer", f"https://{HOST}"))
        self.assertEqual(held["expires"], int(held["connected"]) + LIFE)

    def test_a_page_gives_its_token_in_the_address_as_the_local_socket_takes_it(self) -> None:
        service = Sockets()
        token = service.token("alice")
        connection, answered = service.connect(query={"token": token}, headers={"Origin": f"https://{HOST}"})
        self.assertEqual(answered, {"statusCode": 200})
        self.assertEqual(service.connections.get(connection)["account"], "alice")
        # The header is the credential where both came: a wrong one is not made good by the address.
        self.assertEqual(service.connect(token="cad_pat_nobody", query={"token": token})[1]["statusCode"], 401)

    def test_a_page_of_the_services_own_is_admitted_by_its_session(self) -> None:
        service = Sockets()
        alice = service.account("alice")
        cookie = service.session(alice)
        connection, answered = service.connect(headers={"Origin": f"https://{HOST}", "Cookie": cookie})
        self.assertEqual(answered, {"statusCode": 200})
        held = service.connections.get(connection)
        self.assertEqual((held["account"], held["via"]), (alice, "cookie"))
        self.assertEqual(service.watch(connection, places=["recents"])["events"][0], ENGINE)
        # A browser sends the cookie with another site's page's socket too: that one is refused by its origin.
        _, answered = service.connect(headers={"Origin": "https://evil.example", "Cookie": cookie})
        self.assertEqual(answered["statusCode"], 403)
        # A session that ended, or a cookie of none, is no one; the handshake's answer renews no session.
        self.assertEqual(service.connect(headers={"Origin": f"https://{HOST}", "Cookie": "cad_session=" + "x" * 43})
                         [1]["statusCode"], 401)
        self.assertEqual(service.auth.sessions._due, {})

    def test_a_suspended_account_or_a_credential_without_read_is_refused_as_on_routes(self) -> None:
        service = Sockets()
        alice = service.account("alice")
        build_only = service.token(alice, ["cad:build"])
        _, answered = service.connect(token=build_only)
        self.assertEqual(answered["statusCode"], 403)
        self.assertIn("cad:read", json.loads(answered["body"])["error"])
        token, cookie = service.token(alice), service.session(alice)
        service.auth.accounts.accounts.update({"id": alice}, "SET #s = :yes", {"#s": "suspended"}, {":yes": True})
        _, answered = service.connect(token=token)
        self.assertEqual(answered["statusCode"], 403)
        self.assertIn("suspended", json.loads(answered["body"])["error"])
        # A suspended account's session signs in no one, as on routes.
        self.assertEqual(service.connect(headers={"Origin": f"https://{HOST}", "Cookie": cookie})[1]["statusCode"], 401)

    def test_the_viewers_address_and_the_origin_secret_are_never_read(self) -> None:
        service = Sockets()
        seen = []
        asked = service.app.who.ask
        service.app.who.ask = lambda request: seen.append(dict(request.headers)) or asked(request)
        connection, answered = service.connect(token=service.token("alice"), headers={
            "X-Viewer-Address": "192.0.2.99"})
        self.assertEqual(answered, {"statusCode": 200})
        self.assertNotIn("x-viewer-address", seen[0])
        self.assertNotIn("x-cad-origin-secret", seen[0])

    def test_a_handshake_that_did_not_come_through_cloudfront_is_refused_first(self) -> None:
        service = Sockets()
        token = service.token("alice")
        for headers in ({}, {"X-Cad-Origin-Secret": "guessed"}):
            with self.subTest(headers=headers):
                _, answered = service.connect(token=token, direct=True, headers=headers)
                self.assertEqual(answered["statusCode"], 403)
                self.assertIn("not the service's", json.loads(answered["body"])["error"])
        self.assertEqual(service.connect(direct=True)[1]["statusCode"], 403)  # before who is asking
        self.assertEqual(service.api.open, set())

    def test_production_admits_no_handshake_without_its_origin_secret(self) -> None:
        # A stage that keeps none admits a handshake from anywhere, but production's fails closed: 503 to every one.
        service = Sockets()
        service.app.auth.origin_secret = lambda: ""
        token = service.token("alice")
        self.assertEqual(service.connect(token=token, direct=True)[1]["statusCode"], 200)
        with mock.patch.dict(os.environ, {"STAGE": "production"}), contextlib.redirect_stderr(io.StringIO()):
            for direct in (True, False):
                with self.subTest(direct=direct):
                    self.assertEqual(service.connect(token=token, direct=direct)[1]["statusCode"], 503)
        self.assertEqual(len(service.api.open), 1)

    def test_the_events_function_reads_the_origin_secret_alone_and_may_count_what_it_admits(self) -> None:
        # Its environment names the one parameter, not sign-in's path: the handshake's gate has the secret to hold
        # it to, and nothing else of the stage's secrets is the function's.
        class Ssm:
            class exceptions:
                class ParameterNotFound(Exception):
                    pass

            def __init__(self, held: dict[str, str]) -> None:
                self.held, self.asked = held, []

            def get_parameter(self, Name: str, WithDecryption: bool) -> dict[str, Any]:
                self.asked.append((Name, WithDecryption))
                if Name not in self.held:
                    raise self.exceptions.ParameterNotFound(Name)
                return {"Parameter": {"Name": Name, "Value": self.held[Name]}}

        name = "/cad-fun/staging/origin-secret"
        ssm = Ssm({name: "vouched"})
        settings = _settings({"ORIGIN_SECRET_PARAMETER": name}, lambda: ssm)()
        self.assertEqual((settings.origin_secret, settings.github, settings.code_key), ("vouched", False, None))
        self.assertEqual(ssm.asked, [(name, True)])
        self.assertIsNone(_settings({"ORIGIN_SECRET_PARAMETER": name}, lambda: Ssm({}))().origin_secret)
        template = (REPO_ROOT / "apps" / "hosted" / "template.yaml").read_text(encoding="utf-8")
        function = re.search(r"\n  Events:\n.*?\n  (?=\S)", template, re.S).group(0)
        self.assertIn("ORIGIN_SECRET_PARAMETER: !Sub /cad-fun/${Stage}/origin-secret", function)
        self.assertNotIn("SECRETS_PATH", function)
        self.assertIn("STAGE: !Ref Stage", function)  # production's handshakes fail closed without the secret
        role = re.search(r"\n  EventsRole:\n.*?\n  (?=\S)", template, re.S).group(0)
        self.assertEqual(re.findall(r"ssm:\w+", role), ["ssm:GetParameter"])
        self.assertRegex(role, r"Action: ssm:GetParameter\n\s+Resource: .*"
                               r":parameter/cad-fun/\$\{Stage\}/origin-secret\"")
        # What admits a handshake counts the account's requests, as the API function does, in the codes table.
        self.assertRegex(role, r"Action: \[dynamodb:UpdateItem, dynamodb:PutItem\].*\n\s+Resource: !GetAtt Codes.Arn")

    def test_an_address_names_nothing_but_the_token(self) -> None:
        service = Sockets()
        token = service.token("alice")
        _, answered = service.connect(token=token, query={"doc": NOWHERE, "home": "recents"})
        self.assertEqual(answered["statusCode"], 400)
        self.assertEqual(json.loads(answered["body"])["error"],
                         "the event socket names what it watches in its messages, not in doc, home")
        self.assertEqual(service.connect(query={"doc": NOWHERE})[1]["statusCode"], 401)  # who is asking comes first

    def test_a_browsers_page_must_be_the_services_own(self) -> None:
        service = Sockets()
        token = service.token("alice")
        for origin in ("https://evil.example", f"https://{HOST}:8443", f"https://{HOST}/path", "ftp://" + HOST, "null"):
            with self.subTest(origin=origin):
                _, answered = service.connect(query={"token": token}, headers={"Origin": origin})
                self.assertEqual(answered["statusCode"], 403)
                self.assertIn(f"a page of {origin} may not open", json.loads(answered["body"])["error"])
        # Its own: the host CloudFront was asked for, or the API's own (as Host); and no page at all.
        for headers in ({"Origin": f"https://{HOST}"}, {"Origin": f"https://{HOST}:443"},
                        {"Origin": "https://abc.execute-api.us-east-2.amazonaws.com"}, {}):
            with self.subTest(headers=headers):
                self.assertEqual(service.connect(query={"token": token}, headers=headers)[1], {"statusCode": 200})

    def test_asked_without_an_upgrade_it_is_the_local_426(self) -> None:
        service = Sockets()
        answered = service.call("GET", "/api/events")
        self.assertEqual(answered["statusCode"], 401)
        answered = service.call("GET", "/api/events", token=service.token("alice"))
        self.assertEqual(answered["statusCode"], 426)
        self.assertEqual((answered["headers"]["upgrade"], answered["headers"]["connection"]), ("websocket", "Upgrade"))
        self.assertIn("events are a WebSocket", payload(answered)["error"])
        self.assertEqual(service.call("POST", "/api/events", token=service.token("alice"),
                                      headers={"x-cad-viewer": "1"})["statusCode"], 405)
        # The local service's keys alone: a page knows the socket is there by its 426, as on the local service.
        self.assertNotIn("events", payload(service.call("GET", "/api/server"))["capabilities"])


class WatchTest(unittest.TestCase):
    def test_a_watch_is_answered_with_what_each_thing_it_names_is_now(self) -> None:
        service = Sockets()
        first = service.step("alice", facts={"units": "mm"})
        second = service.step("alice", "bracket.step", b"ISO-10303-21; bracket")
        connection = service.opened("alice")
        batch = service.watch(connection, [second["id"], first["id"]], ["recents", "starred", "projects"])
        with_facts = said(first)
        with_facts["data"]["facts"] = {"units": "mm"}
        # The service's facts first, then each document, each place, in the order named; no settings: it keeps none.
        self.assertEqual(batch["events"], [ENGINE, said(second), with_facts, home(service, "alice", "recents"),
                                           home(service, "alice", "starred"), home(service, "alice", "projects")])
        self.assertEqual(set(batch), {"events", "cursor"})
        self.assertRegex(batch["cursor"], r"^[0-9a-f]{16}\.2\.[0-9a-f]{16}$")
        # A document's event is its read's, and a place's revision the one its read answers at the socket's address.
        read = payload(service.call("GET", f"/api/documents/{first['id']}", token=service.token("alice")))
        self.assertEqual(batch["events"][2]["data"], {key: read[key] for key in ("id", "version", "files", "facts")})
        other = service.opened("alice", host="cad.example")
        elsewhere = service.watch(other, [], ["recents"])
        self.assertEqual(elsewhere["events"], [ENGINE, home(service, "alice", "recents", "cad.example")])
        self.assertNotEqual(elsewhere["events"][1], batch["events"][3])

    def test_a_name_it_cannot_watch_is_refused_alone_and_the_rest_stand(self) -> None:
        service = Sockets()
        mine, theirs = service.step("alice"), service.step("bob")
        connection = service.opened("alice")
        with self.assertRaises(ValueError) as none:
            parse_place("nowhere")
        batch = service.watch(connection, ["not-an-id", theirs["id"], mine["id"], NOWHERE, f"{mine['id']}~preview-{'0' * 16}"],
                              ["nowhere", "recents", f"project/{NOWHERE}"])
        # A place that is a project's names nothing here: watched, its revision null, as a project forgotten is.
        self.assertEqual(batch["events"], [ENGINE, said(mine), home(service, "alice", "recents"),
                                           {"event": "home", "data": {"place": f"project/{NOWHERE}", "revision": None}}])
        self.assertEqual(batch["refused"], [
            {"kind": "document", "name": "not-an-id",
             "error": "'not-an-id' is not a document id, nor a preview's (<id>~preview-<token>)"},
            # Another account's and one that is not there are refused in the same words.
            {"kind": "document", "name": theirs["id"], "error": f"no document {theirs['id']} is here"},
            {"kind": "document", "name": NOWHERE, "error": f"no document {NOWHERE} is here"},
            {"kind": "document", "name": f"{mine['id']}~preview-{'0' * 16}",
             "error": f"no document {mine['id']}~preview-{'0' * 16} is here"},
            {"kind": "place", "name": "nowhere", "error": str(none.exception)}])
        # Bob's change of his document is never said to Alice's socket, which named it.
        service.dynamodb.stream("t-feed")
        service.step("bob", data=b"ISO-10303-21; 2", document=theirs["id"])
        self.assertEqual(service.publish(), {})

    def test_a_watch_names_at_most_so_many_documents_each_read_once_together(self) -> None:
        service = Sockets()
        records = [service.step("alice", f"part-{index}.step", b"ISO-10303-21; %d" % index) for index in range(events.MOST + 2)]
        connection = service.opened("alice")
        reads: list[str] = []
        service.dynamodb.get_item, get_item = lambda **asked: (reads.append(asked["TableName"]), get_item(**asked))[1], service.dynamodb.get_item
        batches = service.say(connection, {"watch": {"documents": [each["id"] for each in records], "places": []}, "cursor": None})
        told = [event for batch in batches for event in batch["events"]]
        self.assertEqual(told, [ENGINE, *(said(each) for each in records[:events.MOST])])
        refused = [each for batch in batches for each in batch.get("refused", [])]
        self.assertEqual([each["name"] for each in refused], [each["id"] for each in records[events.MOST:]])
        self.assertIn(f"at most {events.MOST} documents", refused[0]["error"])
        self.assertNotIn("t-documents", reads)  # read together, not one by one

    def test_a_failure_of_ours_ends_the_connection_so_its_page_comes_again(self) -> None:
        service = Sockets()
        connection = service.opened("alice")

        def fail(**_asked: Any) -> None:
            raise RuntimeError("the table is away")

        service.dynamodb.batch_get_item = fail
        with contextlib.redirect_stderr(io.StringIO()) as logged:
            answered = service.socket.route({
                "requestContext": {"routeKey": "$default", "connectionId": connection},
                "body": json.dumps({"watch": {"documents": [NOWHERE], "places": []}}), "isBase64Encoded": False})
        self.assertEqual(answered, {"statusCode": 500})
        self.assertIn("the table is away", logged.getvalue())
        self.assertEqual(service.api.closed, [connection])
        self.assertIsNone(service.connections.get(connection))

    def test_a_keepalive_is_answered_with_an_empty_batch(self) -> None:
        service = Sockets()
        record = service.step("alice")
        connection = service.opened("alice")
        self.assertEqual(service.say(connection, {"keepalive": True}), [{"events": [], "cursor": None}])
        cursor = service.watch(connection, [record["id"]])["cursor"]
        self.assertEqual(service.say(connection, '{"keepalive":true}'), [{"events": [], "cursor": cursor}])

    def test_a_message_it_cannot_read_is_refused_and_changes_nothing(self) -> None:
        service = Sockets()
        record = service.step("alice")
        connection = service.opened("alice")
        cursor = service.watch(connection, [record["id"]], ["recents"])["cursor"]
        held = service.connections.get(connection)
        for message in ("not json", "[]", "7", "{}"[:1], {"watch": 1}, {"watch": {"documents": record["id"]}},
                        {"watch": {"documents": [7]}}, {"watch": {"documents": [], "exports": []}},
                        {"watch": {"documents": []}, "cursor": 7}, {"watch": {"documents": []}, "more": 1},
                        {"keepalive": True, "cursor": None}, {"cursor": None}):
            with self.subTest(message=message):
                self.assertEqual(service.say(connection, message),
                                 [{"events": [], "cursor": cursor, "refused": [{"kind": "watch", "error": wire.SOCKET_SAYS}]}])
        # A binary message, which API Gateway hands over as base64: the socket speaks text alone.
        self.assertEqual(service.say(connection, "eyJrZWVwYWxpdmUiOnRydWV9", binary=True)[0]["refused"][0]["kind"], "watch")
        self.assertEqual(service.connections.get(connection), held)
        # A watch may leave either list out, as the local one may.
        self.assertEqual(service.say(connection, {"watch": {}})[0]["events"], [ENGINE])

    def test_a_connection_it_does_not_know_is_ended(self) -> None:
        service = Sockets()
        connection = service.opened("alice")
        service.clock.now += LIFE + 1  # its row's time passed
        answered = service.socket.route({"requestContext": {"routeKey": "$default", "connectionId": connection},
                                         "body": '{"keepalive":true}', "isBase64Encoded": False})
        self.assertEqual(answered, {"statusCode": 410})
        self.assertEqual(service.api.closed, [connection])
        other = service.opened("alice")
        service.disconnect(other)
        self.assertEqual(service.dynamodb.items["t-connections"], {})  # neither has a row any more


class PublishTest(unittest.TestCase):
    def test_a_change_is_said_to_the_sockets_that_watch_it_without_their_asking(self) -> None:
        service = Sockets()
        record, other = service.step("alice"), service.step("alice", "bracket.step", b"ISO-10303-21; bracket")
        theirs = service.step("bob")
        page, lister, elsewhere = service.opened("alice"), service.opened("alice"), service.opened("alice")
        service.opened("alice")  # one that watches nothing yet
        bobs = service.opened("bob")
        cursor = service.watch(page, [record["id"]], ["recents"])["cursor"]
        service.watch(lister, [], ["recents", "starred"])
        service.watch(elsewhere, [other["id"]])
        service.watch(bobs, [theirs["id"]], ["recents"])
        service.dynamodb.stream("t-feed")  # what came before the sockets is not theirs to hear
        changed = service.step("alice", data=b"ISO-10303-21; 2", document=record["id"])
        told = service.publish()
        number = int(cursor.split(".")[1]) + 1
        head, _, named = cursor.partition(f".{number - 1}.")
        self.assertEqual(told[page], [{"events": [said(changed), home(service, "alice", "recents")],
                                       "cursor": f"{head}.{number}.{named}"}])
        # Each connection hears what it names alone; one that watches nothing yet, and another account's, nothing.
        self.assertEqual(told[lister][0]["events"], [home(service, "alice", "recents")])
        self.assertEqual(set(told), {page, lister})
        # The cursor a change comes with reads on from that change: nothing since, then the next one alone.
        again = service.opened("alice")
        self.assertEqual(service.watch(again, [record["id"]], ["recents"], told[page][0]["cursor"])["events"], [])
        service.step("alice", "third.step", b"ISO-10303-21; third")
        self.assertEqual(service.watch(again, [record["id"]], ["recents"], told[page][0]["cursor"])["events"],
                         [home(service, "alice", "recents")])

    def test_a_picture_or_a_count_kept_of_a_document_is_said_to_the_home_that_lists_it(self) -> None:
        # What the service drew of a document changes no version of it: its row of the home reads otherwise, so
        # the places that list it are said with their new revision, and a home's page reads its rows again
        # (a computer's ``refresh_home``).
        service = Sockets()
        record = service.step("alice")
        sha = record["files"][0]["version"]
        lister = service.opened("alice")
        service.watch(lister, [], ["recents"])
        service.dynamodb.stream("t-feed")
        for values, row in (({"parts": {"version": sha, "count": 3}}, (None, 3)),
                            ({"pictured": {"version": sha, "by": "picture-1", "at": 12.5}}, ("12500", 3))):
            before = service.revision("alice", "recents")
            self.assertIsNotNone(service.store.change("alice", record["id"], values, ["recents"], own=sha))
            told = service.publish()
            self.assertEqual(told[lister][0]["events"], [home(service, "alice", "recents")])
            self.assertNotEqual(service.revision("alice", "recents"), before)
            read, = payload(service.call("GET", "/api/home", token=service.token("alice"),
                                         query={"place": "recents"}))["rows"]
            self.assertEqual((read["picture"], read["parts"], read["version"]), (*row, sha))
        # Said of bytes the document no longer is: nothing is written, and nothing said.
        self.assertIsNone(service.store.change("alice", record["id"], {"parts": {"version": "0" * 64, "count": 9}},
                                               ["recents"], own="0" * 64))
        self.assertEqual(service.publish(), {})

    def test_changes_that_come_together_are_said_once_each_subject_at_its_latest(self) -> None:
        service = Sockets()
        first, second = service.step("alice"), service.step("alice", "bracket.step", b"ISO-10303-21; bracket")
        connection = service.opened("alice")
        cursor = service.watch(connection, [first["id"], second["id"]], ["recents"])["cursor"]
        service.dynamodb.stream("t-feed")
        service.step("alice", data=b"ISO-10303-21; 2", document=first["id"])
        latest_second = service.step("alice", "bracket.step", b"ISO-10303-21; bracket 2", document=second["id"])
        latest_first = service.step("alice", data=b"ISO-10303-21; 3", document=first["id"])
        records = service.dynamodb.stream("t-feed")
        service.dynamodb.streams["t-feed"] = list(reversed(records))  # however the stream's batch is ordered
        batch, = service.publish()[connection]
        # In the order they last changed, never a backlog.
        self.assertEqual(batch["events"], [said(latest_second), said(latest_first), home(service, "alice", "recents")])
        self.assertEqual(int(batch["cursor"].split(".")[1]), int(cursor.split(".")[1]) + 3)
        # A reader that was away reads the same from the feed.
        self.assertEqual(service.watch(connection, [first["id"], second["id"]], ["recents"], cursor)["events"], batch["events"])

    def test_a_connection_that_is_gone_is_forgotten_and_one_that_fails_is_tried_again(self) -> None:
        service = Sockets()
        record = service.step("alice")
        gone, failing, standing = service.opened("alice"), service.opened("alice"), service.opened("alice")
        for connection in (gone, failing, standing):
            service.watch(connection, [record["id"]])
        service.dynamodb.stream("t-feed")
        service.api.open.discard(gone)  # it went, and its $disconnect never came

        def refuse(connection: str, _data: bytes) -> None:
            if connection == failing:
                raise ClientError("LimitExceededException", "too many requests")

        service.api.before_post = refuse
        service.step("alice", data=b"ISO-10303-21; 2", document=record["id"])
        records = service.dynamodb.stream("t-feed")
        with self.assertRaises(ClientError), contextlib.redirect_stderr(io.StringIO()) as logged:
            service.publisher.publish(records)  # the stream gives the batch again
        self.assertIn("LimitExceededException", logged.getvalue())
        self.assertEqual(len(service.api.sent[standing]), 1)  # the others were said first
        self.assertIsNone(service.connections.get(gone))
        self.assertEqual({row["connection"] for row in service.connections.of("alice")}, {failing, standing})
        service.api.before_post = None
        self.assertEqual(service.publisher.publish(records), 2)
        self.assertEqual(service.api.sent[standing][0], service.api.sent[standing][1])  # heard again, nothing new
        self.assertEqual(len(service.api.sent[failing]), 1)

    def test_only_a_change_written_is_said(self) -> None:
        service = Sockets()
        record = service.step("alice")
        connection = service.opened("alice")
        service.watch(connection, [record["id"]])
        records = service.dynamodb.stream("t-feed")
        # What the table's TTL took, and a row written again, are no changes; a connection past its time hears none.
        removed = [{**each, "eventName": "REMOVE", "dynamodb": {"Keys": each["dynamodb"]["Keys"]}} for each in records]
        modified = [{**each, "eventName": "MODIFY"} for each in records]
        self.assertEqual(service.publisher.publish(removed + modified), 0)
        self.assertEqual(service.publisher.publish(records), 1)
        service.clock.now += LIFE + 1
        self.assertEqual(service.publisher.publish(records), 0)


class CursorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Sockets()
        self.record = self.service.step("alice")
        self.connection = self.service.opened("alice")
        self.names = ([self.record["id"]], ["recents"])
        self.whole = [ENGINE, said(self.record), home(self.service, "alice", "recents")]

    def read(self, cursor: Any, names: tuple | None = None) -> dict[str, Any]:
        return self.service.watch(self.service.opened("alice"), *(names or self.names), cursor)

    def test_a_cursor_reads_what_changed_since_for_the_same_names(self) -> None:
        first = self.service.watch(self.connection, *self.names)
        self.assertEqual(first["events"], self.whole)
        self.assertEqual(self.read(first["cursor"]), {"events": [], "cursor": first["cursor"]})
        self.service.step("alice", "bracket.step", b"ISO-10303-21; bracket")  # another document: the place alone moved
        second = self.read(first["cursor"])
        self.assertEqual(second["events"], [home(self.service, "alice", "recents")])
        changed = self.service.step("alice", data=b"ISO-10303-21; 2", document=self.record["id"])
        self.assertEqual(self.read(second["cursor"])["events"], [said(changed), home(self.service, "alice", "recents")])
        self.assertEqual(self.read(first["cursor"])["events"], [said(changed), home(self.service, "alice", "recents")])

    def test_any_other_cursor_reads_as_none(self) -> None:
        service = self.service
        cursor = service.watch(self.connection, *self.names)["cursor"]
        head, number, named = cursor.split(".")
        service.step("alice", "bracket.step", b"ISO-10303-21; bracket")
        whole = [ENGINE, said(self.record), home(service, "alice", "recents")]
        bobs = service.watch(service.opened("bob"), [], ["recents"])["cursor"]
        for other in (None, "", "nonsense", f"{head}.{number}", f"{head}.x.{named}", f"{head}.-1.{named}",
                      f"{head}.{int(number) + 5}.{named}",  # ahead of the feed
                      f"{'0' * 16}.{number}.{named}",  # another feed's, or another deployment's
                      f"{head}.{number}.{'0' * 16}", bobs):
            with self.subTest(cursor=other):
                self.assertEqual(self.read(other)["events"], whole)
        # Given for other names, it reads as none for these.
        self.assertEqual(self.read(cursor, ([self.record["id"]], ["recents", "starred"]))["events"][0], ENGINE)
        self.assertEqual(self.read(cursor)["events"], [home(service, "alice", "recents")])

    def test_a_cursor_of_another_deployment_reads_as_none(self) -> None:
        service = self.service
        cursor = service.watch(self.connection, *self.names)["cursor"]
        deployed = Facts(instance="fedcba9876543210", identity="cd" * 32, release=FACTS.release)
        service.socket = EventSocket(HostedApp(service.store, service.auth, deployed, auth=service.auth), service.connections, service.api)
        events_now = self.read(cursor)["events"]
        self.assertEqual(events_now[0]["data"]["instance"], deployed.instance)  # the new code's facts, said again
        self.assertEqual(events_now[1:], self.whole[1:])

    def test_a_cursor_the_feed_no_longer_keeps_whole_reads_as_none(self) -> None:
        service = self.service
        cursor = service.watch(self.connection, *self.names)["cursor"]
        changed = service.step("alice", data=b"ISO-10303-21; 2", document=self.record["id"])
        later = service.watch(self.connection, *self.names, cursor)["cursor"]
        service.step("alice", "bracket.step", b"ISO-10303-21; bracket")
        whole = [ENGINE, said(changed), home(service, "alice", "recents")]
        feed = service.dynamodb.items["t-feed"]
        key = next(key for key, row in feed.items() if row["seq"]["N"] == "2")
        taken = feed.pop(key)  # the table's TTL took a change after the cursor
        self.assertEqual(self.read(cursor)["events"], whole)
        self.assertEqual(self.read(later)["events"], [home(service, "alice", "recents")])  # every change since is kept
        feed[key] = taken
        self.assertEqual(self.read(cursor)["events"], whole[1:])
        service.clock.now += 31 * 86400  # past its time, whether or not the table took it yet
        self.assertEqual(self.read(cursor)["events"], whole)

    def test_a_cursor_too_far_behind_reads_the_state_instead_of_the_changes(self) -> None:
        service = self.service
        cursor = service.watch(self.connection, *self.names)["cursor"]
        account = next(iter(service.dynamodb.items["t-accounts"].values()))
        account["seq"] = {"N": str(int(account["seq"]["N"]) + events.BEHIND + 1)}
        self.assertEqual(self.read(cursor)["events"][0], ENGINE)

    def test_an_account_with_no_change_yet_has_a_cursor_too(self) -> None:
        service = Sockets()
        connection = service.opened("carol")
        first = service.watch(connection, [], ["recents"])
        self.assertEqual(first["events"], [ENGINE, home(service, "carol", "recents")])
        self.assertEqual(self.read_as(service, "carol", first["cursor"]), [])
        record = service.step("carol")  # its first change makes its feed: the cursor before it reads as none
        self.assertEqual(self.read_as(service, "carol", first["cursor"]), [ENGINE, home(service, "carol", "recents")])
        self.assertEqual(service.publish()[connection][0]["events"], [home(service, "carol", "recents")])
        self.assertTrue(record["id"])

    @staticmethod
    def read_as(service: Sockets, account: str, cursor: str) -> list[dict[str, Any]]:
        return service.watch(service.opened(account), [], ["recents"], cursor)["events"]

    def test_a_caller_with_no_socket_reads_the_same_events(self) -> None:
        service = self.service
        names = events.Names.of([self.record["id"], "not-an-id"], ["recents"], ["job-1"])
        first = events.since(service.app, "alice", f"https://{HOST}", names, None)
        self.assertEqual(first["events"], self.whole)
        self.assertEqual([each["kind"] for each in first["refused"]], ["document", "export"])
        self.assertEqual(first["refused"][1], {"kind": "export", "name": "job-1",
                                               "error": "'job-1' is no export job of this service's"})
        changed = service.step("alice", data=b"ISO-10303-21; 2", document=self.record["id"])
        second = events.since(service.app, "alice", f"https://{HOST}", names, first["cursor"])
        self.assertEqual(second["events"], [said(changed), home(service, "alice", "recents")])
        # The socket's cursor and this caller's are one: each reads the other's.
        self.assertEqual(self.read(second["cursor"])["events"], [])


class LimitsTest(unittest.TestCase):
    def test_a_batch_over_a_message_is_said_in_several(self) -> None:
        service = Sockets()
        files = {f"part-{index:04d}.step": b"ISO-10303-21; %d" % index for index in range(300)}
        records = [service.document("alice", {"arm.step": b"ISO-10303-21; %d" % index, **files}) for index in range(6)]
        connection = service.opened("alice")
        batches = service.say(connection, {"watch": {"documents": [each["id"] for each in records],
                                                    "places": ["recents"]}, "cursor": None})
        self.assertGreater(len(batches), 1)
        # Every event, in order, each batch whole; the cursor on the last alone.
        self.assertEqual([event for batch in batches for event in batch["events"]],
                         [ENGINE, *(said(each) for each in records), home(service, "alice", "recents")])
        self.assertEqual([batch["cursor"] for batch in batches[:-1]], [None] * (len(batches) - 1))
        self.assertRegex(batches[-1]["cursor"], r"^[0-9a-f]{16}\.6\.[0-9a-f]{16}$")
        # A change of one of them is said by the publisher the same way.
        service.dynamodb.stream("t-feed")
        changed = service.document("alice", {"arm.step": b"ISO-10303-21; again", **files}, document=records[0]["id"])
        self.assertEqual(service.publish()[connection][0]["events"][0], said(changed))

    def test_what_is_over_a_message_by_itself_is_refused_by_its_name(self) -> None:
        big = {"event": "document", "data": {"id": NOWHERE, "version": "v", "files": [
            {"name": f"part-{index:05d}.step", "size": index, "version": "ab" * 32} for index in range(2000)]}}
        small = {"event": "home", "data": {"place": "recents", "revision": "r"}}
        long_name = "x" * 200_000
        texts = messages({"events": [ENGINE, big, small], "cursor": "c.1.n",
                          "refused": [{"kind": "document", "name": long_name, "error": f"'{long_name}' is no id"}]})
        self.assertTrue(all(len(text.encode("utf-8")) <= MESSAGE_BYTES for text in texts))
        batches = [json.loads(text) for text in texts]
        self.assertEqual([event for batch in batches for event in batch["events"]], [ENGINE, small])
        self.assertEqual(batches[-1]["cursor"], "c.1.n")
        refused = [each for batch in batches for each in batch.get("refused", [])]
        self.assertEqual([(each["kind"], each.get("name")) for each in refused], [("document", NOWHERE), ("watch", None)])
        # A batch that fits is one message, written as the local socket writes it.
        self.assertEqual(messages({"events": [small], "cursor": "c"}),
                         ['{"events":[{"event":"home","data":{"place":"recents","revision":"r"}}],"cursor":"c"}'])


if __name__ == "__main__":
    unittest.main()
