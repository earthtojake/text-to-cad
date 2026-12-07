import { describe, expect, it } from "vitest";

import catalogue from "../src/mcp/tools.generated.json";
import { INSTRUCTIONS, PROTOCOL_VERSIONS } from "../src/mcp/server";
import { VIEW_SECONDS } from "../src/mcp/views";
import { timing } from "../src/objects/account";
import { appToken } from "./apps";
import { api, call as page, ORIGIN } from "./browser";
import { person, signedInComputer } from "./computer";
import { INLINE_BYTES, MESSAGE_BYTES } from "../src/mcp/tools";
import { bytesOf, call, commit, manifestOf, packed, pushed, upload } from "./hosted";
import { fresh, machine, resetTiming } from "./machine";
import { read } from "./main";
import { MCP, post, refusedAs, rpc, rpcError, text, tool, tokenOf } from "./mcp";

const METADATA = "https://mcp.cad.fun/.well-known/oauth-protected-resource/mcp";

/** An account with a model's document, and a token of its. */
async function withModel(scopes?: string[]) {
  const ada = await fresh();
  const { entry } = await pushed(ada, "parts/bracket.xbf", [["parts/bracket.xbf", "the bracket's model"]]);
  return { ada, id: entry.id, token: await tokenOf(ada, scopes) };
}

describe("the MCP server's host", () => {
  it("says what it is and who issues its tokens, at its metadata's address and the bare one", async () => {
    for (const address of [METADATA, "https://mcp.cad.fun/.well-known/oauth-protected-resource"]) {
      const answer = await page(address);
      expect(answer.status).toBe(200);
      expect(await answer.json()).toEqual({ resource: MCP, authorization_servers: [ORIGIN],
        scopes_supported: ["cad:read", "cad:build"], bearer_methods_supported: ["header"], resource_name: "CAD" });
    }
  });

  it("answers a call with no token, or one it does not take, with where to get one", async () => {
    for (const token of [null, "not-a-token", "cad_pat_" + "A".repeat(43)]) {
      const answer = await post(token, { jsonrpc: "2.0", id: 1, method: "tools/list" });
      expect(answer.status).toBe(401);
      expect(answer.headers.get("WWW-Authenticate")).toContain(`resource_metadata="${METADATA}"`);
      expect(answer.headers.get("WWW-Authenticate")).toContain('scope="cad:read cad:build"');
      expect(await answer.json()).toMatchObject({ error: "unauthorized" });
      expect(answer.headers.get("X-Robots-Tag")).toBe("noindex, nofollow");
    }
    // Every method is challenged before it is weighed: a GET or a DELETE with no token is 401, not 405.
    for (const method of ["GET", "DELETE"]) {
      const answer = await page(MCP, { method });
      expect(answer.status).toBe(401);
      expect(answer.headers.get("WWW-Authenticate")).toContain(`resource_metadata="${METADATA}"`);
    }
    // Nothing else is on its host, and the service's host has no MCP server.
    expect((await page("https://mcp.cad.fun/v1/account")).status).toBe(404);
    expect((await page(`${ORIGIN}/mcp`, { method: "POST" })).status).toBe(404);
  });

  it("takes a token its authorization server issued for it, and never the API's", async () => {
    const { browser } = await person();
    const token = await appToken(browser, ["cad:read"]);
    const listed = await rpc(token, "tools/list");
    expect(listed.tools.length).toBeGreaterThan(0);
    const { access_token: cli } = await signedInComputer(browser);
    expect((await post(cli, { jsonrpc: "2.0", id: 1, method: "tools/list" })).status).toBe(401);
    // An MCP token is the account's, with the scopes the person kept.
    expect((await tool(token, "cad_list")).structuredContent).toEqual({ files: [], next: null });
    const scoped = await post(token, { jsonrpc: "2.0", id: 2, method: "tools/call", params: { name: "cad_delete",
                                                                                              arguments: { source: "a.xbf" } } });
    expect(scoped.status).toBe(403);
    expect((await api("/v1/account", { token })).status).toBe(401);
  });
});

