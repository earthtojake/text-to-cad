"""``Robot``: a robot description, a URDF (``Urdf``) or an SRDF (``Srdf``), and the files it names."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping
from typing import Any

from .base import Listing
from .engine import EngineFile

__all__ = ["MESHES", "Robot", "Srdf", "Urdf"]

#: A robot description's mesh files, by their suffixes (``cad.urdf``'s known ones).
MESHES = frozenset({".stl", ".dae", ".obj", ".3mf", ".glb", ".gltf", ".ply"})


class Robot(EngineFile):
    """A URDF, or an SRDF and the URDF it plans for: the description, and each mesh file it names wherever it is on
    this computer, pictured by a still of the robot."""

    def files(self, path: str) -> Listing:
        """The robot's files (``cad._viewer.robot_files``), with what its page needs to find each file its
        description names (``facts``: ``urdf``, ``packages``, ``references``, ``unsent``)."""
        from cad._viewer import robot_files

        return robot_files.found(path, self.entry.id)

    def closure(self, path: str, **roots: Any) -> Any:
        """The description, an SRDF's URDF beside it, and their mesh files, at their paths under its project
        (``cad._share.sharing.robot_sources``)."""
        from cad._share import sharing

        return sharing.robot_sources(path, self.entry.id, **roots)

    def assets(self) -> frozenset[str]:
        """The description, the URDF an SRDF plans for, and a robot's meshes."""
        return frozenset({*self.entry.extensions, ".urdf", *MESHES})



class Urdf(Robot):
    """A URDF: its conformance check takes a map of where its packages are, an option no signature says."""

    def local_options(self, verb: str) -> Mapping[str, str]:
        """Where its packages are on this computer, which its check is told."""
        return {"--packages": "folders of this computer's"} if verb == "inspect" else {}

    def runner(self, name: str) -> Callable[[list[str], str], int]:
        if name == "validate":
            from cad._cli import document_types as commands

            return commands.run_urdf
        return super().runner(name)

    def parser(self, name: str, prog: str) -> argparse.ArgumentParser:
        if name == "validate":
            from cad._cli import document_types as commands

            return commands.linked_source(commands.urdf_parser(prog))
        return super().parser(name, prog)

    def usage(self, verb: str) -> tuple[str, ...]:
        return ("cad inspect ROBOT.urdf [--packages NAME=PATH]... [--strict] [--verbose] [--json]",
                ) if verb == "inspect" else ()


class Srdf(Robot):
    """An SRDF, checked against the URDF it plans for."""

    def local_options(self, verb: str) -> Mapping[str, str]:
        """The URDF its check reads it against: a file of this computer's."""
        return {"--urdf": "a file of this computer's"} if verb == "inspect" else {}

    def usage(self, verb: str) -> tuple[str, ...]:
        return ("cad inspect ROBOT.srdf [--urdf URDF] [--strict] [--verbose] [--json]",) if verb == "inspect" else ()
