"""Write the drawings the core's DXF reader is held on: a DXF per family of what a drawing holds, written by ezdxf
(the library cad writes and checks DXFs with), into a folder.

    python tools/dxf_fixtures.py OUT_DIR

Each is small, and each family is one file: curves; fills (solid and pattern hatches, SOLID, TRACE); blocks
(nesting, scales, mirroring, a MINSERT grid, attributes, a missing block); XCLIP boundaries (a rectangle and a
polygon); text (TEXT's alignments, MTEXT and its codes); dimensions, leaders and multileaders; pens (layers off,
frozen, coloured, true colours, linetypes); 3D and OCS entities, paper space and an image; an R12 file in a code page
in inches; a binary DXF. scripts/test/test-cad-occt.sh mutates them (tools/mutate.mjs), and cad's parity test of the
reader (tests/python/packages/cad/engine/test_dxf_reader_parity.py) reads them with the Python readers too.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import ezdxf
from ezdxf.enums import MTextEntityAlignment, TextEntityAlignment
from ezdxf.math import Vec2
from ezdxf.render.mleader import ConnectionSide
from ezdxf.xclip import XClip


def _new(version: str = "R2018", units: int = 4):
    doc = ezdxf.new(version, setup=True)
    doc.header["$INSUNITS"] = units
    return doc, doc.modelspace()


def curves():
    doc, msp = _new()
    msp.add_line((0, 0), (100, 0))
    msp.add_circle((20, 20), 10)
    msp.add_arc((60, 20), 10, 30, 300)
    msp.add_ellipse((20, 60), major_axis=(15, 5), ratio=0.4)
    msp.add_ellipse((60, 60), major_axis=(0, 12), ratio=0.5, start_param=0.3, end_param=4.0)
    msp.add_lwpolyline([(0, 80, 0, 0, 0.5), (20, 80, 0, 0, -1), (40, 80), (40, 100)], format="xyseb")
    msp.add_lwpolyline([(50, 80), (70, 80, 0, 0, 0.3), (70, 100), (50, 100)], format="xyseb", close=True)
    msp.add_lwpolyline([(80, 90), (100, 90), (110, 100)], format="xy", dxfattribs={"const_width": 1.5})
    polyline = msp.add_polyline2d([(80, 80), (90, 85), (100, 80)])
    polyline.vertices[0].dxf.bulge = 0.4
    msp.add_spline_control_frame(fit_points=[(0, 120), (20, 140), (40, 115), (60, 135)])
    msp.add_spline(fit_points=[(70, 120), (80, 140), (95, 115), (110, 135)])
    msp.add_rational_spline([(0, 150), (20, 170), (40, 150)], weights=[1, 3, 1], degree=2)
    msp.add_point((120, 0))
    msp.add_ray((120, 20), (1, 1))
    msp.add_xline((120, 40), (1, 0))
    return doc


def fills():
    doc, msp = _new()
    msp.add_solid([(0, 0), (20, 0), (0, 20), (20, 20)], dxfattribs={"color": 1})
    msp.add_trace([(30, 0), (50, 0), (30, 10), (50, 10)], dxfattribs={"color": 3})
    hatch = msp.add_hatch(color=5)
    hatch.paths.add_polyline_path([(0, 30), (40, 30), (40, 60), (0, 60)], is_closed=True)
    hatch.paths.add_polyline_path([(10, 40), (20, 40), (20, 50), (10, 50)], is_closed=True)
    pattern = msp.add_hatch()
    pattern.set_pattern_fill("ANSI31", scale=0.5, color=2)
    pattern.paths.add_polyline_path([(50, 30), (90, 30), (90, 60), (50, 60)], is_closed=True)
    edges = msp.add_hatch(color=6)
    path = edges.paths.add_edge_path()
    path.add_line((0, 70), (30, 70))
    path.add_arc((30, 80), 10, -90, 90)
    path.add_line((30, 90), (0, 90))
    path.add_spline(fit_points=[(0, 90), (-5, 80), (0, 70)])
    net = msp.add_hatch()
    net.set_pattern_fill("NET", scale=1.0, angle=30, color=4)
    net.paths.add_edge_path().add_ellipse((70, 80), major_axis=(15, 0), ratio=0.6)
    gradient = msp.add_hatch()
    gradient.set_gradient((255, 0, 0), (0, 0, 255))
    gradient.paths.add_polyline_path([(100, 30), (130, 30), (130, 60)], is_closed=True)
    return doc


def blocks():
    doc, msp = _new()
    leaf = doc.blocks.new("LEAF", base_point=(5, 5))
    leaf.add_circle((5, 5), 4)
    leaf.add_line((0, 0), (10, 10), dxfattribs={"color": 0})
    leaf.add_line((0, 10), (10, 0), dxfattribs={"layer": "0"})
    nest = doc.blocks.new("NEST")
    nest.add_blockref("LEAF", (0, 0))
    nest.add_blockref("LEAF", (12, 0), dxfattribs={"rotation": 45})
    nest.add_lwpolyline([(0, -2), (24, -2)])
    tag = doc.blocks.new("TAG")
    tag.add_lwpolyline([(0, 0), (30, 0), (30, 10), (0, 10)], close=True)
    tag.add_attdef("NAME", (2, 2), dxfattribs={"height": 4})
    tag.add_attdef("HIDDEN", (2, 6), dxfattribs={"height": 2, "flags": 1})
    doc.layers.add("BLK", color=1)
    msp.add_blockref("LEAF", (0, 0))
    msp.add_blockref("LEAF", (20, 0), dxfattribs={"xscale": 2, "yscale": 0.5, "color": 3})
    msp.add_blockref("LEAF", (50, 0), dxfattribs={"xscale": -1})
    msp.add_blockref("NEST", (0, 30), dxfattribs={"layer": "BLK", "rotation": 30})
    msp.add_blockref("LEAF", (0, 60)).grid(size=(3, 4), spacing=(12, 12))
    msp.add_blockref("TAG", (60, 30)).add_auto_attribs({"NAME": "PUMP-01", "HIDDEN": "secret"})
    return doc


def xclips():
    doc, msp = _new()
    grid = doc.blocks.new("GRID")
    for k in range(11):
        grid.add_line((k * 2, 0), (k * 2, 20))
        grid.add_line((0, k * 2), (20, k * 2))
    grid.add_circle((10, 10), 6)
    grid.add_text("CLIPPED", height=1.5).set_placement((10, 10), align=TextEntityAlignment.MIDDLE_CENTER)
    grid.add_text("KEPT", height=1).set_placement((6, 6))
    solid = grid.add_hatch(color=3)
    solid.paths.add_polyline_path([(2, 2), (18, 2), (18, 6), (2, 6)], is_closed=True)
    XClip(msp.add_blockref("GRID", (0, 0))).set_block_clipping_path([(3, 3), (15, 14)])
    XClip(msp.add_blockref("GRID", (30, 0), dxfattribs={"rotation": 20})).set_block_clipping_path(
        [(2, 2), (18, 4), (12, 18), (4, 12)])
    XClip(msp.add_blockref("GRID", (60, 0))).set_block_clipping_path([(2, 2), (18, 2), (10, 6), (18, 18), (2, 18)])
    return doc


def text():
    doc, msp = _new()
    msp.add_text("LEFT baseline", height=5).set_placement((0, 0))
    msp.add_text("CENTER", height=5).set_placement((60, 10), align=TextEntityAlignment.CENTER)
    msp.add_text("RIGHT", height=5).set_placement((120, 20), align=TextEntityAlignment.RIGHT)
    msp.add_text("MIDDLE", height=5).set_placement((60, 30), align=TextEntityAlignment.MIDDLE)
    msp.add_text("TOP_LEFT", height=5).set_placement((0, 40), align=TextEntityAlignment.TOP_LEFT)
    msp.add_text("BOTTOM_RIGHT", height=3).set_placement((120, 40), align=TextEntityAlignment.BOTTOM_RIGHT)
    msp.add_text("ALIGNED", height=5).set_placement((0, 50), (60, 60), align=TextEntityAlignment.ALIGNED)
    msp.add_text("FIT", height=5).set_placement((70, 50), (120, 50), align=TextEntityAlignment.FIT)
    msp.add_text("ROT 30 %%c10 %%d %%p", height=4, rotation=30, dxfattribs={"width": 0.7}).set_placement((0, 70))
    msp.add_text("backward", height=4, dxfattribs={"text_generation_flag": 2}).set_placement((100, 70))
    msp.add_mtext("Plain MTEXT\\Psecond line\\Pthird", dxfattribs={"char_height": 4, "insert": (0, 100)})
    msp.add_mtext("{\\C1;red} \\H2x;double \\Lunder\\l and on", dxfattribs={"char_height": 3, "insert": (0, 120),
                                                                          "width": 200})
    wrapped = msp.add_mtext("A long paragraph that should wrap inside its column width when laid out by a real engine",
                            dxfattribs={"char_height": 3, "width": 40})
    wrapped.set_location((70, 120), attachment_point=MTextEntityAlignment.TOP_CENTER)
    msp.add_mtext("rotated mtext", dxfattribs={"char_height": 3, "insert": (70, 90), "rotation": 45})
    msp.add_mtext("UTF-8: Ä ö ü ß ⌀ ° ±", dxfattribs={"char_height": 3,
                                                                                         "insert": (0, 140)})
    bottom = msp.add_mtext("bottom right\\Ptwo lines", dxfattribs={"char_height": 2})
    bottom.set_location((140, 140), attachment_point=MTextEntityAlignment.BOTTOM_RIGHT)
    middle = msp.add_mtext("middle center", dxfattribs={"char_height": 2})
    middle.set_location((140, 100), attachment_point=MTextEntityAlignment.MIDDLE_CENTER)
    return doc


def dimensions():
    doc, msp = _new()
    msp.add_lwpolyline([(0, 0), (80, 0), (80, 40), (0, 40)], close=True)
    msp.add_circle((60, 20), 8)
    msp.add_linear_dim(base=(40, -10), p1=(0, 0), p2=(80, 0), dimstyle="EZDXF").render()
    msp.add_linear_dim(base=(90, 20), p1=(80, 0), p2=(80, 40), angle=90, dimstyle="EZDXF").render()
    msp.add_aligned_dim(p1=(0, 40), p2=(80, 0), distance=10, dimstyle="EZDXF").render()
    msp.add_radius_dim(center=(60, 20), radius=8, angle=45, dimstyle="EZDXF").render()
    msp.add_diameter_dim(center=(60, 20), radius=8, angle=135, dimstyle="EZDXF").render()
    msp.add_leader([(10, 60), (20, 50), (30, 50)])
    leader = msp.add_multileader_mtext("Standard")
    leader.set_content("MLEADER note", char_height=3)
    leader.add_leader_line(ConnectionSide.left, [Vec2(40, 50)])
    leader.build(insert=Vec2(60, 60))
    two = msp.add_multileader_mtext("Standard")
    two.set_content("two leaders", char_height=2)
    two.add_leader_line(ConnectionSide.right, [Vec2(120, 30)])
    two.add_leader_line(ConnectionSide.right, [Vec2(120, 10)])
    two.build(insert=Vec2(95, 20))
    return doc


def pens():
    doc, msp = _new()
    doc.layers.add("RED", color=1)
    doc.layers.add("OFF", color=2).off()
    doc.layers.add("FROZEN", color=3).freeze()
    doc.layers.add("TRUE", true_color=ezdxf.rgb2int((10, 200, 30)))
    doc.layers.add("DASHED", color=5, linetype="DASHED")
    msp.add_line((0, 0), (50, 0), dxfattribs={"layer": "RED"})
    msp.add_line((0, 5), (50, 5), dxfattribs={"layer": "OFF"})
    msp.add_line((0, 10), (50, 10), dxfattribs={"layer": "FROZEN"})
    msp.add_line((0, 15), (50, 15), dxfattribs={"layer": "TRUE"})
    msp.add_line((0, 20), (50, 20), dxfattribs={"layer": "DASHED"})
    msp.add_line((0, 25), (50, 25), dxfattribs={"layer": "UNDEFINED"})
    msp.add_line((0, 30), (50, 30), dxfattribs={"color": 7})
    msp.add_line((0, 35), (50, 35), dxfattribs={"color": 30, "lineweight": 100})
    msp.add_line((0, 40), (50, 40), dxfattribs={"true_color": ezdxf.rgb2int((255, 128, 0))})
    msp.add_line((0, 45), (50, 45), dxfattribs={"linetype": "CENTER", "ltscale": 2})
    msp.add_circle((70, 20), 15, dxfattribs={"linetype": "DASHDOT"})
    return doc


def space():
    doc, msp = _new()
    msp.add_circle((10, 10), 5, dxfattribs={"extrusion": (0, 0, -1)})
    msp.add_arc((30, 10), 5, 0, 90, dxfattribs={"extrusion": (0, 0, -1)})
    msp.add_lwpolyline([(40, 0), (50, 0, 0, 0, 1), (60, 0)], format="xyseb", dxfattribs={"extrusion": (0, 0, -1)})
    msp.add_text("OCS-", height=3, dxfattribs={"extrusion": (0, 0, -1)}).set_placement((-80, 0))
    msp.add_circle((0, 0), 5, dxfattribs={"extrusion": (1, 0, 0)})
    msp.add_line((0, 0, 0), (20, 20, 30))
    msp.add_3dface([(70, 0, 0), (90, 0, 0), (90, 20, 5), (70, 20, 5)])
    mesh = msp.add_mesh()
    with mesh.edit_data() as data:
        data.vertices = [(100, 0, 0), (110, 0, 0), (110, 10, 0), (100, 10, 0)]
        data.faces = [(0, 1, 2, 3)]
    msp.add_polyface().append_face([(120, 0, 0), (130, 0, 0), (130, 10, 0)])
    doc.layout("Layout1").add_line((0, 0), (100, 100))
    msp.add_image(doc.add_image_def(filename="missing.png", size_in_pixel=(100, 100)), insert=(0, 60),
                  size_in_units=(20, 20))
    return doc


def r12_inches():
    doc, msp = _new("R12", units=1)
    msp.add_line((0, 0), (4, 0))
    msp.add_circle((2, 2), 1)
    msp.add_text("Grüße Ø 25°", height=0.25).set_placement((0, 3))
    return doc


DRAWINGS = {"curves": curves, "fills": fills, "blocks": blocks, "xclips": xclips, "text": text,
            "dimensions": dimensions, "pens": pens, "space": space}


def write(out: Path) -> list[Path]:
    """Every drawing into `out`, its paths."""
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for name, make in DRAWINGS.items():
        make().saveas(out / f"{name}.dxf")
        written.append(out / f"{name}.dxf")
    r12_inches().saveas(out / "r12_inches.dxf", encoding="cp1252")
    written.append(out / "r12_inches.dxf")
    blocks().saveas(out / "binary.dxf", fmt="bin")
    written.append(out / "binary.dxf")
    return written


if __name__ == "__main__":
    for path in write(Path(sys.argv[1])):
        print(path)
