"""The interference check a B-rep type shares (``cad.xbf.interference``, of a model held or saved,
``cad.step.interference``): which parts of a document share volume.

The caller measures it from the file, in a process of the kernel's environment it holds to a check's limits
(``cad._engine.api.check``, by
``cad.build123d._interference``, whose docstring is the mechanism): every pair of parts whose boxes meet, as
built and at each pose asked -- ruled out where the two parts' meshes show air between them, else measured
exactly on the parts' own solids, and each answer kept by the two geometries, so the next check measures only
what changed. This module is the caller's side, the
standard library alone, so a command with no kernel asks it too: ``options`` makes what was asked plain data
and refuses what is no option before anything is read, ``finish`` makes the measured report the check's
result (``cad.results.CheckResult``), and ``interference_for`` is each type's function.

The result is ``ok`` (no two parts share volume but the fits named on purpose, and every pair whose boxes met
was answered), ``failed`` (a pair does: an ``overlapping_parts`` finding each, as a stress study names the same
fact, here an error) or ``not_checked`` (none
was found to, but a pair could not be measured -- an ``unmeasured`` finding each -- so the document is not
shown clear; its ``reason`` is ``unmeasured``). A named fit that shares volume is an ``info`` finding
(``fit``). ``measurements`` is the report whole: ``poses``, ``pairs``, and every row of
``overlaps``, ``fits`` and ``unmeasured`` (with a sweep, each row's ``swept``: the runs of the sweep it holds
over); ``pairs`` says how the pairs whose boxes met were answered
(``apart`` by their meshes, ``kept`` from an earlier check, ``measured`` by the kernel now) and ``slowest`` the
measurements that took longest.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any

from cad._internal.refused import ArgumentRefused

__all__ = ["finish", "interference_for", "options"]

# A shared volume at or below this is rounding along a face where two parts touch, not an overlap: the floor a
# stress study's contact search holds an overlap to (``cad._internal.fea.assembly``), in mm3.
MIN_VOLUME = 1e-3
# The findings of each kind a result lists before it counts the rest (``measurements`` has every row), and the
# poses a finding names before it counts the rest (its row has each).
_ROWS = 40
_NAMED = 4
# Each finding's code, and the list of ``measurements`` that holds every row of its kind.
_LISTS = {"overlapping_parts": "overlaps", "unmeasured": "unmeasured", "fit": "fits"}
# The most poses a sweep makes: a full turn a quarter degree at a time. A finer sweep is refused by name before
# anything is measured, never left to place millions of poses and run out of the check's time.
SWEPT = 1441


def _number(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def _swept(sweep: Any, step: Any) -> tuple[dict[str, Any] | None, list[dict[str, float]]]:
    """A sweep (``{joint or coupling: (from, to)}``, one entry) and its step as the poses it makes, ``from`` to
    ``to`` a step at a time, ``to`` the last whatever the step: what was asked as plain data, and the poses."""
    if sweep is None:
        if step is not None:
            raise ArgumentRefused("step is a sweep's: give sweep={joint or coupling: (from, to)} with it")
        return None, []
    if not isinstance(sweep, dict) or len(sweep) != 1:
        raise ArgumentRefused("a sweep is one joint or coupling and the values it runs between, {name: (from, to)} "
                              f"(a coupling moves the joints it couples), not {sweep!r}")
    ((name, ends),) = sweep.items()
    bounds = None if isinstance(ends, (str, dict)) else list(ends) if hasattr(ends, "__iter__") else None
    if not isinstance(name, str) or not name.strip() or bounds is None or len(bounds) != 2 \
            or not all(_number(end) for end in bounds) or bounds[0] == bounds[1]:
        raise ArgumentRefused(f"a sweep runs a joint or coupling from one value to another, {{name: (from, to)}}, "
                              f"not {sweep!r}")
    step = 1.0 if step is None else step
    if not _number(step) or step <= 0:
        raise ArgumentRefused(f"step is a positive number (degrees for a turn, millimetres for a slide), not {step!r}")
    start, end = float(bounds[0]), float(bounds[1])
    count = math.ceil(abs(end - start) / step - 1e-9) + 1
    if count > SWEPT:
        raise ArgumentRefused(f"a sweep of {name} from {start:g} to {end:g} by {step:g} is {count:,} poses, over the "
                              f"{SWEPT:,} a sweep makes: a larger step, or a shorter run")
    way = 1.0 if end > start else -1.0
    values = [round(start + way * step * at, 9) for at in range(count - 1)] + [end]
    poses = [{name.strip(): int(value) if value.is_integer() else value} for value in values]
    return {"joint": name.strip(), "from": start, "to": end, "step": float(step), "poses": count}, poses


def options(*, poses: Any = (), sweep: Any = None, step: Any = None, fits: Any = (),
            min_volume: Any = None) -> dict[str, Any]:
    """What an interference check was asked, as the plain data it is measured by and its result kept
    under; anything that is no option is refused by name (an ``ArgumentRefused``, a ``ValueError``).

    ``poses``: the poses to check at beside as built, each as every command takes a pose: a mechanism
    state's name, a configuration sequence at a time of it (``walk@0.6``), or ``{joint or coupling:
    value}``. ``sweep``: a joint or a coupling run between two values (``{"elbow": (0, 90)}``), a pose each
    ``step`` (1 by default: degrees for a turn, millimetres for a slide) and one at the end, after ``poses``.
    ``fits``: the pairs meant to share volume, each two refs or globs (``("pin", "base")``).
    ``min_volume``: a shared volume (mm3) at or below it is none (``MIN_VOLUME`` by default)."""
    found_poses: list[Any] = []
    for pose in ([poses] if isinstance(poses, (str, dict)) else list(poses or ())):
        if isinstance(pose, dict):
            if not pose or not all(isinstance(key, str) for key in pose):
                raise ArgumentRefused(f"a pose's table is {{joint or coupling: value}}, not {pose!r}")
        elif not isinstance(pose, str) or not pose.strip():
            raise ArgumentRefused("a pose is a mechanism state's name, a configuration sequence at a time "
                                  f"(NAME@SECONDS) or {{joint: value}}, not {pose!r}")
        found_poses.append(pose)
    asked, swept = _swept(sweep, step)
    found_fits: list[list[str]] = []
    for fit in ([] if fits is None else list(fits)):
        pair = None if isinstance(fit, str) else list(fit)
        if pair is None or len(pair) != 2 or not all(isinstance(part, str) and part.strip() for part in pair):
            raise ArgumentRefused(f"a fit is the two parts meant to share volume, each a ref or a glob, not {fit!r}")
        found_fits.append([part.strip() for part in pair])
    floor = MIN_VOLUME if min_volume is None else min_volume
    if isinstance(floor, bool) or not isinstance(floor, (int, float)) or not math.isfinite(floor) or floor < 0:
        raise ArgumentRefused(f"min_volume is a number of 0 or more, not {floor!r}")
    return {"poses": found_poses + swept, "fits": found_fits, "min_volume": float(floor),
            **({"sweep": asked} if asked else {})}


def _volume(value: float) -> str:
    return f"{value:.4g}" if abs(value) < 1000 else f"{value:,.0f}"


def _at(row: dict[str, Any], sweep: dict[str, Any] | None = None, names: set[str] = frozenset()) -> str:
    """The poses a row holds at, as a finding says them: the first few by name, and how many more; and of a
    sweep's (``names``), its runs in the sweep's order (``elbow 15 to 30``), the first where it first holds."""
    given = [name for name in row["poses"] if name not in names]
    more = len(given) - _NAMED
    said = [", ".join(given[:_NAMED]) + (f" and {more} more" if more > 0 else "")] if given else []
    if sweep is not None and row.get("swept"):
        said.append(f"{sweep['joint']} " + ", ".join(f"{low:g}" if low == high else f"{low:g} to {high:g}"
                                                     for low, high in row["swept"]))
    return ", ".join(said)


def _runs(row: dict[str, Any], names: list[str], values: list[float]) -> list[list[float]]:
    """The runs of a sweep's poses (``names``, each at its value) a row holds at, in the sweep's order."""
    held = set(row["poses"])
    runs: list[list[float]] = []
    for at, (name, value) in enumerate(zip(names, values)):
        if name in held:
            if runs and at and names[at - 1] in held:
                runs[-1][1] = value
            else:
                runs.append([value, value])
    return runs


def _label(source: Any) -> Path:
    """What a result names its document by: a file's path, else a model's document id."""
    from cad._engine.ids import is_id

    if isinstance(source, (str, os.PathLike)) and not is_id(os.fspath(source)):
        return Path(os.fspath(source)).expanduser().resolve()
    return Path(str(getattr(source, "id", None) or source))


def finish(label: Path, checked: dict[str, Any], resolved: dict[str, Any]) -> Any:
    """The measured answer to an interference check (``api.check``) as its result (the module's
    docstring). An option the document does not answer is raised as the command line's to fix
    (``ArgumentRefused``); a document that does not read, or holds no B-rep, is ``not_checked`` by its
    reason, as a manufacturing check answers one (``manufacturing.not_checked``)."""
    from cad.results import CheckFinding, CheckResult

    if "refused" in checked:
        raise ArgumentRefused(str(checked["refused"]))
    if "unmeasured" in checked:
        from cad._internal.manufacturing import not_checked

        return not_checked(label, str(checked["unmeasured"].get("message") or "the document could not be measured"),
                           str(checked["unmeasured"].get("code") or "document_unreadable"))
    report = dict(checked["measured"]["report"])
    name = report.get("name") or label.name
    findings: list[Any] = []
    # A sweep's poses are the last the check was given, each named in the report's ``poses`` as its measuring named it:
    # each row says the runs of them it holds over (``swept``), and its finding says them so.
    sweep = resolved.get("sweep")
    swept_names: list[str] = []
    if sweep:
        swept_names = list(report["poses"][-sweep["poses"]:])
        values = [float(next(iter(pose.values()))) for pose in resolved["poses"][-sweep["poses"]:]]
        for kind in ("overlaps", "unmeasured", "fits"):
            report[kind] = [{**row, "swept": _runs(row, swept_names, values)} for row in report[kind]]
    names = set(swept_names)

    def at(row: dict[str, Any]) -> str:
        return _at(row, sweep, names)

    def listed(rows: list[dict[str, Any]], severity: str, code: str, said: Any, value: Any, unit: str, hint: str) -> None:
        for row in rows[:_ROWS]:
            first, _second = row["between"]
            findings.append(CheckFinding(severity, code, said(row), location=first, hint=hint, rule=code,
                                         value=float(value(row)), unit=unit, refs=list(row["between"])))
        if len(rows) > _ROWS:
            findings.append(CheckFinding(severity, code, f"and {len(rows) - _ROWS:,} more pairs: measurements."
                                                         f"{_LISTS[code]} lists every one (--json)"))

    listed(report["overlaps"], "error", "overlapping_parts",
           lambda row: f"shares {_volume(row['volume_mm3'])} mm^3 with {row['between'][1]} ({at(row)})",
           lambda row: row["volume_mm3"], "mm3",
           "move or resize one of the two, or name the pair a fit if it is meant to share volume (--fit A B)")
    listed(report["unmeasured"], "warning", "unmeasured",
           lambda row: f"not measured against {row['between'][1]}: {row['message']} ({at(row)})",
           lambda row: len(row["poses"]), "poses",
           "a pair not measured is not shown clear: ask again, which goes on from what was measured, or measure "
           "the two with overlap_volume in a check of their own")
    listed(report["fits"], "info", "fit",
           lambda row: f"shares {_volume(row['volume_mm3'])} mm^3 with {row['between'][1]}, the fit "
                       f"{' '.join(row['fit'])} ({at(row)})",
           lambda row: row["volume_mm3"], "mm3", "")
    pairs, poses = report["pairs"], report["poses"]
    # How each pair whose boxes met was answered, by the report's own words (``pairs``): ``apart`` by the two
    # meshes, ``kept`` from an earlier check's measurements, ``measured`` by the kernel now.
    how = [f"{pairs[word]:,} {word}" for word in ("apart", "kept", "measured") if pairs.get(word)]
    looked = (f"{report['parts']} part{'' if report['parts'] == 1 else 's'} at {len(poses)} "
              f"pose{'' if len(poses) == 1 else 's'}, the boxes of {pairs['boxes_meet']:,} "
              f"pair{'' if pairs['boxes_meet'] == 1 else 's'} met{': ' + ', '.join(how) if how else ''}, "
              f"in {report['seconds']:g} s"
              + (", the result kept from the last check of this document" if checked.get("reused") else ""))
    shared, missed = len(report["overlaps"]), len(report["unmeasured"])
    if shared:
        status, reason = "failed", None
        summary = f"FAILED {name}: {shared:,} pair{'' if shared == 1 else 's'} of parts share volume ({looked})"
    elif missed:
        status, reason = "not_checked", "unmeasured"
        summary = (f"NOT CHECKED {name}: no pair measured shares volume, but {missed:,} could not be measured, so it "
                   f"is not shown clear ({looked})")
    else:
        status, reason = "ok", None
        summary = f"OK {name}: no two parts share volume ({looked})"
    measurements = {**report, "resolved": resolved, "measured_in": checked.get("measured_in"),
                    **({"reused": True} if checked.get("reused") else {})}
    return CheckResult(ok=status == "ok", path=label, findings=tuple(findings), summary=summary,
                       measurements=measurements, status=status, reason=reason)


def interference_for(document_type: str) -> Any:
    """``cad.<document_type>.interference``: the interference check of a model (its handle or document id),
    an ``.xbf`` or a STEP."""

    def interference(source: Any, *, poses: Any = (), sweep: dict[str, tuple[float, float]] | None = None,
                     step: float | None = None, fits: Any = (), min_volume: float | None = None) -> Any:
        from cad._internal.document_type import refuse_other
        from cad._engine import api

        of = refuse_other(document_type, source)
        resolved = options(poses=poses, sweep=sweep, step=step, fits=fits, min_volume=min_volume)
        from cad._internal.manufacturing import _watched

        checked = api.check(source, {"type": of, "process": "interference", "resolved": resolved,
                                     "candidates": False, "given": {}}, _watched)
        return finish(_label(source), checked, resolved)

    interference.__name__ = interference.__qualname__ = "interference"
    interference.__module__ = f"cad.{document_type}"
    interference.__doc__ = f"""cad.{document_type}.interference: which parts of the document share volume.

