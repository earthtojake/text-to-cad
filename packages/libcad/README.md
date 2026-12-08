# libcad (prototype)

libcad is the one implementation of what is read from a kernel file (an `.xbf`, a STEP) and of a drawing (a DXF): C++
on Open CASCADE Technology (OCCT), one source built two ways, and shipped inside cad: each of cad's wheels carries
it, for that wheel's platform, in `cad/_libcad/`.

- **The module** (`libcad.wasm`): WebAssembly that the viewer's page runs in Workers, to read a kernel document
  itself, an `.xbf` or a STEP, and answer what the viewer reads of it: its structure, each part's mesh, an element's
  facts, a part's measures, and the document written as a STEP, an STL, a 3MF or a GLB; and to draw a DXF
  (below, "A DXF").
- **The native library** (`libcad.so`, `libcad.dylib`, `libcad.dll`): the same sources and the same
  functions, with OCCT linked in statically, exporting the ABI's functions alone. The Python package `cad._libcad` loads it with ctypes:
  cad's engine reads kernel files through it.

Status: a prototype on a branch. The viewer reads kernel documents through the module
(`packages/core/src/lib/xbf/libcad.js`), which the viewer's build writes beside its page and cad's server serves from
there. cad carries this package in each of its wheels (["The wheels"](#the-wheels)): no `libcad` distribution
exists, and cad answers what it reads of an `.xbf` or a STEP through `cad._libcad`: a document's
structure and parts, a part's mesh and unmeshed faces, an element's facts and a part's measures, each in the file's
reader, a process that imports `cad._libcad` and no kernel (`packages/cad/src/cad/_engine/render/stills.py`'s
`read_shapes`, `mesh_parts`, `measure_part`, and `serve.py`'s `_topology_fact`). In a checkout cad's loader finds the library
`scripts/library.sh` built into `dist/`; without one, its first read is refused in one line naming that script. A
checkout or install with no library to read with -- that checkout before the build, a library that does not load
there (the loader's reason) or, in a checkout, one that speaks another ABI (a build from an earlier core, which that
script builds again) -- is said of itself, never of a file:
`cad._libcad.unavailable()` says why (`load=True` loads the library to find out; a read loads it anyway) and
`cad._libcad.Unavailable` is what a read raises, and cad's server says it once as it starts, in `cad doctor`'s `reader`
line (both load it in a fresh interpreter) and in each read it refuses (`serve.no_native_reader`).

## The version

`VERSION` names OCCT's release the core is built on (`8.0.1`), and no distribution's version: the core is released in
cad's wheels, at cad's release. The OCCT tag every build fetches derives from it (`scripts/version.sh --tag`:
`V8_0_1`), it keys OCCT's build caches, and each build script refuses an OCCT source or install of another release,
so bumping OCCT is bumping that value and the commit `scripts/occt-config.sh` pins. The repository's own `VERSION` and
its stamping do not reach this file.

## What it does, and what stays in Python

In the core: reading an `.xbf` into the structure the engine serves (parts, their geometry keys, element names and
colours, materials, frames and declarations, placements, the tree, the mechanism as `kinematics`, animations,
parameters, the build closure); reading a STEP as the engine reads and serves the file (`src/occt/step_read.cpp`, below);
meshing a part by cad's rule into the XBM2 buffer, one element's facts (what a pick asks), a
part's whole table, a part's measures, and the whole document exported as `cad export` writes it: STEP (OCCT's STEP
writer, then cad's settling of its bytes), STL, 3MF and GLB (`src/occt/step.cpp`, and the mesh writers in `src/mesh/`, which `src/occt/exports.cpp` hands a document to); an
opened STEP written as the `.xbf` `cad export FILE.step OUT.xbf` writes (`cad_xbf`, `src/occt/xbf.cpp`, below); a
mesh file (an STL, binary or ASCII, a 3MF or a GLB) converted into another of the three (`cad_convert_mesh`, below); and
reading a DXF into the drawing a 2D view draws (`src/dxf_*.cpp`, below), which cad's stills of a DXF and the viewer's
DXF pane draw by; and drawing a still in software (`cad_render`, `src/render/render.cpp`): a scene of meshes, edges, a clip
plane and its cap, lines, see-through triangles, PBR under an environment with a shadow map, or Phong, drawn with no
window system and no GPU, which `cad snapshot` draws every still by.

An `.xbf` is read in the one format cad writes, `xbf/10` (cad's `previous.FORMAT`; `CANONICAL_FORMAT` in
`src/occt/document.cpp`, which moves with it in the same change), its parts' keys by the canonical rule ("Two rules
for a part's key", below), and in `xbf/9`, the same document with its parts' keys by the rule of one read, which
cad wrote before and the engine's kernel reads as its upgrade to `xbf/10` (below). A document cad wrote in another, an earlier one or a later one, is refused as
the engine refuses it, in the same words (`refuse_other_format`; `cad._libcad.Refused`, which the server answers as the
engine's `DocumentCompatibilityError`): the format found, the release that wrote it, the format read, and what to do.
Both read the writer record by its grammar alone (a format of at most six digits, a release of at most 64 of
`[0-9A-Za-z.+-]`) and say one past it is unreadable, never quoting it. A document another program wrote, with no writer
record, is read as it is. Every refusal the ABI answers is one line of at most 1 KiB with no control character, whatever
text of the file it names (`src/base/text.hpp`).

What the browser must compute, and what cad's server reads of a kernel file, belongs here. In cad's Python, as now:
building and rebuilding models (build123d), writing the `.xbf`, the server and its caches, sharing, the command line,
every check, every integration (KiCad, MuJoCo, FEA, DFM), every export but a STEP, an STL, a 3MF or a GLB at the engine's
mesh and a mesh file's (an `.xbf`, a DXF, a robot description, a mesh at its own tolerance or angle, whose parts this
core meshes: `cad_mesh_within`), and a still's scene (what
it draws, from where, in what light: `cad_render` draws it); a model's worker reads and meshes with
the kernel it holds.

The rules are cad's: `packages/cad/src/cad/_engine/mesh.py`, `mesh_format.py`, `document.py`, `mechanism.py` (read and
block), `kernel/bounds.py`, `step_style.py`, `export/tree.py` and the writers in `export/` are the reference; of what
the server no longer computes in Python, the engine's reads as its Python made them (`bench/reference.py`'s `document`
and `foreign`) and a part's facts (`bench/facts.py`, once `mesh.Topology`) are kept here as the reference, and cad's
own test of its reads holds the server's answers through `cad._libcad` to them byte for byte
(`tests/python/packages/cad/engine/test_reads.py`); so is cad's conversion of a mesh file as its Python made it
(`bench/meshes.py`), which `tests/python/packages/cad/engine/test_mesh_conversion.py` holds `cad._libcad.convert` to. `include/libcad.h` is the ABI (version 4, the module's and the
native library's alike): a host refuses a module of another (`hosts/web/libcad.js`), and the package a library of
another (`cad/_libcad`), or one that lacks a function the header declares. A function added keeps the number
(`cad_open_shape`, `cad_unmeshed`, `cad_open_dxf`, `cad_drawing`, `cad_render`, `cad_convert_mesh`, `cad_xbf`, `cad_zip`, `cad_give_mesh`, `cad_part_give`, `cad_parts_lacking`, `cad_parts_keep`, `cad_open_parts`, `cad_canonical`, `cad_part_give_canonical`, `cad_parts_lacking_canonical`, `cad_parts_keep_canonical`, `cad_xbf_parts` and `cad_mesh_within` were); a change to what one takes or answers bumps it. Every build exports every
function the header declares.

## A document from parts

A document also opens with no file: from a description of it and its parts, each given once and kept by its geometry
key (`cad_part_give`, `cad_parts_lacking`, `cad_parts_keep`, `cad_open_parts`; `src/occt/parts.cpp`,
`src/occt/description.cpp`). It is for a host that builds a model again and again, as cad's engine does: a new version
names mostly the parts the last one named, so it hands over the few that changed and the description, and nothing is
written to a file and read back. cad's engine opens one so in a document's reader, which a script's worker hands each
`.xbf` its build wrote on to (`packages/cad/src/cad/_engine/giving.py`, `reading.py`): the reader gives the parts of
the version it holds, the worker the ones it lacks. The document answers every call as the document opened from the `.xbf` the engine
saves of the same build answers it, byte for byte: its structure, each part's shape bytes, mesh, unmeshed faces, facts,
table and measures, and its STEP, STL, 3MF and GLB. Under the canonical rule it is saved as the build's
`.xbf` too ("Two rules for a part's key"); under the other it is not written, like the file it answers for.

A version is opened in this order:

The parts are given by the rule the description's writer record says ("Two rules for a part's key"); the steps are
the same under both, by each rule's three calls.

1. `cad_parts_lacking(keys)`: which of the keys the description names the library does not hold.
2. `cad_part_give(bytes)` for each: the part's shape at the identity as its maker wrote it (BinTools format 4, no
   triangulation) and nothing has read. The library reads it once, as a document's reader reads the part out of a
   file, and answers its key: the blake2b-128 of the shape bytes `cad_shape_bytes` answers of it, the bytes the
   engine's `mesh.shape_bytes` writes of the shape read once. A location the bytes give their root is none of the part's:
   the part kept is at the identity, as its bytes and its key are.
3. `cad_open_parts(description)`: the document. A description naming a part not given is refused, the keys said
   (found in time that grows with their number); so is one whose assemblies nest deeper, or name more occurrences,
   than a document's walk reads (64 levels, 250 000 occurrences), in the walk's words and before the document is
   made, since the kernel updates each assembly's shape level within level with no bound of its own.
4. `cad_close` of the version before, then `cad_parts_keep(keys)` with the keys still served: every other part is let
   go.

The parts are the process's, whichever documents are open (`Geometry`, `src/occt/core.hpp`): a part two documents name
is one, with one topology and one mesh, made at the first call that needs them and kept for the next version. A part
let go while a document holds it lives on with that document, and given again before then is that one. Two parts of a
document that name one key (parts of one geometry named or painted apart) are parts of the one geometry too; the
second holds the shape made again as a topology of its own, since a document's shape tool gives one shape one label.
The shapes made again are kept with the part for the next version once the document has opened, eight at most (a
document naming one key more often makes the further ones for itself), none of an open that was refused, and are
let go with its mesh and its topology; one is made under no lock of the part's, so an open does not wait for a part
that is being meshed.

The description is JSON, what cad's `document.describe(tree)` says of a build's tree (`cad._libcad.open_parts` takes it
as it is); every text is carried as the engine wrote it, never made again here:

```
{"description": 1,
 "stem": "",                      names the document where its root does not, as a file's stem does
 "writer": "cadgen.engine xbf/10 (cadgen 0.12.0)", "closure": TEXT | null, "animations": TEXT | null,
 "parameters": TEXT | null,       the records of the document's main label
 "materials": [TEXT, ...],        each a material's record (document.material_key), named below by its place
 "datums": [[12 numbers], ...],   each a placement's datum: rows of its 3x4 matrix, as the kernel writes one
 "order": [                       every prototype once, each after the ones it places
   {"part": KEY,                  the geometry key of the shape its label holds: the part to give
    "key": KEY | null,            the key its label claims (the first part's, for a copy kept apart)
    "name": TEXT, "color": [r, g, b, a] | null, "material": INDEX | null, "declarations": TEXT | null,
    "provenance": TEXT | null,    the record of what made its elements, where the description says it
    "faces": {"names": [TEXT | null, ...], "colors": [[ORDINAL, [r, g, b, a]], ...],
              "materials": [[ORDINAL, INDEX], ...]},
    "edges": [TEXT | null, ...], "vertices": [TEXT | null, ...]},     names by ordinal, from 1
   {"assembly": NAME, "components": [
     {"of": INDEX,                the prototype placed, by its place in the order
      "at": [[DATUM, POWER], ...],   its location: each datum to its power, the first one first
      "name": TEXT, "color": [r, g, b, a] | null}, ...]}, ...],
 "root": INDEX,                   the prototype the document's one free shape is
 "mechanism": null | {            what each label of the mechanism's subtree holds (cad's mechanism.described)
   "name": TEXT, "ground": LINK,
   "links": [{"name": TEXT, "members": [[COMPONENT, ...], ...]}, ...],   each member an occurrence, from the root
   "pairs": [{"label": TEXT, "entity": TEXT, "frames": [[9 numbers], [9 numbers]] | null,
              "limits": [[NAME, number], ...], "links": [LINK, LINK]}, ...],
   "as_built": STATE,             a state: [[PAIR, the place of one of its values, the value], ...]
   "configurations": [{"name": TEXT, "state": STATE}, ...],
   "motions": [{"name": TEXT, "segments": [{"name": TEXT, "t": seconds, "interpolation": TEXT,
                                            "configuration": INDEX | null, "state": STATE | null}, ...]}, ...],
   "couplings": [{"name": TEXT, "couplers": [{"name": TEXT, "entity": TEXT,
                                              "attributes": [[NAME, TEXT | number | [numbers]], ...],
                                              "ends": [PAIR, ...]}, ...]}, ...]}}
```

A placement is carried as its datums and not as one matrix because a reader of a file composes a location of the
datums the file holds, and the product's last bits depend on how: the same datums, composed in the same order, place a
part where the file's reader places it. A number crosses the JSON exactly (Python writes the shortest text that reads
back as the double; the core's reader rounds correctly). The mechanism is written as the engine writes it
(`write_mechanism`, `src/occt/mechanism.cpp`): the description says what every label of its subtree holds, a
coupling as its couplers and a motion as its segments, so nothing of it is computed here.

What a version costs: no part it shares with the one before is written, read, keyed or meshed again, but the
document is made label for label and read back as a file's is, so opening it costs by the faces, edges and vertices
it names, of the parts that changed and of those that did not (the engine names every one). Measured once
(`bench/parts.py`: 300 plates, then the same with one changed; x86-64, four cores, a load average of 6.5): of 4 holes
each (15 000 names, 3.1 MB of parts) the second version gave one part in 0.3 ms and opened in 63 ms, where its `.xbf`
(4.8 MB) opened in 150 ms; of 64 holes each (123 000 names, 28.6 MB of parts) it gave one part in 4.6 ms and opened
in 0.79 s, its `.xbf` (44.8 MB) in 1.59 s. Every mesh of the first version took 1.5 s and 40.8 s, of the second
0.011 s and 0.23 s: the changed part's.

Held to the `.xbf` of the same build byte for byte by `tests/python/packages/cad/engine/test_reads.py` (`Parts`), on
models of what the two could differ by: parts of one geometry kept apart by a colour, a material or being made twice,
placements that are chains of datums (a datum twice over, one that places an assembly and its parent), two parts that
share a face, painted faces, materials, frames, parameters and declared masses, and mechanisms with states, a gear
pair, a rack and pinion, a screw and motions of each kind; and, with no engine, by
`tests/python/packages/libcad/test_libcad.py` for what is kept, let go and refused. `scripts/test/test-libcad.sh` holds
it on every fixture the engine builds too: `tools/describe.py` builds each and writes its description and parts,
`tools/smoke.py --parts` opens the document from them, and what it answers is the bytes the document read from the
fixture's `.xbf` answers (`tools/compare.py --exact`).

## The canonical form

The kernel's reader does not keep a rotation or a direction as a file gives it: it makes each again
(`gp_Trsf::SetValues` scales a location's matrix and makes it orthogonal; a direction is divided by its length, an axis
system built of two of its three), so the bytes a shape is written in after a read differ from the bytes it was read
from in their last bits, at every read, and for about one rotated placement in four never come to rest. The canonical
form of a part's shape bytes is unmoved by that (`cad_canonical`, `cad._libcad.canonical`, the host's `canonical`;
`src/base/canonical.cpp`, which says the form number by number): the same bytes, with each location's rotation and
each direction and axis system of an elementary curve, surface or 2D curve re-made from a value snapped to a grid
2^-40 wide, far coarser than the reader's noise and far finer than anything a part is built to. A mirrored location
is minus one times a rotation, that rotation re-made: a reader finds a mirror's scale of -1 by a cube root whose last
bit may differ between C libraries, and the form snaps it back. Everything else stays: translations, points, radii,
poles, knots, the shapes' table, and a scaled or sheared location, whose reader's cube root may then leave other last
bits on another machine (the kernel's operations place no shape so: a scale or a mirror asked of a shape makes its
geometry anew; only a location built by hand of a scaled transformation does).

