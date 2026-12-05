/** What a caller may do: `cad:read` lists, reads, inspects, snapshots, exports, checks, opens and shows;
 * `cad:build` builds, uploads, pushes, clones, shares and deletes. The provider advertises them; every route checks
 * its own. */
export type Scope = "cad:read" | "cad:build";
export const SCOPES: readonly Scope[] = ["cad:read", "cad:build"];
