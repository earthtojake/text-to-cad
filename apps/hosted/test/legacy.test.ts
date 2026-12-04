// The earlier share service's links, written by that service's own Worker (apps/share) into the bucket this one
// reads, then read, zipped and deleted here: each answer held to the one that service gives for it.

import { env } from "cloudflare:workers";
import { beforeAll, describe, expect, it } from "vitest";

import { handle as shareService, pageHeaders as sharePageHeaders, zipOf as shareZipOf } from "../../share/src/worker.mjs";
import { ZIP64, zipOf } from "../src/api/zip";
import { base64url } from "../src/ids";
import { pageHeaders } from "../src/legacy/share";
import { account, bytesOf, call, commit, gzip, manifestOf, packed, refusal, sha256, upload, type Pack } from "./hosted";

const ADA = "adalegacy0000000000000";
const DAY = 24 * 60 * 60 * 1000;
const allowAll = { async limit() { return { success: true }; } };
const service = { SHARES: env.SHARES, ASSETS: env.ASSETS, LIMITER: allowAll, LIMITER_PACKS: allowAll };
const UPLOADS_GONE = "Sharing needs a cad.fun account now: update cad (cad update), then cad login and cad run "
  + "SCRIPT.py --share, or cad push FILE --share.";

beforeAll(async () => {
  await account(ADA);
});

/** The share service itself, at `now`. */
function shared(method: string, path: string, { body, headers = {}, now = Date.now() }:
  { body?: Uint8Array | string; headers?: Record<string, string>; now?: number } = {}): Promise<Response> {
  return shareService(new Request(`https://cad.fun${path}`, { method, body, headers: { "CF-Connecting-IP": "203.0.113.9", ...headers } }),
                      service, { now: () => now });
}

const secret = () => base64url(crypto.getRandomValues(new Uint8Array(32)));

/** A share as an earlier release's share command made one with the earlier service: its packs, then its manifest
 * (`cad-share/3`), committed at `now`. */
