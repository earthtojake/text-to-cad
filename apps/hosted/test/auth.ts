import type { Authenticate, Scope } from "../src/auth/authenticate";
import { SCOPES } from "../src/auth/authenticate";

/** The tests' caller: `Cad-Test-Account: <account> [<scope> ...]` (a bearer, both scopes where none is named), or
 * `Cad-Test-Session: <account>` (a browser's session), and no caller without either. Only the tests' routers ask
 * it; the Worker never does. */
export const headerAuthenticate: Authenticate = async (request) => {
  const session = request.headers.get("Cad-Test-Session");
  if (session) return { account: session.trim(), scopes: new Set(SCOPES), via: "cookie" };
  const header = request.headers.get("Cad-Test-Account");
  if (!header) return null;
  const [account, ...scopes] = header.trim().split(/\s+/);
  const granted = scopes.length ? scopes.filter((scope): scope is Scope => (SCOPES as string[]).includes(scope)) : SCOPES;
  return { account, scopes: new Set(granted), via: "bearer" };
};
