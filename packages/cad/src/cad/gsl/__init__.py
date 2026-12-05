"""``cad.gsl``: the GSL document type (``cad.registry``), an implicit (signed-distance) model in GSL, omega-core's
language.

A ``.gsl`` is a field, negative inside the part, written as text: an agent writes and edits it in place, and no
model makes it, so the type has no decorator and no edit. It is shown, checked, exported and drawn as its mesh,
which omega's ``gsl`` makes and cad checks against the field: ``cad inspect part.gsl`` (``cad.inspect``, its
``validate``: ``_check``) meshes it in the omega integration's environment (``cad[omega]``), judges the mesh, and
keeps the one that passes in the cache under the model's document id (``_kept``), where the viewer finds it and
draws it as a mesh. Nothing shows a mesh the check has not passed.

Everything loads on first use: ``import cad.gsl`` imports no omega_core and no third-party library.
"""

from __future__ import annotations

__all__: list[str] = []

SUFFIX = ".gsl"


from cad._internal.document_type import bind as _bind  # noqa: E402

_bind(__name__)
