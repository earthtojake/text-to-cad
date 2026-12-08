"""The hosted service's sweeper (apps/hosted/aws/service/cad_fun/sweeper.py) over the stand-ins: an account's deletion
in the background (every credential refused at once, every row and byte of it gone after, a deletion that stops taken
up again, signing in again during and after it), the sweep of the bytes no document names after the grace and never
a committed one, a commit racing a sweep, and the sweeper's role, which allows what it does and no more."""

from __future__ import annotations

import hashlib
import json
import re
import unittest
from typing import Any
from unittest import mock

from tests.python.hosted.aws_fakes import FakeLambda, FakeSockets
from tests.python.hosted.aws_service import (AUTH, BUCKET, CONNECTIONS, ORIGIN, TABLES, VIEWS, Service, cookies,
                                             payload)
from tests.python.hosted.aws_tasks import TASKS, TaskService
from tests.python.support.paths import REPO_ROOT

from cad_fun import sweeper as sweeper_module
from cad_fun.auth.accounts import Identity
from cad_fun.auth.provider import Site
from cad_fun.storage import SWEEP_GRACE, Conflict, Missing, Store, blob_key, blobs_prefix, item, plain
from cad_fun.sweeper import DELETE_BY, LEASE_SECONDS, Names, Sweeper

STEP = b"ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
JSON_SAME = {"content-type": "application/json", "origin": ORIGIN}
VIEWER = {"content-type": "application/json", "x-cad-viewer": "1"}
TEMPLATE = REPO_ROOT / "apps" / "hosted" / "aws" / "template.yaml"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def rows_of(service: Service, account: str) -> list[tuple[str, dict]]:
    """Every row of every table that names ``account`` (its id anywhere in it)."""
    return [(table, each) for table, items in service.dynamodb.items.items() for each in items.values()
            if account in json.dumps(each)]


def keys_of(service: Service, account: str) -> list[str]:
    return [key for _bucket, key in service.s3.objects if f"/{account}/" in key]


def account_item(service: Service, account: str) -> dict[str, Any] | None:
    return plain(service.dynamodb.items[TABLES.accounts].get((repr({"S": account}),)))


class Alice:
    """An account with everything an account holds: documents (one named, one shared), bytes never committed, a
    personal token, a browser's session, a grant of a computer (its access and refresh tokens), a view of the MCP
    server's, an open event socket and its settings."""

    def __init__(self, service: Service, name: str = "alice") -> None:
        self.service = service
        self.id = account = service.account(name)
        self.email = f"{name}@example.com"
        self.named = service.document(account, {"arm.step": STEP}, location="parts/arm.step")
        self.shared = service.document(account, {"leg.step": STEP + b"leg"})
        service.store.change(account, self.shared["id"], {"shared": True}, ["recents"])
        self.uploaded = service.store.put_blob(account, b"never committed")
        self.token = service.token(account)
        self.session = service.session(account)
        site = Site(ORIGIN, ORIGIN)
        self.pair = service.auth.provider.issue(site, "cad-cli", account, ["cad:read", "cad:build"],
                                                site.api_resource, {"via": "device"})
        service.views.sync(account, "view-1", surface="claude", thread_id=None, model=None, focused=True, hidden=False)
        now = service.clock()
        service.dynamodb.put_item(TableName=CONNECTIONS, Item=item({
            "connection": f"socket-{name}=", "account": account, "via": "token", "origin": ORIGIN, "connected": now,
            "expires": int(now) + 7200}))
        service.sockets.open.add(f"socket-{name}=")
        answered = service.call("PUT", "/api/settings", token=self.token, headers=VIEWER,
                                body=b'{"theme": {"mode": "dark"}}')
        assert answered["statusCode"] in (200, 204), answered

    def refused(self) -> dict[str, int | str]:
        """How each of its credentials is answered now."""
        service = self.service
        refreshed = service.call("POST", "/oauth/token", headers={"content-type": "application/x-www-form-urlencoded"},
                                 body=f"grant_type=refresh_token&client_id=cad-cli&refresh_token="
                                      f"{self.pair['refresh_token']}".encode())
        return {
            "token": service.call("GET", "/v1/account", token=self.token)["statusCode"],
            "session": service.call("GET", "/v1/account", cookies=[self.session])["statusCode"],
            "access": service.call("GET", "/v1/account", token=self.pair["access_token"])["statusCode"],
            "refresh": payload(refreshed).get("error", refreshed["statusCode"]),
            "mcp": service.call("POST", "/mcp", token=self.token, headers={"content-type": "application/json"},
                                body=b'{"jsonrpc":"2.0","id":1,"method":"ping"}')["statusCode"],
            "share": service.call("GET", f"/api/documents/{self.shared['id']}")["statusCode"],
        }


class DeletionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        self.alice = Alice(self.service)
        self.bob = Alice(self.service, "bob")

    def delete(self, who: Alice | None = None) -> dict:
        who = who or self.alice
        return self.service.call("DELETE", "/v1/account", cookies=[who.session], headers=JSON_SAME,
                                 body=json.dumps({"confirm": who.email.upper()}).encode())

    def test_every_credential_is_refused_at_once_and_everything_of_it_goes_after(self) -> None:
        service, alice = self.service, self.alice
        self.assertEqual(alice.refused(), {"token": 200, "session": 200, "access": 200, "refresh": 200, "mcp": 200,
                                           "share": 200})
        answered = self.delete()
        self.assertEqual(answered["statusCode"], 204)
        self.assertIn("Max-Age=0", cookies(answered)["cad_session"])
        self.assertEqual(service.functions.invoked, [("t-sweeper", {"delete": alice.id})])
        # From this moment: nothing of it is taken, though nothing is deleted yet.
        self.assertEqual(alice.refused(), {"token": 401, "session": 401, "access": 401, "refresh": "invalid_grant",
                                           "mcp": 401, "share": 401})
        self.assertTrue(keys_of(service, alice.id))
        with self.assertRaises(Conflict):
            service.document(alice.id, {"late.step": STEP})
        self.assertEqual(self.delete()["statusCode"], 401)  # once is enough: its session is refused already
        # The sweeper's call: every row and byte of it gone, but its tombstone; its socket closed; bob's all kept.
        self.assertEqual(service.sweeps(), [{alice.id: "settling"}])
        self.assertEqual(rows_of(service, alice.id), [(TABLES.accounts, service.dynamodb.items[TABLES.accounts][
            (repr({"S": alice.id}),)])])
        self.assertEqual(set(account_item(service, alice.id)), {"id", "deleting", "sweep_queue", "sweep_due"})
        self.assertEqual(keys_of(service, alice.id), [])
        self.assertEqual(service.sockets.closed, [f"socket-alice="])
        self.assertEqual(self.bob.refused(), {"token": 200, "session": 200, "access": 200, "refresh": 200, "mcp": 200,
                                              "share": 200})
        self.assertEqual(len(keys_of(service, self.bob.id)), 3)
        # What a request begun before the mark wrote after the sweeper passed (an upload's PUT, a session) goes with
        # the tombstone, once nothing begun before it can write any more.
        service.s3.put_object(Bucket=BUCKET, Key=blob_key(alice.id, sha(b"late")), Body=b"late")
        service.auth.sessions.start(alice.id)
        self.assertNotIn(alice.id, service.scheduled())  # not due yet
        service.clock.now += SWEEP_GRACE
        self.assertEqual(service.scheduled()[alice.id], "done")
        self.assertEqual((rows_of(service, alice.id), keys_of(service, alice.id)), ([], []))
        self.assertEqual(service.scheduled().get(alice.id), None)

    def test_signing_in_again_makes_a_new_account_during_and_after(self) -> None:
        service, alice = self.service, self.alice
        self.delete()
        during = service.account("alice")  # the same identity and email, before the sweeper ran
        self.assertNotEqual(during, alice.id)
        self.assertEqual(payload(service.call("GET", "/v1/account", token=service.token(during)))["email"],
                         "alice@example.com")
        self.assertEqual(payload(service.call("GET", "/api/home", query={"place": "recents"},
                                              token=service.token(during)))["rows"], [])
        service.sweeps()
        service.clock.now += SWEEP_GRACE
        service.scheduled()
        # The deletion left the identity and the address the new account holds now.
        self.assertEqual(service.account("alice"), during)
        self.assertEqual(service.auth.accounts.sign_in(Identity("email", "alice@example.com", "alice@example.com", "")),
                         during)
        after = Alice(service, "carol")
        self.delete(after)
        service.sweeps()
        self.assertNotEqual(service.account("carol"), after.id)

    def test_a_deletion_that_runs_out_of_time_goes_on_in_another_call(self) -> None:
        service, alice = self.service, self.alice
        for each in range(12):
            service.document(alice.id, {f"part-{each}.step": STEP + str(each).encode()}, location=f"p/{each}.step")
        service.dynamodb.page_items = 4
        writes = service.dynamodb.batch_write_item

        def slow(**asked):  # each batch takes a minute: a call of 5 minutes does a few
            service.clock.now += 60
            return writes(**asked)

        service.dynamodb.batch_write_item = slow
        self.delete()
        said = service.sweeps()
        self.assertGreater(len(said), 2)
        self.assertEqual([next(iter(each.values())) for each in said], ["more"] * (len(said) - 1) + ["settling"])
        self.assertEqual(rows_of(service, alice.id)[0][0], TABLES.accounts)
        self.assertEqual(len(rows_of(service, alice.id)), 1)
        self.assertEqual(keys_of(service, alice.id), [])

    def test_a_deletion_whose_call_was_lost_is_taken_up_by_the_schedule(self) -> None:
        service, alice = self.service, self.alice

        def refused(account):
            raise OSError("Lambda did not answer")

        service.auth.start_deletion = refused
        with mock.patch("sys.stderr"):
            self.assertEqual(self.delete()["statusCode"], 204)
        self.assertEqual(alice.refused()["token"], 401)
        self.assertEqual(service.scheduled()[alice.id], "settling")
        self.assertEqual(keys_of(service, alice.id), [])

    def test_the_account_page_deletes_it(self) -> None:
        service, alice = self.service, self.alice
        page = service.call("POST", "/account", cookies=[alice.session],
                            headers={"content-type": "application/x-www-form-urlencoded", "origin": ORIGIN},
                            body=b"action=delete-account&confirm=alice%40example.com")
        self.assertEqual(page["statusCode"], 200)
        self.assertIn("Your account was deleted", page["body"])
        self.assertEqual(service.functions.invoked, [("t-sweeper", {"delete": alice.id})])
        self.assertEqual(alice.refused()["session"], 401)

    def test_no_grant_is_made_for_an_account_being_deleted(self) -> None:
        service, alice = self.service, self.alice
        started = payload(service.call("POST", "/oauth/device", headers={"content-type": "application/x-www-form-"
                                       "urlencoded"}, body=b"client_id=cad-cli&scope=cad%3Aread"))
        page = service.call("GET", "/device", query={"code": started["user_code"]}, cookies=[alice.session])
        self.assertEqual(page["statusCode"], 200)
        allowed = service.call("POST", "/device", cookies=[alice.session],
                               headers={"content-type": "application/x-www-form-urlencoded", "origin": ORIGIN},
                               body=f"code={started['user_code']}&decision=allow".encode())
        self.assertIn(allowed["statusCode"], (200, 302))
        self.delete()
        polled = service.call("POST", "/oauth/token", headers={"content-type": "application/x-www-form-urlencoded"},
                              body=f"grant_type=urn%3Aietf%3Aparams%3Aoauth%3Agrant-type%3Adevice_code&client_id="
                                   f"cad-cli&device_code={started['device_code']}".encode())
        self.assertEqual(payload(polled)["error"], "access_denied")
        self.assertFalse(service.auth.accounts.live(alice.id))


class SweepTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        self.alice = self.service.account("alice")

    def blobs(self) -> set[str]:
        prefix = blobs_prefix(self.alice)
        return {key[len(prefix):] for _bucket, key in self.service.s3.objects if key.startswith(prefix)}

    def test_the_bytes_no_document_names_go_after_the_grace_and_no_others(self) -> None:
        service, alice = self.service, self.alice
        first = service.document(alice, {"arm.step": STEP + b"1"})
        current = service.document(alice, {"arm.step": STEP + b"2"}, document=first["id"])  # 1 superseded
        gone = service.document(alice, {"leg.step": STEP + b"3"})
        service.store.delete(alice, gone["id"])  # 3 deleted with it
        service.store.put_blob(alice, STEP + b"4")  # uploaded, never committed
        service.store.put_blob(alice, b"py")
        kept = service.document(alice, {"hand.step": STEP + b"5", "a.png": b"png"}, source=[("hand.py", sha(b"py"))])
        service.store.put_blob("bob", STEP + b"4")  # bob's, the same bytes: never alice's to take
        before = self.blobs()
        self.assertEqual(len(before), 7)
        self.assertEqual(account_item(service, alice)["sweep_queue"], "due")
        # Before the grace: nothing taken, the account due when the oldest of them is old enough.
        self.assertEqual(service.scheduled(), {})
        service.clock.now += SWEEP_GRACE - 60
        self.assertEqual(service.scheduled(), {})
        service.clock.now += 120
        self.assertEqual(service.scheduled(), {alice: "swept"})
        named = {entry["version"] for record in (current, kept) for entry in record["files"] + (record.get("source") or [])}
        self.assertEqual(self.blobs(), named)
        self.assertEqual(before - self.blobs(), {sha(STEP + b"1"), sha(STEP + b"3"), sha(STEP + b"4")})
        self.assertIn((BUCKET, blob_key("bob", sha(STEP + b"4"))), service.s3.objects)
        self.assertNotIn("sweep_queue", account_item(service, alice))  # nothing left to sweep: off the queue

    def test_bytes_too_young_are_left_and_the_account_is_due_when_they_are_not(self) -> None:
        service, alice = self.service, self.alice
        service.store.put_blob(alice, b"old")
        service.clock.now += SWEEP_GRACE + 1
        young = service.store.put_blob(alice, b"young")
        written = service.clock.now
        self.assertEqual(service.scheduled(), {alice: "swept"})
        self.assertEqual(self.blobs(), {young})
        self.assertAlmostEqual(account_item(service, alice)["sweep_due"], written + SWEEP_GRACE, delta=1)
        service.clock.now = written + SWEEP_GRACE + 1
        self.assertEqual(service.scheduled(), {alice: "swept"})
        self.assertEqual(self.blobs(), set())

    def test_an_upload_link_queues_the_account(self) -> None:
        service, alice = self.service, self.alice
        self.assertIsNone(account_item(service, alice).get("sweep_queue"))
        answered = service.call("POST", "/api/uploads", token=service.token(alice), headers=VIEWER,
                                body=json.dumps({"files": [{"sha256": sha(b"x"), "size": 1}]}).encode())
        self.assertEqual(answered["statusCode"], 200, answered["body"])
        self.assertEqual(account_item(service, alice)["sweep_queue"], "due")

    def test_a_commit_that_asked_after_its_bytes_before_a_sweep_took_them_is_refused_and_asks_again(self) -> None:
        """The commit read the generation and found its bytes held; the sweep took its lease and deleted them before
        the commit's transaction: the transaction is refused (the generation moved), and its next turn is told the
        bytes are missing, never left naming bytes that are not there."""
        service, alice = self.service, self.alice
        uploaded = service.store.put_blob(alice, b"x")
        service.clock.now += SWEEP_GRACE + 1
        swept = []
        service.dynamodb.before_transaction = lambda _writes: swept.append(service.scheduled())
        with self.assertRaises(Missing) as missing:
            service.store.commit(alice, [("x.step", uploaded)])
        self.assertEqual((swept, missing.exception.shas), ([{alice: "swept"}], [uploaded]))
        self.assertEqual(self.blobs(), set())
        self.assertEqual(service.dynamodb.items[TABLES.documents], {})

    def test_a_commit_written_after_the_sweep_read_the_documents_keeps_its_bytes(self) -> None:
        """The sweep read what the documents name, then a commit naming bytes it had listed was written, then the
        sweep took its lease: the feed's changes since its read, read again under the lease, name them."""
        service, alice = self.service, self.alice
        uploaded = service.store.put_blob(alice, b"x")
        service.clock.now += SWEEP_GRACE + 1
        take = service.sweeper._lease
        committed = []

        def lease(account):
            committed.append(service.store.commit(alice, [("x.step", uploaded)]))
            return take(account)

        service.sweeper._lease = lease
        self.assertEqual(service.scheduled(), {alice: "swept"})
        self.assertEqual(len(committed), 1)
        self.assertEqual(self.blobs(), {uploaded})

    def test_a_commit_waits_for_a_lease_and_goes_on_past_one_that_ran_out(self) -> None:
        service, alice = self.service, self.alice
        uploaded = service.store.put_blob(alice, b"x")
        hold = lambda seconds: service.dynamodb.update_item(  # noqa: E731
            TableName=TABLES.accounts, Key=item({"id": alice}), UpdateExpression="SET #until = :until",
            ExpressionAttributeNames={"#until": "sweep_until"},
            ExpressionAttributeValues=item({":until": service.clock.now + seconds}))
        hold(3)
        service.store.commit(alice, [("x.step", uploaded)])
        self.assertAlmostEqual(sum(service.slept), 3, delta=0.3)
        # A sweeper that stopped holding it: the commit gives up after ten seconds, and goes on once it ran out.
        hold(LEASE_SECONDS)
        service.slept.clear()
        with self.assertRaises(Conflict):
            service.store.commit(alice, [("y.step", uploaded)])
        self.assertAlmostEqual(sum(service.slept), 10, delta=0.3)
        service.clock.now += LEASE_SECONDS
        service.store.commit(alice, [("y.step", uploaded)])

    def test_a_sweep_whose_deletes_did_not_answer_keeps_its_lease_until_it_runs_out(self) -> None:
        service, alice = self.service, self.alice
        service.store.put_blob(alice, b"x")
        service.clock.now += SWEEP_GRACE + 1

        def lost(keys):
            raise TimeoutError("S3 did not answer")

        service.s3.before_delete = lost
        with mock.patch("sys.stderr"):
            self.assertEqual(service.scheduled(), {alice: "failed: TimeoutError"})
        held = account_item(service, alice)
        self.assertGreater(held["sweep_until"], service.clock.now)
        self.assertEqual(held["sweep_queue"], "due")
        service.clock.now += LEASE_SECONDS
        self.assertEqual(service.scheduled(), {alice: "swept"})
        self.assertEqual(self.blobs(), set())

    def test_no_delete_is_sent_late_in_the_lease(self) -> None:
        service, alice = self.service, self.alice
        for each in range(1001):
            service.store.put_blob(alice, b"%d" % each)
        service.clock.now += SWEEP_GRACE + 1
        service.s3.before_delete = lambda keys: setattr(service.clock, "now", service.clock.now + DELETE_BY)
        self.assertEqual(service.scheduled(), {alice: "swept"})
        self.assertEqual(len(self.blobs()), 1)  # its second batch waits for the next sweep, due at once
        self.assertLessEqual(account_item(service, alice)["sweep_due"], service.clock.now)
        self.assertEqual(service.scheduled(), {alice: "swept"})
        self.assertEqual(self.blobs(), set())

    def test_a_sweep_out_of_time_goes_on_where_it_stopped(self) -> None:
        service, alice = self.service, self.alice
        named = service.document(alice, {"a.step": STEP})
        for each in range(9):
            service.store.put_blob(alice, b"%d" % each)
        service.clock.now += SWEEP_GRACE + 1
        young = service.store.put_blob(alice, b"young")
        service.s3.before_delete = lambda keys: setattr(service.clock, "now", service.clock.now + 250)
        with mock.patch.object(sweeper_module, "LISTED", 3):
            said = service.sweeper.sweep(alice, service.clock() + 300)
            self.assertEqual(said, "more")
            held = account_item(service, alice)
            self.assertTrue(held["sweep_after"].startswith(blobs_prefix(alice)))
            self.assertEqual(held["sweep_from"], held["sweep_mark"])
            for _ in range(10):
                service.s3.before_delete = lambda keys: None
                if service.sweeper.sweep(alice, service.clock() + 300) == "swept":
                    break
        self.assertEqual(self.blobs(), {named["files"][0]["version"], young})
        held = account_item(service, alice)
        self.assertNotIn("sweep_after", held)
        self.assertEqual(held["sweep_queue"], "due")  # the young one is left for later

    def test_something_queued_while_a_sweep_ran_keeps_the_account_queued(self) -> None:
        service, alice = self.service, self.alice
        service.store.put_blob(alice, b"x")
        service.clock.now += SWEEP_GRACE + 1
        service.s3.before_delete = lambda keys: service.store.put_blob(alice, b"during")
        self.assertEqual(service.scheduled(), {alice: "swept"})
        held = account_item(service, alice)
        self.assertEqual(held["sweep_queue"], "due")
        self.assertGreater(held["sweep_due"], service.clock.now + SWEEP_GRACE - 5)


