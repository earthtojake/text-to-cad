import { env } from "cloudflare:workers";
import { describe, expect, it } from "vitest";

import packageJson from "../package.json";
import { APP_ASSET, MIME, PROTOCOL, REPLY_BYTES, RESOURCE_META, SHELL_ASSET } from "../src/mcp/app";
import { sha256Hex } from "../src/ids";
import { ORIGIN } from "./browser";
import { call, pushed, refusal } from "./hosted";
import { fresh } from "./machine";
import { post, rpc, rpcError, tool, tokenOf, type Result } from "./mcp";

const SHELL = "<!doctype html><html><head><title>CAD</title></head><body><div id=\"root\"></div>"
  + "<script type=\"module\">/* the shell */</script></body></html>";
// The app: long enough to travel gzipped, and alike enough to be worth it.
const APP = "globalThis.__cadApp = {};\n".repeat(400);
// The view core's module: random, so it travels as it is, and past one reply, so it comes a range at a time.
const WASM = new Uint8Array(2 * REPLY_BYTES + 12345);
for (let at = 0; at < WASM.byteLength; at += 65536) crypto.getRandomValues(WASM.subarray(at, at + 65536));
const VIEW_CORE = JSON.stringify({ module: { wasm: "libcad.0123456789abcdef.wasm", sha256: "ab".repeat(32) } });
// A test that reads that module a reply at a time moves about 16 MB through the tool's JSON: over 3 s on a fast
// runner and past the 5 s default on a slow one, so it has a limit of its own.
const SLOW_MS = 30_000;

/** The tests' bindings with the CAD app built into the assets (or none of it: `built` false). */
function withApp(built = true): typeof env {
  const files: Record<string, [BodyInit, string]> = {
    [SHELL_ASSET]: [SHELL, "text/html"], [APP_ASSET]: [APP, "application/javascript"],
    "/libcad/manifest.json": [VIEW_CORE, "application/json"],
    "/libcad/libcad.0123456789abcdef.wasm": [WASM, "application/wasm"],
  };
  return { ...env, ASSETS: { fetch: async (request: Request) => {
    const found = built ? files[new URL(request.url).pathname] : undefined;
    return found ? new Response(found[0], { headers: { "Content-Type": found[1] } }) : new Response("Not found", { status: 404 });
  } } } as unknown as typeof env;
}

/** A `cad_http` reply's body, inflated where it travelled gzipped. */
async function bodyOf(reply: Record<string, any>): Promise<Uint8Array> {
  const bytes = Uint8Array.from(atob(reply.body), (character) => character.charCodeAt(0));
  if (reply.encoding === undefined) return bytes;
  expect(reply.encoding).toBe("gzip");
  return new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer());
}

/** The page's request through `cad_http`, as its tunnel makes it (`apps/mcp`'s `host/tunnel.ts`): its reply. */
async function http(token: string, url: string, headers: Record<string, string> = {}, method = "GET",
                    bindings = withApp()): Promise<Record<string, any>> {
  const result = await tool(token, "cad_http", { method, url: `http://cad.invalid${url}`, headers, body: "" }, bindings);
  expect(result.isError, JSON.stringify(result)).toBeUndefined();
  return result.structuredContent!;
}