- It is one pass over the bytes as bytes, with no kernel and no allocation: measured, 0.2 ms for a part of 350 KB,
  under half of what the bytes' digest takes.
- It is the same bytes on every machine: IEEE double `+ - * /` and square root alone, each rounded once, in one
  written order, with no fused multiply-add. Every build compiles the core with floating-point contraction off
  (`scripts/flags.sh`, which the module's, the library's and `tools/native.sh`'s builds take), and the source keeps
  it off and refuses `-ffast-math` besides.
- Bytes that are no shape bytes of the format (BinTools format 4), that end inside a table, or that hold a kind of
  location, curve or surface their table has none of are refused in one line, and nothing past their end is read. A
  group of numbers the form does not define (a direction of length zero, a number that is not finite) stays as its
  bytes are.
- The form is its own form but at a chart's edge. A rotation re-made from its snapped vector lies up to about 1e-12
  from what it was made of, a direction up to about 5e-13, so one whose chart value lay that close to an edge falls
  in the next chart when the form is taken again, and moves once more (then rests). For rotations and directions
  spread as a model's are, that is about one in 10^12 for each: the value a chart is chosen by spreads over about 1
  to 4 near each edge. A part of a million directions meets one at about one chance in a million, and its key moves
  once, at the first read of its form; nothing finer is done of it. Bytes made to hold a number exactly halfway
  between two grid values move once likewise.

`tests/python/packages/libcad/fixtures/canonical.json` holds the form: 97 vectors, each bytes and their form or the
line they are refused in (frames of 0 and 1 and -1, quarter turns, round and random rotations, values halfway between
grid values and a last bit to each side, the charts' edges, both hands, mirrors as the kernel writes them and as it
reads them again, every kind of curve and surface nested, tables cut at every place, counts no table holds, a million
curves one within the other, and parts the kernel wrote). The
native library answers each byte for byte (`tests/python/packages/libcad/test_libcad.py`, `Canonical`, on every
platform's wheel), and so does the module (`tools/canonical.mjs`, in `scripts/test/test-libcad.sh`). The form is the
core's alone: no other code computes it, and a change to it is a change to these vectors.

## Two rules for a part's key

A part's geometry key is the blake2b-128 of its shape bytes, and everything kept of a part is kept by it: its mesh,
its facts, a cache's rows. Which bytes those are is a rule, and the library holds two, side by side. A document
follows the one its writer record says, the record every `.xbf` cad writes holds on its main label and a description
names as `"writer"` (`canonical_writer`, `src/occt/document.cpp`):

| The record | The rule | A part's bytes, which its key is the digest of |
|---|---|---|
| `cadgen.engine xbf/9 (cadgen ...)`, another program's, or none | read once | the bytes its shape is written in after exactly one read of what its maker wrote |
| `cadgen.engine xbf/10 (cadgen ...)` | canonical | the canonical form ("The canonical form") of the bytes its shape is written in as read, whatever read it before and however often |

**Read once** is the rule every document cad writes follows, and every answer of such a document is what it was: the
same bytes, the same keys, by the same code path (a part costs one comparison more). Its keys hold only while every
holder of a part read the maker's bytes exactly once: a second read moves the key of a part that holds a rotation, so
a file read and saved again by the kernel claims keys its parts no longer make.

**Canonical** holds whatever read the bytes. Three things make it so:

- A part's key is the digest of the canonical form, which no read moves: the form snaps each number a read makes
  again to a grid, and what a read moves it by is about a ten-thousandth of a grid step.
- Everything answered of the part is made of the shape read from those canonical bytes: its shape bytes
  (`cad_shape_bytes` answers the canonical bytes themselves), mesh, facts, table, measures and what every
  export writes of it. It is a function of the key alone, whichever bytes the part arrived in. A placement is
  treated the same: each datum a file or a description gives is made a placement as a reader makes one, then made
  the canonical placement of that (`canonical_placement`), so a document's matrices are the same bits from a file,
  from the file the kernel read and saved again, and from a description.
- A document saved holds those shapes and placements, so its file's numbers sit at the grid's points and a read of
  it finds every claimed key again. Keying alone is not enough: a number a maker wrote may lie within a read's
  reach of the edge between two grid steps, and then two reads of the maker's bytes could fall to either side.
  Bytes the library never kept carry that chance, about one in ten thousand for each such number; the part the
  library keeps, and every file saved of it, does not.

What each call does under the canonical rule:

- `cad_part_give_canonical(bytes)` takes any shape bytes of the part: its maker's, a document's `cad_shape_bytes`,
  bytes a kernel read and wrote any number of times. It reads them, writes the shape, takes the canonical form and
  answers its digest; the part kept is the shape read from the form (a second read, spared where the bytes given
  are the form already, and where the part is already kept). `cad_parts_lacking_canonical` and
  `cad_parts_keep_canonical` ask for and let go of that rule's parts, which are kept apart from the other's: a
  part with one key under both rules is two parts, since the shapes kept are not the same reads.
- `cad_open_parts(description)` opens a description whose `"writer"` is an `xbf/10` record from that rule's parts,
  its datums made canonical; any other record is the other rule's, as before.
- `cad_open_xbf` of an `xbf/10` file keys each part by the canonical form of the bytes its shape is written in as
  read (the canonical bytes are the part's), makes each placement canonical, and checks the keys the file claims
  as it checks any (`checked_keys`). Nothing is read twice at the open: a mesh, a fact and a measure are made of the
  part's bytes at the call that asks, as under the other rule. The STEP alone is written from the kernel's document,
  so the first `cad_step` of a document read from a file settles it (`settle`, `src/occt/settle.cpp`): each part's
  label is given the shape read from the part's canonical bytes, each component its canonical placement, each
  assembly its compound made again. A document opened from parts is made that way and settles nothing.
- `cad_xbf` of a document opened from that rule's parts (`doc.xbf()`) writes the build's `.xbf`: the document the
  description made, saved with its parts' shapes unchecked, under the creation date cad fixes. Its writer record is
  the description's `xbf/10` one, the keys its parts claim the description's canonical ones, and the numbers of its
  shapes and placements the settled ones, each part's shape as read from the part's canonical bytes. So the file is a function of the description and the keys alone, whichever
  bytes each part arrived in and whatever was asked of the document before (a STEP written leaves the document as
  it was: `ToolsKept`, `src/occt/step.cpp`), and it opens to the document it was saved from: every answer the same
  bytes, every key it claims the key of its part. A document of the other rule's parts is refused, as an `.xbf`'s
  own document is: its file would hold shapes a reader reads a second time.
- `cad_xbf_parts(description)` saves the same file of the description with no document opened, for a host that saves
  a build's `.xbf` and reads nothing of it: the conversion's document is saved as it is made, with no walk of it and
  no read of its parts. The document is kept, by the stem the description names, for the next description of that
  stem, eight stems at most (the one saved longest ago let go, with its shapes; and one whose last description
  named a part `cad_parts_keep_canonical` lets go of), and the next is that document patched (`KeptConversion`,
  `src/occt/convert.hpp`): each prototype the next describes as the last did keeps its label untouched, every other
  one is cleared and made again at its tag, one past the next's order is cleared, the colours, materials and looks
  are made again in the next's order where that is another, and the references a whole conversion orders by its
  labels' places are put back in that order, so the patched document is the whole one, label for label, and saves to
  its bytes. A record on the main label that one description has and the next has not, or the other way, makes it
  whole. A refused or failed save keeps nothing. The call says how many prototypes' labels it made (all of them for a
  document made whole), which cad's build reports (`converted`).

The engine writes `xbf/10` alone: each part it keeps is given here canonical, by its key
(`document.part_key`), and a build saves its model's `.xbf` through `cad_xbf_parts` (`document.saved_bytes`), in
the build's own process, whole before the run answers. `cad._libcad.open` still reads an `xbf/9` as it is. The
engine's kernel reads one as its upgrade (`document.upgraded`): the description of the document it holds, every part
given here by the canonical rule, opened from parts (`cad_open_parts`) and saved (`cad_xbf`), the `xbf/10` the kernel
reads in its place. Its first read writes that document over the file (`document.opened`), so libcad too reads the file
in `xbf/10` from then on; a file it cannot write is left in `xbf/9` and upgraded in memory on each kernel read. The description an opened document's `describe` says holds no `"provenance"`: the engine's own, of a
build's tree, says each part's.

What the canonical rule costs beside the other, measured once (`bench/rules.py`: 300 plates turned and placed by
turned placements, of 4 holes each, 3.1 MB of parts and a 4.9 MB file, then of 64, 28.9 MB and 45.2 MB; x86-64, four
cores, a load average of 1.9 as it began):

| | read once | canonical |
|---|---|---|
| every part given as the build wrote it | 0.06 s, 0.61 s | 0.12 s, 1.13 s (each read a second time, from its form) |
| every part given as the library answers it | | 0.07 s, 0.56 s (the form already: read once) |
| the document opened from parts | 0.10 s, 0.80 s | 0.08 s, 0.68 s |
| that document saved as an `.xbf` | | 0.08 s, 0.94 s |
| the same file saved of the description alone (`cad_xbf_parts`), the model's first | | 0.12 s, 1.27 s (a load of 7) |
| that again after one part renamed: the kept document patched | | 0.09 s, 1.01 s (a load of 7) |
| the file opened; the process's peak memory | 0.15 s, 1.48 s; 55.1 MB, 286.3 MB | 0.14 s, 1.54 s; 55.4 MB, 286.6 MB |
| its first STEP; peak memory | 1.37 s, 12.6 s; 205 MB, 1 361 MB | 1.50 s, 14.1 s (the document settled); 205 MB, 1 359 MB |

Each grows with the bytes and no faster: the form is one pass, a settle one read of each part.

Held by `tests/python/packages/libcad/test_libcad.py`: a part's canonical bytes give its key across ten more reads by
the kernel, and from nothing kept; the rules' parts are kept apart; a datum and the same datum a last bit off place a
part by the same bits; a file in `xbf/10` opens to the keys it claims, and one the library saved of its parts, read and
saved by the kernel's own reader, answers the same bytes, its STEP among them; a document of parts saved, opened
from its file and saved again from the parts the file gives back is the same bytes. And by
`tests/python/packages/libcad/test_canonical_documents.py`, on models the engine builds (a part alone, materials
and painted faces, mechanisms, a part far from the origin, turned solids of every elementary surface with a copy kept
apart and placements that are chains of datums): the `.xbf` libcad saves of a build's parts is the engine's own file
of that build with its shapes and placements taken out, byte for byte, under the canonical writer record and keys;
its labels hold the same kinds of shape, each element's label the same element, placed where the engine's file
places it; and it opens to the document it was saved from. The same file is saved of the description with no
document opened (`cad_xbf_parts`), and of the model's kept document patched through descriptions each one change past
the last (a part renamed, given another's geometry and its own again, a component moved, a face named, a part painted
a colour no other is, another writer record, closure and mechanism, then the first again), each the file a document
opened of that description alone saves. Then through generations (`Generations`): the build's
parts given, the document opened from them and saved, the file opened and every part given again as the file holds
it, three times over, every key holds, the file is the same bytes each time, and the structure, every part's shape
bytes, mesh, facts, table and measures and the STEP, STL, 3MF and GLB are the same bytes from parts and from
the file in every generation; the file the kernel's own reader read and saved again, three times, opens to the same
answers and the keys it claims; each part's canonical bytes read ten times more by the kernel give its key; and a
file's document writes the same STEP however often it is asked, and keeps its materials after.

## A mesh file

`cad_convert_mesh` (`cad._libcad.convert`; the page's `convertMesh`, beside `packages/core`'s view core) writes an STL, a
3MF or a GLB as another of the three, no document opened and no kernel used: what `cad export part.stl part.3mf` writes,
which calls it. Its readers (`src/mesh/read_stl.cpp`, `read_3mf.cpp`, `read_glb.cpp`) read the file into one form
(`src/mesh/file.hpp`: each part's points, triangles, normals, faces, name, colour and display material, and each
placement and the tree, in millimetres), and the writers the document's exports are written by write it
(`src/mesh/file.cpp`, the writers' arrays and a GLB's normals where the file has none). The 3MF reader reads the
package's zip (ZIP64's end record and entry fields too) and the model's XML itself, within the bounds cad's Python
read them in. `tests/python/global/
test_libcad_kernel_free.py` holds `src/mesh/` to no OCCT header, included directly or through another file.

Held to cad's Python conversion (`bench/meshes.py`) byte for byte on a binary and an ASCII STL, a 3MF of named and
coloured parts placed twice, the same in inches, a 3MF painted triangle by triangle (colour groups, display properties,
a slicer's default, rotated components), GLBs of named meshes in two materials, of normals and a textured material, of
a rotated, scaled node tree with a strip and an animation, a grid past the triangles a crease is computed for, and a
3MF whose model part's local header, or whose central directory, is ZIP64; and refused in the same words where it
refuses. A GLB's textures and animations are not carried, by either.

## A STEP

`cad_open_step` (the worker's `open` with `format: "step"`) reads a STEP's bytes as the engine reads the file
(`document._read`'s STEP reader, with names, colours and materials; a STEP naming another file refused; the densities
OCCT reads without their mass unit's prefix corrected; a CAD tool's user-defined attributes forgotten as materials;
the file's reflectance restored as PBR looks) and served it before it read it for the engine (`bench/reference.py`'s
`foreign`: `document.Loaded`'s walk with the file's names, each part keyed `step-<the file's digest>-<its label's
entry>`, parts of one geometry sharing the last one's, a file of several roots named by its stem), so the structure, keys, names, colours, materials, tree, instances, placements and element
ordinals are the engine's for the same file, and a reference the page shows resolves in `cad inspect FILE.step REF`.
Measured on the fixtures' STEPs and a large robot's (249 parts, 363 instances, 24 MB):

- The core built natively (`tools/native.sh`, on the kernel cad's wheel carries) answers the engine byte for byte:
  the structure, every part's shape bytes, mesh, table and measure, and the STEP's four exports. The two
  compute what they share in one plain order, each product and sum rounded on its own in index order (`src/mesh/glb.hpp`;
  the engine's `cad/_engine/arithmetic.py`, which calls no BLAS), and every build compiles the core with
  floating-point contraction off (`scripts/flags.sh`), so the bytes are the same on any CPU: the parity holds the
  engine's answers again on another BLAS kernel.
- The module's structure is the engine's exactly, keys and placements too, and its element tables have the
  engine's ordinals and names. A part's geometry can differ in a last bit: OCCT's STEP transfer calls the C maths
  library (an angle through `acos`, `atan2`), and the module's (Emscripten's musl) rounds some inputs apart from the
  engine's (glibc): near one value of a fixture, 80 of 401 consecutive doubles. Where it does, the part's shape bytes
  differ, and its mesh and facts within the parity bar: 1 part of 3 in one fixture, the single part of another, 40
  of the robot's 245 geometries, one of whose boxes then differs by 1e-7 mm. Keys name the file and the label, not
  the geometry, so they are equal regardless.

`cad_xbf` (`doc.xbf(release)`; the worker's `exportBytes` with `format: "xbf"`) writes an opened STEP as the `.xbf`
`cad export FILE.step OUT.xbf` writes of it (`export/tree.py`'s tree, then `document.saved_bytes`, which saves it
here by `cad_xbf_parts`): each part made direct and keyed by the canonical form of its shape bytes read back
(`xbf/10`), placed by the canonical form of its placement, its name, colour, materials and element names, colours
and materials, the parts and assemblies in the tree's order, the writer record naming the release the host gives
(`0+unknown` for none; a release is at most 64 of `[0-9A-Za-z.+-]`), saved unchecked with the creation date cad
fixes. An `.xbf` is refused: its `.xbf` is its own file (a document opened from parts of the canonical rule is
written as its build's `.xbf` by the same call: "Two rules for a part's key"). Held by `tests/python/packages/libcad/test_libcad.py`
and `scripts/test/test-libcad.sh` (the module's, by `tools/xbfs.mjs`, against the library's and `cad export`'s): of
a STEP cad wrote, byte for byte `cad export`'s; of one another program wrote, of nested assemblies placed by rotations,
the same parts, names, colours, materials, tree and keys, read back by the core and by `document.Loaded`, its
placements within 1e-14 of cad's. Those are the file's own, which cad's Python works out again through each
parent's inverse (numpy's, by LAPACK), so their last bits differ; a STEP cad wrote places by translations, where both
are exact. It links no toolkit the core did not: BinXCAF's storage drivers were already in.

Bad input is refused in one line, or traps (below, "Damaged files"). A STEP past 640 MB is refused before it is read,
since its read takes about five times its size and a module holds at most 4 GiB; one that runs the module out of
memory regardless traps. Measured in a Chromium Worker: the robot (24 MB) opens in 5 s at 124 MB of memory; padded to
250 MB, in 12 s at 1.16 GB; to 500 MB, in 21 s at 2.3 GB; at 900 MB it ran the module out of memory (now refused
before). The reader's working memory is let go when the document is open: meshing every part of the robot after it
grew nothing. A WebAssembly memory never shrinks, and a document's bytes may be anyone's, so a worker reads each
document in an instance of its own, made from the compiled module when it opens and let go, memory and all, when it
closes.

## A DXF

`cad_open_dxf` (a worker's `open` with `format: "dxf"`; `cad._libcad.open(data, format="dxf")`) reads a DXF, ASCII or
binary, and draws its modelspace when it opens; `cad_drawing` answers the drawing, JSON: schema 4, which
`include/libcad.h` defines whole. cad's stills of a DXF draw it, read in the process that draws them (`serve.py`'s
`_read_drawing`); the viewer's DXF pane draws it in the page: the file's bytes, read as a kernel document's are, opened
in an instance of their own and let go once the drawing is in hand (`@cad/core`'s `lib/drawing2d/drawingDocument.js`;
the server's `drawing` route, cad's `drawing_payload` through ezdxf, schema 3, is gone). cad's test of this reader
holds each curve to ezdxf's own path of it on drawings it writes (`tests/python/packages/cad/engine/test_dxf_reader_parity.py`;
it held the core to the pane's ezdxf payload too, until the pane drew by the core). OCCT has no DXF reader: the parser is the core's (`src/dxf/dxf_read.cpp`), OCCT makes a
B-spline's Bézier pieces (`Geom_BSplineCurve`, `GeomConvert_BSplineCurveToBezierCurve`, of toolkits linked already),
and the rest is plain code, about 4,300 lines.

| | Drawn | Counted in `skipped`, not drawn | Refused |
|---|---|---|---|
| Curves | LINE, CIRCLE, ARC, ELLIPSE, LWPOLYLINE and POLYLINE (bulges, widths filled), SPLINE (control points; fit points, as CAD programs make the curve), HELIX, RAY and XLINE (a finite length, as ezdxf), POINT (a dot; not on Defpoints), SOLID, TRACE | | |
| Fills | HATCH solid, pattern (its own pattern lines, clipped even-odd, dashed) and gradient (flat), boundary paths of polylines and edges | WIPEOUT, MPOLYGON | a pattern of more than 2 000 000 lines |
| Blocks | INSERT: nesting (16 deep), scales, mirroring, MINSERT grids, attributes, XCLIP boundaries (strokes and fills cut to them, the frame by `$XCLIPFRAME`); ACAD_TABLE by its block | a missing block, an external reference, an inverted XCLIP, a string an XCLIP boundary cuts | more than 1 000 000 entities placed |
| Annotation | DIMENSION by its block; LEADER and its arrowhead; MULTILEADER (its leader lines, doglegs, arrowheads, text or block) | | |
| Text | TEXT, ATTRIB (ATTDEF's tag in the modelspace): alignments, fit, width factor, oblique, mirroring, `%%` codes; MTEXT: wrapping, attachment, direction, spacing, `\P \H \W \Q \C \c \f \L \O \K \S \p`, `\U+` | MTEXT columns (one column), a background fill, text out of the drawing's plane | |
| 3D | 3D lines and polylines, 3DFACE, MESH, polyface and polygon meshes, seen from above; any OCS | 3DSOLID, REGION, BODY, SURFACE | |
| Pens | layers off and frozen (not drawn), ACI, true colours, BYLAYER, BYBLOCK, linetypes (dashes, `$LTSCALE` and the entity's), units (`$INSUNITS`) | complex linetypes (dashes alone) | |
| The file | R12 to R2018, ASCII (any line ends) or binary; UTF-8, the Windows code pages of `$DWGCODEPAGE` | paper space; a code page with no table (932, 936, 949, 950) | a structure that does not read (no group code where one must be, a section cut short, no ENTITIES); a coordinate that is no finite number or past 1e12; more than 8 000 000 coordinates |

An entity whose codes do not read (a number that is no number) is skipped and counted by its kind; anything else not
drawn is counted by what it is. IMAGE draws its frame and counts its picture; OLE, SHAPE, TOLERANCE, underlays and proxy
entities are counted.

**Text** is laid out by metrics the core carries, never by a machine's fonts: each character's advance in DejaVu Sans
and DejaVu Sans Bold 2.37 (the font ezdxf falls back to, which OCCT embeds too) against its cap height, no kerning,
an unknown character a full em (`src/dxf/dxf_tables.inc`, made by `tools/dxf_tables.py` from the fonts' `hmtx`, with the
fonts' notice: the numbers are carried, no glyph is, so no font file ships). A string's `width` is what who draws it
stretches it to, in any face. Measured: where ezdxf measured in DejaVu Sans, every width is ezdxf's to the 4th decimal.

**Departs on purpose.** From ezdxf (the pane's former reader): BYBLOCK inside a dimension is the dimension's pen (AutoCAD's rule; ezdxf
drew it in the default pen); bold is measured bold; an MTEXT of no column width never wraps (ezdxf wrapped at its
estimate of a width); a stacked fraction at 70 % of the height; TEXT's oblique angle is drawn; an underline ends with
its word; a non-cubic B-spline is drawn exactly; a polyline's widths are a band per segment, unmitred; units have
exact factors; no random jiggle of pattern lines; an image's frame, without its file's name; a string an XCLIP
boundary cuts is left out (ezdxf outlined its glyphs to clip them). From the stills' earlier reader (cad's own, which
this one replaced): linetypes are dashed, MTEXT wraps and keeps its formatting, backward and upside-down text is
mirrored, MULTILEADER, LEADER arrowheads, pattern lines, 3D faces, rays, points and binary DXF are drawn, an MTEXT's
rotation is degrees.

Measured on cad's sample drawings, the DXF tests' fixtures and five public samples (28 drawings): the module's drawing
is the native library's byte for byte; against ezdxf's payload, by entity, every stroke and fill within 1e-3 of the
drawing's size but where the departures above apply, and every string where ezdxf placed it within 0.25 of a cap
height. A 1 MB plan draws in 66 ms natively (ezdxf's 520 ms) and 215 ms in the module.

The module grew by 260 655 bytes raw (13 318 361 to 13 579 016), 99 563 gzip -9 (4 213 481 to 4 313 044) and
70 616 brotli 11 (3 033 687 to 3 104 303); the library by 397 312 bytes (29 965 904 to 30 363 216, Linux x86-64).

## Memory

What follows is the module's: the native library has the system's allocator and no budget (`cad_set_memory_budget`
does nothing there, and `cad_memory` answers zeros), as cad's engine natively opens what its machine's memory holds.

An instance holds a memory budget: the most heap everything it holds may take at once, counted at each allocation's
usable size as blocks are made and freed (`src/base/allocation.cpp`), not one allocation at a time. Two numbers set it,
and the smaller is in effect:

- **The host's**, given once after the instance is made: `cad_set_memory_budget(bytes)` (`include/libcad.h`, a u64;
  0 or never called for none). The page gives each instance a quarter of the device's memory, between 256 MB and
  3 GB (3 GB on a desktop that says 8 GB, which may have more); where the device says nothing, 512 MB on a phone or
  tablet and 3 GB on a desktop (`@cad/core`'s `viewCoreBudget`).
- **The read's**, from its input's size: **256 MiB plus 24 times an `.xbf`'s size, 16 times a STEP's, or 32 times a
  DXF's**, so a small file never has the host's whole. Calibrated on every honest file measured, each read whole (open, every part's
  mesh, table and measure, every export): the 27 small ones (the 13 `.xbf` and 14 STEPs of cad's samples, up
  to 0.9 MB) peak at 13 MB or less, under a twentieth of the floor; the robot's `.xbf` (9.7 MB) peaks at 128 MB, 13.2
  times its size, against a budget of 490 MB; its STEP (23 MB) at 170 MB, 7.4 times, against 622 MB; a 500 MB STEP
  at 4.6 times (2.3 GB, measured in a Chromium Worker). None of these is refused. A DXF's read holds its tags and
  its drawing at once: measured, 3.5 to 47 times its size (the most where its blocks draw a drawing seven times the
  file's size), a 9 MB drawing at 152 MB; what it may draw is bounded besides (8 000 000 coordinates), so no honest
  drawing nears its budget.

Past the budget, the allocation throws (never answers NULL: OCCT's STEP lexer, in C, writes through a NULL, which in
WebAssembly lands in the module's own memory), and the call is refused in one line starting **`out of budget:`**, a
fixed first word no other refusal starts with, so the host can say the document is too large for this device; the
instance stays usable (measured: the robot refused at 20, 40 and 64 MB, then another `.xbf` and a STEP opened and
meshed in the same instance). Where the refusal meets code that may not throw, the module traps, contained to the
instance. What a refusal's unwinding allocates passes the budget by at most 16 MiB, and the exception object itself
always. `cad_memory` answers the budget, the live and the peak bytes.

The host's number bounds the instance's linear memory itself, not only its live bytes: the heap grows only
through `sbrk`, which refuses past it (`src/base/allocation.cpp`), so what fragmentation leaves free between blocks counts
too. Only a refusal's unwinding, and the exception it throws, may take up to 16 MiB more. The read's own budget
(above) bounds live bytes alone. Measured: `big1600.step`, a 70 MB STEP of 1600 parts, at 512 MB stays at 507 MB of
memory (before this bound, 678 MB).

A call refused for the budget first lets go of what every part holds that can be made again (its mesh buffer and
its topology: the host keeps what it was given) and runs once more (`let_go`, `src/occt/abi.cpp`), so it is refused
only where what it needs itself does not fit. An export holds every part's mesh at once. Measured on the robot's
`.xbf`: at 100 MB its 249 parts mesh and table, its structure answers and its STL is written, while its GLB and 3MF
do not fit; at 512 MB everything does. `big1600.step` at 512 MB opens, meshes every part and writes its GLB, STL and
3MF; its STEP export does not fit (it does at 1 GB, in 10 s).

**What a read needs, for a host deciding before it reads.** An instance's memory after a STEP's open is the module's
16 MB plus 4.7 to 5.3 times the file's size (the robot's 4.7, a 70 MB STEP's 5.3); after an `.xbf`'s, 16 MB plus 4.0
to 5.3 times. **A STEP for which 16 MB plus 4.5 times its size passes the budget cannot be opened, nor an `.xbf` for
which 16 MB plus 4 times its size does**; one under that may still not be (up to about 5.3 times). These never refuse
a file that would have fit; a factor of 7 would refuse the robot's STEP at budgets it opens in. Meshing everything
after the open needs little more once held meshes are let go; an export needs every mesh at once.

What opens, by the budget (16 MB plus 5.3 times the file; a STEP is refused past 640 MB in any case, and a module
holds 4 GiB at most). Measured at its edge: `big1600.step` (70 MB) is refused at 360 MB and opens at 400 MB:

| Host budget | Largest STEP or `.xbf` that opens |
|---|---|
| 512 MB | about 93 MB |
| 1 GB | about 190 MB |
| 2 GB | about 383 MB |
| 3 GB | about 576 MB |

The engine, natively, opens what its machine's memory holds; past these the page cannot.

An `.xbf` is read where it lies in the module's memory, held once. A WebAssembly memory never shrinks, so an
instance's memory is its largest read's; the robot's `.xbf` leaves it at 150 MB, its STEP at 251 MB.

## Damaged files

The page has no engine to fall back on, so what cad's engine opens, the core opens: a file is refused only where the
engine, given the same bytes, also fails, hangs, crashes or serves garbage. Everything else OCCT reads as it reads
it, and what a damaged file costs is held by isolation (one document an instance), the memory budget and the page's
deadlines. Each rule, with what the engine does on what triggers it:

| The core refuses | Where | The engine, on the same bytes |
|---|---|---|
| No BinOcaf magic or byte order; a header's offsets, or the root label's end, past the file | `refuse_unwhole` | the same check (`document._whole`): refuses |
| A header whose info and comment strings leave OCCT's reader short of the data's end at no section's start (it then loops for ever), or run past the file | `refuse_unwhole` | hangs (past 150 s, measured); throws, and refuses |
| A part whose whole box is no finite number, before BRepMesh meshes it | `refuse_unbounded`, `src/occt/mesh.cpp` | is killed for memory after 35 s (measured) |
| A STEP whose transfer makes a part whose box is no finite number within 1000 km | `refuse_insane`, `src/occt/document.cpp` | serves boxes of 1e100 mm (garbage, which the acceptance parity counts as such) |
| A material record that `material_from_json` cannot rebuild: no object, a type none of its classes, no `material` or `pbr`, a field named by no identifier, a range without `min` or `max` | `refuse_unreadable_material`, `src/occt/document.cpp` | refuses, in 0.2 s (the core, before: meshed 10 s to 264 MB, then refused for the budget) |
| A placement that is no finite number | `read_document` | serves it as NaN, which no JSON holds |

The bar of 1000 km (`SANE`, `src/occt/document.cpp`): past about 4.5e8 mm a double's spacing passes OCCT's own confusion
tolerance (1e-7 mm), so no geometry there meets the tolerances OCCT's algorithms assume; no honest part measured comes
near (the largest spans 2 m). A STEP past 640 MB is refused too, for capacity, not damage: its read would pass a
module's 4 GiB ("Memory"). A measure that is no finite number is written `null`, and a build closure that no longer
reads as one is none, as the engine serves it.

Rules this replaces, because the engine opened what they refused: an entity of a STEP that OCCT read with an error
(the NIST PMI sample `nist_stc_07` and six of eight one-character variants of a gusset plate, which the engine opens
into the same solid); a walk of every label's and attribute's size in an `.xbf` (33 of 720 damaged files the engine
opened whole); a part whose curves, surfaces or vertices evaluate to NaN, or whose range goes more than once around a
periodic curve (25 of 720, which the engine measured and, of 22 tried, meshed in 19); an `.xbf` with bytes after
its tree. What those cost now, on the files that the engine cannot survive either: a hang the page's deadline stops
(a NaN pcurve, a NaN vertex, a NaN axis, 2 pi read as 32 pi: the engine hangs on each, past 111 s and 150 s), or a
trap.

What the core does not refuse, and the engine opens: a STEP whose entities OCCT reads with errors (a parameter that
is no number, a reference to the wrong kind of entity, a damaged PMI entity), judged instead by the parts its
transfer makes. One such file, an ellipse whose minor axis is no number, hangs the module's transfer in its wire
fixing (both builds, OCCT's checks on or off) where the engine's native one, the same OCCT 8.0.1, reads it in half a
second: the C maths libraries round apart near that degenerate ellipse. The page's deadline stops it.

What traps: OCCT's STEP transfer following a reference the damage left null (`MakePCurve` reading a representation's
items through a null handle: "memory access out of bounds"; a virtual call through one: "null function or function
signature mismatch"). OCCT's checks are range checks; a handle's `->` checks nothing. The engine segfaults on the same
files (8 of 8 sampled, exit 139). A trap costs the instance and every document it holds: its memory may be half
written, so nothing more may be asked of it. Each document has an instance of its own, so a trap loses that document
and nothing else (the page refuses it from then on: "In the page"), and an instance costs about 4 ms and 16 MB to
make from the compiled module.

A DXF is read by the core's own parser, which reaches OCCT for a B-spline's pieces alone: what does not read as a DXF
is refused in one line (`src/dxf/dxf_read.cpp`), an entity whose codes do not read is skipped and counted, a coordinate
that is no finite number or past 1e12 is refused, and so is a drawing that would draw past its bounds (entities placed,
coordinates, a hatch's lines), before it is grown into. ezdxf, the pane's reader, recovers more damage than this
reader opens (a refusal here where it drew a guess), and on one coordinate of 1e308 grew past 3 GB.

Two checks run in CI (`scripts/test/test-libcad.sh`), the second for drawings too:

- **The acceptance parity** (`tools/accept.py`, `tools/accept.mjs`): every fixture, a plain OCCT XCAF document with
  standard attributes cad never writes, eight one-character variants of each STEP and an `.xbf` with bytes after its
  tree, each read by the engine and the core; and an `.xbf` cad 0.8.0 wrote (`xbf/8`, `--refuse`), which both must
  refuse in the same words. Where the engine opens a
  file with every part's box finite and within 1000 km, the core must open it with the same parts, names and keys,
  each box within 1e-6 of its size and each volume within 1e-6. In CI: every fixture (cad's sample parts among
  them) and their variants, all agree. Run by hand on a wider
  corpus (2274 files: 834 of this project's models and builds, 16 `.xbf` written by four published releases among
  them, 111 STEPs with 33 of NIST's PMI samples, a 70 MB STEP of 1600 parts and its `.xbf`; and 1440 damaged `.xbf`,
  the damaged files' mutations below): no false refusal. Where they disagree, the core opens what the engine does not
  (6 damaged `.xbf` the engine refuses or crashes on; a damaged STEP whose part the engine's read leaves empty), and
  on 2 damaged `.xbf` a part's key differs: their shapes read from bytes the damage left undefined, which the native
  build (the engine's) and the module read apart.
- **The damaged files** (`tools/mutate.mjs`): seeded mutations of every fixture's `.xbf` and STEP (bits flipped,
  the file cut short, 32-bit fields made huge, a STEP's numbers changed), each read whole by a fresh instance: 120
  each of the fixtures made for the core under seeds 1 and 7, 60 each of cad's sample parts (a radial engine
  cylinder, a gusset plate, a flywheel, a keyed hub, a pulley, a hinged box) under seeds 3 and 11. Every read is
  opened, refused, trapped or stopped at 10 s; never an answer that is no JSON, a module past 320 MiB (the floor of
  the budget, its unwinding's reserve and the module's own 16 MiB) or a crashed thread; and no more of the reads trap
  or stop than the runner's ceilings allow (`MOST_*` and `SAMPLE_*`). **The ceilings detect a regression on this
  corpus, and nothing more: they are no bound on what another file does** (on other fixtures and seeds the rates
  were higher). A ceiling falls when the reader improves, and is measured again when the fixtures' bytes change: a
  mutation is placed by its file's length, so an `.xbf` of another length is another sample of damage under the same
  seeds. An `.xbf`'s length moves with its build record, and, four bytes at a time, with the text the record holds:
  the Python's version and the release's. The STEPs and the drawings hold neither.

  Measured, the STEPs, again since a model of one part is written as one product with no assembly holding it (eight
  of the thirteen fixtures' STEPs are 1.5 to 1.8 KB shorter for it): the core's fixtures (1680 reads) 555 open, 736
  refused, 388 trap (23 %), 1 stops; the sample parts (720) 237 open, 261 refused, 221 trap (31 %), 1 stops. The
  reader is unchanged: the same module read the earlier bytes 591 open, 733 refused, 356 trap of 1680, and 268, 255,
  196 and 1 stop of 720, as it had; a STEP's trap ceiling holds what was measured and two reads more (390 of 1680, 223
  of 720). The `.xbf`, measured again when the build record came
  to name the bytes of a model's source (the reader unchanged: the same module read the earlier sample 383 open,
  1282 refused, 5 trap and 10 stop of 1680, 8 in another run, and 174, 529, 5 and 12 of 720), on three samples: the
  fixtures as this release builds them on Python 3.13.18, and with the record's texts as Python 3.14 and as the next
  release write them:

  | `.xbf` | open | refused | trap | stop |
  |---|---|---|---|---|
  | The core's fixtures (1680 reads), 0.11.21 on Python 3.13.18 | 380 | 1286 | 5 | 9 |
  | ... on Python 3.14.6 | 392 | 1270 | 8 | 10 |
  | ... 0.12.0 on Python 3.14.6 | 392 | 1278 | 6 | 4 |
  | The sample parts (720 reads), 0.11.21 on Python 3.13.18 | 175 | 524 | 3 | 18 |
  | ... on Python 3.14.6 | 170 | 528 | 3 | 19 |
  | ... 0.12.0 on Python 3.14.6 | 189 | 517 | 2 | 12 |

  Each count was the same in every run (five of the first sample, three and two of the others) on an idle machine. A
  trap ceiling holds the most of the three samples and two reads more (10 of 1680; the sample parts' stays the 7 of
  720 it was); a stop ceiling, the most, the reads near the deadline (below) and two more (15 of 1680, 25 of 720). The
  stops are a 32-bit field made huge, but one in each sample (a flipped bit). One of a file's four fields alone stops
  its read (of 26 reads tried, exactly one field in 23), and it lies in the geometry, from a twentieth to a little
  past half of the way into the file, never in the build record (of 109 mutations that touch the record, none stops or
  traps): where it takes the high half of a coordinate or an angle (2 pi, 35.0), that is no number from then on. The
  deadline finds the read meshing the part (five in six), opening the document or reading a part's elements. Three in
  four never end (still running at 40 s); the rest end in 10 to 32 s, most of them refused for the memory budget. **A
  stop is the 10 s deadline's, so the count moves with the machine**: a damaged part meshed until its budget refuses
  it or the mesher traps, or exported, ends in 3 to 9.5 s where this was measured (three reads of the 1680, four of
  the 720; one of them ends in 8.6 to 9.5 s, and ran past the deadline in one run), and a machine that much slower
  stops it, which the stop ceilings hold; a faster one stops fewer, and none of the reads that ended within 40 s
  trapped. The traps are where the engine segfaults; of the earlier sample's stops, the engine hung, segfaulted or ran
  out of memory on every one tried but two it read in 17 and 23 s.
  The drawings (`tools/dxf_fixtures.py`: ten, one per family of what a DXF
  holds, binary and R12 among them), under seeds 1 and 7, their numbers changed as a STEP's are (2400 reads): 270
  open, 2130 refused, none traps or stops (`MOST_*_DXF` are 0). Most damage here breaks a group code, which refuses
  the file.

OCCT is built with its range and null checks on (`scripts/occt.sh`).

## In the page

`hosts/web/worker.js` runs a module in a Worker (`hosts/web/libcad.js`: the loader and the few WASI calls it
imports). The page compiles the module once and hands it to each worker. Bad input is refused before it reaches the
module: a part or an ordinal that is no 32-bit whole number, a kind that is no face, edge or vertex, a document past
4 GiB; the core refuses an ordinal or a part out of range, and an `.xbf` OCCT cannot read, in one line. A worker
holds one document, in its own instance: a call the module traps on (OCCT reading out of bounds) costs that document
alone, whose instance is never entered again, and the page's client refuses the document from then on without
opening it again or asking twice (`packages/core`'s `lib/xbf/libcad.js` says the policy, and its deadlines for a
worker that stops answering).

The module uses WebAssembly's exceptions in their first, widely supported encoding (not exnref), bulk memory,
sign extension, non-trapping float-to-int conversion and JavaScript's BigInt for 64-bit integers, and nothing newer:
no SIMD, no threads, no reference types. The floor is set by the exceptions: Chrome and Edge 95, Firefox 100, Safari
15.2 (iOS 15.2); the other features are older in each (Chrome 85, Firefox 79, Safari 15). The host's Worker is an ES
module, which Firefox runs from 114, so a page that starts it as `worker.js` does needs Firefox 114. Node 22 runs the
checks. Against the exnref encoding the legacy one is 6 % smaller (12.0 MB against 12.8 MB raw, 2.87 against
2.96 MB brotli, measured on an earlier build) and ran the robot as fast (open, mesh, tables and picks within the noise of three runs).

## The native library and `cad._libcad`

`scripts/occt-native.sh` builds OCCT natively with the module's configuration (`scripts/occt-config.sh`: the same
toolkits, OCCT's checks on, no signal conversion), as static libraries of position-independent code with every symbol
hidden, floating-point contraction off and no window system (no X11, OpenGL, GLES or Direct3D). `scripts/library.sh`
links the core's sources into one shared library that exports the ABI's 39 functions alone
(`CAD_API`, and each platform's linker list): OCCT, the C++ runtime (linked statically) and everything else are local
to it, so it lives in a process that loads another OCCT, as cad's engine does. On Linux it needs only the C library,
its maths library and zlib (with zlib compiled in, as every published wheel's is, not zlib: "The wheels"). Measured
on Linux x86-64 (GCC 13): OCCT's native build takes about 20 minutes on four cores, the library's link under a
minute; the library is 29.9 MB stripped, and `nm -D` lists the 39 `cad_*`
functions and no other.

The ABI's lengths are 32 bits, so an input past 4 GiB is refused before it is given (`cad._libcad.open`, the page's
host), and an answer past 4 GiB in one line rather than its length wrapped; so are a GLB, a 3MF's zip (no ZIP64) and
a mesh's XBM2 arrays past the 32-bit lengths their formats write, and an STL past 2^32 triangles (`size32`,
`src/occt/core.hpp`).

The library is called from several threads at once (ctypes lets go of the GIL), so the ABI's state is per thread or
per document (`src/occt/abi.cpp`): `cad_last_error` is the calling thread's last refusal's (only a refused call sets
it, so a close a finalizer runs between a refusal and its read, or a call that succeeds, loses nothing); each document has a lock, so calls on
different documents run at once and calls on one take turns; a read and a STEP written also take one lock for the
process, since OCCT's translator parameters (`Interface_Static`), its STEP controller and a failed read's kept
objects are the process's, and so does a document opened from parts, which is made of shapes other documents hold. A
part's geometry has a lock of its own, taken after its document's by a call that reads or makes its topology or its
mesh, so calls on two documents that hold one part take turns on it; the parts kept have one lock, held only while
the table of them is read or changed. Only the parts kept and the module's memory budget are process-wide, and a module has no threads.

A still (`cad_render`) opens no document and takes no lock: stills are drawn at once from any threads. Natively it
draws with threads of its own besides (the scene's `threads`, one a processor by default), each drawing whole bands of
rows from the top: every step of a still is a pixel's own, each band draws its rows' pixels as one thread would, and
what the bands share (the environment's baked light, the shadow map) is made once and the same whoever makes it, so a
still is the same bytes at any number of threads (`test_a_still_is_the_same_bytes_at_any_number_of_threads`). The
module draws with one. What a process made of an environment -- its cube map and each specular texel baked -- it
answers as bytes (the `"environment"` format) that another reads back in place of the image (the light's `"kept"`),
drawing the same pictures with nothing decoded or baked again
(`test_the_environment_kept_draws_what_its_image_drew`); cad keeps them in its cache folder. What the renderer keeps
from one still for the next -- the last environments, the shadow map, and the asking thread's samples (8 bytes a
sample) -- the `"release"` format gives back, drawing nothing; the next still makes them again, or reads its environment
back, and draws the same bytes (`test_what_is_kept_between_stills_released_draws_the_same_again`). A part's mesh is meshed in parallel natively too (OCCT's `InParallel`, the same triangles in
the same order), and one face at a time in the module.

What a module traps on ("Damaged files": OCCT following a reference the damage left null) ends the process natively,
as the same OCCT ends cad's engine on such files (measured on the solid fixture's `.xbf`, one byte flipped at 40 places:
30 open and 8 are refused, one segfaults, one is refused and then aborts the process). A host reads a file it does not
trust in a process of its own; a module's instance is that isolation in the page.

The Python package (`cad/_libcad`) loads it with ctypes: no extension module, so a wheel is `py3-none-<platform>`.
Bytes in, bytes out:

```python
cad._libcad.occt_version(), cad._libcad.ABI   # "8.0.1", 4: the OCCT the library was built on, the ABI it speaks
cad._libcad.SOURCES          # in a wheel, the digest of the core's sources its library and module were built from
cad._libcad.library()        # the native library's path, None in a checkout before scripts/library.sh
doc = cad._libcad.open(data, format="xbf" | "step", stem="")      # raises cad._libcad.Refused(the core's line)
part = cad._libcad.open_shape(doc.shape_bytes(i))   # one part's shape bytes by themselves: part 0, no structure, no export
doc.structure(); doc.shape_bytes(i); doc.mesh(i); doc.unmeshed(i); doc.fact(i, "face" | "edge" | "vertex", ordinal)
doc.mesh_within(i, tolerance=0.02, angle=None)   # a part meshed at an export's own tolerance and angle, never kept
doc.elements(i); doc.measure(i); doc.export("step" | "stl" | "3mf" | "glb"); doc.close()   # or with
doc.xbf(release="")       # an opened STEP's .xbf, as `cad export FILE.step OUT.xbf` writes it
cad._libcad.render(scene, payloads)   # a still: the scene's JSON and its payloads end to end (include/libcad.h, cad_render)
key = cad._libcad.part_give(written)  # a part's shape as its maker wrote it, kept by the library: its geometry key
cad._libcad.parts_lacking(keys)       # which of these keys name no part kept, in the order given
cad._libcad.parts_keep(keys)          # every other part kept is let go: how many (one an open document holds lives with it)
key = cad._libcad.part_give(any, canonical=True)   # by the canonical rule: any shape bytes of the part, its canonical key;
cad._libcad.parts_lacking(keys, canonical=True)    # that rule's parts are kept apart, and asked for and let go
cad._libcad.parts_keep(keys, canonical=True)       # by their own lists ("Two rules for a part's key")
doc = cad._libcad.open_parts(description)   # a document of what document.describe says of a tree and the parts given
cad._libcad.canonical(written)        # the canonical form of a part's shape bytes ("The canonical form")
```

cad's wheel for one platform is built by `scripts/release/wheel_contents.py build OUT [--library FILE] [--platform
TAG]`, at the repository's root: `packages/cad` staged, and into the copy's `src/cad/_libcad/` the library (`FILE`,
else the one `dist/` holds for this system), OCCT's licence texts and the notice (`licenses/`) and the sources'
digest (`SOURCES`), then the wheel built and tagged `py3-none-TAG`, else this machine's platform: a Linux wheel to
publish names the manylinux tag its library was built for ("The wheels", below). cad's `setup.py` refuses a wheel
without one library, in one line.

The page's module ships once, with the page: the viewer's build writes it beside its page
(`apps/web/scripts/libcadAssets.mjs`: `libcad/`, a manifest naming the module `libcad.<the first 16 hex digits of
its SHA-256>.wasm`, the module under that name, the notice and the licence texts), from `dist/libcad.wasm`, which
`scripts/core.sh` builds; cad's wheel carries that build (`cad/_static/viewer/libcad/`) and its server serves the
page's `/libcad/` from it.

## The wheels

cad publishes a wheel for five targets, each with this package's library for it and the module, built and held by
`.github/workflows/wheels.yml` ([Testing](../../docs/contributing/testing.md#cads-wheels)) and by Publish Release
([Releases](../../docs/contributing/releases.md#the-core-in-cads-wheels)); there is no wheel for any other platform:

| Target | Built on | Toolchain | Tag |
|---|---|---|---|
| Linux x86_64, aarch64 | `ubuntu-latest`, `ubuntu-24.04-arm` | the `manylinux_2_28` image's GCC (its gcc-toolset), `-static-libstdc++ -static-libgcc` | `manylinux_2_28_<arch>`, which `auditwheel show` agrees with |
| macOS arm64, x86_64 | `macos-15`, `macos-15-intel` | Apple's Clang, for macOS 11.0 (`MACOS_DEPLOYMENT_TARGET`), the system's libc++; the dylib ad-hoc signed | `macosx_11_0_<arch>` |
| Windows amd64 | `windows-2025` | MSYS2's MinGW-w64 GCC (UCRT64), every runtime static (`-static`) | `win_amd64` |

zlib (madler/zlib, the tag Emscripten's port is) is compiled into each library, so a Linux library needs the C
library, its maths library, and on glibc 2.28 `libpthread` and `libdl`; a macOS one `libSystem` and `libc++`; a
Windows one Windows' own DLLs alone (the UCRT among them), no C++ or GCC runtime. Windows is built with MinGW-w64
rather than MSVC because the build scripts are one implementation for every target: the same GCC flags as Linux
(`-ffp-contract=off`, hidden visibility, the export list), `OCCT_STATIC_BUILD` in both OCCT's build and the
library's, and static runtimes by GCC's own flags. Apple's libc++ has the double's `std::to_chars` from macOS 13.3
only, so on Apple a number's JSON text is made from the C library to the same digits (`src/base/json.hpp`).

Every number the core reads from text or writes as text is the C locale's, whatever locale the host process set
(`src/base/numbers.hpp`; under a decimal-comma `LC_NUMERIC`, `strtod` and `printf` read and write a comma): read by
`strtod_l` in the C locale on Linux and macOS, `_strtod_l` on Windows and musl's `strtod` in the module; written by
`std::to_chars` with a format and a precision (printf's conversion in the C locale, by the standard's definition) but
on macOS, by `snprintf_l` in the C locale. Character classes are ASCII's, and the streams and patterns the core makes
are in the classic C++ locale. Measured: 10 million texts read and values printed under `de_DE` against glibc's in
the C locale (subnormals, powers of two, halfway points, 800-digit inputs, hexadecimal), every one the same; every
fixture's every answer under `de_DE` the same bytes as in the C locale (the package's unit tests hold it where a
decimal-comma locale can be set or made).

Each wheel is installed into a fresh environment of the platform's Python and this package's unit tests run on the
library it installed, on fixtures Linux's engine made; then every fixture's answers are held to Linux x86_64's
by the modules' bars (`tools/compare.py`; a STEP's with `--libm`), but that another platform's STEP export may
differ in a number's last bits (`tools/wheelcheck.py`'s `STEP_APART`: the same text, every number within 1e-12 of
Linux's, relative to the larger and 1). Measured on the 13 fixtures, each as `.xbf` and STEP (26 documents), for
OCCT 8.0.1 (the largest difference relative to the larger number and 1, or to a part's size for a mesh's):

| Target | The core in the wheel | Library | Against Linux x86_64 | OCCT built cold |
|---|---|---|---|---|
| Linux x86_64 | 16.1 MB | 28.9 MB, glibc 2.27 | the reference | 20 min |
| Linux aarch64 | 15.4 MB | 27.4 MB, glibc 2.27 | identical: every answer, export and mesh | 21 min |
| macOS arm64 | 10.8 MB | 16.1 MB | 8.3e-9 (a face's box, which OCCT widens by its tolerance); 3 STEP parts' shape bytes and 26 meshes' triangles apart; every STEP export identical | 18 min |
| macOS x86_64 | 11.4 MB | 16.4 MB | 8.3e-9; 2 STEP parts' shape bytes and 28 meshes' triangles apart; 4 STEP exports with numbers 8.9e-16 apart (a coordinate of 1e-14 mm) | 30 min |
| Windows amd64 | 16.7 MB | 30.0 MB | 2.2e-9; 3 STEP parts' shape bytes and 19 meshes' triangles apart; every STEP export identical | 36 min |

Structure, keys, names and element counts are equal everywhere. Cached, a target's library is linked in a minute
or two, and the whole run takes about seven minutes.


## What the core links

The core's code and these toolkits of OCCT 8.0.1 (`scripts/occt-config.sh`, every build's), linked statically, so
only what the core's calls reach is in the module or the library. No visualization: the document is read by a plain application with BinXCAF's drivers (`src/occt/document.cpp`),
since `XCAFApp_Application` registers a presentation driver that links AIS, PrsDim, HLR and fonts (2.8 MB).

| Toolkit | For |
|---|---|
| TKernel, TKMath | Handles, collections, strings, exceptions; geometry's math |
| TKG2d, TKG3d, TKGeomBase | Curves and surfaces, their adaptors, projection and approximation |
| TKBRep | The B-rep, and its binary form (BinTools): a part's shape bytes and key |
| TKGeomAlgo, TKTopAlgo | Boxes, areas, volumes and centroids (BRepGProp), the face check, edge regularity, classification |
| TKMesh | BRepMesh: a part's mesh |
| TKBO | One class, the 2D face classifier the naming driver reaches |
| TKCDF, TKLCAF, TKCAF, TKBinL, TKBin | OCAF's document, labels, attributes and named shapes, and their binary drivers (reading, and writing a STEP's `.xbf`) |
| TKXCAF, TKBinXCAF, TKService | XCAF's shapes, colours, materials and visual materials, and reading them from an `.xbf` (TKService: the two classes a visual material holds) |
| TKShHealing | The wire analysis BRepMesh asks for, and the STEP writer's shape processing |
| TKXSBase, TKDESTEP | OCCT's STEP reader and writer |

The module is 13.3 MB raw (13 311 408 bytes), 4.21 MB gzip -9 and 3.03 MB brotli 11 (`bench/sizes.mjs`), OCCT's
checks included. STEP is half of it: a build without TKDESTEP and TKXSBase was 6.8 MB raw and 2.01 MB brotli, so
reading and writing STEP costs a page about 1 MB more to download. Measured in headless Chromium from a local server
(no network cost), a small `.xbf` in the viewer, median of three: the module ready 724 ms after navigation and the
first picture at 1109 ms on a cold visit, against 680 and 1133 ms with the build without STEP; on a second visit the
picture comes from the browser's store at 845 ms, before the module is ready, against 840 ms.

## Layout

| Path | What |
|---|---|
| `VERSION` | OCCT's release the core is built on (`scripts/version.sh`) |
| `include/libcad.h` | The C ABI |
| `src/` | The core; `src/mesh/`, what has no kernel in it: the mesh writers, and a mesh file's readers |
| `scripts/occt-config.sh` | OCCT's configuration and the toolkits the core links, for every build; the commits OCCT and zlib are built from |
| `scripts/fetch.sh` | OCCT or zlib cloned at the commit `occt-config.sh` pins |
| `scripts/sources.py` | The digest of the sources the binaries are built from, which cad's wheel carries (`cad._libcad.SOURCES`) |
| `scripts/occt.sh`, `scripts/core.sh` | OCCT for WebAssembly; the core linked into `dist/libcad.wasm` |
| `scripts/wasm.sh`, `scripts/wasm-key.sh` | The module in one command, OCCT for WebAssembly kept, and found on a release, by its key; the key |
| `scripts/occt-native.sh`, `scripts/library.sh` | OCCT natively, static; the core linked into `dist/libcad.so` (`.dylib`, `libcad.dll`) |
| `hosts/web/` | Loading a module in a page, and the Worker that runs it |
| `hosts/node/` | The same loader reading the module from a file, for the checks |
| `tools/` | The core on the kernel cad's wheel carries (`native.sh`, the engine's parity bridge), what each build answers (`smoke.py` native, with `--parts` each document opened from the description and parts `describe.py` wrote of its build; `dump.mjs` the module under Node, `drawings.mjs` a DXF's drawing), the comparison (`compare.py`), the checks' fixture models (`fixtures/`, built by `fixtures.sh`) and drawings (`dxf_fixtures.py`), the DXF reader's carried tables (`dxf_tables.py`), a STEP's `.xbf` written by the module (`xbfs.mjs`), the module held to the canonical form's vectors (`canonical.mjs`), what CI holds of each platform's library and wheel (`wheelcheck.py`), profiling |
| `bench/` | Reference outputs from cad's engine, the browser benchmark, sizes; cad's Python mesh conversion (`meshes.py`); what a version of a model of many parts costs opened from parts (`parts.py`); what the canonical rule for a part's key costs beside the read-once rule (`rules.py`) |
| `licenses/` | OCCT's licence: the GNU LGPL 2.1 and the Open CASCADE exception, shipped beside every binary; and the notice that the module uses OCCT (`NOTICE.txt`), shipped beside the module |

## Building and checking

The module, in one command:

```bash
scripts/wasm.sh            # dist/libcad.wasm, linked and checked (tools/modules.mjs); a warm cache only links
```

It sets Emscripten up at the release `scripts/wasm-key.sh` names, then takes OCCT for WebAssembly by its key
(`scripts/wasm-key.sh`: that release, OCCT's tag, `occt.sh` and `occt-config.sh`; CI's cache is keyed by it too):
from its cache; else from the archive a release of this repository carries for the key (Publish Release attaches
`occt-wasm-<key>.tar.gz` and its `.sha256` to the release where the key changed), its SHA-256 checked; else, saying
why in one line, built with `occt.sh` and kept. Where Emscripten cannot download its zlib port, zlib is compiled from
a git checkout instead (`ZLIB_SRC`, below), said in one line. The cache is outside the checkout (`~/.cache/libcad`,
`~/Library/Caches/libcad` on macOS; `--cache DIR`); `--help` says the rest. Step by step, as CI runs them:

```bash
scripts/fetch.sh occt OCCT_SRC                           # OCCT at the commit occt-config.sh pins
scripts/occt.sh EMSDK_DIR OCCT_SRC BUILD_DIR OCCT_DIR    # Emscripten 7.0.1: 15 to 30 minutes on four cores
scripts/core.sh EMSDK_DIR OCCT_DIR                       # dist/libcad.wasm: about two minutes
scripts/occt-native.sh OCCT_SRC BUILD_DIR NATIVE_DIR     # about 20 minutes on four cores
scripts/library.sh NATIVE_DIR                            # dist/libcad.so: about a minute
python ../../scripts/release/wheel_contents.py build WHEELS  # WHEELS/cad-<VERSION>-py3-none-<platform>.whl
python tools/dxf_tables.py DejaVuSans.ttf DejaVuSans-Bold.ttf > src/dxf/dxf_tables.inc   # only where the tables change
tools/native.sh OCCT_DIR/include/opencascade WHEEL_LIBS OUT.so   # the core on the native kernel cad's wheel carries
../../scripts/test/test-libcad.sh dist/libcad.wasm OUT.so WHEELS/cad-*.whl
```

`occt-native.sh` takes the compiler from `CC` and `CXX`, the generator from `CMAKE_GENERATOR` (Ninja where it is
installed) and the jobs from `CMAKE_BUILD_PARALLEL_LEVEL`; `library.sh` the compilers from `CC` and `CXX`, and zlib
from `ZLIB_SRC` (`scripts/fetch.sh zlib ZLIB_SRC`, compiled in) or the system. On Windows both run in MSYS2's UCRT64
shell. Every build takes OCCT, and zlib where it compiles it in, at the commit `scripts/occt-config.sh` pins, and
refuses another checkout in one line: a tag moved upstream builds nothing.

`WHEEL_LIBS` is the folder of OCCT libraries in cad's environment (`cadquery_ocp_novtk.libs` under its
site-packages). `scripts/test/test-libcad.sh` builds the fixture models (`tools/fixtures/`: parameters, frames,
painted faces and materials; a mechanism with repeated parts; a single solid; a component of the kind a board's
footprint names; a part whose geometry lies 2.4 m from the origin; a bladed impeller) with this checkout's engine, exports each to STEP with it, then holds the native build to the engine
byte for byte for every `.xbf` and STEP (structure, shape bytes, meshes, tables, measures and the four exports)
and the module to the native build: its STEP export byte for byte, the rest within the parity bar
(`tools/compare.py`), since the two builds of OCCT differ in the last bits of their floats, so a mesh can hold the same
triangles in another order or, now and then, a node more or less inside a face. The bar: a position within 1e-6 of
its magnitude, at least 1e-5 mm (a float32's last bit is 1.2e-7 of a value, 1.5e-5 mm at 128 mm, so an absolute bar
would fail a large part's last bit); a normal within 1e-4 rad of the other's at the same node (2.1e-8 the worst
measured, the robot's included). Per face where the triangles are not the same bytes: its outline (edges used once)
the same, its area within 1e-5 of itself (1e-6 the worst measured), its triangle count within 1 % or two triangles,
every node matched by one of the other's but those the count lets differ, and its orientation: how many of its
triangles wind with its nodes' normals, the same within that count (a face turned over winds against them all, which
a part's volume would not show in an open shell). Per part, its nodes' bounds, and the volume they enclose (taken
about the part's middle) within 1e-5; an STL, 3MF or GLB parsed and held per mesh to its triangle count, bounds and
area. `compare.py --bars` holds the bar itself to the far fixture's mesh: a coordinate a last bit apart passes; a node
moved 0.01 mm, every normal set to (0, 0, 1) and a face turned over each fail. Measured: the module's faces on the
fixtures are the native build's exactly, and of the robot's 3137 faces 3136 are the engine's exactly and one holds
two triangles more inside the same outline, its area 1e-6 apart. A STEP read by the module is held across the C
maths libraries (`--libm`: a part's geometry moved a last bit counted, everything else held). The package is held as
it ships: cad's wheel with it inside installed into a fresh environment answers a document there; its unit tests
(`tests/python/packages/libcad/`: every call, refusals, the damaged files the core refuses before OCCT reads them,
threads each with its own document and on one, against one thread's answers) run on the library it installed; and that
library is held to the native build by the module's bars, its STEP export byte for byte. Measured on the 13 fixtures,
each as `.xbf` and as STEP: the package's library answers byte for byte what the engine and `tools/native.sh`'s build
answer, every part's files and the four exports, though its OCCT is built apart from the one in cad's wheel; the
module differs from it as from the native build (on 12 of the 13 `.xbf`, meshes and tables within the bars; of the
STEPs, 3 parts' shape bytes by a last bit, every STEP export identical). Last, the damaged files above. CI's
`libcad` job runs it, OCCT's WebAssembly build cached by its key (`scripts/wasm-key.sh`), on the
run's library for Linux x86_64, linked in the `manylinux_2_28` image as the published wheel's is
(`.github/actions/libcad-native`, which every workflow links the library with); a release's publish job runs it
again (without a wheel) on the module built from the release's tree, which every wheel of the release carries,
whether it came from the release's own Test run or was built there because an earlier run had tested the tree.

## Licence

The core's code and the Python package are MIT, as the repository. Every binary links OCCT 8.0.1, which is under the
GNU LGPL 2.1 with the Open CASCADE exception 1.0 (`MIT AND LGPL-2.1-only WITH OCCT-exception-1.0`, cad's
licence, since every wheel of cad carries them): whatever ships the module or the library also ships those two texts (`licenses/`, OCCT's own files at tag
`V8_0_1`) and a notice that it uses Open CASCADE Technology, and offers OCCT's source (tag `V8_0_1`, unchanged) with
the build scripts here, from where the binary is offered. They also link zlib (Emscripten's port in the module, the
system's or a checkout's in the library, for the 3MF's deflate and inflate), under the zlib licence, which asks
nothing of a binary. No script changes OCCT's source. `scripts/core.sh` and `scripts/library.sh` put the texts beside their
output in `dist/`; cad's wheel carries the texts and the notice in `cad/_libcad/licenses/` and in its metadata. The viewer's build writes a copy of the
module with the same files beside it in `libcad/` (`apps/web/scripts/libcadAssets.mjs`, which refuses to ship a
module without them), which cad's server serves wherever it serves the module (the viewer's page, the CAD app's
tunnel) and the hosted service's deploy puts in its site.
