import { env } from "cloudflare:workers";
import { beforeAll, describe, expect, it } from "vitest";

import { HostedStorage } from "../src/storage";
import { account, call, commit, gzip, manifestOf, packed, pushed, refusal, sha256, upload } from "./hosted";

const ADA = "ada0000000000000000000";
const BOB = "bob0000000000000000000";
const MODEL = [["bracket.xbf", "a model's document"], ["meshes/base.stl", "solid base"]] as [string, string][];

beforeAll(async () => {
  await account(ADA);
  await account(BOB);
});

describe("packs", () => {
  it("says which packs the account lacks, each once and sorted, and keeps one only of its own SHA-256", async () => {
    const { packs } = await packed([["a.xbf", "one"]], [["b.xbf", "two"]]);
    const ids = packs.map((pack) => pack.id);
    const missing = await call("/v1/packs/missing", { method: "POST", as: ADA, body: { packs: [...ids, ids[0]] } });
    expect(await missing.json()).toEqual({ missing: [...ids].sort() });
    const kept = await call(`/v1/packs/${ids[0]}`, { method: "PUT", as: ADA, body: packs[0].bytes });
    expect(kept.status).toBe(201);
    expect(await kept.json()).toEqual({ pack: ids[0], bytes: packs[0].bytes.byteLength });
    expect(await (await call("/v1/packs/missing", { method: "POST", as: ADA, body: { packs: ids } })).json())
      .toEqual({ missing: [ids[1]] });
    // Another account holds no copy of it.
    expect(await (await call("/v1/packs/missing", { method: "POST", as: BOB, body: { packs: ids } })).json())
      .toEqual({ missing: [...ids].sort() });
    await refusal(await call(`/v1/packs/${ids[1]}`, { method: "PUT", as: ADA, body: packs[0].bytes }), 400, "bad_pack");
    await refusal(await call("/v1/packs/missing", { method: "POST", as: ADA, body: { packs: ["XYZ"] } }), 400, "bad_request");
  });

  it("takes a pack of its Content-Length only, within the limit", async () => {
    const id = await sha256("x");
    await refusal(await call(`/v1/packs/${id}`, { method: "PUT", as: ADA, body: "x", headers: { "Content-Length": "" } }),
                  411, "length_required");
    const small = { ...env, MAX_PACK_BYTES: "4" };
    await refusal(await call(`/v1/packs/${await sha256("hello")}`, { method: "PUT", as: ADA, body: "hello", bindings: small }),
                  413, "too_large");
    // Uploads and commits need cad:build.
    await refusal(await call(`/v1/packs/${id}`, { method: "PUT", as: `${ADA} cad:read`, body: "x" }), 403, "forbidden");
  });
});

