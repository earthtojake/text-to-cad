import assert from "node:assert/strict";
import test from "node:test";
import { fetchViewer, isEngineRefused, isEngineUnreachable, requestViewerJson } from "./request.js";

const url = "/api/artifact?file=part.step";

test("transport failure retains context and never claims compilation failed", async (t) => {
  t.mock.method(globalThis, "fetch", async () => { throw new TypeError("Failed to fetch"); });
  await assert.rejects(requestViewerJson(url, { method: "POST" }, "preparing display assets"), (error) => {
    assert.deepEqual(error.failure, {
      kind: "network", url, method: "POST", operation: "preparing display assets", detail: "Failed to fetch"
    });
    assert.equal(error.cause.name, "TypeError");
    return true;
  });
});

test("HTTP failures preserve response status and structured server diagnostics", async (t) => {
  t.mock.method(globalThis, "fetch", async () => Response.json({ error: { message: "Worker unavailable" } }, { status: 503 }));
  await assert.rejects(requestViewerJson(url, {}, "checking display assets"), (error) => {
    assert.equal(error.failure.kind, "http");
    assert.equal(error.failure.status, 503);
    assert.equal(error.failure.detail, "Worker unavailable");
    // The answer rides along: the API's `hint`, a missing document's `state`.
    assert.deepEqual(error.failure.payload, { error: { message: "Worker unavailable" } });
    return true;
  });
});

test("only an explicit failed build response is classified as compilation", async (t) => {
  t.mock.method(globalThis, "fetch", async () => Response.json({ state: "failed", error: "Unsupported surface" }, { status: 500 }));
  await assert.rejects(requestViewerJson(url, { method: "POST" }, "preparing display assets"), (error) => {
    assert.equal(error.failure.kind, "compile");
    assert.equal(error.failure.detail, "Unsupported surface");
    return true;
  });
});

test("HTML/error bodies and malformed success JSON report response failures", async (t) => {
  const mock = t.mock.method(globalThis, "fetch", async () => new Response("<html>Not found</html>", { status: 404 }));
  await assert.rejects(requestViewerJson(url, {}, "checking display assets"), (error) => {
    assert.equal(error.failure.kind, "http");
    assert.equal(error.failure.status, 404);
    return true;
  });
  mock.mock.mockImplementation(async () => new Response("{broken"));
  await assert.rejects(requestViewerJson(url, {}, "checking display assets"), (error) => {
    assert.equal(error.failure.kind, "response");
    assert.match(error.message, /unreadable JSON/);
    return true;
  });
});

test("cancellation stays cancellation, including during response decoding", async (t) => {
  const abort = new DOMException("Cancelled", "AbortError");
  const mock = t.mock.method(globalThis, "fetch", async () => { throw abort; });
  await assert.rejects(requestViewerJson(url, {}, "checking display assets"), (error) => error === abort);
  mock.mock.mockImplementation(async () => ({ ok: true, json: async () => { throw abort; } }));
  await assert.rejects(requestViewerJson(url, {}, "checking display assets"), (error) => error === abort);
});

test("a bounded GET reports timeout context but the same bound never aborts a POST", async (t) => {
  const mock = t.mock.method(globalThis, "fetch", async (_requestUrl, options) => new Promise((resolve, reject) => {
    options.signal.addEventListener("abort", () => reject(options.signal.reason), { once: true });
  }));
  await assert.rejects(
    requestViewerJson(url, { method: "GET" }, "checking display assets", { timeoutMs: 5 }),
    (error) => error.failure.kind === "timeout" && error.failure.method === "GET"
  );
  mock.mock.mockImplementation(async () => Response.json({ ok: true }));
  assert.deepEqual(
    await requestViewerJson(url, { method: "POST" }, "preparing display assets", { timeoutMs: 5 }),
    { ok: true }
  );
});

test("a bounded GET is bounded by the server's silence: a long answer that keeps arriving is read, one that stops fails", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const settle = () => new Promise((resolve) => setImmediate(resolve));
  let source;
  // A body arriving a part at a time, which the request's signal ends, as fetch's own does.
  t.mock.method(globalThis, "fetch", async (_requestUrl, { signal }) => new Response(new ReadableStream({
    start(controller) {
      source = controller;
      signal.addEventListener("abort", () => controller.error(signal.reason), { once: true });
    }
  })));
  const encoder = new TextEncoder();
  const read = requestViewerJson(url, {}, "drawing", { timeoutMs: 10_000 });
  await settle();
  for (const part of ['{"primitives":', '[1,2,', '3]}']) {
    t.mock.timers.tick(9_000);
    source.enqueue(encoder.encode(part));
    await settle();
  }
  t.mock.timers.tick(9_000);
  source.close();
  assert.deepEqual(await read, { primitives: [1, 2, 3] });

  const stalled = requestViewerJson(url, {}, "drawing", { timeoutMs: 10_000 });
  await settle();
  source.enqueue(encoder.encode('{"primitives":'));
  await settle();
  t.mock.timers.tick(10_000);
  await assert.rejects(stalled, (error) => {
    assert.equal(error.failure.kind, "timeout");
    assert.match(error.failure.detail, /stopped sending its answer for 10 seconds/);
    return true;
  });
});

test("a backend unreachable is nothing answering; one that refuses this page's token is told apart", async () => {
  const failed = (reply) => requestViewerJson(url, {}, "catalog", { fetch: reply }).catch((error) => error);
  const nothing = await failed(async () => { throw new TypeError("Failed to fetch"); });
  const refused = await failed(async () => new Response(JSON.stringify({ error: "engine token required" }), { status: 403 }));
  assert.deepEqual([isEngineUnreachable(nothing), isEngineRefused(nothing)], [true, false]);
  // An answer, even a refusal of the page's token, is no backend away: the link is what no longer works.
  assert.deepEqual([isEngineUnreachable(refused), isEngineRefused(refused)], [false, true]);
  const other = await failed(async () => new Response(JSON.stringify({ error: "Host is not a local name" }), { status: 403 }));
  assert.deepEqual([isEngineUnreachable(other), isEngineRefused(other)], [false, false]);
  assert.equal(isEngineUnreachable(new Error("Failed to fetch")), false);
  // A request sent as it is (`fetchViewer`: a computer action's POST) fails the same way where nothing answers.
  const sent = await fetchViewer(async () => { throw new TypeError("Failed to fetch"); }, url, { method: "POST" }, "reveal").catch((error) => error);
  assert.deepEqual([isEngineUnreachable(sent), sent.failure.operation, sent.failure.method], [true, "reveal", "POST"]);
});
