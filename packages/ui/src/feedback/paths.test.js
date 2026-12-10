import assert from "node:assert/strict";
import test from "node:test";
import { pathsAsNames, withoutPaths } from "./paths.js";

test("a page's text keeps no path of this machine: a home directory is ~/, and any path from a root is its name", () => {
  const cases = [
    ["File: /home/ada/x/part.step", "File: part.step"],
    ["“/Users/ada/x/part.step” could not be loaded.", "“part.step” could not be loaded."],
    ["(/opt/venv/lib/run.py) and C:\\models\\gear.step", "(run.py) and gear.step"],
    ["C:\\Users\\Ada Lovelace\\Desktop\\drawing.dxf", "drawing.dxf"],
    ["Opened from /Users/ada/ and ~/robots/", "Opened from ~/ and robots"],
  ];
  for (const [text, said] of cases) assert.equal(pathsAsNames(text), said);
  // What is no file's path stands: a URL's own path, a fraction, a date, a word with a slash, a root alone.
  for (const text of ["see https://example.com/a/b", "1/2 and/or 2026/12/10", "/api", "~/"]) assert.equal(pathsAsNames(text), text);
});

test("the file a text is about is its name however it is written, spaces and all", () => {
  const { name, scrub } = withoutPaths("/Users/ada/My Parts/part.step");
  assert.equal(name, "part.step");
  assert.equal(scrub("cannot read /Users/ada/My Parts/part.step, under /Users/ada/other"), "cannot read part.step, under ~/other");
});
