"""``cad.orcaslicer``: complete OrcaSlicer presets for its command line, and the thumbnails of its G-code.

OrcaSlicer's command line slices with defaults when a preset only holds its differences from a parent, and
refuses a process whose ``compatible_printers`` doesn't name the printer (it ignores compatibility conditions).
These tests build a tiny profile tree of their own, shaped like Orca's, and never read this computer's own
OrcaSlicer folders: the home, the app's profiles and the variables that name config folders are the test's.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")

from cad import orcaslicer  # noqa: E402
from cad._internal.refused import ArgumentRefused  # noqa: E402
from cad.orcaslicer import _presets, _thumbnails  # noqa: E402


def write(root: Path, relative: str, data: dict) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def profile_tree(root: Path) -> None:
    system = {"from": "system", "instantiation": "true"}
    write(root, "Acme/machine/common.json", {"type": "machine", "name": "acme_common", "instantiation": "false",
                                             "bed_shape": "0x0,200x200", "printer_notes": "ACME"})
    write(root, "Acme/machine/acme.json", {"type": "machine", "name": "Acme One 0.4 nozzle", "inherits": "acme_common",
                                           "nozzle_diameter": ["0.4"], **system})
    write(root, "Acme/process/common.json", {"type": "process", "name": "acme_process", "instantiation": "false",
                                             "wall_loops": "2", "compatible_printers_condition": "printer_notes=~/.*ACME.*/"})
    write(root, "Acme/process/fine.json", {"type": "process", "name": "0.20mm @Acme", "inherits": "acme_process",
                                           "layer_height": "0.2", "compatible_printers": [], **system})
    write(root, "Library/filament/pla.json", {"type": "filament", "name": "Generic PLA", "nozzle_temperature": ["210"], **system})
    # A user's saved preset: only its differences, and the system preset it comes from.
    write(root, "user/default/process/mine.json", {"type": "process", "name": "My 0.20mm", "from": "User",
                                                   "inherits": "0.20mm @Acme", "wall_loops": "3"})


class OrcaSlicerPresets(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.home = self.root / "home"
        self.home.mkdir()
        # Nothing of this computer's OrcaSlicer: its home, its config variables and the app's own profiles are ours.
        environ = {key: value for key, value in os.environ.items()
                   if key not in ("APPDATA", "XDG_CONFIG_HOME", "ProgramFiles")}
        for patch in (mock.patch.dict(os.environ, environ, clear=True),
                      mock.patch.object(Path, "home", classmethod(lambda cls: self.home)),
                      mock.patch.object(_presets, "app_profiles", lambda: [])):
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_saved_preset_is_merged_with_every_parent(self) -> None:
        profile_tree(self.root)
        found, _ = _presets.index([self.root])
        process, system = _presets.merged(found, "process", "My 0.20mm")
        self.assertEqual((process["layer_height"], process["wall_loops"]), ("0.2", "3"))
        self.assertEqual(system, "0.20mm @Acme")

    def test_includes_are_merged_between_the_parent_and_the_preset(self) -> None:
        # Bambu machine presets include their own G-code templates (#1093): without them the merged
        # preset keeps the generic parent's G-code, which can move outside the printer's bed.
        system = {"from": "system", "instantiation": "true"}
        write(self.root, "BBL/machine/common-template.json",
              {"type": "machine", "name": "common template", "instantiation": "false",
               "time_lapse_gcode": "included common"})
        write(self.root, "BBL/machine/common.json",
              {"type": "machine", "name": "bbl_common", "instantiation": "false",
               "include": ["common template"], "machine_start_gcode": "generic start",
               "machine_end_gcode": "generic end", "printer_notes": "common"})
        write(self.root, "BBL/machine/start-base.json",
              {"type": "machine", "name": "start base", "instantiation": "false",
               "machine_start_gcode": "printer start", "layer_change_gcode": "generic layer"})
        write(self.root, "BBL/machine/start.json",
              {"type": "machine", "name": "printer template start", "instantiation": "false",
               "inherits": "start base", "layer_change_gcode": "printer layer"})
        write(self.root, "BBL/machine/end.json",
              {"type": "machine", "name": "printer template end", "instantiation": "false",
               "machine_end_gcode": "template end"})
        write(self.root, "BBL/machine/printer.json",
              {"type": "machine", "name": "Printer 0.4 nozzle", "inherits": "bbl_common",
               "include": ["printer template start", "printer template end"],
               "machine_end_gcode": "printer end", **system})
        found, _ = _presets.index([self.root])
        machine, system_name = _presets.merged(found, "machine", "Printer 0.4 nozzle")
        self.assertEqual((machine["machine_start_gcode"], machine["layer_change_gcode"],
                          machine["machine_end_gcode"], machine["time_lapse_gcode"]),
                         ("printer start", "printer layer", "printer end", "included common"))
        self.assertNotIn("include", machine)
        self.assertEqual(system_name, "Printer 0.4 nozzle")

    def test_an_include_that_cannot_be_found_is_refused(self) -> None:
        write(self.root, "BBL/machine/printer.json",
              {"type": "machine", "name": "Printer 0.4 nozzle", "include": ["missing template"],
               "from": "system", "instantiation": "true"})
        found, _ = _presets.index([self.root])
        with self.assertRaisesRegex(ArgumentRefused,
                                    "Can't resolve include 'missing template' of machine preset "
                                    "'Printer 0.4 nozzle'"):
            _presets.merged(found, "machine", "Printer 0.4 nozzle")

    def test_an_include_chain_that_never_ends_is_refused(self) -> None:
        write(self.root, "Loop/machine/loop.json",
              {"type": "machine", "name": "Loop", "include": ["Loop"]})
        found, _ = _presets.index([self.root])
        with self.assertRaisesRegex(ArgumentRefused, "Can't resolve include 'Loop' of machine preset 'Loop'"):
            _presets.merged(found, "machine", "Loop")

    def inside(self) -> None:
        """The test's folder made the current one, so a relative path to it is on its drive (Windows: the checkout
        and the temporary folder can be on two drives, which no relative path joins); the folder before put back
        first, before the folder goes."""
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.home)

    def test_relative_preset_file_resolves_an_absolute_index(self) -> None:
        profile_tree(self.root)
        self.inside()
        found, _ = _presets.index([self.root])
        relative = os.path.relpath(self.root / "user/default/process/mine.json")
        process, system = _presets.merged(found, "process", relative)
        self.assertEqual((process["layer_height"], process["wall_loops"]), ("0.2", "3"))
        self.assertEqual(system, "0.20mm @Acme")

    def test_absolute_preset_file_resolves_a_relative_index(self) -> None:
        profile_tree(self.root)
        self.inside()
        found, _ = _presets.index([Path(os.path.relpath(self.root))])
        process, _ = _presets.merged(found, "process", str(self.root / "user/default/process/mine.json"))
        self.assertEqual(process["layer_height"], "0.2")

    def test_the_listing_shows_only_selectable_presets(self) -> None:
        profile_tree(self.root)
        listed = orcaslicer.presets("machine", profiles=(str(self.root),))
        self.assertEqual(("machine", ("Acme One 0.4 nozzle",)), (listed.kind, listed.names))
        self.assertEqual(("0.20mm @Acme", "My 0.20mm"), orcaslicer.presets("process", profiles=(str(self.root),)).names)
        self.assertEqual(("My 0.20mm",), orcaslicer.presets("process", match="my", profiles=(str(self.root),)).names)

    def test_written_presets_are_complete_and_name_the_printer(self) -> None:
        profile_tree(self.root / "profiles")
        written = orcaslicer.complete(printer="Acme One 0.4 nozzle", process="My 0.20mm", filament=("Generic PLA",),
                                      out=self.root / "out", profiles=(str(self.root / "profiles"),))
        out = (self.root / "out").resolve()
        self.assertEqual((out / "printer.json", out / "process.json", (out / "filament-1.json",)),
                         (written.printer, written.process, written.filaments))
        read = lambda path: json.loads(path.read_text(encoding="utf-8"))
        printer, process, filament = read(written.printer), read(written.process), read(written.filaments[0])
        self.assertEqual((printer["bed_shape"], printer["inherits"], printer["from"]),
                         ("0x0,200x200", "Acme One 0.4 nozzle", "User"))
        self.assertEqual((process["compatible_printers"], process["inherits"], process["wall_loops"]),
                         (["Acme One 0.4 nozzle"], "0.20mm @Acme", "3"))
        self.assertEqual((filament["compatible_printers"], filament["nozzle_temperature"]),
                         (["Acme One 0.4 nozzle"], ["210"]))

    def test_lists_presets_of_the_flatpak_build(self) -> None:
        profile_tree(self.home / ".var/app/com.orcaslicer.OrcaSlicer/config/OrcaSlicer/system")
        self.assertEqual(("Acme One 0.4 nozzle",), orcaslicer.presets("machine").names)

    def test_an_unknown_preset_name_is_refused_with_a_hint_and_nothing_is_written(self) -> None:
        profile_tree(self.root)
        found, _ = _presets.index([self.root])
        with self.assertRaises(ArgumentRefused) as raised:
            _presets.merged(found, "machine", "No Such Printer")
        self.assertIn("cad orcaslicer presets machine", str(raised.exception))
        with self.assertRaisesRegex(ArgumentRefused, "No filament preset named 'No Such PLA'"):
            orcaslicer.complete(printer="Acme One 0.4 nozzle", process="0.20mm @Acme", filament=("No Such PLA",),
                                out=self.root / "out", profiles=(str(self.root),))
        self.assertFalse((self.root / "out").exists(), "every preset is resolved before a file is written")

    def test_presets_kept_only_in_a_binary_cache_are_refused_by_name_not_listed_empty(self) -> None:
        # OrcaSlicer 2.5+ ships each vendor's system presets as one binary <vendor>.opc and no preset JSONs (#850)
        (self.root / "profiles").mkdir()
        (self.root / "profiles" / "BBL.opc").write_bytes(b"\x00opc")
        write(self.root, "profiles/blacklist.json", {"filaments": []})
        with self.assertRaises(ArgumentRefused) as raised:
            orcaslicer.presets("machine", profiles=(str(self.root / "profiles"),))
        self.assertIn("BBL.opc", str(raised.exception))
        self.assertIn("--profiles", str(raised.exception))
        # a user preset whose parent is in the cache: the refusal says where the parent is
        write(self.root, "profiles/user/machine/mine.json", {"type": "machine", "name": "My X1C", "from": "User",
                                                             "inherits": "Bambu Lab X1 Carbon 0.4 nozzle"})
        with self.assertRaisesRegex(ArgumentRefused, r"Can't resolve parent .*BBL\.opc"):
            orcaslicer.complete(printer="My X1C", process="any", filament=("any",), out=self.root / "out",
                                profiles=(str(self.root / "profiles"),))
        self.assertFalse((self.root / "out").exists())

    def test_with_presets_of_the_kind_a_cache_beside_them_changes_nothing(self) -> None:
        profile_tree(self.root)
        (self.root / "Other.opc").write_bytes(b"\x00opc")
        self.assertEqual((), orcaslicer.presets("machine", match="No Such", profiles=(str(self.root),)).names)
        self.assertEqual(("Acme One 0.4 nozzle",), orcaslicer.presets("machine", profiles=(str(self.root),)).names)
        with self.assertRaisesRegex(ArgumentRefused, "No machine preset named 'No Such Printer'.*Other.opc"):
            orcaslicer.complete(printer="No Such Printer", process="0.20mm @Acme", filament=("Generic PLA",),
                                out=self.root / "out", profiles=(str(self.root),))

    def test_a_parent_chain_that_never_ends_is_refused(self) -> None:
        write(self.root, "Loop/process/loop.json", {"type": "process", "name": "Loop", "inherits": "Loop"})
        found, _ = _presets.index([self.root])
        with self.assertRaisesRegex(ArgumentRefused, "Can't resolve parent 'Loop' of process preset 'Loop'"):
            _presets.merged(found, "process", "Loop")

    def test_presets_with_a_byte_order_mark_are_read(self) -> None:
        # Snapmaker ships its fdm_process_common.json so, and other vendors ship a parent of that name.
        profile_tree(self.root)
        write(self.root, "Other/process/common.json", {"type": "process", "name": "acme_process",
                                                       "instantiation": "false", "wall_loops": "5"})
        for relative in ("Acme/process/common.json", "Acme/process/fine.json"):
            path = self.root / relative
            path.write_text(path.read_text(encoding="utf-8"), encoding="utf-8-sig")
        found, selectable = _presets.index([self.root])
        self.assertIn(("process", "0.20mm @Acme"), selectable)
        process, _ = _presets.merged(found, "process", "0.20mm @Acme")
        self.assertEqual(process["wall_loops"], "2")

    def test_a_preset_file_that_fails_to_parse_is_named(self) -> None:
        profile_tree(self.root)
        (self.root / "Acme/process/broken.json").write_text("{", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()) as stderr:
            _presets.index([self.root])
        self.assertIn("broken.json", stderr.getvalue())

    def test_a_filament_several_vendors_ship_is_the_one_listing_the_printer(self) -> None:
        # Bambu Lab and Snapmaker both ship `Generic PETG`, each for its own printers. "Able" sorts first.
        profile_tree(self.root / "profiles")
        for vendor, printer in (("Able", "Able Two 0.4 nozzle"), ("Acme", "Acme One 0.4 nozzle")):
            write(self.root / "profiles", f"{vendor}/filament/petg.json",
                  {"type": "filament", "name": "Generic PETG", "from": "system", "instantiation": "true",
                   "compatible_printers": [printer], "filament_vendor": [vendor]})
        written = orcaslicer.complete(printer="Acme One 0.4 nozzle", process="0.20mm @Acme", filament=("Generic PETG",),
                                      out=self.root / "out", profiles=(str(self.root / "profiles"),))
        filament = json.loads(written.filaments[0].read_text(encoding="utf-8"))
        self.assertEqual(filament["filament_vendor"], ["Acme"])

    def test_a_preset_several_vendors_ship_and_none_lists_the_printer_is_the_nearest(self) -> None:
        profile_tree(self.root)
        for vendor in ("Able", "Acme"):
            write(self.root, f"{vendor}/filament/petg.json", {"type": "filament", "name": "Generic PETG"})
        found, _ = _presets.index([self.root])
        printer = ("Acme One 0.4 nozzle", self.root / "Acme/machine/acme.json")
        self.assertEqual(_presets.locate(found, "filament", "Generic PETG", printer),
                         self.root / "Acme/filament/petg.json")


# A G-code as OrcaSlicer's command line writes it: the header block, no thumbnail, and the settings at the end.
_GCODE = """; HEADER_BLOCK_START
; generated by OrcaSlicer 2.4.2 on 2026-12-09 at 10:00:00
; total layer number: 2
; HEADER_BLOCK_END

