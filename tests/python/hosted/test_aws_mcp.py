"""The MCP server at /mcp on AWS (apps/hosted/service/cad_fun/mcp.py, views.py, tunnel.py, tools.py): its
transport, its tools with the local server's names and shapes, the views an agent shows documents in, the CAD app's
page and its requests, and the CAD tools over the service's tasks."""

from __future__ import annotations

import base64
import gzip
import hashlib
import http.server
import json
import os
import struct
import threading
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from tests.python.hosted.aws_service import BUCKET, ORIGIN, SECRETS, Service, payload
from tests.python.hosted.aws_tasks import PNG, TaskService, stub_python
from tests.python.support.tmp_root import temporary_directory

from cad._engine.mesh_format import TESSELLATION
from cad._mcp import catalog, protocol
from cad_fun import mcp, tunnel, views  # noqa: E402 -- the service is on the path once aws_service is imported
from cad_fun.auth.settings import secrets_of, settings_of  # noqa: E402
from cad_fun.storage import blob_key  # noqa: E402
from cad_fun.work.runs import Scratch  # noqa: E402

STEP = "ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
XBF = b"xbf model bytes"
SHELL = b"<!doctype html><title>CAD</title><script>/* the shell */</script>"
APP = b"console.log('the CAD app');" * 300
JSON = {"content-type": "application/json"}


