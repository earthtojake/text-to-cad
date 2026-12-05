"""``cad.dxf``: the DXF document type, a 2D drawing of a planar document (``cad.registry``).

``@dxf("plate.dxf")`` declares a model's DXF file;
the verbs take one as the ``cad`` command's do: ``cad.snapshot("plate.dxf", "plate.png")`` draws it, and
``cad.dfm("plate.dxf")`` checks it as a sheet's cut file; ``cad.dxf.check("plate.dxf")`` runs the drawing checks an
export runs on any DXF on disk, whoever wrote it.
Everything loads on first use: ``import cad.dxf`` imports no CAD kernel (``cad._internal.document_type``).
"""

from cad._internal.document_type import bind as _bind

_bind(__name__)


def check(path):
    """The drawing checks a DXF export runs, on the DXF at ``path`` whoever wrote it: its findings (each a
    ``severity``, ``code`` and ``message``), empty for a clean drawing. Reads the file with ezdxf."""
    from cad._engine.export.dxf import validate_dxf_file

    return validate_dxf_file(path)
