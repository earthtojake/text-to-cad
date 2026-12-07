import assert from "node:assert/strict";
import test from "node:test";
import { VIEW_CORE_STALE_EVENT } from "@cad/core/client";
import { STALE_BUILD_KEY, STALE_BUILD_WINDOW_MS, reloadOnStaleBuild } from "./staleBuild.js";

function page({ last = null, clock = 100000 } = {}) {
  const target = new EventTarget();
  const stored = new Map(last === null ? [] : [[STALE_BUILD_KEY, String(last)]]);
  const storage = { getItem: key => stored.get(key) ?? null, setItem: (key, value) => stored.set(key, value) };
  const reloads = [];
  const stop = reloadOnStaleBuild({ target, storage, reload: () => reloads.push(clock), now: () => clock, whenClean: reload => { reload(); return () => {}; },
    settle: callback => { callback(); return () => {}; } });
  return { fail: () => target.dispatchEvent(new Event("vite:preloadError", { cancelable: true })),
    staleCore: () => target.dispatchEvent(new Event(VIEW_CORE_STALE_EVENT)), reloads, stored, stop };
}

test("a chunk of an old build that the server no longer has reloads the page into the build it has now, once", () => {
  const open = page();
  open.fail();
  open.fail();
  assert.deepEqual(open.reloads, [100000], "one reload, however many views asked");
  assert.equal(open.stored.get(STALE_BUILD_KEY), "100000");
});

test("a failure right after such a reload is a chunk the new build lacks too: no second reload, the view says it", () => {
  const reloaded = page({ last: 100000 - 1000 });
  reloaded.fail();
  assert.deepEqual(reloaded.reloads, []);
  const later = page({ last: 100000 - STALE_BUILD_WINDOW_MS - 1 });
  later.fail();
  assert.deepEqual(later.reloads, [100000], "long after, an old build again");
});

test("stopped, it listens no more", () => {
  const open = page();
  open.stop();
  open.fail();
  assert.deepEqual(open.reloads, []);
});

test("a view core module the server no longer has, or other bytes under its name, reloads the page the same way, once", () => {
  const open = page();
  open.staleCore();
  open.fail();
  open.staleCore();
  assert.deepEqual(open.reloads, [100000], "one reload for the build, whichever of its files was missed");
  const reloaded = page({ last: 100000 - 1000 });
  reloaded.staleCore();
  assert.deepEqual(reloaded.reloads, [], "right after a reload, the view says it");
  open.stop();
  const stopped = page();
  stopped.stop();
  stopped.staleCore();
  assert.deepEqual(stopped.reloads, []);
});
