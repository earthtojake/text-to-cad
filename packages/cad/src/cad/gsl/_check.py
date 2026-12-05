"""``cad inspect PART.gsl`` and ``cad.inspect`` of a GSL model: its check (``validate``), the omega integration's
(``cad.omega._check``), which ``cad.gsl.validate``, its spelling under the type, is an alias of
(``cad._internal.verbs``)."""

from __future__ import annotations

from pathlib import Path

from cad.results import CheckResult

SUFFIX = ".gsl"


def validate(path: Path, *, mesh: Path | None = None, strict: bool = False, verbose: bool = False) -> CheckResult:
    """Mesh one GSL model with omega's ``gsl`` and check the mesh against the model's field; keep the mesh that
    passes, which the viewer shows and ``cad export`` and ``cad snapshot`` take.

    ``gsl`` exits 0 on a mesh it got wrong, so each is judged here: it compiles; it has triangles; every
    edge is shared by exactly two of them (no holes, nothing non-manifold); it encloses a positive volume
    (not inside-out); it stops short of the ``@scene`` box (not cut off: a model needs ``@scene``, without
    which ``gsl`` guesses the box); and its volume lies within the bracket omega's evaluator proves for the
    field (nothing thinner than a cell lost). Zero-area triangles are a warning. Errors always block; under
    ``strict`` warnings do too. Needs the omega integration (``cad[omega]``: macOS and Linux).

    path: the .gsl model to check.
    mesh: an STL or a GLB of this model to judge instead of meshing it here (a finer one of your own, `cad run gsl
        compile -t stl --subdivision 10`); nothing is kept.
    strict: treat warnings as blocking.
    verbose: narrate the target on stderr.
    """
    from cad.omega._check import validate as _validate

    return _validate(path, mesh=mesh, strict=strict, verbose=verbose)
