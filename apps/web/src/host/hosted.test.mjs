import assert from "node:assert/strict";
import test from "node:test";
import { hostedApiUrl, hostedFilesUrl, hostedLink, hostedPromptSubject, hostedService, readHostedPage, SHARE_GONE, SIGNED_OUT, signinUrl } from "./hosted.js";

const ID = "AbCdEfGhIjKlMnOpQrSt_-";
const PACK = "d61037e21c7e5fc5318069739439f61ccea49f6b11a1dad1ecf15cb0d831e680";
const ORIGIN = "https://cad.example";
const DOCUMENT = { kind: "document", id: ID };
const SHARE = { kind: "share", id: ID };

/** A stand-in for the service: what it was asked, and the answer it gives. */
function service(status, body = null, headers = {}) {
  const asked = [];
  const fetch = async (url, init = {}) => {
    asked.push({ url, ...init });
    return new Response(body, { status, headers: { ...(body && typeof body === "string" ? { "content-type": "application/json" } : {}), ...headers } });
  };
  return { fetch, asked };
}

test("a hosted page's links: its own, its API, its files' zip, and the sign-in that comes back to it", () => {
  assert.equal(hostedLink(DOCUMENT, ORIGIN), `${ORIGIN}/p/${ID}`);
  assert.equal(hostedLink(SHARE, ORIGIN), `${ORIGIN}/p/${ID}`);
  assert.equal(hostedApiUrl(DOCUMENT, ORIGIN), `${ORIGIN}/v1/documents/${ID}`);
  assert.equal(hostedApiUrl(SHARE, ORIGIN), `${ORIGIN}/v1/shares/${ID}`);
  assert.equal(hostedFilesUrl(DOCUMENT, ORIGIN), `${ORIGIN}/v1/documents/${ID}/zip`);
  assert.equal(hostedFilesUrl(SHARE, ORIGIN), `${ORIGIN}/p/${ID}.zip`);
  assert.equal(signinUrl(DOCUMENT, ORIGIN), `${ORIGIN}/signin?next=%2Fp%2F${ID}`);
  // A prompt names the model by the page's link, which cad clone takes.
  assert.deepEqual(hostedPromptSubject(SHARE, ORIGIN), { resource: { kind: "url", url: `${ORIGIN}/p/${ID}` } });
  assert.deepEqual(hostedPromptSubject(DOCUMENT, "http://127.0.0.1:8787"), { resource: { kind: "url", url: `http://127.0.0.1:8787/p/${ID}` } });
});

test("a hosted page is the service's by its mark: an engine's page of a document at the same path is none", () => {
  /** A page's head as the service writes it, with the mark of `kind` (none: no mark, as an engine serves its page). */
  const head = kind => ({ querySelector: selector => (kind && selector === 'meta[name="cad-page"]' ? { getAttribute: () => kind } : null) });
  const at = path => ({ href: `${ORIGIN}${path}` });
  // One path, /p/<id>: the mark says whether it is a share or the account's own document.
  assert.deepEqual(readHostedPage(at(`/p/${ID}`), head("share")), SHARE);
  assert.deepEqual(readHostedPage(at(`/p/${ID}?from=mail#x`), head("document")), DOCUMENT);
  // An engine's page of a document, /p/<id>, has no mark, whatever its id's form: it is the engine's.
  const ENGINE_ID = "6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab";
  assert.equal(readHostedPage({ href: `http://127.0.0.1:8765/p/${ENGINE_ID}?token=1.mac` }, head(null)), null);
  assert.equal(readHostedPage(at(`/p/${ID}`), head(null)), null);
  // The home's mark, or a marked page at another path, is no such page either.
  assert.equal(readHostedPage(at(`/d/${ID}`), head("document")), null);
  assert.equal(readHostedPage(at(`/p/${ID}`), head("home")), null);
  assert.equal(readHostedPage(at("/home"), head("home")), null);
});

test("a document's manifest is read with the session's cookie, never cached, with the revision held, and 304 is no news", async () => {
  const found = service(200, new Uint8Array([1, 2, 3]), { ETag: '"4"', "Cad-Revision": "4" });
  const read = await hostedService(DOCUMENT, { fetch: found.fetch, origin: ORIGIN }).manifest();
  assert.deepEqual([read.revision, [...new Uint8Array(read.manifest)]], ["4", [1, 2, 3]]);
  const [first] = found.asked;
  assert.deepEqual([first.url, first.cache, first.credentials, first.referrerPolicy, first.headers],
    [`${ORIGIN}/v1/documents/${ID}/manifest`, "no-store", "same-origin", "no-referrer", undefined]);
  const held = service(304, null, { ETag: '"4"' });
  const controller = new AbortController();
  assert.equal(await hostedService(DOCUMENT, { fetch: held.fetch, origin: ORIGIN }).manifest({ revision: "4", signal: controller.signal }), null);
  assert.deepEqual(held.asked[0].headers, { "If-None-Match": '"4"' });
  assert.equal(held.asked[0].signal, controller.signal);
  // The revision is the ETag's where no Cad-Revision is said; an answer naming none is refused.
  const tagged = service(200, "{}", { ETag: '"7"' });
  assert.equal((await hostedService(DOCUMENT, { fetch: tagged.fetch, origin: ORIGIN }).manifest()).revision, "7");
  await assert.rejects(hostedService(DOCUMENT, { fetch: service(200, "{}").fetch, origin: ORIGIN }).manifest(), /named no revision/);
});

