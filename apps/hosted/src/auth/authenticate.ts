/**
 * Who is calling: the one question every route that is not public asks, answered here alone.
 *
 * - `Authorization: Bearer cad_pat_...`: a personal token, looked up in D1 (tokens.ts).
 * - `Authorization: Bearer <any other>`: an access token of the authorization server, which must be the API's (its
 *   audience `<ORIGIN>/v1`), asked of the provider's `validateToken` (provider.ts).
 * - No `Authorization`: the browser's session cookie (sessions.ts), with both scopes, for a read; for a request that
 *   changes something, only from the service's own pages, and only where the route takes a session (the router).
 *
 * A request whose `Authorization` names a credential this service does not take is no caller: it never falls back to
 * the cookie. A bearer of an account an operator suspended is a caller marked `suspended`, which the router refuses
 * with that line and hands no handler; a suspended account's session is none (sessions.ts).
 */

import { suspensionOf } from "../abuse";
import type { Env } from "../env";
import { apiResource, authorization } from "./provider";
import { SCOPES, type Scope } from "./scopes";
import { signedIn } from "./sessions";
import { personalCaller, PREFIX } from "./tokens";

export { SCOPES, type Scope };

/** A signed-in caller: the account it acts as, the scopes its credential carries, and how it came (a bearer
 * token, an access token or a personal one, or the browser's session cookie). */
export interface Caller {
  account: string;
  scopes: ReadonlySet<Scope>;
  via: "bearer" | "cookie";
  /** Where the account is suspended: the line it is told. */
  suspended?: string;
}

/** The caller a request carries a credential of, or null for one that carries none this service takes. */
export type Authenticate = (request: Request, env: Env) => Promise<Caller | null>;

/** The service's own (see the module). */
export const authenticate: Authenticate = async (request, env) => {
  const header = request.headers.get("Authorization");
  if (header !== null) {
    const token = /^Bearer +([^\s]+) *$/i.exec(header)?.[1];
    if (!token) return null;
    const caller = await bearerCaller(env, token);
    if (!caller) return null;
    const suspended = await suspensionOf(env, caller.account);
    return suspended === null ? caller : { ...caller, suspended };
  }
  const session = await signedIn(request, env);
  return session ? { account: session.account, scopes: new Set(SCOPES), via: "cookie" } : null;
};

/** The caller a bearer token signs in: a personal token, or the authorization server's access token for the API. */
async function bearerCaller(env: Env, token: string): Promise<Caller | null> {
  if (token.startsWith(PREFIX)) return personalCaller(env, token);
  const found = await authorization(env).validateToken<{ account?: string }>(apiResource(env), token, env);
  if (!found?.props?.account) return null;
  return { account: found.props.account, scopes: new Set(SCOPES.filter((scope) => found.scope.includes(scope))),
    via: "bearer" };
}
