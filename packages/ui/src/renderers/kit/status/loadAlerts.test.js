import assert from "node:assert/strict";
import test from "node:test";
import { coreFailedAlert, documentAlert, failureAlert, unreadVersionAlert } from "./loadAlerts.js";

/** A drawing's load whose first read failed with `error`, said by the one composer. */
const drawingFailureAlert = (name, error, _t, { openInBrowser = null } = {}) => documentAlert({ value: null, failure: error ? { error, version: "" } : null },
  { name, drawing: true, openInBrowser });

test("a request that failed says what it was doing in words, and keeps the client's name for it in the details", () => {
  const lost = failureAlert("741015b2", "Failed to fetch", { kind: "network", operation: "engine-document", detail: "Failed to fetch" });
  assert.equal(lost.message, "The browser lost contact with the viewer while loading the model for “741015b2”. Check that the viewer is running and this tab has the correct address, then reload.");
  assert.ok(lost.details.includes("Operation: engine-document"));
  const refused = failureAlert("/m/a.dxf", "", { kind: "http", status: 502, operation: "drawing", detail: "bad gateway" });
  assert.equal(refused.message, "The server returned HTTP 502 while loading the file for “/m/a.dxf”.");
  // An operation already in words is said as it is.
  assert.match(failureAlert("/m/a.step", "", { kind: "network", operation: "preparing display assets", detail: "Failed to fetch" }).message,
    /while preparing display assets for/);
});

test("a file the engine may not read says so, with what to do, and asks for no report", () => {
  const detail = "/m/plate.step cannot be read: permission denied";
  const failure = { kind: "http", status: 403, operation: "engine-document", method: "POST", url: "http://127.0.0.1:3245/api/documents",
    detail, payload: { error: detail, hint: "close it there", code: "unreadable" } };
  const alert = failureAlert("/m/plate.step", detail, failure);
  assert.deepEqual([alert.title, alert.message, alert.reason, alert.reportable],
    ["Couldn’t read the model", "“/m/plate.step” could not be read.", detail, false]);
  assert.match(alert.recovery, /^Another program may have it open/);
  assert.ok(alert.details.includes("HTTP status: 403"));
  // Any other refusal is the request's, and reportable.
  const other = failureAlert("/m/plate.step", "bad", { ...failure, status: 400, detail: "bad", payload: { error: "bad" } });
  assert.deepEqual([other.title, other.reportable], ["The viewer couldn’t complete the request", undefined]);
});

test("a browser that cannot run the view core, or a model too large for it, says so with what to do, and asks for no report", () => {
  const cannot = failureAlert("plate.step", "This browser cannot run the viewer's CAD reader: it has no WebAssembly.", { kind: "view-core-unavailable" });
  assert.equal(cannot.title, "This browser can’t show the model");
  assert.match(cannot.recovery, /Chrome or Edge 95, Firefox 114, Safari 15\.2/);
  assert.equal(cannot.reason, "This browser cannot run the viewer's CAD reader: it has no WebAssembly.");
  assert.deepEqual([cannot.reportable, cannot.reload], [false, false], "the same browser cannot do better on a retry");
  const large = failureAlert("plant.step", "plant.step is too large for this device to read (900.0 MB of STEP)", { kind: "view-core-too-large" });
  assert.equal(large.title, "The model is too large for this device");
  assert.deepEqual([large.reportable, large.reload], [false, true]);
});

test("a page of an earlier build than its server's says so and asks for a reload, never another browser, and is no fault to report", async () => {
  const { finalForBytes } = await import("./pageRead.js");
  const error = Object.assign(new Error("This page is of an earlier build of the viewer than its server has now: its module 0123456789abcdef answered 404. Reload the page."),
    { code: "view-core-stale" });
  const stale = documentAlert({ value: null, failure: { error, version: "" } }, { name: "arm.xbf" });
  assert.equal(stale.title, "This page is from an earlier version of the viewer");
  // True wherever the page is: a tab reloads, an app's frame (which cannot) is closed and opened again.
  assert.equal(stale.recovery, "Open it again to read it with the viewer’s current version: reload the page, or in an app, close the view and open it again.");
  assert.doesNotMatch(`${stale.message} ${stale.recovery}`, /Chrome|Firefox|Safari|browser/);
  assert.equal(stale.reason, error.message);
  assert.deepEqual([stale.reportable, stale.reload], [false, true]);
  assert.equal(finalForBytes(error), false, "not final: asking again, or a reload, reads it");
  assert.equal(documentAlert({ value: null, failure: { error, version: "" } }, { name: "plan.dxf", drawing: true }).title, stale.title);
});

