# Resource ownership and reuse

How the shared render code owns, shares, reuses and releases the expensive
things: component geometry, GPU buffers, BVH accelerators and decode
workers. A document's file reads and the page's memories of its files and their decodes are specified in
[documents](documents.md).

The one-sentence laws are in [the package README](../README.md#the-laws-that-live-here);
this file is the mechanism each of them constrains. Nothing here may be traded
away for speed: **reuse is an optimization, never a change in exact geometry,
persistent cache identity or occurrence identity.**

| § | Covers |
|---|---|
| [1](#1-shared-ownership-and-disposal) | A scene's sibling over its source's buffers, and who disposes |
| [2](#2-the-demand-boundary) | Raycast accelerators built only when a ray needs one |
| [3](#3-reuse-without-changing-geometry) | Recomposition and instancing |
| [4](#4-decode-workers) | The STL worker: handed bytes, ended when idle |

## 1. Shared ownership and disposal

A buffer has one owner, the scene that built it; a sibling borrows it and frees only what
is its own.

- Disposable resource admission never changes exact geometry or persistent
  cache identity.
- A scene's sibling (`createSibling()` of `lib/render/glbScene.js`,
  `lib/render/meshScene.js`, `lib/urdf/robotScene.js` and `lib/xbf/xbfScene.js`) draws over the source's
  geometry through `lib/render/sharedGeometry.js`: `shareGeometry` gives it the
  source's index and attribute objects, so one renderer drawing both scenes uploads
  each buffer once, and copies only what the sibling rewrites for itself (a robot's
  vertex colours). `releaseGeometry` lets go of the shared attributes before
  disposing, so only what the sibling owns is freed. The source stays the owner and
  is disposed after its siblings. A GLB sibling restores the authored local transforms,
  bone transforms and morph weights captured at scene creation; the editor's current
  routine, explosion and selection overlays never become Preview's baseline.
- `createCadWebGlRenderer` (`common/webglRenderer.js`) takes the `canvas` it draws
  on (an `OffscreenCanvas`), so one renderer, and one upload of each resource, can
  serve several views; disposing it and losing its context are its caller's.

## 2. The demand boundary

- Raycast accelerators may be deferred until a ray reaches a component's
  local bounds. The first ray uses exact stock intersection; surface builds
  enter a single worker queue in idle time and are shared by occurrences.
- Admission covers private position/index copies, worker scratch, and the
  result before creating an isolate. Display arrays are never transferred.
  Each worker ends with its reservation; only serialized BVH nodes and the
  indirect triangle permutation return. Byte accounting includes both the
  packed BVH nodes and that indirect permutation.
- One caller does not wait: a box select (`lib/xbf/xbfScene.js`'s `pickBox`) casts
  thousands of rays at once, so it builds, on the main thread and at once, the BVH of each
  geometry its first ray reaches that has none yet (`ensureGeometryBvh`, under the same
  triangle cap); a queued build finds it built and drops its own. Its rays meet what
  stock picking meets, ties included.
- Failed or pending builds keep stock picking. A result must match the
  geometry's attributes, arrays, versions, groups, draw range and live
  ownership; the last geometry release cancels queued or active work.

## 3. Reuse without changing geometry

### Recomposition

An engine document read again with the last version as `previous`
(`loadXbfDocument(source, { previous })`, `lib/xbf/xbfDocument.js`) keeps every part buffer
whose geometry key the new version still holds, and the geometry built over it; only the
parts the edit changed are fetched and built. Nothing of that reuse enters saved geometry or
cache identity.

### Instancing

An engine document draws one `Mesh` per instance over one shared prototype geometry
(`lib/xbf/xbfScene.js`, `lib/render/sharedGeometry.js`), with no instanced draws of its own;
a rebuild keeps the buffers and geometries whose keys it still holds, as above.

### Revision reuse

A mesh file's decode is kept by what it was decoded from: its document's id, its name and its version
(`lib/render/meshDocument.js`), so two documents never share one, and a new version is decoded anew. Placement and
appearance belong to the document's instances.

## 4. Decode workers

An STL is decoded in ONE worker (`lib/render/stlMeshWorkerClient.js`), which splits its bodies too. It is handed a copy
of the file's bytes, transferred: the bytes a document's `read` answers are the page's own, lent to every reader, and
nothing may detach them. A request ended (`signal`) cancels its own work alone; the worker is made on its first request
and ended once it has had nothing to do for `STL_WORKER_IDLE_MS` (30 s). A page with no worker, or a worker that fails,
decodes on the page. A 3MF and a GLB are decoded on the page.