describe("the protocol", () => {
  it("initializes a client of an earlier revision, and tells one of 2026-07-28 what it serves", async () => {
    const token = await tokenOf(await fresh());
    const started = await rpc(token, "initialize", { protocolVersion: "2025-06-18", capabilities: {},
                                                     clientInfo: { name: "an app", version: "1" } });
    expect(started).toEqual({ protocolVersion: "2025-06-18", serverInfo: { name: "cad", title: "CAD",
      version: expect.stringMatching(/^\d+\.\d+\.\d+/) }, instructions: INSTRUCTIONS,
      capabilities: { tools: { listChanged: false }, resources: { listChanged: false },
                      tasks: { list: {}, cancel: {}, requests: { tools: { call: {} } } } } });
    expect((await rpc(token, "initialize", { protocolVersion: "1999-01-01" })).protocolVersion).toBe("2025-11-25");
    // Initialized is a notification: taken, nothing answered.
    const noted = await post(token, { jsonrpc: "2.0", method: "notifications/initialized" });
    expect(noted.status).toBe(202);
    expect(await noted.text()).toBe("");

    const discovered = await rpc(token, "server/discover", { _meta: { "io.modelcontextprotocol/protocolVersion": "2026-07-28" } },
                                 { "MCP-Protocol-Version": "2026-07-28" });
    expect(discovered).toMatchObject({ supportedVersions: PROTOCOL_VERSIONS, instructions: INSTRUCTIONS,
      _meta: { "io.modelcontextprotocol/serverInfo": { name: "cad" } } });
    expect(await rpc(token, "ping")).toEqual({});
  });

  it("refuses what is not a message it serves", async () => {
    const token = await tokenOf(await fresh());
    const auth = { Authorization: `Bearer ${token}` };
    expect((await page(MCP, { headers: auth })).status).toBe(405);
    expect((await page(MCP, { method: "DELETE", headers: auth })).status).toBe(405);
    expect((await post(token, { jsonrpc: "2.0", id: 1, method: "ping" }, { "Content-Type": "text/plain" })).status).toBe(415);
    expect((await post(token, { jsonrpc: "2.0", id: 1, method: "ping" }, { "MCP-Protocol-Version": "2020-01-01" })).status).toBe(400);
    expect((await post(token, [{ jsonrpc: "2.0", id: 1, method: "ping" }])).status).toBe(400);
    expect((await rpcError(token, "prompts/list")).code).toBe(-32601);
    expect((await rpcError(token, "tools/call", { name: "cad_nothing" })).code).toBe(-32602);
    const parse = await page(MCP, { method: "POST", body: "{", headers: { ...auth, "Content-Type": "application/json" } });
    expect(parse.status).toBe(400);
    expect((await parse.json<{ error: { code: number } }>()).error.code).toBe(-32700);
  });

  it("refuses a body past the most one message carries, by its Content-Length or as it is read", async () => {
    const token = await tokenOf(await fresh());
    const headers = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
    // A ping, padded to `bytes` of JSON: one the server would answer at any length.
    const ping = (bytes: number) => {
      const bare = JSON.stringify({ jsonrpc: "2.0", id: 1, method: "ping", params: { pad: "" } });
      return JSON.stringify({ jsonrpc: "2.0", id: 1, method: "ping", params: { pad: "x".repeat(bytes - bare.length) } });
    };
    const streamed = (text: string) => {
      const bytes = new TextEncoder().encode(text);
      let at = 0;
      return new ReadableStream<Uint8Array>({ pull(controller) {
        if (at >= bytes.byteLength) return controller.close();
        controller.enqueue(bytes.slice(at, at += 65536));
      } });
    };
    const tooLarge = async (answer: Response) => {
      expect(answer.status).toBe(413);
      const { error } = await answer.json<{ error: { code: number; message: string } }>();
      expect(error).toEqual({ code: -32600, message: "A message to this server carries 8 MiB at most (its whole body): "
        + "send a larger file by the upload link cad_upload answers when called with the file's name alone." });
    };
    const over = ping(MESSAGE_BYTES + 1);
    expect(over.length).toBe(MESSAGE_BYTES + 1);
    // Declared: refused by its Content-Length.
    await tooLarge(await page(MCP, { method: "POST", body: over,
                                     headers: { ...headers, "Content-Length": String(over.length) } }));
    // Declared past the most, though shorter: refused unread.
    const claimed = new Request(MCP, { method: "POST", body: streamed(ping(100)),
                                       headers: { ...headers, "Content-Length": String(MESSAGE_BYTES + 1) } });
    expect(claimed.headers.get("Content-Length")).toBe(String(MESSAGE_BYTES + 1));
    await tooLarge(await page(MCP, claimed));
    // Not declared: refused as the read runs past the most.
    const unsized = new Request(MCP, { method: "POST", body: streamed(over), headers });
    expect(unsized.headers.get("Content-Length")).toBeNull();
    await tooLarge(await page(MCP, unsized));
    // The most itself is a message, either way.
    const most = ping(MESSAGE_BYTES);
    expect((await page(MCP, { method: "POST", body: most, headers })).status).toBe(200);
    expect((await page(MCP, { method: "POST", body: streamed(most), headers })).status).toBe(200);
  });

  it("lists every tool, the verb tools as the catalogue gives them to the hosted server", async () => {
    const { tools } = await rpc<{ tools: Record<string, any>[] }>(await tokenOf(await fresh()), "tools/list");
    expect(tools.map((each) => each.name)).toEqual(["cad_build", "cad_inspect", "cad_snapshot", "cad_export", "cad_dfm",
      "cad_open", "cad_show", "cad_list", "cad_upload", "cad_delete", "cad_clone", "cad_sync", "cad_http"]);
    for (const entry of catalogue.tools) {
      const offered = entry.arguments.filter((argument) => argument.servers.includes("hosted"));
      const required = offered.filter((argument) => argument.required).map((argument) => argument.name);
      expect(tools.find((each) => each.name === entry.name)).toEqual({
        name: entry.name, title: entry.title, description: entry.description, outputSchema: entry.outputSchema,
        annotations: entry.annotations.hosted,
        inputSchema: { type: "object", properties: Object.fromEntries(offered.map((argument) => [argument.name, argument.schema])),
                       ...(required.length ? { required } : {}), additionalProperties: false },
      });
    }
    const named = Object.fromEntries(tools.map((each) => [each.name, each]));
    expect(named.cad_build.execution).toEqual({ taskSupport: "optional" });
    expect(named.cad_build.annotations.readOnlyHint).toBe(false);
    expect(named.cad_delete.annotations.destructiveHint).toBe(true);
    expect(named.cad_sync._meta).toEqual({ ui: { visibility: ["app"] } });
    for (const each of tools) {
      expect(each.inputSchema.type).toBe("object");
      expect(each.outputSchema.type, each.name).toBe("object");
      if (each.name !== "cad_build") expect(each.execution, each.name).toBeUndefined();
    }
  });
});

