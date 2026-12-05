"""``validate``: a GSL model meshed by omega's ``gsl`` and the mesh judged against the model's field, as ``cad inspect
part.gsl`` does; the mesh that passes is kept, for the viewer and for ``cad export`` and ``cad snapshot`` of the model.

``gsl`` exits 0 on a mesh it got wrong: an empty one when every wall is thinner than a cell, one that keeps a floor
and loses the walls standing on it, one cut off where the part leaves the box it was meshed in, holes and edges
shared by four or more triangles where its dual contouring met a field it could not resolve. A person sees none of
it in a viewer. So the model is compiled (``gsl compile -t ast``: its words where it refuses, its ``@scene``), meshed
by omega's evaluator (``gsl eval``'s ``mesh``, ``omega_core.Session``: one GLB, a node a top-level return, a normal at
every vertex from the field's gradient, dual contouring at depth 9 in the ``@scene`` box, as ``gsl compile`` meshes),
and the mesh measured here from its own triangles (numpy alone) and held to the field through the same evaluator:

- ``compile_failed``: ``gsl`` refused the model, in its words.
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
  the box (each return's, summed: each is a body of its own), beyond a margin of its own, so something the field
  holds was not meshed (a wall thinner than a cell) or the mesh holds what the field does not.
- ``degenerate_triangles`` (a warning): triangles of zero area, which a slicer drops and a B-rep sewer cannot.

A mesh that passes is kept with the check's record, and a check that fails writes its record alone
(``cad.gsl._kept``): the viewer shows the kept mesh, and says when the model has changed since or its last check
failed. A mesh given (``mesh``: an STL or a GLB of the model, a finer one of the agent's own) is judged the same way
and keeps nothing. Every measurement is a row of ``measurements`` (``--json``).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from cad.results import CheckResult

__all__ = ["DEPTH", "SUFFIXES", "VOLUME_MARGIN", "VOLUME_TOLERANCE", "measure", "read_glb", "read_stl", "validate"]

SUFFIXES = (".gsl",)
#: The octree depth the mesh is made at: ``gsl compile``'s own default (``--subdivision``).
DEPTH = 9
#: The relative tolerance the evaluator's volume bracket is asked for, and the margin a mesh's volume may lie
#: outside it: a mesh's facets cut a curved surface's chords, so a fine mesh of a sphere holds a little less than
#: the field does.
VOLUME_TOLERANCE = 0.01
VOLUME_MARGIN = 0.02
#: The longest one ``gsl`` run may take (s).
TIMEOUT_S = 900.0


def validate(path: Path, *, mesh: Path | None = None, strict: bool = False, verbose: bool = False) -> CheckResult:
    from cad._internal.findings import FindingsReport
    from cad._internal.validation_door import blocks, display_path, failed, resolved_target, result_from_findings
    from cad.omega._program import EXTRA, OmegaMissingError, find_gsl

    target = resolved_target(path, label="gsl")
    if verbose:
        print(f"[gsl] checking {target}", file=sys.stderr)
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
    data = target.read_bytes()
    findings = FindingsReport()
    measurements: dict = {}
    summary = ""
    scene_size = None
    import tempfile

    with tempfile.TemporaryDirectory(prefix="cad-gsl-", ignore_cleanup_errors=True) as scratch:
        meta = Path(scratch) / "meta.json"
        made = None
        # A model that names no box is refused below without running gsl's own guess of one.
        said = _compile(gsl, target, meta) if _names_scene(target) else None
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
                scene_size = float(scene["size"])
                half = scene_size / 2.0
                import omega_core

                with omega_core.Session(source_paths=(target.parent,), program=str(gsl)) as session:
                    # The model by its path, as gsl compile reads it: its @scene, comments and imports as written.
                    document = session.document(target)
                    triangles = None
                    if given is not None:
                        try:
                            triangles = read_glb(given) if given.suffix.lower() == ".glb" else read_stl(given)
                        except ValueError as error:
                            findings.add("error", "unreadable_mesh", f"{display_path(given)}: {error}", path=where)
                    else:
                        made = Path(scratch) / "mesh.glb"
                        try:
                            document.mesh(made, region=(-half, -half, -half, half, half, half), subdivision=DEPTH)
                            triangles = read_glb(made)
                        except omega_core.EvalError as error:
                            findings.add("error", "compile_failed", f"gsl refused the model: {error}", path=where)
                    if triangles is not None:
                        measurements = measure(triangles)
                        measurements["scene_half_mm"] = half
                        _judge(findings, measurements, half, where)
                        if not findings.errors:
                            bracket = _volume(document, half, findings, where)
                            if bracket is not None:
                                measurements["field_volume_mm3"] = list(bracket)
                                _judge_volume(findings, measurements["volume_mm3"], bracket, where)
                if not blocks(findings, strict=strict) and measurements:
                    low, high = measurements["bbox_min"], measurements["bbox_max"]
                    size = " x ".join(f"{b - a:.4g}" for a, b in zip(low, high))
                    summary = (f"OK {where}: {measurements['triangles']} triangles, "
                               f"{measurements['volume_mm3']:.6g} mm3, {size} mm, in @scene({scene_size:g})")
        result = result_from_findings(target, findings.deduplicated(), strict=strict, summary=summary)
        if given is None:
            _kept(target, data, result, gsl, scene_size, measurements, made if result.ok else None)
    return CheckResult(ok=result.ok, path=result.path, findings=result.findings, summary=result.summary,
                       measurements=measurements)


def _kept(target: Path, data: bytes, result: CheckResult, gsl: Path, scene: float | None, measurements: dict,
          mesh: Path | None) -> None:
    """The check kept for the viewer and the commands that take the model's mesh (``cad.gsl._kept``): the mesh that
    passed and the record, or the record alone of a check that failed, the last passing mesh left where it is. A
    cache folder that cannot be written keeps nothing, said on stderr: the check's answer is the same."""
    import cad
    from cad.gsl import _kept as kept
    from cad.omega._program import GSL
    from cad._internal import programs

    source = kept.digest(data)
    before = kept.read(target) or {}
    record = {"source": source, "imports": kept.imports(target, data), "release": cad.__version__,
              "gsl": programs.version(GSL, gsl), "depth": DEPTH, "scene": scene,
              "verdict": "ok" if result.ok else "failed",
              "findings": [{"code": finding.code, "message": finding.message} for finding in result.findings
                           if finding.severity == "error"][:3],
              "meshOf": source if mesh is not None else before.get("meshOf"),
              "measurements": measurements}
    try:
        kept.keep(target, record, mesh)
    except OSError as error:
        print(f"[gsl] the checked mesh is not kept: {error}", file=sys.stderr)