class Agent:
    """An MCP client of ``service`` as an account's token calls it."""

    def __init__(self, service: Service, account: str, scopes: list[str] | None = None,
                 token: str | None = None) -> None:
        self.service, self.account = service, account
        self.token = token or service.token(account, scopes)
        self.ids = 0

    def post(self, body: Any, headers: dict[str, str] | None = None, raw: bytes | None = None) -> dict[str, Any]:
        data = raw if raw is not None else json.dumps(body).encode()
        return self.service.call("POST", "/mcp", token=self.token, headers={**JSON, **(headers or {})}, body=data)

    def rpc(self, method: str, params: dict[str, Any] | None = None, **headers: str) -> dict[str, Any]:
        self.ids += 1
        answered = self.post({"jsonrpc": "2.0", "id": self.ids, "method": method, "params": params or {}}, headers)
        assert answered["statusCode"] == 200, answered
        return payload(answered)

    def result(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        said = self.rpc(method, params)
        assert "result" in said, said
        return said["result"]

    def tool(self, name: str, arguments: dict[str, Any] | None = None, **params: Any) -> dict[str, Any]:
        return self.result("tools/call", {"name": name, "arguments": arguments or {}, **params})

    def push(self, name: str, text: str = STEP) -> dict[str, Any]:
        result = self.tool("cad_push", {"name": name, "text": text})
        assert not result.get("isError"), result
        return result["structuredContent"]

    def opened(self, source: str) -> tuple[dict[str, Any], str]:
        result = self.tool("cad_open", {"source": source})
        assert not result.get("isError"), result
        return result, result["_meta"]["dev.texttocad/httpToken"]

    def sync(self, app: str, view: str = "v1", **more: Any) -> dict[str, Any]:
        result = self.tool("cad_sync", {"view": view, "surface": more.pop("surface", "agent"), "app": app, **more})
        assert not result.get("isError"), result
        return result["structuredContent"]

    def http(self, app: str | None, method: str, url: str, headers: dict[str, str] | None = None,
             body: bytes = b"") -> dict[str, Any]:
        sent = {**({"x-cad-app": app} if app is not None else {}), **(headers or {})}
        result = self.tool("cad_http", {"method": method, "url": url, "headers": sent,
                                        "body": base64.b64encode(body).decode()})
        return result.get("structuredContent", result)


def body_of(reply: dict[str, Any]) -> bytes:
    data = base64.b64decode(reply["body"])
    return gzip.decompress(data) if reply.get("encoding") == "gzip" else data


def page(service: Service) -> None:
    """The CAD app's page in the bucket's static site, as the deploy puts it."""
    for key, data in (("site/mcp/shell.html", SHELL), ("site/mcp/app.js", APP)):
        service.s3.put_object(Bucket=BUCKET, Key=key, Body=data)


class TransportTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        self.agent = Agent(self.service, self.service.account("alice"))

    def test_only_a_post_of_json_is_a_message(self) -> None:
        answered = self.service.call("GET", "/mcp", token=self.agent.token)
        self.assertEqual((answered["statusCode"], answered["headers"]["allow"]), (405, "POST"))
        self.assertEqual(self.agent.post({}, {"content-type": "text/plain"})["statusCode"], 415)
        self.assertEqual(self.agent.post({}, {"accept": "text/event-stream"})["statusCode"], 406)
        answered = self.agent.post({"jsonrpc": "2.0", "id": 1, "method": "ping"}, {"mcp-protocol-version": "1999-01-01"})
        self.assertEqual(answered["statusCode"], 400)
        self.assertEqual(payload(self.agent.post(None, raw=b"{not json"))["error"]["code"], -32700)
        self.assertEqual(self.agent.post(None, raw=b" " * (mcp.MESSAGE_BYTES + 1))["statusCode"], 413)

    def test_a_notification_is_taken_and_answered_nothing(self) -> None:
        answered = self.agent.post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertEqual((answered["statusCode"], answered["body"]), (202, ""))

    def test_a_batch_is_a_client_of_2025_03_26s(self) -> None:
        batch = [{"jsonrpc": "2.0", "id": 1, "method": "ping"}, {"jsonrpc": "2.0", "method": "notifications/x"},
                 {"jsonrpc": "2.0", "id": 2, "method": "nothing/here"}]
        answered = payload(self.agent.post(batch))
        self.assertEqual([each["id"] for each in answered], [1, 2])
        self.assertEqual(answered[1]["error"]["code"], -32601)
        self.assertEqual(self.agent.post(batch, {"mcp-protocol-version": "2025-06-18"})["statusCode"], 400)
        self.assertEqual(self.agent.post(batch, {"mcp-protocol-version": "2025-03-26"})["statusCode"], 200)

    def test_initialize_negotiates_as_the_local_server_does(self) -> None:
        for asked, given in (("2025-06-18", "2025-06-18"), ("2024-11-05", "2024-11-05"), ("2099-01-01", "2025-11-25")):
            with self.subTest(asked=asked):
                said = self.agent.result("initialize", {"protocolVersion": asked, "capabilities": {},
                                                        "clientInfo": {"name": "test", "version": "1"}})
                self.assertEqual(said["protocolVersion"], given)
        self.assertEqual(said["capabilities"], {"tools": {"listChanged": False}, "resources": {"listChanged": False}})
        self.assertEqual({key: said["serverInfo"][key] for key in ("name", "title")}, {"name": "cad", "title": "CAD"})
        self.assertEqual(said["serverInfo"]["icons"], [protocol.ICON])
        self.assertNotIn("cad_build", said["instructions"])

    def test_a_tool_needs_its_scope(self) -> None:
        reader = Agent(self.service, self.agent.account, ["cad:read"])
        self.assertIn("rows", reader.tool("cad_list")["structuredContent"])
        answered = reader.post({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                "params": {"name": "cad_push", "arguments": {"name": "a.step", "text": STEP}}})
        self.assertEqual(answered["statusCode"], 403)
        self.assertEqual(answered["headers"]["www-authenticate"],
                         f'Bearer realm="OAuth", resource_metadata="{ORIGIN}/.well-known/oauth-protected-resource/mcp", '
                         'error="insufficient_scope", scope="cad:read cad:build"')

    def test_an_answer_past_what_one_carries_is_the_tools_error(self) -> None:
        self.agent.push("parts/a.step")
        held = mcp.ANSWER_BYTES
        mcp.ANSWER_BYTES = 500
        try:
            result = self.agent.tool("cad_list")
        finally:
            mcp.ANSWER_BYTES = held
        self.assertTrue(result["isError"])
        self.assertIn("past the 500 bytes", result["content"][0]["text"])

    def test_an_unknown_tool_and_method(self) -> None:
        self.assertEqual(self.agent.rpc("tools/call", {"name": "cad_build", "arguments": {}})["error"]["code"], -32602)
        self.assertEqual(self.agent.rpc("tasks/get", {"taskId": "x"})["error"]["code"], -32601)


class CatalogueTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        page(self.service)
        self.agent = Agent(self.service, self.service.account("alice"))
        self.tools = {tool["name"]: tool for tool in self.agent.result("tools/list")["tools"]}

    def test_the_tools_without_the_task_mechanism(self) -> None:
        self.assertEqual(list(self.tools), ["cad_open", "cad_show", "cad_list", "cad_push", "cad_clone", "cad_delete",
                                            "cad_resume", "cad_sync", "cad_http"])

    def test_the_local_tools_shapes(self) -> None:
        self.assertEqual(self.tools["cad_open"]["inputSchema"]["required"], ["source"])
        self.assertEqual(set(self.tools["cad_show"]["inputSchema"]["properties"]), {"source", "view"})
        self.assertEqual(set(self.tools["cad_sync"]["inputSchema"]["properties"]),
                         {"view", "surface", "model", "focused", "seen", "watch", "cursor", "app"})
        self.assertEqual(self.tools["cad_sync"]["inputSchema"]["required"], ["view", "surface", "app"])
        self.assertEqual(set(self.tools["cad_http"]["inputSchema"]["properties"]), {"method", "url", "headers", "body"})
        self.assertEqual(set(self.tools["cad_resume"]["inputSchema"]["properties"]), {"page", "model", "surface"})
        for name in ("cad_resume", "cad_sync", "cad_http"):
            self.assertEqual(self.tools[name]["_meta"], {"ui": {"visibility": ["app"]}})
        self.assertEqual(set(self.tools["cad_list"]["inputSchema"]["properties"]), {"place", "search"})
        self.assertTrue(self.tools["cad_delete"]["annotations"]["destructiveHint"])
        self.assertTrue(self.tools["cad_list"]["annotations"]["readOnlyHint"])

    def test_cad_open_mounts_the_page_resource(self) -> None:
        resources = self.agent.result("resources/list")["resources"]
        build = hashlib.sha256(SHELL).hexdigest()[:16]
        self.assertEqual(resources, [{"uri": f"ui://cad/{build}/app.html", "name": "CAD", "title": "CAD",
                                      "mimeType": "text/html;profile=mcp-app", "_meta": protocol.RESOURCE_META}])
        self.assertEqual(self.tools["cad_open"]["_meta"]["ui"], {"resourceUri": resources[0]["uri"]})
        read = self.agent.result("resources/read", {"uri": "ui://cad/0123/app.html"})["contents"][0]
        self.assertEqual((read["uri"], read["text"]), ("ui://cad/0123/app.html", SHELL.decode()))
        self.assertEqual(read["_meta"]["ui"]["csp"], {"connectDomains": ["data:", "blob:"],
                                                      "resourceDomains": ["data:", "blob:"]})
        self.assertEqual(self.agent.rpc("resources/read", {"uri": "ui://other"})["error"]["code"], -32002)

    def test_a_page_not_deployed_says_so(self) -> None:
        service = Service()
        reader = Agent(service, service.account("bob"))
        uri = reader.result("resources/list")["resources"][0]["uri"]
        self.assertEqual(uri, "ui://cad/missing/app.html")
        self.assertIn("not deployed", reader.result("resources/read", {"uri": uri})["contents"][0]["text"])


class DocumentsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        self.alice = Agent(self.service, self.service.account("alice"))
        self.bob = Agent(self.service, self.service.account("bob"))

    def test_cad_push_puts_a_file_in_the_account(self) -> None:
        first = self.alice.push("parts/motor.step")
        self.assertEqual((first["location"], first["kind"], first["name"]), ("parts/motor.step", "step", "motor.step"))
        self.assertTrue(first["link"].startswith(f"{ORIGIN}/p/"))
        second = self.alice.push("/parts/motor.step", STEP + "\n")
        self.assertEqual(second["id"], first["id"])
        self.assertNotEqual(second["version"], first["version"])
        content = self.alice.tool("cad_push", {"name": "m.xbf", "content": base64.b64encode(XBF).decode()})
        self.assertEqual(content["structuredContent"]["kind"], "xbf")

    def test_cad_push_by_a_link_for_a_larger_file(self) -> None:
        data = STEP.encode() * 3
        asked = {"name": "big.step", "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
        linked = self.alice.tool("cad_push", asked)["structuredContent"]
        upload = linked["upload"]
        self.assertIn("curl -T FILE", self.alice.tool("cad_push", asked)["content"][0]["text"])
        self.assertEqual(self.service.s3.put(upload["url"], data, upload["headers"]), 200)
        made = self.alice.tool("cad_push", asked)["structuredContent"]
        self.assertEqual((made["location"], made["files"][0]["size"]), ("big.step", len(data)))

    def test_cad_push_refuses_what_it_cannot_keep(self) -> None:
        for arguments in ({"name": "notes.txt", "text": "x"}, {"name": "a.step"},
                          {"name": "a.step", "text": "x", "content": "eA=="}, {"name": "a.step", "sha256": "ab"},
                          {"name": "a.step", "content": "not base64!"}, {"name": "a.step", "text": "x", "extra": 1}):
            with self.subTest(arguments=arguments):
                self.assertTrue(self.alice.tool("cad_push", arguments)["isError"])
        held = mcp.INLINE_BYTES
        mcp.INLINE_BYTES = 10
        try:
            refused = self.alice.tool("cad_push", {"name": "a.step", "text": STEP})
        finally:
            mcp.INLINE_BYTES = held
        self.assertIn("sha256 and size", refused["content"][0]["text"])

    def test_cad_list_is_the_homes_read(self) -> None:
        made = self.alice.push("parts/motor.step")
        self.alice.push("other.step")
        listed = self.alice.tool("cad_list")
        said = listed["structuredContent"]
        self.assertEqual(json.loads(listed["content"][0]["text"]), said)
        self.assertEqual((said["place"], [row["location"] for row in said["rows"]]),
                         ("recents", ["other.step", "parts/motor.step"]))
        self.assertEqual([row["id"] for row in self.alice.tool("cad_list", {"search": "motor"})
                          ["structuredContent"]["rows"]], [made["id"]])
        self.assertEqual(self.alice.tool("cad_list", {"place": "starred"})["structuredContent"]["rows"], [])
        refused = self.alice.tool("cad_list", {"place": "project/x"})
        self.assertTrue(refused["isError"])
        self.assertEqual(refused["structuredContent"]["reason"], "not_found")
        self.assertEqual(self.bob.tool("cad_list")["structuredContent"]["rows"], [])

    def test_cad_delete_deletes_the_document_only_with_the_persons_yes(self) -> None:
        made = self.alice.push("parts/motor.step")
        self.assertTrue(self.bob.tool("cad_delete", {"source": made["link"], "yes": True})["isError"])
        # As the command asks first: without yes nothing changes, and the refusal names the document.
        for arguments in ({"source": "parts/motor.step"}, {"source": made["link"], "yes": False}):
            asked = self.alice.tool("cad_delete", arguments)
            refused = asked["structuredContent"]
            self.assertEqual((asked["isError"], refused["ok"], refused["reason"], refused["userActionRequired"]),
                             (True, False, "confirmation_required", True))
            self.assertIn(f"deleting parts/motor.step ({made['link']}) from your account, which cannot be undone,",
                          refused["error"])
            self.assertEqual(len(self.alice.tool("cad_list")["structuredContent"]["rows"]), 1)
        deleted = self.alice.tool("cad_delete", {"source": "parts/motor.step", "yes": True})["structuredContent"]
        self.assertEqual((deleted["ok"], deleted["deleted"], deleted["row"]["id"]), (True, "file", made["id"]))
        self.assertEqual(self.alice.tool("cad_list")["structuredContent"]["rows"], [])
        again = self.alice.tool("cad_delete", {"source": made["link"], "yes": True})
        self.assertEqual(again["structuredContent"]["reason"], "not_found")

    def test_cad_clone_copies_a_share(self) -> None:
        made = self.bob.push("bracket.step")
        self.assertTrue(self.alice.tool("cad_clone", {"link": made["link"]})["isError"])  # not shared
        self.service.store.change(self.bob.account, made["id"], {"shared": True}, ["recents"])
        cloned = self.alice.tool("cad_clone", {"link": made["link"]})["structuredContent"]
        self.assertEqual((cloned["location"], cloned["files"][0]["version"]), ("bracket/bracket.step",
                                                                              made["files"][0]["version"]))
        self.assertNotEqual(cloned["id"], made["id"])
        held = self.service.s3.objects[(BUCKET, blob_key(self.alice.account, made["files"][0]["version"]))]
        self.assertEqual(held["Body"], STEP.encode())
        self.assertTrue(self.alice.tool("cad_clone", {"link": made["link"]})["isError"])  # its name is taken
        self.assertFalse(self.alice.tool("cad_clone", {"link": made["link"], "folder": "copy"}).get("isError"))


class ViewsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        page(self.service)
        self.alice = Agent(self.service, self.service.account("alice"))
        self.made = self.alice.push("parts/motor.step")

    def test_cad_open_answers_the_launch_and_what_the_page_starts_on(self) -> None:
        result, app = self.alice.opened("parts/motor.step")
        launch = result["structuredContent"]["launch"]
        self.assertEqual(launch, {"protocol": protocol.PROTOCOL, "page": "viewer", "model": self.made["id"],
                                  "surface": "agent", "browser": self.made["link"], "version": "0.0.0-test"})
        self.assertEqual(result["_meta"]["dev.texttocad/document"]["id"], self.made["id"])
        self.assertNotIn("computer", result["_meta"]["dev.texttocad/server"]["features"])
        # The page may send feedback: the launch says so for the account it is (``Tunnel.server``).
        self.assertEqual(result["_meta"]["dev.texttocad/server"]["features"]["feedback"], {})
        self.assertIn(self.made["link"], result["content"][1]["text"])  # no view yet: the link too
        self.alice.sync(app)
        again, same = self.alice.opened(self.made["link"])
        self.assertEqual((same, len(again["content"])), (app, 1))
        self.assertIn("is open in a new CAD tab", again["content"][0]["text"])

    def test_a_page_tool_needs_the_views_capability(self) -> None:
        for app, why in ((None, "capability"), ("forged", "stale")):
            refused = self.alice.tool("cad_sync", {"view": "v1", "surface": "agent", **({"app": app} if app else {})})
            self.assertTrue(refused["isError"])
            self.assertEqual(self.alice.http(app, "GET", "/api/server")["refused"], why)
        _result, app = self.alice.opened("parts/motor.step")
        bob = Agent(self.service, self.service.account("bob"))
        self.assertTrue(bob.tool("cad_sync", {"view": "v1", "surface": "agent", "app": app})["isError"])

    def test_a_view_launched_before_a_redeploy_still_connects(self) -> None:
        # A chat app draws a view again from the result it kept, after a deployment: another function's process, which
        # reads the stage's secret again. The capability is the account's under that secret, so the view goes on.
        _result, app = self.alice.opened("parts/motor.step")
        self.alice.sync(app)
        redeployed = mcp.McpServer(self.service.app, self.service.views, secret=lambda: settings_of(
            secrets_of(self.service.ssm, SECRETS)).origin_secret)
        self.assertIsNot(redeployed, self.service.app.mcp)
        self.service.app.mcp = redeployed
        self.service.auth.serve_mcp = self.service.app._metered(redeployed.serve)
        self.assertEqual(self.alice.sync(app, "v2")["nextSyncMs"], 2000)
        self.assertEqual(self.alice.http(app, "GET", "/api/server")["status"], 200)
        # Where the stage's secret was changed since, the view's capability is another's: it asks its launch again.
        redeployed.secret = lambda: "the stage's next secret"
        refused = self.alice.tool("cad_sync", {"view": "v3", "surface": "agent", "app": app})
        self.assertEqual(refused["structuredContent"], {"refused": "stale"})

    def test_a_view_whose_capability_is_refused_asks_its_launch_again_and_goes_on_with_it(self) -> None:
        opened, app = self.alice.opened("parts/motor.step")
        resumed = self.alice.tool("cad_resume", {"page": "viewer", "model": self.made["id"], "surface": "agent"})
        self.assertEqual(resumed["structuredContent"], opened["structuredContent"])  # the launch cad_open made
        self.assertEqual(resumed["_meta"]["dev.texttocad/httpToken"], app)
        self.assertEqual(resumed["_meta"]["dev.texttocad/document"], opened["_meta"]["dev.texttocad/document"])
        self.assertNotIn(app, json.dumps(resumed["structuredContent"]))
        # The app's own code is answered whatever the call carries: a view refused still loads this deployment's app.
        for given in (None, "forged"):
            self.assertEqual(self.alice.http(given, "GET", "/app")["status"], 200)
        self.assertEqual(self.alice.http("forged", "POST", "/app")["refused"], "stale")
        # A document the asker reads no more is launched as it was named, with no read; another account's share too.
        bob = Agent(self.service, self.service.account("bob"))
        unshared = bob.tool("cad_resume", {"page": "viewer", "model": self.made["id"]})
        self.assertEqual(unshared["structuredContent"]["launch"]["model"], self.made["id"])
        self.assertNotIn("dev.texttocad/document", unshared["_meta"])
        self.assertNotEqual(unshared["_meta"]["dev.texttocad/httpToken"], app)
        self.assertTrue(self.alice.tool("cad_resume", {"page": "viewer", "model": "parts/motor.step"})["isError"])
        builder = Agent(self.service, self.alice.account, ["cad:build"])  # the scope to read is what it needs
        self.assertEqual(builder.post({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "cad_resume", "arguments": {"page": "home"}}})["statusCode"], 403)

    def test_cad_show_goes_to_the_view_in_sight(self) -> None:
        _result, app = self.alice.opened("parts/motor.step")
        self.assertEqual(self.alice.sync(app, "v1", model=self.made["id"])["nextSyncMs"], 2000)
        other = self.alice.push("other.step")
        shown = self.alice.tool("cad_show", {"source": "other.step"})
        self.assertEqual(shown["structuredContent"], {"delivered": 1, "view": "v1"})
        self.assertEqual(shown["content"][0]["text"], "Showing other.step in CAD.")
        requests = self.alice.sync(app, "v1")["requests"]
        self.assertEqual([(each["type"], each["launch"]["model"], each["launch"]["document"]["id"])
                          for each in requests], [("show", other["id"], other["id"])])
        self.assertEqual(self.alice.sync(app, "v1")["requests"], [])

    def test_a_view_no_one_sees_takes_a_show_only_where_none_in_sight(self) -> None:
        _result, app = self.alice.opened("parts/motor.step")
        self.alice.sync(app, "seen")
        self.alice.sync(app, "unseen", seen=False)
        self.alice.sync(app, "unseen", focused=True, seen=False)
        self.assertEqual(self.alice.tool("cad_show", {"source": "parts/motor.step"})["structuredContent"]["view"], "seen")
        shown = self.alice.tool("cad_show", {"source": "parts/motor.step", "view": "unseen"})
        self.assertEqual(shown["structuredContent"], {"delivered": 1, "view": "unseen", "seen": False})
        self.assertIn("not in sight now", shown["content"][0]["text"])
        self.service.clock.now += views.LIVE_SECONDS + 1  # the view in sight stopped syncing: gone
        self.assertEqual(self.alice.tool("cad_show", {"source": "parts/motor.step"})["structuredContent"]["view"],
                         "unseen")
        self.service.clock.now += views.HIDDEN_SECONDS
        self.assertEqual(self.alice.tool("cad_show", {"source": "parts/motor.step"})["structuredContent"],
                         {"delivered": 0})

    def test_a_named_view_not_open_is_refused_with_those_that_are(self) -> None:
        _result, app = self.alice.opened("parts/motor.step")
        self.alice.sync(app, "v1")
        refused = self.alice.tool("cad_show", {"source": "parts/motor.step", "view": "v9"})
        self.assertTrue(refused["isError"])
        self.assertIn("its open CAD view is v1", refused["content"][0]["text"])

    def test_a_show_waits_for_the_tab_cad_open_opened(self) -> None:
        self.alice.opened("parts/motor.step")
        other = self.alice.push("other.step")
        held = self.alice.tool("cad_show", {"source": "other.step"})
        self.assertEqual(held["structuredContent"], {"delivered": 0, "opening": True})
        _result, app = self.alice.opened("parts/motor.step")
        requests = self.alice.sync(app, "tab", model=self.made["id"])["requests"]
        self.assertEqual([each["launch"]["model"] for each in requests], [other["id"]])
        self.assertEqual(self.alice.sync(app, "tab2")["requests"], [])  # taken once

    def test_threads_keep_their_views(self) -> None:
        _result, app = self.alice.opened("parts/motor.step")
        self.alice.tool("cad_sync", {"view": "a", "surface": "agent", "app": app}, _meta={"threadId": "t1"})
        self.service.clock.now += views.OPENED_WITHIN  # the tab cad_open opened is not opening any more
        shown = self.alice.tool("cad_show", {"source": "parts/motor.step"}, _meta={"threadId": "t2"})
        self.assertEqual(shown["structuredContent"], {"delivered": 0})
        shown = self.alice.tool("cad_show", {"source": "parts/motor.step"}, _meta={"threadId": "t1"})
        self.assertEqual(shown["structuredContent"]["view"], "a")

    def test_a_share_is_shown_and_another_accounts_document_is_not(self) -> None:
        bob = Agent(self.service, self.service.account("bob"))
        self.assertTrue(bob.tool("cad_open", {"source": self.made["link"]})["isError"])
        self.service.store.change(self.alice.account, self.made["id"], {"shared": True}, ["recents"])
        result, _app = bob.opened(self.made["link"])
        read = result["_meta"]["dev.texttocad/document"]
        self.assertNotIn("location", read)
        self.assertIn(self.made["link"], result["content"][0]["text"])
        self.assertTrue(bob.tool("cad_open", {"source": "https://elsewhere.example/p/" + self.made["id"]})["isError"])
        self.assertTrue(bob.tool("cad_open", {"source": "parts/motor.step"})["isError"])  # not a path of bob's

    def test_cad_sync_answers_the_events_of_what_the_view_watches(self) -> None:
        _result, app = self.alice.opened("parts/motor.step")
        watch = {"documents": [self.made["id"], "nope"], "places": ["recents"]}
        first = self.alice.sync(app, watch=watch)
        self.assertEqual([each["event"] for each in first["events"]], ["engine", "document", "home"])
        self.assertEqual(first["watchError"][0]["kind"], "document")
        self.alice.push("parts/motor.step", STEP + "\n\n")
        after = self.alice.sync(app, watch=watch, cursor=first["cursor"])
        self.assertEqual([(each["event"], each["data"].get("id")) for each in after["events"]],
                         [("document", self.made["id"]), ("home", None)])
        self.assertEqual(self.alice.sync(app, watch=watch, cursor=after["cursor"])["events"], [])


class TunnelTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        page(self.service)
        self.alice = Agent(self.service, self.service.account("alice"))
        self.made = self.alice.push("parts/motor.step")
        _result, self.app = self.alice.opened("parts/motor.step")

    def test_the_page_reads_the_routes_as_the_asker(self) -> None:
        reply = self.alice.http(self.app, "GET", f"/api/documents/{self.made['id']}")
        self.assertEqual(reply["status"], 200)
        self.assertEqual(json.loads(body_of(reply))["location"], "parts/motor.step")
        self.assertEqual(json.loads(body_of(self.alice.http(self.app, "GET", "/api/server")))["release"], "0.0.0-test")
        bob = Agent(self.service, self.service.account("bob"))
        _result, bobs = bob.opened(bob.push("b.step")["link"])
        self.assertEqual(bob.http(bobs, "GET", f"/api/documents/{self.made['id']}")["status"], 404)
        # The page's own credential is not the caller's: the MCP call's is.
        reply = bob.http(bobs, "GET", f"/api/documents/{self.made['id']}", {"authorization": f"Bearer {self.alice.token}"})
        self.assertEqual(reply["status"], 404)

    def test_a_documents_file_is_its_bytes_a_range_at_a_time(self) -> None:
        version = self.made["files"][0]["version"]
        url = f"/api/documents/{self.made['id']}/file?name=motor.step"
        whole = self.alice.http(self.app, "GET", url)
        self.assertEqual((whole["status"], body_of(whole)), (200, STEP.encode()))
        self.assertEqual((whole["headers"]["x-cad-version"], whole["headers"]["etag"]), (version, f'"{version}"'))
        part = self.alice.http(self.app, "GET", url, {"range": "bytes=0-9"})
        self.assertEqual((part["status"], body_of(part), part["headers"]["content-range"]),
                         (206, STEP.encode()[:10], f"bytes 0-9/{len(STEP)}"))
        self.assertEqual(self.alice.http(self.app, "GET", url, {"range": "bytes=999-1000"})["status"], 416)
        head = self.alice.http(self.app, "HEAD", url)
        self.assertEqual((head["status"], head["headers"]["content-length"], body_of(head)), (200, str(len(STEP)), b""))

    def test_the_app_a_range_at_a_time(self) -> None:
        app = self.alice.http(self.app, "GET", "/app")
        self.assertEqual((app["status"], app["encoding"], body_of(app)), (200, "gzip", APP))
        self.assertTrue(app["headers"]["content-type"].startswith("text/javascript"))
        part = self.alice.http(self.app, "GET", "/app", {"range": "bytes=4096-8191"})
        self.assertEqual((part["status"], body_of(part)), (206, APP[4096:8192]))
        etag = part["headers"]["etag"]
        self.assertEqual(self.alice.http(self.app, "GET", "/app", {"range": "bytes=0-1"})["headers"]["etag"], etag)
        self.assertEqual(self.alice.http(self.app, "POST", "/app")["status"], 405)
        # The page reads nothing of the site beside its app: what it draws is the service's to make.
        self.assertEqual(self.alice.http(self.app, "GET", "/libcad/manifest.json")["status"], 404)

    def test_the_local_tunnels_gates(self) -> None:
        self.assertEqual(self.alice.http(self.app, "GET", "/signin")["status"], 404)
        self.assertEqual(self.alice.http(self.app, "POST", "/api/local/clipboard")["status"], 404)
        self.assertEqual(self.alice.http(self.app, "TRACE", "/api/server")["status"], 405)
        # A change needs the page's header, and the token's cad:build.
        star = json.dumps({"action": "star", "id": self.made["id"]}).encode()
        self.assertEqual(self.alice.http(self.app, "POST", "/api/home", {}, star)["status"], 403)
        self.assertEqual(self.alice.http(self.app, "POST", "/api/home", {"x-cad-viewer": "1"}, star)["status"], 200)
        reader = Agent(self.service, self.alice.account, ["cad:read"])
        self.assertEqual(reader.http(self.app, "POST", "/api/home", {"x-cad-viewer": "1"}, star)["status"], 403)

    def test_feedback_from_the_cad_apps_page_is_the_apps_and_goes_to_the_api(self) -> None:
        # What the service adds to a report: the CAD app's page's through cad_http, the viewer's by its own address;
        # the release it answers as, and no platform or agent app (it is no computer of the asker's).
        added = json.loads(body_of(self.alice.http(self.app, "GET", "/api/feedback")))
        self.assertEqual(added, {"source": "app", "version": "0.0.0-test"})
        viewers = self.service.call("GET", "/api/feedback", token=self.alice.token)
        self.assertEqual(payload(viewers), {"source": "viewer", "version": "0.0.0-test"})
        # A report is forwarded to the stage's own API (its stack's API_URL: a stand-in here), never to the one
        # CAD_API_URL names, as the computer's service forwards one, and the API's answer is the page's.
        received: list[dict] = []

        class Api(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                body = self.rfile.read(int(self.headers["Content-Length"]))
                received.append({"path": self.path, "report": json.loads(body)})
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
        report = json.dumps({"kind": "idea", "message": "Bolts.", "include_context": True}).encode()
        self.service.app.api = f"http://127.0.0.1:{api.server_address[1]}/v1"
        with mock.patch.dict(os.environ, {"CAD_API_URL": "http://127.0.0.1:9/elsewhere"}):
            sent = self.alice.http(self.app, "POST", "/api/feedback", {"x-cad-viewer": "1", **JSON}, report)
            # No account, no relay: a report needs whoever sends it signed in.
            refused = self.service.call("POST", "/api/feedback", headers={"x-cad-viewer": "1", **JSON}, body=report)
        self.assertEqual((sent["status"], json.loads(body_of(sent))), (201, {"id": "0b8f2c1e-6a4d-4c1b-9d7e-2f3a4b5c6d7e"}))
        self.assertEqual(received, [{"path": "/v1/feedback", "report": {
            "schema": 1, "kind": "idea", "message": "Bolts.", "source": "app", "version": "0.0.0-test"}}])
        self.assertEqual(refused["statusCode"], 401)

    def test_a_reply_past_one_cad_http_reply_is_not_sent(self) -> None:
        # The app packed is 121 bytes, the refusal 75.
        held = tunnel.MAX_REPLY_BYTES
        tunnel.MAX_REPLY_BYTES = 100
        try:
            reply = self.alice.http(self.app, "GET", "/app")
        finally:
            tunnel.MAX_REPLY_BYTES = held
        self.assertEqual(reply["status"], 502)


class WorkTest(unittest.TestCase):
    """The CAD tools over the service's one task mechanism (``aws_tasks.TaskService``): a call's task is taken by
    its function as an invocation runs it, the command a stand-in that answers as ``cad`` does."""

    def setUp(self) -> None:
        folder = temporary_directory(prefix="mcp-work-")
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "stub").mkdir()
        self.python, self.log = stub_python(root / "stub")
        self.scratch = Scratch(root / "scratch", extra={"STUB_LOG": str(self.log)})
        self.addCleanup(self.scratch.kill)
        self.service = TaskService()
        self.alice = Agent(self.service, self.service.account("alice"))
        self.made = self.alice.push("parts/motor.step")
        self.service.sleeping.append(self.runs)  # the functions, while a call waits

    def runs(self) -> None:
        while self.service.invoked:
            self.service.run(self.scratch, self.python)

    def test_the_work_is_offered_where_the_mechanism_is(self) -> None:
        tools = {tool["name"]: tool for tool in self.alice.result("tools/list")["tools"]}
        self.assertEqual(list(tools), ["cad_open", "cad_show", "cad_build", "cad_inspect", "cad_snapshot", "cad_export",
                                       "cad_dfm", "cad_wait", "cad_list", "cad_push", "cad_clone", "cad_delete",
                                       "cad_resume", "cad_sync", "cad_http"])
        # The verbs are the command's own catalogue's for the hosted server, whole: no copy of a schema is kept.
        hosted = catalog.listed("hosted")
        self.assertEqual([entry["name"] for entry in hosted], ["cad_inspect", "cad_snapshot", "cad_export", "cad_dfm"])
        for entry in hosted:
            self.assertEqual(tools[entry["name"]], {**entry, "execution": {"taskSupport": "optional"}})
        self.assertNotIn("dst", tools["cad_export"]["inputSchema"]["properties"])
        self.assertEqual(set(tools["cad_build"]["inputSchema"]["properties"]), {"name", "code", "model"})
        self.assertNotIn("execution", tools["cad_wait"])
        said = self.alice.result("initialize", {"protocolVersion": "2025-11-25"})
        self.assertIn("tasks", said["capabilities"])
        self.assertIn("cad_build", said["instructions"])

    def test_a_verb_is_a_task_on_the_document_answered_as_the_command_answers(self) -> None:
        result = self.alice.tool("cad_inspect", {"source": "parts/motor.step", "verbose": True})
        said = result["structuredContent"]
        self.assertEqual((said["ok"], said["verb"], said["file"], said["argv"]),
                         (True, "inspect", "motor.step", ["inspect", "motor.step", "--verbose", "--json"]))
        self.assertEqual(json.loads(result["content"][0]["text"]), said)
        self.assertNotIn("isError", result)
        # It was a task of the one mechanism: the API reads it by its id, as it reads one it started itself.
        task = self._task("inspect")
        self.assertEqual((task["state"], task["scope"]), ("done", "cad:read"))
        read = self.service.read(self.alice.token, task["id"])
        self.assertEqual(read["result"]["json"], said)
        # A share is read by its link, and by nothing else.
        bob = Agent(self.service, self.service.account("bob"))
        self.assertEqual(bob.tool("cad_inspect", {"source": self.made["link"]})["structuredContent"]["reason"],
                         "not_found")
        self.service.store.change(self.alice.account, self.made["id"], {"shared": True}, ["recents"])
        self.assertEqual(bob.tool("cad_inspect", {"source": self.made["link"]})["structuredContent"]["file"],
                         "motor.step")
        self.assertEqual(bob.tool("cad_inspect", {"source": "parts/motor.step"})["structuredContent"]["reason"],
                         "not_found")

    def test_pictures_are_images_and_files_are_downloads(self) -> None:
        snapshot = self.alice.tool("cad_snapshot", {"source": "parts/motor.step"})
        [text, image] = snapshot["content"]
        self.assertEqual(image, {"type": "image", "data": base64.b64encode(PNG).decode(), "mimeType": "image/png"})
        [file] = snapshot["structuredContent"]["downloads"]
        self.assertEqual((file["name"], file["bytes"]), ("motor.png", len(PNG)))
        self.assertEqual(self.service.s3.fetch(file["url"]), (PNG, "image/png"))
        self.assertEqual(json.loads(text["text"]), snapshot["structuredContent"])
        # An export's file is a link: no image, and nothing committed.
        export = self.alice.tool("cad_export", {"source": "parts/motor.step", "format": "stl"})
        [file] = export["structuredContent"]["downloads"]
        self.assertEqual((file["name"], len(export["content"])), ("motor.stl", 1))
        self.assertNotIn("document", export["structuredContent"])
        # A picture larger than an answer's room is named, and is among the downloads all the same.
        tight = self.service.app.mcp.work.answer(self._task("snapshot"), ORIGIN, 1024)
        self.assertEqual([each["type"] for each in tight["content"]], ["text", "text"])
        self.assertIn("motor.png", tight["content"][1]["text"])

    def _task(self, kind: str) -> dict[str, Any]:
        """The account's task of ``kind``, as the mechanism holds it (the ids a test's tasks are given count up)."""
        held = [self.service.tasks.get(self.alice.account, f"00000000-0000-4000-8000-{count:012d}")
                for count in range(1, self.service.count + 1)]
        return next(task for task in held if task is not None and task["kind"] == kind)

    def test_refusals(self) -> None:
        refused = self.alice.tool("cad_inspect", {"source": "parts/motor.step", "ref": "#refused"})
        self.assertTrue(refused["isError"])
        self.assertEqual((refused["structuredContent"]["ok"], refused["structuredContent"]["reason"],
                          refused["structuredContent"]["exit"]), (False, "invalid_argument", 2))
        count = len(self.service.dynamodb.items["t-tasks"])
        for name, arguments, reason in (
                ("cad_inspect", {"source": "parts/motor.step", "nope": 1}, "usage"),
                ("cad_inspect", {"source": "parts/motor.step", "verbose": 3}, "usage"),
                ("cad_inspect", {"source": "none.step"}, "not_found"),
                ("cad_inspect", {"source": "https://example.com/p/x"}, "invalid_argument"),
                ("cad_inspect", {}, "usage"),
                ("cad_export", {"source": "parts/motor.step"}, "usage"),
                ("cad_build", {"name": "arm.step", "code": "x = 1\n"}, "invalid_argument"),
                ("cad_build", {"name": "never/built.py"}, "invalid_argument"),
                ("cad_wait", {"task": "00000000-0000-4000-8000-999999999999"}, "not_found")):
            with self.subTest(name=name, arguments=arguments):
                result = self.alice.tool(name, arguments)
                self.assertTrue(result["isError"])
                self.assertEqual((result["structuredContent"]["ok"], result["structuredContent"]["reason"]),
                                 (False, reason), result)
        self.assertEqual(len(self.service.dynamodb.items["t-tasks"]), count)  # none of them started a task
        reader = Agent(self.service, self.alice.account, ["cad:read"])
        self.assertEqual(reader.post({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "cad_build", "arguments": {"name": "a.py", "code": "x = 1\n"}}})["statusCode"], 403)
        self.assertFalse(reader.tool("cad_inspect", {"source": "parts/motor.step"}).get("isError"))

    def test_a_build_commits_the_document_and_builds_again_without_its_text(self) -> None:
        built = self.alice.tool("cad_build", {"name": "robots/arm.py", "code": "# a module\n", "model": "arm"})
        said = built["structuredContent"]
        document = said["document"]
        self.assertEqual((said["ok"], said["model"], document["name"], document["location"], document["new"],
                          document["link"]),
                         (True, "arm", "arm.xbf", "robots/arm.xbf", True, f"{ORIGIN}/p/{document['id']}"))
        self.assertEqual(said["source"], {"script": "robots/arm.py", "name": "arm", "xbf": "robots/arm.xbf"})
        # What it committed is the account's document, to read by its location with the other tools.
        self.assertEqual(self.alice.tool("cad_inspect", {"source": "robots/arm.xbf"})["structuredContent"]["file"],
                         "arm.xbf")
        again = self.alice.tool("cad_build", {"name": "robots/arm.py"})["structuredContent"]
        self.assertEqual((again["document"]["id"], again["document"]["new"], again["document"]["version"]),
                         (document["id"], False, document["version"]))
        other = Agent(self.service, self.service.account("bob"))
        self.assertTrue(other.tool("cad_build", {"name": "robots/arm.py"})["isError"])

    def test_an_account_at_its_limit_is_told_what_to_wait_for(self) -> None:
        self.service.sleeping.clear()
        self.service.app.mcp.work.wait_seconds = 0.0
        started = [self.alice.tool("cad_build", {"name": f"parts/arm{count}.py", "code": "# a module\n"})
                   for count in range(2)]
        refused = self.alice.tool("cad_build", {"name": "parts/arm9.py", "code": "# a module\n"})
        self.assertTrue(refused["isError"])
        said = refused["structuredContent"]
        self.assertEqual(said["reason"], "busy")
        self.assertIn("runs 2 builds at once", said["error"])
        self.assertTrue(said["error"].endswith("wait for one to end with cad_wait: " + ", ".join(
            sorted(each["structuredContent"]["task"] for each in started))), said["error"])

    def test_a_task_still_running_is_waited_for_with_cad_wait(self) -> None:
        self.service.sleeping.clear()  # no function takes it while the call waits
        began = self.service.clock.now
        running = self.alice.tool("cad_build", {"name": "parts/arm.py", "code": "# a module\n", "model": "arm"})
        ident = running["structuredContent"]["task"]
        self.assertEqual(running["structuredContent"], {"task": ident, "state": "queued"})
        self.assertIn(f'cad_wait with {{"task": "{ident}"}}', running["content"][0]["text"])
        self.assertGreaterEqual(self.service.clock.now - began, 20.0)
        self.assertLess(self.service.clock.now - began, 21.0)
        self.assertTrue(self.service.took(self.alice.account, ident))
        self.assertEqual(self.alice.tool("cad_wait", {"task": ident})["structuredContent"],
                         {"task": ident, "state": "running"})
        bob = Agent(self.service, self.service.account("bob"))
        self.assertEqual(bob.tool("cad_wait", {"task": ident})["structuredContent"]["reason"], "not_found")
        self.service.sleeping.append(lambda: self.service.built(self.alice.account, ident, "parts/arm.xbf"))
        waited = self.alice.tool("cad_wait", {"task": ident})["structuredContent"]
        self.assertEqual((waited["ok"], waited["document"]["location"]), (True, "parts/arm.xbf"))
        # Once ended it answers the same, however often it is asked.
        self.service.sleeping.clear()
        self.assertEqual(self.alice.tool("cad_wait", {"task": ident})["structuredContent"], waited)

    def test_mcp_tasks(self) -> None:
        self.service.sleeping.clear()
        created = self.alice.tool("cad_build", {"name": "arm.py", "code": "# a module\n"}, task={"ttl": 60000})
        ident = created["task"]["taskId"]
        self.assertEqual((created["task"]["status"], created["task"]["statusMessage"]), ("working", "queued"))
        self.assertEqual(self.alice.result("tasks/get", {"taskId": ident})["status"], "working")
        self.assertEqual(self.alice.rpc("tasks/result", {"taskId": ident})["error"]["code"], -32000)
        self.service.sleeping.append(self.runs)
        result = self.alice.result("tasks/result", {"taskId": ident})
        self.assertEqual((result["structuredContent"]["document"]["location"], result["_meta"]),
                         ("arm.xbf", {"io.modelcontextprotocol/related-task": {"taskId": ident}}))
        self.assertEqual(self.alice.result("tasks/get", {"taskId": ident})["status"], "completed")
        self.assertEqual(self.alice.result("tasks/cancel", {"taskId": ident})["status"], "completed")
        # One canceled while it waits is MCP's "cancelled", the API's "canceled", and its result an error.
        self.service.sleeping.clear()
        other = self.alice.tool("cad_inspect", {"source": "parts/motor.step"}, task={})["task"]["taskId"]
        self.assertEqual(self.alice.result("tasks/cancel", {"taskId": other})["status"], "cancelled")
        self.assertEqual(self.service.read(self.alice.token, other)["state"], "canceled")
        canceled = self.alice.result("tasks/result", {"taskId": other})
        self.assertEqual((canceled["isError"], canceled["structuredContent"]["reason"]), (True, "canceled"))
        self.assertEqual(self.alice.rpc("tasks/get", {"taskId": "task-9"})["error"]["code"], -32602)
        self.assertEqual(self.alice.rpc("tools/call", {"name": "cad_list", "arguments": {}, "task": {}})["error"]["code"],
                         -32601)
        reader = Agent(self.service, self.alice.account, ["cad:read"])
        self.assertEqual(reader.result("tasks/get", {"taskId": ident})["status"], "completed")

    def test_the_cad_apps_page_draws_a_document_and_writes_it_as_another_file_through_cad_http(self) -> None:
        # What a push committed is made by the read function (cad_fun/pieces.py); the page, which reaches no link,
        # is answered the pieces and the written file themselves.
        page(self.service)
        _result, app = self.alice.opened("parts/motor.step")
        version = self.made["files"][0]["version"]
        asked = f"/api/derived?kind=mesh&id=part-a%40{TESSELLATION}&doc={self.made['id']}&version={version}"
        waiting = self.alice.http(app, "GET", asked)
        self.assertEqual((waiting["status"], body_of(waiting)), (200, struct.pack("<I", 0xFFFFFFFE)))
        while self.service.making:
            self.service.run(self.scratch, self.python, making=True)
        drawn = self.alice.http(app, "GET", asked)
        mesh = b"mesh of part-a" + STEP.encode()[:8]
        self.assertEqual((drawn["status"], body_of(drawn)), (200, struct.pack("<I", len(mesh)) + mesh))
        self.service.sleeping[:] = [lambda: [self.service.run(self.scratch, self.python, making=True)
                                             for _ in list(self.service.making)]]
        written = self.alice.http(app, "GET", f"/api/documents/{self.made['id']}/export?format=stl&version={version}",
                                  {"x-cad-viewer": "1"})
        self.assertEqual((written["status"], body_of(written), written["headers"]["x-cad-version"]),
                         (200, b"written as stl: " + STEP.encode(), version))


if __name__ == "__main__":
    unittest.main()