test("a share's reads carry no cookie; a 404 is gone, a document's 401 is signed out, any other refusal keeps its status", async () => {
  const found = service(200, "{}", { "Cad-Revision": "2" });
  await hostedService(SHARE, { fetch: found.fetch, origin: ORIGIN }).manifest();
  assert.deepEqual([found.asked[0].url, found.asked[0].credentials], [`${ORIGIN}/v1/shares/${ID}`, "omit"]);
  for (const address of [DOCUMENT, SHARE]) {
    await assert.rejects(hostedService(address, { fetch: service(404).fetch, origin: ORIGIN }).manifest(),
      error => error.code === SHARE_GONE && error.status === 404);
  }
  await assert.rejects(hostedService(DOCUMENT, { fetch: service(401).fetch, origin: ORIGIN }).manifest(), error => error.code === SIGNED_OUT);
  await assert.rejects(hostedService(SHARE, { fetch: service(429, JSON.stringify({ error: "rate_limited", hint: "Wait a minute." })).fetch, origin: ORIGIN }).manifest(),
    error => error.status === 429 && error.code === undefined && /429 to the shared model's request: Wait a minute/.test(error.message));
});

test("a pack is read beside its manifest, as the browser's cache keeps it, with the same credentials", async () => {
  for (const [address, url, credentials] of [[DOCUMENT, `${ORIGIN}/v1/documents/${ID}/packs/${PACK}`, "same-origin"],
    [SHARE, `${ORIGIN}/v1/shares/${ID}/packs/${PACK}`, "omit"]]) {
    const found = service(200, new Uint8Array([4, 5]));
    assert.deepEqual([...new Uint8Array(await hostedService(address, { fetch: found.fetch, origin: ORIGIN }).pack(PACK))], [4, 5]);
    assert.deepEqual([found.asked[0].url, found.asked[0].cache, found.asked[0].credentials], [url, undefined, credentials]);
  }
  await assert.rejects(hostedService(SHARE, { fetch: service(404, JSON.stringify({ error: "not_found", hint: "No such pack." })).fetch, origin: ORIGIN }).pack(PACK),
    error => error.status === 404 && error.code === undefined && /No such pack/.test(error.message));
});

test("a revision's pieces are read from its own route, one read of many names, with the same credentials, and never written", async () => {
  const PRODUCER = "ab".repeat(32);
  for (const [address, route, credentials] of [[DOCUMENT, `${ORIGIN}/v1/documents/${ID}/pieces`, "same-origin"],
    [SHARE, `${ORIGIN}/v1/shares/${ID}/pieces`, "omit"]]) {
    // One piece held, one not: four bytes of its length, then its bytes; none's 0xFFFFFFFF.
    const found = service(200, new Uint8Array([2, 0, 0, 0, 9, 9, 0xff, 0xff, 0xff, 0xff]));
    const store = hostedService(address, { fetch: found.fetch, origin: ORIGIN }).derived("3");
    assert.equal(store.name, "service");
    assert.equal(store.write, undefined);
    const read = await store.read(PRODUCER, "mesh", ["k1@T", "k 2@T"]);
    assert.deepEqual(read.map((piece) => piece && [...new Uint8Array(piece)]), [[9, 9], undefined]);
    const [asked] = found.asked;
    assert.equal(asked.url, `${route}?revision=3&producer=${PRODUCER}&kind=mesh&id=k1%40T&id=k%202%40T`);
    assert.deepEqual([asked.method, asked.credentials, asked.referrerPolicy, asked.cache], ["GET", credentials, "no-referrer", "no-store"]);
  }
  // A revision with none (404), or a page of another release (409): nothing more is asked of it.
  const none = service(404, JSON.stringify({ error: "not_found", hint: "This revision has no pieces." }));
  const store = hostedService(DOCUMENT, { fetch: none.fetch, origin: ORIGIN }).derived("1");
  assert.deepEqual(await store.read(PRODUCER_OF_NONE, "mesh", ["k1@T"]), [undefined]);
  assert.deepEqual(await store.read(PRODUCER_OF_NONE, "mesh", ["k2@T"]), [undefined]);
  assert.equal(none.asked.length, 1);
});

const PRODUCER_OF_NONE = "cd".repeat(32);
