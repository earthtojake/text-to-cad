"""The surface continuity check, type side: its options, its findings and its result
(``cad.build123d.continuity(shape, ...)``), the standard library alone.

How smoothly two faces meet along the edge they share is a fact of the B-rep: G0 (they touch: position),
G1 (they share a tangent plane: no kink), G2 (they share curvature across the edge too: no jump in a
highlight's speed). The build123d integration measures it (``cad.build123d._continuity``, whose docstring is
the mechanism) and answers a report of plain data; this module makes it the check's result
(``cad.results.CheckResult``), as a manufacturing check's type side does (``cad._internal.dfm``): ``options``
resolves what was asked and refuses what is no option by name, ``finish`` makes the findings, the state and
the summary line.

**What it judges.** Not every edge should be smooth: a box's edges are creases, drawn so on purpose. So
the check judges the edges that *look* smooth -- two faces that meet at a kink of ``smooth_below`` degrees or
less (10 by default, cad's own: a crease that shallow reads as a blend in a shaded view) -- and leaves
the sharper creases to the report. Of those:

- ``continuity.hidden_kink`` (a warning): the faces meet at a kink over ``angle_tolerance`` but under
  ``smooth_below`` -- a blend that is G0 alone. A highlight breaks along it, and a fillet, a draft or an
  offset that runs over it fails or leaves a step.
- ``continuity.below_required`` (an error), with ``require`` given (``"G1"`` or ``"G2"``): a smooth-looking
  edge whose class is below it -- a G1 fillet where every blend must be G2 (curvature continuous, as a class-A
  surface is). It takes the place of ``hidden_kink`` for that edge.
- ``continuity.open`` (an error): the two faces drift apart along their shared edge by more than
  ``position_tolerance`` -- not even G0: a gap in the B-rep a mesh or a fillet falls through.
- ``continuity_unmeasured`` (an error, the check ``not_checked``): edges whose every sample the kernel could
  not evaluate (a degenerate point, no normal), named. An edge not measured is never shown smooth.

**The three states** are a manufacturing check's: ``ok`` (every edge shared by two faces was measured and
no finding is an error; warnings are said), ``failed`` (an error -- or, with ``strict``, a warning) and
``not_checked`` (an edge was not measured and nothing failed; ``reason`` the finding's code). The report is
``measurements``: its ``edges`` family (``{"items": [...], "count": n, "by_class": {...}}``, every edge
shared by two faces, the most suspect first, capped at ``ITEMS`` unless ``along`` asked for every one), and
the tolerances it judged by (``tolerances``).
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from cad._internal.dfm import _common
from cad._internal.refused import ArgumentRefused
from cad.results import CheckFinding, CheckResult

__all__ = ["CLASSES", "DEFAULTS", "ITEMS", "NOT_CHECKED", "REQUIRES", "finish", "options", "rank"]

#: The classes an edge is, worst first: ``open`` (its faces drift apart: not even G0), ``G0`` (they touch at a
#: kink), ``G1`` (one tangent plane, a jump in curvature), ``G2`` (curvature continuous too).
CLASSES = ("open", "G0", "G1", "G2")
#: The classes ``require`` takes: what every smooth-looking edge must be at least.
REQUIRES = ("G1", "G2")
#: The options and their defaults, each cad's own (no published standard states one; a class-A tool's
#: checks default to figures of this order): ``position_tolerance`` mm, ``angle_tolerance`` and
#: ``smooth_below`` degrees, ``curvature_tolerance`` a share of the larger curvature, ``samples`` per edge.
DEFAULTS: dict[str, Any] = {"position_tolerance": 0.01, "angle_tolerance": 0.5, "curvature_tolerance": 0.05,
                            "smooth_below": 10.0, "require": None, "samples": 16, "along": False}
#: The most samples an edge takes: past it an edge is read no better, and a part of thousands of edges slower.
MOST_SAMPLES = 256
#: The items the report lists, the most suspect first (``count`` says how many there are), as a
#: manufacturing check's families are capped; ``along`` lists every one.
ITEMS = 300
#: The findings of one code a result lists before one more counts the rest (``measurements`` has every edge).
SHOWN = 8
#: The codes that make a result ``not_checked`` rather than ``failed``, whatever their severity.
NOT_CHECKED = frozenset({"continuity_unmeasured", "document_empty"})

_KINDS = {"position_tolerance": float, "angle_tolerance": float, "curvature_tolerance": float,
          "smooth_below": float, "samples": int, "along": bool}


def options(**given: Any) -> dict[str, Any]:
    """What a continuity check was asked, every option resolved (``DEFAULTS`` for one not given, ``None``);
    ``ArgumentRefused`` naming the option for one of the wrong kind or out of range, before anything is read."""
    unknown = sorted(set(given) - set(DEFAULTS))
    if unknown:
        raise ArgumentRefused(f"continuity takes {', '.join(sorted(DEFAULTS))}, not {unknown[0]}")
    resolved = dict(DEFAULTS)
    for name, value in given.items():
        if value is None:
            continue
        resolved[name] = value if name == "require" else _common.require(_KINDS[name], name, value)
    for name in ("position_tolerance", "angle_tolerance", "curvature_tolerance"):
        if not resolved[name] > 0:
            raise ArgumentRefused(f"{name} is a positive number, not {resolved[name]!r}")
    if not 0 < resolved["smooth_below"] < 180:
        raise ArgumentRefused(f"smooth_below is an angle over 0 and under 180 degrees, not {resolved['smooth_below']!r}")
    if resolved["angle_tolerance"] >= resolved["smooth_below"]:
        raise ArgumentRefused(f"angle_tolerance ({resolved['angle_tolerance']:g} deg) is under smooth_below "
                              f"({resolved['smooth_below']:g} deg): a kink is judged between the two")
    if not 1 <= resolved["samples"] <= MOST_SAMPLES:
        raise ArgumentRefused(f"samples is 1 to {MOST_SAMPLES} per edge, not {resolved['samples']!r}")
    require = resolved["require"]
    if require is not None:
        spelled = require.upper() if isinstance(require, str) else require
        if spelled not in REQUIRES:
            raise ArgumentRefused(f"require is {' or '.join(REQUIRES)} (or None: judge kinks alone), not {require!r}")
        resolved["require"] = spelled
    return resolved


def rank(item: dict[str, Any]) -> tuple[Any, ...]:
    """An edge's place in the report, the most suspect first: open edges; smooth-looking ones that kink, the
    largest kink first; smooth-looking ones that jump in curvature, the largest jump first; the creases drawn
    on purpose; then the curvature-continuous."""
    kind = item.get("class")
    kink = float(item.get("kink_deg") or 0.0)
    jump = float(item.get("curvature_jump_ratio") or 0.0)
    if kind == "open":
        return (0, -float(item.get("gap_mm") or 0.0))
    if kind == "G0" and item.get("smooth_looking"):
        return (1, -kink)
    if kind == "G1":
        return (2, -jump)
    if kind == "G0":
        return (3, kink)
    return (4, -jump)


def _below(kind: str, require: str) -> bool:
    return CLASSES.index(kind) < CLASSES.index(require)


def _finding(severity: str, code: str, item: dict[str, Any], message: str, hint: str, value: float,
             limit: float, unit: str) -> CheckFinding:
    return CheckFinding(severity, code, message, location=item["location"], hint=hint, rule=code,
                        value=float(value), limit=float(limit), unit=unit, op="max", source="cad",
                        refs=[item["location"], *item.get("faces", [])])


def _said(item: dict[str, Any]) -> str:
    faces = " and ".join(item.get("faces") or ())
    return f"{faces} at {_common.where(item.get('xyz'))}" if item.get("xyz") else faces


_KINK_HINT = ("make the join tangent: a fillet or blend in place of the crease, a tangent arc in the profile, or a "
              "loft through the sections (not ruled) -- or, if the crease is meant, sharpen it past smooth_below")
_CURVATURE_HINT = ("blend the faces with curvature continuity: a G2 (curvature-continuous) fillet or a loft whose "
                   "sections carry the curvature across, in place of a circular fillet")
_OPEN_HINT = "sew or rebuild the faces so they meet along the edge (a failed boolean or an imported gap)"


def _findings(items: list[dict[str, Any]], resolved: dict[str, Any]) -> list[CheckFinding]:
    """One finding for each edge that fails, by code, the worst first (``items`` are ranked)."""
    require = resolved["require"]
    angle, ratio = resolved["angle_tolerance"], resolved["curvature_tolerance"]
    found: list[CheckFinding] = []
    for item in items:
        kind = item.get("class")
        if kind is None:
            continue
        if kind == "open":
            found.append(_finding(
                "error", "continuity.open", item,
                f"the faces drift {item['gap_mm']:.4g} mm apart along the edge, over the "
                f"{resolved['position_tolerance']:g} mm position tolerance: not even G0 ({_said(item)})",
                _OPEN_HINT, item["gap_mm"], resolved["position_tolerance"], "mm"))
            continue
        if not item.get("smooth_looking"):
            continue  # a crease drawn on purpose: said in the report, judged by no finding
        if require is not None and _below(kind, require):
            if kind == "G0":
                message = (f"a smooth-looking edge is G0 alone, under the required {require}: the faces kink "
                           f"{item['kink_deg']:.4g} deg, over the {angle:g} deg tangency tolerance ({_said(item)})")
                found.append(_finding("error", "continuity.below_required", item, message, _KINK_HINT,
                                      item["kink_deg"], angle, "deg"))
            else:
                message = (f"a smooth-looking edge is G1, under the required {require}: curvature across it jumps "
                           f"{item['curvature_jump_ratio']:.4g} of the larger, over the {ratio:g} tolerance "
                           f"({item['curvature_jump_per_mm']:.4g} 1/mm; {_said(item)})")
                found.append(_finding("error", "continuity.below_required", item, message, _CURVATURE_HINT,
                                      item["curvature_jump_ratio"], ratio, "ratio"))
            continue
        if kind == "G0":
            found.append(_finding(
                "warning", "continuity.hidden_kink", item,
                f"the faces meet at a {item['kink_deg']:.4g} deg kink: it looks like a smooth blend but is G0 alone, "
                f"so a highlight breaks along it ({_said(item)})",
                _KINK_HINT, item["kink_deg"], angle, "deg"))
    return found


def _capped(found: list[CheckFinding]) -> list[CheckFinding]:
    """At most ``SHOWN`` findings of each code, then one counting the rest at ``measurements.edges``."""
    by_code: dict[str, list[CheckFinding]] = {}
    for finding in found:
        by_code.setdefault(str(finding.code), []).append(finding)
    kept: list[CheckFinding] = []
    for code, group in by_code.items():
        kept.extend(group[:SHOWN])
        rest = group[SHOWN:]
        if rest:
            kept.append(CheckFinding(
                rest[0].severity, code, f"and {len(rest)} more edge(s): measurements.edges lists every one",
                location="measurements.edges", hint=rest[0].hint, rule=code,
                items=[{"location": f.location, "value": f.value, "refs": list(f.refs)} for f in rest]))
    return kept


_ORDER = {"error": 1, "warning": 2, "info": 3}


def finish(label: Path, report: dict[str, Any], resolved: dict[str, Any], strict: bool = False) -> CheckResult:
    """The result of a measured ``report`` (the module's docstring): its findings, its state, and its one line,
    which leads with the state and its counts, as a manufacturing check's does."""
    edges = report["edges"]
    items = edges["items"]
    found = _findings(items, resolved)
    unmeasured = list(report.get("unmeasured") or ())
    if unmeasured:
        shown = ", ".join(unmeasured[:SHOWN]) + (f" and {len(unmeasured) - SHOWN} more" if len(unmeasured) > SHOWN else "")
        found.insert(0, CheckFinding("error", "continuity_unmeasured",
                                     f"{len(unmeasured)} edge(s) could not be measured -- the kernel gave no normal "
                                     f"at any sample -- so they are not shown smooth: {shown}",
                                     location=unmeasured[0], refs=unmeasured,
                                     hint="check the faces at these edges for a degenerate point (a cone's apex, "
                                          "a collapsed edge), or rebuild them"))
    findings = sorted(_capped(found), key=lambda f: (0 if f.code in NOT_CHECKED else _ORDER.get(f.severity, 4)))
    counts = Counter(str(f.code) for f in found if f.code not in NOT_CHECKED)
    errors = sum(1 for f in found if f.severity == "error" and f.code not in NOT_CHECKED)
    warnings = sum(1 for f in found if f.severity == "warning")
    name = report.get("source", {}).get("document") or label.name
    by_class = edges["by_class"]
    classes = ", ".join(f"{by_class.get(kind, 0)} {kind}" for kind in CLASSES if by_class.get(kind))
    measured = (f"continuity of {edges['count']} edge(s) shared by two faces" + (f": {classes}" if classes else "")
                + (f"; {edges['smooth_looking']} look smooth" if edges.get("smooth_looking") else "")
                + (f", worst hidden kink {edges['worst_hidden_kink_deg']:.4g} deg"
                   if edges.get("worst_hidden_kink_deg") else ""))
    if not edges["count"] and not unmeasured:
        measured = "continuity: no edge is shared by two faces"
    digest = ", ".join(f"{code} x{count}" for code, count in counts.most_common())
    if errors or (strict and warnings):
        status, reason = "failed", None
        head = (f"{errors} error(s)" + (f", {warnings} warning(s)" if warnings else "") if errors
                else f"0 error(s), {warnings} warning(s) (strict: a warning fails)")
        summary = f"FAILED {name}: {head}; {measured}; failed: {digest}"
        if unmeasured:
            summary += f"; not checked: continuity_unmeasured x{len(unmeasured)}"
    elif unmeasured:
        status, reason = "not_checked", "continuity_unmeasured"
        summary = (f"NOT CHECKED {name}: continuity_unmeasured x{len(unmeasured)}"
                   + (f", {warnings} warning(s)" if warnings else "") + f"; {measured}")
    else:
        status, reason = "ok", None
        summary = f"OK {name}: " + (f"{warnings} warning(s); " if warnings else "") + measured
    return CheckResult(ok=status == "ok", path=label, findings=tuple(findings), summary=summary,
                       measurements={**report, "tolerances": dict(resolved)}, status=status, reason=reason)
