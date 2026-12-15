"""``Gsl``: an implicit model in GSL, a field its page marches itself."""

from __future__ import annotations

import argparse
import os

from collections.abc import Callable, Iterator, Mapping
from typing import Any

from .base import PIECE_BYTES, Artifact, Ask, Listing, Made, Refused, Source, Type, inside, own_file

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

    def artifacts(self) -> tuple[Artifact, ...]:
        """Its field, the shader library gsl writes of it, which its page marches; and each texture the field
        reads, as raw texels (``field``). Both are made by omega's gsl: the omega integration's, on the install
        that makes them."""
        return (Artifact("field", PIECE_BYTES, "omega"), Artifact("texture", PIECE_BYTES, "omega"))

    def whole(self) -> bool:
        """Its field is made of the model and of every file the model reads."""
        return True

    def make(self, source: Source, what: str, ask: Ask, told: Callable[[dict[str, Any]], None]) -> Made:
        """Its field, written by gsl in a process of its own and kept by the bytes it is made of (``field.keep``),
        or found kept: the names of the textures it reads, and what the version's field is kept by. No reader is
        asked. A version the files are no longer in is ``stale``; a model gsl refuses is ``Refused`` in gsl's
        words, and a gsl that cannot run on this computer in its own, as ``gsl_unavailable``, to be asked again in
        a while."""
        from cad.omega._shader import ShaderRefused

        from . import field

        try:
            gsl = field.gsl()
            for _again in range(field.AGAIN):
                inputs = field.key(source.path, gsl)
                if self.files(str(source.path)).version != source.version:
                    return Made(None, {}, True)
                body = field.kept(inputs[0]) or field.keep(source.path, inputs, gsl)
                if body is not None:
                    return Made(field.textures(body), {str(source.version): inputs[0]})
        except field.Unavailable as error:
            raise self.unavailable("field", str(error), "gsl_unavailable", field.UNAVAILABLE_SECONDS) from None
        except ShaderRefused as error:
            raise Refused(str(error), field.hint(str(error))) from None
        except FileNotFoundError:
            return Made(None, {}, True)
        raise Refused("the model's files changed each time gsl wrote its field", "open it again once they are saved",
                      again=0.0)

    def later(self, source: Source, made: Made | None, kind: str, ident: str) -> bool:
        """Its field by the version of the document (its files' together); a texture by that and the name the field
        gives it (``<version>/<name>``), one the field reads as far as ``made`` says."""
        if kind == "field":
            return ident == source.version
        version, mark, name = ident.rpartition("/")
        return kind == "texture" and bool(mark) and version == source.version and bool(name) \
            and (made is None or made.keys is None or name in made.keys)

    def kept(self, kind: str, ident: str, made: Made | None, parts: Any) -> bytes | None:
        """In the field's own folder of cad's cache, by what the document's job says its version's field is kept by
        (``claimed``); a texture only by a name the kept field gives. No reader's store is read."""
        from . import field

        version, name = (ident, None) if kind == "field" else ident.rpartition("/")[::2]
        key = (made.claimed if made is not None else {}).get(version)
        if key is None:
            return None
        return field.kept(key) if name is None else field.texture(key, name)

    def pieces(self, source: Source, version: str, made: Made, what: str,
               store: Any) -> Iterator[tuple[str, str, bytes | None]]:
        """The field, then each texture it reads."""
        yield "field", version, store.get("field", str(source.version), made.claimed)
        for name in sorted(made.keys or ()):
            yield "texture", f"{version}/{name}", store.get("texture", f"{source.version}/{name}", made.claimed)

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
