"""The manufacturing check of exact geometry: what ``cad dfm FILE --process ...`` runs for a
STEP or an xbf, once its options are resolved (``cad._internal.manufacturing``) -- in the process its caller
starts and holds to a check's limits (``held``, ``measure``).

The document is read as the engine reads it (``_dfm_brep.read``); the process's module measures it
(``_dfm_cnc``, ``_dfm_sheet``, ``_dfm_molding``, ``_dfm_printing``: each ``measure(document, options,
candidates)``, a report of plain data, facts alone); the type side makes the result of the report: the
process's findings and the rules' verdicts (``manufacturing.finish``). Given no process
(``measure_declared``), the document is read first and measured for the process its parts declare, the
options resolved for it then (``manufacturing.declared``).
"""

from __future__ import annotations

import importlib
from typing import Any

import numpy as np

from cad.build123d import _dfm_brep

__all__ = ["held", "measure", "measure_declared"]


#: A solid of less volume than this fraction of its box's diagonal cubed holds no material: zero volume.
_ZERO_VOLUME = 1e-9
def _closed_solids(part: _dfm_brep.Part) -> tuple[list[Any], list[Any], int]:
    """The part's solids whose every shell is closed and whose volume is not zero, its other solids, and the
    faces it holds outside any solid (a free face or shell beside them)."""
    from nanocct.BRep import BRep_Tool
    from nanocct.TopAbs import TopAbs_SHELL
    from nanocct.TopExp import TopExp_Explorer

    closed, opened = [], []
    in_solids = 0
    for solid in part.solids():
        shells = shut = 0
        explorer = TopExp_Explorer(solid.wrapped, TopAbs_SHELL)
        while explorer.More():
            shells += 1
            shut += int(BRep_Tool.IsClosed_s(explorer.Current()))
            explorer.Next()
        box = solid.bounding_box(optimal=False)
        diagonal = float((box.size.X ** 2 + box.size.Y ** 2 + box.size.Z ** 2) ** 0.5)
        solid_ok = shells and shut == shells and abs(float(solid.volume)) > _ZERO_VOLUME * diagonal ** 3
        (closed if solid_ok else opened).append(solid)
        in_solids += len(solid.faces())
    return closed, opened, max(0, len(part.faces()) - in_solids)


#: Solids of one part share volume where their common is over this share of the smaller's volume.
_OVERLAP = 1e-6
#: The pairs of one part's solids whose common is computed, at most: each a boolean of the kernel's.
_PAIRS = 256


#: How a process's measurement reads a part of several solids, said with ``several_solids``.
_READ_AS = {
    "cnc": "; each is judged as a part of its own (its own stock, setups and tool access), as each is machined",
    "molding": "; they are read together, so they shadow each other (its undercuts, walls and bosses are read "
               "across them), and where two touch without being fused their contact is no surface of the molded "
               "part: it is left out of its draft and undercuts (measurements.touching lists each pair)",
}


def _several(part: _dfm_brep.Part, name: str, closed: list[Any], process: str) -> list[dict[str, Any]]:
    """What a part of several solids says, alike in every process: ``several_solids`` (a warning: a process
    makes one solid a part, so the solids are judged as the process's module reads them, together or each on
    its own -- ``_READ_AS`` says which, so no process says it again -- and the part is not one piece), and
    ``not_sound`` (an error) where two of them share volume --
    interpenetrating solids are no part: its volume, walls and reach are of material counted twice. A pair is
    compared where their boxes meet, ``_PAIRS`` pairs at most (said where more remain). Printing's own
    ``solid`` family finds shared volume with its boolean check, so it is not looked for twice."""
    from cad.build123d import _geometry

    where = part.ref("face", 1)
    found = [{"severity": "warning", "code": "several_solids", "location": where,
              "message": f"{name} is {len(closed)} solids in one part: a process makes a part of one solid"
                         + _READ_AS.get(process, ""),
              "hint": "fuse them into one solid (`a + b` in build123d) if they are one piece, or make each its own "
                      "part (its own label in an assembly)"}]
    if process == "printing":
        return found
    boxes = [solid.bounding_box(optimal=False) for solid in closed]
    low = np.array([[box.min.X, box.min.Y, box.min.Z] for box in boxes])
    high = np.array([[box.max.X, box.max.Y, box.max.Z] for box in boxes])
    pairs = [(i, j) for i in range(len(closed)) for j in range(i + 1, len(closed))
             if bool(np.all(low[i] <= high[j]) and np.all(low[j] <= high[i]))]
    shared: list[str] = []
    unknown = max(0, len(pairs) - _PAIRS)
    for i, j in pairs[:_PAIRS]:
        try:
            common = float(_geometry.overlap_volume(closed[i], closed[j]))
        except Exception:  # noqa: BLE001 - a boolean the kernel cannot finish is no verdict on the pair
            unknown += 1
            continue
        if common > _OVERLAP * min(abs(float(closed[i].volume)), abs(float(closed[j].volume))):
            shared.append(f"solids {i + 1} and {j + 1} share {common:.6g} mm3")
    if shared:
        named = "; ".join(shared[:4]) + (f" and {len(shared) - 4} more pair(s)" if len(shared) > 4 else "")
        found.append({"severity": "error", "code": "not_sound", "location": where,
                      "message": f"{name}'s solids interpenetrate ({named}): its material is counted twice there, "
                                 "so its figures are in doubt",
                      "hint": "fuse them into one solid (`a + b` in build123d), or cut one from the other"})
    if unknown:
        found.append({"severity": "warning", "code": "solids_not_compared", "location": where,
                      "message": f"{unknown} pair(s) of {name}'s solids were not compared for shared volume "
                                 f"(over {_PAIRS} pairs whose boxes meet, or a boolean the kernel could not finish)",
                      "hint": "make each solid its own part, or fuse them, then check again"})
    return found


