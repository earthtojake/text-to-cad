"""Mesh to mesh in cad-occt's core (``cad_occt.convert``): every pair of an STL, a 3MF and a GLB, held byte for byte
to what cad's Python wrote of the same file (``packages/cad-occt/bench/meshes.py``, the reference: the readers and
the document a conversion was written from before the core took it over, and cad's own STL, 3MF and GLB writers).

The fixtures are written here: a 10 mm cube as a binary STL and as an ASCII one; a 3MF of two named objects in two
base materials, one placed twice; the same in inches; a 3MF of a colour group painted triangle by triangle, a base
material with display properties (metallic, roughness), a slicer's generated default, and a components object that
places a rotated child; a GLB of two named meshes in two materials; a GLB whose mesh carries normals, texture
coordinates and a textured material (the texture is not carried: a GLB's textures are not read); a GLB of a node
tree with rotations, a scale and an animation (not carried either), a triangle strip and a mesh whose primitives
wear two materials; and a dense grid past the triangles a crease is computed for and the vertices 16-bit indices
hold. A file the reference refuses, the core refuses in the same words."""

from __future__ import annotations

import json
import math
import shutil
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np

import cad_occt

REPO = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(REPO / "packages" / "cad-occt" / "bench"))
import meshes as reference  # noqa: E402 - cad's Python conversion, the reference the core is held to

CORNERS = np.array([[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0], [0, 0, 10], [10, 0, 10], [10, 10, 10], [0, 10, 10]],
                   float)
FACES = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6],
         [3, 0, 4], [3, 4, 7]]
KINDS = {".stl": "stl", ".3mf": "3mf", ".glb": "glb"}


def binary_stl(path: Path, corners: np.ndarray = CORNERS, faces: list = FACES) -> Path:
    data = bytearray(b"cube".ljust(80, b" ")) + struct.pack("<I", len(faces))
    for face in faces:
        data += struct.pack("<3f", 0, 0, 0) + b"".join(struct.pack("<3f", *corners[i]) for i in face) + b"\0\0"
    path.write_bytes(bytes(data))
    return path


def ascii_stl(path: Path) -> Path:
    lines = ["solid cube"]
    for face in FACES:
        lines += ["  facet normal 0 0 0", "    outer loop"]
        lines += [f"      vertex {CORNERS[i][0]:g} {CORNERS[i][1]:g} {CORNERS[i][2]:g}" for i in face]
        lines += ["    endloop", "  endfacet"]
    path.write_text("\n".join(lines + ["endsolid cube", ""]))
    return path


def grid_stl(path: Path, side: int = 120) -> Path:
    """A wavy sheet of 2 x side x side triangles: past buffer.CREASED_MAX, and its corners, drawn apart, past 65535."""
    xs = np.linspace(0.0, 50.0, side + 1)
    points = np.array([[x, y, 2.0 * math.sin(x / 5.0) * math.cos(y / 7.0)] for y in xs for x in xs])
    faces = []
    for row in range(side):
        for column in range(side):
            a = row * (side + 1) + column
            faces += [[a, a + 1, a + side + 2], [a, a + side + 2, a + side + 1]]
    return binary_stl(path, points, faces)


def package(path: Path, model: str, extra: dict[str, str] | None = None) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types/>')
        archive.writestr("3D/3dmodel.model", model)
        for name, text in (extra or {}).items():
            archive.writestr(name, text)
    return path


def cube_vertices(side: float = 10.0) -> str:
    return "".join(f'<vertex x="{x * side / 10:g}" y="{y * side / 10:g}" z="{z * side / 10:g}"/>' for x, y, z in CORNERS)


def cube_triangles(paints: list[str] | None = None) -> str:
    return "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"{"" if paints is None else paints[at]}/>'
                   for at, (a, b, c) in enumerate(FACES))


HEAD = '<?xml version="1.0" encoding="UTF-8"?><model unit="{unit}" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'


