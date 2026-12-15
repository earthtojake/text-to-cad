import { mkdtemp, readFile, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, expect, test, vi } from "vitest";
import { fetchJson } from "../src/http.js";
import { fixtureFetch } from "../src/testing/replay.js";

const dir = () => mkdtemp(join(tmpdir(), "fab-fixture-"));
const exchange = (url: string, status: number, body: string) => ({ request: { method: "GET", url }, response: { status, headers: {}, body } });

afterEach(() => vi.unstubAllGlobals());

test("replays recorded exchanges in order and fails on anything else", async () => {
  const path = join(await dir(), "f.json");
  await writeFile(path, JSON.stringify({ recorded: "2026-01-01", exchanges: [exchange("https://v.test/a", 200, '{"ok":true}')] }));

  const http = await fixtureFetch(path, { mode: "replay" });
  const ctx = { env: {}, fetch: http.fetch, signal: AbortSignal.timeout(1000) };
  expect(await fetchJson(ctx, "https://v.test/a")).toEqual({ ok: true });
  await http.done();
  await expect(http.fetch("https://v.test/b")).rejects.toThrow(/unexpected request GET https:\/\/v.test\/b/);

  const unused = await fixtureFetch(path, { mode: "replay" });
  await expect(unused.done()).rejects.toThrow(/never requested/);
});

test("maps HTTP failures to vendor error codes", async () => {
  const path = join(await dir(), "f.json");
  const exchanges = [exchange("https://v.test/a", 401, "bad key"), exchange("https://v.test/a", 429, ""), exchange("https://v.test/a", 200, "<html>")];
  await writeFile(path, JSON.stringify({ recorded: "2026-01-01", exchanges }));
  const http = await fixtureFetch(path, { mode: "replay" });
  const ctx = { env: {}, fetch: http.fetch, signal: AbortSignal.timeout(1000) };
  await expect(fetchJson(ctx, "https://v.test/a")).rejects.toMatchObject({ code: "auth", message: "v.test answered 401: bad key" });
  await expect(fetchJson(ctx, "https://v.test/a")).rejects.toMatchObject({ code: "rate-limited" });
  await expect(fetchJson(ctx, "https://v.test/a")).rejects.toMatchObject({ code: "vendor-failure" });
});

test("records without request headers and with secrets scrubbed", async () => {
  vi.stubGlobal("fetch", async () => new Response('{"token":"hunter2-secret"}', { headers: { "content-type": "application/json" } }));
  const path = join(await dir(), "nested", "f.json");
  const http = await fixtureFetch(path, { mode: "record", secrets: ["hunter2-secret", undefined] });
  await http.fetch("https://v.test/a?key=hunter2-secret", { method: "post", headers: { authorization: "Bearer hunter2-secret" }, body: "k=hunter2-secret" });
  await http.done();

  const written = await readFile(path, "utf8");
  expect(written).not.toContain("hunter2");
  expect(written).not.toContain("authorization");
  expect(JSON.parse(written).exchanges[0].request).toEqual({ method: "POST", url: "https://v.test/a?key=REDACTED", body: "k=REDACTED" });
});