describe("the verb tools", () => {
  it("run their command on the account's machine and answer its JSON", async () => {
    const { ada, token } = await withModel();
    await machine(ada).plan({ report: read({ json: { parts: 3 } }) });
    const inspected = await tool(token, "cad_inspect", { source: "parts/bracket.xbf", ref: "#p1" });
    expect(inspected.structuredContent).toEqual({ parts: 3 });
    expect(JSON.parse(text(inspected))).toEqual({ parts: 3 });
    expect(inspected.isError).toBeUndefined();
    const [sent] = await machine(ada).requests();
    expect(sent.request.argv).toEqual(["inspect", "parts/bracket.xbf", "#p1", "--json"]);

    await machine(ada).plan({ report: read({ json: { ok: true, findings: [] } }) });
    expect((await tool(token, "cad_dfm", { source: "parts/bracket.xbf", process: "cnc" })).structuredContent)
      .toEqual({ ok: true, findings: [] });
  });

  it("answer a snapshot's pictures as images beside its report", async () => {
    const { ada, token } = await withModel();
    await machine(ada).plan({ report: read({ json: { ok: true, images: 1 } }), files: { "bracket.png": "PNG bytes" } });
    const snapped = await tool(token, "cad_snapshot", { source: "parts/bracket.xbf", width: 640 });
    expect(snapped.structuredContent).toEqual({ report: { ok: true, images: 1 } });
    expect(snapped.content).toEqual([{ type: "text", text: JSON.stringify({ ok: true, images: 1 }) },
                                     { type: "image", data: btoa("PNG bytes"), mimeType: "image/png" }]);
  });

  it("answer an export's link, on the service's origin, as a link too", async () => {
    const { ada, token } = await withModel();
    await machine(ada).plan({ report: read({ stderr: "exported 1 part\n" }), files: { "bracket.step": "ISO-10303-21;" } });
    const exported = await tool(token, "cad_export", { source: "parts/bracket.xbf", format: "step" });
    const { download } = exported.structuredContent!;
    expect(download).toMatchObject({ name: "bracket.step", format: "step", bytes: 13 });
    expect(download.url).toMatch(new RegExp(`^${ORIGIN}/x/`));
    expect(exported.content[1]).toMatchObject({ type: "resource_link", uri: download.url, name: "bracket.step" });
    const url = new URL(download.url);
    expect(await (await call(`${url.pathname}${url.search}`)).text()).toBe("ISO-10303-21;");
  });

  it("answer a refusal as an error, with its word, its hint and its reason", async () => {
    const { ada, token } = await withModel();
    await machine(ada).plan(
      { report: read({ exit: 2, json: { ok: false, reason: "not_found", error: "no part #p9" } }) },
      { report: read({ exit: null, json: null, error: { reason: "timeout", message: "the read ran past its 300 s" } }) },
    );
    expect(refusedAs(await tool(token, "cad_inspect", { source: "parts/bracket.xbf", ref: "#p9" }), "not_found").hint)
      .toBe("no part #p9");
    refusedAs(await tool(token, "cad_inspect", { source: "parts/bracket.xbf" }), "failed", "timeout");
    refusedAs(await tool(token, "cad_inspect", { source: "parts/other.xbf" }), "not_found");
    refusedAs(await tool(token, "cad_inspect", { source: "parts/bracket.xbf", colour: "red" }), "bad_request");
    refusedAs(await tool(token, "cad_export", { source: "parts/bracket.xbf" }), "bad_request");
  });

  it("need the read scope alone", async () => {
    const { ada, token } = await withModel(["cad:read"]);
    await machine(ada).plan({ report: read({ json: { parts: 1 } }) });
    expect((await tool(token, "cad_inspect", { source: "parts/bracket.xbf" })).structuredContent).toEqual({ parts: 1 });
  });
});

