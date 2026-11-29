# viewcore (prototype)

The view core: C++ on Open CASCADE Technology (OCCT), built into two WebAssembly modules of the same sources, that the
viewer's page runs in Workers to read a kernel document itself and answer what the viewer reads of it: its structure,
each part's mesh, an element's facts, a part's groups and measures, and the document exported. The lean module
(`viewcore.wasm`, the one the page loads) reads an `.xbf` and writes its STL, 3MF and GLB; the step module
(`viewcore-step.wasm`) is all of that, and reads a STEP and writes one besides, and the page loads it only for those.
It runs in the page alone: the engine stays on cad's native Python and its native kernel, and nothing in a module is
there to run it anywhere else.

Status: a prototype on a branch. The viewer reads kernel documents through it (`packages/core/src/lib/xbf/viewCore.js`).

## What it does, and what stays in Python

In the core: reading an `.xbf` into the structure the engine serves (parts, their geometry keys, element names and
colours, materials, frames and declarations, placements, the tree, the mechanism as `kinematics`, animations,
parameters, the build closure); reading a STEP as the engine reads and serves the file (`src/step_read.cpp`, below);
meshing a part by cad's rule into the XBM2 buffer, one element's facts and a part's groups (what a pick asks), a
part's whole table, a part's measures, and the whole document exported as `cad export` writes it: STEP (OCCT's STEP
writer, then cad's settling of its bytes), STL, 3MF and GLB (`src/exports.cpp`, `src/step.cpp`, `src/glb.cpp`). A DXF
is still the engine's.

In cad's Python, as now: building and rebuilding models (build123d), writing the `.xbf`, the server and its
caches, sharing, the command line, every integration (KiCad, MuJoCo, FEA, DFM), and the stills.

The rules are cad's: `packages/cad/src/cad/engine/mesh.py`, `mesh_format.py`, `document.py`, `mechanism.py` (read and
block), `kernel/bounds.py`, `step_style.py`, `serve.py`'s STEP read (`_read_step`, `_read_foreign`), `export/tree.py`
and the writers in `export/` are the reference. `include/viewcore.h` is the ABI (version 3, both modules): a host
refuses a module of another (`hosts/web/viewcore.js`), and asks a module what its build does beyond every build's
(`vc_capabilities`: `VC_CAN_WRITE_STEP`, `VC_CAN_READ_STEP`; the host's `core.can`, the worker's `init` answer's
`capabilities`, `"step"` and `"step-export"`), so a page picks a module or refuses in one line. A declaration marked
`step` in the header is the step module's alone.

## A STEP

