# Mesh

A page of [the design documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

One tolerance for everything the engine holds and draws, configurable nowhere: a linear deflection of
`(Lx + Ly + Lz) / 300 * 0.25` of the part's own bounding box (0.25 %, half
FreeCAD's default Deviation of 0.5 %, so a large arc's outline is not drawn
in corners) and FreeCAD's angular deflection of 28.5 degrees, both absolute
(the kernel's face parallelism, where a kernel process uses it, changes nothing of the mesh), through
`IMeshTools_Parameters` with
`EnableControlSurfaceDeflectionAllSurfaces` set (analytic faces held to the
deflection; every other knob stays at its default). `BRepMesh_IncrementalMesh`
is used as it is: no check before it, no second pass, no finer retry, no other
tessellator. This is the engine's mesh, which a snapshot and a mesh export draw. A document's reader meshes a part
with libcad (`cad._libcad`, **The readers**), whose native library runs this mesher by this rule on the same OCCT
release and answers the kernel's buffer byte for byte; so does an export at the engine's mesh, and a worker drawing a
document itself (`render.stills.mesh_parts`), and an export at its own tolerance or angle meshes with the kernel
(`mesh.mesh_shape`, which alone takes them). A page meshes a kernel document itself, in the browser, with libcad's WebAssembly build of the same mesher
and the same constants (**Wire format**), so the two agree to within a few triangles of a large part, and no buffer
of the engine's is a page's. A face it leaves
without triangles is left out and named: the part's structure, as the engine's own reads answer it once a snapshot
meshed it, lists it under `unmeshed` (ordinals) with a verdict under
`unmeshedCheck` -- the mesher's own status first (`GetStatusFlags` of the
part's mesh), then `BRepCheck_Analyzer`'s on that face ("BRepMesh:
SelfIntersectingWire; BRepCheck: valid") -- and the rest of the part is drawn.
A part is meshed from its binary shape bytes read into a fresh shape, so its
mesh is a function of those bytes alone. Those are the bytes its document holds of it, by the rule its key
follows ([packages/libcad](../../packages/libcad/README.md), "Two rules for a part's key"). A document cad
writes (`xbf/10`) follows the canonical rule: a part's bytes are the canonical form of the bytes its shape is
written in as read, each rotation and direction snapped to a grid so that no read of the kernel's moves them,
and its mesh and facts are made of the shape read from that form. A build's live part is written once and
given to libcad, which answers its key (`document.part_key`) and saves the document of the parts it was given
(`document.saved_bytes`); a part read from a document (a document's reader, `cad export`) is written as it was
read and its canonical form taken. So a worker, a document's reader and an export all mesh one geometry key from the
same bytes, however often the file was read and saved on the way. A document another program wrote follows the
read-once rule: a part's bytes are the ones its shape is written in after exactly one read, which hold only
while nothing reads them a second time. So does an `xbf/9`, which releases 0.8.1 to 0.11 wrote, as libcad reads
it; the kernel reads its upgrade to `xbf/10`, which its first read writes over the file (**Document
compatibility**), whose parts are keyed by
the canonical rule, so an export the kernel meshes of it meshes the same keys as the model's build does.
The geometry key is the digest of those bytes, so a
reader makes a part's key again from the part it read, and takes the key the file
names for it only when the two agree (`document.Loaded`). Where one part naming a
key does not make it, the parts naming it are keyed together, by the key and their
own keys (a crafted claim over other geometries is one
part within its file, drawn and measured as one of them). The mesh caches -- a
process's memory (`serve.MESHES`) and the parts on disk (`render/kept.py`'s `Parts`,
one folder for every process on the computer whose mesher makes the same bytes) --
are shared by every document they mesh, and keep such a key's mesh and facts by the key
and the digest of the bytes held for it (`serve._kept_by`): a file never lends its
part another document's key, and never its mesh or facts. Two parts of one shape (a placement's look kept apart)
name one key: the second's label holds the shape made again, whose bytes are the first's, and the two share one
mesh and one set of facts.

**A mesh kept on disk** (`render/kept.py`'s `Parts`: the cache folder's `parts/<reader>/`, by the part's key) is in
a folder named by what decides its bytes and nothing else (`mesh_format.meshed_by`): what meshed it -- `native`,
libcad's library, or `wasm`, its module, a page's, kept apart while the two agree within a tolerance and not to the
byte --, the mesh's format (`VERSION`), the mesher's number (`MESHING`), the OCCT release (`OCCT`) and the
tessellation. Never cad's release, the digest of libcad's sources (which any change to the core moves) or the
library's file (one install links it, another copies it): every install of cad on a computer whose mesher makes the
same bytes -- a project's environment, the one `uvx --isolated` makes, a release that left the mesher alone -- reads
and writes the one folder. A checkout's library carries no digest of its sources and is built again as they change,
so a checkout's folder names its library's size and time besides, and a checkout's page keeps its meshes with its
other pieces, by its module's digest (**Wire format**). `MESHING` moves with every change to the bytes the mesher
makes of the same shape bytes on the same OCCT at the same tessellation:
`tests/python/packages/cad/engine/test_mesh_folders.py` meshes the core's fixture parts with the native library and
holds their digests to the ones recorded under the numbers that name the folder, failing until `MESHING` moves (its
message names the command that records them again). The module's meshes have no recorded digests: the mesher is the
same code in both, so a change to it moves the native digests too, but a change to the module's build alone (its
compiler's release) is held by nothing yet; it could cost a page a mesh within the tolerance of its own, as the
native library's meshes a page reads already are.

**A document's structure kept** (a page's, a script's worker's, a hosted revision's) is named the same way, by what
decides its bytes (`mesh_format.structured_by`): the structure's number (`STRUCTURE`), the OCCT release and the
tessellation, and nothing of cad's release or of the module that made it. libcad's library and its module make the
same structure of a file, byte for byte (`packages/libcad/tools/compare.py` holds them so on every fixture
document), so one folder of them serves both. `STRUCTURE` moves with every change to the structure libcad makes of the
same file's bytes: `tests/python/packages/cad/engine/test_structure_digests.py` makes fixture documents in a folder
of its own (a saved `.xbf`, the STEP libcad exports of it and the `.xbf` libcad writes of that STEP: libcad's bytes
alone, never cad's engine's, whose files record its own sources' digest), reads each with the native library, and
holds the structures' digests to the ones recorded under those numbers, failing until `STRUCTURE` moves. A page
reads a kept structure only where it is of its shape (its prototypes, each its index and key, and its instances, every
placement finite numbers), and where it opens the document in its core to mesh a part no store holds, it first asks
the core for its own structure: one whose prototypes (each index and key, in order) are not the kept one's is read in
its place and kept in its place, so no part is ever meshed by another's index.

A GLB, an STL or a 3MF export may give its own tolerance instead: `cad export part.xbf part.stl
--tolerance 0.01`, `cad.export(doc, "part.3mf", tolerance=0.01)`, `@glb("part.glb", tolerance=0.01)`. It is
an absolute ceiling on the linear deflection in millimetres, at least 0.001 (`export.MIN_TOLERANCE`),
the angle unchanged: for a print whose fits are finer than a quarter per cent of the part (an 85 mm
tube is 47 segments round at the engine's tolerance, its facets 0.095 mm deep; 205 and 0.005 mm at
0.01), or a picture whose curves are. Each part is meshed at the finer of its own deflection and the ceiling, so a tolerance never
makes a part coarser than the viewer draws it -- most of a robot's parts are under 60 mm across,
where a quarter per cent is already finer than 0.05 mm, and meshed coarser their faces were seen to
lose triangles. An explicit tolerance also sets `ForceFaceDeflection`, so loose edge tolerances do
not override the requested face deflection. It is meshed for that file alone and never cached, so the
viewer, the snapshot and every other export keep the engine's mesh; the file says what it was meshed to
(**Translation formats**). The same export may give an angle beside it or alone (`--angle 5`, `angle=5`,
on the decorators too): a ceiling on the angular deflection in degrees, from 1 to 28.5
(`export.MIN_ANGLE`, `export.MAX_ANGLE`), so a file is never coarser than the viewer's mesh, for small
radii a linear deflection never reaches (a cylinder of 10 mm radius and 40 long is 152 triangles at
the engine's pair and 572 at 5 degrees). It is the mesher's own angle, set on each edge's polygon: a doubly curved face's
triangles can stand a little further apart (a sphere's normals up to 7 degrees at 5). Each is
refused by name for any other kind and for a mesh file's source, whose triangles are the file's. Since
which faces the mesher leaves without triangles changes with either, the export names each part it
left faces of, and how many. The cost is the triangles: a tenth of the deflection is about three times the
segments round a curve and ten times the triangles of a doubly curved face, on the large parts
alone. Measured on 2026-11-03 on a 600-part robot arm (a 439 MB STEP), a whole-assembly STL at
0.01 mm was 1.33 million triangles against 1.02 million, 66 MB against 51, in about the same 30 s
and 0.8 GB.

Every edge has a class read from the B-rep: 1 feature (two faces at an angle),
2 tangent (two faces meeting at least G1), 3 seam (a face closing on itself),
5 boundary (one face), 6 non-manifold (more than two). Degenerate edges are left
out.

Inspection and the build delta measure bounds without tessellation or changing the shape.
For free-form faces, `kernel.bounds.optimal_box` measures native distances from the boundary
to six finite support planes outside the kernel's conservative box. It copies topology before
collecting faces and loose edges/vertices, so neither solid containment nor input flags affect
the measurement. This avoids OCCT 8's spline-grid
refinement missing symmetric extrema (`BRepBndLib.AddOptimal`); analytic surfaces and
shapes without faces still use `AddOptimal`. A failed distance measurement is an error.

What the kernel measures of an element is asked for, never extracted ahead (a page measures it in the browser), and
answered by libcad from the part's shape bytes, by the file's reader (**The readers**, `serve._topology_fact`):
a face, as `cad inspect` asks it, is its
area, centroid, surface type, exact bounding box and `BRepCheck` verdict (and a round face's radii) -- an inspection meshes nothing;
`.../edge/<ordinal>` its length, curve type, class, faces and endpoints (and a
circle's radius and sweep); `.../vertex/<ordinal>` its position. An element of a model's document also answers `made_by`: the element's name, the feature that made
it (its name's last step), that feature's operation, the function, file and line
of its call, whether that file `changed` since the build, and, for a name that folds its derivation, the
derivation spelled out. It comes from the file (`cad._engine.provenance`): the build writes, on each named part's
label, each feature's operation, function and file (relative to the `.xbf`) and the part's fold table, and a
reader finds a part's record by its key in the file's bytes, with no kernel and no worker -- the same answer
from the process that built it, a fresh one, or another computer the file and its source were shared to. No
line is written: the line is that function's statement naming the feature, else its `def`, in the source as it
is now, so a comment edited since the build (which builds nothing again) answers the line it moved to, with
`changed: true`; a source not there answers the function and its path with `line: null`. An element of a file
no build of this release wrote (an earlier release's, another program's) answers `made_by: null`.
`cad inspect DOC REF` serves the document on demand and resolves `REF` (**References**):
an element answers its facts and, of a model's document, `made_by`, with its canonical `ref`, its occurrence's `path`
(`hand/finger.2`), its part, key, kind, ordinal and name, its points (centroid, position,
endpoints, box) placed where that occurrence stands; a part or an assembly answers what it
weighs: each part's volume, measured on its solids (its facts, below), times its material's
density, summed -- `{ref, parts, volume (mm³), mass (kg, null when no part has a material),
unweighed (the parts without one, by path)}`, and for one part its path, material and density. Where
the model declares a mass or point masses (`mass`, `point_mass`), they weigh as its robot description
weighs them (`weights.py`, the description's **Mass** over the engine's volumes, every part measured,
since a declared mass scales its solids together), and `declared` says which is which: `{mass, declared,
computed (kg: the solids below no declared mass, at their densities), masses (each declared node's name,
path and grams), pointMasses (each part's, by name, in grams), scaled (the parts scaled to a declared
mass)}`, or `{mass: null, refused}` in the description's words.
A ref of several selectors answers a list. A ref that names nothing, or several things where
it names one, is refused by name (exit 2). Without a REF it reads the document the same way and
summarises it before its closure (`api._summary`, `query="summary"`): its state (a live worker's for a model one
holds, where the process can tell, `api.LIVE`; `file` for a document read from its file, a model's `.xbf` among
them), its parts,
its bounds (each part's box beside its volume placed where its occurrences stand), its
volume, its materials and their masses (`declared`, as a ref's: as the robot description weighs a
declared mass and point masses), its joints, mechanism states, configuration sequences and
animations (the structure's `animations`: each name and duration), and a model's declared files (`files`: the
paths of the files its decorators declare, the `.xbf` first, as the live worker that built it holds them,
`previewing.Book`; a document read from its file records none, and its text says nothing of them).
`query="structure"` (`--query structure`) is the same without its bounds, volume and masses, and
measures nothing: the lists alone.

**What an inspection costs.** It meshes nothing: it is read by the file's reader (**The readers**: `render/kept.py`'s
`Kept`, its `inspected` structure), which sends no part to the mesher. What it measures of a part as a whole -- its
volume, its solids, how many of them are inside out (`inverted`) and its box in its own frame (libcad's
`cad_measure`) -- are the part's facts, kept by its geometry key (`serve._kept_by`) in the reader's memory, and
written nowhere: a memo of them beside the document or in the cache folder would be a derived file (law 2).
They are measured once, whichever version holds the part, so an edit measures only the parts whose key it changed,
on threads, by libcad. A summary that finds a part's facts missing waits for them: no figure is guessed. Its
`measure` count is the reader's (`Kept.measured`), said for each part as it comes in -- the ones held at once, the
rest as they are measured -- ahead of its answer. Measuring is lazy: a document is measured when an inspection first
asks for its facts (a summary, a part's or an assembly's ref), and a build of a document no inspection has asked
of reads nothing and measures nothing. The command
parses the ref and places what it names in its own process with no kernel: the element-name grammar
it reads is `refs.ELEMENT_NAME`.
