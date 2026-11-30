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
`@cad/core/client` communicates with `cad_server.viewer` over HTTP; this
protocol relationship never imports Python or discovers an interpreter.

## The laws that live here

- **Viewer three-input law**: a client renders from the file, what the server
  resolved of it, and the bytes the engine made — never source, never a build (a robot description is resolved in
  the page from its files, by the engine's former resolver ported and held to its record: below). A
  kernel document (a model's `.xbf`, an `.xbf`, or a STEP) is its file's bytes (a STEP's own), read in the page by
  the view core (`lib/xbf/viewCore.js`, the WebAssembly module
  `packages/cad-occt` builds): its structure and one buffer per part derived from those bytes
  (`lib/xbf/xbfDocument.js`), with its mechanism, its configurations and motions
  as definitions, and per occurrence what its appearance resolves to (material,
  finish, base colour, opacity). A DXF is its file's bytes too, drawn in the page by the same core
  (`lib/drawing2d/drawingDocument.js`). The page reads nothing beside the document but its version and what only a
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
- **Worker leases**: the GLB and STL decode workers are leased by render
  sessions; releasing one owner never cancels another's work, and the last
  release retires the worker and its pending work. Mechanism:
  [docs/resource-ownership.md](docs/resource-ownership.md) §4.
- **One view state, a mode and a grid**: `common/viewSettings.js` validates the
  display: a mode (Solid, Shaded, Parts, X-ray, Hidden line, Wireframe), each a look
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
  client/          # CAD service/resource contracts, HTTP adapter and worker tickets,
                   #   engineDocument.js: an engine's kernel document's source,
                   #   bundle.js: the same service over a view bundle, with no engine,
                   #   localFiles.js: over one document from files in hand (kernelFile.js:
                   #   one kernel file), kicadDocument.js: a KiCad board's or
                   #   schematic's project files on every host, share.js: a share
                   #   opened by its link, viewcore.js: a kernel document's exports
                   #   made in the page (a share's, a file's)
  prompt/          # typed context bundles, identity/targets and pure serialization, and
                   #   snapshotPacket (a Quick Edit's snapshot packet, made in the page)
  common/          # rendering + runtime entries shared by every consumer:
                   #   renderModel/renderOptions (interactive canvases, the docs
                   #   hero), renderMeshScene (the parity page's stills),
                   #   headlessRenderEntry (that page's entrypoint), headlessScene
                   #   (a GLB, mesh, robot or engine document job through its
                   #   family builder), articulation (the server's articulation,
                   #   played), sceneSettings (shared CAD/Render contract),
                   #   camera, themeSettings internals, displaySettings,
                   #   animationClock (the playback transport)
  lib/             # subsystems: xbf/ (a kernel document: its .xbf read by the
                   #   view core in Workers, its structure and XBM2 part buffers,
                   #   the browser's cache of them, scene, look, kinematics and motions),
                   #   render/ (format mesh loaders; the GLB and mesh scene
                   #   builders), viewer/ (exploded view, part highlight,
                   #   the surface look, the scene contract), urdf/ (a robot
                   #   payload's meshes loaded; the robot parts and scene
                   #   builder, played by common/articulation; a description
                   #   resolved into that payload with no engine),
                   #   drawing2d/ (a DXF's drawing, read by the view core
                   #   in a Worker and kept by its file's digest ->
                   #   Canvas 2D, text by fillText:
                   #   fit/pan/zoom maths, batched Path2D, screen-width strokes),
                   #   kicad/ (a KiCad board's and schematic's plot payload made in
                   #   the page from the files' text: the one reader of either,
                   #   held to its goldens in kicad/harness;
                   #   run in a Worker held to a deadline, plotWorkerClient.js),
                   #   cadRefs (the ref grammars: the engine's, for an .xbf
                   #   and a STEP, parity-tested against engine/refs.py;
                   #   a label, for any other file), documentPages (a
                   #   document's page in the viewer's origin, `/<id>`: the
                   #   one place a document's address is spelt and read)
scripts/           # chunk-ids.mjs (the pages' builds: a chunk's debug id) and
                   #   source-maps.mjs (the pages' builds: maps into the packages'
                   #   src/), beside the package's own build and test runners
docs/              # subsystem docs (the map below)
```

Contract mirrors that must stay in lockstep (each has a sync test):
`lib/cadRefs.js` ↔ `cad/engine/refs.py` (an engine document's refs, an `.xbf`'s and
a STEP's: their parse and their canonical spelling), one fixture, `lib/cadRefs.parity.json`,
which also holds the element names (`elementNameCases`) that the engine's `ELEMENT_NAME`
(`cad/engine/kernel/trace.py`) must accept (`test_naming.py`). `lib/kicad/` has no mirror: it is the one reader of
a KiCad board and schematic, held to its goldens in `lib/kicad/harness/`, which `scripts/generated/kicad-goldens.mjs`
writes and checks.

Where the mechanism is written:

| Document | Covers |
|---|---|
| [docs/render-pipeline.md](docs/render-pipeline.md) | The family scene builders and the staged render (`renderModel` → `captureModel`), the unified display state, the two lighting recipes, the photographic rig, display modes and CAD edges |
| [docs/resource-ownership.md](docs/resource-ownership.md) | Ownership and disposal, the selector/BVH demand boundary, reuse across a rebuild, the decode worker pool |
| [docs/workspace-resources.md](docs/workspace-resources.md) | The workspace service and resource provider: where an engine document is read, worker tickets, nested glTF reads, cache generations |
| [src/lib/render/fixtures/README.md](src/lib/render/fixtures/README.md) | The GLB fixtures the core and UI suites open, and how each is regenerated |

## Public modules and lifetimes

Use `@cad/core/client`, `/common/*` and `/lib/*` exports.
Construct `createCadClient({ origin, fetch })` in a host. Its `exports` service
(`client/exports.js`) asks the session's epoch, submits idempotent jobs, long-polls their
status and names a ready job's file URL (`fileUrl`). It
starts no download; the host hands that URL to the browser. Construction is
inert; subscriptions start catalog polling, which the host's `shouldPoll` gates
(the web's pauses while its page is hidden). The client also carries what every
CAD view asks of its server, so each host reaches it the same way: the model
library (`recents`, `changeRecents`, `thumbnail`, `keepThumbnail`), Import
(`pick`: a file, `{ folder: true }` a folder, `{ any: true }` either where the server's
`pickAny` says one chooser takes both), Reveal (`reveal`), the person's analytics answer and language (`consent`, `language`), What's
new (`whatsNew`) and what the page did for
telemetry (`reportActivity`: a touch, a Quick Edit that went, or a crash); every
change (POST, PUT, PATCH or DELETE) carries the viewer's guard header. A host reports its page's crashes
with `createCrashReporter(send, { fileOf })`, which makes each with `crashOf` (a
cancellation, an `AbortError`, is none) -- the
error's type and its script frames, oldest first, never its message, a value or a
URL (`fileOf` names a script by its file's own name, `scriptFileOf` by default, and
a frame in one of the page's own chunks also names its debug id, from the table the
page's build wrote, `__cadChunkIds`) -- and sends each distinct one once a page, a few
at most. A page's build stamps each chunk with the id its text and its source map decide
(`@cad/core/chunk-ids`, a Node module the builds import), never the bundler's,
which names the code alone: PostHog keeps one map an id. That map leads into the shared
packages' `src/`, not their `dist/`: the build loads their modules with the maps their own
builds wrote (`@cad/core/source-maps`), and fails if a chunk's map still ends in
compiled code. Each page's build also writes `THIRD_PARTY_LICENSES.txt` beside it
(`@cad/core/third-party-licenses`): every `node_modules` package its chunks and its
workers' chunks hold, by name, version and declared licence, with the licence text the package
ships, and a build fails on a bundled package that declares no licence. `dispose()` stops polling, aborts
requests and disposes render sessions. Each render session owns its abort signal and
worker leases. A body longer than a host's transport carries in one reply is the
transport's to carry in parts, and the client sees it whole. Request
failures retain operation, URL, method, kind and HTTP status for host-owned
error presentation.
`serverInfo()` caches stable metadata; `serverInfo({ fresh: true })` performs
a new request so development restart polling observes identity changes and
connection failures.

Files are named by absolute path, and a document the engine holds by its id alone (a model's)
by that id. The catalog holds the documents on screen, each row carrying its document's `id`,
by which rows join: one file however its path is spelled (a symlink, a case variant) is one row.
`resolveEntry(file)` reads one, from `GET /api/v1/documents/<id>` for an id and `GET /api/v1/documents?path=` for a path (one the
server lacks is an `isMissingFileError`, in the engine's words for an id it does not hold),
`entryOf(file)` is the row the catalog has, and `createRenderSession({ file })` keeps the displayed
file's entry current as polling refreshes it. A cancelled or older request
cannot overwrite a newer file revision. `projects()` lists the folders a person opened as projects (no
documents: a project is its folder), `projectFolder(id, { path, q })` reads one folder of one, below its root (its
subfolders, then every file in it, rows as `recents()` reads them; a file that is no document has no `documentKind`,
`api`, picture or pin, and is opened in an app with `openInApps(id)` and `openIn(id, "source", app)`) or with words
searches everything below that folder, `openProject(path)` opens a folder as one (the project it already is, or is
inside, where it is), `removeProject(id)` forgets one, and `pick({ folder, start })` asks the desktop's chooser for a
folder, opening in `start`. A row names the project it is in by its id (`project`); an entry names it in full, with
the folder the document is in below the project's root (`project.folder`).

`CadWorkspaceService` exposes a scoped `resources` provider and, where it has a kernel document or a DXF, that document's
source (`engineDocument` answers a `CadEngineDocument`): its id and kind, the name it is read under, the view core
that reads it (`core`), its bytes (`read`: the bytes, the version they are, and what only a live engine knows of that
version), and, only where it can change, the wait for its next version (`next`). It is the one thing the page knows of
where a kernel document comes from: the page parses no URL and makes no request for one. An engine's client opens it
with `POST /api/v1/documents` and reads it at its kind's API (`client/engineDocument.js`: `GET
/api/v1/documents/<kind>/<id>/source` with the client's own fetch, its next version waited on at the version route);
a share's and a file's in hand have no `next`. The core is one per client (`createViewCoreAt`): its module is beside the page
(`/cad-occt/manifest.json`, naming the module by its digest, `cad-occt.<16 hex>.wasm`, and its SHA-256: cad's server
serves them from the cad-occt package, the share service from the viewer's build, which puts a copy there), read with
the client's fetch, so the CAD app reads it through its tunnel a range at a time. Its HTTP adapter owns the protocol; renderers
consume domain results and resource tickets.

A kernel document is read in the page (`loadXbfDocument`): its source's `read`, then the view core derives its structure and each part's XBM2 buffer, a part once per geometry key across versions,
previews and documents. What the core derives is kept in the browser (`lib/xbf/xbfCache.js`): in IndexedDB, one
database, its entries named by the core's build and by what they were derived from -- a part's buffer by its
geometry key and tessellation, its groups by its geometry key, a structure by the `.xbf`'s SHA-256 -- and let go
oldest-used first past 512 MB; where IndexedDB is refused (an opaque-origin frame, a private window) in memory,
for the page's life. A document read again meshes nothing it meshed before. A DXF is read alike
(`loadDrawingDocument`): its source's `read`, then the core opens it in an instance of its own (`vc_open_dxf`, its
budget the module's for a DXF's read) and answers its drawing (`vc_drawing`, schema 4), and lets it go; the drawing
is kept by the file's SHA-256, so the same bytes are drawn again without the core. An element's facts and a part's
groups are asked of the core when a person asks (the document's `facts(key, kind, ordinal)`, `groups(key)`). The
core runs in Workers (`viewCore.js`): the first holds every open document and answers picks; a document's parts
are meshed by as many as there are parts waiting, up to one fewer than the device's cores (at most 4; one on a
device of 2 GB or less), each of which lets the document go when its parts are done. A browser that cannot run it
(no WebAssembly, a Worker or a module refused) has the document refused with one error saying so
(`VIEW_CORE_UNAVAILABLE`). See [workspace services and resource
transport](docs/workspace-resources.md) for worker transfer, nested dependencies,
cache generations and the standalone static-HTTP default. No client reads model
source or starts a source build. Its regular modes are drawn in the page's own look, the same for every host
(`xbfPageLook`, `lib/xbf/xbfLook.js`): this build's record of the engine's (`look.generated.js`, pinned to it by cad's
tests) and the environment image the page's build holds, which the host provides once
(`provideXbfLookEnvironment(read)`); no engine is asked for it.

`openViewBundle(source)` (`client/bundle.js`) is the same service over a view bundle (a share's view of a
document, which `cad share` has the server write): the answers a page reads of one
document, as files, read with no engine behind the page from a `ViewBundleSource` -- a share's (`openShare`), or
`viewBundleMemorySource(files)`, the files held in the page -- each the bytes of a path of the bundle; a source's `dispose`, where it has one, goes with the
service's. It checks the manifest (`view-bundle/1`; a file not its listed size fails),
and answers the catalog (the one document, a file by `/<name>`), a kernel document's source and its exports made in
the page by the view core, a DXF's source (`document.dxf`, drawn by the core; a bundle an earlier release made holds
the server's drawing instead, `drawing.json`, which it still reads), a mesh file and the resources its loader reads, a
robot's files (`files/`, the manifest's `document.file` its description; `robotDocument`), which the page resolves
(below; a bundle an earlier release made holds the robot its server resolved instead, `structure.json`, which it still
reads), and a KiCad board's or schematic's project files (`files/`, the manifest's `document.file` its own), which
the page plots (below; a board in 2D alone: no `boardModels`, so its view has no 3D); a bundle an earlier release made
holds a board's `plot.json` and a schematic's sheets instead, which it still reads.
What needs an engine it leaves out ([workspace resources](docs/workspace-resources.md)).
`openLocalDocument({ path, files | read, list?, kind?, packages?, urdf? })` (`client/localFiles.js`), the local-files
host, is the same service over ONE document opened from files in the page's hands, with no manifest and no engine: it
makes the bundle in memory and answers its catalog of one (`/<name>`), with no `next`, its version a digest of what
it read. A kernel file (a STEP, an `.xbf`) is read by the view core, its exports the page's, its parameters read only,
its version its bytes' SHA-256, and a DXF is drawn by it alike; a mesh file (an STL, a GLB, a 3MF) is its `source.<ext>`, with the files beside it a
GLB names; a robot description (a URDF, an SRDF) is its files under `files/` as a share's view holds them -- the
description and every file the resolver reads of it (its paired URDF, a `package.xml`), each mesh file it names and
the files beside a GLB it names -- which the page resolves (below); they are found by resolving it once as it opens.
`files` maps paths to bytes or Blobs; `read(path)`
answers a path's bytes or null, `list()` its paths where it can (an SRDF's URDF is found beside it by listing, or
named by `urdf`); `packages` names a ROS package's folder for `package://`. A KiCad board (a `.kicad_pcb`) or
schematic (a `.kicad_sch`) is its project's files the page plots, under `files/` as a share's view holds them: the
board and the `.kicad_pro` beside it; the schematic's project file and every sheet of its hierarchy from the root,
found as the reader finds it (`lib/kicad/projectFiles.js`).
`openKernelFile({ name, bytes | blob | read })` (`client/kernelFile.js`) is it over one kernel file in hand.

A robot description is resolved in the page, on every host, by `lib/urdf/robotDescription.js`
(`resolveRobotDescription`, over `robotFileSet`): the engine's former viewer payload ported with the readers and
validators under it (`urdfValidation.js`, `srdfValidation.js`, `meshReference.js`), refused where and as the engine
refused it. Its host hands it the robot's files (`client/robotDocument.js`, `CadRobotDocument`): an engine lists them
(`GET <api>/project`: the files a share of the robot holds, with each ROS package's folder, the file each absolute
reference names and each file left out, and why) and sends each by its name (`GET <api>/source?name=`), the
descriptions read as the resolver asks for them and a mesh file named by its URL and version, which its view reads
when it draws it; a share's or a local document's are its bundle's `files/`. Its `resolve` names each mesh file by
its host's URL and each primitive by `robot-primitive:<sha256>`, which `robotResources` (`lib/urdf/loadRobot.js`)
answers from the page's memory; an engine's robot is resolved again at its files' next version (`next`). Its
numbers are Python's (`pyForms.js`: `float()`, `round(x, 12)` to even, `%g`, `repr`, CPython's `hypot`, to the bit)
and a primitive's GLB the engine's to the byte (`primitiveMesh.js`), so it has the engine's digest. Its XML is read
by the platform's `DOMParser` (jsdom's in Node's tests). The command line keeps the engine's reader for its stills
and inspection. The resolver is held to the engine's record by one fixture, `lib/urdf/__fixtures__/descriptions`
(the descriptions, among them juno's and lyra's and the robots of the engine's former payload tests, and
`expected.json`, what the engine resolved each to before the page became the one resolver), which
`robotDescription.test.js` holds it to, every number within one unit of its twelfth decimal or 1e-9 of itself.

`openShare(id, service)` (`client/share.js`) opens a shared view bundle (`cad-share/2`), whose link is
the share's address alone: the AES-256-GCM key every object of it is sealed with is derived from its id
(`deriveShareBits`: HKDF-SHA256 of the id's text, the salt `cad-share/2`, the info `key`), so no link
holds a key. `service` is the host's two reads of the share service (`ShareService`): `manifest()`, the
share's manifest, and `pack(id)`, one of its packs, each sealed (`IV || ciphertext-and-tag`, the IV 12
bytes, its AAD `cad-share/2 manifest` or `cad-share/2 pack <pack id>`). The manifest names the document
(`name`; the protocol's script that builds a model, `entry`, and what built it, `made`, each null, as cad shares no
code) and two maps of files by their paths, each with its size, its SHA-256 and the ranges of packs its gzip member
lies in, in order: the view bundle's (`view`) and the share's files (`files`: the file and its assets, which the
service serves as the share's zip, `/<id>.zip`), and nothing else. The page reads `view` alone: a read fetches each pack it
names once, kept while the share is open, opens it, joins the ranges, gunzips them (`DecompressionStream`)
and checks the size and the SHA-256. Every pack of the view is fetched ahead as soon as the manifest is
read, the ones holding `manifest.json` and `structure.json` first, `SHARE_PREFETCH` (6) at a time, and a
read's packs go ahead of the rest; a pack only `files` names is never fetched. Then the bundle opens with
`openViewBundle` (a kernel document's: its one file, `document.xbf` or `document.step`, read by the view core in the
page, which makes its exports too; a DXF's: its `document.dxf`, which the core draws), and disposing its service stops what the share still fetches. It fails with one of three codes:
`SHARE_DAMAGED`, a manifest that does not open or is not one, or a file not as it says;
`SHARE_UNAVAILABLE`, a pack the service did not give (the next read asks again); and
`SHARE_UNSUPPORTED`, a bundle this viewer does not open. A failure of `manifest()` (a share the service
has none of) is the host's, passed on as it is. `readShareAddress(href)` reads a share's page address:
its path exactly one share id (22 base64url characters), and its fragment `delete=<secret>` for the
delete page; any other fragment (such as an earlier link's key) is passed over, and any other path is
null. `isShareSecret` checks a delete secret's form.

`createHttpPromptFiles({ origin, fetch })` is how a Quick Edit's message names the files on the viewer
server's computer: `folders()` reads its workspace (`start`, the folder it was last launched in) and the
person's home from its description (`GET /api/v1/server`), which the message names each file from
(`displayPath`). The page makes a Quick Edit's snapshot packet itself (below), and asks the server nothing
for it. The annotation format, and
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
snapshot packet) or, for one that travels as a file, by its label and path. A context's `folders`
(`{ start, home }`, which the host says) name every file in that
message as `displayPath` does (`promptAddress`: a model by its id, a link as it is): relative to the
workspace, else `~/`, so the person's home is never in it; its parts, and Copy References, keep the absolute path. Text, typed resource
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
itself from the project's files: no host is asked for a plot. Every host serves the document as a `CadKicadDocument`
(`kicadDocument(file)`, `client/kicadDocument.js`): its project's files (`read`: the board and the `.kicad_pro` beside
it; a schematic's every sheet and its project file; by their paths relative to one folder, and the version they are
together), the plot the page's reader makes of them (`plot({ sheet, index })`: the payload and its version), and, only
where they can change, the wait for their next version (`next`, a kernel document's). An engine lists them (`GET
<api>/project`), sends each not held at its version (`GET <api>/source?name=`) and is waited on at the document's
version route, which it answers with that combined version, so a sibling's save is the page's too; a view bundle (a
share's, the files in hand) holds them under `files/` and has no `next`. `plotPayload(file, { sheet, index })` is the
plot's payload on every host. The reader (`lib/kicad`) runs in a Worker (`plotWorkerClient.js`, started as every
Worker here is, so each host's build bundles it), one request at a time, each file decoded as the engine read it
(UTF-8, nothing replaced, a byte-order mark kept); a request past its deadline (`kicadPlotDeadline`: a minute, and
two seconds a megabyte more) ends its Worker and is refused with `KICAD_PLOT_STOPPED`, as one given up on ends it
too. `lib/plot2d` draws its layers; `lib/board2d` handles picking and nets; `lib/board3d` stands the
bare board in 3D (a slab cut to the outline, its faces `plot2d`'s own pictures of the two sides,
three.js passed in, the sheet-to-world frame and the rays' picks; `lit`, the same board for a
presentation render, its faces lit surfaces and its slab and parts casting shadows); its parts' 3D models are an
engine's (`boardModels`, `GET <api>/models`), so a board in hand or a share's is drawn in 2D.
