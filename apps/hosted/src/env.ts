/** The Worker's bindings (wrangler.jsonc), by the names the code reads them by. */
export interface Env {
  /** The viewer's built client. */
  ASSETS: Fetcher;
  /** One object an account: its build queue, its machine's lease, its meters and waits. */
  ACCOUNT: DurableObjectNamespace;
  /** One machine an account, which its builds and reads run on. */
  BUILDER: DurableObjectNamespace;
  /** Accounts, sign-ins, files, revisions, packs, shares, builds and usage (migrations/). */
  DB: D1Database;
  /** The authorization server's grants and tokens, device records, email codes and upload tokens. */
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
  /** `open`, or `allowlist`: a new account only for an address in D1's allowlist. */
  SIGNUP: string;
  FREE_BUILDER_SECONDS: string;
  FREE_STORED_BYTES: string;
  BUILD_SECONDS: string;
  IDLE_SECONDS: string;
  MAX_BUILD_BYTES: string;
  MAX_PACK_BYTES: string;
}
