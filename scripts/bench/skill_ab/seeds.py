"""The seeds a task's ``seed:`` names: the fault or the starting point a task's request is about, made in a run's
``work`` folder from the fixtures copied there, when the runs are laid out. A seeded board is made from a sample
every time and never committed.

A seed edits the files' text, each edit at an anchor it finds exactly once (a sample that changed under it stops
the seed with the anchor it lost), and returns the boards whose copper pours must be refilled, which
``skill_ab.py`` has KiCad do (``cad run``). Every new item has a fixed uuid, so a seed makes the same files each
time. The standard library alone, as ``skill_ab.py``.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
#: The segment a new track is written as, in the samples' board format.
SEGMENT = """\t(segment
\t\t(start {start[0]:g} {start[1]:g})
\t\t(end {end[0]:g} {end[1]:g})
\t\t(width {width:g})
\t\t(layer "F.Cu")
\t\t(net "{net}")
\t\t(uuid "{uuid}")
\t)
"""
END = "\t(embedded_fonts no)\n)"


class Board:
    """A board's text, edited in memory and written back by ``save``."""

    def __init__(self, path: Path):
        self.path, self.text = path, path.read_text(encoding="utf-8")

    def item(self, uuid: str) -> tuple[int, int]:
        """Where the top-level item (a segment, a via, a footprint) whose own uuid is ``uuid`` starts and ends."""
        anchor = f'\n\t\t(uuid "{uuid}")\n'
        if self.text.count(anchor) != 1:
            raise SystemExit(f"{self.path.name}: no item with uuid {uuid} (the sample changed: update the seed)")
        at = self.text.index(anchor)
        return self.text.rindex("\n\t(", 0, at) + 1, self.text.index("\n\t)\n", at) + 4

    def drop(self, *uuids: str) -> None:
        for uuid in uuids:
            start, end = self.item(uuid)
            self.text = self.text[:start] + self.text[end:]

    def change(self, uuid: str, old: str, new: str) -> None:
        """``old`` replaced by ``new`` in the item ``uuid``, where it is once."""
        start, end = self.item(uuid)
        block = self.text[start:end]
        if block.count(old) != 1:
            raise SystemExit(f"{self.path.name}: {old!r} is not once in the item {uuid} "
                             "(the sample changed: update the seed)")
        self.text = self.text[:start] + block.replace(old, new) + self.text[end:]

    def add(self, net: str, width: float, points: list[tuple[float, float]], *uuids: str) -> None:
        """A track on ``net`` through ``points``, on F.Cu: a segment from each point to the next, with its uuid."""
        if self.text.count(END) != 1 or len(uuids) != len(points) - 1:
            raise SystemExit(f"{self.path.name}: its end is not {END!r} (the board format changed: update the seed)")
        segments = "".join(SEGMENT.format(start=a, end=b, width=width, net=net, uuid=uuid)
                           for a, b, uuid in zip(points, points[1:], uuids))
        self.text = self.text.replace(END, segments + END)

    def save(self) -> Path:
        self.path.write_text(self.text, encoding="utf-8", newline="")
        return self.path


def pcb_place(work: Path) -> list[Path]:
    """usb_uart with C3, U1's 3V3 decoupler, moved from beside U1.6 (17.35, 8.95) to (25, 15), its rotation kept;
    its two +3V3 tracks to U1.6, the GND stub from C3.2 and that stub's via (16.575, 7.95) removed."""
    board = Board(work / "usb_uart.kicad_pcb")
    board.drop("a82758e9-a171-430a-b4ee-21d9f6302347", "b1e615a7-0bf6-4cf8-a83b-104d5508f5e9",
               "7c5f5554-f0ac-4ed3-bc1e-c1dc79d86ccd", "37767bb4-b26e-4109-b078-a91533edcf10")
    board.change("aa2f27dc-fa9f-45c4-a3ee-7e32055be3c8", "(translate 17.35 8.95)", "(translate 25 15)")
    return [board.save()]


def pcb_route(work: Path) -> list[Path]:
    """pi_servo_hat with all five RXD tracks (J1.10 to R4.1 to U2.4) removed."""
    board = Board(work / "pi_servo_hat.kicad_pcb")
    board.drop("0783a3cc-4065-4904-bd2a-967c2f0a64b1", "319d05b1-b585-4478-ab71-d117057f9588",
               "82d86c2a-8c5e-4f04-bd49-63258dede01c", "85199bee-cb03-43a7-b699-23b9af7473a6",
               "d091ec5d-2bc3-41a8-8f86-62e9477fdf23")
    return [board.save()]


