"""``cad.xbf``: the XBF document type, the engine's own document, saved as a file, its ``.xbf``
(``cad.registry``).

``@xbf`` declares a model (``@xbf(name=...)``), and ``@xbf("XBF/arm.xbf")`` has each run save it as that ``.xbf``,
relative to the script (bare: ``<name>.xbf`` beside it); its other files are the other types' decorators
(``@step("arm.step")``), and a shape a program holds is saved as one by ``cad.save(shape, "plate.xbf")``.
``xbf.read("vendor/motor.xbf")`` reads a saved model into a body as a build123d shape, keyed by the file's bytes;
any other file is refused with the reader that takes it (``step.read``, ``stl.read``). Its script declares its
parameters with it at a module's top level, ``WALL = xbf.param("wall", 2.0, min=1, max=5)``
(``cad._engine.parameters.param``, the standard library alone); a value changes in the script, by an edit and a
run.

What is done to a model's ``.xbf`` is the ``cad`` command's: ``cad export arm.xbf arm.glb``, ``cad snapshot``,
``cad inspect`` (with ``--interference`` or ``--ranges`` too), ``cad dfm arm.xbf --process cnc`` (or ``sheet``,
``molding``, ``printing``), which checks it for manufacturing on its exact geometry
(``cad._internal.manufacturing``), and ``cad fea arm.xbf --study S --out DIR``, a stress study of it
(``cad._internal.fea.operation``). The file is snapshotted and inspected by its reader (one process per document
file, ``cad._engine.readers``), never by the worker that built it: its inspection says the file's state and
closure, lists its parameters read-only, and ``made_by`` comes from the record the build wrote in the file
(``cad._engine.provenance``). A program writes the model it holds, by the handle its call returns, with
``cad.export(handle, "arm.glb")``.

Everything loads on first use: ``import cad.xbf`` imports no CAD kernel (``cad._internal.document_type``).
"""

from cad._internal.document_type import bind as _bind

_bind(__name__)
