"""A GSL model's field, as the viewer's page draws it: ``GET /api/documents/<id>/field`` and
``GET /api/documents/<id>/field/textures/<name>`` (``CadApp._document_routes``).

A GSL model is drawn as its field, the page marching it: ``field`` is what the page marches it with, the shader
library omega's ``gsl`` writes of the model, as JSON: ``{"schema", "key", "target", "code", "entry",
"uniformBlock", "blockBytes", "uniforms", "sliders", "textures", "bodies", "region", "bounds", "boundsFrom",
"timed"}``: ``bodies`` each of the model's returns by a short name, ``region`` its ``@scene`` box and ``bounds`` the
box the page frames: the returns' own ``.box``, declared or inferred by gsl (``boundsFrom: "box"``; one with no
extent frames nothing), else null and the ``@scene`` box (``"scene"``): what the model itself says, never what an
evaluation of its field finds. ``code`` is a GLSL ES 3.00 library with no entry point, ``entry`` naming its
functions: ``field`` and ``march``, and where the model gives its bodies a look of their own, ``color`` (an sRGB
colour of a point and a body, alpha 0 for a body with none) and ``material`` (omega's material record, ``present`` 0
for none); ``uniforms`` and ``sliders`` say where each value sits in the block, so a slider moves by writing one
number, with no request; each of ``textures`` is read as raw texels from the route beside this one, by its ``name``.
``schema`` is ``SCHEMA``, the payload's version, which the page reads.

**Made in a process of its own.** The shader library is written by ``cad.omega._shader``, always in a process of its
own: the Python of the environment that holds the omega integration (``cad._envs.integration_env``: this one's where
it carries omega-core, a checkout's; else ``cad[omega]``'s, made on first need). The viewer's own process imports
neither omega_core nor a CAD kernel. A process that has not answered in ``TIMEOUT`` seconds is stopped with
everything it started (its own session, so gsl with it; on Windows its tree), so a model gsl never finishes costs its
time and no more. What it wrote is kept on disk under cad's cache (``omega/fields/<key>/``: ``payload.json`` and
each texture's file), so the viewer's next start answers the same bytes without asking gsl again; the
``FIELDS_KEPT`` used last are kept (``cad cache clean`` removes them with the meshes, ``omega/``). ``key`` is the
model's bytes, the bytes of the files it reads (``cad.omega._mesh.made_of``), the ``gsl`` that writes it
(``version``) and this code's.

**Off the request** (``FieldAnswers``). One piece of work per model at a time (every request for that model joins
it): a request waits on it as long as ``hold_seconds``, then answers 202 ``{"state": "compiling", "retryMs"}`` and
is asked again; neither gsl nor the reading of the model's files runs on a request's thread. gsl writes ``COMPILES``
fields at once, the rest waiting their turn (a refusal, kept until the model changes: a 400 in gsl's words). Where
gsl cannot run on this computer at all (``Unavailable``: no omega-core for this platform, or its environment not
made) every model is answered 503 ``gsl_unavailable`` in those words, for ``UNAVAILABLE_SECONDS``, before gsl is
looked for again.

The work reads the model's files, and reads them again once gsl has written the field: where they moved meanwhile,
what gsl wrote may be of either, so it is written again, of the files as they are then. A request is answered by
the key it was last worked out as without reading the files again only while every file's stat (inode, size,
``mtime_ns``, ``ctime_ns``) is the same and was already ``SETTLED`` seconds old when they were read: a file written
again within one tick of its clock, at the same size, keeps its stat, so a stat that recent says nothing and the
bytes are read again (as git treats a racily clean file). The last ``HELD`` answers are kept in memory by key, a
refusal among them. Each 200 carries ``etag: "<key>"``; a request naming it (``If-None-Match``) is answered 304. A
texture is read only by a name the kept payload gives, from the folder of the key the model was last worked out as.

It is a route of the local viewer's alone: the hosted service keeps no GSL model (``cad._share.sharing.KINDS``).
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any

__all__ = ["COMPILES", "FIELDS_KEPT", "HELD", "HOLD_SECONDS", "SCHEMA", "SETTLED", "TIMEOUT", "UNAVAILABLE_SECONDS",
           "FieldAnswers", "Unavailable", "folder", "keep", "kept", "key", "shader", "version"]

#: The payload's version, which the page reads (``fieldScene.js``'s ``FIELD_SCHEMA_VERSION``).
SCHEMA = 1
#: What a kept field is keyed with besides its inputs: raised when what is asked of gsl, or what is kept, changes.
_KEPT = 8
#: The longest gsl may take to write one field (s).
TIMEOUT = 300.0
#: How many fields cad's cache keeps, the least recently used removed past them (``cad cache clean`` removes all).
FIELDS_KEPT = 64

# How long a request waits on a field before it answers 202.
HOLD_SECONDS = 2.0
# Answers kept in memory, by key: a large model's shader is a few hundred kilobytes.
HELD = 12
# How old (s) a file's stat must be, when it was read, for the same stat to stand for the same bytes after.
SETTLED = 2.0
# How many fields gsl writes at once: a model saved again and again, or many open at once, queue for these, each
# read again as it is once its turn comes, so what waited is never written of a version since replaced.
COMPILES = 2
# How long (s) a gsl that cannot run here (``Unavailable``) is answered as such without being asked again.
UNAVAILABLE_SECONDS = 60.0
# How many times the work writes the field again of a model that moved while gsl wrote it, before a request
# is asked to try again.
_AGAIN = 3


# --- the field, made by gsl and kept -------------------------------------------------------------------------


class Unavailable(RuntimeError):
    """gsl cannot run on this computer: the environment of ``cad[omega]`` was not made (no omega-core wheel for this
    platform, or uv's words), or the gsl found said nothing of itself. No model's fault."""


def key(model: Path | str, gsl: str) -> tuple[str, tuple[tuple[Any, ...], ...]]:
    """What a model's field is kept under, and the stat of each file it was read from, as it was before it was read
    (``cad.omega._mesh.made_of``): the model's bytes and those of the files it reads, the ``gsl`` that writes it
    (``version``'s words) and this code's."""
    from cad.omega._mesh import digest, made_of

    found, stamps = made_of(Path(model))
    return digest({"kept": f"field/{SCHEMA}/{_KEPT}", **found, "gsl": gsl}), stamps


def folder(field_key: str) -> Path:
    """Where the field of that key is kept."""
    from cad._state.places import cache_dir

    return cache_dir() / "omega" / "fields" / field_key


def _python() -> str:
    """The Python that runs ``cad.omega._shader``: the environment's that holds the omega integration, this one where
    it carries omega-core, else ``cad[omega]``'s, made on first need (``cad._envs.integration_env``)."""
    from cad._envs import integration_env

    try:
        return integration_env.environment("omega", lambda _line: None)
    except integration_env.Failed as error:
        raise Unavailable(str(error)) from None


def run(command: list[str], timeout: float) -> subprocess.CompletedProcess:
    """``command`` run with nothing to read, what it printed captured, in a session (on Windows a process group) of
    its own; after ``timeout`` seconds it is stopped with every process it started and ``subprocess.TimeoutExpired``
    is raised."""
    group = ({"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)} if os.name == "nt"
             else {"start_new_session": True})
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, encoding="utf-8", errors="replace", **group)
    try:
        out, err = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=False)
            else:
                os.killpg(process.pid, signal.SIGKILL)
        except (OSError, subprocess.SubprocessError):
            pass
        if process.poll() is None:
            process.kill()
        process.communicate()
        raise
    return subprocess.CompletedProcess(command, process.returncode, out, err)


def version() -> str:
    """Which ``gsl`` writes the field (``cad.omega._shader.version``), asked where omega-core is. ``Unavailable``
    where there is none to ask, or it cannot say."""
    try:
        done = run([_python(), "-P", "-m", "cad.omega._shader", "--version"], 60.0)
    except subprocess.TimeoutExpired:
        raise Unavailable("gsl did not say its version in 60 s") from None
    if done.returncode != 0:
        raise Unavailable(done.stderr.strip() or f"gsl's version was not read (exit {done.returncode})")
    return done.stdout.strip()


def shader(model: Path, out_dir: Path, *, timeout: float = TIMEOUT) -> dict[str, Any]:
    """``cad.omega._shader.payload`` of ``model``, its textures written into ``out_dir``, in a process of its own
    (``run``). ``cad.omega._shader.ShaderRefused`` in gsl's whole words when it writes none, or when it took longer
    than ``timeout`` seconds and was stopped; ``Unavailable`` where gsl cannot run here."""
    from cad.omega._shader import ShaderRefused

    try:
        done = run([_python(), "-P", "-m", "cad.omega._shader", str(model), str(out_dir)], timeout)
    except subprocess.TimeoutExpired:
        raise ShaderRefused(f"gsl did not write the field in {timeout:g} s, so it was stopped: simplify the model, or "
                            "ask gsl what takes the time (cad run gsl render)") from None
    if done.returncode != 0:
        raise ShaderRefused(done.stderr.strip() or f"gsl's shader exited {done.returncode}")
    return json.loads(done.stdout.strip().splitlines()[-1])


def kept(field_key: str) -> bytes | None:
    """The field's payload as the route answers it (JSON, UTF-8), as kept under ``field_key``; None where none is."""
    from cad.omega._mesh import _touched

    try:
        body = (folder(field_key) / "payload.json").read_bytes()
    except OSError:
        return None
    _touched(folder(field_key))
    return body


def keep(model: Path, inputs: tuple[str, tuple], gsl: str, write=None) -> bytes | None:
    """Write the field and textures together, publishing them only if their inputs held through compilation.
    None means the model moved while gsl was reading it; the caller can ask again with its new key."""
    from cad.omega._mesh import bound
    from cad.omega._shader import ShaderRefused

    field_key, _stamps = inputs
    target = folder(field_key)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Stage outside fields/: another writer's LRU pass must never remove an in-progress compilation.
    with tempfile.TemporaryDirectory(dir=target.parent.parent) as temporary:
        staged = Path(temporary) / "field"
        staged.mkdir()
        try:
            found = (write or shader)(model, staged)
        except ShaderRefused:
            if key(model, gsl) != inputs:
                return None
            raise
        if key(model, gsl) != inputs:
            return None
        textures = [{k: v for k, v in texture.items() if k != "file"} | {"name": texture["file"]}
                    for texture in found.get("textures") or ()]
        body = json.dumps({"schema": SCHEMA, "key": field_key, **{k: v for k, v in found.items() if k != "textures"},
                           "textures": textures}, separators=(",", ":")).encode("utf-8")
        (staged / "payload.json").write_bytes(body)
        try:
            staged.rename(target)
        except OSError:
            # Another model with identical inputs can finish first. Use its complete field and textures.
            winner = kept(field_key)
            if winner is None:
                raise
            return winner
    bound([entry for entry in target.parent.iterdir() if entry.is_dir()], FIELDS_KEPT,
          lambda old: shutil.rmtree(old) if old != target else None)
    return body


# --- the route's answers, made off the request --------------------------------------------------------------


class _Work:
    __slots__ = ("done", "status", "body", "key", "sealed")

    def __init__(self) -> None:
        self.done = threading.Event()
        self.status = 500
        self.body: Any = {"error": "the field's work stopped before it finished"}
        self.key = ""
        # Set once the work has read the model for the last time: a request after that starts the next work.
        self.sealed = False


class _Known:
    """What a model was last worked out as: its key, each file's stat, and when they were read (``time.time_ns``)."""

    __slots__ = ("key", "stamps", "read_ns")

    def __init__(self, key: str, stamps: tuple, read_ns: int) -> None:
        self.key, self.stamps, self.read_ns = key, stamps, read_ns


def _stamps(stamps: tuple) -> tuple:
    """The stat of each file ``stamps`` names, as it is now, in the same shape (``cad.omega._mesh.made_of``)."""
    from cad.omega._mesh import _stamp

    return tuple(_stamp(Path(stamp[0])) for stamp in stamps)


class FieldAnswers:
    """The field route's work, off the request, and the answers it made (see the module)."""

    def __init__(self, *, hold_seconds: float = HOLD_SECONDS, retry_ms: int = 0, on_crash=None, shader=None,
                 version=None) -> None:
        self.hold_seconds = hold_seconds
        self.retry_ms = retry_ms
        self._on_crash = on_crash
        # ``shader`` and ``version`` stand in for gsl's in a test; the viewer's are this module's ``shader`` and
        # ``version``.
        self._shader = shader
        self._version = version
        self._gsl: str | None = None
        self._lock = threading.Lock()
        self._work: dict[str, _Work] = {}
        self._held: OrderedDict[str, _Work] = OrderedDict()
        self._keys: dict[str, _Known] = {}
        self._slots = threading.BoundedSemaphore(COMPILES)
        # gsl's refusal to run here, and until when (``time.monotonic``) it stands for every model.
        self._unavailable: tuple[float, dict] | None = None

    @staticmethod
    def _model(path) -> str | None:
        """The ``.gsl`` at ``path`` (absolute: a document's file), or None where none is there; ``ValueError`` for a
        file of another kind."""
        if not path:
            raise ValueError("a field is a .gsl's")
        candidate = os.path.abspath(str(path))
        if not candidate.lower().endswith(".gsl"):
            raise ValueError(f"a field is a .gsl's; {os.path.basename(candidate)} is not one")
        return candidate if os.path.isfile(candidate) else None

    def _known(self, path: str, *, settled: bool = True) -> str | None:
        """The key the model was last worked out as, where every file it was read from has the stat it had then
        (and, with ``settled``, had held it ``SETTLED`` seconds when it was read); else None. Stats alone."""
        with self._lock:
            known = self._keys.get(path)
        if known is None or _stamps(known.stamps) != known.stamps:
            return None
        if settled:
            newest = max((max(stamp[3], stamp[4]) for stamp in known.stamps if len(stamp) > 1), default=0)
            if newest > known.read_ns - int(SETTLED * 1e9):
                return None
        return known.key

    def response(self, path, *, if_none_match: str = "") -> tuple[int, Any, str]:
        """``(status, body, key)`` of the model at ``path``: the field's payload (JSON's bytes) at 200, 304 for the
        key the client named, 202 while it is made, or a JSON error dict."""
        candidate = self._model(path)
        if candidate is None:
            return 404, {"error": "the model is gone"}, ""
        with self._lock:
            unavailable = self._unavailable
        if unavailable is not None and time.monotonic() < unavailable[0]:
            return 503, unavailable[1], ""
        field_key = self._known(candidate)
        if field_key and if_none_match and if_none_match.strip() in (f'"{field_key}"', f'W/"{field_key}"'):
            return 304, b"", field_key
        with self._lock:
            held = self._held.get(field_key) if field_key else None
            if held is not None:
                self._held.move_to_end(field_key)
                return held.status, held.body, field_key
            work = self._work.get(candidate)
            if work is None or work.sealed:
                work = self._work[candidate] = _Work()
                threading.Thread(target=self._make, args=(work, candidate), name="cad-field", daemon=True).start()
        if not work.done.wait(self.hold_seconds):
            return 202, {"state": "compiling", "retryMs": self.retry_ms}, field_key or ""
        if work.status == 200 and if_none_match and if_none_match.strip() in (f'"{work.key}"', f'W/"{work.key}"'):
            return 304, b"", work.key
        return work.status, work.body, work.key

    def texture(self, path, name: str) -> str | None:
        """The file of the texture ``name`` of this model's field as it was last worked out, or None: one the kept
        payload names, in its key's folder, and nothing else (no other file there, no path)."""
        candidate = self._model(path)
        field_key = self._known(candidate, settled=False) if candidate is not None and name else None
        if not field_key:
            return None
        try:
            where = folder(field_key)
            named = {texture.get("name") for texture in json.loads((where / "payload.json").read_bytes())["textures"]}
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if name not in named:
            return None
        found = where / name
        return str(found) if found.parent == where and found.is_file() else None

    def _keyed(self, model: Path) -> tuple[str, tuple]:
        """The model's key, its files read now, and kept as the one it was last worked out as."""
        if self._gsl is None:
            self._gsl = (self._version or version)()
        read_ns = time.time_ns()
        field_key, stamps = key(model, self._gsl)
        with self._lock:
            self._keys[str(model)] = _Known(field_key, stamps, read_ns)
        return field_key, stamps

    def _answer(self, field_key: str) -> tuple[int, Any] | None:
        """What is known of ``field_key`` without gsl: held in memory, or kept on disk; else None."""
        with self._lock:
            held = self._held.get(field_key)
        if held is not None:
            return held.status, held.body
        body = kept(field_key)
        return None if body is None else (200, body)

    def _make(self, work: _Work, path: str) -> None:
        from cad.omega._shader import ShaderRefused

        model = Path(path)
        holds = True
        try:
            for _again in range(_AGAIN):
                inputs = self._keyed(model)
                field_key = inputs[0]
                answer = self._answer(field_key)
                if answer is None:
                    with self._slots:
                        # What waited for its turn is written of the model as it is now.
                        inputs = self._keyed(model)
                        field_key = inputs[0]
                        answer = self._answer(field_key)
                        if answer is None:
                            assert self._gsl is not None
                            try:
                                body = keep(model, inputs, self._gsl, self._shader)
                            except ShaderRefused as error:
                                answer = 400, {"error": str(error)}
                            else:
                                if body is None:
                                    continue
                                answer = 200, body
                work.status, work.body = answer
                work.key = field_key
                break
            else:
                # Even the last compile raced a save. Let the next request try the settled input.
                work.status, work.body = 202, {"state": "compiling", "retryMs": self.retry_ms}
        except Unavailable as error:
            # Not the model's: gsl cannot run on this computer. Said as it is, for every model, a while.
            holds = False
            work.status, work.body = 503, {
                "error": str(error), "code": "gsl_unavailable",
                "hint": "this is not the model's fault: gsl (cad[omega]) cannot run here, as the error says"}
            with self._lock:
                self._unavailable = time.monotonic() + UNAVAILABLE_SECONDS, work.body
        except Exception as error:  # noqa: BLE001 - answered as the API's funnel answers a route's bug
            holds = False
            if self._on_crash is not None:
                self._on_crash(error)
            work.status, work.body = 400, {"error": str(error) or type(error).__name__}
        finally:
            with self._lock:
                work.sealed = True
                if self._work.get(path) is work:
                    self._work.pop(path)
                if holds and work.key:
                    self._held[work.key] = work
                    while len(self._held) > HELD:
                        self._held.popitem(last=False)
            work.done.set()