describe("the CAD app's page", () => {
  it("is the server's one resource, the shell the computer's cad mcp serves, which cad_open mounts", async () => {
    const token = await tokenOf(await fresh());
    const bindings = withApp();
    const started = await rpc(token, "initialize", { protocolVersion: "2025-11-25", capabilities: {} }, {}, bindings);
    expect(started.capabilities.resources).toEqual({ listChanged: false });
    const { resources } = await rpc(token, "resources/list", {}, {}, bindings);
    expect(resources).toEqual([{ uri: expect.stringMatching(/^ui:\/\/cad\/[0-9a-f]{16}\/app\.html$/),
                                 name: "CAD", title: "CAD", mimeType: MIME, _meta: RESOURCE_META }]);
    const [{ uri }] = resources;
    // The frame reaches no origin of its own: every byte comes through cad_http.
    expect(RESOURCE_META.ui.csp).toEqual({ connectDomains: ["data:", "blob:"], resourceDomains: ["data:", "blob:"] });
    expect(await rpc(token, "resources/read", { uri }, {}, bindings))
      .toEqual({ contents: [{ uri, mimeType: MIME, text: SHELL, _meta: RESOURCE_META }] });
    // Named by the shell's build alone: a release that leaves the shell as it was leaves its URI as it was.
    expect(uri).toBe(`ui://cad/${(await sha256Hex(SHELL)).slice(0, 16)}/app.html`);
    // A resource an app kept from another build reads as the current page, as does one of the earlier form, with a
    // release in it.
    for (const kept of ["ui://cad/0123456789abcdef/app.html", "ui://cad/0.12.0/0123456789abcdef/app.html"]) {
      expect((await rpc(token, "resources/read", { uri: kept }, {}, bindings)).contents[0].text).toBe(SHELL);
    }
    expect((await rpcError(token, "resources/read", { uri: "ui://other/app.html" }, bindings)).code).toBe(-32002);
    expect(await rpc(token, "resources/templates/list", {}, {}, bindings)).toEqual({ resourceTemplates: [] });

    const { tools } = await rpc<{ tools: Record<string, any>[] }>(token, "tools/list", {}, {}, bindings);
    const named = Object.fromEntries(tools.map((each) => [each.name, each]));
    expect(named.cad_open._meta).toEqual({ ui: { resourceUri: uri }, "openai/ui": { preferredModelDisplayMode: "fullscreen" } });
    // The page's own calls: never an agent's, and reads alone.
    for (const name of ["cad_sync", "cad_http"]) expect(named[name]._meta).toEqual({ ui: { visibility: ["app"] } });
    expect(named.cad_http.annotations).toMatchObject({ readOnlyHint: true, destructiveHint: false });
    expect(named.cad_http.inputSchema.required).toEqual(["method", "url"]);
    for (const each of tools) if (each.name !== "cad_open") expect(each._meta?.ui?.resourceUri, each.name).toBeUndefined();
  });

  it("says so where it is not deployed with the service", async () => {
    const token = await tokenOf(await fresh());
    const { resources } = await rpc(token, "resources/list", {}, {}, withApp(false));
    expect(resources[0].uri).toMatch(/\/missing\/app\.html$/);
    expect((await rpc(token, "resources/read", { uri: resources[0].uri }, {}, withApp(false))).contents[0].text)
      .toContain("not deployed with this service");
    expect((await http(token, "/app", {}, "GET", withApp(false))).status).toBe(404);
  });

  it("is launched by cad_open on the document's page, a share's on its own", async () => {
    const ada = await fresh();
    const { entry } = await pushed(ada, "parts/bracket.xbf", [["parts/bracket.xbf", "the bracket's model"]]);
    const token = await tokenOf(ada);
    const opened = await tool(token, "cad_open", { source: "parts/bracket.xbf" });
    const link = `${ORIGIN}/p/${entry.id}`;
    expect(opened.structuredContent).toEqual({ link, name: "parts/bracket.xbf",
      launch: { protocol: PROTOCOL, page: "viewer", surface: "agent", model: link, kind: "document", browser: link,
                version: packageJson.version } });
    const said = (opened.content[0] as { text: string }).text;
    expect(said).toContain(`give the person its link: ${link} (your own document: only you, signed in)`);
    // The view it opens is launched on the document: nothing more is called to show it. A cad_show now, before the
    // page has loaded and synced, would find no view and send the agent to cad_open again, for a second view.
    expect(said).not.toMatch(/cad_show next/);
    expect(said).toContain("call nothing more to show it");
    expect((await tool(token, "cad_show", { source: "parts/bracket.xbf" })).structuredContent).toEqual({ shown: false, link });
    const share = await (await call("/v1/shares", { method: "POST", as: ada, body: { source: entry.id } })).json<{ link: string }>();
    const theirs = await tool(await tokenOf(await fresh(), ["cad:read"]), "cad_open", { source: share.link });
    expect(theirs.structuredContent!.launch).toMatchObject({ model: share.link, kind: "share", browser: share.link });
    // A page's link does not say whose it is: the words do.
    expect((theirs.content[0] as { text: string }).text)
      .toContain(`give the person its link: ${share.link} (a share: anyone with the link)`);
  });
});