def parts_3mf(path: Path, unit: str = "millimeter", side: float = 10.0) -> Path:
    """A red ``block`` placed twice and a blue ``tile``."""
    return package(path, HEAD.format(unit=unit) + '<resources>'
                   '<basematerials id="1"><base name="red" displaycolor="#FF0000FF"/><base name="blue" displaycolor="#0000FFFF"/>'
                   '</basematerials>'
                   f'<object id="2" type="model" name="block" pid="1" pindex="0"><mesh><vertices>{cube_vertices(side)}'
                   f'</vertices><triangles>{cube_triangles()}</triangles></mesh></object>'
                   '<object id="3" type="model" name="tile" pid="1" pindex="1"><mesh><vertices>'
                   '<vertex x="0" y="0" z="0"/><vertex x="5" y="0" z="0"/><vertex x="5" y="5" z="0"/><vertex x="0" y="5" z="0"/>'
                   '</vertices><triangles><triangle v1="0" v2="1" v3="2"/><triangle v1="0" v2="2" v3="3"/></triangles>'
                   '</mesh></object></resources><build><item objectid="2"/>'
                   '<item objectid="2" transform="1 0 0 0 1 0 0 0 1 20 0 0"/>'
                   '<item objectid="3" transform="1 0 0 0 1 0 0 0 1 0 20 0"/></build></model>')


def painted_3mf(path: Path) -> Path:
    """A cube painted triangle by triangle from a colour group and a finished base material, a tile in a slicer's
    generated default, and an assembly object placing the cube rotated about Z and the tile beside it."""
    paints = [' pid="5" p1="0"', ' pid="5" p1="1"', ' pid="6" p1="0"', ' pid="6" p1="0"', ' p1="1"', "", "", "",
              ' pid="5" p1="2"', ' pid="5" p1="2"', "", ""]
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
    rotated = f"{c:.12g} {s:.12g} 0 {-s:.12g} {c:.12g} 0 0 0 1 5 2.5 1"
    return package(path, HEAD.format(unit="centimeter") + '<resources>'
                   '<pbmetallicdisplayproperties id="9"><pbmetallic name="steel" metallicness="0.9" roughness="0.25"/>'
                   '<pbmetallic name="satin" metallicness="0.1" roughness="0.6"/></pbmetallicdisplayproperties>'
                   '<basematerials id="4" displaypropertiesid="9"><base name="steel" displaycolor="#8899AA"/>'
                   '<base name="satin" displaycolor="#20C04080"/></basematerials>'
                   '<basematerials id="7"><base name="Default" displaycolor="#FAFAFB"/></basematerials>'
                   '<colorgroup id="5"><color color="#FF8000"/><color color="#00A0FF"/><color color="#123456CC"/></colorgroup>'
                   '<colorgroup id="6"><color color="#33CC33"/></colorgroup>'
                   f'<object id="1" type="model" name="painted" pid="4" pindex="0"><mesh><vertices>{cube_vertices(1.0)}'
                   f'</vertices><triangles>{cube_triangles(paints)}</triangles></mesh></object>'
                   '<object id="2" type="model" pid="7" pindex="0"><mesh><vertices>'
                   '<vertex x="0" y="0" z="0"/><vertex x="0.5" y="0" z="0"/><vertex x="0.5" y="0.5" z="0"/>'
                   '</vertices><triangles><triangle v1="0" v2="1" v3="2"/></triangles></mesh></object>'
                   '<object id="3" type="model" name="assembly"><components>'
                   f'<component objectid="1" transform="{rotated}"/>'
                   '<component objectid="2" transform="1 0 0 0 1 0 0 0 1 -2 0 0"/></components></object>'
                   '</resources><build><item objectid="3" transform="1 0 0 0 1 0 0 0 1 0 0 3"/><item objectid="1"/></build>'
                   '</model>')


