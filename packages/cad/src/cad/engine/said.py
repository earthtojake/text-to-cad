"""The words a build, an export and an inspection are said in: the run line and what is under it, a
file written, a size, a measure.

A model's run says them in its own process -- ``python model.py`` reports each model its program's own call
built (``model.Model.__call__``: ``reported``), and a program's own ``export()`` each file it wrote
(``written``) -- and the ``cadgen`` command says the same words for its verbs (``cad_server.engine.cli``), so a
person reads one vocabulary whichever ran it.
"""

from __future__ import annotations

import json
import os
import re
import sys
from typing import Any

__all__ = ["COMMAND", "SERVER", "describe", "files", "given", "log", "number", "plain", "quoted", "reported", "robot",
           "shown", "size", "weighed", "written"]

# The server and the command, as every line of the library names them: one place to rename either. Both are cad's,
# one package (the server names its command in its own, ``cad_server._internal.launch``).
SERVER, COMMAND = "the cad server", "cad"


# What no line shows as itself: C0 and C1 controls, DEL, the line and paragraph separators, the bidirectional controls
# that reorder what follows them, a byte order mark, and the lone surrogates a file name of no UTF-8 decodes to.
_CONTROL = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff\ud800-\udfff]")


def plain(text: Any, most: int = 1024) -> str:
    """Text a file holds, or a file's name, as a refusal or a log line may carry it: one line of at most ``most``
    characters, each control character a ``?``, and a text cut short ending ``...``. A refusal is one line, bounded,
    and never carries a control character, whatever a file held (cad-occt's core says its own the same way, its
    ``one_line``)."""
    text = _CONTROL.sub("?", str(text))
    return text if len(text) <= most else text[:most] + "..."


def quoted(text: Any, most: int = 64) -> str:
    """A name a file gives (a joint's, a part's, an entry's), quoted as ``repr`` quotes it, at most ``most``
    characters of it and ``...`` past them."""
    text = str(text)
    return repr(text if len(text) <= most else text[:most] + "...")


def log(text: str) -> None:
    print(text, file=sys.stderr)


def shown(path: Any) -> str:
    """A path relative to the working folder, or whole where none can be: on Windows, a path on
    another drive than the folder's."""
    try:
        return os.path.relpath(path)
    except ValueError:
        return str(path)


def given(path: Any, given: Any = ()) -> str:
    """A path a ``wrote`` line names, as the command was given it: the argument that names it,
    as typed (absolute stays absolute, a relative one stays relative to the working folder);
    one no argument names, relative where it lies under the working folder and whole where it
    does not. A job's pictures are named whole: its packet, not the command, gave them."""
    for typed in [given] if isinstance(given, (str, os.PathLike)) else given:
        try:
            if os.path.realpath(os.path.expanduser(typed)) == os.path.realpath(path):
                return os.fspath(typed)
        except (TypeError, ValueError, OSError):
            continue
    text = os.fspath(path)
    try:
        relative = os.path.relpath(text)
    except ValueError:
        return text
    return text if relative == os.pardir or relative.startswith(os.pardir + os.sep) else relative


def size(count: Any) -> str:
    """A size at a glance: ``8.6 KB``, ``12.4 MB``, ``1.2 GB``."""
    count = float(count or 0)
    for unit, scale in (("GB", 2**30), ("MB", 2**20), ("KB", 2**10)):
        if count >= scale:
            return f"{count / scale:.1f} {unit}"
    return f"{int(count)} B"


def number(value: float) -> str:
    """A measure at a glance: four significant figures below a thousand, whole above, never an exponent."""
    return f"{value:.4g}" if abs(value) < 1000 else f"{value:,.0f}"


def files(report: dict[str, Any]) -> list[str]:
    found = []
    for path, row in (report.get("files") or {}).items():
        state = "written" if row.get("written") else "kept"
        found.append(f"{shown(path)} ({state}, {size(row.get('bytes'))})")
    return found