describe("the account's files", () => {
  it("are listed by name, a page at a time, of a prefix and a kind", async () => {
    const { ada, token } = await withModel();
    await pushed(ada, "bracket.py", [["bracket.py", "print()"]]);
    const share = await (await call("/v1/shares", { method: "POST", as: ada, body: { source: "parts/bracket.xbf" } }))
      .json<{ link: string; revision: number }>();
    const all = await tool(token, "cad_list");
    expect(all.structuredContent!.files.map((file: { name: string }) => file.name)).toEqual(["bracket.py", "parts/bracket.xbf"]);
    expect(all.structuredContent!.files[1].link).toMatch(new RegExp(`^${ORIGIN}/p/`));
    // Each named by its path and its link, a module by its path alone: no bare id.
    expect(all.structuredContent!.files.filter((file: object) => "id" in file)).toEqual([]);
    // Its share by its link too: never the share's id.
    expect(all.structuredContent!.files[1].share).toEqual({ link: share.link, revision: share.revision });
    expect((await tool(token, "cad_list", { prefix: "parts/" })).structuredContent!.files.length).toBe(1);
    expect((await tool(token, "cad_list", { kind: "py" })).structuredContent!.files[0].name).toBe("bracket.py");
    refusedAs(await tool(token, "cad_list", { kind: "txt" }), "bad_request");
    refusedAs(await tool(token, "cad_list", { cursor: "%%%" }), "bad_request");
  });

  it("are deleted by path or link, with their share, by a token that may build; a bare id names none", async () => {
    const { ada, id, token } = await withModel();
    await call("/v1/shares", { method: "POST", as: ada, body: { source: "parts/bracket.xbf" } });
    const bare = await tool(token, "cad_delete", { source: id });
    refusedAs(bare, "not_found");
    expect(text(bare)).toContain("name it by its path in your account (parts/bracket.xbf) or a link");
    expect((await tool(token, "cad_delete", { source: `${ORIGIN}/p/${id}` })).structuredContent)
      .toEqual({ deleted: "parts/bracket.xbf", shares: 1 });
    refusedAs(await tool(token, "cad_delete", { source: "parts/bracket.xbf" }), "not_found");
    await pushed(ada, "a.step", [["a.step", "step"]]);
    expect((await tool(token, "cad_delete", { source: "a.step" })).structuredContent).toEqual({ deleted: "a.step", shares: 0 });
    refusedAs(await tool(token, "cad_delete", {}), "bad_request");
  });
});

