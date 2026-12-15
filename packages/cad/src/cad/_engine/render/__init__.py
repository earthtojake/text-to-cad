"""cad's stills, every one drawn by libcad's software renderer (``cad._libcad.render``) -- a B-rep document's
file by its reader (``cad._engine.readers``), every other in the process that asks for it: an engine document from the engine's own meshes (the XBM buffers ``mesh.py``
writes), a file no document (a mesh file, a robot) from the buffers its reader made (``formats/``), and a
DXF as a drawing. ``cad snapshot`` draws every kind through it; no OpenGL, no display, no render process.

- ``stills.py``: a file's stills: a B-rep document's through ``kept.py``, a mesh file's, a robot's and a drawing's
  read here.
- ``service.py``: a document held and drawn (``Held``), and a build's document in this process's memory
  meshed and drawn (``draw_here_each``).
- ``kept.py``: a file held in memory for reading between its versions (``Kept``): a new version meshes only the
  parts whose geometry keys are new, each part's mesh kept on disk by its key too (``Parts``); its stills are a
  file's still's bytes. A document's reader (``cad._engine.reading``) holds its file this way, and a command with
  no reader draws through it too.
- ``core.py``: the scene as the renderer draws it (``CoreScene``), Preview's studio among it.
- ``occt.py``: the scene's decisions -- the modes, the camera, clip, grid, overlays, Preview -- which
  ``core.py`` draws; ``look.py`` the regular display modes' look, and whose environment image the
  viewer's engine serves (``GET /api/look/environment``); ``finish.py`` a face's material;
  ``text.py`` and ``overlay.py`` the annotation's words and Measure's marks, as the page draws them.
- ``drawing.py``: a DXF drawn as the viewer's DXF pane draws it, in ``look.py``'s 2D look.
- ``explode.py``: the viewer's Explode, ported (held to the viewer by one golden).
- ``clip.py``, ``grid.py``: the viewer's Clip and measuring grid; ``shapes.py`` a part's face groups and
  edge classes; ``png.py`` a frame as PNG bytes.
"""
