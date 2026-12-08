import { SELF } from "cloudflare:test";
import { env } from "cloudflare:workers";
import { afterEach, describe, expect, it } from "vitest";

import WIRE from "../../../packages/core/src/lib/xbf/derived-wire.json";
import { checkPieces, PIECE_KINDS, PIECES_MOST } from "../src/api/manifest";
import { answering, crc32Combine } from "../src/api/pieces";
import { newId } from "../src/ids";
import { type BuildJob, MESHER, pageModule, runBuild, STRUCTURER } from "../src/objects/runs";
import { at, HostedStorage, type ManifestFile, type PiecesIndex } from "../src/storage";
import { call, crc32, inflated, joinable, manifestOf, ORIGIN, packed, pushed, sha256, upload } from "./hosted";
import { fresh, machine } from "./machine";
import { type Planned, ran } from "./main";
import { tokenOf, tool } from "./mcp";

const PRODUCER = "ab".repeat(32);
const OTHER_MESHER = "0".repeat(20);
const OTHER_STRUCTURER = "1".repeat(20);
const UTF8 = new TextEncoder();

/** The bindings with a page whose module is `producer` (none: no page). */
function served(producer: string | null, more: Partial<typeof env> = {}): typeof env {
  const assets = {
    fetch: async (request: Request) => (producer && new URL(request.url).pathname === "/libcad/manifest.json"
      ? Response.json({ module: { wasm: "libcad.wasm", sha256: producer } })
      : new Response("not found", { status: 404 })),
  };
  return { ...env, ...more, ASSETS: assets as unknown as Fetcher };
}

/** A module of the account's own, and a build of it. */
async function moduleOf(owner: string): Promise<BuildJob> {
  const { entry } = await pushed(owner, "arm.py", [["arm.py", "print('arm')"]]);
  return { kind: "build", id: newId(), account: owner, origin: ORIGIN, name: "arm.py", revision: entry.revision,
           inputs: [], seconds: 60 };
}

/** One piece as the runner sends it: what the report says of it, and its member at its entry. */
async function sent(kind: "structure" | "mesh", id: string, content: string, entry: string) {
  const member = joinable(content);
  return { said: { kind, id, entry, bytes: UTF8.encode(content).byteLength, sha256: await sha256(content),
                   stored: member.byteLength }, member, entry };
}

/** The runner's answer of a build that wrote `arm.xbf` as `document`, with `pieces` of it made by `structurer` and
 * `mesher`, its image serving the page of `producer`. */
async function answer(document: string, pieces: Awaited<ReturnType<typeof sent>>[], held: string[] = [],
                      structurer = STRUCTURER, mesher = MESHER, producer = PRODUCER) {
  const sha = await sha256(document);
  return {
    report: ran({
      outputs: [{ name: "arm.xbf", kind: "xbf", bytes: UTF8.encode(document).byteLength, sha256: sha }],
      pieces: { producer, mesher, structurer, documents: [{ name: "arm.xbf", sha256: sha, complete: true, pieces: [
        ...pieces.map((piece) => piece.said), ...held.map((id) => ({ kind: "mesh", id, held: true }))] }] },
    }),
    files: { "arm.xbf": document },
    pieces: Object.fromEntries(pieces.map((piece) => [piece.entry, piece.member])),
  };
}

/** A piece's own bytes, read from its packs. */
async function contentOf(owner: string, entry: ManifestFile): Promise<string> {
  const parts: Uint8Array[] = [];
  for (const [pack, offset, length] of entry.at) {
    const object = await env.FILES.get(at.pack(owner, pack), { range: { offset, length } });
    parts.push(new Uint8Array(await object!.arrayBuffer()));
  }
  const member = new Uint8Array(parts.reduce((sum, part) => sum + part.byteLength, 0));
  let offset = 0;
  for (const part of parts) {
    member.set(part, offset);
    offset += part.byteLength;
  }
  return inflated(member);
}

/** The build of `job` on its account's stub machine, with `bindings`; the committed document's id. */
async function built(job: BuildJob, bindings: typeof env) {
  const result = await runBuild(bindings, machine(job.account) as never, { ...job, id: newId() }, () => {});
  expect(result, JSON.stringify(result.error)).toMatchObject({ state: "done" });
  const storage = new HostedStorage(env, ORIGIN);
  const row = await storage.file(job.account, "arm.xbf");
  return { result, file: row!.id, revision: row!.revision, storage };
}

