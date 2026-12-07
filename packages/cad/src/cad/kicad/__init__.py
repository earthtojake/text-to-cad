"""``cad.kicad``: the kicad integration -- our code for KiCad: kicad-cli and its IPC API, both kicode's.

KiCad's command line, ``kicad-cli``, is an external program our code runs (kind C), with a separate
process; its extra, ``cad[kicad]``, is kicode, which carries that program and KiPy, the IPC API's Python
client (as ``kicode``), one KiCad nightly's build of both. A person's own KiCad is never run. What is here:

* ``_program``: ``kicad-cli`` found and run, by the library's one helper for external programs
  (``cad._internal.programs``): ``CAD_KICAD_CLI``, refused unless it names a ``kicad-cli``, then
  kicode's; only ``kicad-cli`` itself is ever run, headless, in private homes (``kicode.environment``).
* ``_command``: ``cad run kicad-cli ARGS`` -- KiCad's own command line, the environment's (kicode's console
  script), headless in a private folder, its exit code kicad-cli's.
* ``_session``: what ``kicad_pcb.edit`` and ``kicad_sch.edit`` run, a ``with`` block -- a private
  ``kicad-cli api-server`` on the file (KiCad makes one not there yet), one per project, which the board's
  and the schematic's edits share; KiPy connected to it, the open document handed over (a schematic's
  project symbol libraries loaded first), saved at the block's end when it was changed and not when the
  block raises, the server stopped and its folder removed; ``_drift``, the board's check at the save of the
  nets KiCad moved onto a pad's.
* ``_check`` and ``_schematic``: KiCad's own checks, its design rule check of a board and its electrical rules
  check of a schematic, the integration's operations on its tool's files, which the ``cad`` command runs: ``cad
  kicad drc BOARD`` and ``cad kicad erc SCHEMATIC``. The library has no function for either (``REMOVED``).
* ``_export``: the board's fabrication, assembly and 3D outputs by ``kicad-cli`` (``EXPORTS``: gerbers,
  drill, pos, bom, step, glb, odb, ipc2581, pdf, dxf), each into a folder as KiCad names its files.
* ``_schematic``: a schematic's electrical rules check and its outputs (``EXPORTS``: pdf, svg, netlist,
  bom) by ``kicad-cli``, from its project's root sheet (``erc``).
* ``_destination``: where ``cad export FILE DST [--as KIND]`` puts
  either's: DST a file by its suffix, a folder or a ``.zip``, checked before KiCad runs, and the files KiCad
  wrote put there.

cad routes no board: a board's tracks and vias are KiPy's own objects, made inside the edit. ``route`` and
``Routed``, which routed a plan there until 0.12, are gone and say so in one line (``__getattr__``). The
namespace has no public name: what a script uses of KiCad is the types' edits (``cad.kicad_pcb.edit``,
``cad.kicad_sch.edit``) and KiPy's own objects.

A board and a schematic are read by a script through KiPy inside their edit; the viewer's page reads them itself, with
a reader of the file format of its own, so viewing one needs no KiCad. Importing this package starts nothing and
imports no kicode.
"""

from __future__ import annotations

__all__: list[str] = []

#: The names this integration had and has no more, each answered by the line that says what to do instead.
_INSTEAD = ("cad routes no board; make the tracks and vias with KiPy inside the edit (with kicad_pcb.edit(path) as "
            "board: board.create_items([...])) and check them with cad kicad drc")
REMOVED = {
    "route": f"cad.kicad.route is no longer part of cad (removed in 0.12): {_INSTEAD}",
    "Routed": f"cad.kicad.Routed, what cad.kicad.route answered, is no longer part of cad (removed in 0.12): {_INSTEAD}",
    **{name: f"cad.kicad.{name} is no longer part of cad (removed in 0.12): what is done to a file is the cad "
             f"command's, `{command}` (--json answers its result as data)"
       for name, command in (("drc", "cad kicad drc BOARD"), ("erc", "cad kicad erc SCHEMATIC"))},
}


def __getattr__(name: str):
    """A name the integration had and has no more says so in one line: an ``ImportError``, which ``from cad.kicad
    import route`` passes on as it is (an ``AttributeError`` there would become Python's own line)."""
    if name in REMOVED:
        raise ImportError(REMOVED[name], name=f"{__name__}.{name}")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
