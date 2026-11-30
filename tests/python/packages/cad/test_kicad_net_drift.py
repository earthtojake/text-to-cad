"""``kicad_pcb.edit``'s check of the nets KiCad moved (``cad.kicad._drift``), on nets of the test's own.

KiCad gives copper the net of a pad it overlaps when it loads and commits a board; the edit holds each track, via,
copper shape and zone KiCad holds at the save to the net the block asked for, else the one it had as the block began,
and names each that differs. This is the comparison and the line it is said in, with no KiCad: the nets stand as
KiPy's board would list them by item id. What KiCad really does, and the pad or the moved item each is named with,
is ``tests/python/packages/kicad/test_edit.py``'s.
"""

from __future__ import annotations

import unittest

from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")

from cad.kicad._drift import NetChange, Watch  # noqa: E402

VIA, RING, LONE, MADE = "a1", "a2", "a3", "a4"
# As the block began: a ground via clear of every pad, a ground polygon, and a ground via of its own; the pads carry
# VBUS, GND and LED.
BEGAN = {VIA: "GND", RING: "GND", LONE: "GND"}
PADS = {"VBUS", "GND", "LED"}


def held(**nets: str | None) -> dict:
    """The watched items as KiPy's board holds them at the save, ``{uuid: (kind, net, item)}``."""
    kinds = {VIA: "via", RING: "shape", LONE: "via", MADE: "via"}
    return {uuid: (kinds[uuid], net, None) for uuid, net in nets.items()}


class NetDrift(unittest.TestCase):
    def watch(self, began: dict | None = None, **asked: str | None) -> Watch:
        watch = Watch()
        watch.began = dict(BEGAN if began is None else began)
        watch.asked = dict(asked)
        return watch

    def test_an_item_kicad_moved_is_one_and_one_it_kept_is_not(self) -> None:
        self.assertEqual([(VIA, "GND", "VBUS"), (RING, "GND", "VBUS")],
                         self.watch().moved(held(a1="VBUS", a2="VBUS", a3="GND"), PADS))

    def test_a_net_the_block_asked_for_is_no_change_and_one_kicad_overrode_is(self) -> None:
        watch = self.watch(a3="LED")
        self.assertEqual([], watch.moved(held(a1="GND", a2="GND", a3="LED"), PADS))
        watch.asked[MADE] = "GND"  # a via the block made on GND, taken onto a pad's net all the same
        self.assertEqual([(MADE, "GND", "VBUS")], watch.moved(held(a1="GND", a2="GND", a3="LED", a4="VBUS"), PADS))

    def test_a_net_renamed_whole_a_netless_item_and_one_kicad_made_or_the_block_deleted_are_no_change(self) -> None:
        self.assertEqual([], self.watch().moved(held(a1="/GND", a2="/GND", a3="/GND"), {"VBUS", "/GND", "LED"}),
                         "a netlist's rename: GND is gone")
        self.assertEqual([], self.watch({**BEGAN, LONE: None}).moved(held(a1="GND", a2="GND", a3="LED"), PADS),
                         "KiCad naming a netless via by what it touches is how it connects one")
        self.assertEqual([], self.watch().moved(held(a1="GND", a4="VBUS"), PADS), "a teardrop's zone, a deleted via")

    def test_a_change_is_said_with_the_pad_or_the_moved_item_and_what_to_do(self) -> None:
        on_pad = NetChange("via", VIA, f"#via:{VIA}", "GND", "VBUS", pad="#R1.1")
        self.assertTrue(on_pad.line("blinky.kicad_pcb").startswith(
            f"warning: blinky.kicad_pcb: KiCad saved via #via:{VIA} on VBUS, not GND: it overlaps pad #R1.1 of VBUS; "
            "move it clear"), on_pad.line("blinky.kicad_pcb"))
        joined = NetChange("shape", RING, f"#shape:{RING}", "GND", "VBUS", joined=f"#via:{VIA}")
        self.assertIn(f"it touches #via:{VIA}, which KiCad moved too", joined.line("blinky.kicad_pcb"))
        self.assertEqual({"kind", "id", "ref", "was", "now", "pad", "joined"}, set(joined.as_data()))


if __name__ == "__main__":
    unittest.main()
