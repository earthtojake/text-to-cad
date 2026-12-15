"""``check``: a GSL model meshed by omega's ``gsl`` and the mesh judged against the model's field, as ``cad gsl
validate FILE`` does.

``gsl compile -t stl`` exits 0 on a mesh it got wrong: an empty one when every wall is thinner than a cell, one
that keeps a floor and loses the walls standing on it, one cut off where the part leaves the box it was meshed in,
holes and edges shared by four or more triangles where its dual contouring met a field it could not resolve. A
person sees none of it in a viewer. So the mesh is measured here, from the STL's own triangles (numpy alone), and
held to the field through omega's own evaluator (``omega_core.Session``, the extra's client):

- ``compile_failed``: ``gsl`` refused the model, in its words.
- ``mesher_stopped``: ``gsl`` stopped before it answered (out of memory, or stopped from outside): no word on the
  model, which may well be sound.
- ``no_scene``: the model has no ``@scene``. Without one ``gsl`` searches for the box the field fills
  (``--bbox auto``), and that search misses features thinner than its cells, so the mesh is cut off with no word.
  ``@scene(size)`` names the box: an edge of ``size`` mm centred on the origin.
- ``empty_mesh``: no triangles at all.
- ``open_edges`` and ``non_manifold``: an edge of one triangle, or of three and more. A solid's every edge is
  shared by exactly two.
- ``inside_out``: the triangles enclose a negative volume, so their faces point inward.
- ``cut_off``: the mesh reaches a face of the ``@scene`` box, so the part goes on past it (or the field never
  ends: a floor plane).
- ``volume_mismatch``: the mesh's volume lies outside the bracket omega's evaluator proves for the field over
  the box, beyond a margin of its own, so something the field holds was not meshed (a wall thinner than a cell)
  or the mesh holds what the field does not.
- ``volume_unproven`` (a warning): the evaluator's bracket reaches further than ``VOLUME_TOLERANCE`` either side of
  its middle (its time or budget ran out first: a lattice, a blend; or a field it bounds from above alone, such as
  an imported mesh's ``vdbSdf``), so a mesh inside that wide bracket may still have lost a wall: the check says it proved
  nothing finer than the bracket, rather than that it passed. A warning, since the mesh may well be sound; under
  ``strict`` it blocks.
- ``degenerate_triangles`` (a warning): triangles of zero area, which a slicer drops and a B-rep sewer cannot.

Every measurement is a row of ``measurements`` (``--json``).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, NamedTuple

from cad.results import CheckResult

__all__ = ["SUFFIXES", "VOLUME_MARGIN", "VOLUME_TOLERANCE", "Bracket", "bracket", "check", "measure", "read_stl"]

SUFFIXES = (".gsl",)
#: The relative tolerance the evaluator's volume bracket is asked for, and the margin a mesh's volume may lie
#: outside it: a mesh's facets cut a curved surface's chords, so a fine mesh of a sphere holds a little less than
#: the field does.
VOLUME_TOLERANCE = 0.01
VOLUME_MARGIN = 0.02
#: The longest one ``gsl`` run may take (s).
TIMEOUT_S = 900.0


def check(path: Path, *, mesh: Path | None = None, strict: bool = False, verbose: bool = False) -> CheckResult:
    from cad._internal.findings import FindingsReport
    from cad._internal.validation_door import blocks, display_path, failed, resolved_target, result_from_findings
    from cad.omega._program import EXTRA, OmegaMissingError, find_gsl

    target = resolved_target(path, label="omega")
    if verbose:
        print(f"[omega] checking {target}", file=sys.stderr)
    if target.suffix.lower() not in SUFFIXES:
        return failed(target, f"target must be a {' or '.join(SUFFIXES)} file")
    if not target.is_file():
        return failed(target, "file not found")
    given = None if mesh is None else Path(mesh).expanduser().absolute()
    if given is not None and not given.is_file():
        return failed(target, f"mesh not found: {given}")
    import importlib.util

    if importlib.util.find_spec("omega_core") is None:
        raise ModuleNotFoundError(f"omega_core comes with cad's omega integration: install {EXTRA}, or run the script "
                                  f"with cad run (add `{EXTRA}` to its header)", name="omega_core")
    try:
        gsl = find_gsl()
    except OmegaMissingError as error:
        return failed(target, str(error), code="program_missing")

    where = display_path(target)
    findings = FindingsReport()
    measurements: dict = {}
    summary = ""
    import tempfile

    with tempfile.TemporaryDirectory(prefix="cad-omega-", ignore_cleanup_errors=True) as scratch:
        out = Path(scratch) / (target.stem + (".stl" if given is None else ".ast.json"))
        meta = Path(scratch) / "meta.json"
        # A model that names no box is refused below without running gsl's own guess of one.
        said = _compile(gsl, target, out, meta, mesh=given is None) if _names_scene(target) else None
        if said is not None:
            findings.add("error", "compile_failed", f"gsl refused the model: {said}", path=where)
        else:
            scene = (json.loads(meta.read_text(encoding="utf-8")) or {}).get("scene") if meta.is_file() else None
            if not scene or not scene.get("size"):
                findings.add("error", "no_scene", "the model has no @scene, so gsl guessed the box it meshes in, and "
                             "its guess cuts off features thinner than its search's cells", path=where,
                             hint="add @scene(size) as the first line: an edge of size mm, centred on the origin, "
                                  "that holds the whole part")
            else:
                half = float(scene["size"]) / 2.0
                stl = given if given is not None else out
                try:
                    triangles = read_stl(stl)
                except ValueError as error:
                    findings.add("error", "unreadable_mesh", f"{display_path(stl)}: {error}", path=where)
                else:
                    measurements = measure(triangles)
                    measurements["scene_half_mm"] = half
                    _judge(findings, measurements, half, where)
                    if not findings.errors:
                        import omega_core

                        try:
                            proved = bracket(gsl, target, "", half)
                        except omega_core.EvalError as error:
                            findings.add("error", "volume_not_measured", "omega's evaluator measured no volume, so a "
                                         f"lost wall cannot be ruled out: {error}", path=where)
                        else:
                            _judge_volume(findings, measurements, proved, where)
                    if not blocks(findings, strict=strict):
                        low, high = measurements["bbox_min"], measurements["bbox_max"]
                        size = " x ".join(f"{b - a:.4g}" for a, b in zip(low, high))
                        summary = (f"OK {where}: {measurements['triangles']} triangles, "
                                   f"{measurements['volume_mm3']:.6g} mm3, {size} mm, in @scene({scene['size']:g})")
    result = result_from_findings(target, findings.deduplicated(), strict=strict, summary=summary)
    return CheckResult(ok=result.ok, path=result.path, findings=result.findings, summary=result.summary,
                       measurements=measurements)


def _names_scene(target: Path) -> bool:
    """Whether the model names the box it is meshed in: a line that starts ``@scene(``."""
    import re

    return re.search(r"^\s*@scene\s*\(", target.read_text(encoding="utf-8", errors="replace"), flags=re.M) is not None


def _compile(gsl: Path, target: Path, out: Path, meta: Path, *, mesh: bool) -> str | None:
    """Run ``gsl compile`` on ``target`` with gsl's own defaults (``-t stl``: mdc at its default depth, in the
    ``@scene`` box), or ``-t ast`` where a mesh was given and only the scene is read; None, or gsl's words when it
    refuses."""
    from cad._internal.programs import private_run

    command = [str(gsl), "compile", "-t", "stl" if mesh else "ast", "-o", str(out), "-m", str(meta), str(target)]
    with private_run("cad-gsl-") as (_folder, env):
        try:
            done = subprocess.run(command, cwd=target.parent, env=env, capture_output=True, text=True,
                                  errors="replace", timeout=TIMEOUT_S, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return f"gsl compile took longer than {TIMEOUT_S:.0f} s"
        except OSError as error:
            return f"gsl does not run: {error.strerror or error}"
    if done.returncode == 0:
        return None
    return _said(done.stderr) or f"gsl compile exited {done.returncode}"


def _said(stderr: str) -> str:
    """gsl's own words for a refusal: its error lines, without its progress lines (``mdc phase``, ``[mesh]``)."""
    lines = [line.strip() for line in stderr.splitlines()
             if line.strip() and "mdc phase" not in line and not line.lstrip().startswith("[mesh]")]
    return " ".join(lines[-3:])


