# @cad/core

The shared JavaScript half of text-to-cad: everything the distribution and its
clients need to turn the meshes the engine made into pixels and motion.
Source builds to ordinary ESM and package-owned declarations in `dist/`.
Apps and UI consume compiled exports; the OCCT parity bench bundles the
headless entry into a snapshot page of its own, outside the Python
distribution. Consumers neither alias
this package's source nor supply ambient module declarations.

**May depend on:** Three.js, three-mesh-bvh, meshoptimizer and framework-independent
helpers. Never React, ReactDOM, Electron, Next.js, UI or application source.
Browser entry points never import Node-only code.

**Consumers:** `@cad/ui`, the docs, web and CAD (`apps/mcp`) apps, and the parity
bench's bundler.
`@cad/core/client` communicates with `cad._viewer` over HTTP; this
protocol relationship never imports Python or discovers an interpreter.

## The laws that live here

- **Viewer three-input law**: a client renders from the file, what the server
  resolved of it, and the bytes the engine made — never source, never a build (a robot description is resolved in
  the page from its files, by the engine's former resolver ported and held to its record: below). A
  kernel document (a model's `.xbf`, an `.xbf`, or a STEP) is what its backend makes of its file's bytes (a STEP's
  own) with `packages/libcad`'s core: its structure and one buffer per part
  (`lib/xbf/xbfDocument.js`), with its mechanism, its configurations and motions
  as definitions, and per occurrence what its appearance resolves to (material,
  finish, base colour, opacity). A DXF is its drawing, made by its backend with the same core
  (`lib/drawing2d/drawingDocument.js`); the page reads neither file itself. The page reads nothing beside the document but its version and what only a
  live engine knows of it (whether each parameter can be written back). A
  document ships no code, and no adjacent file is discovered or fetched. The code in this package must be
  writable against exactly those inputs. The engine document's scene
  (`lib/xbf/xbfScene.js`) places one group per instance over its prototype's buffer and
  wears the colour and material the structure gives it (`xbfLookParameters`); it decides no
  precedence of its own and never mutates the document. Materials are read-only in viewers:
  the regular modes (Inspect) and Render honor
  authored color, finish and opacity, with scene settings supplying fallbacks.
  There are no session material overlays.
  Face finishes are independent of face colours: a material-only face assignment
  keeps its inherited instance/part colour while using its own finish.
  Authored finishes use a small fixed reflection fill in Inspect so metals
  remain legible. [inspectEnvironment.js](src/common/inspectEnvironment.js) owns
  its procedural texture; it loads no studio or external HDR asset.
- **Resource ownership**: a scene's sibling (Preview beside the editor) draws over
  its source's buffers and frees only what is its own; the source stays their owner
  and is disposed after its siblings. Mechanism:
  [docs/resource-ownership.md](docs/resource-ownership.md) §1.
- **Demand boundary**: no raycast accelerator is built until a ray reaches a
  component's bounds. Mechanism: [docs/resource-ownership.md](docs/resource-ownership.md) §2.
- **Reuse never changes what is exact**: recomposition and a prototype's geometry
  shared by its instances may reuse previous work, but neither may change exact
  geometry, persistent cache identity or occurrence identity. Canonical geometry
  trees carry no producer selection.
  Mechanism: [docs/resource-ownership.md](docs/resource-ownership.md) §3.
- **Workers are handed bytes**: the STL decode worker is handed a copy of a file's
  bytes, never an address or the page's own bytes; a request ended cancels its own
  work alone, and the worker ends once idle. Mechanism:
  [docs/resource-ownership.md](docs/resource-ownership.md) §4.
- **One view state, a mode and a grid**: `common/viewSettings.js` validates the
  display: a mode (Solid, Shaded, Parts, X-ray, Hidden line, Wireframe, Scribble), each a look
  at its own defaults with nothing to set, the Grid switch, and what modes share
  (appearance, camera, clipping, explode). Preview's own settings are kept apart
  from it, and Preview's look (Render) is no mode but asked for on its own
  (`preview`). `resolveViewSceneSettings()` maps the mode, or Render, into renderer
  groups, preserving the Viewer/snapshot policy boundary.
  Format capabilities are injected. There are no legacy display aliases or
  saved-shape migrations. The contract and rendering mechanism:
  [docs/render-pipeline.md](docs/render-pipeline.md).
- **Kinematics and choreography are data, independently**: the articulation
  player (`articulation.js`) plays a robot's articulation as the page's resolver resolved it —
  controls with their limits, joints with affine rows over the controls (and, where
  a joint follows its driver nonlinearly, a curve the resolver sampled from the
  mechanism's closed form, played by linear interpolation as a glTF sampler is),
  what a drag writes — by dot products into one motion per joint, which the robot's
  scene writes as the joint node's matrix; it mints no id, decides no default or
  ownership, solves no mechanism, and checks nothing the resolver checked. A GLB's clips
  are played as the file carries them (`lib/render/glbAnimationRuntime.js`, three's
  `AnimationMixer`), and an engine document's motions by `lib/xbf/xbfMotion.js`, whose
  `values(t)` is the engine's `mechanism.Timeline.values`: an evaluation is a pure function
  of t, so scrub, loop and seek are free. Neither runs model code, resolves names or checks
  anything the server checked, and neither references the articulation player.
- **One scene builder per file family, two callers**: a GLB, an STL or 3MF, a
  robot description (URDF, SRDF) and an engine document (an `.xbf`, or a STEP,
  which opens as one) are each drawn by ONE builder here
  (`lib/render/glbScene.js`, `lib/render/meshScene.js`, `lib/urdf/robotScene.js`, over
  `lib/urdf/loadRobot.js` and `lib/urdf/robotParts.js`, and `lib/xbf/xbfScene.js`, over
  `lib/xbf/xbfDocument.js`), which the viewer's renderer
  for that family and the OCCT parity bench's headless page (`common/headlessScene.js`)
  both call; the look they wear is resolved in one place (`resolveSceneSurfaceLook`,
  `common/sceneSettings.js`) and a robot opens at one pose: the opening of the
  articulation the page resolved for it (`lib/urdf/robotDescription.js`, played by
  `common/articulation.js`). The
  parity page therefore cannot draw one of them differently from the viewer (the engine's own
  stills are OCCT's), and none is flattened into mesh data for a render. They are cut, exploded and measured the same
  way in both, too: Clip through `lib/viewer/sceneClip.js`, Explode through the scene's
  `setExplode` (`lib/viewer/sceneExplode.js`, a GLB's), Measure's snapping through
  `lib/viewer/meshMeasure.js`, every number in the FILE's unit (`lib/viewer/sceneUnits.js`)
  and a mesh's measurement marked approximate. What a file's view offers is one rule,
  `viewFeaturesForKind` (`common/viewSettings.js`). `npm run check:boundaries` holds both callers
  to the shared modules. The docs hero is a GLB, read by `lib/render/glbMeshData.js` and played by
  `lib/render/glbAnimationRuntime.js`, the viewer's own GLB path.
- **Direct GLB stays native**: a direct GLB is its glTF scene graph (nodes, skins,
  morph targets, authored materials) with its translation, rotation, scale, skin and
  morph-weight tracks for a Three `AnimationMixer`, in the viewer and in a snapshot.
  Explicit glTF Standard and Physical materials keep their PBR finish in regular
  shaded views and Preview, with the fixed Inspect reflection fill; a primitive
  without a material keeps the viewer's fallback. Parts and X-ray remain intentional
  overrides. World attenuation distance is converted once from metres to CAD world
  units on load; thickness stays mesh-local and the file bytes stay untouched.
  Its documents are mutable, uncached, and explicitly disposed by their one owner; a
  bounded load-time pose sample supplies a stable framing estimate rather than
  resizing the stage during playback.
- **3MF display materials stay authored**: scalar base-material metallicness,
  roughness and display-colour alpha survive decoding per material subset. Regular
  shaded views and Preview retain explicit finishes, with the fixed Inspect reflection
  fill; STL, unmaterialed and colour-only 3MF surfaces retain their fallback finish.
  Parts/X-ray/Flat overrides are reversible. Mechanism and supported extension scope:
  [docs/render-pipeline.md](docs/render-pipeline.md).
- **No shipped bytes**: core neither meshes nor writes an export. The engine
  meshes every part with OCCT in its warm worker and writes STL, 3MF and GLB itself;
  core reads those meshes and draws them. The GLBs its tests and the UI's open
  are files the engine wrote, and one compressed sample (`lib/render/fixtures`): no
  JS writes a GLB but one, a robot primitive's (`lib/urdf/primitiveMesh.js`) for a description resolved in the
  page, which is the engine's former mesher ported and writes its GLB to the byte.
- **Loud failure**: unresolved refs, unknown labels, and unknown presets
  throw with the known set listed; nothing renders a plausible wrong frame.

## The shape of the package

```
src/
  client/          # CAD service contracts and the HTTP adapter; the Documents interface's
                   #   backends: engineDocuments.js (a local engine's, its bytes through
                   #   fileCache.js, its changes from a host's events port, applied by
                   #   eventFeed.js: eventSocket.js is the web's); exports.js: a stored
                   #   document's exports, written by its backend
  prompt/          # typed context bundles, identity/targets and pure serialization, and
                   #   snapshotPacket (a Quick Edit's snapshot packet, made in the page)
  connect/         # the shape of a hosted service's guide to connecting an agent app (every
                   #   app, its one action, its steps and its first prompt): plain data the
                   #   service makes, which a page renders and a viewer's home reads back
                   #   from JSON (`@cad/core/connect`); it names no app
  common/          # rendering + runtime entries shared by every consumer:
                   #   renderModel/renderOptions (interactive canvases, the docs
                   #   hero), renderMeshScene (the parity page's stills),
                   #   headlessRenderEntry (that page's entrypoint), headlessScene
                   #   (a GLB, mesh, robot or engine document job read as its
                   #   document and drawn by its family builder), articulation (the page's articulation,
                   #   played), sceneSettings (shared CAD/Render contract),
                   #   camera, themeSettings internals, displaySettings,
                   #   animationClock (the playback transport)
  lib/             # subsystems: derivedClient.js (what a backend makes of a kernel document
                   #   or a drawing for a page, read over /api/derived), xbf/ (a kernel
                   #   document: its structure and XBM2 part
                   #   buffers, read from what its backend makes of it, the names
                   #   it asks for them by, scene, look, kinematics and motions),
                   #   render/ (a mesh file read from its document and decoded,
                   #   kept in one bounded memory of decodes, meshDocument.js;
                   #   the GLB and mesh scene builders), viewer/ (exploded view,
                   #   part highlight, the surface look, the scene contract),
                   #   urdf/ (a robot read from its document: its description
                   #   resolved with no engine and its meshes read, loadRobot.js;
                   #   the robot parts and scene builder, played by
                   #   common/articulation),
                   #   drawing2d/ (a DXF's drawing, read from its backend ->
                   #   Canvas 2D, text by fillText:
                   #   fit/pan/zoom maths, batched Path2D, screen-width strokes),
                   #   kicad/ (a KiCad board's and schematic's plot payload made in
                   #   the page from the files' text: the one reader of either,
                   #   held to its goldens in kicad/harness;
                   #   run in a Worker held to a deadline, plotWorkerClient.js),
                   #   cadRefs (the ref grammars: the engine's, for an .xbf
                   #   and a STEP, parity-tested against engine/refs.py;
                   #   a label, for any other file), documentPages (a
                   #   document's page in the viewer's origin, `/p/<id>`: the
                   #   one place a document's address is spelt and read)
scripts/           # chunk-ids.mjs (the pages' builds: a chunk's debug id) and
                   #   source-maps.mjs (the pages' builds: maps into the packages'
                   #   src/), beside the package's own build and test runners
docs/              # subsystem docs (the map below)
```

Contract mirrors that must stay in lockstep (each has a sync test):
`lib/cadRefs.js` ↔ `cad/_engine/refs.py` (an engine document's refs, an `.xbf`'s and
a STEP's: their parse and their canonical spelling), one fixture, `lib/cadRefs.parity.json`,
which also holds the element names (`elementNameCases`) that the engine's `ELEMENT_NAME`
(`cad/_engine/kernel/trace.py`) must accept (`test_naming.py`). `lib/kicad/` has no mirror: it is the one reader of
a KiCad board and schematic, held to its goldens in `lib/kicad/harness/`, which `scripts/generated/kicad-goldens.mjs`
writes and checks.

Where the mechanism is written:

| Document | Covers |
|---|---|
| [docs/render-pipeline.md](docs/render-pipeline.md) | The family scene builders and the staged render (`renderModel` → `captureModel`), the unified display state, the two lighting recipes, the photographic rig, display modes and CAD edges |
| [docs/resource-ownership.md](docs/resource-ownership.md) | Ownership and disposal, the selector/BVH demand boundary, reuse across a rebuild, the decode worker pool |
| [docs/documents.md](docs/documents.md) | How a page reads a document: the Documents interface, its backend, the page's memory of files and a host's store behind it, the events port, a type's reader |
| [docs/workspace-services.md](docs/workspace-services.md) | The CAD service and the workspace a page holds, and what a Worker is handed |
| [src/lib/render/fixtures/README.md](src/lib/render/fixtures/README.md) | The GLB fixtures the core and UI suites open, and how each is regenerated |

## Public modules and lifetimes

Use `@cad/core/client`, `/connect`, `/common/*` and `/lib/*` exports.
A host with an engine constructs two things over the fetch it sends every request with and its ONE events port
([workspace services](docs/workspace-services.md)): `createCadClient({ origin, fetch, events, store, given, derived })`, the
renderers' service (`CadService`: its `documents` and its `events`), and `createWorkspace({ origin,
fetch, server, events, inline, given })`, everything else the engine holds, over its `/api` routes. Construction is
inert, and neither asks anything on a timer: what changes is heard on the events port. The client's `exports` service
(`client/exports.js`) asks the session's epoch, submits idempotent jobs, follows their status on the events port
where it has one and names a ready job's file URL (`fileUrl`). It starts no download; the host hands that URL to the
browser. The workspace carries what every CAD view asks of its engine, so each host reaches it the same way: who the
engine is and the features it has here, as data (`server`, its `features`: `GET /api/server`), the home (`home(place, { q
})`: `GET /api/home`, one read of a place -- its rows, the project's leading files below it in `recent`, the projects,
whether it is `truncated`, and its `revision` -- and `star`, `opened`, `keepPicture`: `POST /api/home`, the engine
drawing an opened document's picture and counting its parts itself, but a board's or a schematic's picture, which the
page draws and keeps by the version of the document's own file), a row's picture (`picture(row)`: `GET /api/documents/<id>/thumbnail?v=<row.picture>`, or its bytes where
`inline`), a document deleted (`remove(id)`: `DELETE /api/documents/<id>`, a refusal thrown with its `code`), the
person's settings (`settings.read()`, `settings.write(change)`, each asked as it is called), the service read again
(`engine.read()`), and a member for each feature a service may have, null where this one has none of it: Send
feedback, where the service offers it to whoever asks (`feedback.send(report)`: the person's report, which the
service forwards to the project's API, answering its `id` or rejecting with a `CadFeedbackError` that carries the
status and a 429's `retryAfter`; `feedback.context()`, what the service adds to it); a
computer's own actions (`computer`: Import's `pick('file' | 'folder' | 'any', { start })`, a folder's chooser
opening in `start`, either where `pickAny`; `reveal(path)`; the page's `link()`; each null where this computer has
none of it; and `file(id)`, the file a document is), Open in (`openIn.apps(id)`, `openIn.open(id, target, app)`),
the projects (`projects.add(folder)`: the project it already is, or is inside, where it is; `projects.remove(id)`),
cad's update (`update.run()`, `update.dismiss(at)`), what the page did for telemetry (`usage.activity(...)`) and an
account (`account`: `who()`, `signOut()`, `share(id, shared)`, `guide()`, and its addresses: `home`, `manage`,
`contact`, `install`, `signin(next)`, `report(id, origin)`); `watch({ places }, onChange)` tells every revision of the places it
names as the engine says it (the watcher compares it with the read it shows: the workspace keeps nothing of a place),
the engine's facts, the settings and the connection as the events port says them, and nothing to a watch once it is
stopped. Every change carries the viewer's
guard header. A host reports its page's crashes
with `createCrashReporter(send, { fileOf })`, which makes each with `crashOf` (a
cancellation, an `AbortError`, is none) -- the
error's type and its script frames, oldest first, never its message, a value or a
URL (`fileOf` names a script by its file's own name, `scriptFileOf` by default, and
a frame in one of the page's own chunks also names its debug id, from the table the
page's build wrote, `__cadChunkIds`) -- and sends each distinct one once a page, a few
at most; `listenForCrashes(report)` hands it the page's uncaught errors and rejections. A page's build stamps each chunk with the id its text and its source map decide
(`@cad/core/chunk-ids`, a Node module the builds import), never the bundler's,
which names the code alone: PostHog keeps one map an id. That map leads into the shared
packages' `src/`, not their `dist/`: the build loads their modules with the maps their own
builds wrote (`@cad/core/source-maps`), and fails if a chunk's map still ends in
compiled code. Each page's build also writes `THIRD_PARTY_LICENSES.txt` beside it
(`@cad/core/third-party-licenses`): every `node_modules` package its chunks and its
workers' chunks hold, by name, version and declared licence, with the licence text the package
ships, and a build fails on a bundled package that declares no licence. `dispose()` aborts
requests and lets the files on screen go. A body longer than a host's transport carries in one reply is the
transport's to carry in parts, and the client sees it whole. Request
failures retain operation, URL, method, kind and HTTP status for host-owned
error presentation.

Files are named by absolute path, and every document by its id: a page goes to a document by its id, and asks for one
by its file's path only to learn its id (`documents.open(path)`, `GET /api/documents?path=`; one the engine lacks is an
`isMissingFileError`, with the path of the file it was where the engine knows it). A home's row carries its document's
`id`, by which rows join: one file however its path is spelled (a symlink, a case variant) is one row. A row names the
project it is in by its id and its path below the project's root (`project`); a document names it in full, with the
folder it is in below the root (`local.project`). A file that is no document has no `kind` and no picture or star, and
is opened in an app with `openIn`; a folder of a project's place is a row too (`folder: true`), and a file the engine
lists that is not there is `gone`.

`CadService` exposes its `documents`. A document reaches a page through ONE interface whatever holds it
([docs/documents.md](docs/documents.md)): `documents.open(ref)` answers a `CadDocument` -- its id, kind, name, files
(each with its size and opaque version), version, `read(name)` a file's bytes, `watch` where it can change, and, where
its type and backend have them, parameters (a preview at other values), exports, what its backend makes of it for a
page (`derived`) and what this computer knows of it. It is the one thing the page knows of where a document comes
from: the page parses no URL and builds none. An engine's client reads it by the engine's document routes
(`client/engineDocuments.js`: `GET /api/documents/<id>` or `?path=`, its files at `GET /api/documents/<id>/file?name=`)
with the client's own fetch, through the page's one bounded memory of files keyed by document, name and version
(`client/fileCache.js`, with the host's store behind it where it gives one: `store`), its changes heard from the
host's events port (`events`: the web's one socket per tab, `client/eventSocket.js`; the CAD app's sync; each answer
applied by `client/eventFeed.js`). Its HTTP adapter owns the protocol; renderers consume documents and what their
readers make of them.

A kernel document is read in the page (`loadXbfDocument(document)`) a piece at a time: its structure, each part's
XBM2 buffer (a part once per geometry key across versions, previews and documents, held in the page's memory) and an
element's facts. Every piece is its backend's (`CadDocument.derived`, a `CadDerivedStore`: `read(producer, kind,
ids)`), and only a backend that makes them (`makes`: a local viewer's, `createEngineDerived`,
`lib/derivedClient.js`, over `/api/derived`; the CAD app's alike through its tunnel) is read: the document's
structure and every part's mesh are made by the document's reader where its store holds none, and the page asks again
while they are being made, derives none of them and writes nothing back. A parameter preview a local viewer serves is
one such document. A piece the version the page holds no longer has is the document moved, and it is opened again
(`DOCUMENT_MOVED`); a document its backend cannot read, or a piece that does not read in the page, is refused as
unreadable (`DOCUMENT_UNREADABLE`, `lib/unreadable.js`). A document whose backend makes none of it is not read here.

Every server of pieces answers one read alike, held to one table (`lib/xbf/derived-wire.json`). A piece is named by
its kind and what it is of: a structure by its file's version and the name it is read under, a part's buffer by its
geometry key and tessellation, a part's whole element table (every face's, edge's and vertex's facts, which a backend
that makes pieces makes at the page's first pick in the part) as its buffer is, a fact by its part's key, its kind and
its ordinal (`derivedId`). The document's file is never read for it, and one read again asks for nothing it was given
before. Its exports are its backend's (`exportBytes` asks it). A DXF is read alike
(`loadDrawingDocument(document)`): its drawing (`cad_drawing`, schema 4) read from the backend that makes it (kind
`drawing`, of its file's version). An element's facts are asked when a person asks (the document's `facts(key, kind,
ordinal)`): of the backend that made the document, its part's table read once. No client reads model source or
starts a source build. Its regular modes are drawn in the page's own look, the same for every host
(`xbfPageLook`, `lib/xbf/xbfLook.js`): this build's record of the engine's (`look.generated.js`, pinned to it by cad's
tests) and the environment image the page's build holds, which the host provides once
(`provideXbfLookEnvironment(read)`); no engine is asked for it.

A robot description is resolved in the page, on every host, by `lib/urdf/robotDescription.js`
(`resolveRobotDescription`, over `robotFileSet`): the engine's former viewer payload ported with the readers and
validators under it (`urdfValidation.js`, `srdfValidation.js`, `meshReference.js`), refused where and as the engine
refused it. It reads the robot's document (`loadRobotDocument(document)`, `lib/urdf/loadRobot.js`), whatever its
backend: its files are every file the robot is drawn from (an engine's: every file the engine reads of it, wherever it
is), and its `facts` what resolves the names a
description holds (an SRDF's `urdf`, each ROS package's folder in `packages`, the file each absolute reference names in
`references`, each file there that no page reads in `unsent`, each file a share left out in `leftOut`). The
descriptions are read as the resolver asks for them; it names each mesh file by its name among the document's files
and each primitive by `robot-primitive:<sha256>` (its GLB, made in the page), and every mesh is then read by that name
and decoded (`lib/render/meshDocument.js`), into the part list its scene is made from. A robot changes when any of its
files does (the document's version covers them all); read again with what it was and the document it was read of, it
reads only what moved: its descriptions where one it read moved, each mesh whose file did. Its
numbers are Python's (`pyForms.js`: `float()`, `round(x, 12)` to even, `%g`, `repr`, CPython's `hypot`, to the bit)
and a primitive's GLB the engine's to the byte (`primitiveMesh.js`), so it has the engine's digest. Its XML is read
by the platform's `DOMParser` (jsdom's in Node's tests). The command line keeps the engine's reader for its stills
and inspection. The resolver is held to the engine's record by one fixture, `lib/urdf/__fixtures__/descriptions`
(the descriptions, among them juno's and lyra's and the robots of the engine's former payload tests, and
`expected.json`, what the engine resolved each to before the page became the one resolver), which
`robotDescription.test.js` holds it to, every number within one unit of its twelfth decimal or 1e-9 of itself.

A Quick Edit's message names each file on the engine's computer by its absolute path. The page makes a Quick Edit's snapshot packet itself (below), and asks the
engine nothing for it. The annotation format, and
the code that draws an annotation in a scene for the viewer and for a snapshot alike, is
`common/annotation.js`, which reads a packet's shortened marks as the page's own: one with no id takes one
by its place, `touches` may be selectors, and an area with no triangles is its outline, drawn as a closed line
as cad's own stills draw every area.

Inspect and Render each resolve their fixed scene base. Legacy host theme input
cannot replace either base.

## Working on core

From the root workspace run `npm ci`, `npm run build:packages`,
`npm test --workspace @cad/core` and `npm run check:boundaries`.
Rebuild compiled packages after shared edits; apps resolve `dist/` exports.

The Node test runner collects `*.test.js` and `*.test.mjs` under `src/` and
`scripts/`. It overlaps process startup and fixture reads with a concurrency
floor of four. Tests use synthetic or test-owned fixtures, fake clocks for
scheduled work, and tolerances appropriate to the behavior under test.

Changes consumed by the bundlers require `scripts/bundle/bundle.sh`, followed
by `scripts/bundle/bundle.sh --check`. Generated runtimes are wheel build
outputs; the source here remains the reviewable implementation. Do not change
canonical release versions during normal development.

## Portable prompt context

`@cad/core/prompt` exports lightweight non-React bundle/reference types,
runtime validation and canonical text serialization: `formatPromptContextText`, the
parts as lines, and `formatPromptMessage`, the one message a Quick Edit is — what the
person wrote, then `File:`, `References:` and each attachment, inline where it is text (a Quick Edit's
snapshot packet) or, for one that travels as a file, by its label and path. That message, its parts and Copy
References name every file by its absolute path (`promptAddress`: a model's `.xbf` as every other file; a link as it
is), so it reads the same wherever the agent reading it works. Text, typed resource
references and attachments travel in one ordered, immutable snapshot with an
operation ID; attachment relationships name reference parts, and an attachment's
optional `label` ("Annotation") names it in that message. Text ranges use
zero-based UTF-16 coordinates with an exclusive end. CAD targets retain the
existing selector grammar and document revision, without interpreting a code
range as a CAD fragment; a document named by its link (`url`, a shared model's page), whose kind the link does not
say, takes selectors of either grammar, written as the engine writes them (`<url>#<selectors>`), which leaves a
label as it is. Apps own clipboard/draft delivery, MIME/size limits and
acknowledged outcomes: `PromptContextPort.deliver` hands a context to its destination
(`added`, `copied`) and `send`, where a host has a chat to post to, posts it as the
person's message (`sent`); this package never submits a prompt or knows a session.

A Quick Edit's snapshot packet is the page's, the same code for every host (`prompt/snapshotPacket.js`), and made only
of a file whose document type cad draws stills of (its registry entry offers `snapshot`): a KiCad board's or
schematic's Quick Edit is the note, its `File:` and `References:` lines, and no packet:
`snapshotPacket({ input, type, views, annotation, references })` is what `cad snapshot --job` draws
again — a job per view (its `camera`, and its `display`, `kinematics`, `jointValues`, `animation` and
`selection` where it has them; a 3D view's `output` framing, a drawing's none; its picture by its `label`
and size, never a path), `references` where the view's packets carry them, the ink, and the parts hidden and isolated where it was
last drawn — shortened: a mark's points to a quarter of a pixel of the view it was drawn in, each view's camera
two decimals finer, a stroke within half a pixel of its line (Douglas–Peucker), a mark without its id or a default,
an area its outline alone, and what a mark touches and the parts a view hides by their selectors within the file. `input` is the file's
address as `File:` names it, so the same views and ink on a local and a shared page make packets that differ
in it alone. `snapshotPacketText` is the packet as a message carries it, inline and whole: compact JSON in ASCII
alone, with no character a single-quoted argument ends at (an apostrophe is written `\u0027`, and every character
that is not ASCII its escape too, PowerShell's typographic quotes, U+2018 to U+201B, among them), so `--job
'<packet>'` pastes as one argument in bash and PowerShell alike, and `'<packet>' | cad snapshot --job -`
carries it whole where Windows PowerShell 5.1, which takes the double quotes out of a program's arguments, pipes
ASCII by default.

A KiCad board or schematic is drawn from the payload of [plot-payload](docs/plot-payload.md), which the page makes
itself from the project's files: no host is asked for a plot. It is a `CadDocument` as every document is
([documents](docs/documents.md)): its files are the board and the `.kicad_pro` beside it, or a schematic's sheet, its
project file and every other sheet of its hierarchy, by their paths from one folder, and its version theirs together,
so a sibling's save is a new version of the document. `plotKicadDocument(document, { plotter, sheet, index })`
(`lib/kicad/kicadDocument.js`) reads them (`read(name)`: an engine's through the page's one memory of files, so a file
whose own version did not move is not read again) and hands them to the page's reader, which answers the payload (a
schematic's `sheet` alone, `index: false` without its index). The reader (`lib/kicad`) runs in a Worker (`plotWorkerClient.js`, started as every
Worker here is, so each host's build bundles it), one request at a time, each file decoded as the engine read it
(UTF-8, nothing replaced, a byte-order mark kept); a request past its deadline (`kicadPlotDeadline`: a minute, and
two seconds a megabyte more) ends its Worker and is refused with `KICAD_PLOT_STOPPED`, as one given up on ends it
too. `lib/plot2d` draws its layers; `lib/board2d` handles picking and nets; `lib/board3d` stands the
bare board in 3D for a presentation render, the viewer's Preview (a slab cut to the outline, casting shadows, its
faces `plot2d`'s own pictures of the two sides as lit surfaces; three.js passed in).
