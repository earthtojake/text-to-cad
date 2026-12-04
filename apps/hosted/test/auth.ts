import type { Authenticate, Scope } from "../src/auth/authenticate";
import { SCOPES } from "../src/auth/authenticate";

/** The tests' caller: `Cad-Test-Account: <account> [<scope> ...]` (both scopes where none is named), and no caller
 * without it. Only the tests' routers ask it; the Worker never does. */
export const headerAuthenticate: Authenticate = async (request) => {
  const header = request.headers.get("Cad-Test-Account");
  if (!header) return null;
  const [account, ...scopes] = header.trim().split(/\s+/);
  const granted = scopes.length ? scopes.filter((scope): scope is Scope => (SCOPES as string[]).includes(scope)) : SCOPES;
  return { account, scopes: new Set(granted), via: "bearer" };
};