def read_stl(path: Path):
    """The triangles of a binary or ASCII STL, as an ``(n, 3, 3)`` float64 array."""
    import numpy as np

    data = Path(path).read_bytes()
    if len(data) >= 84:
        count = int.from_bytes(data[80:84], "little")
        if len(data) == 84 + 50 * count:
            record = np.dtype([("normal", "<f4", 3), ("vertices", "<f4", (3, 3)), ("attribute", "<u2")])
            return np.frombuffer(data, dtype=record, count=count, offset=84)["vertices"].astype(np.float64)
    text = data.decode("ascii", errors="replace")
    if not text.lstrip().startswith("solid"):
        raise ValueError("not an STL")
    values = [line.split()[1:4] for line in text.splitlines() if line.strip().startswith("vertex")]
    if len(values) % 3:
        raise ValueError("an ASCII STL whose vertices are not in threes")
    return np.asarray(values, dtype=np.float64).reshape(-1, 3, 3)


def measure(triangles) -> dict:
    """What a mesh is, from its triangles alone: how many, the edges shared by one triangle and by three or more
    (vertices welded where they are equal), the zero-area triangles, the signed volume and the box."""
    import numpy as np

    count = len(triangles)
    if count == 0:
        return {"triangles": 0, "open_edges": 0, "non_manifold_edges": 0, "degenerate_triangles": 0,
                "volume_mm3": 0.0, "bbox_min": [0.0, 0.0, 0.0], "bbox_max": [0.0, 0.0, 0.0]}
    points = triangles.reshape(-1, 3)
    _unique, index = np.unique(points, axis=0, return_inverse=True)
    faces = index.reshape(-1, 3)
    edges = np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), axis=1)
    _edges, uses = np.unique(edges, axis=0, return_counts=True)
    a, b, c = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    cross = np.cross(b - a, c - a)
    area = 0.5 * np.linalg.norm(cross, axis=1)
    volume = float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)
    return {"triangles": int(count), "open_edges": int((uses == 1).sum()), "non_manifold_edges": int((uses > 2).sum()),
            "degenerate_triangles": int((area <= 1e-12).sum()), "volume_mm3": volume,
            "bbox_min": [float(v) for v in points.min(axis=0)], "bbox_max": [float(v) for v in points.max(axis=0)]}


