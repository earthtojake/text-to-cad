/** The routes of an account's files, packs, uploads, documents and shares, and of the earlier share service's links. */

import { shareDown, shareGone } from "../abuse";
import { refuse } from "../http";
import { ID, legacyPage, legacyZip } from "../legacy/share";
import type { Route } from "../worker";
import { cancelBuild, getBuild, listBuilds, startBuild } from "./builds";
import { cloneRoute } from "./clone";
import { documentManifest, documentPack, documentZip, listDocuments } from "./documents";
import { exportFile } from "./exports";
import { deleteFile, fileContent, getFile, listFiles, putFile } from "./files";
import { missingPacks, putPack } from "./packs";
import { deleteShare, listShares, makeShare, readShare, readSharePack, shareUploadGone, shareZip, shareZipPage } from "./shares";
import { newUpload, putUpload } from "./uploads";
import { dfmRoute, exportRoute, inspectRoute, snapshotRoute } from "./verbs";
import { documentPage, homePage, sharePage, sharePageGone } from "../pages/viewer";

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
  { path: "/v1/shares", methods: {
    GET: { access: "cad:read", handler: listShares },
    POST: { access: "cad:build", handler: makeShare },
  } },
  // Public: a share's reads, and the earlier service's reads, deletes (by their own secret) and uploads (410). A
  // share's delete asks who calls itself.
  { path: "/v1/shares/:id", methods: {
    GET: { access: "public", handler: readShare },
    DELETE: { access: "public", handler: deleteShare },
    PUT: { access: "public", handler: shareUploadGone },
  } },
  { path: "/v1/shares/:id/packs/:pack", methods: {
    GET: { access: "public", handler: readSharePack },
    PUT: { access: "public", handler: shareUploadGone },
  } },
  { path: "/v1/shares/:id/zip", methods: { GET: { access: "public", handler: shareZip } } },
  // A share's document and source copied into the caller's account.
  { path: "/v1/clone", methods: { POST: { access: "cad:build", handler: cloneRoute } } },
  // The viewer's pages: the account's home and its own document (the browser's session, else sign in first), and a
  // share, or its zip (`/s/<id>.zip`).
  { path: "/home", methods: { GET: { access: "public", cookie: true, handler: homePage } } },
  { path: "/d/:id", methods: { GET: { access: "public", cookie: true, handler: documentPage } } },
  { path: "/s/:file", methods: { GET: { access: "public", handler: (context) => (ID.test(context.params.file)
    ? sharePage(context) : shareZipPage(context)) } } },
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

/** The earlier share service's pages: `/<id>` (the viewer) and `/<id>.zip`. Last of the routes: any path of one
 * segment comes here. */
export const LEGACY_ROUTES: Route[] = [
  { path: "/:page", methods: { GET: { access: "public", handler: async ({ request, env, params }) => {
    const id = /^([A-Za-z0-9_-]{22})(\.zip)?$/.exec(params.page);
    if (!id) return refuse("not_found", `Nothing is at /${params.page}.`);
    // One an operator took down is gone, page and zip.
    if (await shareDown(env, id[1])) return id[2] ? shareGone() : sharePageGone();
    return id[2] ? legacyZip(request, env, id[1]) : legacyPage(request, env, id[1]);
  } } } },
];
