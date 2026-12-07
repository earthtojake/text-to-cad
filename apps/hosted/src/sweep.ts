/**
 * The daily sweep (the Worker's `scheduled` handler): what no account keeps any longer is deleted.
 *
 * - A revision that is not its file's current one, that no share pins, and that was made over a day ago (a page may
 *   still be reading one younger), with its manifest.
 * - A pack no kept revision names, uploaded over a day ago (a commit may be about to name one younger).
 * - Every object of an account D1 no longer holds (an account deleted at once in D1, its objects here).
 * - The rows of exports made over a day ago (their files are R2's lifecycle rule's).
 * - Sessions past their expiry, at once: nothing answers to one, and nothing points at one. Email codes and the
 *   hourly counters of signing in, past theirs, at once too.
 * - Personal tokens 30 days past their expiry: until then the account page still lists one, so a person sees why a
 *   CI job stopped signing in. A revoked token is deleted as it is revoked, a session ended as it is signed out of.
 * - Reports resolved over a year ago, and operators' actions made over a year ago (`KEPT_REPORT_MS`). An open report
 *   is kept until it is resolved; a takedown, which holds no personal data, is kept for good, so a share stays down.
 * - The authorization server's grants that expired or whose client is gone, and its tokens whose grant is gone (the
 *   provider's own purge, `grantSweep.checks` keys of each a sweep, the next sweep going on where this one stopped).
 *
 * KV expires what else it keeps by itself (device flows, sign-in round trips, upload links, used
 * refresh tokens' marks, and most grants and access tokens): nothing of it is swept.
 */

import { KEPT_REPORT_MS } from "./abuse";
import { helpers } from "./auth/provider";
import { stamp } from "./auth/secrets";
import type { Env } from "./env";
import { at, deleteUnder, KEPT_MS } from "./storage";

/** At most this many rows a statement, and keys an R2 call. */
const BATCH = 1000;
/** A personal token is kept this long past its expiry. */
export const EXPIRED_TOKEN_MS = 30 * 24 * 3600 * 1000;
/** The provider's keys a sweep checks at most, of its grants and of its tokens each, `batch` a call (its own default is
 * 50, kept low for a Worker's subrequests: each key checked is a read of KV, each grant purged a few more). */
export const grantSweep = { checks: 500, batch: 100 };
/** Where the provider's purge stopped, in KV, for the next sweep to go on from. */
export const GRANT_CURSOR = "sweep:grants";

export interface Swept {
  revisions: number;
  packs: number;
  accounts: number;
  exports: number;
  sessions: number;
  codes: number;
  counters: number;
  tokens: number;
  reports: number;
  actions: number;
  grants: number;
}

/** Deletes the rows `select` (a query of rowids, `?1` the time, `?2` the batch) finds, a batch at a time: how many. */
async function deleteRows(env: Env, table: string, select: string, time: string): Promise<number> {
  let deleted = 0;
  for (;;) {
    const done = await env.DB.prepare(`DELETE FROM ${table} WHERE rowid IN (${select} LIMIT ?2)`).bind(time, BATCH).run();
    const changes = done.meta.changes ?? 0;
    deleted += changes;
    if (changes < BATCH) return deleted;
  }
}

/** The provider's purge of expired and orphaned grants and tokens, `grantSweep.checks` keys of each at most: how many grants it
 * revoked. A cursor KV no longer takes (a key space changed under it) starts the purge over. */
async function purgeGrants(env: Env): Promise<number> {
  const api = await helpers(env);
  let cursor = (await env.OAUTH_KV.get(GRANT_CURSOR)) ?? undefined;
  let purged = 0;
  for (let checked = 0; checked < grantSweep.checks; checked += grantSweep.batch) {
    let result;
    try {
      result = await api.purgeExpiredData({ batchSize: grantSweep.batch, cursor });
    } catch (thrown) {
      if (cursor === undefined) throw thrown;
      cursor = undefined;
      continue;
    }
    purged += result.grantsPurged;
    cursor = result.done ? undefined : result.cursor;
    if (cursor === undefined) break;
  }
  if (cursor === undefined) await env.OAUTH_KV.delete(GRANT_CURSOR);
  else await env.OAUTH_KV.put(GRANT_CURSOR, cursor);
  return purged;
}

/** One sweep at `now` (milliseconds): what it deleted, by kind. */
export async function sweep(env: Env, now: number = Date.now()): Promise<Swept> {
  const before = new Date(now - KEPT_MS).toISOString();
  const swept: Swept = { revisions: 0, packs: 0, accounts: 0, exports: 0, sessions: 0, codes: 0, counters: 0, tokens: 0,
    reports: 0, actions: 0, grants: 0 };

  // Revisions no longer kept, and their manifests and pieces' indexes. The packs they named go below, in the same
  // sweep.
  for (;;) {
    const { results } = await env.DB.prepare(
      "DELETE FROM revisions WHERE rowid IN (SELECT r.rowid FROM revisions r JOIN files f ON f.id = r.file "
      + "WHERE r.revision <> f.revision AND r.created < ?1 "
      + "AND NOT EXISTS (SELECT 1 FROM shares s WHERE s.file = r.file AND s.revision = r.revision) LIMIT ?2) "
      + "RETURNING file, revision, (SELECT account FROM files WHERE id = file) AS account",
    ).bind(before, BATCH).all<{ file: string; revision: number; account: string }>();
    if (!results.length) break;
    // A revision's manifest and pieces' index in one delete, so neither outlives the other (a delete takes 1000 keys
    // at most: 500 revisions').
    for (let from = 0; from < results.length; from += 500) {
      await env.FILES.delete(results.slice(from, from + 500).flatMap((row) => [
        at.manifest(row.account, row.file, row.revision), at.pieces(row.account, row.file, row.revision)]));
    }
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

  swept.exports = await deleteRows(env, "exports", "SELECT rowid FROM exports WHERE created < ?1", before);

  // Sessions, email codes, sign-in counters and personal tokens past their time: an expiry is a stamp, compared as
  // text.
  swept.sessions = await deleteRows(env, "sessions", "SELECT rowid FROM sessions WHERE expires <= ?1", stamp(now));
  swept.codes = await deleteRows(env, "email_codes", "SELECT rowid FROM email_codes WHERE expires <= ?1", stamp(now));
  swept.counters = await deleteRows(env, "counters", "SELECT rowid FROM counters WHERE until <= ?1", stamp(now));
  swept.tokens = await deleteRows(env, "tokens", "SELECT rowid FROM tokens WHERE expires <= ?1",
    stamp(now - EXPIRED_TOKEN_MS));

  // Reports a year after they were resolved, and operators' actions a year after they were made: times are ISO text.
  const year = new Date(now - KEPT_REPORT_MS).toISOString();
  swept.reports = await deleteRows(env, "reports", "SELECT rowid FROM reports WHERE state = 'resolved' AND resolved < ?1", year);
  swept.actions = await deleteRows(env, "actions", "SELECT rowid FROM actions WHERE created < ?1", year);

  swept.grants = await purgeGrants(env);
  return swept;
}
