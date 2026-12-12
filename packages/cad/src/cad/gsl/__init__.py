"""``cad.gsl``: the GSL document type (``cad.registry``), an implicit (signed-distance) model in omega-core's
language.

A ``.gsl`` is a field: negative inside the part, with booleans, blends, lattices and offsets as arithmetic on
fields. No decorator: a model is authored as text, not made by a script. It is shown as it is, the page marching
the field itself, and it is asked about through the field while it is written (``cad run gsl eval``, ``cad run gsl
render``: omega's own ``gsl``, the omega integration's, ``cad.omega``).

What the ``cad`` command does to one is for its mesh, which is a translation of the field for something that needs
triangles and is made when one is wanted, not on every edit. ``gsl`` writes a mesh it got wrong as readily as a
right one, so each holds the mesh to the field, and all three hold the same mesh: gsl's ``eval`` mesher over the
``@scene`` box, at the values and depth given, judged once and kept by what made it (``cad.omega._mesh``):

- ``cad inspect part.gsl`` meshes the model and judges the mesh, or with ``--mesh`` judges the STL given.
- ``cad export part.gsl part.stl`` writes the mesh that passed as a GLB, an STL or a 3MF (the engine's mesh export
  converts the GLB), and nothing where it did not.
- ``cad snapshot part.gsl part.png`` draws the mesh that passed as a GLB's still is drawn (the engine's snapshot):
  the checked mesh, not the field the viewer marches.

Their functions are the type's own (``_check``), found by the library's one lookup (``cad._internal.verbs``); the
type has no function for a file, and the names it had until 0.12 (``cad.gsl.validate``, ``export``, ``snapshot``)
answer in one line that names the command. ``import cad.gsl`` imports no omega_core. A command run where the
integration's extra is missing makes its environment (``cad[omega]``) on first need.
"""

from __future__ import annotations

__all__: list[str] = []

SUFFIX = ".gsl"


from cad._internal.document_type import bind as _bind  # noqa: E402

_bind(__name__)