describe("a file uploaded", () => {
  it("is put in the account from the call, as text or base64, and answers its entry; a name taken gets its next revision", async () => {
    const ada = await fresh();
    const token = await tokenOf(ada);
    const step = "ISO-10303-21;\nHEADER;\nENDSEC;\n".repeat(200);
    const first = await tool(token, "cad_upload", { name: "fixtures/motor.step", text: step });
    expect(first.isError).toBeUndefined();
    const entry = first.structuredContent!;
    const id = (await (await call("/v1/files?prefix=fixtures/", { as: ada })).json<{ files: { id: string }[] }>()).files[0].id;
    // Named by its path and its link: never by a bare id.
    expect(entry).not.toHaveProperty("id");
    expect(entry).toMatchObject({ name: "fixtures/motor.step", kind: "step", bytes: step.length, revision: 1,
                                  link: `${ORIGIN}/p/${id}`, share: null });
    expect(text(first)).toBe(`fixtures/motor.step is in your account, revision 1: ${ORIGIN}/p/${id} (your own document: `
      + "only you, signed in)");
    expect(new TextDecoder().decode(await bytesOf(await call("/v1/files/fixtures/motor.step/content", { as: ada })))).toBe(step);
    expect((await tool(token, "cad_upload", { name: "fixtures/motor.step", text: "ISO" })).structuredContent)
      .toMatchObject({ link: entry.link, revision: 2, bytes: 3 });

    const mesh = new Uint8Array(60_000);
    crypto.getRandomValues(mesh);
    const content = btoa(String.fromCharCode(...mesh));
    const stl = (await tool(token, "cad_upload", { name: "parts/mesh.stl", content })).structuredContent!;
    expect(stl).toMatchObject({ kind: "stl", bytes: mesh.byteLength, revision: 1 });
    expect(await bytesOf(await call("/v1/files/parts/mesh.stl/content", { as: ada }))).toEqual(mesh);

    // The most a call carries, as base64: within the most one message carries.
    const largest = new Uint8Array(INLINE_BYTES);
    for (let at = 0; at < largest.byteLength; at += 65536) crypto.getRandomValues(largest.subarray(at, at + 65536));
    let binary = "";
    for (let at = 0; at < largest.byteLength; at += 0x8000) binary += String.fromCharCode(...largest.subarray(at, at + 0x8000));
    const big = await tool(token, "cad_upload", { name: "parts/largest.stl", content: btoa(binary) });
    expect(big.isError, JSON.stringify(big)).toBeUndefined();
    expect(big.structuredContent).toMatchObject({ kind: "stl", bytes: INLINE_BYTES, revision: 1 });

    // A module is a file too, with no page: its answer says to build it.
    const module = await tool(token, "cad_upload", { name: "bracket.py", text: "print('bracket')" });
    expect(module.structuredContent).toMatchObject({ name: "bracket.py", kind: "py", link: null });
    expect(text(module)).toBe("bracket.py is in your account, revision 1: build it with cad_build.");
  });

  it("answers an upload link where no bytes come, whose PUT answers the same", async () => {
    const ada = await fresh();
    const linked = await tool(await tokenOf(ada), "cad_upload", { name: "big.glb" });
    const { upload: given } = linked.structuredContent!;
    expect(linked.structuredContent).toEqual({ name: "big.glb", upload: { url: expect.stringMatching(
      new RegExp(`^${ORIGIN}/v1/uploads/[A-Za-z0-9_-]{43}$`)), expires: expect.any(String), max_bytes: 268435456 } });
    expect(text(linked)).toContain(`curl -T FILE '${given.url}'`);
    const answer = await call(new URL(given.url).pathname, { method: "PUT", body: "glTF" });
    expect(answer.status).toBe(201);
    expect(await answer.json()).toMatchObject({ name: "big.glb", kind: "glb", bytes: 4, revision: 1 });
  });

  it("refuses a name, a body or a size a push would not take, and a token that may not build", async () => {
    const ada = await fresh();
    const token = await tokenOf(ada);
    refusedAs(await tool(token, "cad_upload", { name: "notes.txt", text: "hi" }), "bad_request");
    refusedAs(await tool(token, "cad_upload", { name: "../a.step", text: "hi" }), "bad_request");
    refusedAs(await tool(token, "cad_upload", { name: "a.step", text: "hi", content: "aGk=" }), "bad_request");
    refusedAs(await tool(token, "cad_upload", { name: "a.step", content: "not base64!" }), "bad_request");
    refusedAs(await tool(token, "cad_upload", { text: "hi" }), "bad_request");
    expect(refusedAs(await tool(token, "cad_upload", { name: "a.step", text: "a".repeat(INLINE_BYTES + 1) }), "too_large").hint)
      .toContain("upload link");
    // Base64 of one byte past the most, whose encoded length a check of the string alone lets through.
    const over = btoa(String.fromCharCode(...new Uint8Array(3)).repeat(Math.ceil((INLINE_BYTES + 1) / 3)).slice(0, INLINE_BYTES + 1));
    expect(refusedAs(await tool(token, "cad_upload", { name: "a.step", content: over }), "too_large").hint).toContain("upload link");
    expect((await tool(token, "cad_list")).structuredContent!.files).toEqual([]);
    const reader = await post(await tokenOf(ada, ["cad:read"]), { jsonrpc: "2.0", id: 1, method: "tools/call",
      params: { name: "cad_upload", arguments: { name: "a.step", text: "hi" } } });
    expect(reader.status).toBe(403);
    expect(reader.headers.get("WWW-Authenticate")).toContain('error="insufficient_scope"');
  });
});

