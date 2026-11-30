"""The page's KiCad reader (``@cad/core``'s ``lib/kicad``), run by Node on a folder's files, and KiCad's own spellings
a KiCad test writes and reads.

A schematic's nets and drawing are the page's reader's alone (cad reads no board or schematic in Python), so the KiCad
suite holds that reader to KiCad's own answers: ``plot`` hands it a folder's KiCad files as every host hands them
(their paths relative to the folder) and answers its plot payload, the schematic's index in it (``schematic``: its
``nets``, ``wires``, ``junctions``, ``pins``). The reader is the standard library's JavaScript alone, so Node needs no
package installed. ``netlist_nets`` reads a KiCad netlist's nets, by their shown names; ``quote`` writes a quoted atom
as KiCad writes one.
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from typing import Any

from tests.python.support.paths import repo_path

__all__ = ["netlist_nets", "plot", "quote", "shown_net"]

_READER = repo_path("packages", "core", "src", "lib", "kicad", "plotFiles.js")
# Run by Node: the request on stdin (``kind``, ``path``, ``files`` as ``[path, base64]``), the payload on stdout.
_RUN = """
import { readFileSync } from "node:fs";
const { plotKicadFiles } = await import(process.argv[1]);
const request = JSON.parse(readFileSync(0, "utf8"));
const files = request.files.map(([path, data]) => [path, new Uint8Array(Buffer.from(data, "base64"))]);
process.stdout.write(JSON.stringify(plotKicadFiles({ kind: request.kind, path: request.path, files })));
"""
# KiCad's escapes in a net's name, as it shows the name (``{slash}`` is ``/``).
_ESCAPES = {"slash": "/", "backslash": "\\", "lt": "<", "gt": ">", "colon": ":", "dblquote": '"', "quote": "'",
            "bar": "|", "comma": ",", "tab": "\t", "return": "\n", "space": " ", "dollar": "$", "brace": "{"}


def plot(case: unittest.TestCase, document: Path) -> dict[str, Any]:
    """The page's reader's plot payload of the board or schematic at ``document``, every KiCad file of its folder (and
    the folders under it) handed over by its path there; the test fails, saying why, where Node is not installed."""
    node = shutil.which("node")
    if node is None:
        case.fail("the page's KiCad reader runs in Node, which is not installed here")
    folder = document.parent
    files = [[path.relative_to(folder).as_posix(), base64.b64encode(path.read_bytes()).decode("ascii")]
             for path in sorted(folder.rglob("*")) if path.is_file() and path.suffix in (".kicad_sch", ".kicad_pro", ".kicad_pcb")]
    kind = "kicad_sch" if document.suffix == ".kicad_sch" else "kicad_pcb"
    request = json.dumps({"kind": kind, "path": document.name, "files": files})
    done = subprocess.run([node, "--input-type=module", "-e", _RUN, _READER.as_uri()], input=request, capture_output=True,
                          text=True, encoding="utf-8", timeout=120, check=False)
    if done.returncode != 0:
        case.fail(f"the page's KiCad reader failed on {document.name}: {done.stderr.strip()[-2000:]}")
    return json.loads(done.stdout)


def shown_net(name: str) -> str:
    """A net's name as KiCad shows it: ``TX{slash}RX`` is ``TX/RX``."""
    return re.sub(r"\{([a-z]+)\}", lambda match: _ESCAPES.get(match.group(1), match.group(0)), str(name))


def netlist_nets(netlist: Path) -> dict[str, set[str]]:
    """The nets of a KiCad netlist (``kicad-cli sch export netlist``), by their shown names: the pins on each."""
    from cad.kicad._files import scan

    def children(node: list, head: str) -> list[list]:
        return [child for child in node[1:] if isinstance(child, list) and child and child[0] == head]

    def value(node: list, head: str) -> str:
        found = children(node, head)
        return str(found[0][1]) if found and len(found[0]) > 1 else ""

    tree = scan(netlist.read_text(encoding="utf-8"))
    return {shown_net(value(net, "name")): {f"{value(node, 'ref')}.{value(node, 'pin')}" for node in children(net, "node")}
            for nets in children(tree, "nets") for net in children(nets, "net")}


def quote(text: str) -> str:
    """``text`` as a quoted atom, escaped as KiCad writes one: a backslash, a double quote, a newline and a carriage
    return."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r")
    return f'"{escaped}"'
