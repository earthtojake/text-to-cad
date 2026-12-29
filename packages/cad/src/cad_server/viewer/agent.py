"""Agent: projects, chats and the LLM config for the viewer's agent loop.

Storage is one JSON file per project and per chat (messages inside the chat
file) under ``<state>/agent`` -- the engine state dir, the same place
``settings.json`` and Recents live -- written atomically under a process lock,
as ``cad_server.settings`` does. JSON, not SQLite, for the reasons in
``docs/agent-agent-loop-design.md``: single-user local scale, no new
dependency, restart-proof by re-reading files.

The API key is encrypted at rest: ``llm.json`` holds only Fernet ciphertext
(``apiKeyCiphertext``), sealed with a master key generated once and stored
owner-only (0600) at ``<state>/agent/secrets.key``. A fresh process decrypts
the stored key on first use, so the key survives restarts without ever
appearing in plaintext on disk.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
import secrets
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Protocol
from urllib.parse import urlparse

from cad._internal.atomic_replace import write_bytes_atomic

MAX_NAME = 200
# Chat titles auto-named from the first user message are truncated to this many characters.
AUTO_TITLE_MAX = 48
DEFAULT_CHAT_TITLE = "New chat"
MAX_FILES = 200
MAX_CONTENT = 100_000
MAX_ATTACHMENTS = 4
MAX_ATTACHMENT_IMAGE_BYTES = 5 * 1024 * 1024
# Longest side of a stored image attachment; larger images are downscaled to it.
MAX_ATTACHMENT_IMAGE_EDGE = 2048
MAX_ATTACHMENT_TEXT_CHARS = 100 * 1024
MAX_SCRIPT = 200_000
# 8 tool rounds: a create -> run -> fix -> run -> answer cycle is 5 rounds,
# and 8 leaves room for a second fix cycle instead of stopping mid-repair.
MAX_STEPS = 8
# The directory Browse lists: CAD_AGENT_ROOT when set, else the launch folder (``CadApp.start``).
MAX_BROWSE_ENTRIES = 200
# Follow-up questions: a batch is small, one screenful of choices each.
MAX_QUESTIONS = 5
MAX_OPTIONS = 6
MAX_QUESTION_CHARS = 500
MAX_OPTION_CHARS = 200
# Screenshot_model renders at this edge by default (the wire normalizer caps
# any larger picture at MAX_ATTACHMENT_IMAGE_EDGE).
MAX_SCREENSHOT_EDGE = 1024
CAD_EXTENSIONS = frozenset({".step", ".stp", ".stl", ".3mf", ".glb", ".gltf", ".dxf", ".xbf",
                            ".urdf", ".srdf", ".py", ".obj", ".iges", ".igs", ".sldprt", ".f3d"})


def agent_root(fallback: str | Path | None = None) -> Path:
    """The agent browse root: ``CAD_AGENT_ROOT`` when set, else ``fallback`` (the engine's
    ``start``), resolved and required to be an existing directory."""
    override = os.environ.get("CAD_AGENT_ROOT", "").strip()
    candidate = Path(override).expanduser() if override else Path(fallback or os.getcwd())
    resolved = candidate.resolve()
    if not resolved.is_dir():
        raise FileNotFoundError(f"agent root {resolved} does not exist")
    return resolved


def browse_agent(root: str | Path, rel: str = "") -> dict:
    """List the directory at ``root/<rel>`` (``rel`` defaults to ``""``, the root itself).

    Only entries directly inside the directory, hidden entries skipped, directories
    first then files (case-insensitive by name), capped at ``MAX_BROWSE_ENTRIES``.
    Paths escaping ``root`` after resolution (``..`` and symlinks included) raise
    ``ValueError``; a missing or non-directory target raises ``FileNotFoundError``.
    """
    import posixpath

    root_resolved = Path(root).resolve()
    raw = (rel or "").strip()
    if raw and (raw.startswith(("/", "\\")) or Path(raw).is_absolute() or "\x00" in raw):
        raise ValueError(f"path {rel!r} is not a relative path inside the agent root")
    normalized = posixpath.normpath(raw) if raw else ""
    if normalized == ".":
        normalized = ""
    candidate = (root_resolved / normalized).resolve() if normalized else root_resolved
    if not candidate.is_relative_to(root_resolved):
        raise ValueError(f"path {rel!r} escapes the agent root")
    if not candidate.is_dir():
        raise FileNotFoundError(f"no directory {normalized!r} in the agent root")
    entries: list[dict] = []
    with os.scandir(candidate) as scan:
        for entry in scan:
            if entry.name.startswith("."):
                continue
            try:
                is_dir = entry.is_dir()
            except OSError:
                continue
            entry_rel = f"{normalized}/{entry.name}" if normalized else entry.name
            entries.append({"name": entry.name, "path": entry_rel,
                            "kind": "dir" if is_dir else "file",
                            "isCad": (not is_dir) and Path(entry.name).suffix.lower() in CAD_EXTENSIONS})
    entries.sort(key=lambda item: (0 if item["kind"] == "dir" else 1, item["name"].lower()))
    parent = posixpath.dirname(normalized) if normalized else None
    return {"root": str(root_resolved), "path": normalized, "parent": parent,
            "entries": entries[:MAX_BROWSE_ENTRIES]}

SYSTEM_PROMPT = (
    "You are a CAD assistant in the viewer. You CAN create and build models in this project: "
    "write a build123d Python model script with create_model_file, then build it with run_model "
    "and fix any build error it reports. Use the provided tools to list the project's files and "
    "open documents; never claim to have opened or built something you have not done with a tool. "
    "Write tools only touch this project's own script directory; do not try to touch other projects "
    "or files outside it. "
    "When a request is ambiguous enough that a guess would change the model (material, size, "
    "orientation, which part to change), ask the user with ask_questions instead of guessing; "
    "the run pauses until they answer. "
    "Self-evaluation: after every successful run_model, call screenshot_model on the built "
    "document and compare the picture with the user's input images (and their description) "
    "before finishing. If the shape, proportions, orientation, count of parts or features "
    "disagree, fix the script, run_model again, and screenshot again -- do not stop while the "
    "result is visibly wrong. Without input images, screenshot once anyway as a sanity check. "
    "Every model script MUST follow this canonical pattern exactly:\n"
    "```python\n"
    "import build123d as bd\n"
    "from cad import model\n"
    "\n"
    "@model\n"
    "def plate():\n"
    "    body = bd.Box(80, 60, 6)  # mm\n"
    "    body -= bd.Pos(30, 20, 0) * bd.Cylinder(2.5, 6)  # subtract a hole\n"
    '    body.label = "plate"\n'
    "    return body\n"
    "\n"
    'if __name__ == "__main__":\n'
    "    plate()\n"
    "```\n"
    "Rules: ALWAYS `from cad import model` (without it the script fails with "
    "NameError: name 'model' is not defined). The @model function must RETURN a "
    "build123d Shape (bd.Box, bd.Cylinder, etc. combined with + / -); NEVER use "
    "BuildPart/BuildSketch context managers or return them. Use bd.Pos(...) * shape "
    "for placement and subtraction (-) for holes/cuts. Units are mm; set body.label. "
    "Call the @model function under `if __name__ == \"__main__\":`."
)


class AgentError(Exception):
    """A agent request refused (unknown id, bad scope)."""


class AgentLLMError(Exception):
    """The configured LLM endpoint could not be used (network, status, bad reply)."""


# --- validation ---------------------------------------------------------------

def _require_object(payload: Any, what: str) -> dict:
    if type(payload) is not dict:
        raise ValueError(f"{what} is an object")
    return payload


def _reject_unknown(payload: dict, allowed: set[str], what: str) -> None:
    unknown = set(payload) - allowed
    if unknown:
        raise ValueError(f"{what} has unknown field(s): {', '.join(sorted(unknown))}")


def _validate_name(value: Any, what: str = "name") -> str:
    if type(value) is not str or not value.strip() or len(value) > MAX_NAME:
        raise ValueError(f"{what} is a non-empty string of at most {MAX_NAME} characters")
    return value.strip()


def _validate_files(value: Any) -> list[str]:
    if value is None:
        return []
    if type(value) is not list or len(value) > MAX_FILES:
        raise ValueError(f"files is a list of at most {MAX_FILES} entries")
    files: list[str] = []
    for entry in value:
        if type(entry) is not str or not entry.strip():
            raise ValueError("each file is a non-empty string (an absolute path or a document id)")
        if entry.strip() not in files:
            files.append(entry.strip())
    return files


def _normalize_image_attachment(decoded: bytes) -> str:
    """Re-encode decoded image bytes as JPEG (quality 90) and return base64.

    Browsers mislabel AVIF screenshots as ``image/jpeg``, and the LLM endpoint
    rejects AVIF data URLs, so stored attachments are always real JPEGs: any
    decodable image is converted to RGB and downscaled only when its longest
    side exceeds ``MAX_ATTACHMENT_IMAGE_EDGE``. Bytes Pillow cannot decode
    raise ``ValueError`` instead of reaching the engine garbled.
    """
    try:
        try:
            from pillow_heif import register_heif_opener
            register_heif_opener()
        except ImportError:
            pass  # HEIF/AVIF unavailable; Pillow still decodes JPEG, PNG, ...
        from io import BytesIO
        from PIL import Image

        with Image.open(BytesIO(decoded)) as image:
            image.load()
            image = image.convert("RGB")
            image.thumbnail((MAX_ATTACHMENT_IMAGE_EDGE, MAX_ATTACHMENT_IMAGE_EDGE))
            buffer = BytesIO()
            image.save(buffer, format="JPEG", quality=90)
        return base64.b64encode(buffer.getvalue()).decode("ascii")
    except Exception:
        raise ValueError("image attachment could not be decoded") from None


def validate_attachments(value: Any) -> list[dict]:
    """Validate a run's ``attachments`` (``None`` -> ``[]``). Returns normalized
    attachment dicts. Each is an image (``mime`` ``image/*``, ``dataBase64``
    decoding to at most 5 MiB) or a text file (``text`` at most 100 KiB),
    with a non-empty ``name`` of at most 200 chars; at most 4 attachments.
    Images are re-encoded as JPEG (``mime`` ``image/jpeg``) so a mislabelled
    AVIF or other format never reaches storage or the LLM endpoint as-is."""
    if value is None:
        return []
    if type(value) is not list or len(value) > MAX_ATTACHMENTS:
        raise ValueError(f"attachments is a list of at most {MAX_ATTACHMENTS} entries")
    validated: list[dict] = []
    for entry in value:
        _require_object(entry, "an attachment")
        name = _validate_name(entry.get("name"), "attachment name")
        kind = entry.get("kind")
        if kind == "image":
            mime = entry.get("mime")
            if type(mime) is not str or not mime.startswith("image/"):
                raise ValueError("an image attachment has a mime starting with image/")
            data = entry.get("dataBase64")
            if type(data) is not str or not data:
                raise ValueError("an image attachment has dataBase64")
            try:
                decoded = base64.b64decode(data, validate=True)
            except (binascii.Error, ValueError):
                raise ValueError("an image attachment's dataBase64 is valid base64") from None
            if len(decoded) > MAX_ATTACHMENT_IMAGE_BYTES:
                raise ValueError(f"an image attachment decodes to at most {MAX_ATTACHMENT_IMAGE_BYTES} bytes")
            validated.append({"name": name, "kind": "image", "mime": "image/jpeg",
                               "dataBase64": _normalize_image_attachment(decoded)})
        elif kind == "text":
            text = entry.get("text")
            if type(text) is not str or len(text) > MAX_ATTACHMENT_TEXT_CHARS:
                raise ValueError(f"a text attachment has text of at most {MAX_ATTACHMENT_TEXT_CHARS} characters")
            validated.append({"name": name, "kind": "text", "text": text})
        else:
            raise ValueError('an attachment kind is "image" or "text"')
    return validated


def validate_questions(arguments: Any) -> list[dict]:
    """Validate an ``ask_questions`` call's arguments; returns normalized questions.

    Each question is ``{"id", "question", "options": [{"label", "value"}], "allowFreeText"}``:
    1-``MAX_QUESTIONS`` questions, each with 2-``MAX_OPTIONS`` distinct options. A
    missing ``id`` is assigned ``q1``, ``q2`` ... in order, and a missing option
    ``value`` defaults to its ``label``."""
    _require_object(arguments, "ask_questions arguments")
    _reject_unknown(arguments, {"questions"}, "ask_questions arguments")
    raw = arguments.get("questions")
    if type(raw) is not list or not 1 <= len(raw) <= MAX_QUESTIONS:
        raise ValueError(f"questions is a list of 1 to {MAX_QUESTIONS} questions")
    validated: list[dict] = []
    seen_ids: set[str] = set()
    for index, entry in enumerate(raw):
        _require_object(entry, "a question")
        _reject_unknown(entry, {"id", "question", "options", "allowFreeText"}, "a question")
        question_id = entry.get("id")
        if question_id is None:
            question_id = f"q{index + 1}"
        if type(question_id) is not str or not question_id.strip():
            raise ValueError("a question id is a non-empty string")
        if question_id in seen_ids:
            raise ValueError(f"question ids are unique ({question_id!r} repeats)")
        seen_ids.add(question_id)
        question = entry.get("question")
        if type(question) is not str or not question.strip() or len(question) > MAX_QUESTION_CHARS:
            raise ValueError(f"a question is a non-empty string of at most {MAX_QUESTION_CHARS} characters")
        raw_options = entry.get("options")
        if type(raw_options) is not list or not 2 <= len(raw_options) <= MAX_OPTIONS:
            raise ValueError(f"a question has 2 to {MAX_OPTIONS} options")
        options: list[dict] = []
        seen_values: set[str] = set()
        for option in raw_options:
            _require_object(option, "an option")
            _reject_unknown(option, {"label", "value"}, "an option")
            label = option.get("label")
            if type(label) is not str or not label.strip() or len(label) > MAX_OPTION_CHARS:
                raise ValueError(f"an option label is a non-empty string of at most {MAX_OPTION_CHARS} characters")
            value = option.get("value", label)
            if type(value) is not str or not value.strip():
                raise ValueError("an option value is a non-empty string")
            if value in seen_values:
                raise ValueError(f"option values are unique within a question ({value!r} repeats)")
            seen_values.add(value)
            options.append({"label": label, "value": value})
        allow_free = entry.get("allowFreeText", False)
        if type(allow_free) is not bool:
            raise ValueError("allowFreeText is a boolean")
        validated.append({"id": question_id, "question": question, "options": options,
                          "allowFreeText": allow_free})
    return validated


def validate_answers(questions: list[dict], answers: Any) -> list[dict]:
    """Validate answers against pending ``questions``; returns normalized answers.

    Every question must be answered exactly once (``{"questionId", "answer"}``).
    The answer must match one of the question's option labels or values, unless
    the question allows free text, in which case any non-empty string is taken."""
    if type(answers) is not list:
        raise ValueError("answers is a list")
    by_id = {question["id"]: question for question in questions}
    validated: list[dict] = []
    seen: set[str] = set()
    for entry in answers:
        _require_object(entry, "an answer")
        _reject_unknown(entry, {"questionId", "answer"}, "an answer")
        question_id = entry.get("questionId")
        if type(question_id) is not str or question_id not in by_id:
            raise ValueError(f"answer questionId names a pending question ({question_id!r})")
        if question_id in seen:
            raise ValueError(f"question {question_id!r} is answered once")
        seen.add(question_id)
        answer = entry.get("answer")
        if type(answer) is not str or not answer.strip():
            raise ValueError("an answer is a non-empty string")
        question = by_id[question_id]
        allowed = {option["label"] for option in question["options"]} | \
                  {option["value"] for option in question["options"]}
        if not question.get("allowFreeText") and answer not in allowed:
            raise ValueError(f"answer for {question_id!r} is one of its options")
        validated.append({"questionId": question_id, "answer": answer})
    missing = [question["id"] for question in questions if question["id"] not in seen]
    if missing:
        raise ValueError(f"every pending question is answered (missing: {', '.join(missing)})")
    return validated


def validate_llm_config(payload: Any) -> tuple[dict[str, Any], str | None]:
    """Validate an LLM config (no live call). Returns ``(stored, api_key)`` where
    ``stored`` holds only the non-secret fields to persist and ``api_key`` is the
    key to keep in memory (None when the payload omits it)."""
    _require_object(payload, "an LLM config")
    _reject_unknown(payload, {"baseURL", "model", "temperature", "maxTokens", "apiKey"}, "an LLM config")
    base = payload.get("baseURL")
    if type(base) is not str or not base.strip():
        raise ValueError("baseURL is a non-empty string")
    parsed = urlparse(base.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("baseURL is an absolute http or https URL with a host and no credentials")
    model = _validate_name(payload.get("model"), "model")
    stored: dict[str, Any] = {"baseURL": base.strip().rstrip("/"), "model": model}
    if "temperature" in payload and payload["temperature"] is not None:
        temperature = payload["temperature"]
        if type(temperature) is bool or not isinstance(temperature, (int, float)) or not 0 <= temperature <= 2:
            raise ValueError("temperature is a number between 0 and 2")
        stored["temperature"] = temperature
    if "maxTokens" in payload and payload["maxTokens"] is not None:
        max_tokens = payload["maxTokens"]
        if type(max_tokens) is bool or not isinstance(max_tokens, int) or not 1 <= max_tokens <= 128000:
            raise ValueError("maxTokens is a whole number between 1 and 128000")
        stored["maxTokens"] = max_tokens
    api_key = payload.get("apiKey")
    if api_key is not None and (type(api_key) is not str or not api_key.strip()):
        raise ValueError("apiKey is a non-empty string")
    return stored, (api_key.strip() if api_key else None)


# --- storage -----------------------------------------------------------------

class AgentStore(Protocol):
    """Projects, chats, messages and the non-secret LLM config."""

    def list_projects(self) -> list[dict]: ...
    def create_project(self, name: str, files: list[str]) -> dict: ...
    def get_project(self, project_id: str) -> dict: ...
    def update_project(self, project_id: str, *, name: str | None = None, files: list[str] | None = None) -> dict: ...
    def delete_project(self, project_id: str) -> None: ...
    def list_chats(self, project_id: str) -> list[dict]: ...
    def create_chat(self, project_id: str, title: str | None = None) -> dict: ...
    def get_chat(self, chat_id: str) -> dict: ...
    def update_chat(self, chat_id: str, *, title: str) -> dict: ...
    def delete_chat(self, chat_id: str) -> None: ...
    def append_message(self, chat_id: str, role: str, content: str, **extra: Any) -> dict: ...
    def set_pending(self, chat_id: str, pending: dict) -> None: ...
    def answer_questions(self, chat_id: str, answers: Any) -> dict: ...
    def get_llm_config(self) -> dict | None: ...
    def save_llm_config(self, config: dict) -> dict: ...


def _rewrite_legacy_paths(agent_root: Path, legacy: str, current: str) -> None:
    """Point stored paths at the renamed state tree after a migration.

    The moved tree's own project files (``projects/*.json`` ``files`` arrays)
    and the sibling document records (``../documents/*/document.json``
    ``source.script``) still name the old ``<state>/studio`` prefix; left
    as-is they read as missing files, which suppresses thumbnails and
    blocks opening. Chat history is left alone: it is a record of what
    happened, not a live path."""
    targets = list(agent_root.glob("projects/*.json"))
    targets += list(agent_root.parent.glob("documents/*/document.json"))
    for target in targets:
        try:
            text = target.read_text(encoding="utf-8")
        except OSError:
            continue
        if legacy in text:
            target.write_text(text.replace(legacy, current), encoding="utf-8")


class JsonAgentStore:
    """``AgentStore`` over JSON files under ``root`` (``<state>/agent`` by default)."""

    def __init__(self, root: Path | None = None) -> None:
        if root is None:
            from cad.engine.places import state_dir

            root = state_dir() / "agent"
        self.root = Path(root)
        # One-time migration from the pre-rename ``<state>/studio`` layout:
        # move the whole tree (projects, chats, llm.json and the encrypted
        # key vault) so existing installs keep their data and API key.
        legacy = self.root.parent / "studio"
        if not self.root.exists() and legacy.is_dir():
            import shutil

            shutil.move(str(legacy), str(self.root))
            _rewrite_legacy_paths(self.root, str(legacy), str(self.root))
        self._lock = threading.RLock()

    # -- plumbing ---------------------------------------------------------

    def _path(self, kind: str, ident: str) -> Path:
        return self.root / kind / f"{ident}.json"

    def _read(self, path: Path) -> dict | None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except ValueError:
            raise AgentError(f"stored {path.name} is not valid JSON") from None
        return data if type(data) is dict else None

    def _write(self, path: Path, data: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_bytes_atomic(path, (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8"))

    def _list(self, kind: str) -> list[dict]:
        folder = self.root / kind
        if not folder.is_dir():
            return []
        rows = [self._read(path) for path in sorted(folder.glob("*.json"))]
        return [row for row in rows if row is not None]

    # -- projects ---------------------------------------------------------

    def list_projects(self) -> list[dict]:
        with self._lock:
            return sorted(self._list("projects"), key=lambda row: -row.get("updated", 0))

    def create_project(self, name: str, files: list[str]) -> dict:
        with self._lock:
            now = time.time()
            project = {"id": str(uuid.uuid4()), "name": _validate_name(name),
                       "files": _validate_files(files), "created": now, "updated": now}
            self._write(self._path("projects", project["id"]), project)
            return dict(project)

    def get_project(self, project_id: str) -> dict:
        with self._lock:
            project = self._read(self._path("projects", project_id))
            if project is None:
                raise AgentError(f"no project {project_id}")
            return project

    def update_project(self, project_id: str, *, name: str | None = None, files: list[str] | None = None) -> dict:
        with self._lock:
            project = self.get_project(project_id)
            if name is not None:
                project["name"] = _validate_name(name)
            if files is not None:
                project["files"] = _validate_files(files)
            project["updated"] = time.time()
            self._write(self._path("projects", project_id), project)
            return dict(project)

    def delete_project(self, project_id: str) -> None:
        with self._lock:
            self.get_project(project_id)
            for chat in self.list_chats(project_id):
                self._path("chats", chat["id"]).unlink(missing_ok=True)
            self._path("projects", project_id).unlink(missing_ok=True)

    # -- chats ------------------------------------------------------------

    def list_chats(self, project_id: str) -> list[dict]:
        with self._lock:
            self.get_project(project_id)
            chats = [row for row in self._list("chats") if row.get("projectId") == project_id]
            return sorted(chats, key=lambda row: -row.get("updated", 0))

    def create_chat(self, project_id: str, title: str | None = None) -> dict:
        with self._lock:
            self.get_project(project_id)
            now = time.time()
            chat = {"id": str(uuid.uuid4()), "projectId": project_id,
                    "title": _validate_name(title, "title") if title else DEFAULT_CHAT_TITLE,
                    "created": now, "updated": now, "messages": []}
            self._write(self._path("chats", chat["id"]), chat)
            return dict(chat)

    def get_chat(self, chat_id: str) -> dict:
        with self._lock:
            chat = self._read(self._path("chats", chat_id))
            if chat is None:
                raise AgentError(f"no chat {chat_id}")
            return chat

    def update_chat(self, chat_id: str, *, title: str) -> dict:
        with self._lock:
            chat = self.get_chat(chat_id)
            chat["title"] = _validate_name(title, "title")
            chat["updated"] = time.time()
            self._write(self._path("chats", chat_id), chat)
            return dict(chat)

    def delete_chat(self, chat_id: str) -> None:
        with self._lock:
            self.get_chat(chat_id)
            self._path("chats", chat_id).unlink(missing_ok=True)

    def append_message(self, chat_id: str, role: str, content: str, **extra: Any) -> dict:
        with self._lock:
            chat = self.get_chat(chat_id)
            if role not in ("user", "assistant", "tool", "system"):
                raise ValueError("role is user, assistant, tool or system")
            if type(content) is not str or len(content) > MAX_CONTENT or \
                    (not content and not (extra.get("toolCalls") or extra.get("toolCallId") or extra.get("attachments"))):
                raise ValueError(f"content is a non-empty string of at most {MAX_CONTENT} characters")
            message = {"id": str(uuid.uuid4()), "chatId": chat_id, "role": role,
                       "content": content, "created": time.time(), **extra}
            messages = chat.setdefault("messages", [])
            title = (chat.get("title") or "").strip()
            if role == "user" and not any(item.get("role") == "user" for item in messages) \
                    and title in ("", DEFAULT_CHAT_TITLE):
                derived = content.strip()
                if derived:
                    chat["title"] = derived[:AUTO_TITLE_MAX].rstrip() + (
                        "…" if len(derived) > AUTO_TITLE_MAX else "")
            messages.append(message)
            chat["updated"] = message["created"]
            self._write(self._path("chats", chat_id), chat)
            return message

    def set_pending(self, chat_id: str, pending: dict) -> None:
        """Record the follow-up questions a paused run is waiting on.

        Kept on the chat record (``pending``) so a reload or restart re-shows
        the questionnaire instead of losing the run's place."""
        with self._lock:
            chat = self.get_chat(chat_id)
            chat["pending"] = pending
            chat["updated"] = time.time()
            self._write(self._path("chats", chat_id), chat)

    def answer_questions(self, chat_id: str, answers: Any) -> dict:
        """Answer the chat's pending questions, resuming it as a tool result.

        Validates ``answers`` against the stored questions, appends the
        ``ask_questions`` tool message (the wire format the LLM resumes from),
        clears ``pending``, and returns the stored tool message. Raises
        :class:`AgentError` when the chat has no pending questions, and
        ``ValueError`` for malformed or incomplete answers."""
        with self._lock:
            chat = self.get_chat(chat_id)
            pending = chat.get("pending")
            if not isinstance(pending, dict) or not isinstance(pending.get("questions"), list):
                raise AgentError(f"chat {chat_id} has no pending questions")
            validated = validate_answers(pending["questions"], answers)
            result = {"answers": validated}
            message = {"id": str(uuid.uuid4()), "chatId": chat_id, "role": "tool",
                       "content": json.dumps(result, ensure_ascii=False),
                       "created": time.time(), "toolCallId": pending.get("toolCallId", ""),
                       "toolName": "ask_questions"}
            chat.setdefault("messages", []).append(message)
            chat["pending"] = None
            chat["updated"] = message["created"]
            self._write(self._path("chats", chat_id), chat)
            return message

    # -- LLM config (non-secret only) -------------------------------------

    def get_llm_config(self) -> dict | None:
        with self._lock:
            config = self._read(self.root / "llm.json")
            if config is not None:
                config = {k: v for k, v in config.items() if k != "apiKeyCiphertext"}
            return config

    def save_llm_config(self, config: dict) -> dict:
        with self._lock:
            self._write(self.root / "llm.json", config)
            return dict(config)