def glb_file(path: Path, document: dict, blob: bytes) -> Path:
    text = json.dumps(document).encode()
    text += b" " * (-len(text) % 4)
    blob = blob + b"\0" * (-len(blob) % 4)
    path.write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(blob)) + struct.pack("<II", len(text), 0x4E4F534A)
                     + text + struct.pack("<II", len(blob), 0x004E4942) + blob)
    return path


class Blob:
    """A GLB's binary chunk, its views and accessors, made one array at a time."""

    def __init__(self) -> None:
        self.data, self.views, self.accessors = bytearray(), [], []

    def add(self, array: np.ndarray, kind: str, component: int, **extra: object) -> int:
        while len(self.data) % 4:
            self.data.append(0)
        self.views.append({"buffer": 0, "byteOffset": len(self.data), "byteLength": array.nbytes})
        self.data.extend(array.tobytes())
        self.accessors.append({"bufferView": len(self.views) - 1, "componentType": component, "count": len(array),
                               "type": kind, **extra})
        return len(self.accessors) - 1


def cube_metres() -> np.ndarray:
    """The cube's CAD Z-up millimetres as glTF's Y-up metres: (x, y, z) -> (x, z, -y) / 1000."""
    return np.array([[x, z, -y] for x, y, z in CORNERS], "<f4") / 1000


def parts_glb(path: Path) -> Path:
    """Two meshes, ``block`` (red) and ``tile`` (green), each a node."""
    blob = Blob()
    tile = np.array([[0, 0, 0], [0.005, 0, 0], [0.005, 0, -0.005]], "<f4")
    meshes = [{"name": "block", "primitives": [{"attributes": {"POSITION": blob.add(cube_metres(), "VEC3", 5126)},
                                                "indices": blob.add(np.array(FACES, "<u2").reshape(-1), "SCALAR", 5123),
                                                "material": 0}]},
              {"name": "tile", "primitives": [{"attributes": {"POSITION": blob.add(tile, "VEC3", 5126)}, "material": 1}]}]
    document = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0, 1]}],
                "nodes": [{"name": "block", "mesh": 0}, {"name": "tile", "mesh": 1, "translation": [0.0, 0.0, -0.02]}],
                "meshes": meshes, "accessors": blob.accessors, "bufferViews": blob.views,
                "buffers": [{"byteLength": len(blob.data)}],
                "materials": [{"name": "red paint", "pbrMetallicRoughness": {"baseColorFactor": [1, 0, 0, 1],
                                                                             "metallicFactor": 0.0, "roughnessFactor": 0.5}},
                              {"name": "green paint", "pbrMetallicRoughness": {"baseColorFactor": [0, 1, 0, 1],
                                                                               "metallicFactor": 0.0}}]}
    return glb_file(path, document, bytes(blob.data))


def textured_glb(path: Path) -> Path:
    """One mesh with normals and texture coordinates, its material a base colour texture over a factor, emission and
    glass's extensions."""
    blob = Blob()
    points = cube_metres()
    normals = points - points.mean(axis=0)
    texels = np.array([[x / 0.01, z / 0.01] for x, _y, z in points], "<f4")
    png = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                        "1f15c4890000000d49444154789c63f8cfc0f01f0005000201a2dd2c1a0000000049454e44ae426082")
    image_view = len(blob.views)
    while len(blob.data) % 4:
        blob.data.append(0)
    blob.views.append({"buffer": 0, "byteOffset": len(blob.data), "byteLength": len(png)})
    blob.data.extend(png)
    primitive = {"attributes": {"POSITION": blob.add(points, "VEC3", 5126), "NORMAL": blob.add(normals.astype("<f4"), "VEC3", 5126),
                                "TEXCOORD_0": blob.add(texels, "VEC2", 5126)},
                 "indices": blob.add(np.array(FACES, "<u1").reshape(-1), "SCALAR", 5121), "material": 0}
    document = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
                "nodes": [{"name": "crate", "mesh": 0, "scale": [2, 2, 2]}],
                "meshes": [{"name": "crate", "primitives": [primitive]}],
                "images": [{"bufferView": image_view, "mimeType": "image/png"}], "textures": [{"source": 0}],
                "materials": [{"name": "wood", "alphaMode": "BLEND", "emissiveFactor": [0.1, 0.05, 0.0],
                               "pbrMetallicRoughness": {"baseColorFactor": [0.8, 0.6, 0.4, 0.9], "metallicFactor": 0.0,
                                                        "roughnessFactor": 0.7, "baseColorTexture": {"index": 0}},
                               "extensions": {"KHR_materials_transmission": {"transmissionFactor": 0.3},
                                              "KHR_materials_volume": {"attenuationDistance": 2.0,
                                                                       "attenuationColor": [1.0, 0.9, 0.8]},
                                              "KHR_materials_ior": {"ior": 1.45},
                                              "KHR_materials_emissive_strength": {"emissiveStrength": 2.0}}}],
                "accessors": blob.accessors, "bufferViews": blob.views, "buffers": [{"byteLength": len(blob.data)}]}
    return glb_file(path, document, bytes(blob.data))


