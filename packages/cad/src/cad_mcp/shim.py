"""``cad-mcp``, the command of releases before ``cad mcp``, which the ``cad-mcp`` distribution's entry point and agent
apps' server lines of those releases still run: ``cad mcp`` itself (``serve.main``)."""
from __future__ import annotations

from cad_mcp.serve import main

__all__ = ["main"]
