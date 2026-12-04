/** The routes of an account's files, packs, uploads, documents and shares, and of the earlier share service's links. */

import { refuse } from "../http";
import { ID, legacyPage, legacyZip } from "../legacy/share";
import type { Route } from "../worker";
import { bearer } from "./common";
import { documentManifest, documentPack, documentZip } from "./documents";
import { deleteFile, fileContent, getFile, listFiles, putFile } from "./files";
import { missingPacks, putPack } from "./packs";
import { deleteShare, listShares, makeShare, readShare, readSharePack, shareUploadGone, shareZip, shareZipPage } from "./shares";
import { newUpload, putUpload } from "./uploads";

/** `/v1/files`, `/v1/packs`, `/v1/uploads`, `/v1/documents` and `/v1/shares`, and a share's zip. */
export const STORAGE_ROUTES: Route[] = [
  { path: "/v1/files", methods: { GET: { access: "cad:read", handler: bearer(listFiles) } } },
  // Before the file's own route, whose name would take `/content` too.
  { path: "/v1/files/:name+/content", methods: { GET: { access: "cad:read", handler: bearer(fileContent) } } },
  { path: "/v1/files/:name+", methods: {
    GET: { access: "cad:read", handler: bearer(getFile) },
    PUT: { access: "cad:build", handler: bearer(putFile) },
    DELETE: { access: "cad:build", handler: bearer(deleteFile) },
  } },
  { path: "/v1/packs/missing", methods: { POST: { access: "cad:build", handler: bearer(missingPacks) } } },
  { path: "/v1/packs/:pack", methods: { PUT: { access: "cad:build", handler: bearer(putPack) } } },
  { path: "/v1/uploads", methods: { POST: { access: "cad:build", handler: bearer(newUpload) } } },
  { path: "/v1/uploads/:token", methods: { PUT: { access: "public", handler: putUpload } } },
  // The page's reads: a bearer token or the browser's session.
  { path: "/v1/documents/:id/manifest", methods: { GET: { access: "cad:read", handler: documentManifest } } },
  { path: "/v1/documents/:id/packs/:pack", methods: { GET: { access: "cad:read", handler: documentPack } } },
  { path: "/v1/documents/:id/zip", methods: { GET: { access: "cad:read", handler: documentZip } } },
  { path: "/v1/shares", methods: {
    GET: { access: "cad:read", handler: bearer(listShares) },
    POST: { access: "cad:build", handler: bearer(makeShare) },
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
  { path: "/s/:file", methods: { GET: { access: "public", handler: shareZipPage } } },
];

/** The earlier share service's pages: `/<id>` (the viewer) and `/<id>.zip`. Last of the routes: any path of one
 * segment comes here. */
export const LEGACY_ROUTES: Route[] = [
  { path: "/:page", methods: { GET: { access: "public", handler: ({ request, env, params }) => {
    if (ID.test(params.page)) return legacyPage(request, env);
    const zip = /^([A-Za-z0-9_-]{22})\.zip$/.exec(params.page);
    if (zip) return legacyZip(request, env, zip[1]);
    return refuse("not_found", `Nothing is at /${params.page}.`);
  } } } },
];
