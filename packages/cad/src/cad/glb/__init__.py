"""``cad.glb``: the GLB document type, a binary glTF scene (``cad.registry``).

``@glb("arm.glb")`` declares a model's GLB file.
What is done to one is the ``cad`` command's: ``cad export arm.glb arm.stl`` (a mesh to the other mesh kinds),
``cad snapshot``, ``cad inspect``, and ``cad dfm arm.glb``, which measures it for 3D printing (molding, CNC and
sheet are judged on exact geometry), with the trimesh integration (``cad._internal.manufacturing``).

Everything loads on first use: ``import cad.glb`` imports no CAD kernel (``cad._internal.document_type``).
"""

from cad._internal.document_type import bind as _bind

_bind(__name__)