`vc_open_step` (the worker's `open` with `format: "step"`) reads a STEP's bytes as the engine reads the file
(`document._read`'s STEP reader, with names, colours and materials; a STEP naming another file refused; the densities
OCCT reads without their mass unit's prefix corrected; a CAD tool's user-defined attributes forgotten as materials;
the file's reflectance restored as PBR looks) and serves it (`serve._read_foreign`, `_read_step`: `document.Loaded`'s
walk with the file's names, each part keyed `step-<the file's digest>-<its label's entry>`, parts of one geometry
sharing the last one's), so the structure, keys, names, colours, materials, tree, instances, placements and element
ordinals are the engine's for the same file, and a reference the page shows resolves in `cad inspect FILE.step REF`.
Measured on the fixtures' STEPs and a large robot's (249 parts, 363 instances, 24 MB):

- The core built natively (`tools/native.sh`, on the kernel cad's wheel carries) answers the engine byte for byte:
  the structure, every part's shape bytes, mesh, table, groups and measure, and the STEP's four exports.
- The step module's structure is the engine's exactly, keys and placements too, and its element tables have the
  engine's ordinals and names. A part's geometry can differ in a last bit: OCCT's STEP transfer calls the C maths
  library (an angle through `acos`, `atan2`), and the module's (Emscripten's musl) rounds some inputs apart from the
  engine's (glibc): near one value of a fixture, 80 of 401 consecutive doubles. Where it does, the part's shape bytes
  differ, and its mesh and facts within the parity bar: 1 part of 3 in one fixture, the single part of another, 40
  of the robot's 245 geometries, one of whose boxes then differs by 1e-7 mm. Keys name the file and the label, not
  the geometry, so they are equal regardless.

Bad input is refused in one line, or traps (below, "Damaged files"). A STEP past 640 MB is refused before it is read,
since its read takes about five times its size and a module holds at most 4 GiB; one that runs the module out of
memory regardless traps. Measured in a Chromium Worker: the robot (24 MB) opens in 5 s at 124 MB of memory; padded to
250 MB, in 12 s at 1.16 GB; to 500 MB, in 21 s at 2.3 GB; at 900 MB it ran the module out of memory (now refused
before). The reader's working memory is let go when the document is open: meshing every part of the robot after it
grew nothing. A WebAssembly memory never shrinks, and a document's bytes may be anyone's, so a worker reads each
document in an instance of its own, made from the compiled module when it opens and let go, memory and all, when it
closes.

An `.xbf` is read where it lies in the module's memory, held once (it was three times: the host's copy, a string and
a stream's): the robot's (9.7 MB) opens at 55 MB of memory, from 16 MB at the start, so at that ratio an `.xbf` of
about 1 GB is the largest a module's 4 GiB opens; a larger one runs the module out of memory and traps.

## Damaged files

What the core does with a damaged file, or one made to hurt, is measured by `tools/mutate.mjs`, which CI runs
(`scripts/test/test-viewcore.sh`): 120 seeded mutations each of three fixtures' `.xbf` and STEP (bits flipped, the
file cut short, 32-bit fields made huge, a STEP's numbers changed), each read whole (open, structure, every part's
mesh, table, groups and measure, the exports) by a fresh instance. Every read ends in one of three ways:

- **Refused**, in one line, and the instance is still usable: bytes that are no `.xbf`, one cut short, or one whose
  sizes run past what holds them (the engine's `_whole` check, then the label tree walked, before OCCT reads a byte);
  a read OCCT fails (what it half read is kept, never destroyed: destroying it is what trapped); a single allocation
  past 64 times the file's size (a STEP's 8 times; at least 256 MB, at most 1 GiB), which is a count the file made
  huge; a part whose bounds are not finite numbers, before BRepMesh meshes it for ever; a placement that is not a
  finite number (the engine serves it as NaN; no answer here is ever other than JSON); a STEP past 640 MB. A measure
  that is not a finite number is written `null`.
- **Opened**, with whatever the damage left: a flipped bit in a coordinate is another shape, served as read.
- **Trapped**: OCCT reading what the file broke, past a check it does not make, mostly a STEP's transfer following a
  reference the damage left null. OCCT is built with its range and null checks on (`scripts/occt.sh`), which makes
  some of these refusals and costs the robot's open, meshes and tables 0 to 9 % (two runs of three) and the modules
  0.4 and 0.9 MB raw, 0.03 and 0.08 MB brotli. Of the seeded reads, 2 of 360 `.xbf` (0.6 %) and 85 of 360 STEP
  (24 %) trap, 58 of those 85 STEPs whose numbers were changed. cad's engine reading the same STEPs natively crashes
  its process (5 of 5 tried).

A trap costs the instance and every document it holds: its memory may be half written, so nothing more may be asked
of it. Each document has an instance of its own, so a trap loses that document and nothing else (the page refuses
it from then on: "In the page"), and an instance costs about 4 ms and 16 MB to make from the compiled module. CI fails on any
answer that is no JSON, a read past 60 s or a module past 1 GiB, and where more of the reads trap than now
(`MOST_TRAPS_XBF`, `MOST_TRAPS_STEP` in the runner: they may only fall).

## In the page

`hosts/web/worker.js` runs a module in a Worker (`hosts/web/viewcore.js`: the loader and the few WASI calls it
imports). The page compiles the module once and hands it to each worker. Bad input is refused before it reaches the
module: a part or an ordinal that is no 32-bit whole number, a kind that is no face, edge or vertex, a document past
4 GiB; the core refuses an ordinal or a part out of range, and an `.xbf` OCCT cannot read, in one line. A worker
holds one document, in its own instance: a call the module traps on (OCCT reading out of bounds) costs that document
alone, whose instance is never entered again, and the page's client refuses the document from then on without
opening it again or asking twice (`packages/core`'s `lib/xbf/viewCore.js` says the policy, and its deadlines for a
worker that stops answering).

Both modules use WebAssembly's exceptions in their first, widely supported encoding (not exnref), bulk memory,
sign extension, non-trapping float-to-int conversion and JavaScript's BigInt for 64-bit integers, and nothing newer:
no SIMD, no threads, no reference types. The floor is set by the exceptions: Chrome and Edge 95, Firefox 100, Safari
15.2 (iOS 15.2); the other features are older in each (Chrome 85, Firefox 79, Safari 15). The host's Worker is an ES
module, which Firefox runs from 114, so a page that starts it as `worker.js` does needs Firefox 114. Node 22 runs the
checks. Against the exnref encoding the legacy one is 6 % smaller (the step module 12.0 MB against 12.8 MB raw, 2.87
against 2.96 MB brotli) and ran the robot as fast (open, mesh, tables and picks within the noise of three runs).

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
| TKXSBase, TKDESTEP | The step module alone: OCCT's STEP reader and writer |

STEP is half the code: the lean module is 6.8 MB raw and 1.99 MB brotli (no TKDESTEP or TKXSBase, of TKShHealing only
the wire analysis BRepMesh asks for, no STEP symbol), the step module 13.3 MB and 3.02 MB (its reading 0.4 MB raw and
0.08 MB brotli of it), OCCT's checks included.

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
site-packages). `scripts/test/test-viewcore.sh` builds the fixture models (`tools/fixtures/`: parameters, frames,
painted faces and materials; a mechanism with repeated parts; a single solid; a component of the kind a board's
footprint names) with this checkout's engine, exports each to STEP with it, then holds the native build to the engine
byte for byte for every `.xbf` and STEP (structure, shape bytes, meshes, tables, groups, measures and the four exports)
and each module to the native build: the step module's STEP export byte for byte, the rest within the parity bar
(`tools/compare.py`), since the two builds of OCCT differ in the last bits of their floats, so a mesh can hold the same
triangles in another order or, now and then, a node more or less inside a face. The bar, per face where the
triangles are not the same bytes: its outline (edges used once) within 1e-5 mm, its area within 1e-5 of itself
(1e-6 the worst measured), its triangle count within 1 % or two triangles, every node within 1e-5 mm of the other's
but those the count lets differ; per part, its nodes' bounds within 1e-5 mm and the volume they enclose within 1e-5;
an STL, 3MF or GLB parsed and held per mesh to its triangle count, bounds and area. Measured: the modules' faces on
the fixtures are the native build's exactly, and of the robot's 3137 faces 3136 are the engine's exactly and one holds
two triangles more inside the same outline, its area 1e-6 apart. A STEP read by the step module is held across the C
maths libraries (`--libm`: a part's geometry moved a last bit counted, everything else held). Last, the damaged
files above. CI's `viewcore` job runs it, OCCT's build cached by Emscripten's release, OCCT's tag and
`scripts/occt.sh`.

## Licence

The core's code is MIT, as the repository. The module links OCCT 8.0.1, which is under the GNU LGPL 2.1 with the
Open CASCADE exception 1.0: whatever ships the module also ships those two texts (`licenses/`, OCCT's own files at tag
`V8_0_1`) and a notice that it uses Open CASCADE Technology, and offers OCCT's source (tag `V8_0_1`, unchanged) with
the build scripts here, from where the module is offered. It also links zlib (Emscripten's port, for the 3MF's
deflate), under the zlib licence, which asks nothing of a binary. `scripts/occt.sh` changes no OCCT source. `scripts/core.sh`
puts the texts beside the module in `dist/`; the viewer's build ships them with the notice beside it in `viewcore/`
(`apps/web/scripts/viewcoreAssets.mjs`), and refuses to ship the module without them.
