"""``cad.dxf``: the DXF document type, a 2D drawing of a planar document (``cad.registry``).

``@dxf("plate.dxf")`` declares a model's DXF file. What is done to one is the ``cad`` command's: ``cad snapshot
plate.dxf plate.png`` draws it, ``cad dfm plate.dxf`` checks it as a sheet's cut file, and ``cad inspect plate.dxf``
runs the drawing checks an export runs on any DXF on disk, whoever wrote it (``_check``).
Everything loads on first use: ``import cad.dxf`` imports no CAD kernel (``cad._internal.document_type``).
"""

from cad._internal.document_type import bind as _bind

#: The function the type had for a file and has no more (0.12), answered by the line that names its command: an
#: ``ImportError``, which ``from cad.dxf import check`` passes on as it is (``__getattr__``).
REMOVED = {"check": "cad.dxf.check is no longer part of cad (removed in 0.12): what is done to a file is the cad "
                    "command's, `cad inspect plate.dxf` (--json answers its result as data)"}


def __getattr__(name: str):
    if name in REMOVED:
        raise ImportError(REMOVED[name], name=f"{__name__}.{name}")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


_bind(__name__)
