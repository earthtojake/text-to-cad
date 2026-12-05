"""A fixture for the view core's mechanism and meshes: a revolute joint with stops, two mechanism states and a motion,
curved faces (a fillet, a cylinder, a sphere), and two pins of the same geometry, so two instances share a part."""
import build123d as bd

from cad import xbf
from cad.build123d import configuration_sequence, mechanism_state

ELBOW = ((40, 0, 20), (0, -1, 0))


@xbf
def hinge():
    base = bd.Box(100, 60, 20, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    base = bd.fillet(base.edges().filter_by(bd.Axis.Z), radius=6)
    arm = bd.Pos(40, 0, 20) * bd.Box(120, 20, 10, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
    arm = arm + bd.Pos(160, 0, 25) * bd.Sphere(8)
    base.label, arm.label = "base", "arm"
    elbow = bd.RevoluteJoint("elbow", base, axis=bd.Axis(*ELBOW), angular_range=(-10, 120))
    bd.RigidJoint("elbow", arm, elbow.location)
    elbow.connect_to(arm.joints["elbow"], angle=30)
    pins = []
    for at, name in ((-30, "pin_a"), (30, "pin_b")):
        pin = bd.Pos(at, 0, 20) * bd.Cylinder(4, 12, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
        pin.label = name
        pins.append(pin)
    assembly = bd.Compound(children=[base, arm, *pins], label="hinge")
    mechanism_state(assembly, "closed", elbow=0)
    mechanism_state(assembly, "open", elbow=90)
    return configuration_sequence(assembly, "cycle", [(0, "closed"), (2, "open"), (5, "closed")])


if __name__ == "__main__":
    hinge()
