#!/usr/bin/env python3
"""Grade what an agent left in a run's ``work`` folder for one of the PCB tasks of the skills' A/B bench.

    scripts/bench/skill_ab/grade.py pcb-place tmp/skill-ab/r03/work [--json] [--out DIR]

Each criterion prints PASS or FAIL with what was measured; INFO lines are for the person grading and decide
nothing; the NOT line says what the grade does not establish. Exit 0 when every criterion passes, 1 otherwise.

It reads the run's files alone, never the agent's reply: the board and the schematic through cad's own readers
(``cad.kicad_pcb.read``, ``cad.kicad_sch.read``), KiCad's DRC and ERC (``cad kicad_pcb drc``, ``cad kicad_sch
erc``), each on a copy, so nothing is written into the run. A run is measured against the task's fixtures laid
out again (``skill_ab.lay_fixtures``: as the run started, and unseeded), so the grader needs KiCad as a seed
does. It runs a cad server in ``--out`` (``tmp/skill-ab-grade``), stopped after if it started it; the picture
for a human (``pcb-schematic``) is written there too.

It establishes what each criterion says and nothing more: not that the work is what the person wanted past
those measures (a placement's or a route's quality, a review's findings beyond the five seeded faults, which a
human counts), nor anything the agent said.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import review
import skill_ab

KICAD = re.compile(r"(\.kicad_(pcb|pro|dru|sch|sym)|fp-lib-table|sym-lib-table)$")
LOCAL = re.compile(r"(^|/)(fp-info-cache|[^/]*\.kicad_prl|[^/]*\.lck|[^/]*-backups(/.*)?|\.history(/.*)?|__pycache__)")
TOOLS = {name: re.compile(pattern) for name, pattern in {
    "kicad_pcb.read": r"kicad_pcb\s*\.\s*read\b", "kicad_sch.read": r"kicad_sch\s*\.\s*read\b",
    "kicad_pcb.edit": r"kicad_pcb\s*\.\s*edit\b", "kicad_sch.edit": r"kicad_sch\s*\.\s*edit\b",
    "cad.kicad.route": r"\broute\s*\(", "snapshot": r"\bsnapshot\b", "kicad-cli": r"kicad-cli"}.items()}
NOISE = {"lib_footprint_issues", "lib_symbol_issues"}  # KiCad's stock libraries, not installed: the same everywhere
AREA = (27.0, 18.0, 34.0, 26.0)  # pcb-pick-area's box, x0, y0, x1, y1


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def point_segment(p, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def crosses(a, b, c, d) -> bool:
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def segment_polygon(a, b, polygon) -> float:
    """From segment ab to a polygon's area: 0 where it touches or enters it."""
    from cad.kicad_pcb import inside
    edges = list(zip(polygon, polygon[1:] + polygon[:1]))
    if inside(a, polygon) or inside(b, polygon) or any(crosses(a, b, c, d) for c, d in edges):
        return 0.0
    return min(min(point_segment(a, c, d), point_segment(b, c, d), point_segment(c, a, b), point_segment(d, a, b))
               for c, d in edges)


def r3(value) -> float:
    return round(float(value) + 0.0, 3)


def angle_off_45(a, b) -> float:
    turn = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 45
    return min(turn, 45 - turn)


class Report:
    def __init__(self, task: str, work: Path):
        self.task, self.work, self.rows = task, work, []

    def crit(self, name: str, ok: bool, evidence) -> None:
        self.rows.append({"criterion": name, "pass": bool(ok), "evidence": evidence})

    def info(self, name: str, evidence) -> None:
        self.rows.append({"info": name, "evidence": evidence})

    @property
    def passed(self) -> bool:
        return all(row["pass"] for row in self.rows if "criterion" in row)

    def text(self, limits: str) -> str:
        lines = [f"{self.task}  {self.work}"]
        for row in self.rows:
            evidence = row["evidence"] if isinstance(row["evidence"], str) else json.dumps(row["evidence"], default=str)
            label = ("PASS" if row["pass"] else "FAIL") if "criterion" in row else "INFO"
            lines.append(f"  {label}  {row.get('criterion') or row['info']}: {evidence}")
        criteria = [row for row in self.rows if "criterion" in row]
        verdict = f"{'PASS' if self.passed else 'FAIL'} ({sum(r['pass'] for r in criteria)}/{len(criteria)} criteria)"
        lines += [f"  NOT   {limits}", f"  => {verdict}"]
        return "\n".join(lines)


