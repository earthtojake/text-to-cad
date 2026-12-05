"""``cad.omega``: the omega integration -- our code that runs omega-core's ``gsl``, the compiler and mesher of GSL,
Gradient Control Laboratories' language for implicit (signed-distance) models (its extra, ``cad[omega]``: the
``omega-core`` wheel, which carries ``gsl`` for macOS and Linux and a standard-library client for its field
queries, ``omega_core``).

A ``.gsl`` is a document type, ``gsl`` (``cad.gsl``), shown, checked, exported and drawn as its mesh. What the tool
already does stays the tool's: ``cad run gsl compile -t stl part.gsl`` meshes, ``cad run gsl render part.gsl`` draws
the field, ``cad run gsl eval`` and ``omega_core.Session`` answer field queries (``_command``).

What is missing without us is the guarantee: ``gsl`` exits 0 on a mesh that is empty, open, non-manifold,
inside-out, cut off at its box or missing a wall thinner than a cell. The type's check, ``cad inspect part.gsl``
(``validate``), meshes the model as ``gsl`` does by default, or takes the mesh given, judges it against the field
itself, and keeps the mesh that passes for the viewer, ``cad export`` and ``cad snapshot`` (``_check``). The
integration has no operation of its own: what is done to a ``.gsl`` is its type's.

Everything loads on first use: ``import cad.omega`` imports no omega_core. A check run where the extra is missing
says so by name (``cad[omega]``), as every integration's does.
"""

from __future__ import annotations

__all__: list[str] = []
