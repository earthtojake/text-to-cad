"""A fixture for the view core: cad's sample gusset plate, among the damaged-file checks (its seeded mutations
once passed the gate's ceilings, tools/mutate.mjs) and the acceptance parity."""
from __future__ import annotations

from bd_materials import FinishedMaterial, metals
from threejs_materials import PbrProperties

from cad import xbf
# Prompt: Gusset plate with a triangular web, base holes, and softened perimeter edges.

from _simple_models import make_gusset_plate


@xbf
def gusset_plate():
    part = make_gusset_plate()
    authored_color = part.color
    part.material = FinishedMaterial(
        metals.mild_steel(metals.MildSteel.GA36_HOT_ROLLED).material,
        pbr=PbrProperties.create('Hot-rolled structural steel plate and section, mill scale on',
            metalness=1.0, roughness=0.6),
    )
    part.color = authored_color
    return part


if __name__ == "__main__":
    gusset_plate()
