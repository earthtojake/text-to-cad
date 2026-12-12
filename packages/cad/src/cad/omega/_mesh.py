"""``mesh``: a GSL model meshed on request into a GLB, judged before it is handed over, and kept: the one mesh
``cad gsl validate`` judges, ``cad gsl export`` writes and ``cad gsl snapshot`` draws.

A model is its field. What a person or an agent asks of it while it is being written -- how big, how heavy, how
thin, what it looks like -- the field answers without a mesh (``cad run gsl eval``, ``cad run gsl render``), in
the time a mesh takes to start. A mesh is a translation of the field for something that needs triangles: a
slicer, a renderer, another program. So it is made when one is wanted, here, and not on every edit.

Three things make the mesh one that can be trusted and is not paid for twice:

- **The model's own values.** ``define`` gives its top-level names other values (``r=6.5``), as omega's
  evaluator takes them (a request's ``defs``): the mesh and the volume it is held to are of that part. A name the
  model does not declare is refused, with the names it does (gsl's ``describe``): gsl itself would ignore it.
- **The check.** ``gsl`` writes a mesh it got wrong as readily as a right one, so what it wrote is read back and
  judged exactly as ``check`` judges an STL (``_check``: empty, open, non-manifold, inside-out, cut off at the
  ``@scene`` box, a volume outside the bracket the evaluator proves for the field). A mesh that fails is not
  written to ``out`` and not kept.
- **The key.** A mesh that passed is kept in cad's cache (``cad.engine.places.cache_dir``, under ``omega``) by
  what made it: the model's bytes, the bytes of the files it imports, the values, the depth and the ``gsl``.
  Asked for again with nothing changed, it is copied, not meshed. The ``MESHES_KEPT`` used last are kept.
  What is written to ``out`` is whole or not there: it is copied beside it and moved into place.

Meshing is ``gsl eval``'s ``mesh``: one indexed GLB, a node for each of the model's returns, a normal at every
vertex from the field's gradient.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
import re
import sys
from pathlib import Path
from typing import Any

from cad.results import CheckResult

__all__ = ["DEFAULT_DEPTH", "MESHES_KEPT", "body_names", "bound", "digest", "key", "made_of", "mesh", "read_glb",
           "reads", "statements"]

#: The octree depth ``gsl`` meshes at when none is named (its ``--subdivision``).
DEFAULT_DEPTH = 9
#: What a kept mesh is keyed with besides its inputs: raised when what is kept, or how it is judged, changes.
_KEPT = 6
#: How many meshes cad's cache keeps, the least recently used removed past them: a mesh is megabytes, made again
#: on request (``cad cache clean`` removes them all).
MESHES_KEPT = 32

_DEFINE = re.compile(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(\S+)\s*")
_SCENE = re.compile(r"^\s*@scene\s*\(\s*([-+0-9.eE]+)", flags=re.M)
#: The files a model reads beside itself, each of gsl 0.2.0's three assets: ``importMesh 0 "scan.stl";``,
#: ``part = importStep("part.step");``, ``importWarp(0, "solved.json");``.
_IMPORTED = re.compile(r"\bimport(?:Mesh|Step|Warp)\b[^\"\n;]*\"([^\"\n]+)\"")
#: The packages a model imports by path (``import "lib/shapes";``, ``import s "lib/shapes";``): a folder under one of
#: gsl's source roots, which cad gives as the model's own folder. A standard package is gsl's own, part of its release.
_PACKAGES = re.compile(r'^\s*import\s+(?:[A-Za-z_.][A-Za-z0-9_]*\s+)?"([^"\n]+)"\s*;', flags=re.M)


def statements(define: tuple[str, ...]) -> str:
    """``define``'s values as the GSL statements omega's evaluator takes (``defs``), one a line, in the order
    given: ``("r=6.5",)`` is ``r = 6.5;``. Each is a name and a number; anything else is a ``ValueError``
    naming it, so a value never carries a statement of its own into the model."""
    lines = []
    for given in define:
        found = _DEFINE.fullmatch(given)
        try:
            number = float(found.group(2)) if found else math.nan
        except ValueError:
            number = math.nan
        if found is None or not math.isfinite(number):
            raise ValueError(f"a value is given as name=number (r=6.5), not {given!r}")
        lines.append(f"{found.group(1)} = {found.group(2)};\n")
    return "".join(lines)


def reads(model: Path, text: str) -> list[Path]:
    """The files beside ``model`` that its field is made of, by the text it holds: each asset it imports, and each
    ``.gsl`` of each package folder it imports from its own folder. A name it reads that is not there is kept too,
    missing, so it is a part of the key until it is."""
    folder = Path(model).parent
    found = {folder / name for name in _IMPORTED.findall(text)}
    for package in _PACKAGES.findall(text):
        found.add(folder / package)
        try:
            found.update(path for path in (folder / package).glob("*.gsl") if path.is_file())
        except OSError:
            pass
    return sorted(found)


def made_of(model: Path) -> tuple[dict[str, Any], tuple[tuple[Any, ...], ...]]:
    """What a model's field is made of, read once (``key``): its bytes' digest and, for each file it reads
    (``reads``), the name it has beside the model and its bytes' digest (None where it is missing, a folder's
    names where it is a package's folder). With it, the stat of each file as it was before it was read --
    ``(path, inode, size, mtime_ns, ctime_ns)``, or ``(path,)`` where there was none --, which says when to read
    them again (``cad_server.viewer.fields``)."""
    model = Path(model)
    stamps = [_stamp(model)]
    data = model.read_bytes()
    found = []
    for path in reads(model, data.decode("utf-8", errors="replace")):
        stamps.append(_stamp(path))
        name = path.relative_to(model.parent).as_posix()
        try:
            digest = (hashlib.sha256(path.read_bytes()).hexdigest() if not path.is_dir()
                      else sorted(entry.name for entry in path.iterdir()))
        except OSError:
            digest = None
        found.append([name, digest])
    return {"model": hashlib.sha256(data).hexdigest(), "reads": found}, tuple(stamps)


def _stamp(path: Path) -> tuple[Any, ...]:
    try:
        info = os.stat(path)
    except OSError:
        return (str(path),)
    return (str(path), info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def key(found: dict[str, Any], defs: str, depth: int | None, gsl: str) -> str:
    """What a mesh is kept under: a digest of the model's bytes, the bytes of each file it reads (or that it is
    missing: ``made_of``), the values, the depth and the ``gsl`` that meshes -- and not of where the model is."""
    return digest({"kept": _KEPT, **found, "defs": defs, "depth": depth or DEFAULT_DEPTH, "gsl": gsl})


def digest(made: dict[str, Any]) -> str:
    """The key of what ``made`` says a thing is made of: a SHA-256 of it as sorted JSON."""
    return hashlib.sha256(json.dumps(made, sort_keys=True).encode()).hexdigest()


def _refused_by(findings, error: Exception, where: str) -> None:
    """The finding ``gsl``'s failure makes: ``mesher_stopped`` where it stopped before it answered (``gsl eval
    stopped``: out of memory, or stopped from outside), which says nothing of the model; else ``compile_failed``,
    gsl's refusal of the model, in its words."""
    said = str(error)
    if said.startswith("gsl eval stopped"):
        why = said.partition(":")[2].strip()
        findings.add("error", "mesher_stopped", "gsl stopped before it answered: it ran out of memory or was "
                     f"stopped, so this says nothing of the model ({why or 'it said nothing'})", path=where,
                     hint=f"mesh coarser (--depth below {DEFAULT_DEPTH}), or free memory and run it again")
        return
    findings.add("error", "compile_failed", f"gsl refused the model: {said}", path=where)