describe("a share cloned", () => {
  it("is copied into the caller's account, its modules' text answered", async () => {
    const ada = await fresh();
    const { packs, files } = await packed([["bracket.xbf", "the bracket's model"]],
                                          [["bracket.py", "print('bracket')"], ["plate.step", "plate"]]);
    await upload(ada, packs);
    const source = { "bracket.py": files["bracket.py"], "plate.step": files["plate.step"] };
    expect((await commit(ada, "parts/bracket.xbf", manifestOf({ "bracket.xbf": files["bracket.xbf"] }, { source }))).status).toBe(201);
    const share = await (await call("/v1/shares", { method: "POST", as: ada, body: { source: "parts/bracket.xbf" } }))
      .json<{ link: string }>();

    const token = await tokenOf(await fresh());
    const cloned = await tool(token, "cad_clone", { link: share.link });
    expect(cloned.structuredContent).toMatchObject({ folder: "bracket", left_out: [],
      modules: [{ name: "bracket/bracket.py", code: "print('bracket')" }] });
    expect(cloned.structuredContent!.files.map((file: { name: string }) => file.name))
      .toEqual(["bracket/bracket.xbf", "bracket/bracket.py", "bracket/plate.step"]);
    refusedAs(await tool(token, "cad_clone", { link: share.link }), "conflict");
    expect((await tool(token, "cad_clone", { link: share.link, folder: "again" })).structuredContent!.folder).toBe("again");
  });
});

