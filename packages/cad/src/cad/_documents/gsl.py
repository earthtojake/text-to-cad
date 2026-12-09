"""``Gsl``: an implicit model in GSL, a field its page marches itself."""

from __future__ import annotations

import argparse
import os

from collections.abc import Callable, Mapping
from typing import Any

from .base import Listing, Type, inside, own_file

__all__ = ["Gsl", "gsl_reads"]

# The most of a GSL model's text read for the files it names: a model is a few kilobytes of text.
_GSL_TEXT_LIMIT = 16 << 20


class Gsl(Type):
    """A GSL model: its own text and the files beside it its field is made of."""

    def files(self, path: str) -> Listing:
        """The model and the files beside it its field is made of (``gsl_reads``): each mesh, STEP body and warp it
        imports and each ``.gsl`` of a package folder it imports, so a change to any of them moves its version; the
        package folder itself, and a file it names that is not there, are looked at, not listed."""
        return own_file(path, lambda: gsl_reads(path))

    def assets(self) -> frozenset[str]:
        """The model, its packages' models, and the assets it imports (a mesh, a STEP body, a solved warp)."""
        return frozenset({*self.entry.extensions, ".stl", ".step", ".stp", ".hodge", ".json"})

    def local_options(self, verb: str) -> Mapping[str, str]:
        """The STL its check measures against its field (``cad inspect MODEL.gsl --mesh STL``): a file of this
        computer's."""
        return {"--mesh": f"{self.entry.noun}'s STL of this computer's"} if verb == "inspect" else {}

    def operation(self, name: str) -> Callable[..., Any]:
        """Its check, its export and its snapshot are its own code's, the omega integration's, of its one checked
        mesh (``cad.gsl._check``), never the engine's verbs."""
        import importlib

        return getattr(importlib.import_module("cad.gsl._check"), name)

    def runner(self, name: str) -> Callable[[list[str], str], int]:
        from cad._cli import document_types as commands

        return commands.run_gsl_snapshot if name == "snapshot" else commands.omega_runner(name)

    def parser(self, name: str, prog: str) -> argparse.ArgumentParser:
        from cad._cli import document_types as commands

        return commands.gsl_snapshot_parser(prog) if name == "snapshot" else commands.gsl_parser(name, prog)

    def usage(self, verb: str) -> tuple[str, ...]:
        return {"export": ("cad export MODEL.gsl OUT.glb|.stl|.3mf [--define NAME=NUMBER]... [--depth N] [--strict] "
                           "[--json]",),
                "inspect": ("cad inspect MODEL.gsl [--mesh STL] [--define NAME=NUMBER]... [--depth N] [--strict] "
                            "[--json]",),
                "snapshot": ("cad snapshot MODEL.gsl OUT.png [--define NAME=NUMBER]... [--depth N] [options]",),
                }.get(verb, ())


def gsl_reads(path: str) -> list[str]:
    """The paths beside GSL model ``path`` that its field is made of, by its text (``cad.omega._mesh.reads``, as the
    field's key reads them): each asset it imports and each package folder it imports with that folder's ``.gsl``
    files, each where it is, a name that is not there too. Only in the model's own folder or below it, its real path
    too, never through a ``..`` nor by a hidden name; none of a model that does not read. No omega-core: the text alone.
    """
    from pathlib import Path

    from cad.omega._mesh import reads

    try:
        with open(path, "rb") as handle:
            text = handle.read(_GSL_TEXT_LIMIT).decode("utf-8", errors="replace")
    except (OSError, ValueError):
        return []
    folder = os.path.dirname(path)
    real = os.path.realpath(folder)
    found = []
    for named in reads(Path(path), text):
        relative = os.path.relpath(named, folder).replace(os.sep, "/")
        parts = relative.split("/")
        if any(part in ("", "..") or part.startswith(".") or ":" in part or "\\" in part or "\0" in part
               for part in parts):
            continue
        beside = os.path.normpath(os.path.join(folder, *parts))
        if inside(os.path.realpath(beside), real):
            found.append(beside)
    return found
