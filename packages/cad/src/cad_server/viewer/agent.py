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


def build_tool_registry(store: Any = None, *, runner: Callable[[Path], RunResult] | None = None) -> ToolRegistry:
    """Project-scoped tools. ``store`` is needed by the write tools (script
    directory + registering built documents); read-only tools work without
    it. ``runner`` builds a script (default: subprocess ``cad run``)."""
    registry = ToolRegistry()
    run_script = runner or _subprocess_runner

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
    registry.register("run_model",
                      "Build a script from this project's script directory with `cad run`. Returns the "
                      "document id and view URL on success, or the build error to fix.",
                      {"type": "object", "properties": {"file": {"type": "string"}}, "required": ["file"],
                       "additionalProperties": False}, run_model)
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
                raw_result = self.registry.execute(name, arguments, project, app)
                try:
                    result = strip_internal_fields(json.loads(raw_result))
                    stored_result = json.dumps(result, ensure_ascii=False)
                except ValueError:
                    result, stored_result = raw_result, raw_result
                self.store.append_message(chat_id, "tool", stored_result, toolCallId=call_id, toolName=name)
                yield {"type": "tool_result", "id": call_id, "name": name, "result": result}
            chat = self.store.get_chat(chat_id)
            project = self.store.get_project(chat["projectId"])  # write tools may have registered files
        else:
            self.store.append_message(chat_id, "assistant", "Stopped after the maximum number of tool rounds.")

