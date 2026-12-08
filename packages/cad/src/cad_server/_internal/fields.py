"""A GSL model's field, made for the page with omega's ``gsl`` and kept by what it is made of: what the viewer's
``field`` route answers (``cad_server.viewer.fields``).

The shader library is written by ``cad.omega._shader``, run here where this environment holds omega-core (a
checkout's), else with the Python of ``cad[omega]``'s environment, made on first need. What it wrote is kept on
disk under cad's cache (``omega/fields/<key>/``: ``payload.json`` and each texture's file), so the engine's next
start answers the same bytes without asking gsl again. ``key`` is the model's bytes, the bytes of the files it
reads (``cad.omega._mesh.made_of``), the ``gsl`` that writes it (``version``) and this code's; a refusal is kept
in memory alone, by the route.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from cad._internal.atomic_replace import replace_atomic

__all__ = ["SCHEMA", "folder", "keep", "kept", "key", "shader", "version"]

#: The payload's version, which the page reads (``fieldScene.js``'s ``FIELD_SCHEMA_VERSION``).
SCHEMA = 1
#: What a kept field is keyed with besides its inputs: raised when what is asked of gsl, or what is kept, changes.
_KEPT = 2
_TIMEOUT = 300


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


def version() -> str:
    """Which ``gsl`` writes the field (``cad.omega._shader.version``), asked where omega-core is.
    ``cad.omega._shader.ShaderRefused`` where it cannot say."""
    from cad.omega._shader import ShaderRefused
    from cad_server._internal import integration_env

    if integration_env.carries("omega"):
        from cad.omega._program import OmegaMissingError
        from cad.omega._shader import version as asked

        try:
            return asked()
        except OmegaMissingError as error:
            raise ShaderRefused(str(error)) from None
    python = integration_env.environment("omega", lambda _line: None, engine=False)
    done = subprocess.run([python, "-P", "-m", "cad.omega._shader", "--version"], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise ShaderRefused(done.stderr.strip() or f"gsl's version was not read (exit {done.returncode})")
    return done.stdout.strip()


def shader(model: Path, out_dir: Path) -> dict[str, Any]:
    """``cad.omega._shader.payload`` where omega-core is: in this process, or in ``cad[omega]``'s environment.
    ``cad.omega._shader.ShaderRefused`` in gsl's words when it writes none."""
    from cad.omega._shader import ShaderRefused
    from cad_server._internal import integration_env

    if integration_env.carries("omega"):
        from cad.omega._program import OmegaMissingError
        from cad.omega._shader import payload

        try:
            return payload(model, out_dir)
        except OmegaMissingError as error:
            raise ShaderRefused(str(error)) from None
    python = integration_env.environment("omega", lambda _line: None, engine=False)
    try:
        done = subprocess.run([python, "-P", "-m", "cad.omega._shader", str(model), str(out_dir)],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=_TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        raise ShaderRefused(f"gsl did not write the field in {_TIMEOUT} s") from None
    if done.returncode != 0:
        said = [line for line in done.stderr.splitlines() if line.strip()]
        raise ShaderRefused(said[-1] if said else f"gsl's shader exited {done.returncode}")
    return json.loads(done.stdout.strip().splitlines()[-1])


def kept(field_key: str) -> bytes | None:
    """The field's payload as the route answers it (JSON, UTF-8), as kept under ``field_key``; None where none is."""
    try:
        return (folder(field_key) / "payload.json").read_bytes()
    except OSError:
        return None


def keep(model: Path, field_key: str, write=None) -> bytes:
    """The field made now with ``write`` (``shader``, or a test's stand-in) and kept under ``field_key``: its payload
    as the route answers it. Each texture is named by its file in ``folder(field_key)``."""
    kept = folder(field_key)
    kept.mkdir(parents=True, exist_ok=True)
    found = (write or shader)(Path(model), kept)
    textures = [{key: value for key, value in texture.items() if key != "file"} | {"name": texture["file"]}
                for texture in found.get("textures") or ()]
    body = json.dumps({"schema": SCHEMA, "key": field_key, **{k: v for k, v in found.items() if k != "textures"},
                       "textures": textures}, separators=(",", ":")).encode("utf-8")
    # The record last: one that is there names textures that are.
    making = kept / "payload.json.making"
    making.write_bytes(body)
    replace_atomic(making, kept / "payload.json")
    return body