describe("a commit", () => {
  it("makes a file (201), then each next revision (200), its entry saying what it is", async () => {
    const { packs, files } = await packed(MODEL);
    await upload(ADA, packs);
    const made = await commit(ADA, "parts/bracket.xbf", manifestOf(files));
    expect(made.status).toBe(201);
    expect(made.headers.get("ETag")).toBe('"1"');
    const entry = await made.json<{ id: string }>();
    expect(entry).toMatchObject({ name: "parts/bracket.xbf", kind: "xbf", bytes: 18, revision: 1,
                                  link: `https://cad.fun/p/${entry.id}`, share: null, made_by: null });
    expect(entry.id).toMatch(/^[A-Za-z0-9_][A-Za-z0-9_-]{21}$/);
    const again = await commit(ADA, "parts/bracket.xbf", manifestOf(files));
    expect(again.status).toBe(200);
    expect(await again.json()).toMatchObject({ id: entry.id, revision: 2 });
    // Two names of one collision key are one file.
    expect(await (await commit(ADA, "Parts/Bracket.XBF", manifestOf(files))).json())
      .toMatchObject({ id: entry.id, name: "parts/bracket.xbf", revision: 3 });
    expect(await (await call("/v1/files/parts/bracket.xbf", { as: ADA })).json()).toMatchObject({ id: entry.id, revision: 3 });
  });

  it("refuses a manifest that names packs the account does not hold, naming each once, sorted", async () => {
    const { packs, files } = await packed([["a.xbf", "first"]], [["b.stl", "second"]]);
    const body = await refusal(await commit(ADA, "missing.xbf", manifestOf(files)), 409, "missing_packs");
    expect(body.missing).toEqual(packs.map((pack) => pack.id).sort());
    await upload(ADA, packs.slice(0, 1));
    expect((await refusal(await commit(ADA, "missing.xbf", manifestOf(files)), 409, "missing_packs")).missing)
      .toEqual([packs[1].id]);
    // Another account's copy is not this one's.
    await upload(BOB, packs.slice(1));
    await refusal(await commit(ADA, "missing.xbf", manifestOf(files)), 409, "missing_packs");
    await upload(ADA, packs.slice(1));
    expect((await commit(ADA, "missing.xbf", manifestOf(files))).status).toBe(201);
    expect((await call("/v1/files/missing.xbf", { as: ADA })).status).toBe(200);
  });

  it("replaces only the revision If-Match names, and makes only a new file with If-None-Match: *", async () => {
    const { files } = await pushed(ADA, "cas.step", [["cas.step", "ISO-10303-21;"]]);
    const manifest = manifestOf(files, { kind: "step", name: "cas.step" });
    await refusal(await commit(ADA, "cas.step", manifest, { "If-None-Match": "*" }), 409, "conflict");
    await refusal(await commit(ADA, "cas.step", manifest, { "If-Match": '"2"' }), 409, "conflict");
    expect((await commit(ADA, "cas.step", manifest, { "If-Match": '"1"' })).status).toBe(200);
    // The commit that read revision 1 lost to the one that made revision 2.
    await refusal(await commit(ADA, "cas.step", manifest, { "If-Match": '"1"' }), 409, "conflict");
    expect((await commit(ADA, "fresh.step", manifest, { "If-None-Match": "*" })).status).toBe(201);
    await refusal(await commit(ADA, "fresh.step", manifest, { "If-Match": '"1"', "If-None-Match": "*" }), 400, "bad_request");
  });

  it("lets one of two commits of one revision win, as one compare and set", async () => {
    const { files } = await pushed(ADA, "race.xbf", MODEL);
    const answers = await Promise.all([1, 2, 3].map(() => commit(ADA, "race.xbf", manifestOf(files), { "If-Match": '"1"' })));
    expect(answers.map((answer) => answer.status).sort()).toEqual([200, 409, 409]);
    const storage = new HostedStorage(env, "https://cad.fun");
    const row = await storage.file(ADA, "race.xbf");
    expect(row?.revision).toBe(2);
    expect((await storage.readManifest(ADA, row!.id))?.revision).toBe(2);
  });

  it("refuses a manifest not of its file's shape: its format, its document's kind, a path, a range past its pack", async () => {
    const { packs, files } = await packed(MODEL);
    await upload(ADA, packs);
    const good = manifestOf(files);
    const cases: [string, unknown][] = [
      ["bad.xbf", { ...good, format: "cad-share/3" }],
      ["bad.step", good],
      ["bad.xbf", { ...good, files: { "../x.xbf": files["bracket.xbf"] } }],
      ["bad.xbf", { ...good, extra: 1 }],
      ["bad.stl", manifestOf(files, { kind: "stl", document: "meshes/base.stl", source: { "a.py": files["bracket.xbf"] } })],
      ["bad.xbf", manifestOf({ "bracket.xbf": { ...files["bracket.xbf"], at: [[packs[0].id, 0, 10_000]] } })],
      ["notes.txt", good],
    ];
    for (const [name, manifest] of cases) await refusal(await commit(ADA, name, manifest), 400, "bad_request");
    await refusal(await commit(ADA, "bad.xbf", "{"), 400, "bad_request");
    expect((await call("/v1/files/bad.xbf", { as: ADA })).status).toBe(404);
  });

  it("refuses packs over one commit's limit (too_large), and past the account's stored bytes (quota_exceeded)", async () => {
    const owner = await account("quota00000000000000000");
    const { packs, files } = await packed([["a.xbf", "x".repeat(4000)]], [["b.xbf", "y".repeat(4000)]]);
    await upload(owner, packs);
    const [first, second] = packs.map((pack) => pack.bytes.byteLength);
    const one = manifestOf({ "a.xbf": files["a.xbf"] }, { name: "a" });
    const two = manifestOf({ "b.xbf": files["b.xbf"] }, { name: "b" });

    const tight = { ...env, MAX_BUILD_BYTES: String(first + second - 1) };
    const both = { ...one, files: { ...one.files, ...two.files } };
    await refusal(await callWith(tight, owner, "both.xbf", both), 413, "too_large");

    const quota = { ...env, FREE_STORED_BYTES: String(first + second - 1) };
    expect((await callWith(quota, owner, "a.xbf", one)).status).toBe(201);
    // A new revision naming the same packs keeps nothing more.
    expect((await callWith(quota, owner, "a.xbf", one)).status).toBe(200);
    const refused = await refusal(await callWith(quota, owner, "b.xbf", two), 403, "quota_exceeded");
    expect(refused).toMatchObject({ used: first, limit: first + second - 1 });
    expect((await call("/v1/files/b.xbf", { as: owner })).status).toBe(404);
    // Reads and deletes go on; a delete frees what its file kept.
    expect((await call("/v1/files/a.xbf/content", { as: owner })).status).toBe(200);
    expect((await call("/v1/files/a.xbf", { method: "DELETE", as: owner })).status).toBe(204);
    expect((await callWith(quota, owner, "b.xbf", two)).status).toBe(201);
    expect(await new HostedStorage(env, "https://cad.fun").storedBytes(owner)).toBe(second);
  });
});

