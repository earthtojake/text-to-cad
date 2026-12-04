/** What the storage routes share: their storage, who may call them, and a commit's outcome as an answer. */

import { json, refuse } from "../http";
import { HostedStorage, type Committed } from "../storage";
import type { Context, Handler } from "../worker";

/** The storage a request reads and commits through, its entries' links on the request's origin. */
export function storageOf(context: Context): HostedStorage {
  return new HostedStorage(context.env, context.url.origin);
}

/** The signed-in caller's account: a route's handler runs only once the router has found one. */
export function accountOf(context: Context): string {
  return context.caller!.account;
}

/** `handler`, taken only with a bearer token: the browser's session cookie reads documents, and nothing else of the
 * API's storage. */
export function bearer(handler: Handler): Handler {
  return (context) => {
    if (context.caller?.via !== "bearer") {
      return refuse("unauthorized", "Send Authorization: Bearer <token>: cad login, or a token in CAD_TOKEN.", {},
                    { "WWW-Authenticate": "Bearer" });
    }
    return handler(context);
  };
}

/** A commit's outcome as the API answers it: `201` made or `200` a new revision, the file's entry; or its refusal. */
export function committed(result: Committed): Response {
  if (result.ok) {
    return json(result.created ? 201 : 200, result.entry, { ETag: `"${result.entry.revision}"` });
  }
  switch (result.reason) {
    case "missing_packs":
      return refuse("missing_packs", "This account holds no pack of these ids: upload them, then commit again.",
                    { missing: result.missing });
    case "conflict":
      return refuse("conflict", "Another commit changed this file, or the If-Match or If-None-Match header did not "
        + "hold. Read it and commit again.");
    case "too_large":
      return refuse("too_large", `The packs this manifest names hold ${result.bytes} bytes; a commit holds at most `
        + `${result.limit}.`, { bytes: result.bytes, limit: result.limit });
    case "quota_exceeded":
      if (result.of === "files") {
        return refuse("quota_exceeded", `This account holds ${result.limit} files, the most it holds: delete files you `
          + "no longer need.", { used: result.used, limit: result.limit });
      }
      return refuse("quota_exceeded", `This account keeps ${result.used} of its ${result.limit} bytes, and this commit `
        + "would keep more: delete files you no longer need (reads and deletes go on).",
                    { used: result.used, limit: result.limit });
    case "bad_request":
      return refuse("bad_request", result.hint);
  }
}