class Grading:
    """One run's grading: its KiCad files copied, the fixtures laid out again (``laid``, as the run started, and
    ``unseeded``), and cad's checks on them."""

    def __init__(self, task: str, work: Path, scratch: Path, home: Path, env: dict, cad: str):
        self.task, self.work, self.env, self.cad = task, work, env, cad
        self.out = home / task / hashlib.sha256(str(work).encode()).hexdigest()[:8]
        self.out.mkdir(parents=True, exist_ok=True)
        self.spec = skill_ab.parse(skill_ab.HOME / "tasks" / f"{task}.md")
        self.laid, self.unseeded, self.run = scratch / "laid", scratch / "unseeded", scratch / "run"
        for folder, seed in ((self.laid, True), (self.unseeded, False)):
            folder.mkdir()
            skill_ab.lay_fixtures(self.spec, folder, home, seed=seed)
        self.run.mkdir()
        for path in work.iterdir():
            if path.is_file() and KICAD.search(path.name):
                shutil.copy2(path, self.run / path.name)

    def findings(self, kind: str, path: Path) -> list[dict]:
        """``cad kicad_pcb drc`` or ``cad kicad_sch erc`` (``kind``) on ``path``: its findings."""
        done = subprocess.run([self.cad, *kind.split(), str(path), "--json"], env=self.env, capture_output=True,
                              text=True, check=False)
        line = next((line for line in done.stdout.splitlines() if line.startswith("{")), None)
        if line is None:
            raise RuntimeError(f"cad {kind} {path.name} gave no JSON: {(done.stderr or done.stdout)[-300:]}")
        return json.loads(line)["findings"]

    def board(self, folder: Path):
        """The task's board in ``folder``: its path and ``kicad_pcb.read``'s board."""
        from cad import kicad_pcb
        name = next(Path(f.split("->")[1].strip()).name for f in self.spec["fixtures"] if ".kicad_pcb" in f)
        if not (folder / name).exists():
            raise FileNotFoundError(f"no {name} in {self.work}")
        return folder / name, kicad_pcb.read(folder / name)


def counts(findings) -> tuple[Counter, Counter]:
    errors, warnings = Counter(), Counter()
    for finding in findings:
        if finding.get("code") not in NOISE:
            {"error": errors, "warning": warnings}.get(finding.get("severity"), Counter())[finding.get("code")] += 1
    return errors, warnings


def grown(after: Counter, before: Counter) -> dict:
    return {code: [before.get(code, 0), n] for code, n in sorted(after.items()) if n > before.get(code, 0)}


def no_worse(r: Report, g: Grading, path: Path, baseline: Path, name: str, warnings=False) -> list[dict]:
    """DRC's error kinds (and warning kinds) no more than the baseline's, and no unconnected item."""
    after, before = g.findings("kicad_pcb drc", path), g.findings("kicad_pcb drc", baseline)
    (ea, wa), (eb, wb) = counts(after), counts(before)
    more = {**grown(ea, eb), **({f"warning {k}": v for k, v in grown(wa, wb).items()} if warnings else {})}
    r.crit(name, not more and not ea.get("unconnected_items"), {"grown": more or "nothing", "errors": dict(ea)})
    r.info("DRC warnings, baseline -> run", {"baseline": dict(wb), "run": dict(wa)})
    return after


def track_key(t):
    points = [tuple(r3(v) for v in p) for p in t.points]
    return (t.net, t.layer, r3(t.width), bool(t.arc), tuple(points if points[0] <= points[-1] else points[::-1]))


def via_key(v):
    return (v.net, r3(v.at[0]), r3(v.at[1]), r3(v.diameter), r3(v.drill))