def describe(report: dict[str, Any], wall: float, fresh: bool | None) -> str:
    # Each child model the run ran, and the files it wrote (``child_models``).
    children = "".join(f"\n  {name}, a child{'' if row.get('ok') else ': failed'}"
                       + "".join(f"\n    {text}" for text in files(row))
                       for name, row in (report.get("child_models") or {}).items())
    if not report.get("ok"):
        refused = report.get("failedAt")  # an OCCT exception: the call the kernel refused
        return (f"failed {report.get('model')}" + (f" at {refused}: the kernel refused it" if refused else "")
                + ("; serving its previous good build" if report.get("previous") else "") + children)
    timings = report.get("timings", {})
    memo = report.get("memo", {})
    bodies = list((report.get("bodies") or {}).values())
    listed = files(report)
    worker = "" if fresh is None else (" cold" if fresh else " warm")
    if memo.get("bodies_loaded"):
        taken = (report.get("cache") or {}).get("from")
        holder = "its .xbf" if taken == "xbf" else "its document in memory"
        loaded = memo.get("bodies_loaded", 0)
        line = (f"took {report['model']}{worker} in {wall:.2f}s: {holder} holds the model's key, "
                f"{loaded} bod{'y' if loaded == 1 else 'ies'} loaded, nothing ran") + _waited(report, "took")
        line += _delta(report.get("delta"))
    else:
        counted = {status: bodies.count(status) for status in ("run", "replayed") if bodies.count(status)}
        ran = ", ".join(f"{count} {status}" for status, count in counted.items()) or "none"
        stages = ", ".join(f"{name} {timings[name]:.2f}s" for name in ("body", "names", "document", "xbf", "step",
                                                                        "glb", "stl", "threemf", "dxf", "mjcf",
                                                                        "urdf")
                           if timings.get(name))
        misses, hits, uncached = memo.get("misses", 0), memo.get("hits", 0), memo.get("uncached", 0)
        line = (f"built {report['model']}{worker} in {wall:.2f}s: bodies {ran}; {misses} miss{'' if misses == 1 else 'es'}, "
                f"{hits} hit{'' if hits == 1 else 's'}" + (f", {uncached} uncached" if uncached else "")
                + (f"; {stages}" if stages else ""))
        line += _waited(report, "replayed" if counted.get("replayed") and not counted.get("run") else "ran after")
        line += _delta(report.get("delta"))
        if (report.get("cache") or {}).get("changed"):
            line += f"\n  rebuilt: {report['cache']['reason']}"
        line += "".join(f"\n  not retained: {text}" for text in _unretained(report))
    line += _cold(report) if fresh else ""
    if report.get("retired"):
        listed.append(f"retired: {report['retired']}")
    return (line + "".join(f"\n  {text}" for text in listed) + children
            + "".join(f"\n  warning: kinematics: {text}" for text in report.get("kinematics", {}).get("warnings", ()))
            + "".join(f"\n  warning: {text}" for text in report.get("warnings") or ())
            + _verified(report.get("verify")))


# Why the engine retired a script's worker (the supervisor's reasons), as the next run's line says it.
_RETIRED = {
    "RSS": "the engine's processes were over their memory cap (CAD_ENGINE_WORKER_RSS_MB, read when the engine starts)",
    "pressure": "the system was short of memory",
    "LRU": "the engine was at its count of workers, and this one was the least recently used",
    "exited": "it exited (the system ends a process when memory runs out)",
}


def _cold(report: dict[str, Any]) -> str:
    """Under a cold run's line, why its script's last worker went (``cold``: the engine's note of its
    retirement, ``{reason, ago}``), so a build that took minutes where the last took seconds says what
    cost it its warm worker. Nothing for a script that had none."""
    cold = report.get("cold")
    if not cold:
        return ""
    ago = int(cold.get("ago") or 0)
    span = f"{ago}s" if ago < 60 else f"{ago // 60}m" if ago < 3600 else f"{ago // 3600}h{ago % 3600 // 60:02d}m"
    reason = _RETIRED.get(cold.get("reason"), f"retired ({cold.get('reason')})")
    return f"\n  cold: this script's worker went {span} ago: {reason}"


# The bodies' reasons a build's lines give before they count the rest (``_unretained``).
_REASONS = 4


def _unretained(report: dict[str, Any]) -> list[str]:
    """Why a body of this model cannot be kept and runs whole on every build, each with its remedy
    (``retention.fallbacks``, the run's, of which this model's bodies are ``bodies``: a call that ran
    uncached, a file read past the engine's readers): the first ``_REASONS``, then how many more.
    Said under the run's line, where a build that is slow for it is read: ``12 misses, 6142 hits``
    alone reads as a slow machine."""
    mine = report.get("bodies") or {}
    found = [f"{body} {reason}" for body, reasons in ((report.get("retention") or {}).get("fallbacks") or {}).items()
             if body in mine for reason in reasons]
    if len(found) > _REASONS:
        found[_REASONS:] = [f"and {len(found) - _REASONS} more reason{'' if len(found) - _REASONS == 1 else 's'}"]
    return found


def _waited(report: dict[str, Any], how: str) -> str:
    """The end of the run line of a build that waited for its script's running one (``waited``,
    ``Daemon.behind``): what it did with what that build left, ``how`` (``took``, ``replayed``,
    ``ran after``) the build of which script, waited how long for. Nothing for one that did not wait."""
    waited = report.get("waited")
    if not waited:
        return ""
    return f"; {how} the build of {waited.get('script')} it waited {waited.get('seconds', 0):.0f}s for"