def bound(entries: list[Path], keep: int, remove) -> None:
    """The ``keep`` most recently used of ``entries`` (by ``mtime``: a use touches its entry) left, ``remove``
    called with each of the others. One that is gone meanwhile, or will not go, is passed over."""
    def used(entry: Path) -> int:
        try:
            return entry.stat().st_mtime_ns
        except OSError:
            return 0

    for entry in sorted(entries, key=used, reverse=True)[keep:]:
        try:
            remove(entry)
        except OSError:
            pass


def _touched(path: Path) -> None:
    """``path`` marked as used now, for ``bound``."""
    try:
        os.utime(path)
    except OSError:
        pass


def read_glb(path: Path):
    """The triangles of every mesh in a binary glTF, as one ``(n, 3, 3)`` float64 array: what ``measure`` reads.
    Positions are as stored (omega writes each body in the model's own millimetres, with no node transform)."""
    import numpy as np

    from cad.engine.export.glb import MAGIC  # the container's magic, declared once, in the engine's writer

    data = Path(path).read_bytes()
    try:
        if len(data) < 28 or int.from_bytes(data[:4], "little") != MAGIC:
            raise ValueError
        size = int.from_bytes(data[12:16], "little")
        document = json.loads(data[20:20 + size])
        binary = data[20 + size + 8:]
        kinds = {5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "u1"}

        def values(index: int, width: int):
            accessor = document["accessors"][index]
            view = document["bufferViews"][accessor["bufferView"]]
            start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
            return np.frombuffer(binary, kinds[accessor["componentType"]], accessor["count"] * width,
                                 start).reshape(-1, width)

        found = []
        for body in document.get("meshes", ()):
            for primitive in body["primitives"]:
                positions = values(primitive["attributes"]["POSITION"], 3).astype(np.float64)
                found.append(positions[values(primitive["indices"], 1).reshape(-1, 3).astype(np.int64)])
    except (ValueError, KeyError, IndexError, TypeError):
        raise ValueError("not a GLB of triangle meshes") from None
    return np.concatenate(found) if found else np.zeros((0, 3, 3))


