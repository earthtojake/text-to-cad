# DXF renderer fixture

`sample.dxf` is a 100 x 60 mm drawing carrying one of each thing the renderer
has to get right: default-pen line-work, a red circle, a solid hatch with an
island, TEXT, and a bulged LWPOLYLINE. `sample.drawing.json` is exactly the drawing the view core
makes of it (cad-occt's `vc_drawing`, schema 4) — what the UI's browser tests hand the page's
stand-in for the core (`@cad/core`'s `lib/xbf/__fixtures__/served.js`, `fixtureDxf`), so they need
neither Python nor the module.

`layered.dxf` is the drawing with the structure a Layers section is for — five layers, a block
placed twice with its centre line on another layer, and a dimension — and `layered.drawing.json`
its payload, what `DxfRenderer.test.tsx` and `drawingReferences.test.js` read.

Regenerate all four after changing a drawing or the core's drawing, from the
repository root (`tests/python/packages/cad_server/viewer/test_drawing_fixtures.py` fails until
they are):

    .venv/bin/python packages/ui/src/renderers/dxf/__fixtures__/make_fixture.py
