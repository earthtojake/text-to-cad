"""``cad.orcaslicer``: the orcaslicer integration -- what OrcaSlicer's command line leaves out: complete presets
for it to slice with, and the printer-screen thumbnails of the G-code it writes.

OrcaSlicer stores a preset as its differences from a parent (``inherits``) and any templates it ``include``s,
and its command line neither fills those settings in nor reads compatibility conditions: given a preset as
OrcaSlicer saved it, it slices with defaults, and it refuses a process whose ``compatible_printers`` does not
name the printer. That is what is missing without us, and all this integration adds:

- ``presets(kind, match=...)`` lists the presets a person can select, of one kind (``machine``, ``process`` or
  ``filament``), from their own OrcaSlicer folders and the app's built-in profiles: ``cad orcaslicer presets``.
- ``complete(printer=..., process=..., filament=(...), out=...)`` writes a printer, a process and each filament
  complete into a folder -- every parent and include merged in, the process and filaments naming the printer as
  compatible, each saved as a user preset that ``inherits`` its system preset -- as ``printer.json``,
  ``process.json`` and ``filament-N.json``, ready for OrcaSlicer's ``--load-settings`` and
  ``--load-filaments``: ``cad orcaslicer complete``.

- ``thumbnails(gcode, image=...)`` writes a picture into a G-code as the thumbnails the printer's screen shows in
  its file list, at the sizes and in the formats (PNG, JPG, QOI) the G-code's own ``thumbnails`` setting names:
  ``cad orcaslicer thumbnails``. OrcaSlicer's app draws them from its 3D view, and its command line, which has
  none, writes the setting and no picture. The picture is the caller's, a snapshot of the model it sliced.

``presets`` and ``complete`` are deprecated: OrcaSlicer's command line slices a project saved from its app as it
is, and from OrcaSlicer 2.5 the built-in presets are binary caches they cannot read.

Everything else is OrcaSlicer's own: the slice is its command line, run as it is, and its app opens a model for
the person. Nothing here runs OrcaSlicer, needs the engine or the CAD kernel, or reaches the network: it reads
and writes JSON files and G-code, with the standard library and Pillow (a dependency of cad itself), so the
integration has no extra.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

__all__ = ["Completed", "Presets", "Thumbnails", "complete", "presets", "thumbnails"]


@dataclass(frozen=True)
class Presets:
    """The selectable presets of one kind, by name, sorted."""

    kind: str
    names: tuple[str, ...]

    def human_lines(self) -> list[str]:
        return list(self.names)


@dataclass(frozen=True)
class Completed:
    """The complete presets written: the printer's, the process's and each filament's file, in order."""

    printer: Path
    process: Path
    filaments: tuple[Path, ...]

    def human_lines(self) -> list[str]:
        return json.dumps({"printer": str(self.printer), "process": str(self.process),
                           "filaments": [str(path) for path in self.filaments]}, indent=1).splitlines()


@dataclass(frozen=True)
class Thumbnails:
    """The thumbnails written into a G-code: the file, each size as ``WxH/FORMAT`` in the order written, and how
    many thumbnail blocks the file held before, all replaced."""

    path: Path
    sizes: tuple[str, ...]
    replaced: int

    def human_lines(self) -> list[str]:
        return [f"{self.path}: {', '.join(self.sizes)}"
                + (f" (in place of {self.replaced} held before)" if self.replaced else "")]


def presets(kind: Literal["machine", "process", "filament"], *, match: str = "",
            profiles: tuple[str, ...] = ()) -> Presets:
    """List the OrcaSlicer presets of one kind a person can select.

    They are searched in the folders given first, then the person's own OrcaSlicer presets, then the app's
    built-in profiles (macOS, Windows, Linux and the Flathub build's folders). OrcaSlicer 2.5 and later ships
    its system presets as binary caches (.opc), which are not read: where none of the kind is found and a cache
    is there, the listing is refused, naming the cache, rather than empty.

    kind: machine (a printer), process or filament.
    match: only names containing this text, in any case.
    profiles: another folder of OrcaSlicer presets to search first; once per folder.
    """
    from cad._internal.refused import ArgumentRefused
    from cad.orcaslicer import _presets

    roots = _presets.roots(list(profiles))
    _found, selectable = _presets.index(roots)
    of_kind = [name for found_kind, name in sorted(selectable) if found_kind == kind]
    # None of the kind at all, beside caches it cannot read, is no answer: an empty list would say there are none.
    why = "" if of_kind else _presets.unread_caches(roots)
    if why:
        raise ArgumentRefused(f"No {kind} preset found.{why}")
    return Presets(kind, tuple(name for name in of_kind if match.lower() in name.lower()))