#: What mends a mesh with holes or with edges three triangles share: where a lattice or another body meets its skin
#: only along a line, the mesher cannot tell one solid there.
SEAMS = ("where a lattice or another body meets the part's skin, overlap the two and join them with a round blend, "
         "then mesh finer (--depth)")


def _depth() -> int:
    """The octree depth ``gsl`` meshes at when none is named, as ``--depth`` says it."""
    from cad.omega._mesh import DEFAULT_DEPTH

    return DEFAULT_DEPTH


def _judge(findings, measured: dict, half: float, where: str) -> None:
    """The findings a mesh's own measurements make (``measure``), against its ``@scene`` box's half-edge."""
    if measured["triangles"] == 0:
        findings.add("error", "empty_mesh", "gsl wrote no triangles: every wall is thinner than a mesh cell, or the "
                     "field is empty inside @scene", path=where,
                     hint=f"thicken the walls, or mesh finer: --depth above {_depth()}")
        return
    if measured["open_edges"]:
        findings.add("error", "open_edges", f"{measured['open_edges']} edges belong to one triangle: the mesh has "
                     "holes, so it is no solid", path=where, hint=SEAMS)
    if measured["non_manifold_edges"]:
        findings.add("error", "non_manifold", f"{measured['non_manifold_edges']} edges are shared by three or more "
                     "triangles: the mesh is no single solid there (bodies touching along an edge, or a mesher "
                     "fault)", path=where, hint="thicken the pinched wall or round the crevice. " + SEAMS)
    if measured["volume_mm3"] <= 0:
        findings.add("error", "inside_out", f"the triangles enclose {measured['volume_mm3']:.6g} mm3: their faces "
                     "point inward", path=where)
    reach = half * (1.0 - 1e-4)
    sides = [f"{'-' if bound == 'min' else '+'}{axis}"
             for bound, values in (("min", measured["bbox_min"]), ("max", measured["bbox_max"]))
             for axis, value in zip("xyz", values) if abs(value) >= reach]
    if sides:
        findings.add("error", "cut_off", f"the mesh reaches the @scene box at {', '.join(sides)} ({half:g} mm from "
                     "the origin): the part goes on past it, or the field never ends there", path=where,
                     hint="make @scene's size larger than the part, centred on the origin, or bound the field")
    if measured["degenerate_triangles"]:
        findings.add("warning", "degenerate_triangles", f"{measured['degenerate_triangles']} triangles have no "
                     "area", path=where)


