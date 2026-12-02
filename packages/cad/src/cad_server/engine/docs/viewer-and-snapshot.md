# The viewer and the snapshot

A page of [the engine's documentation](../README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

The viewer and its document reads share the daemon's HTTP listener. The page
reads a document's files (`/api/documents/<id>/file?name=`, as its read lists them: an `.xbf`'s or a STEP's file, a
preview's `.xbf`) and derives what it draws from them in the browser with the view core (a WebAssembly build of the
kernel), and hears what changes on its event stream (`/api/events`, **Wire format**), which the engine's one watcher
feeds. The engine's server (`serve.py`) binds no listener of its own: its documents are served only through the
daemon's. Reading a document for a page reads nothing of it in the engine.
The view core comes from the same listener, beside the page at `/cad-occt/` (`cad_server/viewer/view_core.py`): the
module the cad-occt distribution carries (`cad_occt.modules()`), the installation's one copy of it, named by its
digest and sent as immutable, the page's manifest naming it, and OCCT's licence texts and the notice beside it; the
CAD app's page reads the same files through its tunnel. Where cad-occt holds no module, each is refused in one line.
The engine's own XBF/STEP reads (an inspection's, a snapshot's), a DXF's read for its still and geometry facts run in
child processes; the DXF pane's drawing is the page's own, by the view core, of the file's bytes (its `file?name=`), as a
kernel document is read. A launcher starts or reuses the
engine's one page, prints its authenticated URL -- a file's page, `/<id>`, for each file it names,
else the home's -- and exits. A library server made without the daemon's listener (a render
process's) binds nothing and is read in process.

**The look.** The regular display modes draw a document as OCCT's PBR raster draws it, one frozen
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
STEP, GLB and 3MF. X-ray draws a material in the plain finish. What OCCT's raster has no term for it
approximates (`render/finish.py`): a clear coat eases the base's roughness toward the coat's,
OCCT drops anisotropy, and transmission is opacity over the colour tinted
by the transmission colour.
Edges are unlit in their class's ink, 1 px; X-ray's faces are lit at 0.22 opacity, Hidden line's
are the backdrop's colour. A face that writes depth steps back a hair in the depth test, so the
edges on it win; a see-through one (a translucent part's, X-ray's), which writes none, steps a
hair forward (`render/occt.py`'s `SEE_THROUGH_OFFSET`), so lying on an opaque face it is in front
of it at every pixel, never in shards along the two faces' triangles: the viewer's rule (the
bundled `@cad/core`'s `lib/viewer/surfaceLook.js`). The engine serves the record's image as
`GET /api/look/environment`. The viewer's page asks for neither, on any host:
it draws by its own copies of both, the bundled `@cad/core`'s record of the release's look and the image a file of
its own build, read once for the page, and the document's scene brings them as its own lighting
and surface rule (the bundled `@cad/core`'s `lib/xbf/xbfLook.js`), which the viewer's viewport and the snapshot
page put up in place of the theme's. Preview is drawn as any file's is.

`cad snapshot` writes PNG images with OCCT, and no video. `--preview` (a job's `"preview": true`,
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
a file's still in the command's own process, read and meshed by cad-occt (or read back from the cache) and drawn by
cad-occt's software renderer (**The software stills**, below); a build's document held in this process's memory is
meshed by a server of this process and drawn by the same renderer; what that does not draw yet, and a document named
by its id, as before -- the engine serves and meshes it (the daemon's meshes, or with `daemon=False` a server of this
process), and OCCT draws it from those meshes (**The OCCT stills**). Every snapshot is
light -- a 3D document on the look's flat backdrop (`#f0f4f9`; the shaded studio sweep is Preview's,
drawn only when asked for), a drawing's white paper --
whatever theme the viewer is in or the view it replays was seen in: a snapshot is a tool for an agent,
and dark is the harder to read, so no flag, tool argument or packet names a theme. A mesh file
passed through a worker's export request still uses its render reader, preserving textures,
feature edges and file units; its export source holds no B-rep to mesh. `--display` takes
a mode (`solid`, `shaded`, `parts`, `xray`, `hidden-line`, `wireframe`), `exploded=A` (the parts
moved apart as the viewer's Explode moves them, by an amount from 0 to 1; with a mode,
`hidden-line,exploded=0.6`), or the display object (a drawing takes none: `mode`, `grid`, `camera`,
`clip`: `{"enabled", "axis", "at", "invert", "partColors"}`,
its `at` in the file's unit as the viewer reads it -- a document's millimetres, a robot's or a GLB's
metres, a 3MF's declared unit (`render/clip.py`); `exploded`: `{"enabled", "amount"}`, 0.5
unless given; `hidden` and `isolated`: lists of part refs, an occurrence's path in the refs
grammar, which every look -- Preview, X-ray, Explode, Clip -- leaves out or alone draws, as the
viewer's hide and isolate do, and which a Quick Edit packet given to `--annotation` carries; a
robot's parts are named by the viewer's visual ids too, `link:v1` (`link:v1/object/0` one object of
it); a ref that names nothing is refused by name), each key and value checked as the viewer checks its
display settings (`clip.axis` is `x`, `y` or `z`, `clip.at` a number) and anything else refused by
name, never left out of the picture; `--json` reports what was drawn
and each stage's milliseconds (`serveMs`, `meshMs`, `sceneMs` when a scene is made, `presentMs`,
`frameMs`, `drawMs`, `renderMs`, `totalMs`; a file no document: `readMs` its reader, `openMs` its
render process opening it; drawn in software, `renderer` `"software"`, its `samples`, `hashMs`, `cache` (`kept` or
`made`, then `readMs` and `meshMs`), `holdMs` and `softwareMs`, the renderer's own). `parts` and `exploded` for a document that places one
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
`-2`, `-3` after it where two would share a name. The input, the packet's or a job's, is a path, a
document's id or a share's link, which names this computer's copy of it (**Sharing**). A
job's `output` settings finish its pictures: `padding` (0 to 0.15 of the picture each side, 0.04
unless given) and `tightFrame` (true unless given: the fit on every drawn vertex, else on the drawn
parts' box) frame a fitted camera, and a view's own camera -- a position, a target and, orthographic,
a half height -- with `tightFrame` false is drawn exactly, as the viewer writes every view
(`padding` 0, `tightFrame` false); `transparent` draws on nothing (OCCT's backdrop is a fill it draws
whole, so the picture is drawn on black and on white and each pixel's coverage read from the two,
in linear light: `service.matte`; Preview keeps its floor and its shadow, the sweep gone);
`renderScale` (1 to 3) draws the picture that many times its size and brings it down, each pixel
the mean of those it covers (`service.picture`): what the engine draws in pixels -- ink, words,
Measure, the grid -- is as heavy against the picture at any scale, while OCCT's GL lines (edges, a
drawing's hairlines) stay one pixel of the larger frame and read finer: OCCT's core profile draws no
line wider than a pixel, and this is that, not a bug; `sizeProfile` sizes an output that gives no
size. SRC, given, is drawn in place of every job's input, and a flag given overrides every job: the
display, the grid, the camera, the pose, the ink, the dimensions, the size of every
output; an OUT is refused (`--out DIR` names the folder). Every job is checked before anything renders (an unknown key, a setting
out of range, two outputs at one path, a file that is not there: refused by name, every file left as
it was), and a picture that fails writes none of the job's: every picture is staged beside its
output and moved into place only when all are drawn, and a failed snapshot leaves every existing picture as it was. Through the daemon each picture is a frame
of the file's warm render process; `daemon=False` serves each file once for all its pictures; a file's pictures in
a row drawn in software are drawn from one read of it, daemon or not.
Each picture's line says the file it wrote; `--json` prints `{"ok": true, "pictures": [what each drew,
its `output` the file]}`.

Windows PowerShell 5.1 takes the double quotes out of every argument it passes a program (and cuts what is
left at its spaces), so `--job '<packet>'` arrives there as `{input:...}`: a `--job` or `--annotation` given JSON
with its quotes taken out is refused before anything is read (`invalid_argument`, exit 2), in one line saying so
and to pipe it in instead, `'<packet>' | cad snapshot --job -` (the parser's screen, `engine/cli.py`
`_unquoted`). The page writes a packet in ASCII alone, every other character its `\u` escape, since a pipe there
is ASCII by default.

**KiCad's own plots.** cad draws no still of a KiCad board or schematic: `cad snapshot` of a `.kicad_pcb` or a
`.kicad_sch`, a Quick Edit packet of one among them, is refused before anything is read (`snapshot._kicad_refused`,
exit 2), in one line naming KiCad's own plot, `cad run kicad-cli pcb export png ...` or `sch export png ...`
(`cad.registry.INSTEAD`), and its telemetry counts no snapshot (`engine_telemetry.DRAWN`). The engine plots no board
or schematic either: the page plots each itself, from the project's files the engine lists and sends it
(`viewer/kicad_project.py`, **Wire format**), again whenever one of them changes, the pours as the file saved them
(nothing refills them). Viewing a board needs no KiCad: KiCad's own CLI (kicode's, the `kicad` integration's)
performs DRC, ERC and the exports, each fetching kicode on its first need.

**The software stills.** A file's still -- an `.xbf`, a STEP, a mesh file or a robot -- is drawn in the command's
own process, with no other process, no OpenGL and no display (`render/stills.py`, `render/core.py`). An `.xbf` or a
STEP is read by cad-occt there and its parts meshed at once on threads (each part's mesh the same bytes alone or
not); what the read made -- the structure as a page reads it, each part's mesh, the faces left without
triangles -- is kept in the cache folder's folder for the file (`documents/<id>/stills/`, one file a version named by
the digest of the file's bytes and of the reader: cad-occt's version, sources and library, the tessellation), written
whole beside its place and moved over it, so two commands at once each keep a whole one; a file's folder keeps the
two versions used last, and `cad cache prune` removes it by its rules. A file unchanged is read back and nothing is
meshed. A mesh file or a robot is read by its reader (`formats/`). The picture is the OCCT stills' scene (the modes,
the camera fit, clip and caps, grid, Explode, the pose, hidden and isolated parts, the ink and the measurements,
Preview's studio, floor, shadow and tone, a transparent or flat backdrop, `renderScale`, the padding and the tight
frame), described as one scene and drawn by `cad_occt.render` (`vc_render`: rasterized at 8 samples a pixel and
brought down, in bands of rows on the cores the machine has, the same bytes on any of them). The light the renderer
makes of the look's environment (its cube map, and each specular texel a still has baked) is kept too
(`stills/light-<name>.env`, named by the digest of the image, its decoding and the reader; `core.LIGHT`), written
whole the same way when a still baked a texel it lacked, so a command after the first neither decodes nor bakes again;
the PNG is deflated in pieces on threads, the same bytes on any number (`context.encode`). It matches the OCCT
stills' goldens to the same bound (`test_render_software.py`). What it does not draw yet (`core.NOT_YET`) is drawn by
OpenGL as before, said nowhere: a DXF, a part's textures (a textured GLB) in a regular view, a picture past 2^26
samples, a file cad-occt does not read here, and a document named by its id (the engine holds it, and only the
engine knows its file). What Preview does not draw -- a
part's textures, the model seen from under the floor -- is refused in one line naming the regular views
(`core.PREVIEW_REFUSED`).

**The OCCT stills.** A document is drawn by OCCT's own OpenGL renderer from the engine's meshes
(`render/`): one presentation per part and look, each
instance a connected object of it; the modes, the camera fit, clip, grid and Preview are the
page's, Explode is the viewer's layout ported to Python (held to the viewer by one golden its own
scene made), and the annotation's ink and the measurements are drawn over the picture. Through the daemon, a served document a snapshot asks
for gets a render process of its own, started on its first picture and holding the document --
each part's buffer from the daemon's one mesh cache (nothing meshed again), its OCCT shapes, a
scene and its presentations on a hidden OpenGL context: a picture of it is a frame of that
process, answered as PNG bytes that the verb writes to OUT (tom: about a tenth of a second). A
picture of a version the process does not hold -- a model built again, a file rewritten -- sends
it that version first, with the buffers of the parts it lacks: the parts it shares with the last
keep their shapes, the new ones are made, and its scene is made again. It goes
with the daemon, and after a picture that leaves it over the workers' memory cap it says so
(`retired`) and exits. `daemon=False`, and a model's own document in its worker, draw in that
process. The context is a hidden window: Cocoa on macOS, a hidden window on Windows, and on Linux an
X server's -- the OCP wheels draw through GLX alone, so there is no context without one. A Linux
still draws on its request's `DISPLAY`, else on the engine's ([display.py](../display.py)): a render
process (`Service.draws`) is started with it, and a model's worker is told it with the export that draws
(`worker.told_display`) -- the daemon's own `DISPLAY` and `XAUTHORITY`, else an Xvfb's the daemon starts
at the first picture where `Xvfb` is on PATH (a cookie of its own, which only this user can read) and
stops with it;
where none can be made the engine fails the picture (`snapshot.NO_GL`). The caller then draws it itself where it
can (`snapshot.drawable_here`: the kernel in its process and a context it makes, on its own `DISPLAY`), saying so
on stderr -- a held document's picture from an xbf the engine exports to a temporary folder --; a `cad` command
that carries no kernel but has a display (`xvfb-run cad snapshot ...`) runs the same snapshot in the
installation's base from its own process, which draws it so (`cli._drawn_elsewhere`); and with neither the
snapshot fails, naming what to install. Nothing is written but OUT.

`SRC` may also be a file the viewer opens that is no document, each read by its reader
(`formats/`) and drawn by OCCT in the same look, through the daemon by a render process of its own
per file (read again when a file it read changes) or with `daemon=False` in this process:

- **A mesh file** (`.stl`, `.3mf`, `.glb`) becomes a structure and part buffers as a document's are,
  so the modes, the camera fit, the grid, clip, Explode and the annotation are a
  document's. Each mesh carries the viewer's normals (creased at 30 degrees up to 10,000
  triangles, else flat) and its feature edges (three's `EdgesGeometry` at 16 degrees: the folds,
  the open rims), which Solid and the line modes draw. An STL is one part in the look's fill, its
  numbers millimetres; a 3MF is its objects placed by its build in its unit, each triangle in its
  colour group's or base material's colour (a slicer's generated default is none), a base
  material's `pbmetallic` its finish; a GLB is read by OCCT's glTF reader into an XCAF document --
  its node tree, its meshes, each primitive's material (with the extensions the engine writes:
  IOR, transmission, clear coat, anisotropy, emissive strength) and its base colour texture,
  drawn on its texture coordinates in the lit looks. `--pose` is refused: a mesh has no
  mechanism.
- **A robot** (`.urdf`, `.srdf`) is its link visuals' meshes (STL, 3MF and GLB files, a
  `package://NAME/...` one in the ROS package the description is in: the nearest folder above it
  named NAME or holding a `package.xml` that names it, as the viewer finds it too; a
  box, cylinder or sphere made and meshed by the kernel), each in its colour. Solid and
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
  (mimic joints and four-bar linkages followed, the linkage solved as `fourBarCoupling.js` solves
  it) where the viewer opens the robot -- every control at zero, an SRDF's `home`
  group state over that. `--pose` names an SRDF group state (`group/name`, or a name one group
  has), or gives joint values (degrees, metres) over the opening pose; an unknown joint, a joint
  that is no control and a value past its limits are refused by name.
- **A drawing** (`.dxf`) is drawn as the viewer's DXF pane draws it, from what cad-occt reads of it
  (`vc_drawing`, read in the server's reader process, `serve.Server.drawing`: the daemon's for its
  render process, a server of the snapshot's own without one): from above, fitted with its 16 px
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

`SRC` may be a document's id too: it is drawn from the document the worker holding it has,
served by a server of the worker's over its one mesh cache, whether or not the model declares an
xbf, and nothing is built. From Python, `cad.snapshot(handle, ...)` and `handle.snapshot(...)`
draw the document a model call returned, by its id, as it is held; `cad.snapshot(model, ...)`
with the decorated function itself builds it first, writing what the model declares (law 10), and
the snapshot nothing but OUT. A picture is never a declaration: no
decorator and no build flag draws one.
