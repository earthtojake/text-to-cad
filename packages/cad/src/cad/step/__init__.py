"""``cad.step``: the STEP document type, an ISO 10303 (AP242) exchange file (``cad.registry``).

``@step("arm.step")`` declares a model's STEP file; ``step.read(path)`` reads one into a model.
What is done to a STEP is the ``cad`` command's: ``cad export arm.step arm.glb``, ``cad snapshot``, ``cad inspect``
(with ``--interference`` or ``--ranges`` too), ``cad dfm arm.step --process cnc`` (or ``sheet``, ``molding``,
``printing``), its manufacturing check on its exact geometry, with the build123d integration
(``cad._internal.manufacturing``), and ``cad fea arm.step --study S --out DIR``, a stress study of its part or
bonded assembly (with no study, the parts, pairs and faces a study names), with the kernel, netgen and calculix
integrations (``cad._internal.fea.operation``).

Everything loads on first use: ``import cad.step`` imports no CAD kernel (``cad._internal.document_type``).
"""

from cad._internal.document_type import bind as _bind

_bind(__name__)
