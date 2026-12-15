"""``cad.blend``: the Blender file document type (``cad.registry``).

The viewer reads a ``.blend`` itself and draws the meshes saved in it, with no Blender, so the type has no
operation. The scene a script builds with bpy is ``cad.blender``'s.
"""

from cad._internal.document_type import bind as _bind

_bind(__name__)
