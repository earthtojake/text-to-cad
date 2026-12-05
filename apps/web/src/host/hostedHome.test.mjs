import assert from "node:assert/strict";
import test from "node:test";
import { HOME_PATH, homeRowOf, hostedChanges, hostedWorkspace, isHostedHome, readAccount, signinFor, signOut } from "./hostedHome.js";
import { SIGNED_OUT } from "./hosted.js";

const ORIGIN = "https://cad.example";
const ENTRY = { id: "AbCdEfGhIjKlMnOpQrSt_-", name: "parts/bracket.step", kind: "step", revision: 3, bytes: 2048,
  updated: "2026-03-01T00:00:00Z", link: `${ORIGIN}/d/AbCdEfGhIjKlMnOpQrSt_-`, share: null };
const SHARED = { ...ENTRY, id: "ZyXwVuTsRqPoNmLkJiHg_-", name: "lid.stl", kind: "stl", revision: 1,
  share: { id: "SHARE0000000000000000_", link: `${ORIGIN}/s/SHARE0000000000000000_` } };

/** A stand-in for the service: what it was asked, and its answers in turn (the last one again after). */
function service(...answers) {
  const asked = [];
  const fetch = async (url, init = {}) => {
    asked.push({ url, ...init });
    const answer = answers.length > 1 ? answers.shift() : answers[0];
    const { status = 200, body = null, redirected = false, url: at = url } = answer;
    const response = new Response(body === null ? null : JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
    Object.defineProperty(response, "redirected", { value: redirected });
    Object.defineProperty(response, "url", { value: at });
    return response;
  };
  return { fetch, asked };
}

/** A page whose visibility the test turns. */
function page(visible = true) {
  const listeners = new Set();
  return {
    visible: () => visible,
    onChange(listener) { listeners.add(listener); return () => listeners.delete(listener); },
    turn(next) { visible = next; for (const listener of listeners) listener(); },
    listeners,
  };
}

test("the home is its own page, marked as the service serves it; signing in comes back to it", () => {
  const marked = { querySelector: selector => (selector === 'meta[name="cad-page"][content="home"]' ? {} : null) };
  const unmarked = { querySelector: () => null };
  assert.equal(isHostedHome({ pathname: HOME_PATH }, marked), true);
  // An engine's page at the same path, or the mark on another, is not it.
  assert.equal(isHostedHome({ pathname: HOME_PATH }, unmarked), false);
  assert.equal(isHostedHome({ pathname: "/d/x" }, marked), false);
  assert.equal(signinFor(HOME_PATH, ORIGIN), `${ORIGIN}/signin?next=%2Fhome`);
});

test("a row of the home is a document by its id, named by its name's last part, with what the service keeps of it", () => {
  assert.deepEqual(homeRowOf(ENTRY), {
    id: ENTRY.id, kind: "step", name: "bracket.step", path: "parts/bracket.step", project: null, folder: false, gone: false,
    version: "3", size: 2048, updated: Date.parse("2026-03-01T00:00:00Z") / 1000, opened: null, starred: false, picture: null, parts: null,
  });
  assert.equal(homeRowOf({ ...ENTRY, bytes: undefined, updated: "nope" }).size, null);
  assert.equal(homeRowOf({ ...ENTRY, bytes: undefined, updated: "nope" }).updated, null);
});

test("the home reads the account's documents with the session's cookie alone, flat, in the service's order", async () => {
  const { fetch, asked } = service({ body: { documents: [SHARED, ENTRY], next: "more" } });
  const workspace = hostedWorkspace({ fetch, origin: ORIGIN, visibility: page() });
  const read = await workspace.home("recents");
  assert.deepEqual(read.rows.map(row => row.id), [SHARED.id, ENTRY.id]);
  assert.equal(read.truncated, true);
  assert.deepEqual(read.projects, []);
  assert.equal(typeof read.revision, "string");
  assert.equal(asked[0].url, `${ORIGIN}/v1/documents`);
  assert.equal(asked[0].credentials, "same-origin");
  assert.equal(asked[0].method, undefined);
  assert.equal(asked[0].headers, undefined);
  // The service's own entry of each, its share among it.
  assert.deepEqual(workspace.entry(SHARED.id).share, SHARED.share);
  assert.equal(workspace.entry("none"), null);
  // A search of it narrows it by every word, and has no revision.
  const found = await workspace.home("recents", { q: "parts BRACK" });
  assert.deepEqual(found.rows.map(row => row.id), [ENTRY.id]);
  assert.equal(found.revision, null);
  // No other place has anything, and none is read.
  const before = asked.length;
  for (const place of ["starred", "projects", "project/x"]) assert.deepEqual((await workspace.home(place)).rows, []);
  assert.equal(asked.length, before);
  // Nothing of this computer is offered.
  assert.deepEqual(workspace.server.capabilities, { pick: false, pickAny: false, reveal: false, link: false, activity: false });
  assert.equal(await workspace.engine.read(), workspace.server);
  await assert.rejects(workspace.star(ENTRY.id, true));
  await assert.rejects(workspace.settings.read());
});

test("a browser signed out is told, and the read fails as signed out", async () => {
  let told = 0;
  const { fetch } = service({ status: 401, body: { error: { code: "unauthorized" } } });
  const workspace = hostedWorkspace({ fetch, origin: ORIGIN, visibility: page(), onSignedOut: () => { told += 1; } });
  await assert.rejects(workspace.home("recents"), error => error.code === SIGNED_OUT);
  assert.equal(told, 1);
  const refused = service({ status: 500, body: { error: { code: "internal", message: "Down." } } });
  await assert.rejects(hostedWorkspace({ fetch: refused.fetch, origin: ORIGIN, visibility: page() }).home("recents"), /500/);
});

test("a watch of Recents asks again while the page is seen, says a new revision, and stops", async t => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const visibility = page();
  const { fetch, asked } = service({ body: { documents: [ENTRY], next: null } }, { body: { documents: [SHARED, ENTRY], next: null } });
  const workspace = hostedWorkspace({ fetch, origin: ORIGIN, every: 1000, visibility });
  const said = [];
  assert.equal(typeof workspace.watch({ places: ["starred"] }, () => said.push("no")), "function");
  const stop = workspace.watch({ places: ["recents"] }, change => said.push(change));
  t.mock.timers.tick(1000);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(asked.length, 1);
  assert.deepEqual(said.map(change => change.place), ["recents"]);
  // A hidden page asks nothing; seen again, it asks at once.
  visibility.turn(false);
  t.mock.timers.tick(5000);
  assert.equal(asked.length, 1);
  visibility.turn(true);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(asked.length, 2);
  assert.notEqual(said[1].revision, said[0].revision);
  // The home's own change is said at once.
  workspace.changed();
  assert.match(said.at(-1).revision, /^changed\./);
  stop();
  assert.equal(visibility.listeners.size, 0);
  t.mock.timers.tick(5000);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(asked.length, 2);
});