def _delta(found: dict[str, Any] | None) -> str:
    """The line under the run line: the model's parts, bounds, joints, configuration sequences and
    warnings, each with what it was where the build before it held another (``delta.delta``,
    the engine's); warnings only where there are or were some; then how many parts' geometry
    changed (``changed N``), or ``materials changed`` when only colours or materials did, so an
    edit that keeps the bounds is still seen. Nothing without one."""
    if not found:
        return ""
    times, dot = " × ", " · "
    try:  # a stdout that cannot write them (a Windows pipe in another code page) is given ASCII
        (times + dot).encode(getattr(sys.stdout, "encoding", None) or "utf-8")
    except (UnicodeEncodeError, LookupError):
        times, dot = " x ", " | "

    def axes(value: Any) -> str:
        return times.join(number(axis) for axis in value) if value else "none"

    said = []
    for name in ("parts", "bounds", "joints", "sequences", "warnings"):
        row = found.get(name) or {}
        now, changed = row.get("now"), "was" in row
        if name == "warnings" and not now and not row.get("was"):
            continue
        if name == "bounds":
            text = f"bounds {axes(now)}" + (" mm" if now else "") + (f" (was {axes(row['was'])})" if changed else "")
        elif name == "warnings":
            text = f"warnings {now}" + (f" (was {row['was']})" if changed else "")
        else:
            text = f"{name} {now}" + (f" ({now - (row['was'] or 0):+d})" if changed else "")
        said.append(text)
    changed = found.get("changed") or {}
    if changed.get("parts"):
        said.append(f"changed {changed['parts']}")
    elif changed.get("looks"):
        said.append("materials changed")
    return "\n  " + dot.join(said)


def _verified(found: dict[str, Any] | None) -> str:
    if found is None:
        return ""
    lines = [f"\n  verify: {len(found['checked'])} replayable bodies run again, {len(found['mismatches'])} differ"]
    lines += [f"\n    {name}: {found['checked'][name]}; it now runs on every build" for name in found["mismatches"]]
    return "".join(lines)


def reported(reports: list[dict[str, Any]], wall: float, fresh: bool | None, as_json: bool) -> int:
    """Each report on stdout, described or as JSON; a failed one's error and the line naming it on
    stderr, and nothing more of it; 1 if any failed."""
    failed = False
    for report in reports:
        if as_json:
            print(json.dumps({**report, "wall": round(wall, 4)}))
        elif not report.get("ok"):
            # The model's frames, once, then the line that names what failed: nothing else.
            failed = True
            sys.stdout.flush()
            print(report.get("error", ""), file=sys.stderr)
            print(describe(report, wall, fresh), file=sys.stderr)
            continue
        else:
            print(describe(report, wall, fresh))
            if report.get("profile"):
                from cad.engine.profiling import describe as profiled

                print(profiled(report["profile"]))
            if report.get("id"):
                print(f"  id: {report['id']}")
            if report.get("url"):
                # Only a build the engine holds has a page to open: a daemon=False
                # build's document went with its process.
                print(f"  view: {report['url']}")
        if not report.get("ok"):
            failed = True
            print(report.get("error", ""), file=sys.stderr)
    # The call's answer is read now, its page opened from its `view:` line: a pipe (an agent's shell)
    # would hold it until the script exits, after whatever the script does next -- a self-check that
    # loads the CAD kernel here takes seconds.
    sys.stdout.flush()
    return 1 if failed else 0


def written(rows: Any, typed: Any) -> None:
    """A line on stdout per file an export wrote or found holding its bytes already (``rows``), each
    named as ``typed`` names it (``given``): ``cad export``'s, and a program's own ``export()`` call's;
    after a robot description's, what it holds on stderr (``robot``)."""
    for row in rows:
        if row.written:
            print(f"wrote {given(row.path, typed)} ({size(row.bytes)}) in {row.seconds:.2f}s")
        else:
            print(f"unchanged {given(row.path, typed)} ({size(row.bytes)}): it holds these bytes already")
        if getattr(row, "robot", None):
            sys.stdout.flush()
            for line in robot(row.robot):
                print(line, file=sys.stderr)


#: The names a robot's summary lists before it counts the rest.
NAMED = 8


def _named(names: Any) -> str:
    names = list(names)
    shown_ = ", ".join(names[:NAMED])
    return shown_ + (f" and {len(names) - NAMED} more" if len(names) > NAMED else "")


