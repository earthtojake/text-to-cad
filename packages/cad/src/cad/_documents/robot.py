"""``Robot``: a robot description, a URDF or an SRDF, and the files it names."""

from __future__ import annotations

from .base import Listing
from .engine import EngineFile

__all__ = ["Robot"]


class Robot(EngineFile):
    """A URDF, or an SRDF and the URDF it plans for: the description, and each mesh file it names wherever it is on
    this computer, pictured by a still of the robot."""

    def files(self, path: str) -> Listing:
        """The robot's files (``cad._viewer.robot_files``), with what its page needs to find each file its
        description names (``facts``: ``urdf``, ``packages``, ``references``, ``unsent``)."""
        from cad._viewer import robot_files

        return robot_files.found(path, self.entry.id)
