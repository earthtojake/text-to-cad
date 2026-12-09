"""The field route's rules: ``GET /api/v1/documents/gsl/<id>/field`` and ``.../field/textures/<name>``.

A GSL model is drawn as its field, the page marching it: ``field`` is what the page marches it with, the shader
library omega's ``gsl`` writes of the model (``cad_server._internal.fields``), as JSON: ``{"schema", "key",
"target", "code", "entry", "uniformBlock", "blockBytes", "uniforms", "sliders", "textures", "bodies",
"region", "bounds", "boundsFrom", "timed"}``: ``bodies`` each of the model's returns by a short name, ``region``
its ``@scene`` box and ``bounds`` the box the page frames: the returns' own ``.box``, declared or inferred by gsl
(``boundsFrom: "box"``; one with no extent frames nothing), else null and the ``@scene`` box (``"scene"``): what
the model itself says, never what an evaluation of its field finds. ``code`` is a GLSL ES 3.00 library with no
entry point, ``entry`` naming its functions: ``field`` and ``march``, and where the model gives its bodies a look of
their own, ``color`` (an sRGB colour of a point and a body, alpha 0 for a body with none) and ``material`` (omega's material record, ``present`` 0 for none);
``uniforms`` and ``sliders`` say where each value sits in the block, so a slider moves by writing one number, with no request; each of ``textures`` is read
as raw texels from the route beside this one, by its ``name``.

It is made off the request, one piece of work per model at a time (every request for that model joins it): a
request waits on it as long as ``hold_seconds``, then answers 202 ``{"state": "compiling", "retryMs"}`` and is
asked again; neither gsl nor the reading of the model's files runs on a request's thread. gsl writes ``COMPILES``
fields at once, the rest waiting their turn, and each in a process of its own that is stopped, gsl with it, past
``fields.TIMEOUT`` (a refusal, kept until the model changes). Where gsl cannot run on this computer at all
(``fields.Unavailable``: no omega-core for this platform, or its environment not made) every model is answered 503
``gsl_unavailable`` in those words, for ``UNAVAILABLE_SECONDS``, before gsl is looked for again.

The key is what the field is made of: the model's bytes, the bytes of what it reads, and the ``gsl`` that writes it
(``fields.key``). The work reads them, and reads them again once gsl has written the field: where they moved
meanwhile, what gsl wrote may be of either, so it is written again, of the files as they are then. A request is
answered by the key it was last worked out as without reading the files again only while every file's stat
(inode, size, ``mtime_ns``, ``ctime_ns``) is the same and was already ``SETTLED`` seconds old when they were read:
a file written again within one tick of its clock, at the same size, keeps its stat, so a stat that recent says
nothing and the bytes are read again (as git treats a racily clean file). The last ``HELD`` answers are kept in
memory by key, a refusal among them (a model gsl does not compile is a 400 in gsl's words until the model
changes); what gsl wrote is kept on disk by the same key. Each 200 carries ``etag: "<key>"``; a request naming it
(``If-None-Match``) is answered 304. A texture is read only by a name the kept payload gives, from the folder of
the key the model was last worked out as.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any

from .backend import absolute_path
from .scanner import node_basename

__all__ = ["COMPILES", "HELD", "HOLD_SECONDS", "SETTLED", "UNAVAILABLE_SECONDS", "FieldAnswers"]

# How long a request waits on a field before it answers 202.
HOLD_SECONDS = 2.0
# Answers kept in memory, by key: a large model's shader is a few hundred kilobytes.
HELD = 12
# How old (s) a file's stat must be, when it was read, for the same stat to stand for the same bytes after.
SETTLED = 2.0
# How many fields gsl writes at once: a model saved again and again, or many open at once, queue for these, each
# read again as it is once its turn comes, so what waited is never written of a version since replaced.
COMPILES = 2
# How long (s) a gsl that cannot run here (``fields.Unavailable``) is answered as such without being asked again.
UNAVAILABLE_SECONDS = 60.0
# How many times the work writes the field again of a model that moved while gsl wrote it, before a request
# is asked to try again.
_AGAIN = 3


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
        # ``shader`` and ``version`` stand in for gsl's in a test; the engine's are ``fields.shader`` and
        # ``fields.version``.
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
    def _model(file_ref) -> str | None:
        """The absolute ``.gsl`` this ref names, or None for a 404; ``ValueError`` for a ref the route will not
        take."""
        if not file_ref:
            raise ValueError("a field is read from the absolute path of a .gsl")
        candidate = absolute_path(file_ref)
        if not candidate.lower().endswith(".gsl"):
            raise ValueError(f"a field is a .gsl's; {node_basename(candidate)} is not one")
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

    def response(self, file_ref, *, if_none_match: str = "") -> tuple[int, Any, str]:
        """``(status, body, key)``: the field's ``compressed.Coded`` at 200, 304 for the key the client named,
        202 while it is made, or a JSON error dict."""
        candidate = self._model(file_ref)
        if candidate is None:
            return 404, {"error": "Not found"}, ""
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

    def texture(self, file_ref, name: str) -> str | None:
        """The file of the texture ``name`` of this model's field as it was last worked out, or None: one the kept
        payload names, in its key's folder, and nothing else (no other file there, no path)."""
        from cad_server._internal.fields import folder

        candidate = self._model(file_ref)
        field_key = self._known(candidate, settled=False) if candidate is not None and name else None
        if not field_key:
            return None
        try:
            kept = folder(field_key)
            named = {texture.get("name") for texture in json.loads((kept / "payload.json").read_bytes())["textures"]}
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if name not in named:
            return None
        found = kept / name
        return str(found) if found.parent == kept and found.is_file() else None

    def _keyed(self, model: Path) -> tuple[str, tuple]:
        """The model's key, its files read now, and kept as the one it was last worked out as."""
        from cad_server._internal import fields

        if self._gsl is None:
            self._gsl = (self._version or fields.version)()
        read_ns = time.time_ns()
        field_key, stamps = fields.key(model, self._gsl)
        with self._lock:
            self._keys[str(model)] = _Known(field_key, stamps, read_ns)
        return field_key, stamps

    def _answer(self, field_key: str) -> tuple[int, Any] | None:
        """What is known of ``field_key`` without gsl: held in memory, or kept on disk; else None."""
        from cad_server._internal import fields

        from .compressed import Coded

        with self._lock:
            held = self._held.get(field_key)
        if held is not None:
            return held.status, held.body
        body = fields.kept(field_key)
        return None if body is None else (200, Coded(body))

    def _make(self, work: _Work, path: str) -> None:
        from cad.omega._shader import ShaderRefused
        from cad_server._internal import fields

        from .compressed import Coded

        model = Path(path)
        keep = True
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
                                body = fields.keep(model, inputs, self._gsl, self._shader)
                            except ShaderRefused as error:
                                answer = 400, {"error": str(error)}
                            else:
                                if body is None:
                                    continue
                                answer = 200, Coded(body)
                work.status, work.body = answer
                work.key = field_key
                break
            else:
                # Even the last compile raced a save. Let the next request try the settled input.
                work.status, work.body = 202, {"state": "compiling", "retryMs": self.retry_ms}
        except fields.Unavailable as error:
            # Not the model's: gsl cannot run on this computer. Said as it is, for every model, a while.
            keep = False
            work.status, work.body = 503, {
                "error": str(error), "code": "gsl_unavailable",
                "hint": "this is not the model's fault: gsl (cad[omega]) cannot run here, as the error says"}
            with self._lock:
                self._unavailable = time.monotonic() + UNAVAILABLE_SECONDS, work.body
        except Exception as error:  # noqa: BLE001 - answered as the GET funnel answers a route's bug
            keep = False
            if self._on_crash is not None:
                self._on_crash(error)
            work.status, work.body = 400, {"error": str(error) or type(error).__name__}
        finally:
            with self._lock:
                work.sealed = True
                if self._work.get(path) is work:
                    self._work.pop(path)
                if keep and work.key:
                    self._held[work.key] = work
                    while len(self._held) > HELD:
                        self._held.popitem(last=False)
            work.done.set()
