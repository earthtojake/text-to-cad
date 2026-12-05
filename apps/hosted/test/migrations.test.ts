import { env } from "cloudflare:workers";
import { describe, expect, it } from "vitest";

describe("the migrations", () => {
  it("make every table the service keeps", async () => {
    const { results } = await env.DB.prepare(
      "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE 'd1_%' AND name NOT LIKE '_cf_%' ORDER BY name",
    ).all<{ name: string }>();
    expect(results.map((row) => row.name)).toEqual(["accounts", "actions", "builds", "counters",
      "email_codes", "exports", "files", "identities", "packs", "reports", "revision_packs", "revisions", "sessions",
      "shares", "takedowns", "tokens", "usage"]);
  });

  it("delete every row of an account with it, and keep two names of one key one file", async () => {
    const now = "2026-12-04T09:00:00Z";
    await env.DB.batch([
      env.DB.prepare("INSERT INTO accounts (id, email, created) VALUES ('a1', 'ada@example.com', ?)").bind(now),
      env.DB.prepare("INSERT INTO files (id, account, name, name_key, kind, revision, bytes, created, updated) "
        + "VALUES ('f1', 'a1', 'Part.step', 'part.step', 'step', 1, 10, ?1, ?1)").bind(now),
      env.DB.prepare("INSERT INTO revisions (file, revision, bytes, created) VALUES ('f1', 1, 10, ?)").bind(now),
      env.DB.prepare("INSERT INTO packs (account, id, bytes, created) VALUES ('a1', 'p', 10, ?)").bind(now),
      env.DB.prepare("INSERT INTO revision_packs (file, revision, account, pack) VALUES ('f1', 1, 'a1', 'p')"),
      env.DB.prepare("INSERT INTO shares (id, account, file, revision, created, updated) VALUES ('s1', 'a1', 'f1', 1, ?1, ?1)").bind(now),
    ]);
    await expect(env.DB.prepare("INSERT INTO files (id, account, name, name_key, kind, revision, bytes, created, updated) "
      + "VALUES ('f2', 'a1', 'PART.step', 'part.step', 'step', 1, 10, ?1, ?1)").bind(now).run()).rejects.toThrow(/UNIQUE/);
    await env.DB.prepare("DELETE FROM accounts WHERE id = 'a1'").run();
    for (const table of ["files", "revisions", "packs", "revision_packs", "shares"]) {
      expect(await env.DB.prepare(`SELECT count(*) AS n FROM ${table}`).first("n"), table).toBe(0);
    }
  });
});
