import { beforeAll, describe, expect, it } from "vitest";

import { zipOf as shareZipOf } from "../../share/src/worker.mjs";
import { ZIP64, zipOf } from "../src/api/zip";
import { account, bytesOf, call, commit, gzip, manifestOf, packed, pushed, refusal, sha256, upload } from "./hosted";

const ADA = "adashare00000000000000";
const BOB = "bobshare00000000000000";

beforeAll(async () => {
  await account(ADA);
  await account(BOB);
});

type Manifest = { name: string; files: Record<string, { sha256: string; at: [string, number, number][] }>; source?: object };

describe("a share", () => {
  it("pins the revision it was made at, and moves only when its owner shares again", async () => {
    const first = await pushed(ADA, "pin/bracket.xbf", [["bracket.xbf", "revision one"]]);
    const made = await call("/v1/shares", { method: "POST", as: ADA, body: { source: "pin/bracket.xbf" } });
    expect(made.status).toBe(201);
    const share = await made.json<{ id: string; link: string; zip: string; document: string; revision: number }>();
    expect(share).toEqual({ id: share.id, link: `https://cad.fun/p/${share.id}`, zip: `https://cad.fun/p/${share.id}.zip`,
                            document: first.entry.id, revision: 1 });

    // A later commit changes nothing anyone sees.
    const second = await pushed(ADA, "pin/bracket.xbf", [["bracket.xbf", "revision two"]]);
    expect(second.entry).toMatchObject({ revision: 2, share: { id: share.id, revision: 1 } });
    const read = async () => (await call(`/v1/shares/${share.id}`)).json<Manifest>();
    expect((await read()).files["bracket.xbf"].sha256).toBe(first.files["bracket.xbf"].sha256);
    // Reading never moves it.
    expect((await read()).files["bracket.xbf"].sha256).toBe(first.files["bracket.xbf"].sha256);

    const again = await call("/v1/shares", { method: "POST", as: ADA, body: { source: `https://cad.fun/p/${first.entry.id}` } });
    expect(again.status).toBe(200);
    expect(await again.json()).toMatchObject({ id: share.id, revision: 2 });
    expect((await read()).files["bracket.xbf"].sha256).toBe(second.files["bracket.xbf"].sha256);
    const listed = await (await call("/v1/shares", { as: ADA })).json<{ shares: unknown[] }>();
    expect(listed.shares).toEqual([expect.objectContaining({ id: share.id, document: first.entry.id,
                                                             name: "pin/bracket.xbf", revision: 2 })]);
  });

  it("is read by anyone: its manifest, the packs it names, its zip; never another pack of its owner's", async () => {
    const { packs: model, files } = await packed([["arm.xbf", "the arm"], ["meshes/a.stl", "a mesh"]]);
    const { packs: code, files: source } = await packed([["arm.py", "print('arm')"]]);
    await upload(ADA, [...model, ...code]);
    expect((await commit(ADA, "arm.xbf", manifestOf(files, { name: "arm", source }))).status).toBe(201);
    const { packs: other } = await pushed(ADA, "other.xbf", [["other.xbf", "not shared"]]);

    const share = await (await call("/v1/shares", { method: "POST", as: ADA, body: { source: "arm.xbf" } })).json<{ id: string }>();
    const manifest = await call(`/v1/shares/${share.id}`);
    expect(manifest.status).toBe(200);
    expect(manifest.headers.get("Cache-Control")).toBe("no-store");
    expect(await manifest.json()).toMatchObject({ format: "cad-file/1", name: "arm", files, source });
    const pack = await call(`/v1/shares/${share.id}/packs/${code[0].id}`);
    expect(pack.status).toBe(200);
    expect(pack.headers.get("Cache-Control")).toBe("private, max-age=31536000, immutable");
    expect(new Uint8Array(await pack.arrayBuffer())).toEqual(code[0].bytes);
    await refusal(await call(`/v1/shares/${share.id}/packs/${other[0].id}`), 404, "not_found");
    for (const path of [`/p/${share.id}.zip`, `/v1/shares/${share.id}/zip`]) {
      const zip = await call(path);
      expect(zip.status, path).toBe(200);
      expect(zip.headers.get("Content-Disposition")).toBe('attachment; filename="arm.zip"');
      expect(zip.headers.get("Cad-Share-Document")).toBe("arm.xbf");
      expect(new DataView(await zip.arrayBuffer()).getUint32(0, true)).toBe(0x04034b50);
    }

    // Shared without its source: none of it is read.
    const bare = await call("/v1/shares", { method: "POST", as: ADA, body: { source: "arm.xbf", with_source: false } });
    expect(bare.status).toBe(200);
    expect(await (await call(`/v1/shares/${share.id}`)).json()).not.toHaveProperty("source");
    await refusal(await call(`/v1/shares/${share.id}/packs/${code[0].id}`), 404, "not_found");
    expect((await call(`/v1/shares/${share.id}/packs/${model[0].id}`)).status).toBe(200);
  });

  it("is made and deleted by its owner alone, and a deleted one is read by no one", async () => {
    const { entry } = await pushed(ADA, "mine.step", [["mine.step", "ISO-10303-21;"]]);
    await refusal(await call("/v1/shares", { method: "POST", body: { source: "mine.step" } }), 401, "unauthorized");
    await refusal(await call("/v1/shares", { method: "POST", as: `${ADA} cad:read`, body: { source: "mine.step" } }),
                  403, "forbidden");
    await refusal(await call("/v1/shares", { method: "POST", as: BOB, body: { source: entry.id } }), 404, "not_found");
    await refusal(await call("/v1/shares", { method: "POST", as: ADA, body: { source: "absent.step" } }), 404, "not_found");
    await refusal(await call("/v1/shares", { method: "POST", as: ADA, body: { source: 3 } }), 400, "bad_request");
    const { packs, files } = await packed([["run.py", "print(1)"]]);
    await upload(ADA, packs);
    expect((await commit(ADA, "run.py", manifestOf(files, { kind: "py" }))).status).toBe(201);
    await refusal(await call("/v1/shares", { method: "POST", as: ADA, body: { source: "run.py" } }), 400, "bad_request");

    const share = await (await call("/v1/shares", { method: "POST", as: ADA, body: { source: "mine.step" } })).json<{ id: string }>();
    await refusal(await call(`/v1/shares/${share.id}`, { method: "DELETE" }), 401, "unauthorized");
    await refusal(await call(`/v1/shares/${share.id}`, { method: "DELETE", as: `${ADA} cad:read` }), 403, "forbidden");
    await refusal(await call(`/v1/shares/${share.id}`, { method: "DELETE", as: BOB }), 404, "not_found");
    expect((await call(`/v1/shares/${share.id}`)).status).toBe(200);
    expect((await call(`/v1/shares/${share.id}`, { method: "DELETE", as: ADA })).status).toBe(204);
    for (const path of [`/v1/shares/${share.id}`, `/p/${share.id}.zip`, `/v1/shares/${share.id}/zip`]) {
      await refusal(await call(path), 404, "not_found");
    }
    expect((await call("/v1/files/mine.step", { as: ADA })).status).toBe(200);
  });
});

