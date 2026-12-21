"""``@assembly_guide``: steps drawn from an assembly's own parts, and the guide.json beside them.

The assembly is built here so every expected fact is known from the construction: a plate, a block that
drops onto it from 40 mm above, and four 20 mm pins that go in along their own axis. The pins are marked
``true_size``, so their 1:1 side view is 20 mm long plus the drawing's margin.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tests.python.support.tmp_root import temporary_directory


def _parts():
    from build123d import Align, Box, Cylinder, Pos

    low = (Align.CENTER, Align.CENTER, Align.MIN)
    plate = Box(60, 40, 4, align=low)
    block = Pos(0, 0, 4) * Box(20, 20, 10, align=low)
    pins = [Pos(x, y, 4) * Cylinder(1.5, 20, align=low) for x in (-24, 24) for y in (-14, 14)]
    return plate, block, pins


def _guide():
    from cad.assembly_guide import Guide

    plate, block, pins = _parts()
    guide = Guide("Test block", base=[plate])
    guide.step("Drop the block on", note="Square to the edges.").add(block, item="A", name="block", move=(0, 0, 40))
    step = guide.step("Pins in", view="iso-left")
    step.add(pins, item="B", name="pin 3x20", bom="pins-3x20", move=(0, 0, 30), true_size=True)
    return guide


class AssemblyGuideTest(unittest.TestCase):
    def test_writes_steps_items_and_the_guide_json(self) -> None:
        from cad.assembly_guide import assembly_guide

        with temporary_directory(prefix="assembly-guide-") as tmp:
            out = Path(tmp) / "guide"
            written = assembly_guide(out=out)(_guide)()
            names = sorted(p.name for p in written)
            self.assertEqual(names, ["guide.json", "item-A.svg", "item-B-1to1.svg", "item-B.svg",
                                     "step-01.svg", "step-02.svg"])
            doc = json.loads((out / "guide.json").read_text(encoding="utf-8"))
            self.assertEqual([s["title"] for s in doc["steps"]], ["Drop the block on", "Pins in"])
            self.assertEqual(doc["steps"][1]["items"], [{"id": "B", "qty": 4}])
            pin = next(i for i in doc["items"] if i["id"] == "B")
            self.assertEqual((pin["qty"], pin["bom"], pin["length_mm"]), (4, "pins-3x20", 20.0))
            step = (out / "step-02.svg").read_text(encoding="utf-8")
            # one balloon for the four pins, and a dashed line for each
            self.assertEqual(step.count(">B</text>"), 1)
            self.assertEqual(step.count("<line x1=") - step.count('stroke-width="1.2"/>'), 4)
            self.assertIn('width="22.00mm"', (out / "item-B-1to1.svg").read_text(encoding="utf-8"))

    def test_bytes_are_a_function_of_the_content(self) -> None:
        from cad.assembly_guide import assembly_guide

        with temporary_directory(prefix="assembly-guide-") as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            assembly_guide(out=a)(_guide)()
            assembly_guide(out=b)(_guide)()
            for f in sorted(a.iterdir()):
                self.assertEqual(f.read_bytes(), (b / f.name).read_bytes(), f.name)

    def test_a_later_step_is_drawn_against_what_came_before(self) -> None:
        from cad.assembly_guide import Guide, _write

        plate, block, pins = _parts()
        with temporary_directory(prefix="assembly-guide-") as tmp:
            g = Guide("g", base=[plate])
            g.step("block").add(block, item="A", move=(0, 0, 40))
            g.step("pins").add(pins[:1], item="B", move=(0, 0, 30))
            _write(g, Path(tmp))
            grey = (Path(tmp) / "step-02.svg").read_text(encoding="utf-8").split('stroke="#a3a3a3"')
            # the block fitted in step 1 is part of step 2's grey context
            self.assertGreater(len(grey[1]) + len(grey[2]), 400)

    def test_refusals(self) -> None:
        from cad.assembly_guide import Guide, _write

        plate, block, pins = _parts()
        g = Guide("g")
        with self.assertRaisesRegex(ValueError, "unknown view"):
            g.step("x", view="sideways")
        with self.assertRaisesRegex(ValueError, "needs a title"):
            g.step("  ")
        step = g.step("x")
        with self.assertRaisesRegex(ValueError, "1-3 letters"):
            step.add(block, item="A-1")
        with self.assertRaisesRegex(ValueError, "finite"):
            step.add(block, item="A", move=(0, 0, float("nan")))
        step.add(block, item="A", name="block")
        with self.assertRaisesRegex(ValueError, "two parts under one letter"):
            step.add(pins, item="A", name="pin")
        g.step("empty")
        with temporary_directory(prefix="assembly-guide-") as tmp, self.assertRaisesRegex(ValueError, "adds nothing"):
            _write(g, Path(tmp))
        with temporary_directory(prefix="assembly-guide-") as tmp, self.assertRaisesRegex(TypeError, "returns a Guide"):
            _write("not a guide", Path(tmp))


if __name__ == "__main__":
    unittest.main()