def _integrity(document: _dfm_brep.Document, process: str) -> list[dict[str, Any]]:
    """``Unmeasured("not_solid")`` where a part holds no closed solid of any volume -- an open shell, a face, a
    solid of zero volume: no process makes a part of no material, and every figure of one would be of a
    surface. Else the findings that put every figure in doubt, errors in every process: ``not_watertight``
    (a solid with an open shell, or faces beside the solids that no solid holds) and ``not_sound`` (the
    kernel's topology check fails, or a part's solids interpenetrate) -- and, of a part of several solids,
    ``several_solids`` (``_several``), said alike in every process. Printing's own ``solid`` family judges its
    solids' shells and soundness (with the boolean check), so for printing only the faces beside the solids
    and the count of solids are said here."""
    from cad._internal.dfm import Unmeasured
    from cad.build123d import _geometry

    found: list[dict[str, Any]] = []
    refused: list[str] = []
    for part in document.parts:
        name = part.owner or part.name or "the part"
        closed, opened, loose = _closed_solids(part)
        if not closed:
            what = (f"{len(opened)} solid(s) open or of no volume" if opened else
                    f"{len(part.faces())} face(s) and no solid")
            refused.append(f"{name} ({what}, {abs(float(part.shape.volume)):g} mm3)")
            continue
        where = part.ref("face", 1)
        if len(closed) > 1:
            found.extend(_several(part, name, closed, process))
        if opened or loose:
            said = ", ".join(([f"{len(opened)} solid(s) with an open shell or no volume"] if opened else [])
                             + ([f"{loose} face(s) outside any solid"] if loose else []))
            if loose or process != "printing":
                found.append({"severity": "error", "code": "not_watertight", "location": where,
                              "message": f"{name} is not one closed solid ({said}): its inside cannot be told, "
                                         "so every figure of it is of a surface -- read every figure below with that",
                              "hint": "close the open shell, fuse or delete the loose faces, and check again"})
        if process == "printing":
            continue
        try:
            issues = sorted({issue.code for issue in _geometry.topology_errors(part.shape)})
        except Exception:  # noqa: BLE001 - a check the kernel cannot finish is no verdict
            continue
        if issues:
            found.append({"severity": "error", "code": "not_sound", "location": where,
                          "message": f"{name} fails the kernel's validity check ({', '.join(issues)}): its faces "
                                     "and edges do not meet as a solid's must, so its figures are in doubt",
                          "hint": "rebuild the faulty feature (a fillet or boolean that failed), then check again"})
    if refused:
        raise Unmeasured("not_solid", f"{'; '.join(refused)}: a check measures closed solids, and this holds "
                         "none -- an open shell, a face or a solid of no volume is no part a process makes. Close "
                         "the shell into a solid (every edge shared by two faces), thicken or extrude the face, or "
                         "check the solid the model means")
    return found


def _scale(document: _dfm_brep.Document, document_type: str, report: dict[str, Any]) -> None:
    """``report["scale"]`` says the units look wrong (``units_suspect``, a warning said first) where the whole
    document is implausibly small or large across (``_common.units_doubt``: the one test every process and
    source takes), unless the process's own scale already says so."""
    from cad._internal.dfm._common import units_doubt

    scale = report.get("scale") if isinstance(report.get("scale"), dict) else {}
    if scale.get("units_suspect"):
        return
    boxes = [part.shape.bounding_box(optimal=False) for part in document.parts]
    lo = np.min([[box.min.X, box.min.Y, box.min.Z] for box in boxes], axis=0)
    hi = np.max([[box.max.X, box.max.Y, box.max.Z] for box in boxes], axis=0)
    diagonal = float(np.linalg.norm(hi - lo))
    doubt = units_doubt(diagonal, "the STEP declares its unit and it reads" if document_type == "step"
                        else "build123d has no unit and a model's is the millimetre: it reads")
    if doubt["units_suspect"]:
        report["scale"] = {**scale, "bbox_diagonal_mm": round(diagonal, 6), **doubt}


