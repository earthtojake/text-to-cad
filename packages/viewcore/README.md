# viewcore (prototype)

The view core: C++ on Open CASCADE Technology (OCCT), built into two WebAssembly modules of the same sources, that
reads a model's `.xbf` in the viewer's page (in Workers) and answers what the viewer reads of it: its structure, each
part's mesh, an element's facts, a part's groups and measures, and the document exported as STL, 3MF or GLB
(`viewcore.wasm`, the lean module the page loads); the step module (`viewcore-step.wasm`) is all of that and the STEP
export besides, which the page loads only where it needs STEP. It runs in the page alone:
the engine stays on cad's native Python and its native kernel, and nothing in the module is there to run it anywhere
else.

Status: a prototype on a branch, to measure size, start, speed, memory and parity with the engine. The local viewer
reads a model through it behind `?viewcore=N` (`packages/core/src/client/viewcore.js`); nothing else in cad, the
viewer or cad.fun uses it.

## What it does, and what stays in Python

In the core: reading an `.xbf` into the structure the engine serves (parts, their geometry keys, element names and
colours, materials, frames and declarations, placements, the tree, the mechanism as `kinematics`, animations,
parameters, the build closure), meshing a part by cad's rule into the XBM2 buffer, one element's facts and a
part's groups (what a pick asks), a part's whole table (what a view bundle holds), a part's measures, and the whole
document exported as `cad export` writes it: STEP (OCCT's STEP writer, then cad's settling of its bytes), STL, 3MF and
GLB (`src/exports.cpp`, `src/step.cpp`, `src/glb.cpp`). The viewer's Export asks the core for them behind
`?viewcore=N`; a DXF is still the engine's.

In cad's Python, as now: building and rebuilding models (build123d), writing the `.xbf`, the server and its
caches, sharing, the command line, every integration (KiCad, MuJoCo, FEA, DFM), and the stills.

The rules are cad's: `packages/cad/src/cad/engine/mesh.py`, `mesh_format.py`, `document.py`, `mechanism.py` (read and
block), `kernel/bounds.py`, `step_style.py` and the writers in `export/` are the reference.
`include/viewcore.h` is the ABI (version 3, both modules): a host refuses a module of another (`hosts/web/viewcore.js`),
and asks a module what its build does beyond every build's (`vc_capabilities`: `VC_CAN_WRITE_STEP`; the host's
`core.can`, the worker's `init` answer), so a page picks a module or refuses in one line.

## In the page

`hosts/web/worker.js` runs the module in a Worker (`hosts/web/viewcore.js`: the loader and the few WASI calls it
imports). The page compiles the module once and hands it to each worker. Bad input is refused before it reaches the
module: a part or an ordinal that is no 32-bit whole number, a kind that is no face, edge or vertex, a document past
4 GiB; the core refuses an ordinal or a part out of range, and an `.xbf` OCCT cannot read, in one line. A call the
module traps on (OCCT reading out of bounds) is refused, and the worker starts a fresh instance from the compiled
module; the page's client opens the document there again and asks once more, and calls a document that faults twice
unreadable. A worker lets the module's memory go (a fresh instance) when its last document closes.

Both modules use WebAssembly's exceptions in their first, widely supported encoding (not exnref), bulk memory,
sign extension, non-trapping float-to-int conversion and JavaScript's BigInt for 64-bit integers, and nothing newer:
no SIMD, no threads, no reference types. The floor is set by the exceptions: Chrome and Edge 95, Firefox 100, Safari
15.2 (iOS 15.2); the other features are older in each (Chrome 85, Firefox 79, Safari 15). The host's Worker is an ES
module, which Firefox runs from 114, so a page that starts it as `worker.js` does needs Firefox 114. Node 22 runs the
checks.

## What the modules link

The core's code and these toolkits of OCCT 8.0.1, linked statically, so only what the core's calls reach is in a
module. No visualization: the document is read by a plain application with BinXCAF's drivers (`src/document.cpp`),
since `XCAFApp_Application` registers a presentation driver that links AIS, PrsDim, HLR and fonts (2.8 MB).

