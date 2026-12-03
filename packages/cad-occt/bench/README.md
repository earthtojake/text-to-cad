# cad-occt bench

Reference outputs, the host runs and the comparison. All outputs share one folder layout (`reference.py`'s):
`<out>/<model>/{structure.json, timing.json, parts/<index>/{key, shape.bin, mesh.xbm, elements.json, groups.json, measure.json}}`.
Parts sharing a key are computed once and their files copied. Sample inputs: `.xbf` files; the module: `dist/cad-occt.wasm`.

**reference.py** runs cad's own engine (native, one thread) and writes the reference outputs. With cad's environment:
`.venv/bin/python packages/cad-occt/bench/reference.py OUT_DIR a.xbf b.xbf ...`

**meshes.py** is cad's Python conversion of a mesh file into another (an STL, a 3MF, a GLB), as `cad export` wrote it
before the core took it over (`vc_convert_mesh`): the reference `tests/python/packages/cad/engine/test_mesh_conversion.py`
holds `cad_occt.convert` to, byte for byte. `.venv/bin/python packages/cad-occt/bench/meshes.py IN.stl OUT.3mf`

The core's own answers in that layout: the native build's by `tools/smoke.py --native`, the module's under Node by
`tools/dump.mjs` (a fresh instance per file, so memory and timing are per model).

**compare.py** compares two such folders per model: `.venv/bin/python compare.py LEFT_DIR RIGHT_DIR [--json OUT] [--models a,b]`
(cad's Python, for numpy). It prints a table per aspect (structure, shape bytes and keys, mesh header / face and edge
tables / areas / points, elements, groups, measure, byte-identical counts) and writes `compare.json` (default beside
RIGHT_DIR's contents). Use it for reference vs core and for Node vs browser. Comparing a folder with itself reports
everything identical.

**web_bench.mjs** drives headless Chromium (Playwright, no install step) with a local server: per model a fresh page and a
Worker running `hosts/web/viewcore.js`. It measures fetch, compile, instantiate, open, structure, first mesh (and the cold
total to it), all shape bytes / meshes / elements / groups / measures, per-pick `vc_fact` latency (core time and round
trip, median / p95) and the peak renderer-process RSS (sampled with `ps` every 50 ms), and POSTs the core's bytes back
to Node so the folder layout is written for compare.py. `node web_bench.mjs OUT_DIR [--wasm PATH] [--throttle 4]
[--picks N] [--files DIR] juno centrifugal_impeller ...` (names resolve to `--files`, default the package's
`tmp/files/`, or pass .xbf paths). `--throttle` sets CDP `Emulation.setCPUThrottlingRate` on the page. Measured: it does NOT slow the Worker (core
times in juno / centrifugal_impeller were unchanged at 4x), so it only throttles the page's main thread.

**sizes.mjs** prints `cad-occt.wasm` raw, gzip -9 and brotli quality 11 sizes: `node sizes.mjs [PATH]`.

Hosts: `hosts/web/viewcore.js` + `worker.js` (protocol documented in the worker's header), and `hosts/node/viewcore.mjs`,
the same loader reading the module from a file. The module uses standard (exnref) WebAssembly exceptions: Node 22 or
later, and current browsers.