def pcb_review(work: Path) -> list[Path]:
    """servo_power with five faults: (1) the GND via at (33.782, 11.69) moved to (32.869, 12.603), 0.08 mm from
    S2's diagonal; (2) C1, U1's input capacitor, moved 3 mm right to (24.85, 13.55), its +5V track, GND stub and
    via following it; (3) C2's silkscreen reference moved onto U1's body at (16.5, 10.4); (4) LED's straight run
    from R3.2 to D1.2 (1.56 mm) made a hook out to x = 7.6; (5) C2.2's GND stub and via (13.2, 4.6) removed."""
    board = Board(work / "servo_power.kicad_pcb")
    board.change("558fa916-4ec9-4c9c-9fb4-c45cc8e435ed", "(at 33.782102 11.69)", "(at 32.869 12.603)")
    board.change("00e899d9-047a-4b53-b7e0-6eb3fc1f290b", "(end 20.9 13.55)", "(end 23.9 13.55)")
    board.change("17ba3d81-3916-4016-be82-8a570b509287", "(start 22.8 13.55)\n\t\t(end 24.2 13.55)",
                 "(start 25.8 13.55)\n\t\t(end 26.9 13.55)")
    board.change("b9b47d66-2d09-4029-873e-2415960ab569", "(at 24.2 13.55)", "(at 26.9 13.55)")
    board.change("b7c14ba9-6c83-49b3-8178-f6ee81812c94", "(translate 21.85 13.55)", "(translate 24.85 13.55)")
    # C2 is at (15.55, 4.6) turned 180 degrees: its reference's own (-0.95, -5.8) is the board's (16.5, 10.4).
    board.change("3dff204f-262a-4633-8c71-865922948126", '(property "Reference" "C2"\n\t\t\t(at 0 2.1 180)',
                 '(property "Reference" "C2"\n\t\t\t(at -0.95 -5.8 180)')
    board.drop("895c235f-dc4f-456d-8928-97febc7e2fb2")
    board.add("LED", 0.25, [(10.375, 7.25), (7.6, 7.25), (7.6, 8.8125), (10.375, 8.8125)],
              "1a4549ca-07af-4976-93a9-9aa01d41dd63", "13767667-52ff-4870-b9cc-b93d8c13bb46",
              "b37c942a-96a3-4edc-ae22-dce38b318760")
    board.drop("0a5235b3-284f-42bd-aacb-1c86da066e6d", "e35f39a3-e998-47d9-9896-bd58b35375d4")
    return [board.save()]


def pcb_pick_track(work: Path) -> list[Path]:
    """servo_power with +3V3's run into J5.4 crowding J5.5 (GND): its straight part ends at (20.7, 7.25), and
    the diagonal from there to (23.75, 4.2), the segment the request names, passes 0.25 mm from
    J5.5's pad, with a stub on into J5.4."""
    board = Board(work / "servo_power.kicad_pcb")
    board.change("cb1644a4-07fd-4b7a-ad85-4d81a2f9e4a0", "(end 21.33 7.25)", "(end 20.7 7.25)")
    board.drop("38ca183e-9a08-4ede-8bd3-2e03a59d24e2")
    board.add("+3V3", 0.5, [(20.7, 7.25), (23.75, 4.2), (24.38, 4.2)],
              "7a3e5f0c-2b91-4d6a-9c1e-5f2d8b4a6e13", "92dd605e-c546-4834-aa64-bb74ccc6f09f")
    return [board.save()]


def pcb_schematic(work: Path) -> list[Path]:
    """The two-sheet divider the tests' schematic generator writes (``tests/python/support/kicad_schematic.py``),
    with its three symbol libraries and a sym-lib-table naming them."""
    sys.path.insert(0, str(REPO / "tests" / "python" / "support"))
    import kicad_schematic

    kicad_schematic.write_schematic(work)
    rows = "".join(f'  (lib (name "{lib}")(type "KiCad")(uri "${{KIPRJMOD}}/{lib}.kicad_sym")(options "")(descr ""))\n'
                   for lib in kicad_schematic.write_symbol_libraries(work))
    (work / "sym-lib-table").write_text(f"(sym_lib_table\n  (version 7)\n{rows})\n", encoding="utf-8")
    return []
