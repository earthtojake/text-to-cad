"""The MCP server at /mcp on AWS (apps/hosted/aws/service/cad_fun/mcp.py, views.py, tunnel.py, work.py): its
transport, its tools with the local server's names and shapes, the views an agent shows documents in, the CAD app's
page and its requests, and the CAD work's adapters over a stand-in for the task mechanism."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import unittest
from typing import Any

from tests.python.hosted.aws_service import BUCKET, ORIGIN, Service, payload

from cad_fun import mcp, tunnel, views  # noqa: E402 -- the service is on the path once aws_service is imported
from cad_fun.storage import blob_key  # noqa: E402
from cad_fun.work import KINDS, Task, catalogue  # noqa: E402

STEP = "ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
XBF = b"xbf model bytes"
SHELL = b"<!doctype html><title>CAD</title><script>/* the shell */</script>"
APP = b"console.log('the CAD app');" * 300
# The view core's module: 16 KiB that do not compress.
CORE = b"".join(hashlib.sha256(str(each).encode()).digest() for each in range(512))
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
    for key, data in (("site/mcp/shell.html", SHELL), ("site/mcp/app.js", APP), ("site/libcad/core.wasm", CORE)):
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
        self.assertEqual(said["serverInfo"]["icons"], [mcp.ICON])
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
                                            "cad_sync", "cad_http"])

    def test_the_local_tools_shapes(self) -> None:
        self.assertEqual(self.tools["cad_open"]["inputSchema"]["required"], ["source"])
        self.assertEqual(set(self.tools["cad_show"]["inputSchema"]["properties"]), {"source", "view"})
        self.assertEqual(set(self.tools["cad_sync"]["inputSchema"]["properties"]),
                         {"view", "surface", "model", "focused", "seen", "watch", "cursor", "app"})
        self.assertEqual(self.tools["cad_sync"]["inputSchema"]["required"], ["view", "surface", "app"])
        self.assertEqual(set(self.tools["cad_http"]["inputSchema"]["properties"]), {"method", "url", "headers", "body"})
        for name in ("cad_sync", "cad_http"):
            self.assertEqual(self.tools[name]["_meta"], {"ui": {"visibility": ["app"]}})
        self.assertEqual(set(self.tools["cad_list"]["inputSchema"]["properties"]), {"place", "search"})
        self.assertTrue(self.tools["cad_delete"]["annotations"]["destructiveHint"])
        self.assertTrue(self.tools["cad_list"]["annotations"]["readOnlyHint"])

    def test_cad_open_mounts_the_page_resource(self) -> None:
        resources = self.agent.result("resources/list")["resources"]
        build = hashlib.sha256(SHELL).hexdigest()[:16]
        self.assertEqual(resources, [{"uri": f"ui://cad/{build}/app.html", "name": "CAD", "title": "CAD",
                                      "mimeType": "text/html;profile=mcp-app", "_meta": tunnel.RESOURCE_META}])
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

    def test_cad_delete_deletes_the_document(self) -> None:
        made = self.alice.push("parts/motor.step")
        self.assertTrue(self.bob.tool("cad_delete", {"source": made["link"]})["isError"])
        deleted = self.alice.tool("cad_delete", {"source": "parts/motor.step"})["structuredContent"]
        self.assertEqual((deleted["ok"], deleted["deleted"], deleted["row"]["id"]), (True, "file", made["id"]))
        self.assertEqual(self.alice.tool("cad_list")["structuredContent"]["rows"], [])
        again = self.alice.tool("cad_delete", {"source": made["link"]})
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
        self.assertEqual(launch, {"protocol": mcp.PROTOCOL, "page": "viewer", "model": self.made["id"],
                                  "surface": "agent", "browser": self.made["link"], "version": "0.0.0-test"})
        self.assertEqual(result["_meta"]["dev.texttocad/document"]["id"], self.made["id"])
        self.assertEqual(result["_meta"]["dev.texttocad/server"]["capabilities"]["pick"], False)
        self.assertIn(self.made["link"], result["content"][1]["text"])  # no view yet: the link too
        self.alice.sync(app)
        again, same = self.alice.opened(self.made["link"])
        self.assertEqual((same, len(again["content"])), (app, 1))
        self.assertIn("is open in a new CAD tab", again["content"][0]["text"])

    def test_a_page_tool_needs_the_views_capability(self) -> None:
        for app in (None, "forged"):
            refused = self.alice.tool("cad_sync", {"view": "v1", "surface": "agent", **({"app": app} if app else {})})
            self.assertTrue(refused["isError"])
            self.assertEqual(self.alice.http(app, "GET", "/api/server")["refused"], "capability")
        _result, app = self.alice.opened("parts/motor.step")
        bob = Agent(self.service, self.service.account("bob"))
        self.assertTrue(bob.tool("cad_sync", {"view": "v1", "surface": "agent", "app": app})["isError"])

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

    def test_the_app_and_the_view_core(self) -> None:
        app = self.alice.http(self.app, "GET", "/app")
        self.assertEqual((app["status"], app["encoding"], body_of(app)), (200, "gzip", APP))
        self.assertTrue(app["headers"]["content-type"].startswith("text/javascript"))
        part = self.alice.http(self.app, "GET", "/libcad/core.wasm", {"range": "bytes=4096-8191"})
        self.assertEqual((part["status"], body_of(part)), (206, CORE[4096:8192]))
        etag = part["headers"]["etag"]
        self.assertEqual(self.alice.http(self.app, "GET", "/libcad/core.wasm", {"range": "bytes=0-1"})["headers"]["etag"],
                         etag)
        self.assertEqual(self.alice.http(self.app, "GET", "/libcad/none.wasm")["status"], 404)
        self.assertEqual(self.alice.http(self.app, "GET", "/libcad/../x")["status"], 404)
        self.assertEqual(self.alice.http(self.app, "POST", "/app")["status"], 405)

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

    def test_a_reply_past_one_cad_http_reply_is_not_sent(self) -> None:
        held = tunnel.MAX_REPLY_BYTES
        tunnel.MAX_REPLY_BYTES = 1000
        try:
            reply = self.alice.http(self.app, "GET", "/libcad/core.wasm")
        finally:
            tunnel.MAX_REPLY_BYTES = held
        self.assertEqual(reply["status"], 502)


class StandInWork:
    """The task mechanism as a test drives it: each task started is kept, ended where ``answers`` has its answer."""

    def __init__(self, answers: dict[str, dict[str, Any]] | None = None) -> None:
        self.answers = answers or {}
        self.tasks: dict[str, tuple[str, Task, dict[str, Any]]] = {}
        self.waits: list[float] = []

    def start(self, account: str, kind: str, arguments: dict[str, Any]) -> Task:
        assert kind in KINDS, kind
        ident = f"task-{len(self.tasks) + 1}"
        task = Task(ident, kind, "running", 1.0, 1.0)
        self.tasks[ident] = (account, task, arguments)
        return task

    def wait(self, account: str, task: str, seconds: float) -> Task | None:
        self.waits.append(seconds)
        held = self.tasks.get(task)
        if held is None or held[0] != account:
            return None
        answer = self.answers.get(held[1].kind)
        if answer is None:
            return held[1]
        return Task(task, held[1].kind, answer.get("state", "done"), 1.0, 2.0, answer.get("result"),
                    tuple(answer.get("images", ())), answer.get("message"))

    def cancel(self, account: str, task: str) -> Task | None:
        held = self.tasks.get(task)
        if held is None or held[0] != account:
            return None
        return Task(task, held[1].kind, "cancelled", 1.0, 3.0)


PNG = b"\x89PNG\r\n\x1a\n" + b"picture"


class WorkTest(unittest.TestCase):
    def setUp(self) -> None:
        self.work = StandInWork({"inspect": {"result": {"ok": True, "parts": 2}},
                                 "snapshot": {"result": {"ok": True, "pictures": ["a.png"]},
                                              "images": [{"name": "a.png", "data": base64.b64encode(PNG).decode()}]},
                                 "dfm": {"result": {"ok": False, "error": "no such process", "reason": "usage"}}})
        self.service = Service(work=self.work)
        self.alice = Agent(self.service, self.service.account("alice"))
        self.made = self.alice.push("parts/motor.step")

    def test_the_work_is_offered_where_the_mechanism_is(self) -> None:
        tools = {tool["name"]: tool for tool in self.alice.result("tools/list")["tools"]}
        self.assertEqual(list(tools), ["cad_open", "cad_show", "cad_build", "cad_inspect", "cad_snapshot", "cad_export",
                                       "cad_dfm", "cad_wait", "cad_list", "cad_push", "cad_clone", "cad_delete",
                                       "cad_sync", "cad_http"])
        hosted = {entry["name"]: entry for entry in catalogue() if "hosted" in entry["servers"]}
        for name, entry in hosted.items():
            listed = tools[name]
            self.assertEqual(set(listed["inputSchema"]["properties"]),
                             {each["name"] for each in entry["arguments"] if "hosted" in each["servers"]})
            self.assertEqual(listed["execution"], {"taskSupport": "optional"})
        self.assertEqual(set(tools["cad_build"]["inputSchema"]["properties"]), {"name", "code", "model"})
        said = self.alice.result("initialize", {"protocolVersion": "2025-11-25"})
        self.assertIn("tasks", said["capabilities"])
        self.assertIn("cad_build", said["instructions"])

    def test_a_verb_starts_its_task_on_the_document_and_answers_its_json(self) -> None:
        result = self.alice.tool("cad_inspect", {"source": "parts/motor.step", "verbose": True})
        self.assertEqual((result["structuredContent"], json.loads(result["content"][0]["text"])),
                         ({"ok": True, "parts": 2}, {"ok": True, "parts": 2}))
        account, task, arguments = self.work.tasks["task-1"]
        self.assertEqual((account, task.kind), (self.alice.account, "inspect"))
        self.assertEqual(arguments, {"document": {"id": self.made["id"], "version": self.made["version"],
                                                  "account": self.alice.account}, "arguments": {"verbose": True}})
        self.assertEqual(self.work.waits, [20.0])

    def test_pictures_and_refusals(self) -> None:
        snapshot = self.alice.tool("cad_snapshot", {"source": "parts/motor.step"})
        self.assertEqual(snapshot["content"][1], {"type": "image", "data": base64.b64encode(PNG).decode(),
                                                  "mimeType": "image/png"})
        refused = self.alice.tool("cad_dfm", {"source": "parts/motor.step"})
        self.assertTrue(refused["isError"])
        self.assertEqual(refused["structuredContent"]["reason"], "usage")
        for arguments in ({"source": "parts/motor.step", "nope": 1}, {"source": "parts/motor.step", "verbose": 3},
                          {"source": "none.step"}, {}):
            with self.subTest(arguments=arguments):
                result = self.alice.tool("cad_inspect", arguments)
                self.assertTrue(result["isError"])
                self.assertFalse(result["structuredContent"]["ok"])
        self.assertEqual(len(self.work.tasks), 2)

    def test_a_task_still_running_is_waited_for_with_cad_wait(self) -> None:
        running = self.alice.tool("cad_build", {"name": "parts/arm.py", "code": "print(1)", "model": "arm"})
        self.assertEqual(running["structuredContent"], {"task": "task-1", "state": "running"})
        self.assertIn('cad_wait with {"task": "task-1"}', running["content"][0]["text"])
        self.assertEqual(self.work.tasks["task-1"][2], {"name": "parts/arm.py", "code": "print(1)", "model": "arm"})
        self.work.answers["build"] = {"result": {"ok": True, "files": ["arm.xbf"]}}
        self.assertEqual(self.alice.tool("cad_wait", {"task": "task-1"})["structuredContent"],
                         {"ok": True, "files": ["arm.xbf"]})
        bob = Agent(self.service, self.service.account("bob"))
        self.assertEqual(bob.tool("cad_wait", {"task": "task-1"})["structuredContent"]["reason"], "not_found")
        self.assertTrue(self.alice.tool("cad_build", {"name": "arm.step"})["isError"])
        reader = Agent(self.service, self.alice.account, ["cad:read"])
        self.assertEqual(reader.post({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "cad_build", "arguments": {"name": "a.py"}}})["statusCode"], 403)

    def test_mcp_tasks(self) -> None:
        created = self.alice.tool("cad_build", {"name": "arm.py"}, task={"ttl": 60000})
        self.assertEqual((created["task"]["taskId"], created["task"]["status"]), ("task-1", "working"))
        self.assertEqual(self.alice.result("tasks/get", {"taskId": "task-1"})["status"], "working")
        self.assertEqual(self.alice.rpc("tasks/result", {"taskId": "task-1"})["error"]["code"], -32000)
        self.work.answers["build"] = {"result": {"ok": True}}
        result = self.alice.result("tasks/result", {"taskId": "task-1"})
        self.assertEqual((result["structuredContent"], result["_meta"]),
                         ({"ok": True}, {"io.modelcontextprotocol/related-task": {"taskId": "task-1"}}))
        self.assertEqual(self.alice.result("tasks/cancel", {"taskId": "task-1"})["status"], "cancelled")
        self.assertEqual(self.alice.rpc("tasks/get", {"taskId": "task-9"})["error"]["code"], -32602)
        self.assertEqual(self.alice.rpc("tools/call", {"name": "cad_list", "arguments": {}, "task": {}})["error"]["code"],
                         -32601)


if __name__ == "__main__":
    unittest.main()
