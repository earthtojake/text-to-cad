"""Agent HTTP API and agent loop against a mock OpenAI server (no live calls)."""

from __future__ import annotations

import http.client
import json
import os
import shutil
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cad_server.viewer import handler as handler_module
from cad_server.viewer.http_app import create_cad_app
from cad_server.viewer.agent import JsonAgentStore, KeyVault

GUARD = {"x-cad-viewer": "1"}


class MockOpenAI:
    """Answers one tool call, then a final reply. Records what it was asked."""

    def __init__(self):
        self.calls = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802 - BaseHTTPRequestHandler API
                length = int(self.headers.get("Content-Length") or 0)
                outer.calls.append(json.loads(self.rfile.read(length) or b"{}"))
                if len(outer.calls) == 1:
                    payload = {"choices": [{"message": {"role": "assistant", "content": "",
                        "tool_calls": [{"id": "call-1", "type": "function",
                                        "function": {"name": "list_project_files", "arguments": "{}"}}]}}]}
                else:
                    payload = {"choices": [{"message": {"role": "assistant", "content": "One file: a.step."}}]}
                body = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class MockQuestionsOpenAI:
    """First call asks a follow-up question, then answers from the tool result."""

    def __init__(self):
        self.calls = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802 - BaseHTTPRequestHandler API
                length = int(self.headers.get("Content-Length") or 0)
                outer.calls.append(json.loads(self.rfile.read(length) or b"{}"))
                if len(outer.calls) == 1:
                    payload = {"choices": [{"message": {"role": "assistant", "content": "",
                        "tool_calls": [{"id": "call-q", "type": "function",
                                        "function": {"name": "ask_questions", "arguments": json.dumps(
                                            {"questions": [{"question": "Which material?",
                                                            "options": [{"label": "Steel"},
                                                                        {"label": "Aluminium"}]}]})}}]}}]}
                else:
                    payload = {"choices": [{"message": {"role": "assistant", "content": "Building it in steel."}}]}
                body = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class AgentApiTestCase(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        self._previous_agent_root = os.environ.get("CAD_AGENT_ROOT")
        os.environ.pop("CAD_AGENT_ROOT", None)
        self._previous_state = os.environ.get("CAD_STATE_DIR")
        os.environ["CAD_STATE_DIR"] = os.path.join(self.base, "state")
        self.dist = os.path.join(self.base, "dist")
        os.makedirs(self.dist)
        Path(self.dist, "index.html").write_text("<!doctype html><title>cad</title>", encoding="utf-8")
        self.app = create_cad_app(host="127.0.0.1", port=0, dist_dir=self.dist, start=self.base)
        self.app.agent = JsonAgentStore(Path(self.base) / "agent")
        self.app.agent_keys = KeyVault(Path(self.base) / "agent")
        self.server = handler_module.serve(self.app, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.mock = MockOpenAI()

    def tearDown(self):
        self.mock.close()
        self.server.shutdown()
        self.server.server_close()
        if self._previous_state is None:
            os.environ.pop("CAD_STATE_DIR", None)
        else:
            os.environ["CAD_STATE_DIR"] = self._previous_state
        if self._previous_agent_root is None:
            os.environ.pop("CAD_AGENT_ROOT", None)
        else:
            os.environ["CAD_AGENT_ROOT"] = self._previous_agent_root
        shutil.rmtree(self.base, ignore_errors=True)

    def request(self, method, target, *, headers=None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.putrequest(method, target, skip_host=True, skip_accept_encoding=True)
            for name, value in {"Host": f"127.0.0.1:{self.port}", **(headers or {})}.items():
                conn.putheader(name, value)
            payload = json.dumps(body).encode() if body is not None else None
            if payload is not None:
                conn.putheader("Content-Length", str(len(payload)))
            conn.endheaders(payload)
            response = conn.getresponse()
            raw = response.read()
            return response.status, json.loads(raw) if raw else None
        finally:
            conn.close()

    def test_mutations_require_the_guard_header(self):
        status, _ = self.request("POST", "/api/v1/agent/projects", body={"name": "Nope"})
        self.assertEqual(status, 403)

    def test_project_chat_crud_and_llm_validation_over_http(self):
        status, project = self.request("POST", "/api/v1/agent/projects", headers=GUARD,
                                       body={"name": "Proj", "files": ["/tmp/a.step"]})
        self.assertEqual(status, 201, project)
        status, chats = self.request("GET", f"/api/v1/agent/projects/{project['id']}/chats")
        self.assertEqual((status, chats["chats"]), (200, []))
        status, chat = self.request("POST", f"/api/v1/agent/projects/{project['id']}/chats",
                                    headers=GUARD, body={"title": "First"})
        self.assertEqual(status, 201, chat)
        status, _ = self.request("PUT", "/api/v1/agent/llm", headers=GUARD,
                                  body={"baseURL": "ftp://nope", "model": "m"})
        self.assertEqual(status, 400)
        status, config = self.request("PUT", "/api/v1/agent/llm", headers=GUARD, body={
            "baseURL": f"http://127.0.0.1:{self.mock.port}/v1", "model": "mock-model",
            "apiKey": "sk-MOCK-EXAMPLE"})
        self.assertEqual(status, 200, config)
        self.assertNotIn("apiKey", config)
        self.assertTrue(config["hasApiKey"])
        status, config = self.request("GET", "/api/v1/agent/llm")
        self.assertEqual(status, 200)
        self.assertNotIn("apiKey", config)
        self.assertNotIn("apiKeyCiphertext", config)
        # PUT without apiKey preserves the stored key; a fresh vault decrypts it.
        status, config = self.request("PUT", "/api/v1/agent/llm", headers=GUARD, body={
            "baseURL": f"http://127.0.0.1:{self.mock.port}/v1", "model": "mock-model-2"})
        self.assertEqual(status, 200, config)
        self.assertTrue(config["hasApiKey"])
        self.assertEqual(KeyVault(Path(self.base) / "agent").get(), "sk-MOCK-EXAMPLE")

    def test_agent_loop_against_mock_llm(self):
        _, project = self.request("POST", "/api/v1/agent/projects", headers=GUARD,
                                  body={"name": "P", "files": ["/tmp/a.step"]})
        _, chat = self.request("POST", f"/api/v1/agent/projects/{project['id']}/chats",
                               headers=GUARD, body={})
        self.request("PUT", "/api/v1/agent/llm", headers=GUARD, body={
            "baseURL": f"http://127.0.0.1:{self.mock.port}/v1", "model": "mock-model",
            "apiKey": "sk-MOCK-EXAMPLE"})
        status, result = self.request("POST", f"/api/v1/agent/chats/{chat['id']}/run",
                                      headers=GUARD, body={"content": "What files are here?"})
        self.assertEqual(status, 200, result)
        roles = [message["role"] for message in result["messages"]]
        self.assertEqual(roles, ["user", "assistant", "tool", "assistant"])
        self.assertEqual(result["messages"][0]["content"], "What files are here?")
        self.assertIn("/tmp/a.step", result["messages"][2]["content"])  # tool result persisted
        self.assertEqual(result["messages"][3]["content"], "One file: a.step.")
        self.assertEqual(len(self.mock.calls), 2)  # tool round + final round, nothing else
        self.assertIn("tools", self.mock.calls[0])
        # Restart proof: a fresh store on the same root reads the same chat.
        reopened = JsonAgentStore(Path(self.base) / "agent")
        self.assertEqual(len(reopened.get_chat(chat["id"])["messages"]), 4)
        # The key never reached disk.
        for path in Path(self.base).rglob("*.json"):
            self.assertNotIn("sk-MOCK-EXAMPLE", path.read_text(encoding="utf-8", errors="ignore"))


    def test_ask_questions_pauses_and_answer_resumes_over_http(self):
        _, project = self.request("POST", "/api/v1/agent/projects", headers=GUARD,
                                  body={"name": "P", "files": []})
        _, chat = self.request("POST", f"/api/v1/agent/projects/{project['id']}/chats",
                               headers=GUARD, body={})
        self.mock.close()
        self.mock = MockQuestionsOpenAI()
        self.request("PUT", "/api/v1/agent/llm", headers=GUARD, body={
            "baseURL": f"http://127.0.0.1:{self.mock.port}/v1", "model": "mock-model",
            "apiKey": "sk-MOCK-EXAMPLE"})
        status, paused = self.request("POST", f"/api/v1/agent/chats/{chat['id']}/run",
                                      headers=GUARD, body={"content": "Make a bracket."})
        self.assertEqual(status, 200, paused)
        self.assertEqual(paused["pending"]["toolCallId"], "call-q")
        self.assertEqual(paused["pending"]["questions"][0]["question"], "Which material?")
        self.assertEqual([m["role"] for m in paused["messages"]], ["user", "assistant"])
        self.assertEqual(len(self.mock.calls), 1)  # paused: no further LLM round
        # Answering with a non-option is a 400 and keeps the pause.
        status, _ = self.request("POST", f"/api/v1/agent/chats/{chat['id']}/answer",
                                 headers=GUARD, body={"answers": [{"questionId": "q1", "answer": "Titanium"}]})
        self.assertEqual(status, 400)
        self.assertIsNotNone(self.app.agent.get_chat(chat["id"])["pending"])
        status, resumed = self.request("POST", f"/api/v1/agent/chats/{chat['id']}/answer",
                                       headers=GUARD, body={"answers": [{"questionId": "q1", "answer": "Steel"}]})
        self.assertEqual(status, 200, resumed)
        self.assertIsNone(resumed["pending"])
        self.assertEqual([m["role"] for m in resumed["messages"]],
                         ["user", "assistant", "tool", "assistant"])
        self.assertEqual(json.loads(resumed["messages"][2]["content"]),
                         {"answers": [{"questionId": "q1", "answer": "Steel"}]})
        self.assertEqual(resumed["messages"][3]["content"], "Building it in steel.")
        # A second answer has nothing pending.
        status, _ = self.request("POST", f"/api/v1/agent/chats/{chat['id']}/answer",
                                 headers=GUARD, body={"answers": [{"questionId": "q1", "answer": "Steel"}]})
        self.assertEqual(status, 409)

    def request_raw(self, method, target, *, headers=None, body=None):
        """Like ``request`` but returns ``(status, headers, raw body)`` — for SSE."""
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.putrequest(method, target, skip_host=True, skip_accept_encoding=True)
            for name, value in {"Host": f"127.0.0.1:{self.port}", **(headers or {})}.items():
                conn.putheader(name, value)
            payload = json.dumps(body).encode() if body is not None else None
            if payload is not None:
                conn.putheader("Content-Length", str(len(payload)))
            conn.endheaders(payload)
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read().decode("utf-8")
        finally:
            conn.close()

    def test_stream_run_emits_events_in_order_and_strips_view(self):
        _, project = self.request("POST", "/api/v1/agent/projects", headers=GUARD,
                                  body={"name": "P", "files": ["/tmp/a.step"]})
        _, chat = self.request("POST", f"/api/v1/agent/projects/{project['id']}/chats",
                               headers=GUARD, body={})
        self.request("PUT", "/api/v1/agent/llm", headers=GUARD, body={
            "baseURL": f"http://127.0.0.1:{self.mock.port}/v1", "model": "mock-model",
            "apiKey": "sk-MOCK-EXAMPLE"})
        status, headers, raw = self.request_raw("POST", f"/api/v1/agent/chats/{chat['id']}/run/stream",
                                                headers=GUARD, body={"content": "What files are here?"})
        self.assertEqual(status, 200)
        self.assertIn("text/event-stream", {k.lower(): v for k, v in headers.items()}["content-type"])
        events = []
        for frame in raw.strip().split("\n\n"):
            event = data = None
            for line in frame.splitlines():
                if line.startswith("event: "):
                    event = line[7:]
                elif line.startswith("data: "):
                    data = json.loads(line[6:])
            events.append((event, data))
        self.assertEqual([name for name, _ in events],
                         ["accepted", "tool_call", "tool_result", "assistant", "done"])
        self.assertEqual(events[0][1], {"chatId": chat["id"]})
        self.assertEqual(events[1][1], {"id": "call-1", "name": "list_project_files"})
        self.assertEqual(events[2][1]["id"], "call-1")
        self.assertEqual(events[2][1]["name"], "list_project_files")
        self.assertIn("/tmp/a.step", json.dumps(events[2][1]["result"]))
        self.assertNotIn("view", json.dumps(events[2][1]["result"]))
        self.assertEqual(events[3][1]["content"], "One file: a.step.")
        self.assertEqual([m["role"] for m in events[4][1]["chat"]["messages"]],
                         ["user", "assistant", "tool", "assistant"])
        # The stream route is a mutation too: no guard header, no stream.
        status, _, _ = self.request_raw("POST", f"/api/v1/agent/chats/{chat['id']}/run/stream",
                                        body={"content": "again"})
        self.assertEqual(status, 403)

    def test_stream_run_error_after_accepted(self):
        class DenyingHandler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                body = b"{}"
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        denying = ThreadingHTTPServer(("127.0.0.1", 0), DenyingHandler)
        threading.Thread(target=denying.serve_forever, daemon=True).start()
        try:
            _, project = self.request("POST", "/api/v1/agent/projects", headers=GUARD,
                                      body={"name": "P", "files": []})
            _, chat = self.request("POST", f"/api/v1/agent/projects/{project['id']}/chats",
                                   headers=GUARD, body={})
            self.request("PUT", "/api/v1/agent/llm", headers=GUARD, body={
                "baseURL": f"http://127.0.0.1:{denying.server_address[1]}/v1", "model": "m",
                "apiKey": "sk-BAD-EXAMPLE"})
            status, _, raw = self.request_raw("POST", f"/api/v1/agent/chats/{chat['id']}/run/stream",
                                              headers=GUARD, body={"content": "hi"})
        finally:
            denying.shutdown()
            denying.server_close()
        self.assertEqual(status, 200)
        self.assertIn("event: accepted", raw)
        self.assertIn("event: error", raw)
        self.assertIn("API key was rejected", raw)
        self.assertIn("event: done", raw)
        status, payload = self.request("GET", "/api/v1/agent/root")
        self.assertEqual((status, payload), (200, {"root": str(Path(self.base).resolve())}))
        override = Path(self.base) / "browse-root"
        (override / "sub").mkdir(parents=True)
        (override / "part.STEP").write_text("x")
        (override / ".hidden").write_text("x")
        os.environ["CAD_AGENT_ROOT"] = str(override)
        status, payload = self.request("GET", "/api/v1/agent/root")
        self.assertEqual(payload, {"root": str(override.resolve())})
        status, payload = self.request("GET", "/api/v1/agent/browse")
        self.assertEqual(status, 200)
        self.assertEqual(payload["path"], "")
        self.assertIsNone(payload["parent"])
        self.assertEqual([(e["name"], e["kind"], e["isCad"]) for e in payload["entries"]],
                         [("sub", "dir", False), ("part.STEP", "file", True)])
        status, payload = self.request("GET", "/api/v1/agent/browse?path=sub")
        self.assertEqual((status, payload["parent"], payload["entries"]), (200, "", []))
        status, _ = self.request("GET", "/api/v1/agent/browse?path=..%2Foutside")
        self.assertEqual(status, 400)
        status, _ = self.request("GET", "/api/v1/agent/browse?path=missing")
        self.assertEqual(status, 404)

    def test_run_unconfigured_llm_is_a_clear_error(self):
        _, project = self.request("POST", "/api/v1/agent/projects", headers=GUARD, body={"name": "P", "files": []})
        _, chat = self.request("POST", f"/api/v1/agent/projects/{project['id']}/chats", headers=GUARD, body={})
        status, payload = self.request("POST", f"/api/v1/agent/chats/{chat['id']}/run",
                                       headers=GUARD, body={"content": "hi"})
        self.assertEqual(status, 409)
        self.assertIn("LLM not configured", payload["error"])
        self.assertIn("Settings -> Agent", payload["hint"])

    def test_run_401_maps_to_friendly_key_error(self):
        class DenyingHandler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                body = b"SECRET-UPSTREAM-BODY"
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        denying = ThreadingHTTPServer(("127.0.0.1", 0), DenyingHandler)
        threading.Thread(target=denying.serve_forever, daemon=True).start()
        try:
            _, project = self.request("POST", "/api/v1/agent/projects", headers=GUARD, body={"name": "P", "files": []})
            _, chat = self.request("POST", f"/api/v1/agent/projects/{project['id']}/chats", headers=GUARD, body={})
            self.request("PUT", "/api/v1/agent/llm", headers=GUARD, body={
                "baseURL": f"http://127.0.0.1:{denying.server_address[1]}/v1", "model": "m",
                "apiKey": "sk-BAD-EXAMPLE"})
            status, payload = self.request("POST", f"/api/v1/agent/chats/{chat['id']}/run",
                                           headers=GUARD, body={"content": "hi"})
        finally:
            denying.shutdown()
            denying.server_close()
        self.assertEqual(status, 502, payload)
        self.assertIn("API key was rejected or is missing", payload["error"])
        self.assertIn("Settings -> Agent", payload["hint"])
        self.assertNotIn("SECRET-UPSTREAM-BODY", json.dumps(payload))


if __name__ == "__main__":
    unittest.main()