describe("a revision's pieces", () => {
  const storage = () => new HostedStorage(env, "https://cad.fun");

  /** A model pushed with its pieces' packs uploaded: its manifest, and its pieces' index of the document's own file. */
  async function made(owner: string, pieces: [string, string][] = [["xbf:1:bracket", "the structure"], ["k1@T", "a mesh"]]) {
    const { packs, files } = await packed(MODEL);
    await upload(owner, packs);
    const made = await packed(pieces);
    await upload(owner, made.packs);
    const [structure, ...meshes] = Object.entries(made.files);
    const index = { format: "cad-pieces/1" as const, structurer: "1".repeat(20), mesher: "0".repeat(20),
                    document: files["bracket.xbf"].sha256, pieces: { structure: Object.fromEntries([structure]), mesh: Object.fromEntries(meshes) } };
    return { manifest: manifestOf(files), index, pack: made.packs[0], document: packs[0] };
  }

  it("are kept beside the revision, their packs named by it and counted in what the account stores", async () => {
    const owner = await account("pieces0000000000000000");
    const { manifest, index, pack, document } = await made(owner);
    const committed = await storage().commit(owner, "kept.xbf", manifest as never, null, undefined, index);
    expect(committed).toMatchObject({ ok: true, created: true, pieces: true });
    const file = (committed as { entry: { id: string } }).entry.id;
    expect(await storage().readPieces(owner, file, 1)).toEqual(index);
    expect(await storage().storedBytes(owner)).toBe(document.bytes.byteLength + pack.bytes.byteLength);
    const named = await env.DB.prepare("SELECT 1 FROM revision_packs WHERE file = ?1 AND pack = ?2").bind(file, pack.id).first();
    expect(named).not.toBeNull();

    // The next revision without has none; the first still has its own.
    expect(await storage().commit(owner, "kept.xbf", manifest as never, null)).toMatchObject({ ok: true, pieces: false });
    expect(await storage().readPieces(owner, file, 2)).toBeNull();
    expect(await storage().readPieces(owner, file, 1)).toEqual(index);

    // They go with the file.
    expect((await call("/v1/files/kept.xbf", { method: "DELETE", as: owner })).status).toBe(204);
    expect((await env.FILES.list({ prefix: `a/${owner}/m/${file}/` })).objects).toEqual([]);
  });

  it("are left out, the revision committed all the same, where not of the document, their shape, their packs or the quota", async () => {
    const owner = await account("pieceless000000000000");
    const { manifest, index, pack } = await made(owner);
    const cases: [string, unknown][] = [
      ["of another document", { ...index, document: "cd".repeat(32) }],
      ["of a structurer not its name", { ...index, structurer: "the structurer" }],
      ["of a producer besides", { ...index, producer: "ab".repeat(32) }],
      ["of a mesher not its name", { ...index, mesher: "the mesher" }],
      ["of a kind no page reads", { ...index, pieces: { ...index.pieces, picture: index.pieces.mesh } }],
      ["with a pack not held", { ...index, pieces: { mesh: { "k1@T": { ...index.pieces.mesh["k1@T"], at: [["ef".repeat(32), 0, 4]] } } } }],
      ["with a range past its pack", { ...index, pieces: { mesh: { "k1@T": { ...index.pieces.mesh["k1@T"], at: [[pack.id, 0, 10_000]] } } } }],
      ["with an id too long", { ...index, pieces: { mesh: { ["k".repeat(513)]: index.pieces.mesh["k1@T"] } } }],
    ];
    for (const [why, given] of cases) {
      const committed = await storage().commit(owner, "left.xbf", manifest as never, null, undefined, given as never);
      expect(committed, why).toMatchObject({ ok: true, pieces: false });
      const { entry } = committed as { entry: { id: string; revision: number } };
      expect(await storage().readPieces(owner, entry.id, entry.revision), why).toBeNull();
    }

    // Past the account's stored bytes with them, but not without: the revision is kept, its pieces are not.
    const quota = await account("piecequota000000000000");
    const tight = await made(quota, [["xbf:1:bracket", "s".repeat(4000)]]);
    const without = await storage().storedAfter(quota, [...new Set(Object.values(tight.manifest.files).flatMap((file) => file.at.map(([id]) => id)))]);
    const limited = new HostedStorage({ ...env, FREE_STORED_BYTES: String(without) }, "https://cad.fun");
    expect(await limited.commit(quota, "q.xbf", tight.manifest as never, null, undefined, tight.index))
      .toMatchObject({ ok: true, created: true, pieces: false });
    expect(await storage().storedBytes(quota)).toBe(without);
  });

  it("are left out, the revision committed all the same, where a pack only they name is swept meanwhile", async () => {
    const owner = await account("pieceswept000000000000");
    const { manifest, index, pack } = await made(owner);
    let swept = false;
    // The sweep takes the pieces' pack between the commit's checks and its rows.
    const DB = new Proxy(env.DB, {
      get(target, key) {
        if (key !== "batch") {
          const value = Reflect.get(target, key);
          return typeof value === "function" ? value.bind(target) : value;
        }
        return async (statements: D1PreparedStatement[]) => {
          if (!swept) {
            swept = true;
            await target.prepare("DELETE FROM packs WHERE account = ?1 AND id = ?2").bind(owner, pack.id).run();
          }
          return target.batch(statements);
        };
      },
    });
    const committed = await new HostedStorage({ ...env, DB }, "https://cad.fun")
      .commit(owner, "swept.xbf", manifest as never, null, undefined, index);
    expect(swept).toBe(true);
    expect(committed).toMatchObject({ ok: true, created: true, pieces: false });
    const { entry } = committed as { entry: { id: string; revision: number } };
    expect(await storage().readPieces(owner, entry.id, entry.revision)).toBeNull();
  });

  it("left at a revision's key by an earlier write are deleted where its commit keeps none", async () => {
    const owner = await account("piecestale000000000000");
    const { manifest, index } = await made(owner);
    const first = await storage().commit(owner, "stale.xbf", manifest as never, null);
    const { entry } = first as { entry: { id: string; revision: number } };
    // An index of another document at the next revision's key (an orphaned write, a delete cut short).
    const key = `a/${owner}/m/${entry.id}/${entry.revision + 1}.pieces`;
    await env.FILES.put(key, JSON.stringify({ ...index, document: "cd".repeat(32) }));
    expect(await storage().commit(owner, "stale.xbf", manifest as never, null)).toMatchObject({ ok: true, pieces: false });
    expect(await env.FILES.head(key)).toBeNull();
    expect(await storage().readPieces(owner, entry.id, entry.revision + 1)).toBeNull();
  });
});

