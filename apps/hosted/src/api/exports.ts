/** Export links: a signed HTTPS URL to an exported file, valid an hour, with no token: a capability. The file is kept
 * at `x/<export>/<name>` in R2 for a day (a lifecycle rule deletes `x/`), and its row in D1's `exports`, which the
 * daily sweep deletes past a day; the link is `<origin>/x/<export>/<name>?e=<unix seconds>&s=<hex>`, `s` the
 * HMAC-SHA256 under `EXPORT_KEY` of `<export>\n<name>\n<e>`. */

import type { Env } from "../env";
import { refuse } from "../http";
import { hex, ID } from "../ids";
import type { Context } from "../worker";
import { headerText } from "./zip";

/** How long an export link lasts. */
export const LINK_SECONDS = 60 * 60;

async function key(env: Env): Promise<CryptoKey> {
  if (!env.EXPORT_KEY) throw new Error("EXPORT_KEY is not set: no export link can be signed.");
  return crypto.subtle.importKey("raw", new TextEncoder().encode(env.EXPORT_KEY), { name: "HMAC", hash: "SHA-256" },
                                 false, ["sign", "verify"]);
}

function message(id: string, name: string, expires: number): Uint8Array {
  return new TextEncoder().encode(`${id}\n${name}\n${expires}`);
}

/** The export's link, valid `LINK_SECONDS` from `now` (ms): its URL and when it expires. */
export async function exportLink(env: Env, origin: string, id: string, name: string, now = Date.now()):
  Promise<{ url: string; expires: string }> {
  const expires = Math.floor(now / 1000) + LINK_SECONDS;
  const signature = hex(new Uint8Array(await crypto.subtle.sign("HMAC", await key(env), message(id, name, expires))));
  return {
    url: `${origin}/x/${id}/${encodeURIComponent(name)}?e=${expires}&s=${signature}`,
    expires: new Date(expires * 1000).toISOString(),
  };
}

/** `GET /x/<export>/<name>?e=&s=` (public: the link is the capability): the file, as an attachment. `403` for a
 * signature that does not hold, `410` past its expiry, once the file is gone, or while its owner's account is
 * suspended. */
export async function exportFile(context: Context): Promise<Response> {
  const { env, params, url } = context;
  const expires = url.searchParams.get("e") ?? "";
  const signature = url.searchParams.get("s") ?? "";
  if (!ID.test(params.id) || !/^\d{1,12}$/.test(expires) || !/^[0-9a-f]{64}$/.test(signature) || !env.EXPORT_KEY) {
    return refuse("forbidden", "This export link is not one the service signed.");
  }
  const bytes = Uint8Array.from(signature.match(/../g)!, (pair) => parseInt(pair, 16));
  if (!(await crypto.subtle.verify("HMAC", await key(env), bytes, message(params.id, params.name, Number(expires))))) {
    return refuse("forbidden", "This export link is not one the service signed.");
  }
  if (Number(expires) * 1000 <= Date.now()) {
    return refuse("gone", "This export link has expired: export the file again for a new one.");
  }
  // An export of an account suspended is gone while it is: its owner's files are read by no one.
  const row = await env.DB.prepare("SELECT e.name FROM exports e JOIN accounts a ON a.id = e.account "
    + "WHERE e.id = ?1 AND a.suspended IS NULL").bind(params.id).first<{ name: string }>();
  const object = row?.name === params.name ? await env.FILES.get(`x/${params.id}/${params.name}`) : null;
  if (!object) return refuse("gone", "This export is gone: export the file again.");
  return new Response(context.request.method === "HEAD" ? null : object.body, {
    status: 200,
    headers: {
      "Content-Type": "application/octet-stream",
      "Content-Length": String(object.size),
      "Content-Disposition": `attachment; filename="${headerText(params.name)}"; filename*=UTF-8''${encodeURIComponent(params.name)}`,
      "Cache-Control": "private, no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
