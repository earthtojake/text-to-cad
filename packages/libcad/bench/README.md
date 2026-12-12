# libcad bench

Reference outputs and the comparison. All outputs share one folder layout (`reference.py`'s):
`<out>/<model>/{structure.json, timing.json, parts/<index>/{key, shape.bin, mesh.xbm, elements.json, measure.json}}`.
Parts sharing a key are computed once and their files copied. Sample inputs: `.xbf` files.

**reference.py** runs cad's own engine (native, one thread) and writes the reference outputs. With cad's environment:
`.venv/bin/python packages/libcad/bench/reference.py OUT_DIR a.xbf b.xbf ...`

**meshes.py** is cad's Python conversion of a mesh file into another (an STL, a 3MF, a GLB), as `cad export` wrote it
before the core took it over (`cad_convert_mesh`): the reference `tests/python/packages/cad/engine/test_mesh_conversion.py`
holds `cad._libcad.convert` to, byte for byte. `.venv/bin/python packages/libcad/bench/meshes.py IN.stl OUT.3mf`

The core's own answers in that layout: a native build's by `tools/smoke.py --native`.

**compare.py** compares two such folders per model: `.venv/bin/python compare.py LEFT_DIR RIGHT_DIR [--json OUT] [--models a,b]`
(cad's Python, for numpy). It prints a table per aspect (structure, shape bytes and keys, mesh header / face and edge
tables / areas / points, elements, measure, byte-identical counts) and writes `compare.json` (default beside
RIGHT_DIR's contents). Use it for reference vs core. Comparing a folder with itself reports
everything identical.

**parts.py** times a document opened from parts (`cad_open_parts`) on a model it builds in a temporary folder, many
plates with every face, edge and vertex named as the engine names them: a first version, every part given, then a
second with one part changed, each beside the same build's `.xbf` opened, and the meshes of each. It prints JSON:
`.venv/bin/python packages/libcad/bench/parts.py [--parts 300] [--holes 4,64]`. Run by hand, on a quiet machine.

**rules.py** times the canonical rule for a part's key beside the read-once rule, on a model it builds in a temporary
folder (plates turned and placed by turned placements): every part given under each rule, the document opened from
parts, the canonical one saved as an `.xbf`, and each rule's file opened in a process of its own with its first STEP,
an STL and the process's peak memory. It prints JSON:
`.venv/bin/python packages/libcad/bench/rules.py [--parts 300] [--holes 4,64] [--runs 3]`. Run by hand, on a quiet machine.