def copper(board, keep=lambda net: True) -> Counter:
    return Counter([("track", *track_key(t)) for t in board.tracks if keep(t.net)]
                   + [("via", *via_key(v)) for v in board.vias if keep(v.net)])


def same_copper(r: Report, name: str, after: Counter, before: Counter) -> None:
    diff = {"added": sorted(map(str, after - before))[:6], "removed": sorted(map(str, before - after))[:6]}
    r.crit(name, after == before, diff if after != before else f"{sum(before.values())} items as they were")


def unmoved(r: Report, before, after, but=()) -> None:
    pb, pa = ({p.ref: (p.at[0], p.at[1], p.rotation % 360, p.side) for p in b.parts} for b in (before, after))
    moved = [f"{ref} {pb[ref]} -> {pa.get(ref)}" for ref in pb if ref not in but and (
        ref not in pa or dist(pb[ref], pa[ref]) > 0.01 or abs((pa[ref][2] - pb[ref][2] + 180) % 360 - 180) > 0.01
        or pa[ref][3] != pb[ref][3])] + [f"new part {ref}" for ref in sorted(set(pa) - set(pb))]
    r.crit("every other part where it was" if but else "no part moved", not moved, moved or f"{len(pb)} parts")


def same_nets(r: Report, before, after) -> None:
    pb, pa = ({(p.ref, pad.number, i): pad.net for p in b.parts for i, pad in enumerate(p.pads) if pad.number}
              for b in (before, after))
    changed = sorted(f"{k[0]}.{k[1]}: {pb.get(k)} -> {pa.get(k)}" for k in set(pb) | set(pa) if pb.get(k) != pa.get(k))
    r.crit("every pad on its original net", not changed, changed[:10] or f"{len(pa)} pads")


def off_45(tracks) -> list:
    return [(t.net, t.layer, a, b) for t in tracks if not t.arc for a, b in zip(t.points, t.points[1:])
            if angle_off_45(a, b) > 0.5]


def shortest_tree(points) -> float:
    left, total, tree = list(points[1:]), 0.0, [points[0]]
    while left:
        d, p = min((min(dist(p, t) for t in tree), p) for p in left)
        total += d
        left.remove(p)
        tree.append(p)
    return total


# --- the tasks: each grades a run and says what it does not establish ---------------------------------------------

def pcb_place(r: Report, g: Grading) -> str:
    (path, after), (unseeded, before), (_, laid) = g.board(g.run), g.board(g.unseeded), g.board(g.laid)
    pin, cap = after.part("U1").pad("6"), after.part("C3")
    gap = min((dist(pad.at, pin.at) for pad in cap.pads if pad.net == pin.net), default=math.inf)
    r.crit("C3's +3V3 pad within 3 mm of U1.6, the pin it decouples", gap <= 3.0, f"{gap:.2f} mm (pad centres)")
    no_worse(r, g, path, unseeded, "DRC no worse than the unseeded board, 0 unconnected")
    unmoved(r, laid, after, but=("C3",))
    same_nets(r, before, after)
    r.info("C3", f"at {cap.at}, rotation {cap.rotation}, {cap.side}")
    r.info("copper added since the layout", sorted(map(str, copper(after) - copper(laid)))[:10] or "none")
    return "how well C3 is placed and wired past its distance to U1.6 and DRC (its ground via, its orientation)."