; external perimeters extrusion width = 0.45mm
G28
G1 Z0.2 F600
; printing object part.stl id:0 copy 0
G1 X10 Y10 E1
; CONFIG_BLOCK_START
; printer_model = Prusa CORE One
; thumbnails = 16x16/QOI, 313x173/QOI, 640x480/PNG, 40x20/JPG
; CONFIG_BLOCK_END
"""


def blocks_in(text: str) -> list[tuple[str, int, int, bytes, list[str]]]:
    """Each thumbnail block of a G-code as a printer reads it: its tag, its size, its decoded bytes and its rows."""
    import base64
    import re

    found = []
    for tag, width, height, length, body in re.findall(
            r"^; (thumbnail\S*) begin (\d+)x(\d+) (\d+)\n(.*?)^; \1 end$", text, re.M | re.S):
        rows = body.splitlines()
        data = "".join(row[2:] for row in rows)
        assert len(data) == int(length), (tag, len(data), length)
        found.append((tag, int(width), int(height), base64.b64decode(data), rows))
    return found


class GcodeThumbnails(unittest.TestCase):
    """``cad.orcaslicer.thumbnails``: a picture written into a G-code as its printer's screen reads it, at the sizes
    and in the formats the G-code's own setting names. Every picture is decoded back with Pillow."""

    def setUp(self) -> None:
        from PIL import Image

        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.gcode = self.root / "plate_1.gcode"
        self.gcode.write_text(_GCODE, encoding="utf-8", newline="\n")
        # A wide picture with a transparent margin, as a snapshot made transparent is: red on nothing.
        picture = Image.new("RGBA", (200, 100), (0, 0, 0, 0))
        picture.paste((200, 30, 30, 255), (20, 20, 180, 80))
        self.image = self.root / "part.png"
        picture.save(self.image)

    def test_the_qoi_encoder_is_read_back_pixel_for_pixel(self) -> None:
        import random

        from PIL import Image

        Image.init()
        rng = random.Random(7)
        width, height = 97, 41
        pixels = []
        for index in range(width * height):
            kind = index // 400 % 6
            previous = pixels[-1] if pixels else (0, 0, 0, 255)
            if kind == 0:  # runs longer than 62
                pixel = (10, 20, 30, 255)
            elif kind == 1:  # small differences: QOI_OP_DIFF, with wrap-around at 0 and 255
                pixel = tuple((value + rng.choice((-2, -1, 0, 1))) % 256 for value in previous[:3]) + (previous[3],)
            elif kind == 2:  # larger differences: QOI_OP_LUMA
                dg = rng.randint(-32, 31)
                pixel = ((previous[0] + dg + rng.randint(-8, 7)) % 256, (previous[1] + dg) % 256,
                         (previous[2] + dg + rng.randint(-8, 7)) % 256, previous[3])
            elif kind == 3:  # a few colours again and again: QOI_OP_INDEX
                pixel = rng.choice(((255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255), (9, 9, 9, 255)))
            elif kind == 4:  # anything: QOI_OP_RGB
                pixel = (rng.randrange(256), rng.randrange(256), rng.randrange(256), previous[3])
            else:  # alpha changes: QOI_OP_RGBA
                pixel = (rng.randrange(256), rng.randrange(256), rng.randrange(256), rng.randrange(256))
            pixels.append(pixel)
        raw = bytes(value for pixel in pixels for value in pixel)
        encoded = _thumbnails.qoi(raw, width, height)
        self.assertEqual((encoded[:4], encoded[-8:]), (b"qoif", b"\x00" * 7 + b"\x01"))
        with Image.open(io.BytesIO(encoded)) as decoded:
            self.assertEqual(("QOI", (width, height)), (decoded.format, decoded.size))
            self.assertEqual(raw, decoded.convert("RGBA").tobytes())
        # One pixel, and a run that ends the image.
        for raw, size in ((bytes((1, 2, 3, 4)), (1, 1)), (bytes((5, 5, 5, 255)) * 200, (20, 10))):
            with Image.open(io.BytesIO(_thumbnails.qoi(raw, *size))) as decoded:
                self.assertEqual(raw, decoded.convert("RGBA").tobytes())

    def test_the_sizes_are_the_g_code_s_own_setting_or_those_given(self) -> None:
        self.assertEqual([(16, 16, "QOI"), (313, 173, "QOI"), (640, 480, "PNG"), (40, 20, "JPG")],
                         _thumbnails.sizes((), _GCODE))
        # As OrcaSlicer reads it: PNG where no format is named, in any case, spaces anywhere.
        self.assertEqual([(96, 96, "PNG"), (300, 300, "QOI")],
                         _thumbnails.sizes((), "; thumbnails = 96x96, 300 x 300/qoi\n"))
        self.assertEqual([(48, 48, "PNG"), (10, 10, "JPG")], _thumbnails.sizes(("48x48/PNG", "10x10/JPG"), _GCODE))
        self.assertEqual([(48, 48, "PNG"), (10, 10, "JPG")], _thumbnails.sizes(("48x48,10x10/JPG",), ""))
        for given, text, said in (
                ((), "G28\n", "names no thumbnails"),
                ((), "; thumbnails = \n", "names no thumbnails"),
                (("300x300/BTT_TFT",), "", "BTT_TFT, which is not written: the formats are PNG, JPG, QOI"),
                (("1000x10",), "", "out of range"),
                (("big",), "", "'big' is not a size"),
                ((), "; thumbnails = 0x0/PNG\n", "the G-code's 'thumbnails' setting: '0x0/PNG' is out of range")):
            with self.subTest(given=given, text=text), self.assertRaisesRegex(ArgumentRefused, said):
                _thumbnails.sizes(given, text)

    def test_a_g_code_gets_every_thumbnail_its_setting_names_after_its_header(self) -> None:
        from PIL import Image

        Image.init()
        written = orcaslicer.thumbnails(self.gcode, image=self.image)
        self.assertEqual((self.gcode.resolve(), ("16x16/QOI", "313x173/QOI", "640x480/PNG", "40x20/JPG"), 0),
                         (written.path, written.sizes, written.replaced))
        self.assertEqual([f"{self.gcode.resolve()}: 16x16/QOI, 313x173/QOI, 640x480/PNG, 40x20/JPG"],
                         written.human_lines())
        text = self.gcode.read_text(encoding="utf-8")
        found = blocks_in(text)
        self.assertEqual([("thumbnail_QOI", 16, 16), ("thumbnail_QOI", 313, 173), ("thumbnail", 640, 480),
                          ("thumbnail_JPG", 40, 20)], [block[:3] for block in found])
        for tag, width, height, data, rows in found:
            self.assertTrue(all(row.startswith("; ") and len(row) <= 80 for row in rows), tag)
            with Image.open(io.BytesIO(data)) as picture:
                self.assertEqual(({"thumbnail_QOI": "QOI", "thumbnail": "PNG", "thumbnail_JPG": "JPEG"}[tag],
                                  (width, height)), (picture.format, picture.size))
                rgba = picture.convert("RGBA")
                # The picture is scaled to fit and centred: the middle is the part, and a PNG's or a QOI's corner
                # is transparent, where the printer's screen draws its own background.
                red, green, blue, _alpha = rgba.getpixel((width // 2, height // 2))
                self.assertGreater(red, 150)
                self.assertLess(green, 90)
                if tag != "thumbnail_JPG":
                    self.assertEqual(0, rgba.getpixel((0, 0))[3])
        # Where OrcaSlicer's app puts them: each in its own block, after the header block; the rest as it was.
        self.assertTrue(text.startswith("; HEADER_BLOCK_START\n"))
        self.assertIn("; HEADER_BLOCK_END\n\n; THUMBNAIL_BLOCK_START\n\n;\n; thumbnail_QOI begin 16x16 ", text)
        self.assertEqual(4, text.count("; THUMBNAIL_BLOCK_START\n"))
        self.assertEqual(4, text.count("; THUMBNAIL_BLOCK_END\n\n"))
        self.assertEqual(_GCODE, _thumbnails.insert(text, "")[0])

    def test_a_second_run_replaces_the_thumbnails_and_changes_nothing_else(self) -> None:
        orcaslicer.thumbnails(self.gcode, image=self.image)
        first = self.gcode.read_bytes()
        again = orcaslicer.thumbnails(self.gcode, image=self.image)
        self.assertEqual(4, again.replaced)
        self.assertEqual(first, self.gcode.read_bytes())
        # Blocks another writer left, as PrusaSlicer and a script of our own laid them out: at the top, between bare
        # ';' lines, with no THUMBNAIL_BLOCK lines. Each is replaced, and nothing of the G-code goes with them.
        old = (";\n; thumbnail begin 4x4 8\n; AAAAAAAA\n; thumbnail end\n;\n"
               "; thumbnail_QOI begin 2x2 4\n; AAAA\n; thumbnail_QOI end\n;\n\n")
        self.gcode.write_text(old + _GCODE, encoding="utf-8", newline="\n")
        replaced = orcaslicer.thumbnails(self.gcode, image=self.image, size=("8x8",))
        self.assertEqual((2, ("8x8/PNG",)), (replaced.replaced, replaced.sizes))
        text = self.gcode.read_text(encoding="utf-8")
        self.assertEqual([("thumbnail", 8, 8)], [block[:3] for block in blocks_in(text)])
        self.assertEqual(_GCODE, _thumbnails.insert(text, "")[0])

    def test_a_g_code_with_no_header_block_gets_them_at_the_top(self) -> None:
        self.gcode.write_bytes(b"; thumbnails = 8x8/QOI\nG28 ; caf\xe9 \xff\n")
        orcaslicer.thumbnails(self.gcode, image=self.image)
        raw = self.gcode.read_bytes()
        self.assertTrue(raw.startswith(b"; THUMBNAIL_BLOCK_START\n"))
        # Bytes that are not UTF-8, in a comment, are written back as they were.
        self.assertTrue(raw.endswith(b"; THUMBNAIL_BLOCK_END\n\n; thumbnails = 8x8/QOI\nG28 ; caf\xe9 \xff\n"))

    def test_what_it_cannot_write_is_refused_and_the_file_left_as_it_was(self) -> None:
        not_a_picture = self.root / "part.txt"
        not_a_picture.write_text("no", encoding="utf-8")
        with self.assertRaisesRegex(ArgumentRefused, "not a picture this can read"):
            orcaslicer.thumbnails(self.gcode, image=not_a_picture)
        with self.assertRaisesRegex(ArgumentRefused, "COLPIC, which is not written"):
            orcaslicer.thumbnails(self.gcode, image=self.image, size=("300x300/ColPic",))
        self.assertEqual(_GCODE, self.gcode.read_text(encoding="utf-8"))
        self.assertEqual({self.gcode.name, self.image.name, not_a_picture.name},
                         {path.name for path in self.root.iterdir()}, "no temporary file is left")


if __name__ == "__main__":
    unittest.main()
