/** Who is calling: the one question every route that is not public asks, answered here alone. */

import type { Env } from "../env";

/** What a caller may do: `cad:read` lists, reads, inspects, snapshots, exports, checks, opens and shows;
 * `cad:build` builds, uploads, pushes, clones, shares and deletes. */
export type Scope = "cad:read" | "cad:build";
export const SCOPES: readonly Scope[] = ["cad:read", "cad:build"];

/** A signed-in caller: the account it acts as, the scopes its credential carries, and how it came (a bearer
 * token, an access token or a personal one, or the browser's session cookie). */
export interface Caller {
  account: string;
  scopes: ReadonlySet<Scope>;
  via: "bearer" | "cookie";
}

/** The caller a request carries a credential of, or null for one that carries none this service takes. */
export type Authenticate = (request: Request, env: Env) => Promise<Caller | null>;

/** The service's own: no credential is taken yet, so every caller is anonymous and every route that needs an
 * account answers 401. */
export const authenticate: Authenticate = async () => null;
