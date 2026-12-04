/**
 * The daily sweep (the Worker's `scheduled` handler): what no account keeps any longer is deleted.
 *
 * - A revision that is not its file's current one, that no share pins, and that was made over a day ago (a page may
 *   still be reading one younger), with its manifest.
 * - A pack no kept revision names, uploaded over a day ago (a commit may be about to name one younger).
 * - Every object of an account D1 no longer holds (an account deleted at once in D1, its objects here).
 * - The rows of exports made over a day ago (their files are R2's lifecycle rule's).
 */

import type { Env } from "./env";
import { at, deleteUnder, KEPT_MS } from "./storage";

/** At most this many rows a statement, and keys an R2 call. */
const BATCH = 1000;

export interface Swept {
  revisions: number;
  packs: number;
  accounts: number;
  exports: number;
}

/** One sweep at `now` (milliseconds): what it deleted, by kind. */
export async function sweep(env: Env, now: number = Date.now()): Promise<Swept> {
  const before = new Date(now - KEPT_MS).toISOString();
  const swept: Swept = { revisions: 0, packs: 0, accounts: 0, exports: 0 };

  // Revisions no longer kept, and their manifests. The packs they named go below, in the same sweep.
  for (;;) {
    const { results } = await env.DB.prepare(
      "DELETE FROM revisions WHERE rowid IN (SELECT r.rowid FROM revisions r JOIN files f ON f.id = r.file "
      + "WHERE r.revision <> f.revision AND r.created < ?1 "
      + "AND NOT EXISTS (SELECT 1 FROM shares s WHERE s.file = r.file AND s.revision = r.revision) LIMIT ?2) "
      + "RETURNING file, revision, (SELECT account FROM files WHERE id = file) AS account",
    ).bind(before, BATCH).all<{ file: string; revision: number; account: string }>();
    if (!results.length) break;
    await env.FILES.delete(results.map((row) => at.manifest(row.account, row.file, row.revision)));
    swept.revisions += results.length;
  }

  // Packs no kept revision names. The row goes first, only while it is still unnamed and old (one statement); its
  // bytes then, only where they were not uploaded again meanwhile.
  for (;;) {
    const { results } = await env.DB.prepare(
      "DELETE FROM packs WHERE rowid IN (SELECT p.rowid FROM packs p WHERE p.created < ?1 "
      + "AND NOT EXISTS (SELECT 1 FROM revision_packs r WHERE r.account = p.account AND r.pack = p.id) LIMIT ?2) "
      + "RETURNING account, id",
    ).bind(before, BATCH).all<{ account: string; id: string }>();
    if (!results.length) break;
    const keys = await Promise.all(results.map(async (row) => {
      const key = at.pack(row.account, row.id);
      const object = await env.FILES.head(key);
      return object && object.uploaded.toISOString() < before ? key : null;
    }));
    const old = keys.filter((key): key is string => key !== null);
    if (old.length) await env.FILES.delete(old);
    swept.packs += results.length;
  }

  // Accounts deleted: each prefix a/<account>/ whose account D1 no longer holds.
  for (let cursor: string | undefined; ;) {
    const page = await env.FILES.list({ prefix: "a/", delimiter: "/", limit: BATCH, ...(cursor ? { cursor } : {}) });
    const accounts = page.delimitedPrefixes.map((prefix) => prefix.slice(2, -1));
    if (accounts.length) {
      const { results } = await env.DB.prepare("SELECT id FROM accounts WHERE id IN (SELECT value FROM json_each(?1))")
        .bind(JSON.stringify(accounts)).all<{ id: string }>();
      const held = new Set(results.map((row) => row.id));
      for (const account of accounts.filter((each) => !held.has(each))) {
        await deleteUnder(env.FILES, at.account(account));
        swept.accounts += 1;
      }
    }
    if (!page.truncated) break;
    cursor = page.cursor;
  }

  const exports = await env.DB.prepare("DELETE FROM exports WHERE created < ?1").bind(before).run();
  swept.exports = exports.meta.changes ?? 0;
  return swept;
}
