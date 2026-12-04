import { createExecutionContext, createScheduledController, waitOnExecutionContext } from "cloudflare:test";
import { env } from "cloudflare:workers";
import { describe, expect, it } from "vitest";

import { sweep } from "../src/sweep";
import worker from "../src/worker";
import { account, call, packed, pushed, upload } from "./hosted";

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
    expect((await call(`/s/${share.shares[0].id}.zip`)).status).toBe(200);

    // Shared again, revision 1 is no longer pinned, and goes with its pack.
    expect((await call("/v1/shares", { method: "POST", as: owner, body: { source: "s.xbf" } })).status).toBe(200);
    expect(await sweep(env, Date.now() + 2 * DAY)).toMatchObject({ revisions: 1, packs: 1 });
    expect(await keys(`a/${owner}/p/`)).toEqual([all[2]]);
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
});
