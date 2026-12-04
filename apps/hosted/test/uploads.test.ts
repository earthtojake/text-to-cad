import { env } from "cloudflare:workers";
import { beforeAll, describe, expect, it } from "vitest";

import { PACK_BYTES } from "../src/api/uploads";
import { sha256Hex } from "../src/ids";
import { account, bytesOf, call, refusal, sha256 } from "./hosted";

const ADA = "adaupload0000000000000";

beforeAll(async () => {
  await account(ADA);
});

async function link(name: string, as = ADA) {
  const answer = await call("/v1/uploads", { method: "POST", as, body: { name } });
  expect(answer.status).toBe(200);
  const body = await answer.json<{ url: string; expires: string; max_bytes: number }>();
  expect(body.url).toMatch(/^https:\/\/cad\.fun\/v1\/uploads\/[A-Za-z0-9_-]{43}$/);
  expect(Date.parse(body.expires) - Date.now()).toBeGreaterThan(14 * 60 * 1000);
  expect(body.max_bytes).toBe(268435456);
  return new URL(body.url).pathname;
}

describe("the upload link", () => {
  it("takes a file's raw bytes once, with no token, packing and committing it as a one-file manifest", async () => {
    const path = await link("fixtures/motor.step");
    const content = new TextEncoder().encode("ISO-10303-21;\nHEADER;\n".repeat(500));
    const answer = await call(path, { method: "PUT", body: content });
    expect(answer.status).toBe(201);
    const entry = await answer.json<{ id: string }>();
    expect(entry).toMatchObject({ name: "fixtures/motor.step", kind: "step", bytes: content.byteLength, revision: 1 });
    expect(await bytesOf(await call("/v1/files/fixtures/motor.step/content", { as: ADA }))).toEqual(content);
    const manifest = await (await call(`/v1/documents/${entry.id}/manifest`, { as: ADA })).json<{ files: Record<string, { sha256: string }> }>();
    expect(manifest).toMatchObject({ format: "cad-file/1", name: "motor.step",
                                     document: { kind: "step", name: "motor.step", file: "motor.step" } });
    expect(manifest.files["motor.step"].sha256).toBe(await sha256(content));
    // Used once.
    await refusal(await call(path, { method: "PUT", body: content }), 410, "gone");
    // Another link to the same name makes its next revision.
    expect(await (await call(await link("fixtures/motor.step"), { method: "PUT", body: content })).json())
      .toMatchObject({ id: entry.id, revision: 2 });
  });

  it("cuts a file whose member passes a pack's size into packs, as the command does", async () => {
    const content = new Uint8Array(PACK_BYTES + 300_000);
    for (let at = 0; at < content.byteLength; at += 65536) crypto.getRandomValues(content.subarray(at, at + 65536));
    const answer = await call(await link("big.stl"), { method: "PUT", body: content });
    expect(answer.status).toBe(201);
    const { id } = await answer.json<{ id: string }>();
    const manifest = await (await call(`/v1/documents/${id}/manifest`, { as: ADA }))
      .json<{ files: Record<string, { at: [string, number, number][] }> }>();
    const at = manifest.files["big.stl"].at;
    expect(at.length).toBe(2);
    expect(at[0][2]).toBe(PACK_BYTES);
    expect(await bytesOf(await call("/v1/files/big.stl/content", { as: ADA }))).toEqual(content);
  });

  it("is gone once it expires, and refuses a name, a length or a size it cannot take", async () => {
    const token = "A".repeat(43);
    await env.OAUTH_KV.put(`upload:${await sha256Hex(token)}`,
                           JSON.stringify({ account: ADA, name: "late.step", expires: new Date(Date.now() - 1000).toISOString() }));
    await refusal(await call(`/v1/uploads/${token}`, { method: "PUT", body: "x" }), 410, "gone");
    await refusal(await call(`/v1/uploads/${"B".repeat(43)}`, { method: "PUT", body: "x" }), 410, "gone");
    await refusal(await call("/v1/uploads/short", { method: "PUT", body: "x" }), 410, "gone");
    await refusal(await call("/v1/uploads", { method: "POST", as: ADA, body: { name: "notes.txt" } }), 400, "bad_request");
    await refusal(await call("/v1/uploads", { method: "POST", as: ADA, body: {} }), 400, "bad_request");
    await refusal(await call("/v1/uploads", { method: "POST", as: `${ADA} cad:read`, body: { name: "a.step" } }), 403, "forbidden");
    const path = await link("small.step");
    await refusal(await call(path, { method: "PUT", body: "too long", bindings: { ...env, MAX_BUILD_BYTES: "4" } }), 413, "too_large");
    await refusal(await call(path, { method: "PUT", body: "x", headers: { "Content-Length": "" } }), 411, "length_required");
    // Refused before it was read, the link still holds.
    expect((await call(path, { method: "PUT", body: "ISO" })).status).toBe(201);
  });
});
