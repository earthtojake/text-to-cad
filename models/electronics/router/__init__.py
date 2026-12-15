"""A PCB router for the KiCad samples: copper for the connections a plan names, written into the board a
``kicad_pcb.edit`` block has open. Example code the samples share, not part of cad: see README.md."""

from .route import Routed, route

__all__ = ["Routed", "route"]