Every pair of parts whose boxes meet is answered, as built and at each pose asked, from the file, in a process of
the kernel's environment: a pair whose meshes show air between the two parts shares nothing, and every other is measured
exactly by the kernel on the parts' own solids. Each answer is kept in cad's cache by the two parts'
geometries and how one stands to the other, so a document edited is measured again only where a part that changed
is one of the two, and a check stopped by its time goes on from what it had measured. Nothing is built or
written, and the same check of an unchanged document is answered at once from the result kept for its bytes: one
that answered every pair.

``poses``: the poses to check at beside as built, each a pose as every command takes one: a mechanism state's
name, a configuration sequence at a time of it (``"walk@0.6"``), or a ``{{joint or coupling: value}}`` table. The
check takes the poses it is given and chooses none: every state, or a sequence every tenth of a second, is the
caller's list. ``sweep``: a joint or a coupling run from one value to another (``{{"elbow": (0, 90)}}``; a
coupling moves the joints it couples), checked at a pose every ``step`` (1 by default: degrees for a turn,
millimetres for a slide) and at the end, after ``poses``; at most {SWEPT:,} poses. ``fits``: the pairs meant to share volume (a press-fit pin, a bearing in its bore), each two refs
or globs (``("pin", "base")``): listed apart, and no overlap. ``min_volume``: a shared volume at or below it
(mm3) is none; {MIN_VOLUME:g} by default, the rounding along a face where two parts touch.

Returns a ``cad.results.CheckResult``: ``ok`` when no two parts share volume and every pair was answered;
``failed`` with an ``overlapping_parts`` finding for each pair that does (``location`` and ``refs`` the two
occurrences' paths, ``value`` the most volume shared, mm3); ``not_checked`` (``reason``: ``unmeasured``)
when none was found but a pair could not be measured -- past its time, its process gone, the kernel's refusal --
which is never a pass: asked again, the check goes on from what it measured. ``measurements`` holds the poses,
the pairs counted (``pairs``: ``apart``, ``kept``, ``measured``) and every row (``overlaps``, ``fits``,
``unmeasured``: each ``between`` its two parts, with every pose it holds at, and with a sweep ``swept``, the runs
of its values the row holds over, in the sweep's order: ``[[15, 30]]``, the first where it first holds, each
finding saying them, ``elbow 15 to 30``). An option the document does not
answer -- a pose it has no state or sequence for, a fit that names nothing -- is refused by name (a
``ValueError``); a document that does not read is ``not_checked`` by its reason; a check that did not complete
raises as ``cad._engine.api.check`` says."""
    return interference