def _named(define: tuple[str, ...]) -> list[str]:
    """The names ``define`` gives values to, in its order (each already checked by ``statements``)."""
    return [found.group(1) for given in define if (found := _DEFINE.fullmatch(given))]


def _declared(gsl: Path, target: Path) -> set[str]:
    """The model's top-level names, as gsl's ``describe`` says them. Raises ``omega_core.EvalError`` in gsl's
    words."""
    import omega_core

    with omega_core.Session(source_paths=(target.parent,), program=str(gsl)) as session:
        return {name for name in session.document(target).describe().names if name != "return"}


#: A name in a model's text, where it is no package's member and no call: ``gear1`` in ``rotateZ(gear1, a)``.
_NAMED = re.compile(r"(?<![A-Za-z0-9_.])[A-Za-z_][A-Za-z0-9_]*(?![A-Za-z0-9_.(])")


def body_names(returns: list[str], names: set[str] | frozenset[str]) -> list[str]:
    """A short name for each of a model's returns, as gsl's ``describe`` gives them (their text): the return itself
    where it is a name (``housing``), else the first of the model's top-level ``names`` it reads
    (``transform.translate(gear1, [..])`` is ``gear1``), else ``body N``; one that repeats an earlier gets a
    number (``pin 2``)."""
    named: list[str] = []
    for index, text in enumerate(returns):
        text = str(text).strip()
        found = next((match.group(0) for match in _NAMED.finditer(text) if match.group(0) in names), None)
        base = name = found or f"body {index + 1}"
        again = 2
        while name in named:
            name, again = f"{base} {again}", again + 1
        named.append(name)
    return named


def _renamed(glb: Path, names: dict[str, str]) -> None:
    """The nodes and meshes of the binary glTF at ``glb`` named again by ``names`` (old to new), in place; its
    binary chunk untouched."""
    import struct

    data = glb.read_bytes()
    (length,) = struct.unpack_from("<I", data, 12)
    document = json.loads(data[20:20 + length])
    for kind in ("nodes", "meshes"):
        for item in document.get(kind) or ():
            if item.get("name") in names:
                item["name"] = names[item["name"]]
    text = json.dumps(document, separators=(",", ":")).encode("utf-8")
    text += b" " * (-len(text) % 4)
    rest = data[20 + length:]
    glb.write_bytes(data[:8] + struct.pack("<I", 20 + len(text) + len(rest)) + struct.pack("<I", len(text))
                    + b"JSON" + text + rest)


#: What gsl reads as an axis's box when it cannot bound the field along it (its ``nothing``) is at least this, mm.
_UNBOUNDED = 1.0e5


#: Cells across the thinnest wall when the mesher's cells are sized to the part.
_CELLS_PER_WALL = 3.0
#: Meshes tried with cells sized to the part, each with finer cells than the last, before the part's box at depth 9.
_TRIES = 3
#: Cells across the part's longest side at the least, so a chunky part keeps its curves.
_MIN_CELLS = 256
#: The finest subdivision a mesh sized to its part asks for (gsl's own is 9).
_MAX_DEPTH = 11
#: Triangles past which a mesh is made again with coarser cells, while a cell stays under half the thinnest wall.
TRIANGLE_CAP = 3_000_000


