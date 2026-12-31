import assert from "node:assert/strict";
import test from "node:test";
import { ALERT_LIMITS, alertReport } from "./bugReport.js";

test("a bug report carries what the card says: its title, message, failure and Details, and the file by its name", () => {
  const alert = { title: "Couldn’t load the model", message: "“/work/parts/gear.step” could not be loaded.",
    reason: "EOFError\nwhile reading the mesh", details: "File: /work/parts/gear.step\nOperation: loading geometry\nEOFError" };
  assert.deepEqual(alertReport(alert, { file: "/work/parts/gear.step" }), {
    title: "Couldn’t load the model", message: "“gear.step” could not be loaded.", reason: "EOFError\nwhile reading the mesh",
    details: "File: gear.step\nOperation: loading geometry\nEOFError", file: "gear.step"
  });
  // What the card does not have is left out; whatever it holds travels as it is.
  assert.deepEqual(alertReport({ title: "A & B #1?", reason: "50% + naïve “quotes” 🙂", details: "a ``` b" }),
    { title: "A & B #1?", reason: "50% + naïve “quotes” 🙂", details: "a ``` b" });
});

test("each part is cut from its end to what the API takes, never between a surrogate pair's halves", () => {
  const details = `File: parts/gear.step\n${Array.from({ length: 4000 }, (_, line) => `step ${line}: “surface” failed`).join("\n")}`;
  const report = alertReport({ title: "t".repeat(500), message: "m".repeat(20000), details }, { file: "gear.step" });
  for (const [key, most] of Object.entries(ALERT_LIMITS)) if (report[key]) assert.ok(report[key].length <= most, `${key}: ${report[key].length}`);
  assert.equal(report.title, `${"t".repeat(199)}…`);
  assert.ok(report.details.startsWith("File: parts/gear.step\nstep 0: "));
  assert.ok(report.details.endsWith("\n… (truncated)") && report.details.length === ALERT_LIMITS.details);
  assert.ok(report.message.endsWith("m\n… (truncated)"));
  const emoji = alertReport({ title: "T", details: "🙂".repeat(10000) }).details;
  assert.ok(emoji.length <= ALERT_LIMITS.details && !/[\ud800-\udbff]\n/u.test(emoji), "never cut between a surrogate pair's halves");
});

test("no path of this machine goes into the report: the file's is written as its name, a home directory as ~/", () => {
  const path = "/Users/jakefitzgerald/robots/text-to-cad/tmp/quick-edit-test/plate.step";
  // What a card says of a file the viewer's catalog lists by its absolute path: in its message and
  // failure, in Details as the file and as the request for it, and in what the failure itself names.
  const alert = { title: "Couldn’t prepare the model", message: `“${path}” could not be prepared for display.`,
    reason: `${path}: Part derivation failed for 03ff06ae62ca3a91`,
    details: [`File: ${path}`, "Operation: preparing display assets",
      `Request: POST http://127.0.0.1:4178/api/v1/artifact?${new URLSearchParams({ file: path })}`,
      `${path}: Part derivation failed for 03ff06ae62ca3a91`,
      "  File \"/Users/jakefitzgerald/.venv/lib/python3.12/site-packages/cadgen/build.py\", line 9, in build",
      "  C:\\Users\\Ada Lovelace\\Desktop\\drawing.dxf, /home/ada/parts.step"].join("\n") };
  assert.deepEqual(alertReport(alert, { file: path }), {
    title: "Couldn’t prepare the model", message: "“plate.step” could not be prepared for display.",
    reason: "plate.step: Part derivation failed for 03ff06ae62ca3a91",
    details: ["File: plate.step", "Operation: preparing display assets",
      "Request: POST http://127.0.0.1:4178/api/v1/artifact?file=plate.step",
      "plate.step: Part derivation failed for 03ff06ae62ca3a91",
      "  File \"~/.venv/lib/python3.12/site-packages/cadgen/build.py\", line 9, in build",
      "  ~/Desktop\\drawing.dxf, ~/parts.step"].join("\n"),
    file: "plate.step"
  });
  // However it is written: with either slash, spaces and a drive and all, or encoded in a request's URL.
  const drive = "C:/Users/Jane Doe/models/my part.step";
  const written = [drive, "C:\\Users\\Jane Doe\\models\\my part.step", new URLSearchParams({ file: drive }).toString(), `file=${encodeURIComponent(drive)}`];
  assert.equal(alertReport({ title: "T", details: written.join("\n") }, { file: drive }).details,
    "my part.step\nmy part.step\nfile=my part.step\nfile=my part.step");
  // A failed update's log, under a home directory, is named from it.
  assert.equal(alertReport({ title: "T", details: "cad update\n# The update's log: /home/ada/.local/state/cad/update.log" }).details,
    "cad update\n# The update's log: ~/.local/state/cad/update.log");
});
