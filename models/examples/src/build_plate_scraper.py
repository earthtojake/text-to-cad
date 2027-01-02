"""One-piece, support-free plastic build-plate scraper in its print orientation.

A parameterized example of the intersection of an extruded Bezier outline
and a thickness profile. The blunt lip deliberately leaves four 0.2 mm layers
at its default setting, rather than a zero-thickness knife edge.

Use only on a cooled compatible build plate, following its manufacturer's
care instructions. The default geometry was printed in PLA+ on an FDM printer;
the parameter variants are geometry examples, not physically tested tools.
"""

import build123d as bd
from bd_materials import plastics
from bd_materials.processes import fdm
from cad import model


LENGTH = model.param("length", 135.0, min=110.0, max=160.0, unit="mm", step=1.0)
WIDTH = model.param("width", 56.0, min=46.0, max=68.0, unit="mm", step=1.0)
THICKNESS = model.param("handle_thickness", 12.0, min=9.0, max=14.0, unit="mm", step=1.0)
LIP = model.param("lip_thickness", 0.8, min=0.8, max=1.6, unit="mm", step=0.2)


def scraper_body(length, width, thickness, lip):
    # The reference dimensions are 135 x 56 x 12 mm. Scaling the X/Y
    # coordinates separately preserves the rounded shoulders and the grip.
    sx, sy = length / 135.0, width / 56.0
    curves = [
        [(0, 25), (0, 26.7), (1.3, 28), (3, 28)],
        [(3, 28), (12, 28), (20, 28), (23, 27)],
        [(23, 27), (35, 25), (37, 15), (49, 15)],
        [(49, 15), (61, 15), (65, 16.9), (82, 16.9)],
        [(82, 16.9), (99, 16.9), (105, 15.4), (116, 15.4)],
        [(116, 15.4), (127.5, 15.4), (135, 10.5), (135, 0)],
    ]
    with bd.BuildLine() as outline:
        for segment in curves:
            bd.Bezier(*[(x * sx, y * sy) for x, y in segment])
        for segment in reversed(curves):
            bd.Bezier(*[(x * sx, -y * sy) for x, y in reversed(segment)])
        bd.Line((0, -25 * sy), (0, 25 * sy))

    footprint = bd.extrude(bd.make_face(outline.wires()), thickness, dir=(0, 0, 1))

    # Interpolate the top profile independently of the XY outline; its
    # minimum is the chosen lip thickness and the bed face remains z=0.
    side_top = [
        (135, 8.5), (131, 10.5), (126, 12), (52, 12),
        (39, 10), (25, 5), (10, 2.4), (0, 0.8),
    ]
    upper = [(x * sx, lip + (z - 0.8) * (thickness - lip) / 11.2) for x, z in side_top]
    side = bd.Plane.XZ * bd.Polygon((0, 0), (length, 0), *upper, align=None)
    wedge = bd.extrude(side, amount=width / 2 + 4, both=True)
    part = footprint & wedge

    # A vertical hanging hole and a small top bevel; no horizontal bridge.
    hole_x = 118 * sx
    part -= bd.Pos(hole_x, 0, -1) * bd.Cylinder(
        4.2, thickness + 2, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    )
    part -= bd.Pos(hole_x, 0, thickness - 1.2) * bd.Cone(
        4.2, 5.4, 1.2, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    )

    bounds = part.bounding_box()
    assert len(part.solids()) == 1 and part.is_valid
    assert abs(bounds.min.Z) < 0.01
    assert all(abs(a - b) < 0.05 for a, b in zip(bounds.size, (length, width, thickness)))
    part.label = "build_plate_scraper"
    part.material = plastics.pla(process=fdm(layer_height_mm=0.2))
    part.color = "#057748"
    return part


@model
def build_plate_scraper():
    return scraper_body(LENGTH, WIDTH, THICKNESS, LIP)


if __name__ == "__main__":
    build_plate_scraper()
