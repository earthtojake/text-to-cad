"""``cad.orcaslicer``: the orcaslicer integration -- the printer-screen thumbnails OrcaSlicer's command line leaves
out of the G-code it writes.

OrcaSlicer's app draws a G-code's thumbnails from its 3D view, and its command line, which has none, writes the
sizes its printer profile asks for (``; thumbnails = 96x96/PNG, 300x300/PNG``) and no picture, so the printer's
file list shows a blank preview. ``cad orcaslicer thumbnails PLATE.gcode --image PICTURE.png`` writes a picture,
a snapshot of the model it sliced, into the G-code at those sizes and in those formats (PNG, JPG, QOI): the
integration's one operation in ``cad.registry``, which the ``cad`` command runs (``_thumbnails``); the library has
no function for it.

Everything else is OrcaSlicer's own: the slice is its command line, run as it is, and its app opens a model for
the person. Nothing here runs OrcaSlicer, needs the engine or the CAD kernel, or reaches the network: it writes
G-code with the standard library and Pillow (a dependency of cad itself), so the integration has no extra.
"""

from __future__ import annotations

__all__: list[str] = []