describe("an account's files", () => {
  it("are 10,000 at most: a new one past them is refused, a new revision of one is not", async () => {
    const owner = await account("many00000000000000000a");
    await pushed(owner, "kept.xbf", MODEL);
    await env.DB.prepare(
      "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 9999) INSERT INTO files "
      + "(id, account, name, name_key, kind, revision, bytes, created, updated) "
      + "SELECT 'f' || i, ?1, 'f' || i || '.xbf', 'f' || i || '.xbf', 'xbf', 1, 1, '', '' FROM n",
    ).bind(owner).run();
    const { packs, files } = await packed(MODEL);
    await upload(owner, packs);
    const refused = await refusal(await commit(owner, "one-more.xbf", manifestOf(files)), 403, "quota_exceeded");
    expect(refused).toMatchObject({ used: 10_000, limit: 10_000 });
    expect((await commit(owner, "kept.xbf", manifestOf(files))).status).toBe(200);
  });
});

/** A commit under bindings of the test's own (a limit lowered). */
async function callWith(bindings: typeof env, as: string, name: string, manifest: unknown) {
  return call(`/v1/files/${name}`, { method: "PUT", as, body: manifest, bindings });
}

describe("reading and deleting files", () => {
  it("answers a file's own bytes, inflated from its packs, with its revision", async () => {
    const big = "line of a STEP file\n".repeat(20_000);
    const member = await gzip(big);
    // The member split over two packs.
    const cut = Math.floor(member.byteLength / 2);
    const parts = [member.slice(0, cut), member.slice(cut)];
    const ids = await Promise.all(parts.map((part) => sha256(part)));
    await upload(ADA, parts.map((bytes, index) => ({ id: ids[index], bytes })));
    const entry = { sha256: await sha256(big), bytes: big.length, at: [[ids[0], 0, cut], [ids[1], 0, parts[1].byteLength]] };
    const manifest = manifestOf({ "big.step": entry as never }, { kind: "step", name: "big.step" });
    expect((await commit(ADA, "data/big.step", manifest)).status).toBe(201);
    const content = await call("/v1/files/data/big.step/content", { as: ADA });
    expect(content.status).toBe(200);
    expect(content.headers.get("Content-Disposition")).toBe(`attachment; filename="big.step"; filename*=UTF-8''big.step`);
    expect(content.headers.get("ETag")).toBe('"1"');
    expect(new TextDecoder().decode(await content.arrayBuffer())).toBe(big);
  });

  it("lists the account's files by name, a page at a time, by prefix and by kind", async () => {
    const owner = await account("lister0000000000000000");
    for (const name of ["b/two.xbf", "a/one.xbf", "b/three.stl", "c.xbf"]) {
      const kind = name.endsWith(".stl") ? "stl" : "xbf";
      const { packs, files } = await packed([[name.split("/").at(-1)!, name]]);
      await upload(owner, packs);
      expect((await commit(owner, name, manifestOf(files, { kind }))).status).toBe(201);
    }
    const names = async (query: string) => {
      const page = await (await call(`/v1/files${query}`, { as: owner })).json<{ files: { name: string }[]; next: string | null }>();
      return { names: page.files.map((file) => file.name), next: page.next };
    };
    expect(await names("")).toEqual({ names: ["a/one.xbf", "b/three.stl", "b/two.xbf", "c.xbf"], next: null });
    const first = await names("?limit=3");
    expect(first.names).toEqual(["a/one.xbf", "b/three.stl", "b/two.xbf"]);
    expect(await names(`?limit=3&cursor=${first.next}`)).toEqual({ names: ["c.xbf"], next: null });
    expect((await names("?prefix=b/")).names).toEqual(["b/three.stl", "b/two.xbf"]);
    expect((await names("?kind=stl")).names).toEqual(["b/three.stl"]);
    await refusal(await call("/v1/files?kind=txt", { as: owner }), 400, "bad_request");
    await refusal(await call("/v1/files?limit=500", { as: owner }), 400, "bad_request");
    // Another account sees none of them.
    expect((await names("?prefix=b/")).names.length).toBe(2);
    expect((await (await call("/v1/files?prefix=b/", { as: BOB })).json<{ files: unknown[] }>()).files).toEqual([]);
  });

  it("deletes a file, every revision and share of it, and its manifests", async () => {
    const { entry } = await pushed(ADA, "gone.xbf", MODEL);
    expect((await call("/v1/shares", { method: "POST", as: ADA, body: { source: "gone.xbf" } })).status).toBe(201);
    expect((await call("/v1/files/gone.xbf", { method: "DELETE", as: `${ADA} cad:read` })).status).toBe(403);
    expect((await call("/v1/files/gone.xbf", { method: "DELETE", as: ADA })).status).toBe(204);
    await refusal(await call("/v1/files/gone.xbf", { as: ADA }), 404, "not_found");
    await refusal(await call("/v1/files/gone.xbf", { method: "DELETE", as: ADA }), 404, "not_found");
    expect(await env.DB.prepare("SELECT count(*) AS n FROM shares WHERE file = ?1").bind(entry.id).first("n")).toBe(0);
    expect(await env.DB.prepare("SELECT count(*) AS n FROM revisions WHERE file = ?1").bind(entry.id).first("n")).toBe(0);
    expect((await env.FILES.list({ prefix: `a/${ADA}/m/${entry.id}/` })).objects).toEqual([]);
  });

  it("is a bearer token's only: the browser's session reads documents, not the files' routes", async () => {
    const cookie = async (request: Request) => (request.headers.get("Cad-Test-Account")
      ? { account: ADA, scopes: new Set(["cad:read", "cad:build"] as const), via: "cookie" as const } : null);
    const { router, ROUTES } = await import("../src/worker");
    const handle = router(ROUTES, cookie);
    const { createExecutionContext } = await import("cloudflare:test");
    const asked = await handle(new Request("https://cad.fun/v1/files", { headers: { "Cad-Test-Account": ADA } }), env,
                               createExecutionContext());
    await refusal(asked, 401, "unauthorized");
  });
});