test("a model on a service that draws none says so plainly: nothing failed, nothing to retry or report", () => {
  const error = Object.assign(new Error("/api/derived is not offered by the hosted service"), { code: "derived-not-offered", status: 501 });
  const plain = documentAlert({ value: null, failure: { error, version: "" } }, { name: "plate.xbf" });
  assert.equal(plain.title, "This model isn’t drawn here yet");
  assert.equal(plain.message, "This service keeps the model’s files, and hasn’t drawn this model yet.");
  assert.deepEqual([plain.severity, plain.reportable, plain.reload], ["warning", false, false]);
});

test("a document the view core trapped on, or whose Worker stopped, is that document's alert, offers a reload and is not permanent", () => {
  const trapped = failureAlert("bad.xbf", "bad.xbf could not be read: the viewer's CAD reader failed on it (unreachable).", { kind: "view-core-unreadable" });
  assert.equal(trapped.title, "The model could not be read");
  assert.match(trapped.message, /Other open models are unaffected/);
  assert.equal(trapped.reload, true);
  assert.notEqual(trapped.title, "This browser can’t show the model", "a trap is not the browser being unable");
  const stopped = failureAlert("slow.step", "slow.step could not be read: the viewer's CAD reader stopped (no answer in 64 s).", { kind: "view-core-stopped" });
  assert.equal(stopped.title, "Reading the model stopped");
  assert.equal(stopped.reason, "slow.step could not be read: the viewer's CAD reader stopped (no answer in 64 s).");
  assert.deepEqual([stopped.reload, stopped.reportable], [true, undefined]);
});

test("a later version that could not be read is said over the version on screen, never blocking it", () => {
  const error = Object.assign(new Error("gear cannot be read in this page: the viewer's CAD reader faulted on it (unreachable)"), { code: "view-core-unreadable" });
  const alert = unreadVersionAlert("gear.step", { version: "17-2048", error });
  assert.equal(alert.title, "Couldn’t read the latest version");
  assert.match(alert.message, /still viewing the previous version/);
  assert.equal(alert.blocking, false);
  assert.match(alert.details, /Version: 17-2048/);
  assert.match(alert.details, /Code: view-core-unreadable/);
});

test("a read the person stopped asks for no report and offers Retry; a reader that failed after drawing keeps the model and offers Retry", () => {
  const stopped = failureAlert("robot.step", "You stopped reading robot.step.", { kind: "view-core-cancelled" });
  assert.deepEqual([stopped.title, stopped.reportable, stopped.reload, stopped.severity], ["You stopped reading the model", false, true, "warning"]);
  let retried = 0;
  const failed = coreFailedAlert("gear.xbf", Object.assign(new Error("gear cannot be read in this page"), { code: "view-core-unreadable" }), () => { retried += 1; });
  assert.equal(failed.blocking, false);
  assert.equal(failed.action.label, "Retry");
  failed.action.onInvoke();
  assert.equal(retried, 1);
  assert.equal(unreadVersionAlert("gear.xbf", { version: "2", error: new Error("x") }, undefined, () => {}).action.label, "Retry");
});

test("a drawing the page's reader refuses is said of a drawing, its card otherwise the reader's: a frame that refuses it offers the browser", () => {
  const coded = code => Object.assign(new Error("plan.dxf: out of budget: the drawing needs 900 MB"), { code });
  const large = drawingFailureAlert("/plans/plan.dxf", coded("view-core-too-large"));
  assert.equal(large.title, "The drawing is too large for this device");
  assert.equal(large.summary, "Drawing too large for this device");
  assert.equal(large.reportable, false);
  const unreadable = drawingFailureAlert("/plans/plan.dxf", coded("view-core-unreadable"));
  assert.deepEqual([unreadable.title, unreadable.reload], ["The drawing could not be read", true]);
  assert.match(unreadable.message, /The viewer’s CAD reader failed while reading “\/plans\/plan\.dxf”/);
  assert.equal(drawingFailureAlert("/plans/plan.dxf", coded("view-core-stopped")).title, "Reading the drawing stopped");
  assert.equal(drawingFailureAlert("/plans/plan.dxf", coded("view-core-cancelled")).title, "You stopped reading the drawing");
  assert.equal(drawingFailureAlert("/plans/plan.dxf", coded("view-core-unavailable")).title, "This browser can’t show the drawing");
  // Any other failure is every view's card.
  assert.deepEqual(drawingFailureAlert("/plans/plan.dxf", new TypeError("Failed to fetch")), failureAlert("/plans/plan.dxf", "Failed to fetch"));
  assert.equal(drawingFailureAlert("/plans/plan.dxf", null), null);
  const opened = [];
  const blocked = drawingFailureAlert("/plans/plan.dxf", Object.assign(coded("view-core-unavailable"), { blocked: "wasm" }), undefined,
    { openInBrowser: () => opened.push(true) });
  assert.deepEqual([blocked.title, blocked.reload, blocked.reportable, blocked.action.label], ["The CAD reader can’t run here", false, false, "Open in browser"]);
  blocked.action.onInvoke();
  assert.deepEqual(opened, [true]);
});

