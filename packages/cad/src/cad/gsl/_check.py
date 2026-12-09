"""A GSL model's operations, the functions ``cad inspect``, ``cad export`` and ``cad snapshot`` of a ``.gsl`` run
(``cad._internal.verbs.operation``): ``validate``, ``export`` and ``snapshot``, the omega integration's. Each holds
the one mesh ``cad.omega._mesh`` makes and keeps, and imports omega_core only when it runs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from cad.results import CheckResult

__all__ = ["EXPORTS", "converted", "export", "refusal", "snapshot", "validate"]

#: What ``export`` writes, by the destination's suffix: the GLB gsl meshed, or the engine's conversion of it.
EXPORTS = (".glb", ".stl", ".3mf")


def validate(path: Path, *, mesh: Path | None = None, define: tuple[str, ...] = (), depth: int | None = None,
             strict: bool = False, verbose: bool = False) -> CheckResult:
    """Mesh one GSL model with omega's ``gsl`` and check the mesh against the model's field.

    The mesh is the one ``cad export`` writes and ``cad snapshot`` draws, at the same values and depth: gsl's
    ``eval`` mesher over the ``@scene`` box, a body for each of the model's returns. ``gsl`` exits 0 on a mesh it got
    wrong, so each is judged here: it compiles; it has triangles; every edge is shared by exactly two of them
    (no holes, nothing non-manifold); it encloses a positive volume (not inside-out); it stops short of the
    ``@scene`` box (not cut off: a model needs ``@scene``); and its volume lies within the bracket omega's
    evaluator proves for the field (nothing thinner than a cell lost). Zero-area triangles are a warning, and so
    is a bracket the evaluator could not narrow to 1% either side of its middle (``volume_unproven``: a
    lattice, a blend), which proves no lost wall absent. A gsl that stops before it answers (out of memory) is
    said as such (``mesher_stopped``), not as a fault of the model. Errors always block; under ``strict``
    warnings do too.
    A mesh that passed is kept, so an export and a snapshot of the same model and values mesh nothing again.

    path: the .gsl model to check.
    mesh: an STL of this model to judge instead of meshing it here (one written by `gsl compile -t stl`).
    define: a value for one of the model's top-level names, as name=number (r=6.5); repeat it for several.
    depth: the mesher's octree depth (gsl's own is 9); one more halves the cell and takes about four times as long.
    strict: treat warnings as blocking.
    verbose: narrate the target on stderr.
    """
    if mesh is not None:
        if define or depth is not None:
            from cad._internal.validation_door import failed, resolved_target

            return failed(resolved_target(path, label="omega"), "a mesh given is judged as it is: --define and "
                                                                 "--depth are for the mesh cad makes")
        from cad.omega._check import check as _check

        return _check(path, mesh=mesh, strict=strict, verbose=verbose)
    from cad.omega._mesh import mesh as made

    return made(path, None, define=define, depth=depth, strict=strict, verbose=verbose)


def export(path: Path, out: Path, *, define: tuple[str, ...] = (), depth: int | None = None, strict: bool = False,
           verbose: bool = False) -> CheckResult:
    """Write one GSL model's mesh to OUT (.glb, .stl or .3mf), with values for its names, once it has passed.

    The mesh is the one `cad inspect` judges: meshed by omega's ``gsl`` and judged against the field exactly as it
    judges one, and one that fails is not written, OUT left as it was. A GLB holds a node for each of the model's
    returns, named for it, with a normal at every vertex from the field's gradient; an STL or a 3MF is the engine's
    conversion of that GLB (as `cad export part.glb part.stl` writes one). The mesh is kept by the model's bytes,
    the files it imports, the values and the depth, so the same question is answered from what is kept
    (``measurements["cached"]``). What was written is ``measurements["written"]``.

    path: the .gsl model to mesh.
    out: the file to write: its suffix names the format (.glb, .stl or .3mf).
    define: a value for one of the model's top-level names, as name=number (r=6.5); repeat it for several.
    depth: the mesher's octree depth (gsl's own is 9); one more halves the cell and takes about four times as long.
    strict: treat warnings as blocking.
    verbose: narrate the target on stderr.
    """
    from cad._internal.validation_door import failed, resolved_target
    from cad.omega._mesh import mesh as made

    out = Path(out).expanduser().absolute()
    if out.suffix.lower() not in EXPORTS:
        return failed(resolved_target(path, label="omega"),
                      f"out is a {', '.join(EXPORTS)} file, not {out.name}: its suffix names what is written")
    if out.suffix.lower() == ".glb":
        return _written(made(path, out, define=define, depth=depth, strict=strict, verbose=verbose), out)
    return converted(made(path, None, define=define, depth=depth, strict=strict, verbose=verbose), out)


def converted(result: CheckResult, out: Path) -> CheckResult:
    """``result`` (a mesh that passed, at ``measurements["glb"]``) written to ``out`` (an STL or a 3MF) by the
    engine's mesh export, which loads no CAD kernel, and said so; a result that did not pass, as it is."""
    if not result.ok:
        return result
    from cad._engine import api

    api.export(result.measurements["glb"], out, progress=False)
    return _written(result, Path(out))


def _written(result: CheckResult, out: Path) -> CheckResult:
    """``result`` saying the file it wrote, ``out``: its summary's arrow, and ``measurements["written"]``."""
    if not result.ok:
        return result
    from cad._internal.xml_common import display_path

    head, colon, tail = result.summary.partition(": ")
    summary = f"{head.split(' -> ')[0]} -> {display_path(out)}{colon}{tail}" if colon else result.summary
    return CheckResult(ok=result.ok, path=result.path, findings=result.findings, summary=summary,
                       measurements=dict(result.measurements, written=[str(out)]))


def snapshot(path: Path, out: Path | None = None, *, define: tuple[str, ...] = (), depth: int | None = None,
             display: Any = None, camera: Any = None, grid: bool = False, preview: bool = False,
             width: int | None = None, height: int | None = None, size_profile: str | None = None) -> Any:
    """Draw one GSL model's checked mesh into ``out`` (a .png, or a folder to name one in) as the viewer draws a
    GLB: the mesh `cad inspect` judges and `cad export` writes, at the values and depth given, drawn by the engine's
    snapshot with a GLB's options. The field itself is what the viewer marches; a still is of the mesh, which is
    what a file of the model holds. A model whose mesh does not pass is drawn nowhere: a ``ValueError`` names what
    failed (`cad inspect` says it in full). Answers the engine's ``Drawn``."""
    import shutil
    import tempfile

    from cad.omega._mesh import mesh as made

    target = Path(path).expanduser().absolute()
    result = made(target, None, define=define, depth=depth)
    if not result.ok:
        raise ValueError(refusal(result))
    from cad._engine import api

    with tempfile.TemporaryDirectory(prefix="cad-gsl-") as folder:
        # The kept mesh under the model's own name, so a picture named for its source is named for the model.
        named = Path(folder) / f"{target.stem}.glb"
        shutil.copyfile(result.measurements["glb"], named)
        return api.snapshot(named, out, display=display, camera=camera, grid=grid, preview=preview,
                            width=width, height=height, size_profile=size_profile, progress=False)


def refusal(result: CheckResult) -> str:
    """Why a model's mesh was not drawn: its blocking findings, in a line."""
    said = "; ".join(f"{finding.code}: {finding.message}" for finding in result.findings
                     if finding.severity == "error") or result.summary
    return f"{result.path}: its mesh did not pass, so nothing is drawn ({said}); `cad inspect {result.path}` says why"