def animated_glb(path: Path) -> Path:
    """A node tree: a rotated, scaled ``arm`` holding a ``hand`` (a triangle strip), a ``base`` whose mesh's two
    primitives wear two materials (the second on more triangles) and a third with none, and an animation turning the
    arm."""
    blob = Blob()
    cube = blob.add(cube_metres(), "VEC3", 5126)
    lower = blob.add(np.array(FACES[:4], "<u4").reshape(-1), "SCALAR", 5125)
    upper = blob.add(np.array(FACES[4:10], "<u4").reshape(-1), "SCALAR", 5125)
    rest = blob.add(np.array(FACES[10:], "<u2").reshape(-1), "SCALAR", 5123)
    strip = blob.add(np.array([[0, 0, 0], [0.01, 0, 0], [0, 0.01, 0], [0.01, 0.01, 0], [0, 0.02, 0.001]], "<f4"),
                     "VEC3", 5126)
    times = blob.add(np.array([0.0, 1.0], "<f4"), "SCALAR", 5126)
    turns = blob.add(np.array([[0, 0, 0, 1], [0, 0.7071068, 0, 0.7071068]], "<f4"), "VEC4", 5126)
    q = (0.0, math.sin(math.radians(20)), 0.0, math.cos(math.radians(20)))
    document = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0, 2]}],
                "nodes": [{"name": "arm", "children": [1], "rotation": list(q), "scale": [1.5, 1.5, 1.5],
                           "translation": [0.01, 0.002, -0.003]},
                          {"name": "hand", "mesh": 1, "translation": [0.0, 0.015, 0.0]},
                          {"mesh": 0, "matrix": [0, 0, -1, 0, 0, 1, 0, 0, 1, 0, 0, 0, 0.03, 0, 0, 1]}],
                "meshes": [{"name": "base", "primitives": [{"attributes": {"POSITION": cube}, "indices": lower, "material": 0},
                                                           {"attributes": {"POSITION": cube}, "indices": upper, "material": 1},
                                                           {"attributes": {"POSITION": cube}, "indices": rest}]},
                           {"primitives": [{"attributes": {"POSITION": strip}, "mode": 5, "material": 0}]}],
                "materials": [{"name": "grey", "pbrMetallicRoughness": {"baseColorFactor": [0.5, 0.5, 0.5, 1]}},
                              {"name": "chrome", "pbrMetallicRoughness": {"metallicFactor": 1.0, "roughnessFactor": 0.1},
                               "extensions": {"KHR_materials_clearcoat": {"clearcoatFactor": 0.5},
                                              "KHR_materials_anisotropy": {"anisotropyStrength": 0.3}}}],
                "animations": [{"name": "wave", "samplers": [{"input": times, "output": turns}],
                                "channels": [{"sampler": 0, "target": {"node": 0, "path": "rotation"}}]}],
                "accessors": blob.accessors, "bufferViews": blob.views, "buffers": [{"byteLength": len(blob.data)}]}
    return glb_file(path, document, bytes(blob.data))


class ConversionTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(tempfile.mkdtemp(prefix="mesh-conversion-")).resolve()
        made = cls.folder / "fixtures"
        made.mkdir()
        cls.fixtures = [binary_stl(made / "cube.stl"), ascii_stl(made / "ascii.stl"), grid_stl(made / "grid.stl"),
                        parts_3mf(made / "parts.3mf"), parts_3mf(made / "inches.3mf", "inch", 1.0),
                        painted_3mf(made / "painted.3mf"), parts_glb(made / "parts.glb"),
                        textured_glb(made / "textured.glb"), animated_glb(made / "animated.glb")]

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.folder, ignore_errors=True)

    def written(self, source: Path, to: str) -> tuple[bytes, bytes]:
        """The reference's file and the core's, of ``source`` as ``to``."""
        out = self.folder / f"{source.stem}-{source.suffix[1:]}.{to}"
        reference.convert(source, out)
        return out.read_bytes(), cad_occt.convert(source.read_bytes(), KINDS[source.suffix], to, name=source.name)


class EveryPairIsTheReferences(ConversionTestCase):
    def test_every_fixture_as_each_other_kind_is_the_references_bytes(self) -> None:
        for source in self.fixtures:
            for to in ("stl", "3mf", "glb"):
                if to == KINDS[source.suffix]:
                    continue
                with self.subTest(source=source.name, to=to):
                    expected, got = self.written(source, to)
                    self.assertEqual(len(got), len(expected))
                    self.assertTrue(got == expected, "the core's bytes differ from the reference's")

    def test_a_glbs_texture_and_animation_are_not_carried_by_either(self) -> None:
        for source in self.fixtures:
            if source.suffix == ".glb":
                for to in ("stl", "3mf"):
                    expected, _got = self.written(source, to)
                    self.assertNotIn(b"PNG", expected)
                    self.assertNotIn(b"wave", expected)


class RefusalsAreTheReferences(ConversionTestCase):
    def refusal(self, path: Path, to: str) -> tuple[str, str]:
        try:
            reference.convert(path, self.folder / f"out.{to}")
            expected = ""
        except Exception as error:  # noqa: BLE001 - the reference's refusal, whatever its type
            expected = str(error)
        with self.assertRaises(cad_occt.Refused) as caught:
            cad_occt.convert(path.read_bytes(), KINDS[path.suffix], to, name=path.name)
        return expected, str(caught.exception)

    def test_each_refusal_is_said_as_the_reference_says_it(self) -> None:
        made = self.folder / "refused"
        made.mkdir(exist_ok=True)
        cases = [(self.fixtures[0], "stl"), (self.fixtures[3], "3mf"), (self.fixtures[6], "glb"),
                 (parts_3mf(made / "cubits.3mf", "cubit"), "stl"),
                 (package(made / "empty.3mf", HEAD.format(unit="millimeter") + "<resources/><build/></model>"), "glb")]
        short = made / "short.stl"
        short.write_bytes(b"\0" * 40)
        cases.append((short, "glb"))
        notzip = made / "notzip.3mf"
        notzip.write_bytes(b"not a zip at all")
        cases.append((notzip, "stl"))
        squeezed = made / "squeezed.glb"
        glb_file(squeezed, {"asset": {"version": "2.0"}, "extensionsUsed": ["KHR_draco_mesh_compression"]}, b"")
        cases.append((squeezed, "stl"))
        nothing = made / "nothing.glb"
        glb_file(nothing, {"asset": {"version": "2.0"}, "scenes": [{"nodes": []}]}, b"")
        cases.append((nothing, "stl"))
        for path, to in cases:
            with self.subTest(source=path.name, to=to):
                expected, got = self.refusal(path, to)
                self.assertEqual(got, expected)


if __name__ == "__main__":
    unittest.main()
