import assert from "node:assert/strict";
import test from "node:test";
import { createPartLinkCommands, listenForPartLinks, readPartLink } from "./partLinks.js";

const ID = "6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab";
const OTHER = "6f1c2a4e-1b2c-5d3e-8f4a-0123456789ac";

test("URL fragments use the existing ref syntax and preserve punctuation, Unicode and percent signs", () => {
  for (const selector of ["pump", "hand/finger.2", "hydraulic pump (Ø24)", '"M3/M4 screw"', '"a,b"', "насос", "泵", "50%", "one#two", "literal%20name", "palm/face 3", "palm/face 1,face 2"]) {
    const hash = new URL(`http://localhost/${ID}#${encodeURIComponent(selector)}`).hash;
    assert.deepEqual(readPartLink(`/${ID}`, hash), { documentId: ID, selector });
  }
  assert.deepEqual(readPartLink(`/${ID}`, "#hand/finger.2"), { documentId: ID, selector: "hand/finger.2" });
  for (const hash of ["", "#", "#%20", "#%XX", "#%00", "#%0A"]) assert.equal(readPartLink(`/${ID}`, hash), null);
  assert.equal(readPartLink("/", "#pump"), null);
});

test("initial, history and repeated hash selections are consumed without changing the signed query", () => {
  const errors = [];
  const commands = createPartLinkCommands(error => errors.push(error));
  const page = new EventTarget();
  const search = "?token=SIGNED%2fTOKEN&other=1";
  const state = { kept: true };
  let pathname = `/${ID}`, hash = "#hydraulic%20pump";
  Object.defineProperty(page, "location", { get: () => ({ pathname, search, hash }) });
  page.history = { state, replaceState(saved, title, url) {
    assert.equal(saved, state);
    assert.equal(url, pathname + search);
    hash = "";
  } };
  const stop = listenForPartLinks(commands, page, () => "invalid reference");
  const first = commands.getSnapshot().selectReference;
  assert.deepEqual(first, { documentId: ID, selector: "hydraulic pump", key: 1 });
  assert.equal(hash, "");
  commands.acknowledge("selectReference", 1);
  hash = "#hydraulic%20pump";
  page.dispatchEvent(new Event("hashchange"));
  assert.equal(commands.getSnapshot().selectReference.key, 2);
  pathname = `/${OTHER}`;
  hash = "#finger.2";
  page.dispatchEvent(new Event("popstate"));
  commands.acknowledge("selectReference", 2);
  assert.deepEqual(commands.getSnapshot().selectReference, { documentId: OTHER, selector: "finger.2", key: 3 });
  commands.discardExcept(ID);
  assert.equal(commands.getSnapshot().selectReference, undefined);
  hash = "#%XX";
  page.dispatchEvent(new Event("hashchange"));
  assert.equal(errors.at(-1), "invalid reference");
  assert.equal(hash, "");
  stop();
  hash = "#pump";
  page.dispatchEvent(new Event("hashchange"));
  assert.equal(commands.getSnapshot().selectReference, undefined);
});
