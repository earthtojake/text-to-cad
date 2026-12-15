# The viewer and the snapshot

A page of [the design documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

The viewer and its document reads share the viewer service's HTTP listener. What the page draws of a kernel
document (an `.xbf`, a STEP) -- its structure and its parts' meshes, and a part's element table at the first pick in
it -- it reads from the viewer service, which has the document's reader make what its store lacks (`/api/derived`,
**Wire format**'s **What a page draws**); the page derives none of it, a parameter preview's included (a file the
viewer writes and serves as a document of its own id, **Parameters**), and its downloads are written by the viewer
service too (`/api/documents/<id>/export`). It hears what changes on its event socket (`/api/events`, a WebSocket, **Wire format**), which the viewer service's one watcher
feeds. The engine's record of documents (`serve.Server`) binds no listener of its own: the documents it records are
served only through the viewer's. Reading a document for a page reads nothing of it in the engine.
The engine's own XBF/STEP reads (an inspection's, a snapshot's), a DXF's read for its still and geometry facts run in
child processes; the DXF pane's drawing is drawn by one too, a process of the viewer's own where its store holds no
drawing of the file's version, and the page reads it (`/api/derived`, kind `drawing`), as a kernel document's
structure and meshes are read. A launcher starts or reuses the
viewer's one page, prints its authenticated URL -- a file's page, `/p/<id>`, for each file it names,
else the home's -- and exits. A record of documents made without the viewer's listener (the CAD app's) binds nothing and is read in
process.

**The look.** The regular display modes but X-ray draw a document as OCCT's PBR raster draws it, one frozen
record (`render/look.py`) that the OCCT prototype (`render/occt.py`, its finishes and light in
`render/finish.py`) draws by too: one white directional key at radiance 4 travelling
(-0.35, 0.55, -1), and one environment lighting every surface at 0.5, the viewer's neutral studio
baked as a 512 x 256 Radiance image beside the record (`render/studio.hdr`); no ambient term, fill,
shadow, exposure or tone curve: the sum is clamped and sRGB-encoded. Every surface answers that
light as OCCT's PBR program does (the record's `brdf`, `occt`): single scattering, Schlick-GGX
geometry, OCCT's split-sum table, the roughness as given, no anisotropy, which the viewer draws in
place of three's own physical model (the bundled `@cad/core`'s `lib/viewer/surfaceBrdf.js`),
its environment prefiltered as OCCT bakes it (`lib/viewer/ggxEnvironment.js`: each roughness the
image convolved with that roughness's GGX lobe, the diffuse light OCCT's nine spherical harmonics
of the irradiance). A part without a material,
and every fill (Parts), wears a plain dielectric finish (roughness 0.5) over its colour, linear,
squared, which keeps the saturated colours of OCCT's old Phong look. A part with a material wears
its finish in Solid and Shaded on both renderers, its colour as authored, reflecting that
environment; the snapshot keeps faces of the same colour but different materials apart for XBF,
STEP, GLB and 3MF. X-ray is its own model (`look.LOOK.xray`): no finish, a part's material its colour alone, at
0.22 opacity, drawn by OCCT's Phong program under an ambient light, the key and a fill. What OCCT's raster has no term for it
approximates (`render/finish.py`): a clear coat eases the base's roughness toward the coat's,
OCCT drops anisotropy, and transmission is opacity over the colour tinted
by the transmission colour.
Edges are unlit in their class's ink, 1 px; X-ray's faces are lit at 0.22 opacity, Hidden line's
are the backdrop's colour. A face that writes depth steps back a hair in the depth test, so the
edges on it win; a see-through one (a translucent part's, X-ray's), which writes none, steps a
hair forward (`render/occt.py`'s `SEE_THROUGH_OFFSET`), so lying on an opaque face it is in front
of it at every pixel, never in shards along the two faces' triangles: the viewer's rule (the
bundled `@cad/core`'s `lib/viewer/surfaceLook.js`). The viewer service serves the record's image as
`GET /api/look/environment`. The viewer's page asks for neither, on any host:
it draws by its own copies of both, the bundled `@cad/core`'s record of the release's look and the image a file of
its own build, read once for the page, and the document's scene brings them as its own lighting
and surface rule (the bundled `@cad/core`'s `lib/xbf/xbfLook.js`), which the viewer's viewport and the snapshot
page put up in place of the theme's. Preview is drawn as any file's is.

`cad snapshot` writes PNG images drawn in software (libcad's renderer), and no video. `--preview` (a job's `"preview": true`,
`snapshot(preview=True)`) draws the viewer's Preview in place of a display mode, by the same raster: the
model in its materials under the viewer's rig (`photographicStudioRig.js`: its key from the same direction
at the same strength, shadowing the model, and the look's `studio.hdr` -- the viewer's room and softboxes --
at full strength as the image-based light), in perspective unless the display says otherwise, in the
viewer's studio (its backdrop sweep, its floor at the model's lowest point, the floor's shadow baked as the
viewer bakes it), and tone-mapped as the viewer tone-maps (three's Neutral: OCCT's raster has no tone
mapping, so the model is drawn alone on black and on white, its cover and colour read from the two, and
what the curve changes laid over the model's pixels -- `occt.Scene._tone`; the studio, drawn in the
viewer's finished colours, is untouched, and a camera under the floor, which sees the model through it,
takes the share of that change the floor lets through). It is not the viewer's picture pixel for pixel, and no browser
draws it: a frame holds no light past 1, so a highlight comes out the tone a full white does; there is no
ambient occlusion and no reflection in the floor; glass is drawn at its preview alpha; and OCCT's baked
reflections read lighter on a polished metal. The first Preview of a document bakes its light (seconds).

`cad snapshot` draws a document as the viewer does, in the look the viewer resolves for the same display settings:
an `.xbf`'s or a STEP's still by the file's reader -- one process per document file, which holds it between its
versions (**A document's reader**, below) -- else in the command's own process by the same component; a mesh file's,
a robot's or a drawing's in the command's own process; each drawn by libcad's software renderer (**How a still is
drawn**, below). A build's document held in this process's memory and in no file is meshed in this
process (its parts kept in `serve.MESHES`) and drawn by the same renderer; a document named by a link of this computer's own viewer (the one `cad viewer` prints) is its file's, the same way. Every snapshot is
light -- a 3D document on the look's flat backdrop (`#f0f4f9`; the shaded studio sweep is Preview's,
drawn only when asked for), a drawing's white paper --
whatever theme the viewer is in or the view it replays was seen in: a snapshot is a tool for an agent,
and dark is the harder to read, so no flag, tool argument or packet names a theme. A mesh file
passed through a worker's export request still uses its render reader, preserving textures,
feature edges and file units; its export source holds no B-rep to mesh. `--display` takes
a mode (`solid`, `shaded`, `parts`, `xray`, `hidden-line`, `wireframe`), `exploded=A` (the parts
moved apart as the viewer's Explode moves them, by an amount from 0 to 1; with a mode,
`hidden-line,exploded=0.6`), or the display object (a drawing takes none: `mode`, `grid`, `camera`,
`clip`: `{"enabled", "axis", "at", "invert", "partColors"}` (the cut faces the one orange section colour
unless `partColors` is `true`, each part's colour then, as the viewer's Clip draws them), its `at` in the file's unit as the viewer reads it -- a document's millimetres, a robot's or a GLB's
metres, a 3MF's declared unit (`render/clip.py`); `exploded`: `{"enabled", "amount"}`, 0.5
unless given; `hidden` and `isolated`: lists of part refs, an occurrence's path in the refs
grammar, which every look -- Preview, X-ray, Explode, Clip -- leaves out or alone draws, as the
viewer's hide and isolate do, and which a Quick Edit packet given to `--annotation` carries; a
robot's parts are named by the viewer's visual ids too, `link:v1` (`link:v1/object/0` one object of
it); a ref that names nothing is refused by name), each key and value checked as the viewer checks its
display settings (`clip.axis` is `x`, `y` or `z`, `clip.at` a number) and anything else refused by
name, never left out of the picture; `--json` reports what was drawn
and each stage's milliseconds (`timings`: a document's `readMs`, `keyMs` and `meshMs`, and the parts it `meshed`
and `reused` (`memory`, `disk`); a file no document its `readMs`; `holdMs` where the command's own process read
it; a build's document held in this process `serveMs` and `meshMs`; then `sceneMs` when a scene is made,
`presentMs`, `frameMs`, `drawMs`, `softwareMs` (the renderer's own), `renderMs`, `totalMs`; beside them every
still's `renderer`, `"software"`, and its `samples`). `parts` and `exploded` for a document that places one
part are refused by name before anything renders, the document named as its file is, or a model's by
its own name (the picture of a document no file holds is drawn under a name made from OUT, which no
refusal says). `--camera` is a preset, an `azimuth:elevation` pair, a camera object or `authored`: an
object's `preset` (a preset or a pair), `position`, `target`, `up`, `direction`, `zoom`,
`orthographicHalfHeight` and `name` are checked as the viewer checks a camera, its lens (`projection`,
`focalLength`) is the display's (`display.camera`), and a view straight down or up with no `up` has +Y
up the picture, as `top` and `bottom` do. SRC is a whole document: one that names something inside a
document (`arm.xbf#bracket`, `arm.step#arm/face 3`) is refused, saying how to draw a part alone
(`display.isolated`). `--annotation FILE` draws the viewer's annotation over the
model -- each mark on the part it was drawn on, wherever the picture places that part -- from an
annotation or the Quick Edit packet that carries one, as its JSON, a file of it, or `-` (standard input),
and `--measurements FILE` Measure's dimensions (`[{start, end, label, color}]`). A camera object's
lengths (`position`, `target`, `orthographicHalfHeight`), a measurement's points and the ink are in
the viewer's scene coordinates, as a Quick Edit packet carries them -- a document's and a GLB's
millimetres, a robot's metres, a 3MF's declared unit (the structure's `millimetresPerSceneUnit`;
`clip.at` alone is in the file's unit, a GLB's metres) -- and a still draws them in its millimetres
(`render/occt.py` `camera_in_millimetres`, `measure`, `annotate`). A mark names the
view it was drawn in by label alone (`"view": "view 1"`); the view itself -- its camera
(`position`, `target`, `up`, `orthographicHalfHeight`, the snapshot's own camera object), size and
projection -- is a job of the packet. A mark as a packet carries it shortened reads as the whole one
(`snapshot.parse_annotation`): no `id`, `opacity` 1 and `closed` false where it gives neither, no
`triangles` (no still reads them), an area's points its outline alone, and what it was drawn over
(`touches`, which no still draws) the refs of the file it touches, or the `{part, ref}` objects of an
earlier packet. `--camera authored` draws the picture from the view of the
last mark, exactly (no fit), at its size and projection unless the flags say otherwise: from the
packet given as `--annotation`, else the newest packet saved beside the annotation file as a
`.snapshot.json` that draws this document; with none, it is refused by name. A face the mesher left without triangles is named in a
warning. Nothing is written but OUT. OUT may be a folder -- one that is there, or a path ending in a
separator -- and the picture is then `<SRC's stem>_<UTC time>.png` in it (a model's name for a model,
`snapshot.picture_path`), the path the verb prints and reports (`output`).

**A job.** `--job PACKET` replays a whole Quick Edit packet -- the JSON a Quick Edit's message carries,
given as it is, a file of it, or `-` (standard input), or a job file in its words: a job, a list
of jobs, or `{"input", "jobs": [...], "annotation", "measurements"}` -- in one call
(`snapshot.job_pictures`, `api.snapshot(job=)`), on the machinery above: each job is a view, drawn with
its own `camera` (an output's own `camera` over it), its `display` (its `hidden` and `isolated` parts
among it; the packet's top-level copies are `--annotation`'s), its pose (`jointValues`, as `--pose`
takes it), and -- a robot's -- the visuals its `selection.hide` names by the viewer's ids
(`link:v1`, each robot instance carrying its visual's), the packet's ink and dimensions over each
(a job's own `annotation` and `measurements` over the packet's); and each of its `outputs` (`path`,
`width`, `height`, `camera`, `label`) is a picture written at its path (a folder takes
`<stem>[_j<m>][_<n>]_<UTC time>.png`, the job's and the output's place where there are several), or,
where it names none, in `--out DIR` (the current folder unless given) as `<its input's
stem>-<its label>.png`, each a slug (`view-<n>` for the `n`-th job's where it has no label), and
`-2`, `-3` after it where two would share a name. The input, the packet's or a job's, is a path, or a
document's link: the job is then drawn on the remote, and its pictures written here (the CLI's **Work on the
remote**). A
job's `output` settings finish its pictures: `padding` (0 to 0.15 of the picture each side, 0.04
unless given) and `tightFrame` (true unless given: the fit on every drawn vertex, else on the drawn
parts' box) frame a fitted camera, and a view's own camera -- a position, a target and, orthographic,
a half height -- with `tightFrame` false is drawn exactly, as the viewer writes every view
(`padding` 0, `tightFrame` false); `transparent` draws on nothing (the renderer's backdrop is a fill it draws
whole, so the picture is drawn on black and on white and each pixel's coverage read from the two,
in linear light: `service.matte`; Preview keeps its floor and its shadow, the sweep gone);
`renderScale` (1 to 3) draws the picture that many times its size and brings it down, each pixel
the mean of those it covers (`service.picture`): what the engine draws in pixels -- ink, words,
Measure, the grid -- is as heavy against the picture at any scale, while the renderer's lines (edges, a
drawing's hairlines) stay one pixel of the larger frame and read finer: it draws no
line wider than a pixel, as OCCT's core profile drew none, and this is that, not a bug; `sizeProfile` sizes an output that gives no
size. SRC, given, is drawn in place of every job's input, and a flag given overrides every job: the
display, the grid, the camera, the pose, the ink, the dimensions, the size of every
output; an OUT is refused (`--out DIR` names the folder). Every job is checked before anything renders (an unknown key, a setting
out of range, two outputs at one path, a file that is not there: refused by name, every file left as
it was), and a picture that fails writes none of the job's: every picture is staged beside its
output and moved into place only when all are drawn, and a failed snapshot leaves every existing picture as it was. A file's pictures in a row are drawn
from one read of it.
Each picture's line says the file it wrote; `--json` prints `{"ok": true, "pictures": [what each drew,
its `output` the file]}`.

Windows PowerShell 5.1 takes the double quotes out of every argument it passes a program (and cuts what is
left at its spaces), so `--job '<packet>'` arrives there as `{input:...}`: a `--job` or `--annotation` given JSON
with its quotes taken out is refused before anything is read (`invalid_argument`, exit 2), in one line saying so
and to pipe it in instead, `'<packet>' | cad snapshot --job -` (the parser's screen, `_cli/engine_verbs.py`
`_unquoted`). The page writes a packet in ASCII alone, every other character its `\u` escape, since a pipe there
is ASCII by default.

**KiCad's own plots.** cad draws no still of a KiCad board or schematic: `cad snapshot` of a `.kicad_pcb` or a
`.kicad_sch`, a Quick Edit packet of one among them, is refused before anything is read (`snapshot._kicad_refused`,
exit 2), in one line naming KiCad's own plot, `cad run kicad-cli pcb export png ...` or `sch export png ...`
(`cad.registry.INSTEAD`), and its telemetry counts no snapshot (`_telemetry.observers.DRAWN`). The engine plots no board
or schematic either: the page plots each itself, from the project's files the viewer service lists and sends it
(`_viewer/kicad_project.py`, **Wire format**), again whenever one of them changes, the pours as the file saved them
(nothing refills them). Viewing a board needs no KiCad: KiCad's own CLI (kicode's, the `kicad` integration's)
performs DRC, ERC and the exports, each fetching kicode on its first need.

**A document's reader.** Every read of an `.xbf` or a STEP -- a still, an inspection, an export at the default mesh --
is asked of that file's
reader (`_engine/readers.py`, `_engine/reading.py`; the reads it answers, `_engine/holding.py`): one process per document file, keyed by the file's canonical path,
the Python it runs in and cad's release, kept in the record beside the scripts' workers
(`<runtime folder>/readers/`, **Workers**) and reached as a worker is, through its door. It runs cad's own code in the Python of
the installation the asking process belongs to, never a script's environment, and loads no kernel: libcad alone.
It serves one request at a time; before each it looks at the file's state, takes the digest of its bytes only where
that changed, and takes a new version by meshing only the parts whose geometry keys are new (`render/kept.py`'s
`Kept`, each part's mesh kept by what the file holds for its key, `serve._kept_by`, in memory and on disk; a version
it is handed of a build's description and parts, `Kept.take`, stands while the file is in the state that build left
it); an
inspection's facts are measured once per part by the same keys (`Kept.measured`), and a mesh file it exports is written from the
parts' meshes it holds (`Kept.mesh`, libcad's writers given them: the bytes they write meshing each part
themselves). It answers
bytes -- a still's PNG, an inspection's JSON, an export's file (the last export's kept for the file unchanged) -- and
the command writes them. Idle five seconds, it gives back what its
stills allocated (the renderer's frame samples, its light -- the environment's cube map and baked texels, read back
from the cache folder by the next still --, the parts its facts opened, and the heap's free pages on Linux); idle
`CAD_READER_IDLE_SECONDS` (20 minutes), it exits. `cad status` lists the readers (`--json`: `readers`,
`readerCap`), `cad stop` stops them, and cad's update stops them before it switches. At most `CAD_ENGINE_READERS`
(else the processor count) live at once, the least recently used idle one asked to go to make room. Where no reader
can be had (`CAD_READER=0`, a record folder refused, a start that fails, a process that is itself a reader or a
worker) the command reads the file in its own process with the same component, the same bytes. No command asks a
build's worker for a still, an inspection or an export.

**How a still is drawn.** Every still -- an `.xbf`, a STEP, a mesh file, a robot, a DXF -- is drawn in software: no
OpenGL, no display, no nanocct (`render/kept.py`, `render/stills.py`, `render/core.py`); an `.xbf` or a STEP by its
reader, every other file in the process that asks. An `.xbf` or a STEP is read by libcad and its parts meshed on
threads (each part's mesh the same bytes alone or not); each part's mesh and the faces its mesher left without
triangles are kept in the cache folder by the part's geometry key (`parts/<reader>/`, the reader named by what
decides a mesh's bytes alone, so every install on the computer that meshes alike shares it: **Mesh**), written whole
beside its place and moved over it,
so two processes at once each keep a whole one; a part the reader holds in memory is reused from there, any other
read back from the disk, and only a part kept nowhere is meshed. `cad cache prune` removes the parts of another
reader, and this reader's past 1 GiB, those used longest ago first. Where the cache folder refuses the write (a
command in a sandbox that lets it write its temporary folder alone), the same files are kept, by the same keys and
the same atomic writes, under a folder of this user's alone in the temporary folder (`places.spare_cache_dir`:
`cad-cache` in the folder the runtime folder is chosen in -- `$XDG_RUNTIME_DIR`, else the user's own temporary
folder -- else `/tmp/cad-cache-<uid>`; on Windows `%TEMP%\cad-cache`), mode 700, used only where no other user made it
first; a read looks in the cache folder first, then that one. The system's clearing of its temporary folder empties
it; `cad cache prune` does not read it.

A mesh file or a robot is parsed by its format's code (`formats/`: numpy, and Pillow for a GLB's images; no kernel). The
picture is one scene (`render/occt.py`'s `Scene`, the decisions: the modes, the camera fit, clip and caps, grid,
Explode, the pose, hidden and isolated parts, the ink and the measurements, Preview's studio, floor, shadow and
tone, a transparent or flat backdrop, `renderScale`, the padding and the tight frame; `render/core.py`'s
`CoreScene`, the renderer's numbers), described as one scene and drawn by `cad._libcad.render` (`cad_render`:
rasterized at 8 samples a pixel and brought down, in bands of rows on the cores the machine has, the same bytes on
any of them). A GLB's base colour texture is drawn in every lit view, Preview's too, sampled at its `TEXCOORD`
repeated; Parts paints over it. The light the renderer makes of the look's environment (its cube map, and each
specular texel a still has baked) is kept too (`stills/light-<name>.env`, named by the digest of the image, its
decoding and the reader; `core.LIGHT`), written whole the same way when a still baked a texel it lacked, so a
command after the first neither decodes nor bakes again, and where the cache folder refuses it, in the spare
folder above; the PNG is deflated in pieces on threads, the same bytes on any number (`png.encode`). One set of
goldens holds for every platform (`render_golden/`, `test_render_software.py`).

What it refuses, each in one line before anything is written (`snapshot.SnapshotRefused`): a picture past 2^26
samples (its size times `renderScale`, squared, past 8192 x 8192: lower the size or `renderScale`); a file libcad
does not read, in the words every other verb says it in; libcad missing or not loading here; a word that names
no document (a bare id among them). A model's handle is its file, drawn by
that file's reader.
What Preview does not draw -- the model seen from under the floor -- is refused in one line naming the regular
views (`core.PREVIEW_REFUSED`). A viewer service of an earlier release asked to draw by a later `cad` -- or a later viewer service
asked by an earlier `cad` (`op: "draw"`) -- answers in one line that the command draws it in its own process.

`SRC` may also be a file the viewer opens that is no document, each parsed by its format's code
(`formats/`) and drawn in the same look in the command's process:

- **A mesh file** (`.stl`, `.3mf`, `.glb`) becomes a structure and part buffers as a document's are,
  so the modes, the camera fit, the grid, clip, Explode and the annotation are a
  document's. Each mesh carries the viewer's normals (creased at 30 degrees up to 10,000
  triangles, else flat) and its feature edges (three's `EdgesGeometry` at 16 degrees: the folds,
  the open rims), which Solid and the line modes draw. An STL is one part in the look's fill, its
  numbers millimetres; a 3MF is its objects placed by its build in its unit, each triangle in its
  colour group's or base material's colour (a slicer's generated default is none), a base
  material's `pbmetallic` its finish; a GLB is read by the engine's own glTF parser (numpy, its images by Pillow) --
  its node tree, its meshes, each primitive's material (with the extensions the engine writes:
  IOR, transmission, clear coat, anisotropy, emissive strength) and its base colour texture,
  drawn on its texture coordinates in the lit looks, Preview's too. `--pose` is refused: a mesh has no
  mechanism.
- **A robot** (`.urdf`, `.srdf`) is its link visuals' meshes (STL, 3MF and GLB files, a
  `package://NAME/...` one in the ROS package the description is in: the nearest folder above it
  named NAME or holding a `package.xml` that names it, as the viewer finds it too; a
  box, cylinder or sphere meshed in numpy as the viewer meshes it, no kernel), each in its colour. Solid and
  Parts draw its faces alone, as the viewer draws a robot: a link mesh's edges are its triangles'
  folds, which along a thin curved part (a cable's wires, tessellated at the engine's angle) are
  lines a pixel apart that hide its colour; the line modes draw them. A URDF (and an SRDF's group states over it) is read
  once, in the engine (`urdf_source.py`, into the one
  articulation of `robot_model.py`: every link's frame at rest, its visuals, its joints with their
  mimics and four-bars, its named poses), and the stills (`formats/robot.py`) are a view of that read,
  translating shapes and units and deciding what they can draw. The viewer's page resolves a robot itself, from its
  files (**Wire format**: its document's read, `GET /api/documents/<id>`), on every host: `@cad/core`'s port of the payload the engine once
  resolved for it, held by a fixture of descriptions to the payloads the engine resolved them to then, its record;
  where the stills and the page have always read a detail differently, each keeps its own (the stills' `Dialect`, its
  words for a refusal among them). The stills place the links by forward kinematics held to a golden its own code made
  (mimic joints and four-bar linkages followed, the linkage solved as the page's `robotDescription.js` solves
  it, `fourBarInputAngle`) where the viewer opens the robot -- every control at zero, an SRDF's `home`
  group state over that. `--pose` names an SRDF group state (`group/name`, or a name one group
  has), or gives joint values (degrees, metres) over the opening pose; an unknown joint, a joint
  that is no control and a value past its limits are refused by name.
- **A drawing** (`.dxf`) is drawn as the viewer's DXF pane draws it, from what libcad reads of it
  (`cad_drawing`, read in the command's own process, `serve._read_drawing`) and drawn by the software
  renderer (`render/drawing.py`): from above, fitted with its 16 px
  margin, its strokes (linetypes dashed, hatch patterns, leaders with their arrowheads, blocks clipped
  by their XCLIP) one pixel wide in their pens (ACI 7 the look's ink), its fills flat, its points dots,
  its strings where the core laid them out (MTEXT wrapped), each set in the platform's UI face at its
  cap height and stretched to the width the core measured, on the light theme's white paper
  (`render/look.py`'s `DRAWING`); it takes no display. Its
  camera is a plan view, the window a Quick Edit view of it names (`render/drawing.py`'s
  `plan_view`: `{position, target, up, orthographicHalfHeight}` looking straight down at the sheet,
  +Y up), drawn as that window -- given as `--camera`, as `authored` (the view the ink was last
  drawn in), or as a job's view; `--annotation`'s ink lies on the sheet in drawing coordinates,
  painted as the pane paints it (`paint_ink`: strokes round-capped as wide as the viewer drew them
  against its height, areas filled, a text mark's words filling its box), and `--measurements`
  Measure's dimensions over it. Every other flag is refused by name; what it holds and does not draw
  (the drawing's `skipped`: an image's picture, paper space, a 3D solid) is named in a warning,
  `not drawn: ...`, and a file the core does not read as a DXF is refused in its one line.
- **A GSL model** (`.gsl`) is its checked mesh, never its field: the GLB `cad export` writes of it (gsl's mesh at the
  `--define` values and the `--depth` given, judged against the field, kept by what made it: **Document types and
  integrations**), named for the model in a folder of its own and drawn as a GLB is, with a GLB's flags
  (`_cli/document_types.py`'s `run_gsl_snapshot`). The field is what the viewer's page marches (its document's
  `field` piece, **Wire format**), a shader no still draws. A model whose mesh does not pass is drawn
  nowhere, its findings said as `cad inspect` says them (exit 1).

`SRC` may be a link too: one of this computer's viewer is drawn from the file its page shows, by that file's reader,
and nothing is built; a document's link (`https://cad.fun/p/<id>`) is drawn on the remote, and the picture written
here (the CLI's **Work on the remote**). The
library draws none: a script runs the command. A picture is never a declaration: no
decorator and no build flag draws one.
