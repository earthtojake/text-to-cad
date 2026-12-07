import { createExecutionContext, createScheduledController, waitOnExecutionContext } from "cloudflare:test";
import { env } from "cloudflare:workers";
import { afterEach, describe, expect, it } from "vitest";

import { stamp } from "../src/auth/secrets";
import { HostedStorage } from "../src/storage";
import { GRANT_CURSOR, grantSweep, sweep } from "../src/sweep";
import worker from "../src/worker";
import { api } from "./browser";
import { person, refresh, signedInComputer } from "./computer";
import { account, call, manifestOf, packed, pushed, upload } from "./hosted";

const DAY = 24 * 60 * 60 * 1000;

async function keys(prefix: string): Promise<string[]> {
  return (await env.FILES.list({ prefix })).objects.map((object) => object.key).sort();
}

describe("the sweep", () => {
  it("deletes revisions no longer kept and the packs no kept revision names, once they are a day old", async () => {
    const owner = await account("sweeper000000000000000");
    const one = await pushed(owner, "s.xbf", [["s.xbf", "revision one"]]);
    expect((await call("/v1/shares", { method: "POST", as: owner, body: { source: "s.xbf" } })).status).toBe(201);
    const two = await pushed(owner, "s.xbf", [["s.xbf", "revision two"]]);
    const three = await pushed(owner, "s.xbf", [["s.xbf", "revision three"]]);
    const { packs: unnamed } = await packed([["u.xbf", "uploaded, never committed"]]);
    await upload(owner, unnamed);
    const file = one.entry.id;
    const all = [one, two, three].map((each) => `a/${owner}/p/${each.packs[0].id}`);

    // Nothing is a day old yet.
    expect(await sweep(env)).toMatchObject({ revisions: 0, packs: 0 });
    expect(await keys(`a/${owner}/m/${file}/`)).toEqual([1, 2, 3].map((revision) => `a/${owner}/m/${file}/${revision}`));

    // A day on: revision 2 (not current, pinned by no share) goes, and the packs only it and no revision named.
    expect(await sweep(env, Date.now() + 2 * DAY)).toMatchObject({ revisions: 1, packs: 2 });
    expect(await keys(`a/${owner}/m/${file}/`)).toEqual([1, 3].map((revision) => `a/${owner}/m/${file}/${revision}`));
    expect(await keys(`a/${owner}/p/`)).toEqual([all[0], all[2]].sort());
    const held = await env.DB.prepare("SELECT id FROM packs WHERE account = ?1 ORDER BY id").bind(owner).all<{ id: string }>();
    expect(held.results.map((row) => row.id)).toEqual([one.packs[0].id, three.packs[0].id].sort());
    // What is kept still reads: the share's revision and the current one.
    expect((await call(`/v1/files/s.xbf/content`, { as: owner })).status).toBe(200);
    const share = await (await call("/v1/shares", { as: owner })).json<{ shares: { id: string }[] }>();
    expect((await call(`/p/${share.shares[0].id}.zip`)).status).toBe(200);

    // Shared again, revision 1 is no longer pinned, and goes with its pack.
    expect((await call("/v1/shares", { method: "POST", as: owner, body: { source: "s.xbf" } })).status).toBe(200);
    expect(await sweep(env, Date.now() + 2 * DAY)).toMatchObject({ revisions: 1, packs: 1 });
    expect(await keys(`a/${owner}/p/`)).toEqual([all[2]]);
  });

  it("deletes a revision's pieces' index with its manifest, and the packs only its pieces named", async () => {
    const owner = await account("piecesweep000000000000");
    const { packs, files } = await packed([["p.xbf", "revision one"]]);
    const pieces = await packed([["xbf:1:p", "its structure"]]);
    await upload(owner, [...packs, ...pieces.packs]);
    const index = { format: "cad-pieces/1" as const, structurer: "1".repeat(20), mesher: "0".repeat(20),
                    document: files["p.xbf"].sha256, pieces: { structure: pieces.files } };
    const storage = new HostedStorage(env, "https://cad.fun");
    const committed = await storage.commit(owner, "p.xbf", manifestOf(files) as never, null, undefined, index);
    expect(committed).toMatchObject({ ok: true, pieces: true });
    const file = (committed as { entry: { id: string } }).entry.id;
    await pushed(owner, "p.xbf", [["p.xbf", "revision two"]]);
    expect(await keys(`a/${owner}/m/${file}/`)).toEqual([`a/${owner}/m/${file}/1`, `a/${owner}/m/${file}/1.pieces`,
                                                         `a/${owner}/m/${file}/2`]);

    expect(await sweep(env, Date.now() + 2 * DAY)).toMatchObject({ revisions: 1 });
    expect(await keys(`a/${owner}/m/${file}/`)).toEqual([`a/${owner}/m/${file}/2`]);
    expect(await keys(`a/${owner}/p/${pieces.packs[0].id}`)).toEqual([]);
  });

  it("deletes every object of an account D1 no longer holds, and the rows of day-old exports", async () => {
    const kept = await account("keptaccount00000000000");
    const gone = await account("goneaccount00000000000");
    await pushed(kept, "k.xbf", [["k.xbf", "kept"]]);
    await pushed(gone, "g.xbf", [["g.xbf", "gone"]]);
    await env.DB.prepare("DELETE FROM accounts WHERE id = ?1").bind(gone).run();
    await env.DB.prepare("INSERT INTO exports (id, account, name, format, bytes, sha256, created) VALUES "
      + "('old', ?1, 'k.step', 'step', 1, 'x', ?2), ('new', ?1, 'k.step', 'step', 1, 'x', ?3)")
      .bind(kept, new Date(Date.now() - 2 * DAY).toISOString(), new Date().toISOString()).run();

    const controller = createScheduledController({ scheduledTime: Date.now(), cron: "17 4 * * *" });
    const ctx = createExecutionContext();
    worker.scheduled(controller, env, ctx);
    await waitOnExecutionContext(ctx);

    expect(await keys(`a/${gone}/`)).toEqual([]);
    expect((await keys(`a/${kept}/`)).length).toBe(2);
    expect((await env.DB.prepare("SELECT id FROM exports").all<{ id: string }>()).results).toEqual([{ id: "new" }]);
  });

  it("deletes 1,000 rows a statement at most, and every row past its time all the same", async () => {
    const owner = await account("manyexports00000000000");
    await env.DB.prepare("WITH RECURSIVE n (i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 1001) "
      + "INSERT INTO exports (id, account, name, format, bytes, sha256, created) "
      + "SELECT 'many' || i, ?1, 'k.step', 'step', 1, 'x', ?2 FROM n")
      .bind(owner, new Date(Date.now() - 2 * DAY).toISOString()).run();
    // The sweep under a database that notes each statement it is sent.
    const sent: string[] = [];
    const noting = { ...env, DB: new Proxy(env.DB, { get: (db, key) => {
      if (key === "prepare") return (sql: string) => (sent.push(sql), db.prepare(sql));
      const value = Reflect.get(db, key);
      return typeof value === "function" ? value.bind(db) : value;
    } }) } as typeof env;
    expect(await sweep(noting, Date.now())).toMatchObject({ exports: 1001 });
    expect(await env.DB.prepare("SELECT count(*) AS n FROM exports WHERE account = ?1").bind(owner).first("n")).toBe(0);
    const deletes = sent.filter((sql) => sql.startsWith("DELETE FROM "));
    expect(new Set(deletes.map((sql) => sql.split(" ")[2]))).toEqual(new Set(["revisions", "packs", "exports", "sessions",
      "email_codes", "counters", "tokens", "reports", "actions"]));
    for (const sql of deletes) expect(sql).toMatch(/ WHERE rowid IN \(.* LIMIT \?2\)/);
    expect(deletes.filter((sql) => sql.startsWith("DELETE FROM exports "))).toHaveLength(2);
  });

  it("deletes sessions past their expiry, and personal tokens 30 days past theirs", async () => {
    const owner = await account("sessions00000000000000");
    const now = Date.now();
    await env.DB.prepare("INSERT INTO sessions (hash, account, created, expires, used) VALUES "
      + "('expired', ?1, ?2, ?3, ?2), ('valid', ?1, ?2, ?4, ?2)")
      .bind(owner, stamp(now - 40 * DAY), stamp(now - 1000), stamp(now + DAY)).run();
    await env.DB.prepare("INSERT INTO tokens (id, account, name, hash, created, expires) VALUES "
      + "('long', ?1, 'a', 'h1', ?2, ?3), ('lately', ?1, 'b', 'h2', ?2, ?4), ('later', ?1, 'c', 'h3', ?2, ?5), "
      + "('never', ?1, 'd', 'h4', ?2, NULL)")
      .bind(owner, stamp(now - 400 * DAY), stamp(now - 31 * DAY), stamp(now - DAY), stamp(now + DAY)).run();

    expect(await sweep(env, now)).toMatchObject({ sessions: 1, tokens: 1 });
    const sessions = await env.DB.prepare("SELECT hash FROM sessions WHERE account = ?1").bind(owner).all<{ hash: string }>();
    expect(sessions.results).toEqual([{ hash: "valid" }]);
    const tokens = await env.DB.prepare("SELECT id FROM tokens WHERE account = ?1 ORDER BY id").bind(owner).all<{ id: string }>();
    expect(tokens.results.map((row) => row.id)).toEqual(["lately", "later", "never"]);
    // Run again, it finds nothing more.
    expect(await sweep(env, now)).toMatchObject({ sessions: 0, tokens: 0 });
  });

  it("deletes email codes and sign-in counters past their time", async () => {
    const now = Date.now();
    await env.DB.batch([
      env.DB.prepare("INSERT INTO email_codes (id, email, hash, browser, tries, most, expires) VALUES "
        + "('code-old', 'a@example.com', 'h', 'b', 0, 5, ?1), ('code-live', 'a@example.com', 'h', 'b', 0, 5, ?2)")
        .bind(stamp(now - 1000), stamp(now + 60_000)),
      env.DB.prepare("INSERT INTO counters (key, count, until) VALUES ('count-old', 1, ?1), ('count-live', 1, ?2)")
        .bind(stamp(now - 1000), stamp(now + 60_000)),
    ]);
    const swept = await sweep(env, now);
    expect(swept.codes).toBeGreaterThanOrEqual(1);
    expect(swept.counters).toBeGreaterThanOrEqual(1);
    const codes = await env.DB.prepare("SELECT id FROM email_codes WHERE id LIKE 'code-%'").all<{ id: string }>();
    expect(codes.results).toEqual([{ id: "code-live" }]);
    const counters = await env.DB.prepare("SELECT key FROM counters WHERE key LIKE 'count-%'").all<{ key: string }>();
    expect(counters.results).toEqual([{ key: "count-live" }]);
  });

  describe("the authorization server's grants", () => {
    afterEach(() => Object.assign(grantSweep, { checks: 500, batch: 100 }));

    /** A computer signed in, and beside its grant `expired` copies of it whose time is over and a token of a grant
     * that is gone, written as the provider writes them but with no expiry of KV's own. */
    async function grants(expired: number) {
      const { browser, account: owner } = await person();
      const pair = await signedInComputer(browser);
      const [kept] = (await env.OAUTH_KV.list({ prefix: `grant:${owner}:` })).keys.map((key) => key.name);
      const record = await env.OAUTH_KV.get<Record<string, unknown>>(kept, "json");
      const past = Math.floor(Date.now() / 1000) - 60;
      for (let each = 0; each < expired; each++) {
        await env.OAUTH_KV.put(`grant:${owner}:expired${each}`, JSON.stringify({ ...record, id: `expired${each}`, expiresAt: past }));
      }
      await env.OAUTH_KV.put(`token:${owner}:gone:orphan`, JSON.stringify({ id: "orphan", grantId: "gone", userId: owner,
        expiresAt: past + 3600 }));
      return { owner, pair, kept };
    }

    async function left(owner: string): Promise<string[]> {
      return (await env.OAUTH_KV.list({ prefix: `grant:${owner}:` })).keys.map((key) => key.name).sort();
    }

    it("revokes the expired ones and the tokens of none, and leaves a grant still valid working", async () => {
      const { owner, pair, kept } = await grants(2);
      expect(await sweep(env)).toMatchObject({ grants: 2 });
      expect(await left(owner)).toEqual([kept]);
      expect(await env.OAUTH_KV.get(`token:${owner}:gone:orphan`)).toBeNull();
      expect(await env.OAUTH_KV.get(GRANT_CURSOR)).toBeNull();
      // The computer's grant still acts, and still refreshes.
      expect((await api("/v1/account", { token: pair.access_token })).status).toBe(200);
      expect((await refresh(pair.refresh_token)).status).toBe(200);
      // Run again, it finds nothing more.
      expect(await sweep(env)).toMatchObject({ grants: 0 });
      expect(await left(owner)).toEqual([kept]);
    });

    it("checks a bounded number of keys a sweep, the next going on where it stopped", async () => {
      const { owner, kept } = await grants(3);
      Object.assign(grantSweep, { checks: 1, batch: 1 });
      await sweep(env);
      expect(await env.OAUTH_KV.get(GRANT_CURSOR)).not.toBeNull();
      let sweeps = 1;
      while (await env.OAUTH_KV.get(GRANT_CURSOR)) {
        await sweep(env);
        sweeps += 1;
        expect(sweeps).toBeLessThan(20);
      }
      expect(sweeps).toBeGreaterThan(3);
      expect(await left(owner)).toEqual([kept]);
      expect(await env.OAUTH_KV.get(`token:${owner}:gone:orphan`)).toBeNull();
    });
  });
});
