import { env } from "cloudflare:workers";
import { describe, expect, it } from "vitest";

import { newId } from "../src/ids";
import { type BuildJob, pageModule, runBuild } from "../src/objects/runs";
import { at, HostedStorage, type ManifestFile } from "../src/storage";
import { inflated, joinable, ORIGIN, pushed, sha256 } from "./hosted";
import { fresh, machine } from "./machine";
import { ran } from "./main";

const PRODUCER = "ab".repeat(32);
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

/** The runner's answer of a build that wrote `arm.xbf` as `document`, with `pieces` of it made for `producer`. */
async function answer(document: string, pieces: Awaited<ReturnType<typeof sent>>[], held: string[] = [],
                      producer = PRODUCER) {
  const sha = await sha256(document);
  return {
    report: ran({
      outputs: [{ name: "arm.xbf", kind: "xbf", bytes: UTF8.encode(document).byteLength, sha256: sha }],
      pieces: { producer, documents: [{ name: "arm.xbf", sha256: sha, complete: true, pieces: [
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
    expect(index).toMatchObject({ format: "cad-pieces/1", producer: PRODUCER, document: await sha256("the arm, built") });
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

  it("are left out, the document kept, where made for another module, not as said, or past the build's most", async () => {
    const owner = await fresh();
    const job = await moduleOf(owner);
    const good = () => sent("mesh", "k1@T", "mesh of one", "pieces/0");
    const cases: [string, Awaited<ReturnType<typeof answer>>, Partial<typeof env>?][] = [
      ["another module's", await answer("one", [await good()], [], "cd".repeat(32))],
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

  it("names the page's module by its view core's manifest", async () => {
    expect(await pageModule(served(PRODUCER))).toBe(PRODUCER);
    expect(await pageModule(served(null))).toBeNull();
  });
});