class _Recorder:
    """A client whose every call is kept (``calls``: the method and its arguments) and passed on."""

    def __init__(self, client: Any, calls: list[tuple[str, dict]]) -> None:
        self._client, self._calls = client, calls

    def __getattr__(self, name: str) -> Any:
        method = getattr(self._client, name)

        def called(**given: Any) -> Any:
            self._calls.append((name, given))
            return method(**given)

        return called


# The stack's logical names of the test's tables.
LOGICAL = {TABLES.accounts: "Accounts", TABLES.documents: "Documents", TABLES.feed: "Feed", TABLES.tokens: "Tokens",
           AUTH.identities: "Identities", AUTH.sessions: "Sessions", AUTH.oauth: "OAuth", VIEWS: "Views",
           CONNECTIONS: "Connections", TASKS: "Tasks"}
_DYNAMODB = {"get_item": "GetItem", "put_item": "PutItem", "update_item": "UpdateItem", "delete_item": "DeleteItem",
             "query": "Query", "batch_write_item": "BatchWriteItem"}


def _used(calls: list[tuple[str, dict]]) -> set[tuple[str, str]]:
    """The IAM actions and resources (the template's own words for them) of the calls made."""
    used = set()
    for name, given in calls:
        if name in _DYNAMODB:
            for table in given.get("RequestItems") or [given["TableName"]]:
                index = f"/index/{given['IndexName']}" if given.get("IndexName") else ""
                used.add((f"dynamodb:{_DYNAMODB[name]}", LOGICAL[table] + index))
        elif name == "list_objects_v2":
            assert given["Prefix"].startswith(("accounts/", "tmp/tasks/")), given
            used.add(("s3:ListBucket", "Bucket"))
        elif name == "delete_objects":
            [prefix] = {each["Key"].split("/")[0] for each in given["Delete"]["Objects"]}
            assert all(each["Key"].startswith(("accounts/", "tmp/tasks/")) for each in given["Delete"]["Objects"])
            used.add(("s3:DeleteObject", "Bucket/accounts/*" if prefix == "accounts" else "Bucket/tmp/tasks/*"))
        elif name == "put_object":  # a task still going, marked to stop
            assert given["Key"].startswith("tmp/tasks/") and given["Key"].endswith("/cancel"), given
            used.add(("s3:PutObject", "Bucket/tmp/tasks/*"))
        elif name == "delete_connection":
            used.add(("execute-api:ManageConnections", "EventsApi"))
        elif name == "invoke":
            used.add(("lambda:InvokeFunction", "Sweeper"))
        else:
            raise AssertionError(f"a call the sweeper's role says nothing of: {name}")
    return used