def complete(*, printer: str, process: str, filament: tuple[str, ...] = (), out: Path = Path("presets"),
             profiles: tuple[str, ...] = ()) -> Completed:
    """Write a printer, a process and filaments complete, for OrcaSlicer's command line.

    Each is merged with every parent it inherits from and every preset it includes, the process and each
    filament name the printer as compatible, and each is saved as a user preset of the system preset it
    comes from: printer.json,
    process.json and filament-N.json in the folder. Where several vendors ship a preset of one name, the one
    that lists the printer, else the one nearest it, is taken.

    printer: the printer (machine) preset's name, or a preset JSON file.
    process: the process preset's name, or a preset JSON file.
    filament: a filament preset's name or file; once per material, in the printer's filament order.
    out: the folder the complete presets are written into.
    profiles: another folder of OrcaSlicer presets to search first; once per folder.
    """
    from cad._internal.refused import ArgumentRefused
    from cad.orcaslicer import _presets

    if not filament:
        raise ArgumentRefused("give at least one --filament")
    roots = _presets.roots(list(profiles))
    found, _selectable = _presets.index(roots)
    try:
        printer_path = _presets.locate(found, "machine", printer)
        machine, printer_system = _presets.merged(found, "machine", str(printer_path))
        machine.update({"from": "User", "inherits": printer_system})
        made_for = (printer_system, printer_path)
        settings, process_system = _presets.merged(found, "process", process, made_for)
        settings.update({"from": "User", "inherits": process_system, "compatible_printers": [printer_system]})
        materials = []
        for ref in filament:
            material, filament_system = _presets.merged(found, "filament", ref, made_for)
            material.update({"from": "User", "inherits": filament_system, "compatible_printers": [printer_system]})
            materials.append(material)
    except ArgumentRefused as error:
        # A preset or a parent not found may be in a cache this does not read: say so, not only that it is missing.
        why = _presets.unread_caches(roots)
        if not why:
            raise
        raise ArgumentRefused(f"{error}{why}") from None
    # Every preset is resolved before any file is written: a name that fails leaves the folder as it was.
    folder = Path(out).expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    written = {"printer.json": machine, "process.json": settings,
               **{f"filament-{number}.json": material for number, material in enumerate(materials, start=1)}}
    for name, preset in written.items():
        (folder / name).write_text(json.dumps(preset, indent=1), encoding="utf-8")
    return Completed(folder / "printer.json", folder / "process.json",
                     tuple(folder / f"filament-{number}.json" for number in range(1, len(materials) + 1)))


def thumbnails(path: Path, *, image: Path, size: tuple[str, ...] = ()) -> Thumbnails:
    """Write a picture into a G-code as the thumbnails its printer's screen shows.

    OrcaSlicer's app draws a G-code's thumbnails from its 3D view; its command line has none, and writes the
    sizes its printer profile asks for (``; thumbnails = 96x96/PNG, 300x300/PNG``) with no picture, so the
    printer's file list shows a blank preview. This writes ``image`` at each of those sizes, scaled to fit and
    centred on a transparent background, in OrcaSlicer's layout: after the header block, in place of any
    thumbnails the file held, each in the format the setting names (PNG, JPG, or QOI, which Prusa's firmware
    reads). The file is replaced whole.

    path: the .gcode file, as OrcaSlicer's command line wrote it.
    image: the picture to show, e.g. a snapshot of the sliced model (cad stl snapshot part.stl part.png).
    size: a thumbnail to write in place of the G-code's own setting, WxH or WxH/FORMAT (PNG, JPG or QOI;
        PNG where none is named); once per size.
    """
    from cad.orcaslicer import _thumbnails

    source = Path(path).expanduser().resolve()
    wanted, held = _thumbnails.write(source, Path(image).expanduser(), tuple(size))
    return Thumbnails(source, tuple(f"{width}x{height}/{kind}" for width, height, kind in wanted), held)
