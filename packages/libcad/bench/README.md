# libcad bench

Reference outputs, the host runs and the comparison. All outputs share one folder layout (`reference.py`'s):
`<out>/<model>/{structure.json, timing.json, parts/<index>/{key, shape.bin, mesh.xbm, elements.json, groups.json, measure.json}}`.
Parts sharing a key are computed once and their files copied. Sample inputs: `.xbf` files; the module: `dist/libcad.wasm`.

**reference.py** runs cad's own engine (native, one thread) and writes the reference outputs. With cad's environment:
`.venv/bin/python packages/libcad/bench/reference.py OUT_DIR a.xbf b.xbf ...`

**meshes.py** is cad's Python conversion of a mesh file into another (an STL, a 3MF, a GLB), as `cad export` wrote it
before the core took it over (`cad_convert_mesh`): the reference `tests/python/packages/cad/engine/test_mesh_conversion.py`
holds `cad._libcad.convert` to, byte for byte. `.venv/bin/python packages/libcad/bench/meshes.py IN.stl OUT.3mf`

The core's own answers in that layout: the native build's by `tools/smoke.py --native`, the module's under Node by
`tools/dump.mjs` (a fresh instance per file, so memory and timing are per model).

**compare.py** compares two such folders per model: `.venv/bin/python compare.py LEFT_DIR RIGHT_DIR [--json OUT] [--models a,b]`
(cad's Python, for numpy). It prints a table per aspect (structure, shape bytes and keys, mesh header / face and edge
tables / areas / points, elements, groups, measure, byte-identical counts) and writes `compare.json` (default beside
RIGHT_DIR's contents). Use it for reference vs core and for Node vs browser. Comparing a folder with itself reports
everything identical.

**web_bench.mjs** drives headless Chromium (Playwright, no install step) with a local server: per model a fresh page and a
Worker running `hosts/web/libcad.js`. It measures fetch, compile, instantiate, open, structure, first mesh (and the cold
total to it), all shape bytes / meshes / elements / groups / measures, per-pick `cad_fact` latency (core time and round
trip, median / p95) and the peak renderer-process RSS (sampled with `ps` every 50 ms), and POSTs the core's bytes back
to Node so the folder layout is written for compare.py. `node web_bench.mjs OUT_DIR [--wasm PATH] [--throttle 4]
[--picks N] [--files DIR] juno centrifugal_impeller ...` (names resolve to `--files`, default the package's
`tmp/files/`, or pass .xbf paths). `--throttle` sets CDP `Emulation.setCPUThrottlingRate` on the page. Measured: it does NOT slow the Worker (core
times in juno / centrifugal_impeller were unchanged at 4x), so it only throttles the page's main thread.

**parts.py** times a document opened from parts (`cad_open_parts`) on a model it builds in a temporary folder, many
plates with every face, edge and vertex named as the engine names them: a first version, every part given, then a
second with one part changed, each beside the same build's `.xbf` opened, and the meshes of each. It prints JSON:
`.venv/bin/python packages/libcad/bench/parts.py [--parts 300] [--holes 4,64]`. Run by hand, on a quiet machine.

**rules.py** times the canonical rule for a part's key beside the read-once rule, on a model it builds in a temporary
folder (plates turned and placed by turned placements): every part given under each rule, the document opened from
parts, the canonical one saved as an `.xbf`, and each rule's file opened in a process of its own with its first STEP,
an STL and the process's peak memory. It prints JSON:
`.venv/bin/python packages/libcad/bench/rules.py [--parts 300] [--holes 4,64] [--runs 3]`. Run by hand, on a quiet machine.

**sizes.mjs** prints `libcad.wasm` raw, gzip -9 and brotli quality 11 sizes: `node sizes.mjs [PATH]`.

Hosts: `hosts/web/libcad.js` + `worker.js` (protocol documented in the worker's header), and `hosts/node/libcad.mjs`,
the same loader reading the module from a file. The module uses standard (exnref) WebAssembly exceptions: Node 22 or
later, and current browsers.
