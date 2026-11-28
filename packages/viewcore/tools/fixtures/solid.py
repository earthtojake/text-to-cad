"""A fixture for the view core's STEP read: a single solid, curved and filleted, as a file of one part is."""
import build123d as bd

from cad import xbf


@xbf
def solid():
    body = bd.Box(40, 24, 12) - bd.Pos(8, 0, 0) * bd.Cylinder(5, 20)
    body = bd.fillet(body.edges().filter_by(bd.Axis.Z), radius=3)
    body += bd.Pos(-12, 0, 6) * bd.Cone(6, 2, 10, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    body.label = "bracket"
    return body


if __name__ == "__main__":
    solid()
