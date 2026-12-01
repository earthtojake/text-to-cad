# Workspace CAD services

A page with an engine behind it holds two things of `@cad/core/client`, both made over the fetch every request of the
page goes through (the web's own; the CAD app's tunnel) and both hearing the engine through the host's ONE events port
(`CadEventsPort`: the web's stream, `createEventStream`; the CAD app's sync). Neither starts a request when it is made,
and neither asks anything on a timer.

- **`CadService`** (`createCadClient`, `client/client.js`): the renderer's domain boundary. Its `documents`
  (`CadDocuments`, [documents](documents.md)), read by the engine's document routes and followed through the events
  port, its export jobs (`exports`) and its `viewCore()`. A host constructs one and lends it to every mounted CAD view.
  Every file a renderer draws is read through it, by its name among its document's files (a mesh file's own, the files
  a GLB names beside it, a robot's descriptions and meshes): the page fetches no file by an address. A view's document
  opens by ONE read: a read a host already has (a launch's, the page's own boot: `documents.open(ref, { keep: true })`,
  or `given`) is handed to the first view that opens that document.
- **`Workspace`** (`createWorkspace`, `client/workspace.js`): everything else the engine holds, over its `/api` routes.
  The engine's description (`server`, `GET /api/server`) and what it does for this page, as data (`capabilities`: a
  chooser, one that takes either, Reveal, the page's link, Open in browser, usage counted), never a host's method
  checked for; the home (`home(place, { q })`, `GET /api/home`: one read per place, its rows the engine's, its revision
  heard on the events port; `star`, `opened`, `remove`, `keepPicture`, `count`: `POST /api/home`), the projects
  (`projects.add`, `projects.remove`), this computer's actions (`pick`, `reveal`, `openIn`, `link`, `activity`), the
  person's settings (`settings.read`, shared by every reader until a `settings` event replaces it; `settings.write`) and
  the engine itself (`engine.read`, `engine.update`, `engine.dismissUpdate`). `watch({ places }, onChange)` says what
  changed: a place's revision, the engine's facts, the settings, the connection. A picture is an address
  (`GET /api/documents/<id>/thumbnail?v=<row.picture>`), or its bytes where the page cannot load the engine's addresses
  (`inline`: the CAD app's frame).

The service over a set of files (`openLocalDocument`, `client/localFiles.js`) is the other implementation of the
documents: one document read from its files, through a read of a path's bytes (files held in the page, or a share's
packs, `openShare`), with no request per element and no workspace: its document never changes (no `watch`), its
exports are the page's own (a kernel document's, by the view core) and a model's parameters are read only. The look a
kernel document is drawn in is the page's own on every host, never a share's or an engine's: core's record of it and
the image the host provides once (`provideXbfLookEnvironment`).

A Worker is handed bytes, never an address or a service: the STL worker a copy of an STL's bytes, transferred (a
document's `read` lends the page's own, which nothing detaches), the view core a kernel document's file, the KiCad
reader a project's files. Ownership and the workers' lifetimes are [resource ownership](resource-ownership.md)'s.
