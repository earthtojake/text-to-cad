"""A fixture for the view core's structure: parameters, frames and declarations, painted faces, a held material."""
import build123d as bd
from bd_materials import metals, plastics

from cad import xbf
from cad.build123d import body, frame, mass, paint, point_mass

WALL = xbf.param("wall", 2.0, min=1, max=5)
HOLES = xbf.param("holes", 4, min=2, max=8)


@xbf
def fixture():
    plate = bd.Box(60, 40, WALL)
    for i in range(HOLES):
        plate -= bd.Pos(-20 + 40 * i / max(1, HOLES - 1), 0, 0) * bd.Cylinder(3, 10)
    plate.label = "plate"
    plate.material = metals.aluminum()
    polished = metals.aluminum()
    polished.pbr = polished.pbr.override(roughness=0.1)
    paint(plate, plate.faces().filter_by(bd.Axis.Z)[-1:], polished)
    frame(plate, "tool", bd.Pos(10, 0, 5))
    frame(plate, "a_mount", bd.Pos(-10, 0, 5))
    mass(plate, 42)
    knob = bd.Pos(0, 0, 10) * bd.Cylinder(5, 8)
    knob.label = "knob"
    knob.material = plastics.abs_()
    point_mass(knob, 3, bd.Pos(0, 0, 2), name="magnet")
    body(knob, "knob_body")
    return bd.Compound(children=[plate, knob], label="fixture")


if __name__ == "__main__":
    fixture()