async function legacyShare(packs: Pack[], manifest: object, now = Date.now()) {
  const share = { id: base64url(crypto.getRandomValues(new Uint8Array(16))).replace(/^-/, "A"), write: secret(), delete: secret() };
  const writing = async (body: Uint8Array) => ({ Authorization: `Bearer ${share.write}`, "Cad-Delete-Hash": await sha256(share.delete),
                                                 "Content-Length": String(body.byteLength) });
  for (const pack of packs) {
    expect((await shared("PUT", `/v1/shares/${share.id}/packs/${pack.id}`, { body: pack.bytes, headers: await writing(pack.bytes), now })).status).toBe(201);
  }
  const body = new TextEncoder().encode(JSON.stringify({ ...manifest, format: "cad-share/3" }));
  const committed = await shared("PUT", `/v1/shares/${share.id}`, { body, headers: { ...(await writing(body)), "Content-Type": "application/json" }, now });
  expect(committed.status, await committed.clone().text()).toBe(201);
  return share;
}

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
  it("is the share service's, byte for byte, for one manifest: a document's, a share's and an earlier link's", async () => {
    const { packs, manifest } = await document();
    const legacy = await legacyShare(packs, manifest);
    const theirs = await shared("GET", `/${legacy.id}.zip`);
    expect(theirs.status).toBe(200);
    const expected = await bytesOf(theirs);

    await upload(ADA, packs);
    const made = await commit(ADA, "arm/juno.xbf", manifest);
    expect(made.status, await made.clone().text()).toBe(201);
    const { id } = await made.json<{ id: string }>();
    const share = await (await call("/v1/shares", { method: "POST", as: ADA, body: { source: id } })).json<{ id: string }>();

    for (const [path, as] of [[`/v1/documents/${id}/zip`, ADA], [`/s/${share.id}.zip`, undefined],
                              [`/v1/shares/${share.id}/zip`, undefined], [`/${legacy.id}.zip`, undefined]] as const) {
      const ours = await call(path, { as });
      expect(ours.status, path).toBe(200);
      for (const header of ["Content-Type", "Content-Disposition", "Cad-Share-Document"]) {
        expect(ours.headers.get(header), `${path} ${header}`).toBe(theirs.headers.get(header));
      }
      expect(await bytesOf(ours), path).toEqual(expected);
    }
    const head = await call(`/${legacy.id}.zip`, { method: "HEAD" });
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

describe("an earlier share link", () => {
  it("reads as the share service read it: the sealed manifest and packs, and their headers", async () => {
    const { packs, files } = await packed([["XBF/a.xbf", "a document"]]);
    const legacy = await legacyShare(packs, manifestOf(files, { name: "a" }));
    for (const [method, path] of [["GET", `/v1/shares/${legacy.id}`], ["HEAD", `/v1/shares/${legacy.id}`],
                                  ["GET", `/v1/shares/${legacy.id}/packs/${packs[0].id}`]]) {
      const theirs = await shared(method, path);
      const ours = await call(path, { method });
      expect(ours.status, path).toBe(200);
      for (const header of ["Content-Type", "Content-Length", "Cache-Control", "Cad-Share-Expires"]) {
        expect(ours.headers.get(header), `${method} ${path} ${header}`).toBe(theirs.headers.get(header));
      }
      expect(await bytesOf(ours)).toEqual(await bytesOf(theirs));
    }
    await refusal(await call(`/v1/shares/${legacy.id}/packs/${"0".repeat(64)}`), 404, "not_found");
    await refusal(await call(`/v1/shares/${legacy.id}/packs/xyz`), 400, "bad_pack_id");
    await refusal(await call("/v1/shares/short"), 400, "bad_id");
    await refusal(await call("/v1/shares/AAAAAAAAAAAAAAAAAAAAAA"), 404, "not_found");
  });

  it("is deleted by its delete or write secret alone, and read by no one after", async () => {
    const { packs, files } = await packed([["a.xbf", "to delete"]]);
    const legacy = await legacyShare(packs, manifestOf(files, { name: "a" }));
    await refusal(await call(`/v1/shares/${legacy.id}`, { method: "DELETE" }), 401, "unauthorized");
    await refusal(await call(`/v1/shares/${legacy.id}`, { method: "DELETE", headers: { Authorization: "Bearer short" } }),
                  400, "bad_secret");
    await refusal(await call(`/v1/shares/${legacy.id}`, { method: "DELETE", headers: { Authorization: `Bearer ${secret()}` } }),
                  403, "forbidden");
    expect((await call(`/v1/shares/${legacy.id}`, { method: "DELETE", headers: { Authorization: `Bearer ${legacy.delete}` } })).status)
      .toBe(204);
    for (const path of [`/v1/shares/${legacy.id}`, `/${legacy.id}.zip`, `/v1/shares/${legacy.id}/packs/${packs[0].id}`]) {
      await refusal(await call(path), 404, "not_found");
    }
    const other = await legacyShare(packs, manifestOf(files, { name: "a" }));
    expect((await call(`/v1/shares/${other.id}`, { method: "DELETE", headers: { Authorization: `Bearer ${other.write}` } })).status)
      .toBe(204);
  });

  it("is gone once it expires, 7 days after its last commit, its objects deleted on that read", async () => {
    const { packs, files } = await packed([["a.xbf", "expired"]]);
    const legacy = await legacyShare(packs, manifestOf(files, { name: "a" }), Date.now() - 8 * DAY);
    const before = (await env.SHARES.list({ prefix: "s/" })).objects.length;
    await refusal(await call(`/v1/shares/${legacy.id}`), 404, "not_found");
    const after = (await env.SHARES.list({ prefix: "s/" })).objects.length;
    expect(before - after).toBe(3); // its owner, its manifest and its pack
    await refusal(await call(`/${legacy.id}.zip`), 404, "not_found");
  });

  it("takes no upload: each is 410, naming the new commands, for an earlier id and a share's alike", async () => {
    const { packs, files } = await packed([["a.xbf", "upload"]]);
    const legacy = await legacyShare(packs, manifestOf(files, { name: "a" }));
    const pushedShare = await upload(ADA, packs).then(() => commit(ADA, "up.xbf", manifestOf(files)))
      .then(() => call("/v1/shares", { method: "POST", as: ADA, body: { source: "up.xbf" } }))
      .then((answer) => answer.json<{ id: string }>());
    for (const id of [legacy.id, pushedShare.id, "AAAAAAAAAAAAAAAAAAAAAA"]) {
      for (const path of [`/v1/shares/${id}`, `/v1/shares/${id}/packs/${packs[0].id}`]) {
        const body = await refusal(await call(path, { method: "PUT", body: "{}" }), 410, "gone");
        expect(body.hint).toBe(UPLOADS_GONE);
      }
    }
    // An id D1 holds is the new share's, never the earlier service's.
    expect(await (await call(`/v1/shares/${pushedShare.id}`)).json()).toMatchObject({ format: "cad-file/1" });
  });

  it("opens in the viewer under the share service's page policy", async () => {
    const html = "<!doctype html><script>globalThis.boot = 1;</script><script type=module src=./app.js></script>";
    expect(await pageHeaders(html)).toEqual(await sharePageHeaders(html));
    // No viewer is built into the tests' Worker.
    await refusal(await call("/AAAAAAAAAAAAAAAAAAAAAA"), 404, "not_found");
    await refusal(await call("/not-an-id"), 404, "not_found");
  });
});