test("the account is read for the panel's foot, its use against its plan's limits", async () => {
  const { fetch, asked } = service({ body: { name: "Ada", email: "ada@example.com", usage: { builder_seconds: 5400, stored_bytes: 1e6 },
    limits: { builder_seconds: 36000, stored_bytes: 1e9 } } });
  assert.deepEqual(await readAccount({ fetch, origin: ORIGIN }), {
    name: "Ada", email: "ada@example.com", manage: "/account",
    usage: [{ id: "time", used: 5400, limit: 36000 }, { id: "storage", used: 1e6, limit: 1e9 }],
  });
  assert.equal(asked[0].url, `${ORIGIN}/v1/account`);
  assert.equal(asked[0].credentials, "same-origin");
  await assert.rejects(readAccount({ fetch: service({ status: 401 }).fetch, origin: ORIGIN }), error => error.code === SIGNED_OUT);
});

test("signing out posts as the account page does, from the page's own origin, then goes to sign in", async () => {
  const { fetch, asked } = service({ status: 200, redirected: true, url: `${ORIGIN}/signin` });
  const went = [];
  await signOut({ fetch, origin: ORIGIN, go: href => went.push(href) });
  assert.equal(asked[0].url, `${ORIGIN}/signout`);
  assert.equal(asked[0].method, "POST");
  assert.equal(asked[0].credentials, "same-origin");
  // The viewer's page sends no referrer, under which a browser says no origin; this one says the page's own.
  assert.equal(asked[0].referrerPolicy, "same-origin");
  assert.deepEqual(went, [`${ORIGIN}/signin`]);
  const failed = [];
  await assert.rejects(signOut({ fetch: service({ status: 503 }).fetch, origin: ORIGIN, go: href => failed.push(href) }), /503/);
  assert.deepEqual(failed, []);
});

test("a delete is the account page's own form, posted from the page's origin; a session gone is signed out", async () => {
  const { fetch, asked } = service({ status: 200, redirected: true, url: `${ORIGIN}/account` });
  const changes = hostedChanges({ fetch, origin: ORIGIN });
  await changes.deleteDocument(ENTRY.id);
  await changes.deleteShare(SHARED.share.id);
  assert.deepEqual(asked.map(each => [each.url, each.method, each.referrerPolicy, each.body]), [
    [`${ORIGIN}/account`, "POST", "same-origin", `action=delete-file&id=${ENTRY.id}`],
    [`${ORIGIN}/account`, "POST", "same-origin", `action=delete-share&id=${SHARED.share.id}`],
  ]);
  assert.equal(asked[0].headers["Content-Type"], "application/x-www-form-urlencoded");
  const gone = hostedChanges({ fetch: service({ status: 200, redirected: true, url: `${ORIGIN}/signin` }).fetch, origin: ORIGIN });
  await assert.rejects(gone.deleteDocument(ENTRY.id), error => error.code === SIGNED_OUT);
  const refused = hostedChanges({ fetch: service({ status: 403 }).fetch, origin: ORIGIN });
  await assert.rejects(refused.deleteShare("x"), /403/);
});
