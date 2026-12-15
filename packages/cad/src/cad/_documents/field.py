"""A GSL model's field, made by omega's ``gsl`` and kept: what ``Gsl`` (``gsl``) makes of a model for a page.

A GSL model is drawn as its field, the page marching it. The ``field`` piece is what the page marches it with, the
shader library omega's ``gsl`` writes of the model, as JSON: ``{"schema", "key", "target", "code", "entry",
"uniformBlock", "blockBytes", "uniforms", "sliders", "textures", "bodies", "region", "bounds", "boundsFrom",
"timed"}``: ``bodies`` each of the model's returns by a short name, ``region`` its ``@scene`` box and ``bounds`` the
box the page frames: the returns' own ``.box``, declared or inferred by gsl (``boundsFrom: "box"``; one with no
extent frames nothing), else null and the ``@scene`` box (``"scene"``): what the model itself says, never what an
evaluation of its field finds. ``code`` is a GLSL ES 3.00 library with no entry point, ``entry`` naming its
functions: ``field`` and ``march``, and where the model gives its bodies a look of their own, ``color`` (an sRGB
colour of a point and a body, alpha 0 for a body with none) and ``material`` (omega's material record, ``present`` 0
for none); ``uniforms`` and ``sliders`` say where each value sits in the block, so a slider moves by writing one
number, with no request; each of ``textures`` is a ``texture`` piece, read as raw texels by its ``name``.
``schema`` is ``SCHEMA``, the payload's version, which the page reads.

**Made in a process of its own.** The shader library is written by ``cad.omega._shader``, always in a process of its
own: the Python of the environment that holds the omega integration (``cad._envs.integration_env``: this one's where
it carries omega-core, a checkout's; else ``cad[omega]``'s, made on first need). The process that asks imports
neither omega_core nor a CAD kernel. A process that has not answered in ``TIMEOUT`` seconds is stopped with
everything it started (its own session, so gsl with it; on Windows its tree), so a model gsl never finishes costs its
time and no more. What it wrote is kept on disk under cad's cache (``omega/fields/<key>/``: ``payload.json`` and
each texture's file), so the next asking answers the same bytes without asking gsl again; the ``FIELDS_KEPT`` used
last are kept (``cad cache clean`` removes them with the meshes, ``omega/``). ``key`` is the model's bytes, the
bytes of the files it reads (``cad.omega._mesh.made_of``), the ``gsl`` that writes it (``version``) and this code's.

**Whose job.** A field is made as every piece a page reads is: by the one job of the document's version
(``cad._viewer.making``), which ``Gsl.make`` is the work of. Where gsl cannot run on this computer at all
(``Unavailable``: no omega-core for this platform, or its environment not made) the job fails in those words, for
``UNAVAILABLE_SECONDS``, before gsl is looked for again.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any

__all__ = ["AGAIN", "FIELDS_KEPT", "SCHEMA", "TIMEOUT", "UNAVAILABLE_SECONDS", "Unavailable", "folder", "gsl", "hint",
           "keep", "kept", "key", "shader", "texture", "textures", "version"]

#: The payload's version, which the page reads (``fieldScene.js``'s ``FIELD_SCHEMA_VERSION``).
SCHEMA = 1
#: What a kept field is keyed with besides its inputs: raised when what is asked of gsl, or what is kept, changes.
_KEPT = 8
#: The longest gsl may take to write one field (s).
TIMEOUT = 300.0
#: How many fields cad's cache keeps, the least recently used removed past them (``cad cache clean`` removes all).
FIELDS_KEPT = 64

# How long (s) a gsl that cannot run here (``Unavailable``) is said as such before it is looked for again.
UNAVAILABLE_SECONDS = 60.0
# How many times a job writes the field again of a model that moved while gsl wrote it.
AGAIN = 3
# Which gsl writes the fields (``gsl``), once asked.
_gsl: str | None = None
_gsl_lock = threading.Lock()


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


def gsl() -> str:
    """``version``, asked once in this process."""
    global _gsl
    with _gsl_lock:
        if _gsl is None:
            _gsl = version()
        return _gsl


def hint(error: str) -> str:
    """What to do about a model gsl wrote no field of, by its words. gsl compiled the model but could not write its
    GPU shader (its own WGSL to GLSL step) is gsl's fault, not the model's: the commands on its mesh still work."""
    if "WGSL to GLSL" in error:
        return ("the model compiles, but gsl could not write the viewer's shader of it: a fault in gsl, not in the "
                "model. `cad inspect FILE` and `cad snapshot FILE OUT.png` still work; report it to omega-core")
    return "fix the model as gsl says: `cad run gsl compile -t ast --no-meta -o - FILE` names the line"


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
    """The field's payload as a page reads it (JSON, UTF-8), as kept under ``field_key``; None where none is."""
    from cad.omega._mesh import _touched

    try:
        body = (folder(field_key) / "payload.json").read_bytes()
    except OSError:
        return None
    _touched(folder(field_key))
    return body


def textures(payload: bytes) -> frozenset[str]:
    """The names of the textures a kept payload reads."""
    try:
        return frozenset(str(texture["name"]) for texture in json.loads(payload)["textures"])
    except (ValueError, KeyError, TypeError):
        return frozenset()


def texture(field_key: str, name: str) -> bytes | None:
    """The texels of the texture ``name`` of the field kept under ``field_key``, or None: one the kept payload
    names, in its key's folder, and nothing else (no other file there, no path)."""
    body = kept(field_key) if name else None
    if body is None or name not in textures(body):
        return None
    where = folder(field_key)
    found = where / name
    try:
        return found.read_bytes() if found.parent == where and found.is_file() else None
    except OSError:
        return None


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