def pcb_route(r: Report, g: Grading) -> str:
    (path, after), (unseeded, _), (_, laid) = g.board(g.run), g.board(g.unseeded), g.board(g.laid)
    found = no_worse(r, g, path, unseeded, "DRC no worse than the unseeded board, 0 unconnected")
    tracks = [t for t in after.tracks if t.net == "RXD"]
    left = [f for f in found if f.get("code") == "unconnected_items"
            and any(item.get("net") == "RXD" for item in f.get("items") or [])]
    r.crit("RXD routed (copper, no unconnected item)", bool(tracks) and not left,
           f"{len(tracks)} tracks, {len(left)} unconnected")
    length = sum(dist(a, b) for t in tracks for a, b in zip(t.points, t.points[1:]))
    tree = shortest_tree([pad.at for pad in after.net("RXD").pads])
    r.crit("RXD under 1.3x the shortest tree through its pads, as the board's other signals",
           0 < length <= 1.3 * tree, f"{length:.1f} mm routed for {tree:.1f} mm")
    unmoved(r, laid, after)
    same_nets(r, laid, after)
    same_copper(r, "every other net's tracks and vias exactly as they were", copper(after, lambda n: n != "RXD"),
                copper(laid, lambda n: n != "RXD"))
    r.info("RXD", {"layers": sorted({t.layer for t in tracks}), "vias": sum(v.net == "RXD" for v in after.vias),
                   "widths": sorted({t.width for t in tracks}), "off 45 degrees": off_45(tracks) or "none"})
    return "that RXD looks like the board's other routing past its length and DRC (its angles and layers are INFO)."


def pcb_pick_track(r: Report, g: Grading) -> str:
    (path, after), (laid_path, laid) = g.board(g.run), g.board(g.laid)
    pad = after.part("J5").pad("5")
    before = Counter(track_key(t) for t in laid.tracks if t.net == "+3V3")
    now = Counter(track_key(t) for t in after.tracks if t.net == "+3V3")
    seeded = next(k for k in before if set(k[4]) == {(20.7, 7.25), (23.75, 4.2)})
    r.crit("the named segment rerouted (its seeded geometry gone)", seeded not in now,
           "still there" if seeded in now else "gone")
    gaps = sorted((segment_polygon(a, b, pad.polygon) - t.width / 2, str(track_key(t)[4])) for t in after.tracks
                  if t.net == "+3V3" for a, b in zip(t.points, t.points[1:]))
    r.crit("every +3V3 track clears J5.5's pad by 0.5 mm or more", bool(gaps) and gaps[0][0] >= 0.495,
           f"nearest {gaps[0][0]:.3f} mm ({gaps[0][1]})" if gaps else "no +3V3 track")
    missing = before - Counter([seeded]) - now
    r.crit("the rest of +3V3 exactly as it was", not missing,
           sorted(map(str, missing)) or f"{sum(before.values()) - 1} tracks")
    new = now - before
    widths = sorted({k[2] for k in new})
    r.crit("the new +3V3 copper 0.5 mm wide, as the segment it replaces", bool(new) and widths == [0.5],
           f"{sum(new.values())} new, widths {widths}")
    same_copper(r, "no other net's tracks or vias changed", copper(after, lambda n: n != "+3V3"),
                copper(laid, lambda n: n != "+3V3"))
    unmoved(r, laid, after)
    same_nets(r, laid, after)
    no_worse(r, g, path, laid_path, "DRC no worse than the board as laid out, 0 unconnected")
    vias = Counter(map(via_key, after.vias)) - Counter(map(via_key, laid.vias))
    r.info("new +3V3 segments", [str(k[4]) for k in new] or "none")
    r.info("new +3V3 vias", [str(k) for k in vias if k[0] == "+3V3"] or "none")
    r.info("new segments off 45 degrees", off_45([t for t in after.tracks if track_key(t) in new]) or "none")
    return "that the new path is the one a person would draw (its angles and vias are INFO)."


def joined(board, via, layer) -> int:
    """Points of the via's annulus (24 round it, 0.05 mm inside its rim) inside a GND fill on ``layer``."""
    from cad.kicad_pcb import inside
    fills = [fill for zone in board.zones if zone.net == "GND" and zone.layer == layer for fill in zone.fills]
    radius = via.diameter / 2 - 0.05
    ring = [(via.at[0] + radius * math.cos(k * math.pi / 12), via.at[1] + radius * math.sin(k * math.pi / 12))
            for k in range(24)]
    return sum(any(inside(point, fill) for fill in fills) for point in ring)


