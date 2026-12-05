"""A GSL model's export and still: its kept mesh (``_kept``), made first by its check where the model changed since,
written or drawn as the engine writes and draws a mesh file.

``mesh`` is the kept mesh of the model as the file is now, checked first where it is not (``cad.gsl.validate``: in
this process where it holds omega-core; the ``cad`` command runs it in the omega integration's environment, made on
first need, as it runs ``cad inspect``), and refused where the check fails (``CheckFailed``) or cannot run
(``Unavailable``). The library imports nothing of the command's environments (``cad._envs``). ``export`` and ``snapshot`` hand that mesh to the engine as
``<model's stem>.glb``, so what they write and say is named for the model; a ``.glb`` destination is the kept mesh's
own bytes, which the engine does not write from another GLB.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from cad._engine.api import Drawn, Written
    from cad.results import CheckResult

__all__ = ["CheckFailed", "Unavailable", "export", "mesh", "snapshot", "staged"]


class CheckFailed(RuntimeError):
    """The model fails its check, so nothing is written of it."""


class Unavailable(RuntimeError):
    """The model's check cannot run: no omega-core here, no build of it for this platform, or its environment could not
    be made."""


def _said(log: Callable[[str], None] | None) -> Callable[[str], None]:
    return log or (lambda line: print(f"cad: {line}", file=sys.stderr, flush=True))


def _here(path: Path, _told: Callable[[str], None]) -> CheckResult:
    """The model's check run in this process, where it holds omega-core; ``Unavailable`` where it does not: a library
    process never makes an integration's environment, the ``cad`` command does (``cad inspect``)."""
    import importlib.util

    if importlib.util.find_spec("omega_core") is None:
        raise Unavailable(f"no mesh of {path.name} as it is now is kept, and this Python holds no omega-core to check "
                          f"it: cad inspect {path.name} checks it (cad[omega] made on first need), or run this with "
                          "cad run, naming cad[omega] in its header")
    from cad.gsl._check import validate

    return validate(path)


def mesh(source: str | os.PathLike, told: Callable[[str], None],
         check: Callable[[Path, Callable[[str], None]], CheckResult] | None = None) -> Path:
    """The kept mesh of the model at ``source`` as the file is now, made first by its check (``check``: in this
    process by default, the ``cad`` command's in the omega integration's environment) where none is kept or the model
    changed since, said to ``told``; ``CheckFailed`` naming the first error where it fails, ``Unavailable`` where it
    cannot run, ``ValueError`` for a file that is no ``.gsl`` or not there."""
    import cad
    from cad.gsl import SUFFIX, _kept

    path = Path(source).expanduser().resolve()
    if path.suffix.lower() != SUFFIX:
        raise ValueError(f"{Path(source).name} is no GSL model: a .gsl is")
    if not path.is_file():
        raise ValueError(f"{source}: no such file")
    found = _kept.fresh(path, cad.__version__)
    if found is not None:
        return found
    told(f"checking {path.name}: no mesh of it as it is now is kept")
    result = (check or _here)(path, told)
    if not result.ok:
        first = next((finding for finding in result.findings if finding.severity == "error"), None)
        said = f": {first.code}: {first.message}" if first is not None else ""
        raise CheckFailed(f"{path.name} fails its check, so nothing is written{said}; cad inspect {path.name} says "
                          "every finding")
    found = _kept.fresh(path, cad.__version__)
    if found is None:
        raise CheckFailed(f"{path.name} passed its check, but its mesh could not be kept in the cache "
                          f"({_kept.folder(path)})")
    return found


@contextmanager
def staged(source: str | os.PathLike, told: Callable[[str], None]) -> Iterator[Path]:
    """The kept mesh (``mesh``) as ``<model's stem>.glb`` in a folder of its own, for as long as it is used."""
    import shutil
    import tempfile

    found = mesh(source, told)
    with tempfile.TemporaryDirectory(prefix="cad-gsl-") as folder:
        glb = Path(folder) / f"{Path(source).stem}.glb"
        shutil.copyfile(found, glb)
        yield glb


def export(source: str | os.PathLike, *destinations: Any, log: Callable[[str], None] | None = None,
           daemon: bool = True, progress: Callable[[dict], None] | None = None) -> list[Written]:
    """Write the GSL model's checked mesh to each destination, its kind by its suffix: a ``.glb`` (the kept mesh's
    own bytes), an ``.stl`` or a ``.3mf`` (the engine's mesh export of it). Where no mesh of the model as it is now
    is kept, its check runs first, and a model that fails it writes nothing. ``log`` is told what runs."""
    from cad._engine import api
    from cad._engine.atomic_replace import put, unwritable
    from cad._engine.export import ExportRefused, kind_of

    if not destinations:
        raise ExportRefused("export names at least one destination")
    targets = [Path(os.fspath(destination)).expanduser().resolve() for destination in destinations]
    for target in targets:
        why = unwritable(target) if kind_of(target) in ("glb", "stl", "threemf") else \
            f"{Path(source).name} is a mesh: its export is a .glb, an .stl or a .3mf"
        if why:
            raise ExportRefused(why)
    rows: list[Written] = []
    with staged(source, _said(log)) as glb:
        for target in targets:
            if kind_of(target) == "glb":
                started = time.perf_counter()
                written, size = put(target, lambda path: path.write_bytes(glb.read_bytes()))
                rows.append(api.Written(target, "glb", size, time.perf_counter() - started, written))
            else:
                rows.extend(api.export(glb, target, log=log, daemon=daemon, progress=progress))
    return rows


def snapshot(source: str | os.PathLike | None = None, out: Any = None, **options: Any) -> Drawn | list[Drawn]:
    """Draw the GSL model's checked mesh into ``out`` (a ``.png``) as the viewer draws it, its check run first where no
    mesh of the model as it is now is kept; the options are ``cad._engine.api.snapshot``'s. With no ``source``, a job's
    inputs are drawn as they are."""
    from cad._engine import api

    if source is None:
        return api.snapshot(None, out, **options)
    with staged(source, _said(None)) as glb:
        return api.snapshot(glb, out, **options)
