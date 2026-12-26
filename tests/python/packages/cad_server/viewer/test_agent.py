"""Agent store, LLM config validation and key handling (``cad_server.viewer.agent``)."""

from __future__ import annotations

import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from cad_server.viewer.agent import (ChatCompletionsClient, JsonAgentStore, KeyVault,
                                      AgentLLMError, SYSTEM_PROMPT, _to_wire, browse_agent,
                                      build_tool_registry, agent_root, validate_attachments,
                                      validate_llm_config)


class SystemPromptTest(unittest.TestCase):
    def test_prompt_carries_canonical_script_template_and_rules(self):
        self.assertIn("from cad import model", SYSTEM_PROMPT)
        self.assertIn("BuildPart", SYSTEM_PROMPT)  # as a never-do
        self.assertIn("import build123d as bd", SYSTEM_PROMPT)
        self.assertIn("@model", SYSTEM_PROMPT)
        self.assertIn('body.label = "plate"', SYSTEM_PROMPT)
        self.assertIn("return body", SYSTEM_PROMPT)
        self.assertIn('if __name__ == "__main__":', SYSTEM_PROMPT)
        self.assertIn("NEVER use", SYSTEM_PROMPT)
        self.assertIn("BuildSketch", SYSTEM_PROMPT)


class AgentStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "agent"
        self.store = JsonAgentStore(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_migrates_the_legacy_studio_state_dir(self):
        legacy = Path(self.tmp.name) / "studio"
        (legacy / "projects").mkdir(parents=True)
        (legacy / "projects" / "p1.json").write_text(
            '{"id": "p1", "name": "P", "files": ["%s/projects/p1/scripts/a.py"]}\n' % legacy)
        docs = Path(self.tmp.name) / "documents" / "d1"
        docs.mkdir(parents=True)
        (docs / "document.json").write_text(
            '{"id": "d1", "source": {"script": "%s/projects/p1/scripts/a.py"}}\n' % legacy)
        store = JsonAgentStore(self.root)
        self.assertEqual(store.get_project("p1")["files"],
                         [str(self.root / "projects" / "p1" / "scripts" / "a.py")])
        import json as json_mod
        self.assertEqual(json_mod.loads((docs / "document.json").read_text())["source"]["script"],
                         str(self.root / "projects" / "p1" / "scripts" / "a.py"))
        self.assertFalse(legacy.exists())

    def test_round_trip_survives_a_new_store_instance(self):
        project = self.store.create_project("Brackets", ["/tmp/a.step", "/tmp/b.step", "/tmp/a.step"])
        self.assertEqual(project["files"], ["/tmp/a.step", "/tmp/b.step"])  # de-duplicated
        chat = self.store.create_chat(project["id"], "What is here?")
        self.store.append_message(chat["id"], "user", "List the files.")
        # A fresh store on the same root is a server restart.
        reopened = JsonAgentStore(self.root)
        self.assertEqual(reopened.get_project(project["id"])["name"], "Brackets")
        messages = reopened.get_chat(chat["id"])["messages"]
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["content"], "List the files.")
        self.assertEqual(reopened.list_chats(project["id"])[0]["id"], chat["id"])

    def test_project_and_chat_crud(self):
        project = self.store.create_project("One", [])
        renamed = self.store.update_project(project["id"], name="Two", files=["/tmp/x.stl"])
        self.assertEqual(renamed["name"], "Two")
        self.assertEqual(renamed["files"], ["/tmp/x.stl"])
        chat = self.store.create_chat(project["id"])
        self.assertEqual(self.store.update_chat(chat["id"], title="Renamed")["title"], "Renamed")
        with self.assertRaises(ValueError):
            self.store.create_project("   ", [])
        with self.assertRaises(ValueError):
            self.store.update_project(project["id"], files=["ok", ""])
        from cad_server.viewer.agent import AgentError

        with self.assertRaises(AgentError):
            self.store.get_project("missing")
        self.store.delete_project(project["id"])
        with self.assertRaises(AgentError):
            self.store.get_chat(chat["id"])  # cascade

    def test_first_user_message_auto_names_a_default_titled_chat(self):
        project = self.store.create_project("One", [])
        chat = self.store.create_chat(project["id"])
        self.store.append_message(chat["id"], "user", "  Build a bracket please  ")
        self.assertEqual(self.store.get_chat(chat["id"])["title"], "Build a bracket please")
        self.store.append_message(chat["id"], "user", "Make it taller")
        self.assertEqual(self.store.get_chat(chat["id"])["title"], "Build a bracket please")

    def test_auto_name_truncates_to_48_characters_with_ellipsis(self):
        project = self.store.create_project("One", [])
        chat = self.store.create_chat(project["id"])
        self.store.append_message(chat["id"], "user", "a" * 60)
        self.assertEqual(self.store.get_chat(chat["id"])["title"], "a" * 48 + "…")

    def test_explicitly_titled_chat_is_never_auto_named(self):
        project = self.store.create_project("One", [])
        chat = self.store.create_chat(project["id"], "My bracket chat")
        self.store.append_message(chat["id"], "user", "Build a bracket")
        self.assertEqual(self.store.get_chat(chat["id"])["title"], "My bracket chat")

    def test_llm_config_never_persists_the_key(self):
        stored, key = validate_llm_config({"baseURL": "https://llm.example.test/v1/", "model": "example-model",
                                           "apiKey": "sk-test-EXAMPLE-123", "temperature": 0.5, "maxTokens": 256})
        self.assertEqual(key, "sk-test-EXAMPLE-123")
        self.assertNotIn("apiKey", stored)
        vault = KeyVault(self.root)
        vault.apply_config(stored, key)
        raw = (self.root / "llm.json").read_text(encoding="utf-8")
        self.assertIn("apiKeyCiphertext", raw)
        self.assertNotIn("sk-test-EXAMPLE-123", raw)
        self.assertEqual(oct((self.root / "secrets.key").stat().st_mode & 0o777), "0o600")
        self.assertTrue(vault.has())
        self.assertEqual(vault.get(), "sk-test-EXAMPLE-123")
        # GET-shaped config never leaks ciphertext or the key.
        config = self.store.get_llm_config()
        self.assertNotIn("apiKeyCiphertext", config)
        self.assertNotIn("apiKey", config)

    def test_key_survives_a_fresh_vault_and_put_without_key_preserves_it(self):
        stored, _ = validate_llm_config({"baseURL": "https://llm.example.test/v1", "model": "m",
                                         "apiKey": "sk-PERSIST-EXAMPLE"})
        KeyVault(self.root).apply_config(stored, "sk-PERSIST-EXAMPLE")
        # A fresh vault on the same root decrypts the stored key.
        self.assertEqual(KeyVault(self.root).get(), "sk-PERSIST-EXAMPLE")
        # PUT without apiKey (same non-secret fields, new model) keeps the key.
        KeyVault(self.root).apply_config({"baseURL": "https://llm.example.test/v1", "model": "m2"}, None)
        self.assertEqual(KeyVault(self.root).get(), "sk-PERSIST-EXAMPLE")
        for path in self.root.rglob("*"):
            if path.is_file() and path.name != "secrets.key":
                self.assertNotIn("sk-PERSIST-EXAMPLE", path.read_bytes().decode("utf-8", errors="ignore"))

    def test_corrupt_or_missing_master_key_is_a_clear_error(self):
        from cad_server.viewer.agent import AgentError

        KeyVault(self.root).apply_config({"baseURL": "https://llm.example.test/v1", "model": "m"}, "sk-CORRUPT")
        (self.root / "secrets.key").write_bytes(b"not-a-key")
        with self.assertRaises(AgentError) as caught:
            KeyVault(self.root).get()
        self.assertIn("corrupt", str(caught.exception))
        (self.root / "secrets.key").unlink()
        with self.assertRaises(AgentError):
            KeyVault(self.root).get()