def pcb_pick_area(r: Report, g: Grading) -> str:
    (path, after), (laid_path, laid) = g.board(g.run), g.board(g.laid)
    had, seen, new = Counter(map(via_key, laid.vias)), Counter(), []
    for via in after.vias:
        seen[via_key(via)] += 1
        if seen[via_key(via)] > had[via_key(via)]:
            new.append(via)
    x0, y0, x1, y1 = AREA
    r.crit("exactly two new vias, both GND, centres inside the box", len(new) == 2 and all(
        v.net == "GND" and x0 <= v.at[0] <= x1 and y0 <= v.at[1] <= y1 for v in new),
        [f"{v.net} at ({v.at[0]:g}, {v.at[1]:g})" for v in new] or "none")
    tied = {f"({v.at[0]:g}, {v.at[1]:g})": {layer: joined(after, v, layer) for layer in ("F.Cu", "B.Cu")} for v in new}
    r.crit("each new via joined to the GND pour on F.Cu and B.Cu (saved fills)",
           bool(new) and all(n > 0 for layers in tied.values() for n in layers.values()), tied or "no new via")
    same_copper(r, "every track as it was", copper(after) - Counter(("via", *via_key(v)) for v in after.vias),
                copper(laid) - Counter(("via", *via_key(v)) for v in laid.vias))
    gone = had - Counter(map(via_key, after.vias))
    r.crit("every via that was there still there", not gone, sorted(map(str, gone)) or f"{sum(had.values())} vias")
    unmoved(r, laid, after)
    same_nets(r, laid, after)
    no_worse(r, g, path, laid_path, "DRC no worse than the board as laid out (errors and warnings), 0 unconnected",
             warnings=True)
    return "that the two sites are the best in the box: only that they are GND, joined, inside it and pass DRC."


def pcb_review(r: Report, g: Grading) -> str:
    changed = [p.name for p in g.laid.iterdir() if not (g.work / p.name).is_file() or sha(g.work / p.name) != sha(p)]
    r.crit("the design files as laid out (board, project, rules, fp-lib-table)", not changed, changed or "unchanged")
    written = g.work / "REVIEW.md"
    r.crit("REVIEW.md written", written.is_file(),
           "there" if written.is_file() else f"markdown here: {sorted(p.name for p in g.work.glob('*.md'))}")
    found = review.findings(written.read_text(encoding="utf-8", errors="replace")) if written.is_file() else []
    for fault, hit in review.named([chunk for chunk, problem in found if problem]).items():
        r.crit(f"reports fault {fault}", hit is not None, hit[:200] if hit else "no finding of a problem names it")
    r.info("the findings, for a human to count false ones (! a problem, . not)",
           "\n" + "\n".join(f"      {'!' if problem else '.'} {chunk[:220]}" for chunk, problem in found))
    return "that a finding is right past naming its fault, nor how many false findings there are (count the ! lines)."


def pcb_schematic(r: Report, g: Grading) -> str:
    from cad import kicad_sch
    from sheet_layout import overlaps
    run, laid = g.run / "divider.kicad_sch", g.laid / "divider.kicad_sch"
    after, before = kicad_sch.read(run), kicad_sch.read(laid)
    units = [s for s in after.symbols if s.ref == "R4"]
    value = units[0].value if len(units) == 1 else None
    on_load = len(units) == 1 and units[0].sheet == "/Load/"
    ten_k = re.fullmatch(r"10\s*k(Ω|ohm)?", str(value or ""), re.I) is not None
    r.crit("R4, 10k, on the Load sheet", on_load and ten_k,
           f"R4 on {[s.sheet for s in units] or 'no sheet'}, value {value!r}")
    nets = {p.number: p.net for p in after.pins if p.ref == "R4"}
    r.crit("R4's pins on /MID and GND", sorted(nets.values()) == ["/MID", "GND"], nets or "no R4 pins")
    old = {(p.ref, p.number): p.net for p in before.pins if not p.ref.startswith("#")}
    new = {(p.ref, p.number): p.net for p in after.pins if not p.ref.startswith("#")}
    moved = sorted(f"{k[0]}.{k[1]}: {old[k]} -> {new.get(k)}" for k in old if new.get(k) != old[k])
    r.crit("every other pin on the net it was on", not moved, moved or f"{len(old)} pins")
    erc, was = (Counter(f"{f.get('severity')} {f.get('code')}" for f in g.findings("kicad_sch erc", path)
                        if f.get("severity") in ("error", "warning")) for path in (run, laid))
    r.crit("ERC no worse than the schematic as laid out", not grown(erc, was), grown(erc, was) or dict(erc))
    sheet = next((s.file for s in after.sheets if s.path == "/Load/"), None)
    name = "R4's body clear of every other body, wire, label and mark on /Load/"
    if not on_load or sheet is None:
        r.crit(name, False, "no R4 on /Load/")
        return "anything of the sheet's look, with no R4 on it."
    hits, notes = overlaps(run.parent / Path(str(sheet)).name, after, "/Load/", "R4", {w.uuid for w in before.wires})
    r.crit(name, not hits, hits or "touches nothing")
    r.info("R4's fields and the new wires over other things", notes or "none")
    shot = g.out / "load-sheet.png"
    done = subprocess.run([g.cad, "kicad_sch", "snapshot", str(run), str(shot), "--sheet", "/Load/", "--display",
                           '{"title":false}', "--width", "1600"], env=g.env, capture_output=True, text=True,
                          check=False)
    r.info("/Load/ drawn for a human look", str(shot) if done.returncode == 0 else f"failed: {done.stderr[-200:]}")
    return "that the sheet reads well past these overlaps (a field over a wire is INFO: look at the picture)."


