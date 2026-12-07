/** The routes of an account's files, packs, uploads, documents and shares. */

import { ID } from "../ids";
import type { Route } from "../worker";
import { cancelBuild, getBuild, listBuilds, startBuild } from "./builds";
import { cloneRoute } from "./clone";
import { documentManifest, documentPack, documentZip, listDocuments } from "./documents";
import { documentPieces, sharePieces } from "./pieces";
import { exportFile } from "./exports";
import { deleteFile, fileContent, getFile, listFiles, putFile } from "./files";
import { missingPacks, putPack } from "./packs";
import { deleteShare, listShares, makeShare, readShare, readSharePack, shareZip, shareZipPage } from "./shares";
import { newUpload, putUpload } from "./uploads";
import { dfmRoute, exportRoute, inspectRoute, snapshotRoute } from "./verbs";
import { homePage, idPage } from "../pages/viewer";

/** `/v1/files`, `/v1/packs`, `/v1/uploads`, `/v1/documents` and `/v1/shares`, a share's zip, `/v1/clone`, and the
 * viewer's pages: the home, a document and a share. */
export const STORAGE_ROUTES: Route[] = [
  { path: "/v1/files", methods: { GET: { access: "cad:read", handler: listFiles } } },
  // Before the file's own route, whose name would take `/content` too.
  { path: "/v1/files/:name+/content", methods: { GET: { access: "cad:read", handler: fileContent } } },
  { path: "/v1/files/:name+", methods: {
    GET: { access: "cad:read", handler: getFile },
    PUT: { access: "cad:build", handler: putFile },
    DELETE: { access: "cad:build", handler: deleteFile },
  } },
  { path: "/v1/packs/missing", methods: { POST: { access: "cad:build", handler: missingPacks } } },
  { path: "/v1/packs/:pack", methods: { PUT: { access: "cad:build", handler: putPack } } },
  { path: "/v1/uploads", methods: { POST: { access: "cad:build", handler: newUpload } } },
  { path: "/v1/uploads/:token", methods: { PUT: { access: "public", handler: putUpload } } },
  // The pages' reads: a bearer token or the browser's session. Every other route here is a bearer token's.
  { path: "/v1/documents", methods: { GET: { access: "cad:read", cookie: true, handler: listDocuments } } },
  { path: "/v1/documents/:id/manifest", methods: { GET: { access: "cad:read", cookie: true, handler: documentManifest } } },
  { path: "/v1/documents/:id/packs/:pack", methods: { GET: { access: "cad:read", cookie: true, handler: documentPack } } },
  { path: "/v1/documents/:id/zip", methods: { GET: { access: "cad:read", cookie: true, handler: documentZip } } },
  { path: "/v1/documents/:id/pieces", methods: { GET: { access: "cad:read", cookie: true, handler: documentPieces } } },
  { path: "/v1/shares", methods: {
    GET: { access: "cad:read", handler: listShares },
    POST: { access: "cad:build", handler: makeShare },
  } },
  // Public: a share's reads. A share's delete asks who calls itself.
  { path: "/v1/shares/:id", methods: {
    GET: { access: "public", handler: readShare },
    DELETE: { access: "public", handler: deleteShare },
  } },
  { path: "/v1/shares/:id/packs/:pack", methods: { GET: { access: "public", handler: readSharePack } } },
  { path: "/v1/shares/:id/zip", methods: { GET: { access: "public", handler: shareZip } } },
  { path: "/v1/shares/:id/pieces", methods: { GET: { access: "public", handler: sharePieces } } },
  // A share's document and source copied into the caller's account.
  { path: "/v1/clone", methods: { POST: { access: "cad:build", handler: cloneRoute } } },
  // The viewer's pages: the account's home (the browser's session, else sign in first), and a share or a document of
  // the account's (`idPage`: the session read only for an id no share has), or a share's zip (`/p/<id>.zip`).
  { path: "/home", methods: { GET: { access: "public", cookie: true, handler: homePage } } },
  { path: "/p/:file", methods: { GET: { access: "public", cookie: true, handler: (context) => (ID.test(context.params.file)
    ? idPage(context) : shareZipPage(context)) } } },
];

/** The machine's: builds, the reads of a document, and export links. */
export const MACHINE_ROUTES: Route[] = [
  { path: "/v1/builds", methods: {
    GET: { access: "cad:read", handler: listBuilds },
    POST: { access: "cad:build", handler: startBuild },
  } },
  { path: "/v1/builds/:id", methods: {
    GET: { access: "cad:read", handler: getBuild },
    DELETE: { access: "cad:build", handler: cancelBuild },
  } },
  { path: "/v1/inspect", methods: { POST: { access: "cad:read", handler: inspectRoute } } },
  { path: "/v1/snapshot", methods: { POST: { access: "cad:read", handler: snapshotRoute } } },
  { path: "/v1/dfm", methods: { POST: { access: "cad:read", handler: dfmRoute } } },
  { path: "/v1/export", methods: { POST: { access: "cad:read", handler: exportRoute } } },
  // Public: the link is the capability.
  { path: "/x/:id/:name", methods: { GET: { access: "public", handler: exportFile } } },
];
