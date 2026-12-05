import type { Account } from "./objects/account";
import type { Builder } from "./objects/builder";

/** The Worker's bindings (wrangler.jsonc), by the names the code reads them by. */
export interface Env {
  /** The viewer's built client. */
  ASSETS: Fetcher;
  /** One object an account: its build queue, its machine's lease, its meters and waits. */
  ACCOUNT: DurableObjectNamespace<Account>;
  /** One machine an account, which its builds and reads run on. */
  BUILDER: DurableObjectNamespace<Builder>;
  /** Accounts, sign-ins, files, revisions, packs, shares, builds and usage (migrations/). */
  DB: D1Database;
  /** The authorization server's grants and tokens, device flows, sign-in round trips and upload tokens. */
  OAUTH_KV: KVNamespace;
  /** Packs, manifests and exports. */
  FILES: R2Bucket;
  /** The earlier share service's shares, read and deleted from only. */
  SHARES: R2Bucket;
  /** Sign-in codes, from login@cad.fun. */
  MAIL: SendEmail;
  LIMIT_ACCOUNT: RateLimit;
  LIMIT_BUILDS: RateLimit;
  LIMIT_SIGNIN: RateLimit;
  LIMIT_PUBLIC: RateLimit;
  /** The operator's routes (`/v1/admin/...`), by address. */
  LIMIT_ADMIN: RateLimit;
  /** The service's own origin, `https://cad.fun`: the authorization server's issuer, the API's base. */
  ORIGIN: string;
  /** The MCP server's origin, `https://mcp.cad.fun`. */
  MCP_ORIGIN: string;
  /** The GitHub OAuth app's, for signing in with GitHub; unset, the sign-in page offers no GitHub. */
  GITHUB_CLIENT_ID?: string;
  GITHUB_CLIENT_SECRET?: string;
  /** The Google OAuth client's, for signing in with Google; unset, the sign-in page offers no Google. */
  GOOGLE_CLIENT_ID?: string;
  GOOGLE_CLIENT_SECRET?: string;
  /** The key an export link is signed with (HMAC-SHA256), and email codes are kept under a key derived from (HKDF);
   * unset, no export is made and no email code mailed. */
  EXPORT_KEY?: string;
  /** The operator's key, which the operator's routes (`/v1/admin/...`, src/api/admin.ts) take as a bearer token;
   * unset, every one of them answers 404. */
  ADMIN_TOKEN?: string;
  FREE_BUILDER_SECONDS: string;
  FREE_STORED_BYTES: string;
  BUILD_SECONDS: string;
  IDLE_SECONDS: string;
  MAX_BUILD_BYTES: string;
  MAX_PACK_BYTES: string;
}