describe("a document", () => {
  it("is read by its owner alone, and refused to anyone not signed in", async () => {
    const { entry, packs } = await pushed(ADA, "private.xbf", [["private.xbf", "only mine"]]);
    const paths = [`/v1/documents/${entry.id}/manifest`, `/v1/documents/${entry.id}/packs/${packs[0].id}`,
                   `/v1/documents/${entry.id}/zip`];
    for (const path of paths) {
      await refusal(await call(path), 401, "unauthorized");
      await refusal(await call(path, { as: BOB }), 404, "not_found");
      expect((await call(path, { as: `${ADA} cad:read` })).status, path).toBe(200);
    }
    for (const path of ["/v1/files", "/v1/files/private.xbf", "/v1/files/private.xbf/content", "/v1/shares"]) {
      await refusal(await call(path), 401, "unauthorized");
    }
    await refusal(await call("/v1/files/private.xbf", { as: BOB }), 404, "not_found");
  });

  it("answers its current revision's manifest with its ETag, and 304 while that revision is current", async () => {
    const { entry } = await pushed(ADA, "poll.xbf", [["poll.xbf", "one"]]);
    const path = `/v1/documents/${entry.id}/manifest`;
    const first = await call(path, { as: ADA });
    expect(first.headers.get("ETag")).toBe('"1"');
    expect(first.headers.get("Cad-Revision")).toBe("1");
    expect(await first.json()).toMatchObject({ format: "cad-file/1", document: { file: "poll.xbf" } });
    const same = await call(path, { as: ADA, headers: { "If-None-Match": '"1"' } });
    expect(same.status).toBe(304);
    await pushed(ADA, "poll.xbf", [["poll.xbf", "two"]]);
    const moved = await call(path, { as: ADA, headers: { "If-None-Match": '"1"' } });
    expect(moved.status).toBe(200);
    expect(moved.headers.get("ETag")).toBe('"2"');
  });
});

