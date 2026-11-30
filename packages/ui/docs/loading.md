# Loading and live updates

What the viewport does in the background between "a file was selected" and
"the picture has settled": how a document arrives, and how it follows a
model that is being rebuilt while you watch.

A STEP and an `.xbf` open in the engine document renderer (`renderers/xbf`): their file's own bytes (an `.xbf`, or
the STEP itself), from wherever the client has them, read in the page by the view core. A triangle mesh (STL, 3MF) and a
GLB are drawn as they are: their renderers load the file whole, parse it once per revision
(an STL in a worker) and keep the decode cached, so reopening one fetches and parses nothing
(see [Mesh renderer](cad-renderer.md#mesh-renderer)). A robot description (URDF, SRDF) is resolved in the page
from its files on every host (`client.robotDocument`, `@cad/core`'s `client/robotDocument.js` over
`lib/urdf/robotDescription.js`, the engine's former resolver ported and held to its record by one fixture): an
engine's client reads the robot's listing (`GET <api>/project`) and each file by its name (`source?name=`), a share's
and the local-files host's are their bundle's `files/`; an engine's robot is resolved again at its files' next version.
A share an earlier release made holds the robot its server resolved (`structure.json`), which `client.robot` reads.

The observable promises are in [the web app README](../../../apps/web/README.md#the-laws-that-bind-the-app);
this file is the mechanism behind them. None of it may change **exact**
geometry, measurements or explicit mesh-export tolerances.

| § | Covers |
|---|---|
| [1](#1-opening-a-document) | Where the page reads a document, its structure and its parts |
| [2](#2-following-an-active-build) | The version wait, what a new version meshes, what stays on screen |

## 1. Opening a document

The page asks its client for the document's source (`client.engineDocument`, `CadEngineDocument`): `read`, its
bytes, the version they are and what only a live engine knows of that version, and, only where the document can
change, `next`, the wait for the version after one. This is all the page knows of where a document comes from. An
engine's client opens it (`POST /api/v1/documents`; 202 while the engine still converts a large STEP, asked again
after the server's `retryMs`) and reads its file at its kind's API (`/api/v1/documents/<kind>/<id>/source`, its
version the answer's `x-cad-version`; through the CAD app's tunnel a range at a time) and what the engine knows live
of that version (its version answer's `parameters`). A share's client reads the file its packs hold, and a file in
the page's hands (the local-files host, `openLocalDocument`, or `openKernelFile` for one kernel file) its own bytes;
neither has `next`. The view core in the page
(`lib/xbf/viewCore.js`, a WebAssembly module of OCCT in Workers) derives the structure (prototypes with their
names, geometry keys, colours and element names by ordinal; instances with world matrices; the tree; the
mechanism; the parameters) and one XBM2 buffer per prototype, its parts spread over the core's Workers
(`loadXbfDocument`, core's `lib/xbf/xbfDocument.js`), beside the page's own look (`xbfPageLook`: @cad/core's
record of the engine's and the environment image the page's build holds, which its host provides once; no engine is
asked for it). A part the browser's cache holds
(by its geometry key and tessellation, `lib/xbf/xbfCache.js`) is read from it, and a structure by the `.xbf`'s
digest: a document opened again meshes nothing. The viewport reads "Reading model", then "Loading geometry" with
the parts in and the parts to come, and the scene is built once they are all in (`createXbfScene`).
Every part is drawn at the engine's tessellation, by the engine's rule (the core's `vc_mesh`). A DXF is opened the
same way and drawn by the same core (`vc_drawing`, core's `lib/drawing2d/drawingDocument.js`), its drawing kept by
the file's digest; the viewport reads "Reading drawing". What the
kernel measures of an element is asked of the core when a person asks (the document's `facts`), never
extracted ahead.

## 2. Following an active build

Once a version is on screen the page waits for the next through its source (`next`; an engine's is
`…/version?after=&wait=`), about once a second (a source with no `next` is read once): a build that rewrites the
document, or a STEP written again, answers at once. The new version is read with the old one as `previous`: a
part is meshed once per geometry key, so only the parts the edit changed are meshed, and
every other part keeps its buffer and the geometry already uploaded. The new scene replaces
the old when it is ready, so the old one stays on screen meanwhile, reported as an update --
the build's own stage while it runs ("Building geometry…", "Writing files 1/5…": the engine's
progress event, said by its key, [view-updates](view-updates.md#status-placement)), then
"Updating model…" while the new version is read -- never as the loading screen, and the camera
stays where it is. An engine
that stopped answering (stopped, or not yet running) is asked again after a second
(`RETRY_MS`), which starts it, and the document is read from it as it has it now.