describe("a document shown", () => {
  it("opens at its link: the caller's own at its page, a share at its own", async () => {
    const { ada, id, token } = await withModel();
    const opened = await tool(token, "cad_open", { source: "parts/bracket.xbf" });
    expect(opened.structuredContent).toEqual({ link: `${ORIGIN}/p/${id}`, name: "parts/bracket.xbf",
                                               launch: expect.objectContaining({ model: `${ORIGIN}/p/${id}`, kind: "document" }) });
    expect(text(opened)).toContain(`give the person its link: ${ORIGIN}/p/${id} (your own document: only you, signed in)`);
    const share = await (await call("/v1/shares", { method: "POST", as: ada, body: { source: id } })).json<{ id: string; link: string }>();
    const other = await tokenOf(await fresh(), ["cad:read"]);
    expect((await tool(other, "cad_open", { source: share.link })).structuredContent)
      .toMatchObject({ link: share.link, name: "bracket.xbf", launch: expect.objectContaining({ kind: "share" }) });
    // Another account's document's link answers as a link of nothing does, naming neither.
    const hers = await tool(other, "cad_open", { source: `${ORIGIN}/p/${id}` });
    refusedAs(hers, "not_found");
    expect(text(hers)).toContain("No share has this link, and no document of yours.");
    // A bare id is no path and no link: refused as any other word, saying how a document is named.
    const bare = await tool(token, "cad_open", { source: id });
    refusedAs(bare, "not_found");
    expect(text(bare)).toContain("name it by its path in your account (parts/bracket.xbf) or a link");
    await pushed(ada, "bracket.py", [["bracket.py", "print()"]]);
    refusedAs(await tool(token, "cad_open", { source: "bracket.py" }), "bad_request");
  });

  it("switches the view heard from last, which takes it at its next sync; with none open, answers the link", async () => {
    const { ada, id, token } = await withModel();
    const alone = await tool(token, "cad_show", { source: "parts/bracket.xbf" });
    expect(alone.structuredContent).toEqual({ shown: false, link: `${ORIGIN}/p/${id}` });
    expect(text(alone)).toContain("no view is open: call cad_open once");

    expect((await tool(token, "cad_sync", { view: "one", watch: [id] })).structuredContent)
      .toEqual({ show: null, revisions: { [id]: 1 } });
    await tool(token, "cad_sync", { view: "two" });
    expect((await tool(token, "cad_show", { source: "parts/bracket.xbf" })).structuredContent).toEqual({ shown: true, view: "two" });
    expect((await tool(token, "cad_show", { source: "parts/bracket.xbf", view: "one" })).structuredContent)
      .toEqual({ shown: true, view: "one" });
    const shown = { document: id, name: "parts/bracket.xbf", link: `${ORIGIN}/p/${id}`, kind: "document" };
    expect((await tool(token, "cad_sync", { view: "two" })).structuredContent!.show).toEqual(shown);
    expect((await tool(token, "cad_sync", { view: "two" })).structuredContent!.show).toBeNull();
    expect((await tool(token, "cad_sync", { view: "one" })).structuredContent!.show).toEqual(shown);
    // Another account's views are its own; a view not heard from in a minute is gone.
    expect((await tool(await tokenOf(ada), "cad_show", { source: `${ORIGIN}/p/${id}` })).structuredContent!.shown).toBe(true);
    const other = await withModel();
    expect((await tool(other.token, "cad_show", { source: "parts/bracket.xbf" })).structuredContent!.shown).toBe(false);
    const now = Date.now();
    timing.now = () => now + (VIEW_SECONDS + 1) * 1000;
    try {
      expect((await tool(token, "cad_show", { source: "parts/bracket.xbf" })).structuredContent!.shown).toBe(false);
    } finally {
      resetTiming();
    }
    refusedAs(await tool(token, "cad_sync", { view: "no spaces" }), "bad_request");
    refusedAs(await tool(token, "cad_sync", { view: "one", watch: ["parts/bracket.xbf"] }), "bad_request");
  });
});