test("a family's own words say a failure over the value on screen; a refusal that says what it is is said as that", () => {
  const words = { kept: message => `${message} The plan shown is still the one before.` };
  const refused = Object.assign(new Error("a.plan is not a readable plan"), { name: "PlotError" });
  const over = documentAlert({ value: {}, failure: { error: refused, version: "" } }, { name: "a.plan", words });
  assert.equal(over.blocking, false);
  assert.match(over.message, /The plan shown is still the one before\.$/);
  assert.equal(over.reason, "a.plan is not a readable plan");
  // A reader stopped at its deadline carries its own failure record, as a request's refusal does.
  const stopped = Object.assign(new Error("The reader did not finish within 62 s"),
    { failure: { kind: "kicad-plot-stopped", operation: "plotting", seconds: 62, detail: "The reader did not finish within 62 s" } });
  const said = documentAlert({ value: null, failure: { error: stopped, version: "" } }, { name: "spin.plan" });
  assert.match(said.message, /after 62 s/);
  assert.match(said.details, /Operation: plotting/);
});

test("the one composer says a load in its order: a value lacking some of its parts, then a later version unread", () => {
  const retry = () => {};
  const partial = { title: "A mesh could not be read", message: "arm.stl is missing, so its link is not drawn.", details: "arm.stl: 404" };
  const shown = { value: {}, failure: null, faulted: null, gone: false, retry };
  assert.deepEqual(documentAlert(shown, { name: "arm.urdf", partial }),
    { severity: "warning", kind: "partial", title: partial.title, message: partial.message, details: partial.details, blocking: false });
  assert.equal(documentAlert({ ...shown, value: null }, { name: "arm.urdf", partial }), null, "with nothing on screen there is nothing partial");
  const unread = { ...shown, failure: { error: new Error("x"), version: "v2" } };
  assert.equal(documentAlert(unread, { name: "arm.urdf", partial }).kind, "partial");
  assert.equal(documentAlert(unread, { name: "arm.urdf" }).kind, "unread-version");
  // A watch the backend refused, over a value on screen: said, the value kept.
  const refused = documentAlert({ ...shown, failure: { error: Object.assign(new Error("would not watch"), { code: "cad-watch-refused" }), version: "" } }, { name: "arm.urdf" });
  assert.equal(refused.blocking, false);
  assert.equal(documentAlert({ ...shown, gone: true, failure: unread.failure }, { name: "arm.urdf" }), null, "a document gone says nothing: its host reloads");
});

test("the one composer says a file with nothing to draw, a print file as such, and a reader's refusal that says itself in its own words", () => {
  const held = { value: { scene: null }, failure: null, retry() {} };
  assert.equal(documentAlert(held, { name: "/m/part.file", empty: true }).title, "No geometry to display");
  // A slicer's print file: a warning, with nothing to retry or report.
  const sliced = documentAlert(held, { name: "/m/plate.file", empty: true, sliced: true });
  assert.deepEqual([sliced.severity, sliced.reportable, "reload" in sliced], ["warning", false, false]);
  assert.ok(sliced.message.includes("/m/plate.file"));
  // A refusal that says itself (`alertIn`): its title, message and recovery over the failure's card, its reason dropped.
  const error = Object.assign(new Error("nothing pairs with it"), { alertIn: t => ({ title: t("alert.retry"), message: "looked beside it", recovery: "put one there" }) });
  const said = documentAlert({ value: null, failure: { error, version: "" }, retry() {} }, { name: "/m/lonely.file" });
  assert.deepEqual([said.title, said.message, said.recovery, said.reason, said.severity, said.reload], ["Retry", "looked beside it", "put one there", undefined, "error", true]);
  assert.ok(said.details.includes("nothing pairs with it"));
});

test("an element's facts the core refused are final for the version; a module not come, a Worker lost or a stale page are not", async () => {
  const { finalForFacts } = await import("./pageRead.js");
  const replied = (more = {}) => Object.assign(new Error("no such face"), { fault: false, memory: false, gone: false,
    malformed: false, budget: false, unavailable: false, refused: false, ...more });
  assert.equal(finalForFacts(replied()), true, "the core's own refusal of the element");
  assert.equal(finalForFacts(Object.assign(new Error("x"), { code: "view-core-unreadable" })), true);
  for (const error of [replied({ gone: true }), replied({ memory: true }), replied({ unavailable: true }),
    Object.assign(new Error("its module could not be fetched"), { code: "view-core-unavailable" }),
    Object.assign(new Error("stale"), { code: "view-core-stale" }), Object.assign(new Error("stopped"), { stopped: true }),
    new DOMException("aborted", "AbortError"), undefined]) {
    assert.equal(finalForFacts(error), false, String(error?.message ?? error));
  }
});