/** A gzip member of `content` not of the plain form the command writes: its header names a file (FNAME), as other
 * gzip writers make one. */
async function namedMember(content: string): Promise<Uint8Array> {
  const plain = await gzip(content);
  const name = new TextEncoder().encode("named.txt\0");
  const member = new Uint8Array(plain.byteLength + name.byteLength);
  member.set(plain.subarray(0, 10));
  member[3] = 0x08;
  member.set(name, 10);
  member.set(plain.subarray(10), 10 + name.byteLength);
  return member;
}

/** One document of every way a member lies: in one pack and alone, beside others, split over two packs, and of
 * another gzip form; its source beside its files, a path of more than ASCII among them. */
async function document() {
  const { packs, files } = await packed(
    [["XBF/juno.xbf", "a model's document"], ["meshes/base.stl", "solid base".repeat(300)]],
    [["juno.py", "from cad import model\n"], ["parts/Gehäuse.py", "# housing\n"]],
    [["notes/odd.stl", { member: await namedMember("stored, not deflated"), content: "stored, not deflated" }]],
  );
  // One member split over two packs of its own.
  const long = "split over two packs ".repeat(2000);
  const member = await gzip(long);
  const cut = 100;
  const halves = [member.slice(0, cut), member.slice(cut)];
  const ids = await Promise.all(halves.map((half) => sha256(half)));
  packs.push(...halves.map((bytes, index) => ({ id: ids[index], bytes })));
  files["meshes/long.stl"] = { sha256: await sha256(long), bytes: long.length, at: [[ids[0], 0, cut], [ids[1], 0, halves[1].byteLength]] };
  const source = { "juno.py": files["juno.py"], "parts/Gehäuse.py": files["parts/Gehäuse.py"] };
  delete files["juno.py"];
  delete files["parts/Gehäuse.py"];
  return { packs, manifest: manifestOf(files, { name: "Juno arm", source, document: "XBF/juno.xbf" }) };
}

describe("the zip", () => {
  it("is the share service's, byte for byte, for one manifest: a document's and a share's", async () => {
    const { packs, manifest } = await document();
    const bytes = new Map(packs.map((pack) => [pack.id, pack.bytes]));
    const files = [...Object.entries(manifest.files), ...Object.entries(manifest.source!)];
    const expected = await bytesOf(new Response(shareZipOf("Juno_arm", files, async (pack: string) => bytes.get(pack)!)));
    const theirs = new Headers({ "Content-Type": "application/zip", "Content-Disposition": 'attachment; filename="Juno_arm.zip"',
                                 "Cad-Share-Document": "XBF/juno.xbf" });

    await upload(ADA, packs);
    const made = await commit(ADA, "arm/juno.xbf", manifest);
    expect(made.status, await made.clone().text()).toBe(201);
    const { id } = await made.json<{ id: string }>();
    const share = await (await call("/v1/shares", { method: "POST", as: ADA, body: { source: id } })).json<{ id: string }>();

    for (const [path, as] of [[`/v1/documents/${id}/zip`, ADA], [`/p/${share.id}.zip`, undefined],
                              [`/v1/shares/${share.id}/zip`, undefined]] as const) {
      const ours = await call(path, { as });
      expect(ours.status, path).toBe(200);
      for (const header of ["Content-Type", "Content-Disposition", "Cad-Share-Document"]) {
        expect(ours.headers.get(header), `${path} ${header}`).toBe(theirs.get(header));
      }
      expect(await bytesOf(ours), path).toEqual(expected);
    }
    const head = await call(`/p/${share.id}.zip`, { method: "HEAD" });
    expect(head.headers.get("Cad-Share-Document")).toBe("XBF/juno.xbf");
    expect(await head.text()).toBe("");
  });

  it("writes every Zip64 record as the share service does, where a size, an offset or the count needs one", async () => {
    const { packs, manifest } = await document();
    const bytes = new Map(packs.map((pack) => [pack.id, pack.bytes]));
    const read = async (pack: string) => bytes.get(pack)!;
    const files = [...Object.entries(manifest.files), ...Object.entries(manifest.source!)];
    const limits = { size: 64, count: 3 };
    const ours = await bytesOf(new Response(zipOf("juno", files, read, limits)));
    const theirs = await bytesOf(new Response(shareZipOf("juno", files, read, limits as typeof ZIP64)));
    expect(ours).toEqual(theirs);
    expect(new DataView(ours.buffer).getUint32(ours.byteLength - 22 - 20, true)).toBe(0x07064b50);
  });
});