def _part_box(session, target: Path, defs: str) -> tuple[list[float], list[float]]:
    """The box gsl reads for ``target``'s returns (their ``.box``); infinite where it reads none."""
    import omega_core

    low, high = [math.inf] * 3, [-math.inf] * 3
    try:
        names = [str(name) for name in session.request({"op": "describe", "source": str(target)}).get("returns") or ()]
        for name in names:
            asked: dict[str, Any] = {"op": "eval", "source": str(target), "exprs": [f"({name}).box"],
                                     "points": [[0.0, 0.0, 0.0]]}
            if defs:
                asked["defs"] = defs
            values = [float(value[0]) for value in session.request(asked)["groups"][0]["values"]]
            low = [min(a, b) for a, b in zip(low, values[:3])]
            high = [max(a, b) for a, b in zip(high, values[3:])]
    except (omega_core.EvalError, KeyError, IndexError, TypeError, ValueError):
        return [math.inf] * 3, [-math.inf] * 3
    return low, high


def _field(session, target: Path, defs: str, points: list[list[float]]) -> list[tuple[float, list[float]] | None]:
    """The union of ``target``'s returns at each point: its value and unit gradient, or None where either is not
    finite (gsl can answer a gradient whose every component is None)."""
    asked: dict[str, Any] = {"op": "eval", "source": str(target), "points": points}
    if defs:
        asked["defs"] = defs
    groups = session.request(asked)["groups"]
    out: list[tuple[float, list[float]] | None] = []
    for i in range(len(points)):
        found = [(group["values"][0][i], group["gradients"][0][i]) for group in groups
                 if group["values"][0][i] is not None and group["gradients"][0][i] is not None
                 and None not in group["gradients"][0][i]]
        if not found:
            out.append(None)
            continue
        value, gradient = min(found, key=lambda pair: pair[0])
        size = math.sqrt(sum(c * c for c in gradient))
        out.append((value, [c / size for c in gradient]) if size > 1e-9 else None)
    return out


