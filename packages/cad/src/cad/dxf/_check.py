"""``cad inspect PLATE.dxf``: a DXF's drawing checks (``validate``), the ones an export runs on the DXF it
writes, on any DXF on disk, whoever wrote it."""

from __future__ import annotations

from pathlib import Path

from cad.results import CheckResult

SUFFIX = ".dxf"


def validate(path: Path, *, strict: bool = False) -> CheckResult:
    """Check one DXF as a drawing.

    Runs the checks an export runs on the DXF it writes, on any DXF whoever wrote it: its units are
    set, no entity has no length or is drawn twice, every profile on a cut layer is closed, and it
    holds geometry. A dimensioned drawing's outlines are open by nature and are not held to the cut
    checks. Errors always block; under ``strict`` warnings do too.

    path: the .dxf file to check.
    strict: Treat warnings as blocking.
    """
    from cad._internal.findings import FindingsReport
    from cad._internal.validation_door import failed, resolved_target, result_from_findings
    from cad._internal.xml_common import display_path

    target = resolved_target(path, label="dxf")
    if target.suffix.lower() != SUFFIX:
        return failed(target, f"target must be a {SUFFIX} file")
    if not target.is_file():
        return failed(target, "file not found")

    import ezdxf

    from cad._engine.export.dxf import validate_drawing_document

    try:
        document = ezdxf.readfile(str(target))
    except (OSError, ezdxf.DXFError) as error:  # not a DXF ezdxf reads: its own words
        return failed(target, str(error).strip() or type(error).__name__, code="unreadable")
    findings = FindingsReport()
    for found in validate_drawing_document(document):
        findings.add(found.severity, found.code, found.message)
    entities = list(document.modelspace())
    layers = {str(entity.dxf.get("layer", "0")) for entity in entities}
    summary = (f"OK {display_path(target)}: {len(entities)} entit{'y' if len(entities) == 1 else 'ies'} on "
               f"{len(layers)} layer{'' if len(layers) == 1 else 's'}")
    return result_from_findings(target, findings, strict=strict, summary=summary)
