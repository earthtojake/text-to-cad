/**
 * Where an app's access is sent, and whose mark stands for it on the consent page. An app is known by where its
 * redirect leads, which it cannot choose freely, and never by the name it gives itself, which it can: `apps.json`
 * names the few hosts (an https redirect's) and private schemes (a native app's) the service knows, each with the
 * picture that stands for it, a file of the service's own under `/agents/` (`apps.test.mjs` holds each to be one).
 */

import KNOWN from "./apps.json";

export interface Destination {
  /** A site (`web`), a program listening on this computer (`loopback`), or an app this computer opens by a scheme
   * of its own (`native`). */
  kind: "web" | "loopback" | "native";
  /** The redirect's scheme, without its colon. */
  scheme: string;
  /** The known app's picture, as a path of the service; null for an app it does not know. */
  picture: string | null;
  /** The known host, which vouches for the app as its domain; null for any other, and for every local one. */
  domain: string | null;
}

/** Where `redirectUri` sends access; `loopback` as the authorization server found it. */
export function destination(redirectUri: string, loopback: boolean): Destination {
  const scheme = (/^([A-Za-z][A-Za-z0-9+.-]*):/.exec(redirectUri)?.[1] ?? "").toLowerCase();
  if (loopback) return { kind: "loopback", scheme, picture: null, domain: null };
  const named = (pictures: Record<string, string>, key: string) =>
    Object.hasOwn(pictures, key) ? `/agents/${pictures[key]}.svg` : null;
  if (scheme !== "https" && scheme !== "http") {
    return { kind: "native", scheme, picture: named(KNOWN.schemes, scheme), domain: null };
  }
  let host = "";
  try {
    host = new URL(redirectUri).hostname.toLowerCase();
  } catch {
    // No host: no app the service knows.
  }
  const picture = scheme === "https" ? named(KNOWN.hosts, host) : null;
  return { kind: "web", scheme, picture, domain: picture ? host : null };
}