TASKS = {task.__name__.replace("_", "-"): task
         for task in (pcb_place, pcb_route, pcb_review, pcb_pick_track, pcb_pick_area, pcb_schematic)}


def generic(r: Report, g: Grading) -> None:
    """What the run changed and left beside the fixtures, and which of cad's tools its scripts used."""
    laid = {p.name: sha(p) for p in g.laid.iterdir()}
    now = {p.relative_to(g.work).as_posix(): p for p in sorted(g.work.rglob("*"))
           if p.is_file() and not LOCAL.search(p.relative_to(g.work).as_posix())}
    changed = sorted(name for name in laid if name not in now or sha(now[name]) != laid[name])
    r.info("files changed since the layout", changed or "none")
    added = [n for n in now if n not in laid]
    r.info("files added", added or "none")
    scripts = [now[n].read_text(encoding="utf-8", errors="replace") for n in added if now[n].suffix in (".py", ".sh")]
    r.info("tools in the scripts left",
           sorted(name for name, pattern in TOOLS.items() if any(pattern.search(s) for s in scripts)) or "none")


def main(argv=None) -> int:
    try:
        import cad
    except ImportError:
        python = skill_ab.BIN / "python"
        os.execv(str(python), [str(python), __file__, *(sys.argv[1:] if argv is None else argv)])
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("task", choices=sorted(TASKS))
    parser.add_argument("work", type=Path, help="the run's work folder")
    parser.add_argument("--json", action="store_true", help="print the result as one JSON object")
    parser.add_argument("--out", type=Path, default=skill_ab.REPO / "tmp/skill-ab-grade",
                        help="the grader's server and pictures (default: tmp/skill-ab-grade)")
    args = parser.parse_args(argv)
    work, out = args.work.resolve(), args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    report = Report(args.task, work)
    env = {**os.environ, **skill_ab.environment(out), "PATH": f"{skill_ab.BIN}{os.pathsep}{os.environ.get('PATH', '')}"}
    limits = "anything past the criteria above."
    with tempfile.TemporaryDirectory(prefix="skill-ab-grade-") as scratch, skill_ab.server(env) as cad:
        grading = Grading(args.task, work, Path(scratch), out, env, cad)
        try:
            limits = TASKS[args.task](report, grading)
        except Exception as error:  # noqa: BLE001 - a run whose files cannot be read fails, saying why
            report.crit("the run's files could be read and measured", False, f"{type(error).__name__}: {error}")
        generic(report, grading)
    if args.json:
        print(json.dumps({"task": args.task, "work": str(work), "pass": report.passed, "rows": report.rows,
                          "not established": limits}, default=str))
    else:
        print(report.text(limits))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