def robot(summary: dict[str, Any]) -> list[str]:
    """What a robot description an export wrote holds (``Description.summary``), in a line or two: its links
    and how its base stands, its joints by kind, its mass; then, where it has any, its couplings, closures,
    frames, how its parts collide (``description.COLLIDES``), the contact excludes an MJCF writes for the bodies
    touching at rest, keys (or, of a URDF, the states it does not write) and zero state, and the links with no
    mass. Its warnings and
    the writer's notes are the export's log lines, said as it wrote the file; the summary does not say them
    again."""
    links = summary.get("links") or []
    joints = summary.get("joints") or {}
    base = "on a free base" if summary.get("base") == "free" else "bolted to the world"
    count = sum(len(names) for names in joints.values())
    if count:
        kinds = "; ".join(f"{len(names)} {kind} ({_named(names)})" for kind, names in joints.items())
        moving = f"{count} joint{'s' if count != 1 else ''}: {kinds}"
    else:
        moving = "no joints"
    mass = summary.get("mass")
    weight = "no mass" if mass is None else f"{number(mass)} kg"
    head = (f"  robot {summary.get('name')}: {len(links)} link{'s' if len(links) != 1 else ''} ({_named(links)}) "
            f"{base}; {moving}; {weight}")
    rest = []
    couplings = summary.get("couplings") or []
    if couplings:
        rest.append("couplings " + ", ".join(f"{follower} follows {leader} x{number(ratio)}"
                                             for follower, leader, ratio in couplings))
    if summary.get("closures"):
        rest.append(f"loops closed at {_named(summary['closures'])}")
    if summary.get("frames"):
        rest.append(f"frames {_named(summary['frames'])}")
    if summary.get("collides"):
        rest.append(summary["collides"])
    touching = len(summary.get("touching") or ())
    if touching:
        rest.append(f"{touching} contact exclude{'s' if touching != 1 else ''} (bodies touching at rest)")
    if summary.get("poses"):
        rest.append(f"keys {_named(summary['poses'])}")
    if summary.get("unwritten"):  # a URDF's: it holds no state
        unwritten = summary["unwritten"]
        rest.append(f"state{'s' if len(unwritten) != 1 else ''} {_named(unwritten)} not written (a URDF holds none; "
                    "an MJCF has them as keys)")
    if summary.get("zero"):
        rest.append(f"zero at {summary['zero']}")
    if summary.get("massless"):
        rest.append(f"no mass in {_named(summary['massless'])}")
    return [head] + (["    " + "; ".join(rest)] if rest else [])


def weighed(structure: dict[str, Any], hit: Any, volumes: dict[str, float]) -> dict[str, Any]:
    """What the occurrence a ref names (``refs.Hit``, from ``refs.resolve_structure``) weighs: each
    part below it, its instance's volume (its prototype's, mm^3, by key in ``volumes``) times its
    material's density, in kg, summed; ``mass`` None when no part of it has a material with a
    density, and the parts that have none listed by their occurrence paths. Where the model declares a mass or
    point masses, they weigh as the robot description weighs them (``weights``), said in ``declared``."""
    from cad.engine.refs import path_text
    from cad.engine.weights import declares, weigh

    prototypes = structure["prototypes"]
    total_volume = 0.0
    mass = 0.0
    weighed_any = False
    unweighed = []
    held = [(structure["instances"][node.payload["instance"]], path_text(hit.root, node)) for node in hit.node.parts()]
    for instance, path in held:
        prototype = prototypes[instance["prototype"]]
        volume = volumes[prototype["key"]]
        total_volume += volume
        density = ((prototype.get("material") or {}).get("material") or {}).get("density")
        if density is None:
            unweighed.append(path)
            continue
        mass += volume * 1e-9 * density
        weighed_any = True
    declared = None
    if declares(structure):
        # A part or an assembly declared to weigh grams, and its point masses, weigh as the robot description
        # weighs them (``weights``): ``volumes`` holds every part's, since a declared mass scales them together.
        weights = weigh(structure, volumes)
        indices = [node.payload["instance"] for node in hit.node.parts()]
        declared = weights.said(indices)
        mass, weighed_any = declared["mass"] or 0.0, declared["mass"] is not None
        if weights.refused is None:
            unweighed = [path for at, (_instance, path) in zip(indices, held) if not weights.weighs(at)]
    found: dict[str, Any] = {"ref": hit.ref, "parts": len(held), "volume": total_volume,
                             "mass": mass if weighed_any else None, "unweighed": unweighed,
                             **({"declared": declared} if declared is not None else {})}
    if len(held) == 1:
        instance, path = held[0]
        material = (prototypes[instance["prototype"]].get("material") or {}).get("material")
        found.update(part=prototypes[instance["prototype"]]["name"], path=path,
                     material=material["name"] if material else None,
                     density=material.get("density") if material else None)
    return found
