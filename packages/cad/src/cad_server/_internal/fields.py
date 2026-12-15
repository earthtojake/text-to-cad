"""A GSL model's field, made for the page with omega's ``gsl`` and kept by what it is made of: what the viewer's
``field`` route answers (``cad_server.viewer.fields``).

The shader library is written by ``cad.omega._shader``, always in a process of its own: this environment's Python
where it holds omega-core (a checkout's), else the Python of ``cad[omega]``'s environment, made on first need. A
process that has not answered in ``TIMEOUT`` seconds is stopped with everything it started (its own session, so
gsl with it; on Windows its tree), so a model gsl never finishes costs its time and no more. What it wrote is kept on
disk under cad's cache (``omega/fields/<key>/``: ``payload.json`` and each texture's file), so the engine's next
start answers the same bytes without asking gsl again; the ``FIELDS_KEPT`` used last are kept. ``key`` is the
model's bytes, the bytes of the files it reads (``cad.omega._mesh.made_of``), the ``gsl`` that writes it
(``version``) and this code's; a refusal is kept in memory alone, by the route.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path
from typing import Any

__all__ = ["FIELDS_KEPT", "SCHEMA", "TIMEOUT", "Unavailable", "folder", "keep", "kept", "key", "shader", "version"]

#: The payload's version, which the page reads (``fieldScene.js``'s ``FIELD_SCHEMA_VERSION``).
SCHEMA = 1
#: What a kept field is keyed with besides its inputs: raised when what is asked of gsl, or what is kept, changes.
_KEPT = 8
#: The longest gsl may take to write one field (s).
TIMEOUT = 300.0
#: How many fields cad's cache keeps, the least recently used removed past them (``cad cache clean`` removes all).
FIELDS_KEPT = 64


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
    from cad.engine.places import cache_dir

    return cache_dir() / "omega" / "fields" / field_key


def _python() -> str:
    """The Python that runs ``cad.omega._shader``: this one where it holds omega-core, else ``cad[omega]``'s."""
    from cad_server._internal import integration_env

    try:
        return integration_env.environment("omega", lambda _line: None, engine=False)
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
