"""``Robot``: a robot description, a URDF or an SRDF, and the files it names."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .base import Listing
from .engine import EngineFile

__all__ = ["MESHES", "Robot"]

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

    def local_options(self, verb: str) -> Mapping[str, str]:
        """What its conformance check is told of this computer: where a URDF's packages are, and the URDF an SRDF
        is checked against."""
        return {"--packages": "folders of this computer's", "--urdf": "a file of this computer's"} \
            if verb == "inspect" else {}
