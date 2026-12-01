# Workspace CAD services

`CadWorkspaceService` is the renderer's domain boundary. A host constructs one service per workspace and lends it to
every mounted CAD view. The HTTP adapter, `createCadClient`, implements this contract and keeps its catalog, its
requests and the files on screen (`createRenderSession({ file })`: a file's row read again while a view shows it);
disposing a view lets its file go, and disposing the service aborts its requests.

Where a document is read belongs to the service too: its `documents` (`CadDocuments`, [documents](documents.md)), by
the engine's document routes for the HTTP client, with the fetch every request of the client is made with, and its
`viewCore()`. Every file a renderer draws is read through them, by its name among its document's files (a mesh file's
own, the files a GLB names beside it, a robot's descriptions and meshes): the page fetches no file by an address, and
the HTTP implementation owns request encoding and cancellation.

The service a renderer needs is `CadWorkspaceService`; what only a viewer's server with its engine answers (the
server's description, the library and its pictures, the projects, the person's settings, Open in and Reveal) is the
HTTP client's, `CadClient`. The service over a set of files (`openLocalDocument`, `client/localFiles.js`) is the other
implementation: one document read from its files, through a read of a path's bytes (files held in the page, or a
share's packs, `openShare`), with no request per element and nothing that needs an engine: its document never changes
(no `watch`), its exports are the page's own (a kernel document's, by the view core) and a model's parameters are read
only. It answers KiCad's plots too (`plotPayload`). The look a kernel document is drawn in is the page's own on every
host, never a share's or an engine's: core's record of it and the image the host provides once
(`provideXbfLookEnvironment`).

A Worker is handed bytes, never an address or a service: the STL worker a copy of an STL's bytes, transferred (a
document's `read` lends the page's own, which nothing detaches), the view core a kernel document's file, the KiCad
reader a project's files. Ownership and the workers' lifetimes are [resource ownership](resource-ownership.md)'s.