describe("a build's pieces", () => {
  it("are asked for where the Worker serves a page, packed as sent, and kept beside the document's revision", async () => {
    const owner = await fresh();
    const job = await moduleOf(owner);
    const pieces = [await sent("structure", "xbf:1:arm", "the arm's structure", "pieces/0"),
                    await sent("mesh", "k1@T", "mesh of one", "pieces/1"),
                    await sent("mesh", "k2@T", "the mesh of two", "pieces/2")];
    await machine(owner).plan(await answer("the arm, built", pieces));
    const first = await built(job, served(PRODUCER));

    const [request] = await machine(owner).requests();
    expect(request.request).toMatchObject({ pieces: { held: [], max_bytes: 256 * 1024 * 1024 } });
    const index = await first.storage.readPieces(owner, first.file, first.revision);
    expect(index).toMatchObject({ format: "cad-pieces/1", structurer: STRUCTURER, mesher: MESHER,
                                  document: await sha256("the arm, built") });
    expect(Object.keys(index!.pieces.structure!)).toEqual(["xbf:1:arm"]);
    expect(Object.keys(index!.pieces.mesh!).sort()).toEqual(["k1@T", "k2@T"]);
    // The members back to back in one pack, as sent.
    expect(new Set(Object.values(index!.pieces.mesh!).flatMap((entry) => entry.at.map(([pack]) => pack))).size).toBe(1);
    expect(await contentOf(owner, index!.pieces.mesh!["k2@T"])).toBe("the mesh of two");
    expect(await contentOf(owner, index!.pieces.structure!["xbf:1:arm"])).toBe("the arm's structure");
    expect(index!.pieces.mesh!["k1@T"]).toMatchObject({ bytes: 11, sha256: await sha256("mesh of one") });

    // Built again: the meshes its document holds are named, not made; the one the machine held is the last
    // revision's, its pack named by the new revision too.
    await machine(owner).plan(await answer("the arm, built again",
      [await sent("structure", "xbf:2:arm", "the arm's next structure", "pieces/0")], ["k1@T", "k9@T"]));
    const second = await built(job, served(PRODUCER));
    expect((await machine(owner).requests())[1].request).toMatchObject({ pieces: { held: ["k1@T", "k2@T"] } });
    const next = await second.storage.readPieces(owner, second.file, second.revision);
    expect(Object.keys(next!.pieces.mesh!)).toEqual(["k1@T"]);
    expect(next!.pieces.mesh!["k1@T"]).toEqual(index!.pieces.mesh!["k1@T"]);
    const pack = index!.pieces.mesh!["k1@T"].at[0][0];
    const named = await env.DB.prepare("SELECT revision FROM revision_packs WHERE file = ?1 AND pack = ?2 ORDER BY revision")
      .bind(second.file, pack).all<{ revision: number }>();
    expect(named.results.map((row) => row.revision)).toEqual([1, 2]);

    // Built by an image whose library makes other structures: its meshes are kept, made as this machine makes them,
    // and the meshes held follow them; its structure is none of this page's.
    await machine(owner).plan(await answer("the arm, built by another image",
      [await sent("structure", "xbf:3:arm", "another library's structure", "pieces/0"),
       await sent("mesh", "k3@T", "mesh of three", "pieces/1")], ["k1@T"], OTHER_STRUCTURER));
    const third = await built(job, served(PRODUCER));
    const beside = await third.storage.readPieces(owner, third.file, third.revision);
    expect(beside).toMatchObject({ structurer: STRUCTURER, mesher: MESHER });
    expect(beside!.pieces.structure).toBeUndefined();
    expect(Object.keys(beside!.pieces.mesh!).sort()).toEqual(["k1@T", "k3@T"]);
    // A revision whose meshes another mesher made holds none the machine may name.
    await env.FILES.put(at.pieces(owner, third.file, third.revision), JSON.stringify({ ...beside, mesher: OTHER_MESHER }));
    await machine(owner).plan(await answer("the arm, built once more", []));
    await built(job, served(PRODUCER));
    expect((await machine(owner).requests())[3].request).toMatchObject({ pieces: { held: [] } });
  });

  it("name held no mesh an earlier index kept past today's bounds, so the new index is kept with the rest", async () => {
    const owner = await fresh();
    const job = await moduleOf(owner);
    await machine(owner).plan(await answer("the arm", [await sent("mesh", "k1@T", "mesh of one", "pieces/0"),
                                                       await sent("mesh", "k2@T", "the mesh of two", "pieces/1")]));
    const first = await built(job, served(PRODUCER));
    const index = (await first.storage.readPieces(owner, first.file, first.revision))!;
    // As an index kept before a mesh's most here was lowered: one of its meshes longer than that.
    index.pieces.mesh!["k2@T"] = { ...index.pieces.mesh!["k2@T"], bytes: PIECE_KINDS.mesh + 1 };
    await env.FILES.put(at.pieces(owner, first.file, first.revision), JSON.stringify(index));
    // A machine that says both held, as one told of both would: the long one is none, the index kept with the other.
    await machine(owner).plan(await answer("the arm again", [], ["k1@T", "k2@T"]));
    const second = await built(job, served(PRODUCER));
    expect((await machine(owner).requests())[1].request).toMatchObject({ pieces: { held: ["k1@T"] } });
    const next = await second.storage.readPieces(owner, second.file, second.revision);
    expect(Object.keys(next!.pieces.mesh!)).toEqual(["k1@T"]);
  });

  it("are neither asked for nor kept where the Worker serves no page, and a build that sends none is kept as ever", async () => {
    const owner = await fresh();
    const job = await moduleOf(owner);
    await machine(owner).plan(await answer("the arm", [await sent("mesh", "k1@T", "mesh of one", "pieces/0")]));
    const none = await built(job, served(null));
    expect((await machine(owner).requests())[0].request).not.toHaveProperty("pieces");
    expect(await none.storage.readPieces(owner, none.file, none.revision)).toBeNull();

    // An answer of a machine before pieces: its report says none.
    const old = await answer("the arm, again", []);
    delete (old.report as Record<string, unknown>).pieces;
    await machine(owner).plan(old);
    const kept = await built(job, served(PRODUCER));
    expect(kept.revision).toBe(2);
    expect(await kept.storage.readPieces(owner, kept.file, kept.revision)).toBeNull();
  });

  it("are left out, the document kept, where meshed otherwise, made for another module, not as said, or past the build's most", async () => {
    const owner = await fresh();
    const job = await moduleOf(owner);
    const good = () => sent("mesh", "k1@T", "mesh of one", "pieces/0");
    const cases: [string, Awaited<ReturnType<typeof answer>>, Partial<typeof env>?][] = [
      ["another mesher's", await answer("one", [await good()], [], PRODUCER, OTHER_MESHER)],
      ["another module's structure alone", await answer("one'", [await sent("structure", "xbf:1:arm", "s", "pieces/0")],
                                                        [], "cd".repeat(32))],
      ["a member longer than said", await (async () => {
        const made = await answer("two", [await good()]);
        made.pieces["pieces/0"] = new Uint8Array([...made.pieces["pieces/0"], 0]);
        return made;
      })()],
      ["a member of another form", await (async () => {
        const piece = await good();
        const member = new Uint8Array(piece.member);
        member[member.byteLength - 10] = 1;
        return answer("three", [{ ...piece, member }]);
      })()],
      ["a member whose length is not its piece's", await (async () => {
        const piece = await good();
        return answer("four", [{ ...piece, said: { ...piece.said, bytes: 12 } }]);
      })()],
      ["an id too long", await answer("five", [await sent("mesh", "k".repeat(513), "mesh", "pieces/0")])],
      ["a kind no page reads", await (async () => {
        const piece = await good();
        return answer("six", [{ ...piece, said: { ...piece.said, kind: "picture" as never } }]);
      })()],
      ["past the build's most", await answer("seven", [await good()]), { MAX_PIECES_BYTES: "20" }],
    ];
    for (const [why, planned, more] of cases) {
      await machine(owner).plan(planned);
      const made = await built(job, served(PRODUCER, more));
      expect(made.result.files.map((file) => file.name), why).toEqual(["arm.xbf"]);
      expect(await made.storage.readPieces(owner, made.file, made.revision), why).toBeNull();
    }
  });

  it("are read from a report whose every piece is held, each member packed once, one past its kind's most left out alone", async () => {
    const owner = await fresh();
    const job = await moduleOf(owner);
    await machine(owner).plan(await answer("the arm", [await sent("mesh", "k1@T", "mesh of one", "pieces/0")]));
    const first = await built(job, served(PRODUCER));
    const one = (await first.storage.readPieces(owner, first.file, first.revision))!.pieces.mesh!["k1@T"];
    // Built again, every mesh held: no member comes, and its index is the report's all the same.
    await machine(owner).plan(await answer("the arm again", [], ["k1@T"]));
    const held = await built(job, served(PRODUCER));
    expect((await held.storage.readPieces(owner, held.file, held.revision))!.pieces.mesh).toEqual({ "k1@T": one });
    // A member sent twice is packed once; a piece longer than its kind's most here is none, the rest kept.
    const twice = await sent("mesh", "k2@T", "the mesh of two", "pieces/0");
    const long = await sent("mesh", "k3@T", "a mesh that says it is long", "pieces/1");
    long.said.bytes = PIECE_KINDS.mesh + 1;
    const planned: Planned = { ...await answer("the arm, a third time", [twice, long]),
                               pieces: [["pieces/0", twice.member], ["pieces/0", twice.member], ["pieces/1", long.member]] };
    await machine(owner).plan(planned);
    const third = await built(job, served(PRODUCER));
    const index = (await third.storage.readPieces(owner, third.file, third.revision))!;
    expect(Object.keys(index.pieces.mesh!)).toEqual(["k2@T"]);
    const [[pack]] = index.pieces.mesh!["k2@T"].at;
    const row = await env.DB.prepare("SELECT bytes FROM packs WHERE account = ?1 AND id = ?2").bind(owner, pack).first<number>("bytes");
    expect(row).toBe(twice.member.byteLength);
  });

  it("are asked for within the account's room for them, and not at all where it has none", async () => {
    const owner = await fresh();
    const job = await moduleOf(owner);
    const used = await new HostedStorage(env, ORIGIN).storedBytes(owner);
    await machine(owner).plan(await answer("the arm", []), await answer("the arm again", []));
    await built(job, served(PRODUCER, { FREE_STORED_BYTES: String(used + 4096) }));
    // At its stored bytes' most: none asked for (and the build's document, past it, kept as ever: not at all).
    const full = await new HostedStorage(env, ORIGIN).storedBytes(owner);
    await runBuild(served(PRODUCER, { FREE_STORED_BYTES: String(full) }), machine(owner) as never, { ...job, id: newId() },
                   () => {});
    const [roomy, none] = await machine(owner).requests();
    expect(roomy.request).toMatchObject({ pieces: { held: [], max_bytes: 4096 } });
    expect(none.request).not.toHaveProperty("pieces");
  });

  it("names the page's module by its view core's manifest", async () => {
    expect(await pageModule(served(PRODUCER))).toBe(PRODUCER);
    expect(await pageModule(served(null))).toBeNull();
  });
});