class Bracket(NamedTuple):
    """The volume omega's evaluator proves for a field, mm3: it lies between ``lower`` and ``upper``; ``converged``
    where that is as narrow as was asked, else ``reason`` says what stopped it (``time``, ``budget``, ``depth``)."""

    lower: float
    upper: float
    converged: bool
    reason: str | None


def bracket(gsl: Path, target: Path, defs: str, half: float) -> Bracket:
    """The bracket omega's evaluator proves for the volume where the model's field, with ``defs``, is negative over
    its ``@scene`` box, asked of the model's file, so what it imports is read beside it. Raises
    ``omega_core.EvalError`` in gsl's words."""
    import omega_core

    request: dict[str, Any] = {"op": "volume", "source": str(target), "relativeTolerance": VOLUME_TOLERANCE,
                               "region": [-half, -half, -half, half, half, half]}
    if defs:
        request["defs"] = defs
    with omega_core.Session(source_paths=(target.parent,), program=str(gsl)) as session:
        answer = session.request(request)
    return Bracket(float(answer["lowerMm3"]), float(answer["upperMm3"]), bool(answer.get("converged", True)),
                   answer.get("reason"))


def _judge_volume(findings, measurements: dict, proved: Bracket, where: str) -> None:
    """The mesh's volume held to the field's bracket: its rows in ``measurements`` (``field_volume_mm3`` and, where
    the bracket did not narrow, ``field_volume_unproven``: what stopped it) and the findings it makes."""
    low, high = proved.lower, proved.upper
    volume = measurements["volume_mm3"]
    measurements["field_volume_mm3"] = [low, high]
    # The bracket always holds, so a mesh outside it is wrong however wide it is.
    if not low * (1.0 - VOLUME_MARGIN) <= volume <= high * (1.0 + VOLUME_MARGIN):
        why = ("something the field holds was not meshed (a wall thinner than a mesh cell)" if volume < low
               else "the mesh holds more than the field")
        findings.add("error", "volume_mismatch", f"the mesh holds {volume:.6g} mm3 and the field {low:.6g} to "
                     f"{high:.6g} mm3: {why}",
                     path=where, hint=f"mesh finer (--depth above {_depth()}) or thicken the thin walls")
        return
    # How far the bracket reaches either side of its middle, as a share of the middle. A bracket that narrow proves
    # the tolerance whether or not the evaluator also stopped on its time: what it proved is what is judged.
    spread = (high - low) / (high + low) if low > 0 else float("inf")
    if spread <= VOLUME_TOLERANCE:
        return
    measurements["field_volume_unproven"] = proved.reason or "wide"
    said = (f"to +-{100 * spread:.3g}% about {(high + low) / 2:.6g} mm3" if spread != float("inf")
            else "from above alone (no lower bound)")
    stopped = f" (it stopped: {proved.reason})" if proved.reason else ""
    findings.add("warning", "volume_unproven", f"omega's evaluator bracketed the field's volume only {said}, "
                 f"{low:.6g} to {high:.6g} mm3{stopped}, wider than the +-{100 * VOLUME_TOLERANCE:g}% the check asks: "
                 f"the mesh's {volume:.6g} mm3 lies inside it, so a wall the mesh lost is not ruled out", path=where,
                 hint=f"look at the part's picture (cad gsl snapshot) for a missing wall, or mesh finer "
                      f"(--depth above {_depth()})")