| Toolkit | For |
|---|---|
| TKernel, TKMath | Handles, collections, strings, exceptions; geometry's math |
| TKG2d, TKG3d, TKGeomBase | Curves and surfaces, their adaptors, projection and approximation |
| TKBRep | The B-rep, and its binary form (BinTools): a part's shape bytes and key |
| TKGeomAlgo, TKTopAlgo | Boxes, areas, volumes and centroids (BRepGProp), the face check, edge regularity, classification |
| TKMesh | BRepMesh: a part's mesh |
| TKBO | One class, the 2D face classifier the naming driver reaches |
| TKCDF, TKLCAF, TKCAF, TKBinL, TKBin | OCAF's document, labels, attributes and named shapes, and their binary drivers |
| TKXCAF, TKBinXCAF, TKService | XCAF's shapes, colours, materials and visual materials, and reading them from an `.xbf` (TKService: the two classes a visual material holds) |
| TKShHealing | In both, the wire analysis BRepMesh asks for; in the step module, the STEP writer's shape processing too |
| TKXSBase, TKDESTEP | The step module alone: OCCT's STEP writer, and the read actor its controller registers with it |

The STEP export is half the code: the lean module is 6.4 MB raw and 1.97 MB brotli (TKDESTEP and TKXSBase not linked,
of TKShHealing only the wire analysis BRepMesh asks for), the step module 12.0 MB and 2.87 MB.

## Layout

| Path | What |
|---|---|
| `include/viewcore.h` | The C ABI |
| `src/` | The core |
| `scripts/occt.sh` | OCCT's static libraries for WebAssembly, the subset the core links |
| `scripts/core.sh` | The core linked into `dist/viewcore.wasm` (lean) and `dist/viewcore-step.wasm` (step) |
| `hosts/web/` | Loading the module in a page, and the Worker that runs it |
| `hosts/node/` | The same loader reading the module from a file, for the checks |
| `tools/` | The core built natively (`native.sh`), what each build answers (`smoke.py` native, `dump.mjs` the module under Node), the comparison (`compare.py`), the checks' fixture models (`fixtures/`), profiling |
| `bench/` | Reference outputs from cad's engine, the browser benchmark, sizes |
| `licenses/` | OCCT's licence: the GNU LGPL 2.1 and the Open CASCADE exception, shipped beside the module |

## Building and checking

```bash
scripts/occt.sh EMSDK_DIR OCCT_SRC BUILD_DIR OCCT_DIR    # Emscripten 7.0.1, OCCT at tag V8_0_1: 15 to 30 minutes on four cores
scripts/core.sh EMSDK_DIR OCCT_DIR                       # dist/viewcore.wasm and dist/viewcore-step.wasm: about a minute
tools/native.sh OCCT_DIR/include/opencascade WHEEL_LIBS OUT.so   # the core on the native kernel cad's wheel carries
../../scripts/test/test-viewcore.sh dist/viewcore.wasm dist/viewcore-step.wasm OUT.so   # the parity
```

`WHEEL_LIBS` is the folder of OCCT libraries in cad's environment (`cadquery_ocp_novtk.libs` under its
site-packages). `scripts/test/test-viewcore.sh` builds the fixture models with this checkout's engine, then holds the
native build to the engine byte for byte (structure, shape bytes, meshes, tables, groups, measures and the four
exports) and each module to the native build: the step module's STEP byte for byte, the rest within the parity bar
(`tools/compare.py`), since the two builds of OCCT differ in the last bits of their floats, so a mesh can hold the same
triangles in another order. CI's `viewcore` job runs it, OCCT's build cached by Emscripten's release, OCCT's tag and
`scripts/occt.sh`.

## Licence

The core's code is MIT, as the repository. The module links OCCT 8.0.1, which is under the GNU LGPL 2.1 with the
Open CASCADE exception 1.0: whatever ships the module also ships those two texts (`licenses/`, OCCT's own files at tag
`V8_0_1`) and a notice that it uses Open CASCADE Technology, and offers OCCT's source (tag `V8_0_1`, unchanged) with
the build scripts here, from where the module is offered. It also links zlib (Emscripten's port, for the 3MF's
deflate), under the zlib licence, which asks nothing of a binary. `scripts/occt.sh` changes no OCCT source. `scripts/core.sh`
puts the texts beside the module in `dist/`; the viewer's build ships them with the notice beside it in `viewcore/`
(`apps/web/scripts/viewcoreAssets.mjs`), and refuses to ship the module without them.