class LlmConfigValidationTest(unittest.TestCase):
    def test_valid_minimal(self):
        stored, key = validate_llm_config({"baseURL": "http://localhost:1234/v1", "model": "m"})
        self.assertEqual(stored, {"baseURL": "http://localhost:1234/v1", "model": "m"})
        self.assertIsNone(key)

    def test_rejects_bad_configs(self):
        bad = [
            {"model": "m"},  # no baseURL
            {"baseURL": "ftp://example.test", "model": "m"},
            {"baseURL": "https://user:pass@example.test", "model": "m"},
            {"baseURL": "not-a-url", "model": "m"},
            {"baseURL": "https://example.test", "model": "  "},
            {"baseURL": "https://example.test", "model": "m", "temperature": 2.5},
            {"baseURL": "https://example.test", "model": "m", "temperature": True},
            {"baseURL": "https://example.test", "model": "m", "maxTokens": 0},
            {"baseURL": "https://example.test", "model": "m", "maxTokens": 1.5},
            {"baseURL": "https://example.test", "model": "m", "apiKey": ""},
            {"baseURL": "https://example.test", "model": "m", "vendor": "acme"},  # no vendor fields
            "not an object",
        ]
        for payload in bad:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                validate_llm_config(payload)


class WriteToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "agent"
        self.store = JsonAgentStore(self.root)
        self.project = self.store.create_project("P", [])

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_model_file_rejects_path_traversal(self):
        registry = build_tool_registry(self.store)
        for name in ("../escape.py", "sub/dir.py", "/abs.py", "noext", "x.txt", "..\\win.py", ".hidden.py"):
            with self.subTest(name=name):
                result = json.loads(registry.execute("create_model_file",
                                                     {"name": name, "code": "x = 1\n"}, self.project, None))
                self.assertIn("error", result)
        self.assertFalse((self.root / "escape.py").exists())
        ok = json.loads(registry.execute("create_model_file",
                                         {"name": "bracket.py", "code": "x = 1\n"}, self.project, None))
        self.assertEqual(ok["path"], str(self.root / "projects" / self.project["id"] / "scripts" / "bracket.py"))
        self.assertTrue(Path(ok["path"]).is_file())

    def test_run_model_parses_id_and_view_and_registers_files(self):
        class Result:
            returncode, stdout, stderr = 0, "built in 1s\n  id: 11111111-2222-3333-4444-555555555555\n  view: http://127.0.0.1:9/11111111-2222-3333-4444-555555555555?token=t\n", ""

        seen = []
        registry = build_tool_registry(self.store, runner=lambda path: seen.append(path) or Result())
        registry.execute("create_model_file", {"name": "bracket.py", "code": "x = 1\n"}, self.project, None)
        result = json.loads(registry.execute("run_model", {"file": "bracket.py"}, self.project, None))
        self.assertEqual(result["id"], "11111111-2222-3333-4444-555555555555")
        self.assertIn("http://127.0.0.1:9/", result["view"])
        self.assertEqual(len(seen), 1)
        files = self.store.get_project(self.project["id"])["files"]
        self.assertIn(result["path"], files)
        self.assertIn(result["id"], files)

    def test_run_model_failure_is_a_result_not_a_crash(self):
        class Result:
            returncode, stdout, stderr = 1, "", "NameError: boom"

        registry = build_tool_registry(self.store, runner=lambda path: Result())
        registry.execute("create_model_file", {"name": "bad.py", "code": "x = 1\n"}, self.project, None)
        result = json.loads(registry.execute("run_model", {"file": "bad.py"}, self.project, None))
        self.assertIn("failed", result["error"])
        self.assertIn("NameError", result["stderr"])
        # A script outside the project script directory is refused.
        outside = json.loads(registry.execute("run_model", {"file": "/etc/passwd"}, self.project, None))
        self.assertIn("error", outside)

    def test_export_document_uses_export_jobs(self):
        class Exports:
            epoch = "epoch-1"

            def create(self, payload):
                assert payload["format"] == "step" and payload["epoch"] == "epoch-1"
                return {"id": "job-1", "state": "queued"}

        class App:
            exports = Exports()

            def envelope(self, ident):
                return {"exports": ["step", "stl"], "revision": "rev-1"}

        registry = build_tool_registry(self.store)
        project = {**self.project, "files": ["doc-1"]}
        result = json.loads(registry.execute("export_document",
                                              {"id": "doc-1", "format": "step"}, project, App()))
        self.assertEqual(result["id"], "job-1")
        refused = json.loads(registry.execute("export_document",
                                               {"id": "doc-1", "format": "pdf"}, project, App()))
        self.assertIn("error", refused)
    def test_full_loop_creates_and_runs_a_model(self):
        from cad_server.viewer.agent import AgentLoop

        class Result:
            returncode, stdout, stderr = 0, "built\n  id: aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee\n  view: http://127.0.0.1:9/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee\n", ""

        class FakeClient:
            """create_model_file, then run_model, then a final answer."""

            def __init__(self):
                self.rounds = 0

            def chat(self, messages, tools):
                self.rounds += 1
                if self.rounds == 1:
                    return {"content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {
                        "name": "create_model_file",
                        "arguments": json.dumps({"name": "box.py", "code": "import build123d as bd\n"})}}]}
                if self.rounds == 2:
                    return {"content": "", "tool_calls": [{"id": "c2", "type": "function", "function": {
                        "name": "run_model", "arguments": json.dumps({"file": "box.py"})}}]}
                return {"content": "Built it."}

        chat = self.store.create_chat(self.project["id"])
        self.store.append_message(chat["id"], "user", "Make a box.")
        AgentLoop(self.store, FakeClient(), build_tool_registry(self.store, runner=lambda path: Result())).run(chat["id"], None)
        messages = self.store.get_chat(chat["id"])["messages"]
        self.assertEqual([m["role"] for m in messages],
                         ["user", "assistant", "tool", "assistant", "tool", "assistant"])
        self.assertIn("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", messages[4]["content"])
        # The run_model view URL (with its token) is stripped before storage.
        stored_result = json.loads(messages[4]["content"])
        self.assertNotIn("view", stored_result)
        self.assertNotIn("token", stored_result)
        self.assertEqual(stored_result["id"], "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
        self.assertIn("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", self.store.get_project(self.project["id"])["files"])
        self.assertEqual(messages[-1]["content"], "Built it.")


class QuestionsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = JsonAgentStore(Path(self.tmp.name) / "agent")
        self.project = self.store.create_project("P", [])

    def tearDown(self):
        self.tmp.cleanup()

    def _questions(self, **overrides):
        from cad_server.viewer.agent import validate_questions

        entry = {"question": "Which material?", "options": [{"label": "Steel"}, {"label": "Aluminium"}]}
        entry.update(overrides)
        return validate_questions({"questions": [entry]})

    def test_validate_questions_normalizes_ids_and_values(self):
        questions = self._questions()
        self.assertEqual(questions, [{"id": "q1", "question": "Which material?",
                                      "options": [{"label": "Steel", "value": "Steel"},
                                                  {"label": "Aluminium", "value": "Aluminium"}],
                                      "allowFreeText": False}])

    def test_validate_questions_rejects_bad_shapes(self):
        from cad_server.viewer.agent import validate_questions

        for bad in ({"questions": []},
                    {"questions": [{"question": "?", "options": [{"label": "only"}]}]},
                    {"questions": [{"question": "?", "options": [{"label": "a"}, {"label": "a"}]}]},
                    {"questions": [{"question": "?", "options": [{"label": "a"}, {"label": "b"}], "extra": 1}]},
                    {"questions": [{"question": "?", "options": [{"label": "a"}, {"label": "b"}]}] * 6}):
            with self.assertRaises(ValueError, msg=str(bad)):
                validate_questions(bad)

    def test_validate_answers_requires_every_question_and_a_real_option(self):
        from cad_server.viewer.agent import validate_answers

        questions = self._questions()
        self.assertEqual(validate_answers(questions, [{"questionId": "q1", "answer": "Steel"}]),
                         [{"questionId": "q1", "answer": "Steel"}])
        for bad in ([], [{"questionId": "q1", "answer": "Titanium"}],
                    [{"questionId": "nope", "answer": "Steel"}],
                    [{"questionId": "q1", "answer": "Steel"}, {"questionId": "q1", "answer": "Steel"}]):
            with self.assertRaises(ValueError, msg=str(bad)):
                validate_answers(questions, bad)

    def test_validate_answers_allows_free_text_when_permitted(self):
        from cad_server.viewer.agent import validate_answers

        questions = self._questions(allowFreeText=True)
        self.assertEqual(validate_answers(questions, [{"questionId": "q1", "answer": "unobtanium"}])[0]["answer"],
                         "unobtanium")

    def test_loop_pauses_on_ask_questions_and_answer_resumes_it(self):
        from cad_server.viewer.agent import AgentLoop, validate_questions

        calls = []

        class FakeClient:
            def chat(self, messages, tools):
                calls.append(messages)
                if len(calls) == 1:
                    return {"content": "", "tool_calls": [{"id": "c-q", "type": "function", "function": {
                        "name": "ask_questions",
                        "arguments": json.dumps({"questions": [
                            {"question": "Which material?",
                             "options": [{"label": "Steel"}, {"label": "Aluminium"}]}]})}}]}
                return {"content": "Steel it is."}

        chat = self.store.create_chat(self.project["id"])
        self.store.append_message(chat["id"], "user", "Make a bracket.")
        events = list(AgentLoop(self.store, FakeClient(), build_tool_registry(self.store)).stream(chat["id"], None))
        self.assertEqual([event["type"] for event in events], ["tool_call", "questions"])
        self.assertEqual(events[1]["questions"], validate_questions({"questions": [
            {"question": "Which material?", "options": [{"label": "Steel"}, {"label": "Aluminium"}]}]}))
        stored = self.store.get_chat(chat["id"])
        self.assertEqual(stored["pending"]["toolCallId"], "c-q")
        self.assertEqual([m["role"] for m in stored["messages"]], ["user", "assistant"])  # no tool result yet
        # Bad answers are refused without touching the pending state.
        with self.assertRaises(ValueError):
            self.store.answer_questions(chat["id"], [{"questionId": "q1", "answer": "Titanium"}])
        self.assertIsNotNone(self.store.get_chat(chat["id"])["pending"])
        self.store.answer_questions(chat["id"], [{"questionId": "q1", "answer": "Steel"}])
        resumed = AgentLoop(self.store, FakeClient(), build_tool_registry(self.store)).run(chat["id"], None)
        self.assertIsNone(resumed["pending"])
        self.assertEqual([m["role"] for m in resumed["messages"]],
                         ["user", "assistant", "tool", "assistant"])
        self.assertEqual(json.loads(resumed["messages"][2]["content"]),
                         {"answers": [{"questionId": "q1", "answer": "Steel"}]})
        self.assertEqual(resumed["messages"][3]["content"], "Steel it is.")
        # The resumed round saw the tool result in history.
        self.assertEqual(calls[-1][-1]["role"], "tool")

    def test_bad_ask_questions_is_a_tool_error_not_a_pause(self):
        from cad_server.viewer.agent import AgentLoop

        class FakeClient:
            def __init__(self):
                self.rounds = 0

            def chat(self, messages, tools):
                self.rounds += 1
                if self.rounds == 1:
                    return {"content": "", "tool_calls": [{"id": "c-bad", "type": "function", "function": {
                        "name": "ask_questions", "arguments": json.dumps({"questions": []})}}]}
                return {"content": "OK, I'll just build it."}

        chat = self.store.create_chat(self.project["id"])
        self.store.append_message(chat["id"], "user", "Make something.")
        done = AgentLoop(self.store, FakeClient(), build_tool_registry(self.store)).run(chat["id"], None)
        self.assertIsNone(done.get("pending"))
        self.assertIn("error", json.loads(done["messages"][2]["content"]))
        self.assertEqual(done["messages"][-1]["content"], "OK, I'll just build it.")


class ScreenshotTest(unittest.TestCase):
    DOC_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = JsonAgentStore(Path(self.tmp.name) / "agent")
        self.project = self.store.create_project("P", [self.DOC_ID])
        from io import BytesIO

        from PIL import Image

        buffer = BytesIO()
        Image.new("RGB", (4, 4), "red").save(buffer, format="PNG")
        self.PNG = buffer.getvalue()

    def tearDown(self):
        self.tmp.cleanup()

    def _fake_snapshotter(self, *, returncode=0):
        def snapshotter(ident, out, camera, width, height):
            if returncode == 0:
                Path(out).write_bytes(self.PNG)
            return SimpleNamespace(returncode=returncode, stdout="{}", stderr="boom" if returncode else "")
        return snapshotter

    def test_screenshot_model_renders_and_returns_the_picture(self):
        registry = build_tool_registry(self.store, snapshotter=self._fake_snapshotter())
        result = json.loads(registry.execute("screenshot_model", {"id": self.DOC_ID}, self.project, None))
        self.assertEqual(result["id"], self.DOC_ID)
        self.assertEqual((result["camera"], result["width"], result["height"]), ("iso", 1024, 1024))
        self.assertEqual(base64.b64decode(result["screenshot"]), self.PNG)
        self.assertTrue(Path(result["path"]).is_file())

    def test_screenshot_model_validates_camera_size_and_project(self):
        registry = build_tool_registry(self.store, snapshotter=self._fake_snapshotter())
        for bad in ({"id": self.DOC_ID, "camera": "sideways"},
                    {"id": self.DOC_ID, "camera": "45:30x"},
                    {"id": self.DOC_ID, "width": 100},
                    {"id": "bbbbbbbb-cccc-dddd-eeee-ffffffffffff"}):
            self.assertIn("error", json.loads(registry.execute("screenshot_model", bad, self.project, None)), msg=str(bad))
        ok = json.loads(registry.execute("screenshot_model", {"id": self.DOC_ID, "camera": "45:30"}, self.project, None))
        self.assertEqual(ok["camera"], "45:30")

    def test_screenshot_failure_is_a_result_not_a_crash(self):
        registry = build_tool_registry(self.store, snapshotter=self._fake_snapshotter(returncode=1))
        result = json.loads(registry.execute("screenshot_model", {"id": self.DOC_ID}, self.project, None))
        self.assertIn("cad snapshot failed", result["error"])

    def test_loop_hands_the_screenshot_to_the_next_round_as_an_image(self):
        from cad_server.viewer.agent import AgentLoop, _to_wire

        histories = []
        doc_id = self.DOC_ID

        class FakeClient:
            def chat(self, messages, tools):
                histories.append(messages)
                if len(histories) == 1:
                    return {"content": "", "tool_calls": [{"id": "c-shot", "type": "function", "function": {
                        "name": "screenshot_model", "arguments": json.dumps({"id": doc_id})}}]}
                return {"content": "Looks right."}

        chat = self.store.create_chat(self.project["id"])
        self.store.append_message(chat["id"], "user", "Build it like the photo.")
        registry = build_tool_registry(self.store, snapshotter=self._fake_snapshotter())
        AgentLoop(self.store, FakeClient(), registry).run(chat["id"], None)
        stored = self.store.get_chat(chat["id"])["messages"]
        self.assertEqual([m["role"] for m in stored], ["user", "assistant", "tool", "assistant"])
        tool_message = stored[2]
        self.assertNotIn("screenshot", json.loads(tool_message["content"]))
        self.assertEqual(tool_message["attachments"][0]["mime"], "image/jpeg")
        # The resumed round saw the picture as an image_url part on the tool message.
        wire_tool = _to_wire(tool_message)
        self.assertEqual(wire_tool["role"], "tool")
        self.assertEqual(wire_tool["content"][-1]["type"], "image_url")
        self.assertTrue(wire_tool["content"][-1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(histories[-1][-1], wire_tool)


class CliVerbsTest(unittest.TestCase):
    DOC_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = JsonAgentStore(Path(self.tmp.name) / "agent")
        self.project = self.store.create_project("P", [self.DOC_ID])
        self.argv_seen = []

    def tearDown(self):
        self.tmp.cleanup()

    def _registry(self, *, returncode=0, stdout=None):
        def cli(argv):
            self.argv_seen.append(argv)
            return SimpleNamespace(returncode=returncode,
                                    stdout=stdout if stdout is not None else json.dumps({"ok": True, "parts": 2}),
                                    stderr="boom" if returncode else "")
        return build_tool_registry(self.store, cli_runner=cli)

    def test_inspect_passes_ref_through(self):
        result = json.loads(self._registry().execute(
            "inspect_model", {"id": self.DOC_ID, "ref": "hand/finger.2"}, self.project, None))
        self.assertEqual((result["ok"], result["parts"], result["exitCode"]), (True, 2, 0))
        self.assertEqual(self.argv_seen[0], ["model", "inspect", "--json", "hand/finger.2", self.DOC_ID])

    def test_dfm_validates_process_and_parses_a_failed_report(self):
        # dfm exits 1 on FAILED findings but still prints JSON: the report wins.
        registry = self._registry(returncode=1, stdout=json.dumps({"verdict": "FAILED"}))
        result = json.loads(registry.execute("check_dfm", {"id": self.DOC_ID, "process": "sheet"}, self.project, None))
        self.assertEqual(result["verdict"], "FAILED")
        self.assertEqual(result["exitCode"], 1)
        self.assertEqual(self.argv_seen[0], ["model", "dfm", "--json", "--process", "sheet", self.DOC_ID])
        self.assertIn("error", json.loads(registry.execute(
            "check_dfm", {"id": self.DOC_ID, "process": "laser"}, self.project, None)))

    def test_interference_builds_pose_and_fit_flags(self):
        json.loads(self._registry().execute("check_interference",
                    {"id": self.DOC_ID, "poses": ["walk@0.6"], "fits": [["A", "B"]]}, self.project, None))
        self.assertEqual(self.argv_seen[0],
                         ["model", "interference", "--json", "--pose", "walk@0.6", "--fit", "A", "B", self.DOC_ID])

    def test_ranges_and_solve_setup(self):
        registry = self._registry()
        json.loads(registry.execute("joint_ranges", {"id": self.DOC_ID, "step": 2}, self.project, None))
        self.assertEqual(self.argv_seen[0], ["model", "ranges", "--json", "--step", "2", self.DOC_ID])
        json.loads(registry.execute("solve_model", {"id": self.DOC_ID}, self.project, None))
        self.assertEqual(self.argv_seen[1], ["model", "solve", "--json", self.DOC_ID])
        self.assertIn("error", json.loads(registry.execute(
            "solve_model", {"id": self.DOC_ID, "study": "{not json"}, self.project, None)))

    def test_verbs_gate_on_the_project_and_failures_are_results(self):
        registry = self._registry(returncode=2, stdout="usage: ...")
        self.assertIn("error", json.loads(registry.execute(
            "inspect_model", {"id": "bbbbbbbb-cccc-dddd-eeee-ffffffffffff"}, self.project, None)))
        result = json.loads(registry.execute("inspect_model", {"id": self.DOC_ID}, self.project, None))
        self.assertIn("failed (exit 2)", result["error"])


class BrowseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.root = self.base / "root"
        (self.root / "Zdir").mkdir(parents=True)
        (self.root / "adir").mkdir()
        (self.root / "B.STEP").write_text("x")
        (self.root / "a.txt").write_text("x")
        (self.root / ".hidden").write_text("x")
        (self.root / ".hdir").mkdir()
        (self.root / "adir" / "inner.stl").write_text("x")
        self._prev_env = os.environ.pop("CAD_AGENT_ROOT", None)

    def tearDown(self):
        if self._prev_env is None:
            os.environ.pop("CAD_AGENT_ROOT", None)
        else:
            os.environ["CAD_AGENT_ROOT"] = self._prev_env
        self.tmp.cleanup()

    def test_agent_root_defaults_to_fallback_and_honours_env(self):
        self.assertEqual(agent_root(self.root), self.root.resolve())
        override = self.base / "other"
        override.mkdir()
        os.environ["CAD_AGENT_ROOT"] = str(override)
        self.assertEqual(agent_root(self.root), override.resolve())
        os.environ["CAD_AGENT_ROOT"] = str(self.base / "missing")
        with self.assertRaises(FileNotFoundError):
            agent_root(self.root)

    def test_browse_lists_direct_entries_dirs_first_hidden_skipped(self):
        result = browse_agent(self.root, "")
        self.assertEqual(result["root"], str(self.root.resolve()))
        self.assertEqual(result["path"], "")
        self.assertIsNone(result["parent"])
        self.assertEqual([entry["name"] for entry in result["entries"]], ["adir", "Zdir", "a.txt", "B.STEP"])
        by_name = {entry["name"]: entry for entry in result["entries"]}
        self.assertEqual(by_name["adir"], {"name": "adir", "path": "adir", "kind": "dir", "isCad": False})
        self.assertTrue(by_name["B.STEP"]["isCad"])
        self.assertFalse(by_name["a.txt"]["isCad"])
        sub = browse_agent(self.root, "adir")
        self.assertEqual((sub["path"], sub["parent"]), ("adir", ""))
        self.assertEqual(sub["entries"][0]["path"], "adir/inner.stl")

    def test_browse_rejects_escape_and_missing(self):
        for bad in ("..", "../outside", "adir/../../outside", "/etc"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                browse_agent(self.root, bad)
        outside = self.base / "outside"
        outside.mkdir()
        (self.root / "escape").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):  # symlink resolving outside the root
            browse_agent(self.root, "escape")
        with self.assertRaises(FileNotFoundError):
            browse_agent(self.root, "nope")
        with self.assertRaises(FileNotFoundError):  # a file is not a directory
            browse_agent(self.root, "a.txt")

    def test_browse_caps_at_200_entries(self):
        for index in range(205):
            (self.root / f"f{index:03}.txt").write_text("x")
        self.assertEqual(len(browse_agent(self.root)["entries"]), 200)


class LlmClientErrorTest(unittest.TestCase):
    def _http_error(self, code):
        import io
        import urllib.error

        return urllib.error.HTTPError("http://llm.test/chat/completions", code, "denied",
                                      {}, io.BytesIO(b"SECRET-UPSTREAM-BODY"))

    def test_unconfigured_config_is_a_clear_error(self):
        for config in ({}, {"baseURL": "http://llm.test/v1"}, {"model": "m"}, None):
            with self.subTest(config=config), self.assertRaises(AgentLLMError) as caught:
                ChatCompletionsClient(config, "key")  # type: ignore[arg-type]
            self.assertIn("LLM not configured", str(caught.exception))

    def test_401_and_403_map_to_friendly_key_error(self):
        from unittest.mock import patch

        for code in (401, 403):
            with self.subTest(code=code), patch("urllib.request.urlopen", side_effect=self._http_error(code)), \
                    self.assertRaises(AgentLLMError) as caught:
                ChatCompletionsClient({"baseURL": "http://llm.test/v1", "model": "m"}, "bad").chat([{"role": "user", "content": "hi"}])
            self.assertIn("API key was rejected or is missing", str(caught.exception))
            self.assertIn("Settings -> Agent", str(caught.exception))
            self.assertNotIn("SECRET-UPSTREAM-BODY", str(caught.exception))

    def test_local_endpoint_without_key_sends_no_authorization(self):
        import json as json_mod
        from unittest.mock import MagicMock, patch

        response = MagicMock()
        response.read.return_value = json_mod.dumps({"choices": [{"message": {"role": "assistant", "content": "ok"}}]}).encode()
        response.__enter__.return_value = response
        with patch("urllib.request.urlopen", return_value=response) as urlopen:
            reply = ChatCompletionsClient({"baseURL": "http://127.0.0.1:9/v1", "model": "local"}, None).chat(
                [{"role": "user", "content": "hi"}])
        self.assertEqual(reply["content"], "ok")
        self.assertNotIn("Authorization", dict(urlopen.call_args.args[0].header_items()))

    def test_ping_sends_a_one_token_probe_without_touching_saved_max_tokens(self):
        import json as json_mod
        from unittest.mock import MagicMock, patch

        response = MagicMock()
        response.read.return_value = json_mod.dumps(
            {"choices": [{"message": {"role": "assistant", "content": "OK"}}]}).encode()
        response.__enter__.return_value = response
        with patch("urllib.request.urlopen", return_value=response) as urlopen:
            reply = ChatCompletionsClient(
                {"baseURL": "http://llm.test/v1", "model": "m", "maxTokens": 4096}, "key").ping()
        self.assertEqual(reply["content"], "OK")
        sent = json_mod.loads(urlopen.call_args.args[0].data)
        self.assertEqual(sent["max_tokens"], 1)
        self.assertEqual(sent["messages"], [{"role": "user", "content": "Reply with OK."}])


class AttachmentsValidationTest(unittest.TestCase):
    def test_accepts_image_and_text_and_none(self):
        import base64
        from io import BytesIO

        from PIL import Image

        buffer = BytesIO()
        Image.new("RGB", (4, 3), (10, 20, 30)).save(buffer, format="PNG")
        small = base64.b64encode(buffer.getvalue()).decode()
        self.assertEqual(validate_attachments(None), [])
        self.assertEqual(validate_attachments([]), [])
        normalized = validate_attachments([
            {"name": "sketch.png", "kind": "image", "mime": "image/png", "dataBase64": small},
            {"name": "notes.txt", "kind": "text", "text": "hello"},
        ])
        self.assertEqual(normalized[1], {"name": "notes.txt", "kind": "text", "text": "hello"})
        self.assertEqual(normalized[0]["name"], "sketch.png")
        self.assertEqual(normalized[0]["kind"], "image")
        self.assertEqual(normalized[0]["mime"], "image/jpeg")
        with Image.open(BytesIO(base64.b64decode(normalized[0]["dataBase64"]))) as decoded:
            self.assertEqual(decoded.format, "JPEG")
            self.assertEqual(decoded.size, (4, 3))

    def test_avif_mislabelled_as_jpeg_normalizes_to_jpeg(self):
        import base64
        from io import BytesIO

        try:
            from pillow_heif import register_heif_opener
        except ImportError:
            self.skipTest("pillow-heif is not installed")
        from PIL import Image

        register_heif_opener()
        buffer = BytesIO()
        Image.new("RGB", (8, 6), (200, 30, 30)).save(buffer, format="AVIF")
        avif = buffer.getvalue()
        self.assertEqual(avif[4:12], b"ftypavif")
        normalized = validate_attachments([
            {"name": "photo.jpg", "kind": "image", "mime": "image/jpeg",
             "dataBase64": base64.b64encode(avif).decode()}])
        self.assertEqual(normalized[0]["mime"], "image/jpeg")
        with Image.open(BytesIO(base64.b64decode(normalized[0]["dataBase64"]))) as decoded:
            self.assertEqual(decoded.format, "JPEG")
            self.assertEqual(decoded.size, (8, 6))

    def test_undecodable_image_raises(self):
        import base64

        with self.assertRaisesRegex(ValueError, "image attachment could not be decoded"):
            validate_attachments([
                {"name": "a.jpg", "kind": "image", "mime": "image/jpeg",
                 "dataBase64": base64.b64encode(b"not an image").decode()}])

    def test_rejects_bad_attachments(self):
        import base64

        oversized = base64.b64encode(b"x" * (5 * 1024 * 1024 + 1)).decode()
        bad = [
            "not a list",
            [{"name": f"f{i}.txt", "kind": "text", "text": ""} for i in range(5)],
            [{"kind": "text", "text": "x"}],
            [{"name": "  ", "kind": "text", "text": "x"}],
            [{"name": "x" * 201, "kind": "text", "text": "x"}],
            [{"name": "a.png", "kind": "image", "mime": "text/plain", "dataBase64": "AAAA"}],
            [{"name": "a.png", "kind": "image", "mime": "image/png"}],
            [{"name": "a.png", "kind": "image", "mime": "image/png", "dataBase64": "not base64!"}],
            [{"name": "a.png", "kind": "image", "mime": "image/png", "dataBase64": oversized}],
            [{"name": "a.txt", "kind": "text"}],
            [{"name": "a.txt", "kind": "text", "text": "x" * (100 * 1024 + 1)}],
            [{"name": "a.bin", "kind": "file", "text": "x"}],
            ["not an object"],
        ]
        for payload in bad:
            with self.subTest(payload=repr(payload)[:80]), self.assertRaises(ValueError):
                validate_attachments(payload)


class ToWireAttachmentsTest(unittest.TestCase):
    def test_string_content_unchanged_without_attachments(self):
        self.assertEqual(_to_wire({"role": "user", "content": "hi"}),
                         {"role": "user", "content": "hi"})
        self.assertEqual(_to_wire({"role": "assistant", "content": "ok", "toolCalls": [{"id": "c1"}]}),
                         {"role": "assistant", "content": "ok", "tool_calls": [{"id": "c1"}]})

    def test_multipart_image_and_text(self):
        import base64
        from io import BytesIO

        from PIL import Image

        buffer = BytesIO()
        Image.new("RGB", (4, 3), (10, 20, 30)).save(buffer, format="PNG")
        png = base64.b64encode(buffer.getvalue()).decode()
        message = {"role": "user", "content": "look",
                   "attachments": [
                       {"name": "sketch.png", "kind": "image", "mime": "image/png", "dataBase64": png},
                       {"name": "notes.txt", "kind": "text", "text": "hi"}]}
        wire = _to_wire(message)
        self.assertEqual(wire["content"][0], {"type": "text", "text": "look"})
        self.assertEqual(wire["content"][1]["type"], "image_url")
        self.assertTrue(wire["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
        with Image.open(BytesIO(base64.b64decode(
                wire["content"][1]["image_url"]["url"].split(",", 1)[1]))) as decoded:
            self.assertEqual(decoded.format, "JPEG")
            self.assertEqual(decoded.size, (4, 3))
        self.assertEqual(wire["content"][2],
                         {"type": "text", "text": "Attached file: notes.txt\n```\nhi\n```"})

    def test_legacy_avif_attachment_normalizes_at_wire_time(self):
        import base64
        from io import BytesIO

        try:
            from pillow_heif import register_heif_opener
        except ImportError:
            self.skipTest("pillow-heif is not installed")
        from PIL import Image

        register_heif_opener()
        buffer = BytesIO()
        Image.new("RGB", (8, 6), (200, 30, 30)).save(buffer, format="AVIF")
        avif = buffer.getvalue()
        self.assertEqual(avif[4:12], b"ftypavif")
        message = {"role": "user", "content": "look",
                   "attachments": [{"name": "photo.jpg", "kind": "image", "mime": "image/jpeg",
                                    "dataBase64": base64.b64encode(avif).decode()}]}
        original = message["attachments"][0]["dataBase64"]
        wire = _to_wire(message)
        self.assertEqual(wire["content"][0], {"type": "text", "text": "look"})
        self.assertEqual(wire["content"][1]["type"], "image_url")
        url = wire["content"][1]["image_url"]["url"]
        self.assertTrue(url.startswith("data:image/jpeg;base64,"))
        with Image.open(BytesIO(base64.b64decode(url.split(",", 1)[1]))) as decoded:
            self.assertEqual(decoded.format, "JPEG")
            self.assertEqual(decoded.size, (8, 6))
        # Wire-time only: the stored message is not mutated.
        self.assertEqual(message["attachments"][0]["dataBase64"], original)
        self.assertEqual(message["attachments"][0]["mime"], "image/jpeg")

    def test_undecodable_legacy_image_is_skipped_keeping_text(self):
        import base64

        message = {"role": "user", "content": "look",
                   "attachments": [{"name": "bad.jpg", "kind": "image", "mime": "image/jpeg",
                                    "dataBase64": base64.b64encode(b"not an image").decode()}]}
        self.assertEqual(_to_wire(message), {"role": "user", "content": [{"type": "text", "text": "look"}]})

    def test_empty_content_omits_text_part(self):
        message = {"role": "user", "content": "",
                   "attachments": [{"name": "a.txt", "kind": "text", "text": "x"}]}
        self.assertEqual(_to_wire(message)["content"],
                         [{"type": "text", "text": "Attached file: a.txt\n```\nx\n```"}])

    def test_append_message_stores_attachments_and_allows_empty_content(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            store = JsonAgentStore(Path(tmp) / "agent")
            chat = store.create_chat(store.create_project("P", [])["id"])
            stored = store.append_message(chat["id"], "user", "", attachments=[
                {"name": "notes.txt", "kind": "text", "text": "hi"}])
            self.assertEqual(stored["attachments"], [{"name": "notes.txt", "kind": "text", "text": "hi"}])
            self.assertEqual(stored["content"], "")
            with self.assertRaises(ValueError):
                store.append_message(chat["id"], "user", "")


if __name__ == "__main__":
    unittest.main()