def thinnest_wall(session, target: Path, defs: str, low: list[float], high: list[float], *,
                  samples: int = 20000, rays: int = 2000, steps: int = 24) -> float | None:
    """The thinnest wall of ``target`` in the box ``low``..``high``, mm: from points inside it, the chord along the
    field's gradient out to the surface both ways, sphere-traced with the field's value over its slope; the 2nd
    percentile of those chords, so a stray short one does not rule. None where too few chords close."""
    import omega_core

    rng = random.Random(0)
    points = [[rng.uniform(lo, hi) for lo, hi in zip(low, high)] for _ in range(samples)]
    try:
        fields = _field(session, target, defs, points)
        starts = [(point, sample[1]) for point, sample in zip(points, fields)
                  if sample is not None and sample[0] < 0][:rays]
        travelled = [0.0] * (2 * len(starts))
        closed = [False] * (2 * len(starts))
        far = math.dist(low, high)
        for _ in range(steps):
            live = [i for i in range(len(travelled)) if not closed[i] and travelled[i] < far]
            if not live:
                break
            asked = []
            for i in live:
                point, normal = starts[i // 2]
                sign = 1.0 if i % 2 == 0 else -1.0
                asked.append([p + sign * travelled[i] * n for p, n in zip(point, normal)])
            for i, sample in zip(live, _field(session, target, defs, asked)):
                if sample is None:
                    travelled[i] = math.inf
                elif sample[0] >= 0:
                    closed[i] = True
                else:
                    travelled[i] += max(0.9 * -sample[0], 0.01)
    except (omega_core.EvalError, KeyError, IndexError, TypeError, ValueError):
        return None
    chords = sorted(travelled[2 * j] + travelled[2 * j + 1] for j in range(len(starts))
                    if closed[2 * j] and closed[2 * j + 1])
    return chords[int(0.02 * (len(chords) - 1))] if len(chords) >= 20 else None


def _cube(low: list[float], high: list[float], cell: float) -> tuple[list[float], int]:
    """A cube about the box ``low``..``high`` cut into cubic cells of about ``cell`` mm, two cells clear of the box
    on every side, at a depth of at most ``_MAX_DEPTH``: the region and the subdivision to mesh it at."""
    longest = max(hi - lo for lo, hi in zip(low, high))
    depth = max(1, math.ceil(math.log2((longest + 4 * cell) / cell)))
    if depth > _MAX_DEPTH:
        depth = _MAX_DEPTH
        cell = longest / (2 ** depth - 4)
    side = cell * 2 ** depth
    centre = [(lo + hi) / 2 for lo, hi in zip(low, high)]
    return [c - side / 2 for c in centre] + [c + side / 2 for c in centre], depth


def region(session, target: Path, defs: str, depth: int, half: float) -> list[float]:
    """The box to mesh ``target`` in at a named depth: the box gsl reads for its returns (``.box``, as ``gsl compile``
    meshes), grown two cells and kept inside the ``@scene`` box, axis by axis; the scene's extent where an axis is
    unbounded. gsl cuts every axis of the box into the same number of cells, so a thin part meshed in the whole
    scene cube gets cells as thick as its walls, and a mesh with holes or seams three triangles share."""
    low, high = _part_box(session, target, defs)
    box_low, box_high = [], []
    for lo, hi in zip(low, high):
        if not (math.isfinite(lo) and math.isfinite(hi)) or hi <= lo:
            lo, hi = -half, half
        grow = 2.0 * (hi - lo) / 2 ** depth
        box_low.append(-half if lo <= -_UNBOUNDED else max(-half, lo - grow))
        box_high.append(half if hi >= _UNBOUNDED else min(half, hi + grow))
    return box_low + box_high


def _meshed(gsl: Path, target: Path, defs: str, depth: int | None, half: float,
            out: Path) -> tuple[dict[str, Any], Any]:
    """``gsl eval``'s ``mesh`` of ``target`` with ``defs``, written to ``out``: its answer (the bodies and what their
    triangles say, the region, subdivision, cell and thinnest wall it was meshed with) and its triangles, each body
    and its node in the GLB named short (``body_names``). Raises ``omega_core.EvalError`` in gsl's words.

    With no ``depth`` the cells are cubes sized to the part's thinnest wall (``thinnest_wall``), in a cube about its
    box; a mesh with a stray seam or hole is made again with finer cells, one past ``TRIANGLE_CAP`` with coarser
    ones, and the box-at-depth-9 mesh is the last resort. A named ``depth`` meshes the part's own box at it."""
    import omega_core

    from cad.omega._check import measure

    def sound(measured: dict) -> bool:
        return not measured.get("non_manifold_edges") and not measured.get("open_edges")

    with omega_core.Session(source_paths=(target.parent,), program=str(gsl)) as session:

        def made(where: list[float], subdivision: int, path: Path) -> tuple[dict[str, Any], Any, dict]:
            request: dict[str, Any] = {"op": "mesh", "source": str(target), "out": str(path), "region": where,
                                       "subdivision": subdivision}
            if defs:
                request["defs"] = defs
            answer = dict(session.request(request), region=where, subdivision=subdivision)
            triangles = read_glb(path)
            return answer, triangles, measure(triangles)

        plans: list[tuple[list[float], int, float | None]] = []
        wall = None
        if not depth:
            low, high = _part_box(session, target, defs)
            low = [-half if not math.isfinite(lo) or lo <= -_UNBOUNDED else max(-half, lo) for lo in low]
            high = [half if not math.isfinite(hi) or hi >= _UNBOUNDED else min(half, hi) for hi in high]
            if all(lo < hi for lo, hi in zip(low, high)):
                wall = thinnest_wall(session, target, defs, low, high)
            if wall:
                longest = max(hi - lo for lo, hi in zip(low, high))
                cell = min(wall / _CELLS_PER_WALL, longest / _MIN_CELLS)
                while len(plans) < _TRIES:
                    where, subdivision = _cube(low, high, cell)
                    plans.append((where, subdivision, (where[3] - where[0]) / 2 ** subdivision))
                    if subdivision >= _MAX_DEPTH:
                        break
                    cell *= 0.8
        plans.append((region(session, target, defs, depth or DEFAULT_DEPTH, half), depth or DEFAULT_DEPTH, None))

        answer: dict[str, Any] = {}
        triangles: Any = None
        for where, subdivision, cell in plans:
            answer, triangles, measured = made(where, subdivision, out)
            answer["cell_mm"] = cell
            if not sound(measured):
                continue
            if cell and wall and measured["triangles"] > TRIANGLE_CAP and cell < wall / 2:
                coarser = min(wall / 2, cell * math.sqrt(measured["triangles"] / TRIANGLE_CAP))
                trying = out.with_name(out.stem + ".coarser.glb")
                try:
                    where, subdivision = _cube(low, high, coarser)
                    tried = made(where, subdivision, trying)
                    if sound(tried[2]):
                        trying.replace(out)
                        answer, triangles = dict(tried[0], cell_mm=(where[3] - where[0]) / 2 ** subdivision), tried[1]
                finally:
                    trying.unlink(missing_ok=True)
            break
        answer["wall_mm"] = wall
        described = session.document(target).describe()
    returns = [str(body.get("name")) for body in answer.get("bodies") or ()]
    short = dict(zip(returns, body_names(returns, {name for name in described.names if name != "return"})))
    _renamed(out, short)
    answer["bodies"] = [dict(body, name=short.get(str(body.get("name")), body.get("name")))
                        for body in answer.get("bodies") or ()]
    return answer, triangles


def mesh(path: Path, out: Path | None = None, *, define: tuple[str, ...] = (), depth: int | None = None,
         strict: bool = False, verbose: bool = False) -> CheckResult:
    from cad._internal.validation_door import failed, resolved_target

    for _attempt in range(3):
        result = _mesh(path, out, define=define, depth=depth, strict=strict, verbose=verbose)
        if result is not None:
            return result
    return failed(resolved_target(path, label="omega"), "the model changed during meshing: finish saving it and "
                  "try again", code="inputs_changed")


def _mesh(path: Path, out: Path | None, *, define: tuple[str, ...], depth: int | None,
          strict: bool, verbose: bool) -> CheckResult | None:
    import importlib.util
    import shutil

    from cad._internal.atomic_replace import replace_atomic, temp_suffix, write_bytes_atomic
    from cad._internal.findings import FindingsReport
    from cad._internal.validation_door import blocks, display_path, failed, resolved_target, result_from_findings
    from cad.engine.places import cache_dir
    from cad.omega._check import SUFFIXES, Bracket, _judge, _judge_volume, bracket, measure
    from cad.omega._program import EXTRA, GSL, OmegaMissingError, find_gsl

    target = resolved_target(path, label="omega")
    if verbose:
        print(f"[omega] meshing {target}", file=sys.stderr)
    if target.suffix.lower() not in SUFFIXES:
        return failed(target, f"target must be a {' or '.join(SUFFIXES)} file")
    if not target.is_file():
        return failed(target, "file not found")
    if out is not None and Path(out).suffix.lower() != ".glb":
        return failed(target, f"the mesh is written as a GLB, so out is a .glb, not {Path(out).name} "
                              "(cad glb export converts the GLB to STL or 3MF)")
    if depth is not None and depth < 1:
        return failed(target, f"depth is the mesher's octree depth, 1 or more (gsl's own is {DEFAULT_DEPTH}), "
                              f"not {depth}")
    where = display_path(target)
    findings = FindingsReport()

    def refused(measurements: dict | None = None) -> CheckResult:
        result = result_from_findings(target, findings.deduplicated(), strict=strict, summary="")
        return CheckResult(ok=result.ok, path=result.path, findings=result.findings, summary=result.summary,
                           measurements=measurements or {})

    try:
        defs = statements(tuple(define))
    except ValueError as error:
        findings.add("error", "bad_define", str(error), path=where,
                     hint="give each value as name=number, the name one the model declares at its top level")
        return refused()
    inputs = made_of(target)
    scene = _SCENE.search(target.read_text(encoding="utf-8", errors="replace"))
    try:
        half = float(scene.group(1)) / 2.0 if scene else 0.0
    except ValueError:
        half = 0.0
    if not half > 0:
        findings.add("error", "no_scene", "the model has no @scene, so there is no box to mesh it in: gsl's own "
                     "guess of one cuts off features thinner than its search's cells", path=where,
                     hint="add @scene(size) as the first line: an edge of size mm, centred on the origin, that "
                          "holds the whole part")
        return refused()

    if importlib.util.find_spec("omega_core") is None:
        raise ModuleNotFoundError(f"omega_core comes with cad's omega integration: install {EXTRA}, or run the script "
                                  f"with cad run (add `{EXTRA}` to its header)", name="omega_core")
    import omega_core

    from cad._internal import programs

    try:
        gsl = find_gsl()
    except OmegaMissingError as error:
        return failed(target, str(error), code="program_missing")
    if define:
        # A value for a name the model does not declare would be a statement gsl ignores: the part meshed would be
        # the model's own, said to be another.
        try:
            declared = _declared(gsl, target)
        except omega_core.EvalError as error:
            _refused_by(findings, error, where)
            return refused()
        unknown = [name for name in _named(define) if name not in declared]
        if unknown:
            findings.add("error", "unknown_define", f"the model declares no {', '.join(unknown)}: its top-level names "
                         f"are {', '.join(sorted(declared)) or 'none'}", path=where,
                         hint="give a value to one of the model's own top-level names (gsl eval's describe lists them)")
            return refused()
    kept_under = key(inputs[0], defs, depth, programs.version(GSL, gsl) or "")
    kept = cache_dir() / "omega"
    glb, record = kept / f"{kept_under}.glb", kept / f"{kept_under}.json"

    measurements: Any = None
    if glb.is_file() and record.is_file():
        try:
            measurements = json.loads(record.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            measurements = None
        else:
            _touched(record)
    cached = measurements is not None
    if cached:
        # What was kept passed; its warnings are said again, and under ``strict`` they refuse it as they would have.
        _judge(findings, measurements, half, where)
        if measurements.get("field_volume_mm3"):
            low, high = measurements["field_volume_mm3"]
            unproven = measurements.get("field_volume_unproven")
            _judge_volume(findings, measurements, Bracket(low, high, unproven is None,
                                                          None if unproven == "wide" else unproven), where)
        if blocks(findings, strict=strict):
            return refused(measurements)
    else:
        kept.mkdir(parents=True, exist_ok=True)
        suffix = temp_suffix()
        making = kept / f"{kept_under}{suffix}.glb"
        try:
            try:
                answer, triangles = _meshed(gsl, target, defs, depth, half, making)
            except omega_core.EvalError as error:
                _refused_by(findings, error, where)
                return refused()
            except (OSError, ValueError) as error:
                findings.add("error", "unreadable_mesh", f"gsl's mesh does not read: {error}", path=where)
                return refused()
            measurements = measure(triangles)
            measurements.update(scene_half_mm=half, depth=answer.get("subdivision"), defs=defs,
                                region=answer.get("region"), cell_mm=answer.get("cell_mm"),
                                thinnest_wall_mm=answer.get("wall_mm"),
                                bodies=[{"name": body.get("name"), "triangles": body.get("triangles"),
                                         "volume_mm3": body.get("volumeMm3")} for body in answer.get("bodies") or ()])
            _judge(findings, measurements, half, where)
            if not findings.errors:
                try:
                    proved = bracket(gsl, target, defs, half)
                except omega_core.EvalError as error:
                    findings.add("error", "volume_not_measured", "omega's evaluator measured no volume, so a lost "
                                 f"wall cannot be ruled out: {error}", path=where)
                else:
                    _judge_volume(findings, measurements, proved, where)
            if made_of(target) != inputs:
                return None
            if blocks(findings, strict=strict):
                return refused(measurements)
            # Kept only once it has passed, the mesh before its record: a record names a mesh that is there.
            replace_atomic(making, glb)
            write_bytes_atomic(record, json.dumps(measurements).encode("utf-8"))
            bound(list(kept.glob("*[0-9a-f].json")), MESHES_KEPT,
                  lambda old: (old.unlink(), old.with_suffix(".glb").unlink(missing_ok=True)))
        finally:
            making.unlink(missing_ok=True)

    written = glb
    if out is not None:
        # Whole or not at all: a file being written is never the one asked for.
        written = Path(out).expanduser().absolute()
        written.parent.mkdir(parents=True, exist_ok=True)
        copying = written.with_name(f".{written.name}{temp_suffix()}")
        try:
            shutil.copyfile(glb, copying)
            replace_atomic(copying, written)
        finally:
            copying.unlink(missing_ok=True)
    measurements = dict(measurements, glb=str(written), cached=cached)
    low, high = measurements["bbox_min"], measurements["bbox_max"]
    size = " x ".join(f"{b - a:.4g}" for a, b in zip(low, high))
    arrow = "" if out is None else f" -> {display_path(written)}"
    summary = (f"OK {where}{arrow}: {measurements['triangles']} triangles, "
               f"{measurements['volume_mm3']:.6g} mm3, {size} mm, in @scene({2 * half:g})"
               + (" (kept from an earlier mesh)" if cached else ""))
    result = result_from_findings(target, findings.deduplicated(), strict=strict, summary=summary)
    return CheckResult(ok=result.ok, path=result.path, findings=result.findings, summary=result.summary,
                       measurements=measurements)
