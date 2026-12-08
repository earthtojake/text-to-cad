# Loading and live updates

What the viewport does in the background between "a file was selected" and
"the picture has settled": how a document arrives, and how it follows a
model that is being rebuilt while you watch.

A STEP and an `.xbf` open in the engine document renderer (`renderers/xbf`): their file's own bytes (an `.xbf`, or
the STEP itself), from wherever the client has them, read in the page by the view core. A mesh file (an STL, a 3MF, a
GLB) is drawn as it is, through the same document hook: its file read from its document (a GLB's buffers and images
beside it among its files), decoded once per version (an STL in a worker) and the decode kept, so reopening one reads
and parses nothing (see [Mesh renderer](cad-renderer.md#mesh-renderer)). A robot description (URDF, SRDF) is resolved
in the page from its document's files on every host (`@cad/core`'s `lib/urdf/loadRobot.js` over
`lib/urdf/robotDescription.js`, the engine's former resolver ported and held to its record by one fixture): an
engine's robot is one document read (`GET /api/documents?path=`: every file the engine reads of it, with what resolves
the names it holds) and each file by its name (`file?name=`), a share's and the local-files host's by their paths
among the files; any of its files changing is a new version, which reads only what moved.

The observable promises are in [the web app README](../../../apps/web/README.md#the-laws-that-bind-the-app);
this file is the mechanism behind them. None of it may change **exact**
geometry, measurements or explicit mesh-export tolerances.

| § | Covers |
|---|---|
| [1](#1-opening-a-document) | Where the page reads a document, its structure and its parts |
| [2](#2-following-the-file-a-build-writes) | A new version as the document's changes say it, what it meshes, what stays on screen |

## 1. Opening a document

The page opens the document through its host's documents (`client.documents.open(file)`, a `CadDocument`: its files,
each at its version, `read(name)` their bytes, and, only where it can change, `watch`), by the one document hook
(`renderers/workspace/useDocument.js`), and reads it with its type's reader. This is all the page knows of where a
document comes from. An engine's document is one read (`GET /api/documents/<id>`, or `?path=`) and its file's bytes
(`GET /api/documents/<id>/file?name=`, through the page's memory of files by version; through the CAD app's tunnel a
range at a time), with what the engine knows live of it (its `build`, its `parameters`). A share's is the file its
packs hold, and a file in the page's hands (the local-files host, `openLocalDocument`) its own bytes; neither has
`watch`. A kernel document is read a piece at a time (`loadXbfDocument`, core's `lib/xbf/xbfDocument.js`): its
structure (prototypes with their names, geometry keys, colours and element names by ordinal; instances with world
matrices; the tree; the mechanism; the parameters) and one XBM2 buffer per prototype, beside the page's own look
(`xbfPageLook`: @cad/core's record of the engine's and the environment image the page's build holds, which its host
provides once; no engine is asked for it). An engine's document is read from its backend alone: the viewer's store
(`/api/derived`), whose document's reader makes the structure and every part's mesh where the store holds none, the
page asking again while they are made; the page derives none of it, and a part already held (by its geometry key
and tessellation) is not asked for again. Any other (a hosted revision, a parameter preview, a share, a file in
hand) is looked for in its own store where it has one (core's `lib/xbf/derivedStore.js`: a hosted revision's
pieces), then derived by the view core in the page (`lib/xbf/libcad.js`, a WebAssembly module of OCCT in Workers),
its parts spread over the core's Workers; the file is read and the core opened only for a piece none holds, so one
whose every piece is held is shown without its file being read. The viewport reads "Reading model", then "Loading geometry" with
the parts in and the parts to come, and the scene is built once they are all in (`createXbfScene`).
Every part is drawn at the engine's tessellation, by the engine's rule (the core's `cad_mesh`). A DXF is opened the
same way (core's `lib/drawing2d/drawingDocument.js`): an engine's drawing read from the viewer's store, which a process
of the viewer's own makes of the file's version where it holds none, any other drawn by the same core
(`cad_drawing`); the viewport reads "Reading drawing". What the
kernel measures of an element is asked when a person asks (the document's `facts`: of an engine's document, its
part's whole table read from the viewer's store at the first pick in the part, which its reader makes; else of the
core), never
extracted ahead.

## 2. Following the file a build writes

Once a version is on screen the page follows the document's changes (`watch`: the web's one event socket, the CAD
app's sync; a document with no `watch` is read once): a build that rewrites the document, or a STEP written again,
is said at once, and the document is opened again at its new version. The new version is read with the old one as `previous`: a
part is meshed once per geometry key, so only the parts the edit changed are meshed, and
every other part keeps its buffer and the geometry already uploaded. The new scene replaces
the old when it is ready, so the old one stays on screen meanwhile, reported as an update --
"Updating model…" while the new version is read -- never as the loading screen, and the camera
stays where it is. The page says only its own loading: a build running is nothing to it until the
file it writes is read, and a build that fails writes nothing, so the model on screen stays and
nothing is said. An engine
that stopped answering is waited for by the host's events port, which says when it is back and then says the
document's state again, so a version written meanwhile is read.
