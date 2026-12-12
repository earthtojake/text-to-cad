"""Layout step 1: the schematic's parts and nets onto the board (the board is made, with its project,
when it is not there yet). Run: cad run scripts/step1_import.py   (from the project folder)"""
import os
import subprocess
from pathlib import Path

from cad import kicad_pcb

PROJ = Path(__file__).resolve().parent.parent
os.chdir(PROJ)
SCH, BOARD = "macropad.kicad_sch", "macropad.kicad_pcb"

netlist = "tmp/netlist/macropad.net"
subprocess.run(["cad", "export", SCH, netlist], check=True)
with kicad_pcb.edit(BOARD) as b:
    dry = b.import_netlist(str(Path(netlist).resolve()), dry_run=True)
    print("dry run:", dry.report[:3000])
    result = b.import_netlist(str(Path(netlist).resolve()))
    print("errors", result.error_count, "warnings", result.warning_count, "new", result.new_footprint_count)
    parts, nets = len(b.get_footprints()), len([net for net in b.get_nets() if net.name])
print(parts, "parts,", nets, "nets")