class KeyVault:
    """The LLM API key, encrypted at rest with Fernet.

    The master key is generated once (``secrets.token_bytes``) and stored
    owner-only (0600) at ``<root>/secrets.key``; ``llm.json`` holds only the
    Fernet ciphertext under ``apiKeyCiphertext``. A fresh vault on the same
    root decrypts the stored key on first use. A missing or corrupt master
    key, or undecryptable ciphertext, raises :class:`AgentError` naming the
    problem instead of looping.
    """

    def __init__(self, root: Path | None = None) -> None:
        if root is None:
            from cad.engine.places import state_dir

            root = state_dir() / "agent"
        self.root = Path(root)
        self._lock = threading.RLock()
        self._key: str | None = None
        self._loaded = False

    # -- master key -------------------------------------------------------

    def _master_key_path(self) -> Path:
        return self.root / "secrets.key"

    def _ensure_master_key(self) -> bytes:
        path = self._master_key_path()
        if path.is_file():
            data = path.read_bytes()
            try:
                from cryptography.fernet import Fernet

                Fernet(data)
            except Exception:
                raise AgentError(
                    f"the agent master key at {path} is corrupt; delete it and the stored API key, "
                    "then enter the API key again") from None
            return data
        self.root.mkdir(parents=True, exist_ok=True)
        import base64

        key = base64.urlsafe_b64encode(secrets.token_bytes(32))
        tmp = path.with_name(f".secrets.key.{os.getpid()}.{os.urandom(4).hex()}.tmp")
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(key)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, path)
        except FileExistsError:  # another process won the race; use its key
            tmp.unlink(missing_ok=True)
            return self._ensure_master_key()
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return key

    def _cipher(self):
        from cryptography.fernet import Fernet

        return Fernet(self._ensure_master_key())

    # -- stored config -----------------------------------------------------

    def _read_llm(self) -> dict:
        try:
            data = json.loads((self.root / "llm.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except ValueError:
            raise AgentError("stored llm.json is not valid JSON") from None
        return data if type(data) is dict else {}

    def _write_llm(self, data: dict) -> None:
        write_bytes_atomic(self.root / "llm.json",
                           (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8"))

    def load(self) -> str | None:
        """Decrypt and cache the stored key (None when none is stored)."""
        with self._lock:
            if self._loaded:
                return self._key
            ciphertext = self._read_llm().get("apiKeyCiphertext")
            if not ciphertext:
                self._key, self._loaded = None, True
                return None
            try:
                self._key = self._cipher().decrypt(str(ciphertext).encode("ascii")).decode("utf-8")
            except Exception:
                raise AgentError(
                    "the stored API key cannot be decrypted: the master key is missing or corrupt, "
                    "or the ciphertext was damaged; enter the API key again") from None
            self._loaded = True
            return self._key

    def apply_config(self, stored: dict, api_key: str | None) -> dict:
        """Persist ``stored`` (non-secret fields). With ``api_key``, encrypt and
        store it; without one, preserve the existing ciphertext. Returns the
        non-secret ``stored`` (never the ciphertext)."""
        with self._lock:
            data = dict(stored)
            existing = self._read_llm()
            if api_key is not None:
                data["apiKeyCiphertext"] = self._cipher().encrypt(api_key.encode("utf-8")).decode("ascii")
                self._key, self._loaded = api_key, True
            elif "apiKeyCiphertext" in existing:
                data["apiKeyCiphertext"] = existing["apiKeyCiphertext"]
            self._write_llm(data)
            return dict(stored)

    def set(self, key: str | None) -> None:
        with self._lock:
            if key is None:
                self._key, self._loaded = None, True
                return
            data = self._read_llm()
            data["apiKeyCiphertext"] = self._cipher().encrypt(key.encode("utf-8")).decode("ascii")
            self._write_llm(data)
            self._key, self._loaded = key, True

    def get(self) -> str | None:
        return self.load()

    def has(self) -> bool:
        return bool(self.load())


# --- LLM client ---------------------------------------------------------------

class ChatCompletionsClient:
    """Minimal chat-completions client (stdlib ``urllib``)."""

    def __init__(self, config: dict, api_key: str | None, *, timeout: float = 300.0) -> None:
        if not isinstance(config, dict) or not str(config.get("baseURL") or "").strip() \
                or not str(config.get("model") or "").strip():
            raise AgentLLMError("LLM not configured: set a base URL and model in Settings -> Agent")
        self.config = config
        self.api_key = api_key or ""
        self.timeout = timeout

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        import urllib.error
        import urllib.request

        body: dict[str, Any] = {"model": self.config["model"], "messages": messages}
        if "temperature" in self.config:
            body["temperature"] = self.config["temperature"]
        if "maxTokens" in self.config:
            body["max_tokens"] = self.config["maxTokens"]
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        request = urllib.request.Request(
            f"{self.config['baseURL']}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={**({"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}),
                     "Content-Type": "application/json"},
            method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                raise AgentLLMError(
                    "the API key was rejected or is missing; set it in Settings -> Agent") from None
            raise AgentLLMError(f"the LLM endpoint answered HTTP {error.code}") from None
        except (urllib.error.URLError, ValueError, TimeoutError) as error:
            raise AgentLLMError(f"the LLM endpoint could not be used: {error}") from None
        try:
            return payload["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as error:
            raise AgentLLMError("the LLM endpoint answered without a choices[0].message") from None

    def ping(self, *, timeout: float = 30.0) -> dict:
        """A minimal one-token request against the saved config, for the
        Settings test button. Nothing is stored; the caller reports the
        reply (or the AgentLLMError) back to the user."""
        probe = ChatCompletionsClient({**self.config, "maxTokens": 1}, self.api_key, timeout=timeout)
        return probe.chat([{"role": "user", "content": "Reply with OK."}])


# --- tools --------------------------------------------------------------------

class ToolRegistry:
    """Narrow, typed, read-only tools. Handlers get ``(arguments, project, app)``."""

    def __init__(self) -> None:
        self._tools: dict[str, tuple[dict, Callable]] = {}

    def register(self, name: str, description: str, parameters: dict, handler: Callable) -> None:
        self._tools[name] = ({"type": "function", "function": {"name": name, "description": description,
                                                               "parameters": parameters}}, handler)

    def definitions(self) -> list[dict]:
        return [definition for definition, _ in self._tools.values()]

    def execute(self, name: str, arguments: Any, project: dict, app: Any) -> str:
        """The tool result as a JSON string; a failure is a result, never a crash."""
        entry = self._tools.get(name)
        if entry is None:
            return json.dumps({"error": f"unknown tool {name}"})
        if type(arguments) is not dict:
            return json.dumps({"error": "tool arguments are an object"})
        try:
            return json.dumps(entry[1](arguments, project, app), ensure_ascii=False)
        except Exception as error:  # noqa: BLE001 - a tool failure is data for the model
            return json.dumps({"error": str(error) or type(error).__name__})


def _in_project(project: dict, value: str) -> bool:
    """Whether ``value`` names a file of ``project`` (exact entry, or its derived id)."""
    from cad.engine.ids import file_id, is_id

    if value in project["files"]:
        return True
    if not is_id(value):
        return False
    return any(is_id(entry) and entry == value or file_id(entry) == value for entry in project["files"])


def _resolve_id(value: str, project: dict) -> str:
    from cad.engine.ids import file_id, is_id

    if is_id(value):
        return value
    return file_id(value)


class RunResult(Protocol):
    """What a ``cad run`` invocation returns (``subprocess.CompletedProcess``)."""

    returncode: int
    stdout: str
    stderr: str


def _subprocess_runner(script: Path) -> RunResult:
    """Run ``cad run <script>`` in a subprocess: the engine daemon owns the
    kernel work, so the server process never imports it. Returns the
    completed process; a timeout raises (the registry turns it into a tool
    error)."""
    import shutil

    return subprocess.run([shutil.which("cad") or "cad", "run", str(script)],
                          capture_output=True, text=True, timeout=600)


_SCRIPT_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*\.py$")
_PROJECT_ID = re.compile(r"^[0-9a-f-]{8,64}$")
_ID_LINE = re.compile(r"^\s*id:\s*(\S+)\s*$", re.MULTILINE)
_VIEW_LINE = re.compile(r"^\s*view:\s*(\S+)\s*$", re.MULTILINE)


def _script_dir(store: Any, project: dict) -> Path:
    project_id = project.get("id", "")
    if not _PROJECT_ID.match(project_id):
        raise ValueError("project id is not a safe directory name")
    return store.root / "projects" / project_id / "scripts"


def _subprocess_snapshotter(ident: str, out: Path, camera: str, width: int, height: int) -> RunResult:
    """Render a held document with ``cad snapshot`` (the engine worker draws
    it; the server process never imports the kernel)."""
    import shutil

    return subprocess.run([shutil.which("cad") or "cad", "model", "snapshot", ident, str(out),
                           "--camera", camera, "--width", str(width), "--height", str(height), "--json"],
                          capture_output=True, text=True, timeout=180)


_SCREENSHOT_CAMERAS = frozenset({"iso", "front", "back", "left", "right", "top", "bottom"})
_SCREENSHOT_CAMERA_ANGLE = re.compile(r"^-?\d+(?:\.\d+)?:-?\d+(?:\.\d+)?$")


def _subprocess_cli(argv: list[str]) -> RunResult:
    """Run a `cad model …` inspection verb (inspect/dfm/…); a failed
    invocation is a tool result, never a crash (the handlers parse it)."""
    import shutil

    return subprocess.run([shutil.which("cad") or "cad", *argv],
                          capture_output=True, text=True, timeout=600)


def build_tool_registry(store: Any = None, *, runner: Callable[[Path], RunResult] | None = None,
                        snapshotter: Callable[..., RunResult] | None = None,
                        cli_runner: Callable[[list[str]], RunResult] | None = None) -> ToolRegistry:
    """Project-scoped tools. ``store`` is needed by the write tools (script
    directory + registering built documents); read-only tools work without
    it. ``runner`` builds a script (default: subprocess ``cad run``);
    ``snapshotter`` renders a screenshot (default: subprocess ``cad snapshot``)."""
    registry = ToolRegistry()
    run_script = runner or _subprocess_runner
    take_snapshot = snapshotter or _subprocess_snapshotter
    run_cli = cli_runner or _subprocess_cli

    def list_project_files(arguments: dict, project: dict, app: Any) -> dict:
        from cad.engine.ids import file_id, is_id

        return {"files": [{"file": entry, "id": entry if is_id(entry) else file_id(entry)}
                          for entry in project["files"]]}

    def open_document(arguments: dict, project: dict, app: Any) -> dict:
        value = arguments.get("file")
        if type(value) is not str or not _in_project(project, value):
            raise ValueError("file is a file of this project (see list_project_files)")
        ident = _resolve_id(value, project)
        envelope = app.envelope(ident)
        return {"id": envelope["id"], "kind": envelope["kind"], "name": envelope["name"],
                "state": envelope.get("state"), "exports": envelope.get("exports", [])}

    def get_document(arguments: dict, project: dict, app: Any) -> dict:
        value = arguments.get("id")
        if type(value) is not str or not _in_project(project, value):
            raise ValueError("id is a document of this project (see list_project_files)")
        envelope = app.envelope(value)
        return {"id": envelope["id"], "kind": envelope["kind"], "name": envelope["name"],
                "state": envelope.get("state"), "version": envelope.get("version"),
                "exports": envelope.get("exports", []),
                "source": envelope.get("source")}

    def ask_questions_handler(arguments: dict, project: dict, app: Any) -> dict:
        # The loop intercepts this tool before execute(): it pauses the run and
        # waits for the user's answers instead of producing a result. Reaching
        # this handler would mean the pause was bypassed.
        raise ValueError("ask_questions pauses for the user; it is not executed")

    registry.register("ask_questions",
                      "Ask the user follow-up questions and wait for their answers before continuing. "
                      "Use when the request is ambiguous and a guess would change the model. "
                      "Provide 1-5 questions, each with 2-6 options; the run pauses until the "
                      "user answers every question, and the answers arrive as the tool result.",
                      {"type": "object",
                       "properties": {"questions": {"type": "array", "maxItems": MAX_QUESTIONS,
                           "items": {"type": "object",
                               "properties": {
                                   "id": {"type": "string"},
                                   "question": {"type": "string"},
                                   "options": {"type": "array", "minItems": 2, "maxItems": MAX_OPTIONS,
                                       "items": {"type": "object",
                                           "properties": {"label": {"type": "string"}, "value": {"type": "string"}},
                                           "required": ["label"]}},
                                   "allowFreeText": {"type": "boolean"}},
                               "required": ["question", "options"]}}},
                       "required": ["questions"], "additionalProperties": False}, ask_questions_handler)

    registry.register("list_project_files",
                      "List the CAD files in this project. Call first when you do not know what is here.",
                      {"type": "object", "properties": {}, "additionalProperties": False}, list_project_files)
    registry.register("open_document",
                      "Open a file of this project and return its document. The viewer navigates to it.",
                      {"type": "object", "properties": {"file": {"type": "string"}}, "required": ["file"],
                       "additionalProperties": False}, open_document)
    registry.register("get_document",
                      "Read a document's envelope (name, kind, state, exports) without opening it.",
                      {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"],
                       "additionalProperties": False}, get_document)

    def _require_store() -> Any:
        if store is None:
            raise ValueError("write tools need a agent store")
        return store

    def create_model_file(arguments: dict, project: dict, app: Any) -> dict:
        name, code = arguments.get("name"), arguments.get("code")
        if type(name) is not str or not _SCRIPT_NAME.match(name):
            raise ValueError("name is a plain .py file name (no directories, no '..', e.g. 'bracket.py')")
        if type(code) is not str or not code.strip() or len(code) > MAX_SCRIPT:
            raise ValueError(f"code is a non-empty string of at most {MAX_SCRIPT} characters")
        path = _script_dir(_require_store(), project) / name
        if path.parent != _script_dir(_require_store(), project):  # belt: name is a basename by regex
            raise ValueError("name must stay inside the project's script directory")
        path.parent.mkdir(parents=True, exist_ok=True)
        write_bytes_atomic(path, code.encode("utf-8"))
        return {"name": name, "path": str(path)}

    def run_model(arguments: dict, project: dict, app: Any) -> dict:
        value = arguments.get("file")
        if type(value) is not str or not value.strip():
            raise ValueError("file is a script name or path in this project's script directory")
        script_dir = _script_dir(_require_store(), project)
        candidate = Path(value.strip())
        path = candidate if candidate.is_absolute() else script_dir / candidate
        resolved = path.resolve()
        if script_dir.resolve() not in resolved.parents or resolved.suffix != ".py" or not resolved.is_file():
            raise ValueError("file is a .py script inside this project's script directory")
        try:
            result = run_script(resolved)
        except Exception as error:  # a failed build is a tool result, not a crash
            return {"error": f"cad run could not be invoked: {error}", "path": str(resolved)}
        if result.returncode != 0:
            return {"error": f"cad run failed (exit {result.returncode})",
                    "path": str(resolved), "stdout": result.stdout[-4000:], "stderr": result.stderr[-4000:]}
        found_id = _ID_LINE.search(result.stdout)
        if not found_id:
            return {"error": "cad run succeeded but printed no document id",
                    "path": str(resolved), "stdout": result.stdout[-4000:]}
        found_view = _VIEW_LINE.search(result.stdout)
        agent = _require_store()
        files = list(project.get("files", []))
        for entry in (str(resolved), found_id.group(1)):
            if entry not in files:
                files.append(entry)
        agent.update_project(project["id"], files=files)
        return {"id": found_id.group(1), "view": found_view.group(1) if found_view else None,
                "path": str(resolved)}

    def export_document(arguments: dict, project: dict, app: Any) -> dict:
        value, kind = arguments.get("id"), arguments.get("format")
        if type(value) is not str or not _in_project(project, value):
            raise ValueError("id is a document of this project (see list_project_files)")
        ident = _resolve_id(value, project)
        envelope = app.envelope(ident)
        if type(kind) is not str or kind not in envelope.get("exports", []):
            raise ValueError(f"format is one of {envelope.get('exports', [])} for this document")
        job = app.exports.create({"requestId": uuid.uuid4().hex, "epoch": app.exports.epoch,
                                  "source": {"doc": ident, "revision": envelope.get("revision")},
                                  "format": kind})
        return {"id": job.get("id"), "state": job.get("state"), "format": kind,
                "document": ident, "job": job}

    registry.register("create_model_file",
                      "Write a build123d Python model script into this project's script directory. "
                      "The script must define @model functions and call them under __main__.",
                      {"type": "object", "properties": {"name": {"type": "string"},
                       "code": {"type": "string"}}, "required": ["name", "code"],
                       "additionalProperties": False}, create_model_file)
    def screenshot_model(arguments: dict, project: dict, app: Any) -> dict:
        value = arguments.get("id")
        if type(value) is not str or not _in_project(project, value):
            raise ValueError("id is a document of this project (see list_project_files)")
        camera = arguments.get("camera", "iso")
        if type(camera) is not str or (camera not in _SCREENSHOT_CAMERAS
                                       and not _SCREENSHOT_CAMERA_ANGLE.match(camera)):
            raise ValueError("camera is a preset (iso, front, back, left, right, top, bottom) or azimuth:elevation")
        width, height = arguments.get("width", MAX_SCREENSHOT_EDGE), arguments.get("height", MAX_SCREENSHOT_EDGE)
        if type(width) is not int or type(height) is not int or not 256 <= width <= 2048 or not 256 <= height <= 2048:
            raise ValueError("width and height are integers from 256 to 2048")
        ident = _resolve_id(value, project)
        agent = _require_store()
        out_dir = agent.root / "screenshots" / project["id"]
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / f"{ident}.png"
        try:
            result = take_snapshot(ident, out, camera, width, height)
        except Exception as error:  # a failed render is a tool result, not a crash
            return {"error": f"cad snapshot could not be invoked: {error}", "id": ident}
        if result.returncode != 0:
            return {"error": f"cad snapshot failed (exit {result.returncode})", "id": ident,
                    "stdout": result.stdout[-2000:], "stderr": result.stderr[-2000:]}
        if not out.is_file():
            return {"error": "cad snapshot succeeded but wrote no picture", "id": ident}
        # The loop lifts `screenshot` out of the result, normalizes it to JPEG
        # and stores it as the tool message's attachment, so the next round
        # sees the picture next to the user's input images.
        return {"id": ident, "camera": camera, "width": width, "height": height, "path": str(out),
                "screenshot": base64.b64encode(out.read_bytes()).decode("ascii")}

    registry.register("run_model",
                      "Build a script from this project's script directory with `cad run`. Returns the "
                      "document id and view URL on success, or the build error to fix.",
                      {"type": "object", "properties": {"file": {"type": "string"}}, "required": ["file"],
                       "additionalProperties": False}, run_model)
    registry.register("screenshot_model",
                      "Render a screenshot of a built document of this project. The picture is shown "
                      "to you on the next round, next to the user's input images, so you can compare "
                      "shape, proportions, orientation and features and fix what disagrees. Call it "
                      "after every successful run_model before finishing.",
                      {"type": "object",
                       "properties": {"id": {"type": "string"},
                                      "camera": {"type": "string", "description": "iso, front, back, left, right, top, bottom, or azimuth:elevation"},
                                      "width": {"type": "integer", "minimum": 256, "maximum": 2048},
                                      "height": {"type": "integer", "minimum": 256, "maximum": 2048}},
                       "required": ["id"], "additionalProperties": False}, screenshot_model)
    # -- CLI inspection verbs (cad model … --json) ---------------------------
    # All gated on the project, all failures are results. A verb that finds
    # problems (dfm FAILED, interference pairs) exits non-zero but still
    # prints its JSON report, so a parsed report wins over the exit code.
    def _project_id(arguments: dict, project: dict) -> str:
        value = arguments.get("id")
        if type(value) is not str or not _in_project(project, value):
            raise ValueError("id is a document of this project (see list_project_files)")
        return _resolve_id(value, project)

    def _run_verb(operation: str, ident: str, flags: list[str]) -> dict:
        try:
            result = run_cli(["model", operation, "--json", *flags, ident])
        except Exception as error:  # a failed invocation is a tool result
            return {"error": f"cad model {operation} could not be invoked: {error}", "id": ident}
        try:
            report = json.loads(result.stdout)
        except ValueError:
            if result.returncode == 0:
                return {"error": f"cad model {operation} printed no JSON report", "id": ident,
                        "stdout": result.stdout[-2000:]}
            return {"error": f"cad model {operation} failed (exit {result.returncode})", "id": ident,
                    "stdout": result.stdout[-2000:], "stderr": result.stderr[-2000:]}
        if isinstance(report, dict):
            report.setdefault("id", ident)
            report["exitCode"] = result.returncode
            return report
        return {"id": ident, "exitCode": result.returncode, "report": report}

    def inspect_model(arguments: dict, project: dict, app: Any) -> dict:
        ident = _project_id(arguments, project)
        ref = arguments.get("ref")
        if ref is not None and (type(ref) is not str or not ref.strip()):
            raise ValueError("ref is a non-empty string (e.g. 'hand/finger.2' or 'f:Face1')")
        return _run_verb("inspect", ident, [ref] if ref else [])

    def check_dfm(arguments: dict, project: dict, app: Any) -> dict:
        ident = _project_id(arguments, project)
        process = arguments.get("process")
        if type(process) is not str or process not in ("cnc", "sheet", "molding", "printing"):
            raise ValueError("process is one of cnc, sheet, molding, printing")
        flags = ["--process", process]
        material = arguments.get("material")
        if material is not None:
            if type(material) is not str or not material.strip():
                raise ValueError("material is a non-empty string")
            flags += ["--material", material]
        return _run_verb("dfm", ident, flags)

    def check_interference(arguments: dict, project: dict, app: Any) -> dict:
        ident = _project_id(arguments, project)
        flags: list[str] = []
        poses = arguments.get("poses")
        if poses is not None:
            if type(poses) is not list or not all(type(p) is str and p.strip() for p in poses):
                raise ValueError("poses is a list of pose names or joint JSON strings")
            for pose in poses:
                flags += ["--pose", pose]
        fits = arguments.get("fits")
        if fits is not None:
            if type(fits) is not list or not all(type(f) is list and len(f) == 2
                                                 and all(type(x) is str and x.strip() for x in f) for f in fits):
                raise ValueError("fits is a list of [part A, part B] name pairs")
            for pair in fits:
                flags += ["--fit", pair[0], pair[1]]
        return _run_verb("interference", ident, flags)

    def joint_ranges(arguments: dict, project: dict, app: Any) -> dict:
        ident = _project_id(arguments, project)
        flags: list[str] = []
        joint = arguments.get("joint")
        if joint is not None:
            if type(joint) is not str or not joint.strip():
                raise ValueError("joint is a non-empty string")
            flags += ["--joint", joint]
        for key, flag in (("step", "--step"), ("clearance", "--clearance")):
            value = arguments.get(key)
            if value is not None:
                if type(value) not in (int, float) or isinstance(value, bool) or value <= 0:
                    raise ValueError(f"{key} is a positive number")
                flags += [flag, str(value)]
        return _run_verb("ranges", ident, flags)

    def solve_model(arguments: dict, project: dict, app: Any) -> dict:
        ident = _project_id(arguments, project)
        flags: list[str] = []
        study = arguments.get("study")
        if study is not None:
            if type(study) is not str or not study.strip():
                raise ValueError("study is a JSON string (fixed faces, loads, material)")
            try:
                json.loads(study)
            except ValueError:
                raise ValueError("study is valid JSON") from None
            out_dir = _require_store().root / "solves" / project["id"]
            out_dir.mkdir(parents=True, exist_ok=True)
            flags += ["--study", study, "--out", str(out_dir)]
        return _run_verb("solve", ident, flags)

    registry.register("inspect_model",
                      "Inspect what a built document of this project holds (parts, bounds, volume, "
                      "materials, joints, parameters, build closure); with ref, one part or element. "
                      "Use it to verify what a build actually produced before answering.",
                      {"type": "object", "properties": {"id": {"type": "string"}, "ref": {"type": "string"}},
                       "required": ["id"], "additionalProperties": False}, inspect_model)
    registry.register("check_dfm",
                      "Check a built document can be made for a process (cnc, sheet, molding or "
                      "printing) against cited manufacturability rules. Returns findings; fix "
                      "errors the design caused.",
                      {"type": "object",
                       "properties": {"id": {"type": "string"},
                                      "process": {"type": "string", "enum": ["cnc", "sheet", "molding", "printing"]},
                                      "material": {"type": "string"}},
                       "required": ["id", "process"], "additionalProperties": False}, check_dfm)
    registry.register("check_interference",
                      "Which parts of a built document share volume, as built and at the given "
                      "poses. Named fits are reported apart; use it to catch colliding parts.",
                      {"type": "object",
                       "properties": {"id": {"type": "string"},
                                      "poses": {"type": "array", "items": {"type": "string"}},
                                      "fits": {"type": "array", "items": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2}}},
                       "required": ["id"], "additionalProperties": False}, check_interference)
    registry.register("joint_ranges",
                      "Find each joint's stops from the geometry (where its parts first meet "
                      "another part). Use it to check a mechanism's travel.",
                      {"type": "object",
                       "properties": {"id": {"type": "string"}, "joint": {"type": "string"},
                                      "step": {"type": "number"}, "clearance": {"type": "number"}},
                       "required": ["id"], "additionalProperties": False}, joint_ranges)
    registry.register("solve_model",
                      "Linear static stress study of a part or bonded assembly. Without study, "
                      "lists the parts, touching pairs and faces a study can name. With study "
                      "(a JSON string: fixed faces, loads, material), runs the solve and "
                      "returns its results (peak stress, safety factor).",
                      {"type": "object", "properties": {"id": {"type": "string"}, "study": {"type": "string"}},
                       "required": ["id"], "additionalProperties": False}, solve_model)

    registry.register("export_document",
                      "Start an export job for a document of this project (the browser downloads it from "
                      "/api/v1/exports). Returns the job id and state.",
                      {"type": "object", "properties": {"id": {"type": "string"},
                       "format": {"type": "string"}}, "required": ["id", "format"],
                       "additionalProperties": False}, export_document)
    return registry


# --- agent loop ---------------------------------------------------------------

def _to_wire(message: dict) -> dict:
    """A stored message as a chat-completions message. A user message with
    ``attachments`` becomes multipart content: the text first (omitted when
    empty), then one part per attachment -- an image as an ``image_url``
    data URL (re-normalized to JPEG at wire time, so legacy attachments
    stored before upload normalization still decode; an undecodable one is
    skipped), a text file inlined in a fenced block. The stored message is
    not mutated."""
    wire: dict[str, Any] = {"role": message["role"], "content": message["content"]}
    attachments = message.get("attachments")
    if attachments:
        parts: list[dict[str, Any]] = []
        if message["content"]:
            parts.append({"type": "text", "text": message["content"]})
        for attachment in attachments:
            if attachment.get("kind") == "image":
                try:
                    normalized = _normalize_image_attachment(
                        base64.b64decode(attachment["dataBase64"], validate=True))
                except (binascii.Error, ValueError, KeyError, TypeError):
                    continue  # legacy undecodable attachment: skip its image part, keep the text
                parts.append({"type": "image_url",
                              "image_url": {"url": f"data:image/jpeg;base64,{normalized}"}})
            elif attachment.get("kind") == "text":
                parts.append({"type": "text",
                              "text": f"Attached file: {attachment['name']}\n```\n{attachment['text']}\n```"})
        wire["content"] = parts
    if message.get("toolCalls"):
        wire["tool_calls"] = message["toolCalls"]
    if message.get("toolCallId"):
        wire["tool_call_id"] = message["toolCallId"]
    return wire


def strip_internal_fields(value: Any) -> Any:
    """``value`` with internal ``view``/``token`` keys removed (recursively).

    Tool results carry a ``view`` URL with a token (``run_model``); that URL
    is for the server/client navigation by ``id``, never for storage or for
    display. The client still navigates via ``id``.
    """
    if type(value) is dict:
        return {key: strip_internal_fields(item) for key, item in value.items()
                if key not in ("view", "token")}
    if type(value) is list:
        return [strip_internal_fields(item) for item in value]
    return value


class AgentLoop:
    """chat -> LLM -> tools -> loop, persisted through the store. At most ``max_steps`` tool rounds."""

    def __init__(self, store: AgentStore, client: ChatCompletionsClient, registry: ToolRegistry,
                 *, max_steps: int = MAX_STEPS) -> None:
        self.store = store
        self.client = client
        self.registry = registry
        self.max_steps = max_steps

    def run(self, chat_id: str, app: Any) -> dict:
        """Run the loop for ``chat_id`` (its last user message is already stored)."""
        for _event in self.stream(chat_id, app):
            pass
        return self.store.get_chat(chat_id)

    def stream(self, chat_id: str, app: Any):
        """Drive the loop for ``chat_id``, yielding one event per step:

        ``assistant`` ``{"id", "content"}`` after a model reply with content;
        ``tool_call`` ``{"id", "name"}`` when a tool starts; ``tool_result``
        ``{"id", "name", "result"}`` after it finishes (``view``/``token``
        stripped). ``run`` drains this; the SSE route relays it. The caller
        appends the user message and emits ``accepted`` first."""
        chat = self.store.get_chat(chat_id)
        project = self.store.get_project(chat["projectId"])
        for _ in range(self.max_steps):
            history = [{"role": "system", "content": SYSTEM_PROMPT}] + \
                      [_to_wire(message) for message in chat["messages"]]
            reply = self.client.chat(history, self.registry.definitions())
            tool_calls = reply.get("tool_calls") or []
            content = reply.get("content") or ""
            if not tool_calls:
                if content:
                    stored = self.store.append_message(chat_id, "assistant", content)
                    yield {"type": "assistant", "id": stored["id"], "content": content}
                break
            stored = self.store.append_message(chat_id, "assistant", content, toolCalls=tool_calls)
            if content:
                yield {"type": "assistant", "id": stored["id"], "content": content}
            for call in tool_calls:
                call_id = call.get("id", "")
                name = call.get("function", {}).get("name", "")
                yield {"type": "tool_call", "id": call_id, "name": name}
                try:
                    arguments = json.loads(call.get("function", {}).get("arguments") or "{}")
                except ValueError:
                    arguments = {}
                if name == "ask_questions":
                    # Pause: validate, persist the pending questions on the
                    # chat, and stop. The answer endpoint appends the tool
                    # result and re-enters the loop from the stored history.
                    try:
                        questions = validate_questions(arguments)
                    except ValueError as error:
                        result = {"error": str(error)}
                        self.store.append_message(chat_id, "tool", json.dumps(result), toolCallId=call_id, toolName=name)
                        yield {"type": "tool_result", "id": call_id, "name": name, "result": result}
                        continue
                    self.store.set_pending(chat_id, {"toolCallId": call_id, "questions": questions})
                    yield {"type": "questions", "id": call_id, "name": name, "questions": questions}
                    return
                raw_result = self.registry.execute(name, arguments, project, app)
                attachment = None
                try:
                    result = strip_internal_fields(json.loads(raw_result))
                    if isinstance(result, dict) and isinstance(result.get("screenshot"), str):
                        # A screenshot: keep the picture out of the stored JSON
                        # (it would duplicate the attachment) and hand it to
                        # the next round as an image_url part via _to_wire.
                        raw_image = base64.b64decode(result.pop("screenshot"), validate=True)
                        try:
                            attachment = {"name": f"{result.get('id', 'screenshot')}.png", "kind": "image",
                                          "mime": "image/jpeg",
                                          "dataBase64": _normalize_image_attachment(raw_image)}
                        except ValueError:
                            attachment = None  # undecodable render: keep the metadata, drop the picture
                    stored_result = json.dumps(result, ensure_ascii=False)
                except (ValueError, binascii.Error):
                    result, stored_result = raw_result, raw_result
                    attachment = None
                self.store.append_message(chat_id, "tool", stored_result, toolCallId=call_id, toolName=name,
                                          **({"attachments": [attachment]} if attachment else {}))
                yield {"type": "tool_result", "id": call_id, "name": name, "result": result,
                       **({"attachment": attachment} if attachment else {})}
            chat = self.store.get_chat(chat_id)
            project = self.store.get_project(chat["projectId"])  # write tools may have registered files
        else:
            self.store.append_message(chat_id, "assistant", "Stopped after the maximum number of tool rounds.")

