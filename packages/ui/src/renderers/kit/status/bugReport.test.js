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

test("no path of this machine goes into the report: the file's is written as its name, and so is every other", () => {
  const path = "/Users/jakefitzgerald/robots/text-to-cad/tmp/quick-edit-test/plate.step";
  // What a card says of a file the viewer's catalog lists by its absolute path: in its message and
  // failure, in Details as the file and as the request for it, and in what the failure itself names.
  const alert = { title: "Couldn’t prepare the model", message: `“${path}” could not be prepared for display.`,
    reason: `${path}: Part derivation failed for 03ff06ae62ca3a91`,
    details: [`File: ${path}`, "Operation: preparing display assets",
      `Request: POST http://127.0.0.1:4178/api/artifact?${new URLSearchParams({ file: path })}`,
      `${path}: Part derivation failed for 03ff06ae62ca3a91`,
      "  File \"/Users/jakefitzgerald/.venv/lib/python3.12/site-packages/cadgen/build.py\", line 9, in build",
      "  C:\\Users\\Ada Lovelace\\Desktop\\drawing.dxf, /home/ada/parts.step"].join("\n") };
  assert.deepEqual(alertReport(alert, { file: path }), {
    title: "Couldn’t prepare the model", message: "“plate.step” could not be prepared for display.",
    reason: "plate.step: Part derivation failed for 03ff06ae62ca3a91",
    details: ["File: plate.step", "Operation: preparing display assets",
      "Request: POST http://127.0.0.1:4178/api/artifact?file=plate.step",
      "plate.step: Part derivation failed for 03ff06ae62ca3a91",
      "  File \"build.py\", line 9, in build",
      "  drawing.dxf, parts.step"].join("\n"),
    file: "plate.step"
  });
  // However it is written: with either slash, spaces and a drive and all, or encoded in a request's URL.
  const drive = "C:/Users/Jane Doe/models/my part.step";
  const written = [drive, "C:\\Users\\Jane Doe\\models\\my part.step", new URLSearchParams({ file: drive }).toString(), `file=${encodeURIComponent(drive)}`];
  assert.equal(alertReport({ title: "T", details: written.join("\n") }, { file: drive }).details,
    "my part.step\nmy part.step\nfile=my part.step\nfile=my part.step");
  // A failed update's log, under a home directory, is named by its name.
  assert.equal(alertReport({ title: "T", details: "cad update\n# The update's log: /home/ada/.local/state/cad/update.log" }).details,
    "cad update\n# The update's log: update.log");
});

test("any other path of this machine leaves as its last name; a URL, a version, a fraction and words joined by a slash stay", () => {
  const cases = [
    ["a home's", "/Users/ada/proj/src/arm.py is building now", "arm.py is building now"],
    ["a home's on Linux", "/home/ada/proj/arm.py:12: CadDeprecationWarning", "arm.py:12: CadDeprecationWarning"],
    ["a home's written short", "~/proj/arm.py:3: warning", "arm.py:3: warning"],
    ["one outside any home", "/Volumes/Work/AcmeClient/arm/src/arm.py is building now", "arm.py is building now"],
    ["one before a colon", "failed to read /srv/projects/acme/XBF/arm.xbf: bad", "failed to read arm.xbf: bad"],
    ["a drive's", "C:\\Work\\Acme\\arm.step is a mesh", "arm.step is a mesh"],
    ["a drive's with forward slashes", "C:/Work/Acme/arm.step is a mesh", "arm.step is a mesh"],
    ["a share's", "\\\\fileserver\\share\\acme\\arm.step was rewritten", "arm.step was rewritten"],
    ["one quoted, with spaces", "\"/Volumes/Work Drive/Acme Client/arm.py\" could not be read", "\"arm.py\" could not be read"],
    ["a drive's quoted, with spaces", "“C:\\Program Files\\Acme\\arm.step” could not be loaded", "“arm.step” could not be loaded"],
    ["one whose folders hold spaces", "/Volumes/Work Drive/Acme Client/arm.py could not be read", "arm.py could not be read"],
    ["a drive's whose folders hold spaces", "C:\\Program Files\\Acme\\arm.step is a mesh", "arm.step is a mesh"],
    ["a path and then words", "/tmp/x and/or y, in /tmp/a or b/c d", "x and/or y, in a or b/c d"],
    ["a traceback's", "File \"/opt/acme/lib/python3.12/site-packages/x.py\", line 9, in build", "File \"x.py\", line 9, in build"],
    ["a file URL's", "file:///Volumes/Work/arm.step opened", "arm.step opened"],
    ["one in a request's URL", "GET http://127.0.0.1:4178/api/artifact?file=%2FVolumes%2FWork%20Drive%2Farm.py", "GET http://127.0.0.1:4178/api/artifact?file=arm.py"],
    ["several, between brackets and stops", "(/tmp/a/b.step), [/tmp/c.step]; /tmp/d.step, ok", "(b.step), [c.step]; d.step, ok"],
    ["URLs", "see https://github.com/acme/arm/issues/1 and http://127.0.0.1:4178/api/x?y=1", "see https://github.com/acme/arm/issues/1 and http://127.0.0.1:4178/api/x?y=1"],
    ["a link beside a path", "the ref's file is https://cad.fun/p/abc, not /work/arm.xbf", "the ref's file is https://cad.fun/p/abc, not arm.xbf"],
    ["versions and words", "cad 0.12.0 on Python 3.14.1, and/or 1/2 of the parts, read/write, 50/50, km/h", "cad 0.12.0 on Python 3.14.1, and/or 1/2 of the parts, read/write, 50/50, km/h"],
    ["slashes alone", "/ alone, a / b, //, /", "/ alone, a / b, //, /"],
    ["a path of this project's", "File: parts/gear.step", "File: parts/gear.step"],
  ];
  for (const [what, details, sent] of cases) assert.equal(alertReport({ title: "T", details }).details, sent, what);
});
