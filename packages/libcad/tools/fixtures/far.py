"""A fixture for the parity bar: a part whose geometry lies far from the origin (2.4 m out, where a float32's last bit is
0.2 mm's thousandth), curved, holed and filleted, made by booleans so its coordinates are its geometry's, not a
placement's. tools/compare.py --bars holds the bar to its mesh: a last bit apart passes, a real difference fails."""
import build123d as bd

from cad import xbf

AT = bd.Pos(2400, -1800, 600)


@xbf
def far():
    body = AT * bd.Box(60, 40, 20) - AT * bd.Cylinder(8, 30) - AT * bd.Pos(20, 0, 0) * bd.Sphere(9)
    body = bd.fillet(body.edges().filter_by(bd.Axis.Z), radius=4)
    body.label = "far"
    return body


if __name__ == "__main__":
    far()
