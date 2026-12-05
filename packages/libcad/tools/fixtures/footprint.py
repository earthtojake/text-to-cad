"""A fixture for the view core's STEP read: a component's 3D model of the kind a circuit board's footprint names (a
SOT-23): a small assembly of coloured solids, its three leads one geometry placed three times."""
import build123d as bd

from cad import xbf


@xbf
def footprint():
    body = bd.Pos(0, 0, 0.55) * bd.Box(2.9, 1.3, 1.0)
    body = bd.chamfer(body.edges().group_by(bd.Axis.Z)[-1], length=0.1)
    body.label = "body"
    body.color = bd.Color(0.1, 0.1, 0.1)
    parts = [body]
    for at, (x, y) in enumerate(((-0.95, -1.0), (0.95, -1.0), (0.0, 1.0)), 1):
        lead = bd.Pos(x, y, 0.1) * bd.Box(0.4, 0.6, 0.15)
        lead.label = f"lead{at}"
        lead.color = bd.Color(0.85, 0.85, 0.88)
        parts.append(lead)
    return bd.Compound(children=parts, label="SOT-23")


if __name__ == "__main__":
    footprint()
