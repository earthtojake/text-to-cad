"""``cad.stl``: the STL document type, a binary STL mesh (``cad.registry``).

``@stl("arm.stl")`` declares a model's STL file; ``stl.read(path)`` reads one into a model.
What is done to one is the ``cad`` command's: ``cad export arm.stl arm.glb`` (a mesh to the other mesh kinds),
``cad snapshot``, and ``cad dfm arm.stl``, which measures it for 3D printing (molding, CNC and sheet are judged on
exact geometry), with the trimesh integration (``cad._internal.manufacturing``).

Everything loads on first use: ``import cad.stl`` imports no CAD kernel (``cad._internal.document_type``).
"""

from cad._internal.document_type import bind as _bind

_bind(__name__)