// ---- the read routes ---------------------------------------------------------------------------------------------

const ANSWER_BYTES = answering.answerBytes;
afterEach(() => {
  answering.answerBytes = ANSWER_BYTES;
});

const fromHex = (text: string) => Uint8Array.from(text.match(/../g) ?? [], (byte) => parseInt(byte, 16));
const toHex = (bytes: Uint8Array) => [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("");
// Members as the machine makes them (`cad._internal.pieces.joinable`, zlib at level 6) of "mesh of one" and "the
// mesh of two": deflate's own blocks, not stored ones.
const MADE: Record<string, string> = {
  "6d657368206f66206f6e65": "1f8b08000000000000ffca4d2dce50c84f53c8cf4b05000000ffff0300da175b080b000000",
  "746865206d657368206f662074776f": "1f8b08000000000000ff2ac94855c84d2dce50c84f532829cf07000000ffff03002335e0e70f000000",
};

/** A document of the account's own, committed with the pieces `held` (by kind, each id's bytes in hex) made by
 * `structurer` and `mesher`, each its member as the machine makes it, all in one pack: its id. */
async function withPieces(owner: string, held: Record<string, Record<string, string>> = WIRE.held,
                          structurer = STRUCTURER, name = "arm.xbf", mesher = MESHER) {
  const { packs, files } = await packed([[name, `the document ${name}`]]);
  const named = Object.entries(held).flatMap(([kind, ids]) => Object.entries(ids).map(([id, hex]) => ({ kind, id, hex })));
  const made = await packed(await Promise.all(named.map(async ({ hex }) => [hex, {
    member: MADE[hex] ? fromHex(MADE[hex]) : joinable(fromHex(hex)), content: "",
  }] as [string, { member: Uint8Array; content: string }])));
  await upload(owner, [...packs, ...made.packs]);
  const pieces: Record<string, Record<string, ManifestFile>> = {};
  for (const { kind, id, hex } of named) {
    const bytes = fromHex(hex);
    (pieces[kind] ??= {})[id] = { sha256: await sha256(bytes), bytes: bytes.byteLength, at: made.files[hex].at };
  }
  const index: PiecesIndex = { format: "cad-pieces/1", structurer, mesher, document: files[name].sha256, pieces };
  const committed = await new HostedStorage(env, ORIGIN).commit(owner, name, manifestOf(files) as never, null, undefined, index);
  expect(committed).toMatchObject({ ok: true, pieces: true });
  return (committed as { entry: { id: string; revision: number } }).entry;
}

/** A read of pieces at `path`, of a Worker whose page's module is `module`. */
function piecesAt(path: string, init: Parameters<typeof call>[1] = {}, module: string | null = WIRE.producer) {
  return readOf(path, { ...init, bindings: init.bindings ?? served(module) });
}

/** A read of pieces as a browser reads it: asked with gzip, the answer inflated where it says it is gzip. Where `init`
 * names its own `Accept-Encoding`, the answer as it came. */
async function readOf(path: string, init: Parameters<typeof call>[1] = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (headers.has("Accept-Encoding")) return call(path, init);
  headers.set("Accept-Encoding", "gzip");
  const answer = await call(path, { ...init, headers });
  if (answer.headers.get("Content-Encoding") !== "gzip" || !answer.body) return answer;
  const plain = new Headers(answer.headers);
  plain.delete("Content-Encoding");
  return new Response(answer.body.pipeThrough(new DecompressionStream("gzip")), { status: answer.status, headers: plain });
}

/** A read's query: `producer`, `kind` and each name. */
function query(kind: string, ids: string[], producer = WIRE.producer, more = ""): string {
  return `?producer=${producer}&kind=${encodeURIComponent(kind)}${ids.map((id) => `&id=${encodeURIComponent(id)}`).join("")}${more}`;
}

describe("a revision's pieces, read", () => {
  it("answer each read derived-wire.json holds a server to, the owner's and a share's alike", async () => {
    const owner = await fresh();
    const entry = await withPieces(owner);
    const share = await (await call("/v1/shares", { method: "POST", as: owner, body: { source: entry.id } })).json<{ id: string }>();
    // A read that says what made its pieces (`kept_by`: a structurer and a mesher, each the same or another) reads a
    // document committed so.
    const keptBy = new Map<string, { id: string; share: string }>([["", { id: entry.id, share: share.id }]]);
    for (const read of WIRE.reads as { about: string; kind: string; ids?: string[]; many?: number; producer?: string;
                                       answer_bytes?: number; status: number; answer?: string;
                                       kept_by?: { structurer: "same" | "other"; mesher: "same" | "other" } }[]) {
      const ids = read.ids ?? Array.from({ length: read.many! }, (_, at) => `n${at}`);
      answering.answerBytes = read.answer_bytes ?? ANSWER_BYTES;
      const key = read.kept_by ? `${read.kept_by.structurer} ${read.kept_by.mesher}` : "";
      if (!keptBy.has(key)) {
        const kept = await withPieces(owner, WIRE.held, read.kept_by!.structurer === "same" ? STRUCTURER : OTHER_STRUCTURER,
                                      `${keptBy.size}.xbf`, read.kept_by!.mesher === "same" ? MESHER : OTHER_MESHER);
        const shared = await (await call("/v1/shares", { method: "POST", as: owner, body: { source: kept.id } })).json<{ id: string }>();
        keptBy.set(key, { id: kept.id, share: shared.id });
      }
      const document = keptBy.get(key)!;
      for (const answer of [await piecesAt(`/v1/documents/${document.id}/pieces${query(read.kind, ids, read.producer)}`, { as: `${owner} cad:read` }),
                            await piecesAt(`/v1/shares/${document.share}/pieces${query(read.kind, ids, read.producer)}`)]) {
        expect(answer.status, read.about).toBe(read.status);
        if (read.status === 200) {
          expect(toHex(new Uint8Array(await answer.arrayBuffer())), read.about).toBe(read.answer);
          expect(answer.headers.get("cache-control")).toBe("no-store");
        } else {
          await answer.body?.cancel();
        }
      }
    }
  });

  it("go as one gzip stream of the members as kept, which inflates to the answer, its CRC-32 the members' combined", async () => {
    const owner = await fresh();
    const entry = await withPieces(owner);
    const ids = ["fedcba9876543210fedcba9876543210@0.25-28.5", "none@0.25-28.5", "0123456789abcdef0123456789abcdef@0.25-28.5"];
    const answer = await piecesAt(`/v1/documents/${entry.id}/pieces${query("mesh", ids)}`,
                              { as: owner, headers: { "Accept-Encoding": "gzip, deflate, br" } });
    expect(answer.headers.get("content-encoding")).toBe("gzip");
    const gzip = new Uint8Array(await answer.arrayBuffer());
    // One member: its header, deflate blocks with each piece's member's own between them, its trailer.
    expect(toHex(gzip.subarray(0, 10))).toBe("1f8b08000000000000ff");
    for (const hex of Object.values(MADE)) expect(toHex(gzip)).toContain(hex.slice(20, -20));
    const read = new Uint8Array(await new Response(new Blob([gzip]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer());
    expect(toHex(read)).toBe(WIRE.reads[0].answer);
    const trailer = new DataView(gzip.buffer, gzip.byteOffset + gzip.byteLength - 8);
    expect(trailer.getUint32(0, true)).toBe(crc32(read));
    expect(trailer.getUint32(4, true)).toBe(read.byteLength);
    // A client that takes no gzip is refused: the Worker never inflates a member, whose bytes are the account's claim.
    for (const coding of ["identity", "gzip;q=0, identity", ""]) {
      const plain = await piecesAt(`/v1/documents/${entry.id}/pieces${query("mesh", ids)}`, { as: owner, headers: { "Accept-Encoding": coding } });
      expect(plain.status).toBe(406);
      expect(await plain.json()).toMatchObject({ error: "not_acceptable" });
    }
  });

  it("go through the Worker as the route made them, gzip once, which a client inflates", async () => {
    const owner = await fresh();
    const entry = await withPieces(owner);
    const share = await (await call("/v1/shares", { method: "POST", as: owner, body: { source: entry.id } })).json<{ id: string }>();
    const ids = WIRE.reads[0].ids!;
    // The runtime's own client asks gzip and inflates what says it is: the answer, once.
    const answer = await SELF.fetch(`${ORIGIN}/v1/shares/${share.id}/pieces${query("mesh", ids)}`,
                                    { headers: { "Accept-Encoding": "gzip", "Cad-Test-Page-Module": WIRE.producer } });
    expect(answer.status).toBe(200);
    expect(answer.headers.get("content-encoding")).toBe("gzip");
    expect(toHex(new Uint8Array(await answer.arrayBuffer()))).toBe(WIRE.reads[0].answer);
  });

  it("combine CRC-32s as zlib does", () => {
    const whole = new TextEncoder().encode("the first part, then the second, which is longer than the first");
    for (const cut of [0, 1, 15, 40, whole.byteLength]) {
      expect(crc32Combine(crc32(whole.subarray(0, cut)), crc32(whole.subarray(cut)), whole.byteLength - cut)).toBe(crc32(whole));
    }
  });

  it("leave the rest of a long read for the next, the first piece whatever its length", async () => {
    const owner = await fresh();
    const big = "ab".repeat(3000);
    const entry = await withPieces(owner, { mesh: { "k1@T": big, "k2@T": "cd".repeat(10), "k3@T": "ef" } });
    answering.answerBytes = 1000;
    const answer = await piecesAt(`/v1/documents/${entry.id}/pieces${query("mesh", ["k1@T", "k2@T", "none@T"])}`, { as: owner });
    expect(toHex(new Uint8Array(await answer.arrayBuffer()))).toBe(`b80b0000${big}feffffff${"feffffff"}`);
    const next = await piecesAt(`/v1/documents/${entry.id}/pieces${query("mesh", ["k2@T", "none@T", "k3@T"])}`, { as: owner });
    expect(toHex(new Uint8Array(await next.arrayBuffer()))).toBe(`0a000000${"cd".repeat(10)}ffffffff01000000ef`);
  });

  it("are the owner's revision's, or a share's pinned one, and none of another's or another release's", async () => {
    const owner = await fresh();
    const entry = await withPieces(owner);
    const mesh = query("mesh", ["0123456789abcdef0123456789abcdef@0.25-28.5"]);
    const share = await (await call("/v1/shares", { method: "POST", as: owner, body: { source: entry.id } })).json<{ id: string }>();
    // Another account reads no document of this one's; a session of the owner's own does (the route takes a cookie).
    expect((await piecesAt(`/v1/documents/${entry.id}/pieces${mesh}`, { as: await fresh() })).status).toBe(404);
    expect((await piecesAt(`/v1/documents/${entry.id}/pieces${mesh}&revision=1`, { as: owner })).status).toBe(200);
    expect((await piecesAt(`/v1/documents/${entry.id}/pieces${mesh}&revision=2`, { as: owner })).status).toBe(400);
    expect((await piecesAt(`/v1/documents/${entry.id}/pieces${mesh}&revision=x`, { as: owner })).status).toBe(400);
    expect((await piecesAt(`/v1/shares/${share.id}/pieces${mesh}&revision=1`)).status).toBe(200);

    // A next revision with none: 404, the first's still read; the share is of the first until shared again.
    const { packs, files } = await packed([["arm.xbf", "the next arm"]]);
    await upload(owner, packs);
    expect((await call("/v1/files/arm.xbf", { method: "PUT", as: owner, body: manifestOf(files) })).status).toBe(200);
    expect((await piecesAt(`/v1/documents/${entry.id}/pieces${mesh}`, { as: owner })).status).toBe(404);
    expect((await piecesAt(`/v1/documents/${entry.id}/pieces${mesh}&revision=1`, { as: owner })).status).toBe(200);
    expect((await piecesAt(`/v1/shares/${share.id}/pieces${mesh}`)).status).toBe(200);
    expect((await piecesAt(`/v1/shares/${share.id}/pieces${mesh}&revision=2`)).status).toBe(404);
    expect((await call("/v1/shares", { method: "POST", as: owner, body: { source: entry.id } })).status).toBe(200);
    expect((await piecesAt(`/v1/shares/${share.id}/pieces${mesh}`)).status).toBe(404);

    // A page of another module than this release's, or of a release that serves none, is refused.
    expect((await piecesAt(`/v1/documents/${entry.id}/pieces${mesh}`, { as: owner }, "cd".repeat(32))).status).toBe(409);
    expect((await piecesAt(`/v1/documents/${entry.id}/pieces${mesh}`, { as: owner }, null)).status).toBe(409);

    // Facts and element tables are none of the service's.
    const other = await withPieces(owner, WIRE.held, STRUCTURER, "other.xbf");
    const facts = await piecesAt(`/v1/documents/${other.id}/pieces${query("fact", ["k/face/3"])}`, { as: owner });
    expect(toHex(new Uint8Array(await facts.arrayBuffer()))).toBe("ffffffff");
    const tables = await piecesAt(`/v1/documents/${other.id}/pieces${query("elements", ["k@0.25-28.5"])}`, { as: owner });
    expect(toHex(new Uint8Array(await tables.arrayBuffer()))).toBe("ffffffff");
    expect((await piecesAt(`/v1/shares/${"A".repeat(22)}/pieces${mesh}`)).status).toBe(404);
  });

  it("of a share taken down, or of a suspended account's, are gone", async () => {
    const owner = await fresh();
    const entry = await withPieces(owner);
    const mesh = query("mesh", ["0123456789abcdef0123456789abcdef@0.25-28.5"]);
    const share = await (await call("/v1/shares", { method: "POST", as: owner, body: { source: entry.id } })).json<{ id: string }>();
    await env.DB.prepare("UPDATE accounts SET suspended = ?2 WHERE id = ?1").bind(owner, new Date().toISOString()).run();
    expect((await piecesAt(`/v1/shares/${share.id}/pieces${mesh}`)).status).toBe(410);
    await env.DB.prepare("UPDATE accounts SET suspended = NULL WHERE id = ?1").bind(owner).run();
    expect((await piecesAt(`/v1/shares/${share.id}/pieces${mesh}`)).status).toBe(200);
    await env.DB.prepare("INSERT INTO takedowns (share, created) VALUES (?1, ?2)").bind(share.id, new Date().toISOString()).run();
    expect((await piecesAt(`/v1/shares/${share.id}/pieces${mesh}`)).status).toBe(410);
  });

  it("answer NONE for a member that would inflate past what it says, or longer than a piece's most, reading no member whole", async () => {
    const owner = await fresh();
    // A member of a mebibyte of zeros, 1,057 bytes long, which says it holds 10: its header, end and size as a
    // member's. Answered, a page would inflate a mebibyte for its ten bytes; a member of 10 bytes is 52 at most.
    const bomb = fromHex(`1f8b08000000000000ffecc13101000000c2a0f54f6d085fa0${"00".repeat(1016)}3e030000ffff03001cea38a70a000000`);
    expect(bomb.byteLength).toBe(1057);
    const entry = await withPieces(owner, { mesh: { "k1@T": "6d657368206f66206f6e65" } });
    const index = (await new HostedStorage(env, ORIGIN).readPieces(owner, entry.id, entry.revision))!;
    const { packs, files } = await packed([["bomb", { member: bomb, content: "" }], ["long", { member: joinable("long"), content: "" }]]);
    await upload(owner, packs);
    index.pieces.mesh!["bomb@T"] = { sha256: "0".repeat(64), bytes: 10, at: files.bomb.at };
    // One that says it is longer than a piece is here, its member as one of that length would be.
    index.pieces.mesh!["long@T"] = { ...files.long, bytes: PIECE_KINDS.mesh + 4 };
    await env.FILES.put(at.pieces(owner, entry.id, entry.revision), JSON.stringify(index));
    const gets: { key: string; range?: R2Range }[] = [];
    const counted = { ...env.FILES, get: (key: string, options?: R2GetOptions) => {
      gets.push({ key, range: options?.range as R2Range | undefined });
      return env.FILES.get(key, options);
    } } as unknown as R2Bucket;
    const answer = await readOf(`/v1/documents/${entry.id}/pieces${query("mesh", ["bomb@T", "k1@T", "long@T"])}`,
                              { as: owner, bindings: { ...served(WIRE.producer), FILES: counted } });
    expect(toHex(new Uint8Array(await answer.arrayBuffer()))).toBe(`ffffffff0b0000006d657368206f66206f6e65ffffffff`);
    // The members' packs are read a range at a time, never whole.
    const packReads = gets.filter((get) => get.key.includes("/p/"));
    expect(packReads.length).toBeGreaterThan(0);
    expect(packReads.every((get) => get.range && "length" in get.range && get.range.length! <= 256 * 1024)).toBe(true);
  });

  it("answer a name asked twice once, from as few ranges as the members lie in", async () => {
    const owner = await fresh();
    const entry = await withPieces(owner, { mesh: { "k1@T": "6d657368206f66206f6e65", "k2@T": "746865206d657368206f662074776f", "k3@T": "ef" } });
    let gets = 0;
    const counted = { ...env.FILES, get: (key: string, options?: R2GetOptions) => {
      if (key.includes("/p/")) gets += 1;
      return env.FILES.get(key, options);
    } } as unknown as R2Bucket;
    const ids = Array.from({ length: 85 }, () => ["k1@T", "k2@T", "k3@T"]).flat();
    const answer = await readOf(`/v1/documents/${entry.id}/pieces${query("mesh", ids)}`,
                                { as: owner, bindings: { ...served(WIRE.producer), FILES: counted } });
    const read = toHex(new Uint8Array(await answer.arrayBuffer()));
    expect(read).toBe(`0b0000006d657368206f66206f6e650f000000746865206d657368206f662074776f01000000ef${"ffffffff".repeat(252)}`);
    expect(gets).toBe(1);
  });

  it("go through cad_http one reply long at most: a piece longer alone is none, one past the rest left for the next read", async () => {
    const owner = await fresh();
    const long = "ab".repeat(4 * 1024 * 1024 + 1);
    const half = 2200 * 1024;
    const alone = await withPieces(owner, { mesh: { "long@T": long, "k1@T": "6d657368206f66206f6e65" } });
    const entry = await withPieces(owner, { mesh: { "half@T": "cd".repeat(half), "other@T": "ce".repeat(2 * 1024 * 1024),
                                                    "k1@T": "6d657368206f66206f6e65" } }, STRUCTURER, "two.xbf");
    const token = await tokenOf(owner, ["cad:read"]);
    const reply = async (id: string, ids: string[]) => {
      const result = await tool(token, "cad_http", { method: "GET", url: `http://cad.invalid/v1/documents/${id}/pieces${query("mesh", ids)}`,
                                                     headers: {}, body: "" }, served(WIRE.producer));
      const answered = result.structuredContent as Record<string, any>;
      expect(answered).toMatchObject({ status: 200, encoding: "gzip" });
      const bytes = Uint8Array.from(atob(answered.body), (character) => character.charCodeAt(0));
      expect(bytes.byteLength).toBeLessThanOrEqual(4 * 1024 * 1024);
      return new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer());
    };
    expect(toHex(await reply(alone.id, ["long@T", "k1@T"]))).toBe("ffffffff0b0000006d657368206f66206f6e65");
    // The second of two pieces that do not fit one reply together is left for the next read, with every name after it;
    // a name asked twice is answered once.
    const first = await reply(entry.id, ["half@T", "half@T", "other@T", "k1@T"]);
    expect(first.byteLength).toBe(4 + half + 12);
    expect(toHex(first.subarray(0, 4))).toBe("00602200");
    expect(toHex(first.subarray(-12))).toBe("fffffffffefffffffeffffff");
    // Directly, the long one is answered: it is no piece's most here.
    const direct = await piecesAt(`/v1/documents/${alone.id}/pieces${query("mesh", ["long@T"])}`, { as: owner });
    expect((await direct.arrayBuffer()).byteLength).toBe(4 + long.length / 2);
  }, 30_000);  // some 12 MiB through hex, base64 and gzip: past vitest's 5 s on a CI runner

  it("of a share count apart from its other reads, by the same reader", async () => {
    const owner = await fresh();
    const entry = await withPieces(owner);
    const share = await (await call("/v1/shares", { method: "POST", as: owner, body: { source: entry.id } })).json<{ id: string }>();
    const keys: string[] = [];
    const limiter = { limit: async ({ key }: { key: string }) => { keys.push(key); return { success: true }; } };
    const bindings = { ...served(WIRE.producer), LIMIT_PUBLIC: limiter as unknown as RateLimit };
    const headers = { "CF-Connecting-IP": "203.0.113.9" };
    expect((await call(`/v1/shares/${share.id}`, { headers, bindings })).status).toBe(200);
    expect((await readOf(`/v1/shares/${share.id}/pieces${query("mesh", ["k1@T"])}`, { headers, bindings })).status).toBe(200);
    expect(keys).toEqual(["203.0.113.9", "pieces/203.0.113.9"]);
  });

  it("go through cad_http in the gzip the route made, with their query, as the owner's and a share's", async () => {
    const owner = await fresh();
    const entry = await withPieces(owner);
    const share = await (await call("/v1/shares", { method: "POST", as: owner, body: { source: entry.id } })).json<{ id: string }>();
    const read = WIRE.reads[0];
    for (const [token, path] of [[await tokenOf(owner, ["cad:read"]), `/v1/documents/${entry.id}/pieces`],
                                 [await tokenOf(await fresh(), ["cad:read"]), `/v1/shares/${share.id}/pieces`]]) {
      const result = await tool(token, "cad_http", { method: "GET", url: `http://cad.invalid${path}${query(read.kind, read.ids!)}`,
                                                     headers: { range: "bytes=0-4194303" }, body: "" }, served(WIRE.producer));
      const reply = result.structuredContent as Record<string, any>;
      expect(reply).toMatchObject({ status: 200, encoding: "gzip" });
      const bytes = Uint8Array.from(atob(reply.body), (character) => character.charCodeAt(0));
      expect(toHex(fromHex(toHex(new Uint8Array(await new Response(new Blob([bytes]).stream()
        .pipeThrough(new DecompressionStream("gzip"))).arrayBuffer()))))).toBe(read.answer);
    }
  });
});

describe("a revision's pieces' index", () => {
  it("holds 5,000 pieces at most, so the indexes one isolate parses at once stay small", () => {
    expect(PIECES_MOST).toBe(5_000);
    const pack = "a".repeat(64);
    const indexOf = (count: number) => ({
      format: "cad-pieces/1", structurer: STRUCTURER, mesher: MESHER, document: "b".repeat(64),
      pieces: { mesh: Object.fromEntries(Array.from({ length: count }, (_, at) =>
        [`${at.toString(16).padStart(32, "0")}@0.25-28.5`, { sha256: "c".repeat(64), bytes: 100, at: [[pack, at * 40, 40]] }])) },
    });
    const most = indexOf(PIECES_MOST);
    expect(checkPieces(most)).toMatchObject({ index: most });
    // Its JSON, of the names a page gives meshes, some 1 MiB.
    expect(JSON.stringify(most).length).toBeLessThan(1.5 * 1024 * 1024);
    expect(checkPieces(indexOf(PIECES_MOST + 1))).toEqual({ problem: `A pieces' index holds at most ${PIECES_MOST} pieces.` });
  });
});