describe("cad_http", () => {
  it("reads a document's manifest and packs as its owner, and follows its revision", async () => {
    const ada = await fresh();
    const { entry } = await pushed(ada, "parts/bracket.xbf", [["parts/bracket.xbf", "the bracket's model"]]);
    const token = await tokenOf(ada, ["cad:read"]);
    const read = await http(token, `/v1/documents/${entry.id}/manifest`, { range: `bytes=0-${REPLY_BYTES - 1}` });
    expect(read).toMatchObject({ status: 200, headers: { "cad-revision": "1", etag: "\"1\"", "content-type": expect.stringContaining("json") } });
    // The file's name in the account, which a clone of the document's link keeps to commit a push to it again.
    expect((await call(`/v1/documents/${entry.id}/manifest`, { as: ada })).headers.get("cad-file-name")).toBe("parts/bracket.xbf");
    const manifest = JSON.parse(new TextDecoder().decode(await bodyOf(read)));
    expect(manifest).toMatchObject({ format: "cad-file/1", document: { file: "parts/bracket.xbf" } });
    expect(await http(token, `/v1/documents/${entry.id}/manifest`, { "if-none-match": "\"1\"" }))
      .toEqual({ status: 304, headers: { "cad-revision": "1", etag: "\"1\"" }, body: "" });
    const [pack] = manifest.files["parts/bracket.xbf"].at[0];
    const packed = await http(token, `/v1/documents/${entry.id}/packs/${pack}`);
    expect(packed.status).toBe(200);
    // A pack is gzip members already: it travels as it is.
    expect(packed.encoding).toBeUndefined();
    const original = await call(`/v1/documents/${entry.id}/packs/${pack}`, { as: ada });
    expect(await bodyOf(packed)).toEqual(new Uint8Array(await original.arrayBuffer()));
    // Another account's token reads no document of this one's.
    expect((await http(await tokenOf(await fresh()), `/v1/documents/${entry.id}/manifest`)).status).toBe(404);
  });

  it("reads a share for any account, counted as that account's reads", async () => {
    const ada = await fresh();
    const { entry } = await pushed(ada, "bracket.stl", [["bracket.stl", "solid bracket"]]);
    const share = await (await call("/v1/shares", { method: "POST", as: ada, body: { source: entry.id } })).json<{ id: string }>();
    const token = await tokenOf(await fresh(), ["cad:read"]);
    const read = await http(token, `/v1/shares/${share.id}`);
    expect(read).toMatchObject({ status: 200, headers: { "cad-revision": "1" } });
    const manifest = JSON.parse(new TextDecoder().decode(await bodyOf(read)));
    const [pack] = manifest.files["bracket.stl"].at[0];
    expect((await http(token, `/v1/shares/${share.id}/packs/${pack}`)).status).toBe(200);
    expect((await http(token, `/v1/shares/${"A".repeat(22)}`)).status).toBe(404);
  });

  it("counts a share's reads in LIMIT_ACCOUNT by the reading account, not in LIMIT_PUBLIC, and refuses them past it", async () => {
    const ada = await fresh();
    const { entry } = await pushed(ada, "bracket.stl", [["bracket.stl", "solid bracket"]]);
    const share = await (await call("/v1/shares", { method: "POST", as: ada, body: { source: entry.id } })).json<{ id: string }>();
    const reader = await fresh();
    const token = await tokenOf(reader, ["cad:read"]);
    const asked: string[] = [];
    let open = true;
    const limiter = (name: string) => ({ limit: async ({ key }: { key: string }) => {
      asked.push(`${name} ${key}`);
      return { success: name === "LIMIT_ACCOUNT" ? open : true };
    } });
    const bindings = { ...withApp(), LIMIT_ACCOUNT: limiter("LIMIT_ACCOUNT"), LIMIT_PUBLIC: limiter("LIMIT_PUBLIC") } as unknown as typeof env;
    const read = await http(token, `/v1/shares/${share.id}`, {}, "GET", bindings);
    expect(read.status).toBe(200);
    const [pack] = JSON.parse(new TextDecoder().decode(await bodyOf(read))).files["bracket.stl"].at[0];
    expect((await http(token, `/v1/shares/${share.id}/packs/${pack}`, {}, "GET", bindings)).status).toBe(200);
    // The manifest and the pack, each once, by the account: LIMIT_PUBLIC is not asked.
    expect(asked).toEqual([`LIMIT_ACCOUNT ${reader}`, `LIMIT_ACCOUNT ${reader}`]);
    open = false;
    for (const url of [`/v1/shares/${share.id}`, `/v1/shares/${share.id}/packs/${pack}`]) {
      const refused = await http(token, url, {}, "GET", bindings);
      expect(refused.status).toBe(429);
      expect(JSON.parse(new TextDecoder().decode(await bodyOf(refused))))
        .toMatchObject({ error: "rate_limited", hint: "Too many reads of shares from this account. Wait a minute." });
    }
    expect(asked.every((each) => each.startsWith("LIMIT_ACCOUNT "))).toBe(true);
  });

  it("leaves a share's reads over HTTP, signed in or not, counted in LIMIT_PUBLIC by the client's address", async () => {
    const ada = await fresh();
    const { entry } = await pushed(ada, "bracket.stl", [["bracket.stl", "solid bracket"]]);
    const share = await (await call("/v1/shares", { method: "POST", as: ada, body: { source: entry.id } })).json<{ id: string }>();
    const asked: string[] = [];
    let open = true;
    const limiter = (name: string) => ({ limit: async ({ key }: { key: string }) => {
      asked.push(`${name} ${key}`);
      return { success: name === "LIMIT_PUBLIC" ? open : true };
    } });
    const bindings = { ...withApp(), LIMIT_ACCOUNT: limiter("LIMIT_ACCOUNT"), LIMIT_PUBLIC: limiter("LIMIT_PUBLIC") } as unknown as typeof env;
    const from = { "CF-Connecting-IP": "203.0.113.7" };
    const read = await call(`/v1/shares/${share.id}`, { headers: from, bindings });
    expect(read.status).toBe(200);
    const [pack] = (await read.json<any>()).files["bracket.stl"].at[0];
    expect((await call(`/v1/shares/${share.id}/packs/${pack}`, { headers: from, bindings, as: ada })).status).toBe(200);
    expect(asked).toEqual(["LIMIT_PUBLIC 203.0.113.7", "LIMIT_PUBLIC 203.0.113.7"]);
    open = false;
    expect((await refusal(await call(`/v1/shares/${share.id}`, { headers: from, bindings }), 429, "rate_limited")).hint)
      .toBe("Too many reads of shares from this address. Wait a minute.");
  });

  it("answers the app and the view core's files, a long body a range at a time and gzipped where it is worth it", async () => {
    const token = await tokenOf(await fresh(), ["cad:read"]);
    const app = await http(token, "/app", { range: `bytes=0-${REPLY_BYTES - 1}` });
    expect(app).toMatchObject({ status: 200, encoding: "gzip", headers: { "content-type": "text/javascript; charset=utf-8" } });
    expect(new TextDecoder().decode(await bodyOf(app))).toBe(APP);
    expect(JSON.parse(new TextDecoder().decode(await bodyOf(await http(token, "/libcad/manifest.json"))))).toEqual(JSON.parse(VIEW_CORE));

    const url = "/libcad/libcad.0123456789abcdef.wasm";
    const parts: Uint8Array[] = [];
    let etag: string | null = null;
    for (let first = 0; first < WASM.byteLength; first += REPLY_BYTES) {
      const last = Math.min(first + REPLY_BYTES, WASM.byteLength) - 1;
      const part = await http(token, url, { range: `bytes=${first}-${first + REPLY_BYTES - 1}`, ...(etag ? { "if-range": etag } : {}) });
      expect(part).toMatchObject({ status: 206, headers: { "content-range": `bytes ${first}-${last}/${WASM.byteLength}` } });
      expect(part.encoding).toBeUndefined();
      etag ??= part.headers.etag;
      expect(part.headers.etag).toBe(etag);
      parts.push(await bodyOf(part));
    }
    expect(parts.length).toBe(3);
    expect(new Uint8Array(await new Blob(parts).arrayBuffer())).toEqual(WASM);
    // One past the end is no part; without a range, a body longer than a reply is not sent.
    expect((await http(token, url, { range: `bytes=${WASM.byteLength}-` })).status).toBe(416);
    expect((await http(token, url)).status).toBe(502);
    // The last bytes of the body (`bytes=-N`), clamped to the body and to one reply; none of it is no part.
    const length = WASM.byteLength;
    const tail = await http(token, url, { range: "bytes=-1000" });
    expect(tail).toMatchObject({ status: 206, headers: { "content-range": `bytes ${length - 1000}-${length - 1}/${length}`, etag } });
    expect(await bodyOf(tail)).toEqual(WASM.subarray(length - 1000));
    const longer = await http(token, url, { range: `bytes=-${length + 1}` });
    expect(longer).toMatchObject({ status: 206, headers: { "content-range": `bytes 0-${REPLY_BYTES - 1}/${length}` } });
    expect(await bodyOf(longer)).toEqual(WASM.subarray(0, REPLY_BYTES));
    expect(await http(token, url, { range: "bytes=-0" }))
      .toMatchObject({ status: 416, headers: { "content-range": `bytes */${length}` } });
    // The other forms, from a byte to the end and with spaces around the range, as before.
    expect((await http(token, url, { range: ` bytes=${length - 10}- ` })).headers["content-range"])
      .toBe(`bytes ${length - 10}-${length - 1}/${length}`);
    // A HEAD answers no body.
    expect(await http(token, "/app", {}, "HEAD")).toMatchObject({ status: 200, body: "" });
  }, SLOW_MS);

  it("answers a HEAD with the headers the route answers, its length among them, and no body", async () => {
    const ada = await fresh();
    const { entry } = await pushed(ada, "bracket.stl", [["bracket.stl", "solid bracket"]]);
    const share = await (await call("/v1/shares", { method: "POST", as: ada, body: { source: entry.id } })).json<{ id: string }>();
    const token = await tokenOf(ada, ["cad:read"]);
    const manifest = await http(token, `/v1/documents/${entry.id}/manifest`);
    const [pack] = JSON.parse(new TextDecoder().decode(await bodyOf(manifest))).files["bracket.stl"].at[0];
    for (const url of [`/v1/documents/${entry.id}/packs/${pack}`, `/v1/shares/${share.id}/packs/${pack}`,
                       `/v1/documents/${entry.id}/manifest`, `/v1/shares/${share.id}`]) {
      const got = await bodyOf(await http(token, url));
      const head = await http(token, url, {}, "HEAD");
      expect(head, url).toMatchObject({ status: 200, body: "", headers: { "content-length": String(got.byteLength) } });
      expect(head.encoding, url).toBeUndefined();
    }
    // A body longer than one reply: its length, which the page reads it by a range at a time.
    const wasm = await http(token, "/libcad/libcad.0123456789abcdef.wasm", {}, "HEAD");
    expect(wasm).toMatchObject({ status: 200, body: "", headers: { "content-length": String(WASM.byteLength),
                                                                    "content-type": "application/wasm" } });
  });

  it("answers nothing but the page's reads, and needs the read scope", async () => {
    const ada = await fresh();
    const { entry } = await pushed(ada, "a.step", [["a.step", "ISO-10303-21;"]]);
    const token = await tokenOf(ada);
    expect(await http(token, `/v1/documents/${entry.id}/manifest`, {}, "POST")).toMatchObject({ status: 405, headers: { allow: "GET, HEAD" } });
    for (const path of ["/v1/files", `/v1/documents/${entry.id}/zip`, "/v1/account", "/libcad/../mcp/shell.html", "/mcp/app.js", "/"]) {
      expect((await http(token, path)).status, path).toBe(404);
    }
    const builder = await post(await tokenOf(ada, ["cad:build"]), { jsonrpc: "2.0", id: 1, method: "tools/call",
      params: { name: "cad_http", arguments: { method: "GET", url: "http://cad.invalid/app" } } }, {}, withApp());
    expect(builder.status).toBe(403);
    expect(builder.headers.get("WWW-Authenticate")).toContain('error="insufficient_scope"');
    const result: Result = await tool(token, "cad_http", { method: "GET" }, withApp());
    expect(result.isError).toBe(true);
  });
});