def _granted(role: str) -> set[tuple[str, str]]:
    """What a role of the template allows: each action on each resource, in the same words."""
    template = TEMPLATE.read_text(encoding="utf-8")
    section = re.search(rf"\n  {role}:.*?\n  (?=\S)", template, re.S).group(0)
    granted = set()
    for statement in section.split("- Effect: Allow")[1:]:
        actions = re.search(r"Action: \[?([^\]\n#]+)", statement).group(1)
        resources = set()
        for whole, logical, rest in re.findall(r"!GetAtt (\w+)\.Arn|\$\{(\w+)\.Arn\}([^\"]*)", statement):
            resources.add((whole or logical) + rest)
        if "@connections" in statement:
            resources.add("EventsApi")
        if ":function:cad-fun-${Stage}-sweeper" in statement:
            resources.add("Sweeper")
        for action in (each.strip() for each in actions.split(",")):
            granted.update((action, resource) for resource in resources)
    return granted


class RoleTest(unittest.TestCase):
    def test_the_sweepers_role_allows_what_it_does_and_no_more(self) -> None:
        service = TaskService()
        calls: list[tuple[str, dict]] = []
        functions = _Recorder(FakeLambda(), calls)
        store = Store(_Recorder(service.s3, calls), _Recorder(service.dynamodb, calls), BUCKET, TABLES,
                      clock=service.clock)
        sweeper = Sweeper(store, Names(AUTH.identities, AUTH.sessions, AUTH.oauth, VIEWS, CONNECTIONS, TASKS),
                          sockets=_Recorder(service.sockets, calls),
                          again=lambda event: functions.invoke(FunctionName="s", InvocationType="Event",
                                                               Payload=json.dumps(event).encode()))
        alice, bob = Alice(service), Alice(service, "bob")
        # A task of hers a function has taken: its rows, its mark to stop, what it left under its prefix.
        service.took(alice.id, service.started(service.token(alice.id), {"kind": "build", "name": "arm.py",
                                                                         "code": "x = 1\n"}))
        service.dynamodb.page_items = 2
        writes = service.dynamodb.batch_write_item

        def slow(**asked):  # each batch a minute: the deletion's first call runs out of time
            service.clock.now += 60
            return writes(**asked)

        service.dynamodb.batch_write_item = slow
        service.store.put_blob(bob.id, b"left")
        service.clock.now += SWEEP_GRACE + 1
        service.document(bob.id, {"late.step": STEP})  # in the feed's tail
        service.auth.accounts.begin_deletion(alice.id)
        self.assertEqual(sweeper.run({"delete": alice.id}, service.clock() + 120), {alice.id: "more"})
        for want in ("settling", "done"):
            for _ in range(20):
                if sweeper.run({}, service.clock() + 300).get(alice.id) == want:
                    break
            else:
                self.fail(f"the deletion never reached {want}")
            service.clock.now += SWEEP_GRACE + 1
        granted = {each for each in _granted("SweeperRole") if not each[0].startswith("logs:")}
        self.assertEqual(_used(calls), granted)

    def test_the_api_deletes_no_byte_and_hands_a_deletion_to_the_sweeper(self) -> None:
        granted = _granted("ApiRole") | _granted("SigninPolicy")
        self.assertFalse([each for each in granted if each[0] in ("s3:DeleteObject", "dynamodb:BatchWriteItem")])
        self.assertIn(("lambda:InvokeFunction", "Sweeper"), granted)


if __name__ == "__main__":
    unittest.main()
