"""A fixture for the core: cad's sample flywheel disk, among the acceptance parity's documents."""
from __future__ import annotations

from bd_materials import FinishedMaterial, metals
from threejs_materials import PbrProperties

from cad import xbf
# Prompt: Flywheel disk with central bore, annular rim, and lightening holes.

from _simple_models import make_flywheel_disk


@xbf
def flywheel_disk():
    part = make_flywheel_disk()
    authored_color = part.color
    part.material = FinishedMaterial(
        metals.mild_steel(metals.MildSteel.G1018_COLD_DRAWN).material,
        pbr=PbrProperties.create('Low-carbon mild steel, cold drawn bar', metalness=1.0, roughness=0.4),
    )
    part.color = authored_color
    return part


if __name__ == "__main__":
    flywheel_disk()