def _names_scene(target: Path) -> bool:
    """Whether the model names the box it is meshed in: a line that starts ``@scene(``."""
    import re

    return re.search(r"^\s*@scene\s*\(", target.read_text(encoding="utf-8", errors="replace"), flags=re.M) is not None


def _compile(gsl: Path, target: Path, meta: Path) -> str | None:
    """Run ``gsl compile -t ast`` on ``target``: whether it parses and links, and its ``@scene`` (``meta``); None, or
    gsl's words when it refuses."""
    from cad._internal.programs import private_run

    command = [str(gsl), "compile", "-t", "ast", "-o", str(meta.with_name("ast.json")), "-m", str(meta), str(target)]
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


def read_glb(path: Path):
    """The triangles of every mesh in a binary glTF, as one ``(n, 3, 3)`` float64 array: what ``measure`` reads.
    Positions are as stored: omega writes each body in the model's own millimetres, its frame (Z up, mm) on the
    scene's root node alone."""
    import numpy as np

    from cad._engine.export.glb import MAGIC  # the container's magic, declared once, in the engine's writer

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


def _judge(findings, measured: dict, half: float, where: str) -> None:
    """The findings a mesh's own measurements make (``measure``), against its ``@scene`` box's half-edge."""
    if measured["triangles"] == 0:
        findings.add("error", "empty_mesh", "gsl wrote no triangles: every wall is thinner than a mesh cell, or the "
                     "field is empty inside @scene", path=where,
                     hint="thicken the walls, or judge a finer mesh of your own with --mesh")
        return
    if measured["open_edges"]:
        findings.add("error", "open_edges", f"{measured['open_edges']} edges belong to one triangle: the mesh has "
                     "holes, so it is no solid", path=where)
    if measured["non_manifold_edges"]:
        findings.add("error", "non_manifold", f"{measured['non_manifold_edges']} edges are shared by three or more "
                     "triangles: the mesh is no single solid there (bodies touching along an edge, or a mesher "
                     "fault)", path=where)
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


def _volume(document, half: float, findings, where: str) -> tuple[float, float] | None:
    """The bracket omega's evaluator proves for the volume where the field is negative over the ``@scene`` box,
    as ``(lower, upper)`` mm3: each top-level return's, summed, since each is a body of the mesh of its own; None,
    with an error naming why, where it answers none."""
    import omega_core

    region = (-half, -half, -half, half, half, half)
    try:
        returns = document.describe().returns
        answers = [document.volume(expr, region=region, relative_tolerance=VOLUME_TOLERANCE)
                   for expr in (returns if len(returns) > 1 else (None,))]
    except omega_core.EvalError as error:
        findings.add("error", "volume_not_measured", f"omega's evaluator measured no volume, so a lost wall cannot "
                     f"be ruled out: {error}", path=where)
        return None
    return sum(float(answer.lower_mm3) for answer in answers), sum(float(answer.upper_mm3) for answer in answers)


def _judge_volume(findings, volume: float, bracket: tuple[float, float], where: str) -> None:
    low, high = bracket
    if low * (1.0 - VOLUME_MARGIN) <= volume <= high * (1.0 + VOLUME_MARGIN):
        return
    findings.add("error", "volume_mismatch", f"the mesh holds {volume:.6g} mm3 and the field {low:.6g} to "
                 f"{high:.6g} mm3: {'something the field holds was not meshed (a wall thinner than a mesh cell)' if volume < low else 'the mesh holds more than the field'}",
                 path=where, hint="thicken the thin walls, or judge a finer mesh of your own with --mesh")