def _measured(document: _dfm_brep.Document, document_type: str, process: str, options: dict[str, Any],
              candidates: bool) -> dict[str, Any]:
    from cad._internal.dfm import Unmeasured

    if not document.parts:
        raise Unmeasured("document_empty", "the document holds no part with a face to measure")
    doubt = _integrity(document, process)
    module = importlib.import_module(f"cad.build123d._dfm_{process}")
    report = module.measure(document, options, candidates)
    _scale(document, document_type, report)
    found = [*doubt, *(report.pop("findings", None) or ())]
    if document.empty:
        shown = ", ".join(document.empty[:8]) + (f" and {len(document.empty) - 8} more" if len(document.empty) > 8 else "")
        found.append({"severity": "info", "code": "empty_parts", "location": document.empty[0],
                      "message": f"{len(document.empty)} part(s) hold no face and were not measured: {shown}"})
    return {"source": {"type": document_type, "measured_as": "brep", "document": document.name},
            "document": document.facts(), "bodies": [part.facts() for part in document.parts], **report,
            **({"findings": found} if found else {})}


def measure(document_type: str, source: Any, process: str, options: dict[str, Any], candidates: bool) -> dict[str, Any]:
    """The report of ``source`` (a STEP's or an xbf's path, read in this process) for ``process``, or
    ``Unmeasured``."""
    return _measured(_dfm_brep.read(document_type, source), document_type, process, options, candidates)


def _declared(document: _dfm_brep.Document, document_type: str, given: dict[str, Any], candidates: bool,
              measured_as: str, *, printer_snapshot: dict[str, Any] | None = None) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """The process ``document``'s parts declare, the options resolved for it, and the report, which says what
    was read (``process_declared``)."""
    from cad._internal import manufacturing
    from cad._internal.dfm import Unmeasured

    if not document.parts:
        raise Unmeasured("document_empty", "the document holds no part with a face to measure")
    process, resolved, said = manufacturing.declared(
        document_type, [(part.owner or part.name, part.material) for part in document.parts], given,
        candidates=candidates, printer_snapshot=printer_snapshot)
    report = _measured(document, measured_as, process, resolved, candidates)
    report["findings"] = [*(report.get("findings") or ()), said]
    return process, resolved, report


def measure_declared(document_type: str, source: Any, given: dict[str, Any], candidates: bool,
                     *, printer_snapshot: dict[str, Any] | None = None) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """``measure`` with no process given: ``source`` read first, then measured for the process its parts
    declare, its options (``given``, unresolved) resolved for that process (``manufacturing.declared``).
    The process, the options and the report; ``Unmeasured``, or ``ArgumentRefused`` naming the fix for no
    process declared, one no check measures, parts that declare different ones, or an option the declared
    process does not take. ``printer_snapshot``: the printer ``CAD_PRINTER`` names, read by the caller
    (``manufacturing.default_printer``), for an FDM printing check given no printer."""
    return _declared(_dfm_brep.read(document_type, source), document_type, given, candidates, document_type,
                     printer_snapshot=printer_snapshot)


def held(source: Any, check: dict[str, Any], read: Any = None) -> dict[str, Any]:
    """The check a measuring process runs of a document it read (``source``, an
    ``export.Source``: a STEP's or an xbf's file, a held document's bytes), as ``check`` asks it
    (``{"type", "process", "resolved", "candidates", "given"}``, its options resolved by the caller,
    ``manufacturing.options``), measured in memory (``_dfm_brep.of_source``). Plain data, which the caller
    finishes (``manufacturing.finish``): ``{"measured": {"process", "resolved", "report"}}``; ``{"unmeasured":
    {"code", "message"}}``; ``{"refused": words}`` for what ``manufacturing.declared`` refuses (the command
    line's to fix). ``read``: what a reading failure is said as, ``failed to read ...``.

    Its measurements equal ``measure``'s and ``measure_declared``'s of the same document read from a file."""
    from cad._internal.dfm import Unmeasured
    from cad._internal.refused import ArgumentRefused

    document_type, process = check["type"], check.get("process")
    candidates = bool(check.get("candidates"))
    try:
        try:
            document = _dfm_brep.of_source(source)
        except Unmeasured:
            raise
        except Exception as error:  # noqa: BLE001 - a document that does not read is the check's answer
            raise Unmeasured("document_unreadable", f"failed to read {read or 'the document'}: {error}") from None
        if process is None:
            process, resolved, report = _declared(document, document_type, dict(check.get("given") or {}),
                                                  candidates, document_type, printer_snapshot=check.get("printer_settings"))
        else:
            resolved = dict(check["resolved"])
            report = _measured(document, document_type, process, resolved, candidates)
    except Unmeasured as failure:
        return {"unmeasured": {"code": failure.code, "message": failure.message}}
    except ArgumentRefused as refused:
        return {"refused": str(refused)}
    return {"measured": {"process": process, "resolved": resolved, "report": report}}
