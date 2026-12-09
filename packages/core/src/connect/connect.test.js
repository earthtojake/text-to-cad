import assert from "node:assert/strict";
import test from "node:test";

import { connectText, readConnectGuide } from "./index.js";

const guide = {
  service: "Parts",
  address: "https://parts.example.test/connect",
  agents: [
    { id: "talker", name: "Talker", kind: "chat", icon: "talker", tab: true, title: "Connect Parts to Talker",
      action: { kind: "open", label: "Add Parts to Talker", short: "Add to Talker", href: "https://talker.example.test/add" },
      ask: { to: "Talker", text: "Design a bracket.", open: { label: "Ask Talker", href: "https://talker.example.test/new?q=Design" } },
      steps: [{ title: "Add it", text: "Paste this address:", copy: [{ text: "https://parts.example.test/connect", label: "Copy the address" }] },
        { title: "Sign in" }] },
    { id: "builder", name: "Builder", kind: "coding", icon: null, tab: true, title: "Set up Parts in Builder",
      action: { kind: "send", to: "Builder", text: "Run `install parts`." },
      ask: { to: "Builder", text: "Design a bracket, then run `parts push`." },
      steps: [{ title: "Install the plugin", route: true, text: "In a terminal:",
        copy: [{ text: "install parts", label: "Copy the command", prompt: "$" }] },
        { title: "Read more", link: { label: "The guide", href: "https://parts.example.test/guide" } }] },
    { id: "any-builder", name: "Any builder", kind: "coding", icon: null, tab: false, title: "Install Parts anywhere",
      action: { kind: "run", commands: [{ system: "macOS / Linux", text: "curl parts | sh", label: "Copy the command", prompt: "$" },
        { system: "Windows", text: "irm parts | iex", label: "Copy the command for PowerShell", prompt: ">" }] },
      ask: { to: "your builder", text: "Design a bracket, then run `parts push`." },
      steps: [{ title: "Install Parts" }] },
    { id: "another-app", name: "Another app", kind: "chat", icon: null, tab: false, title: "Connect Parts to another app",
      action: { kind: "steps", label: "Add Parts to your app", short: "Add to your app" },
      ask: { to: "your app", text: "Design a bracket." },
      steps: [{ title: "Open your app's settings" }] },
  ],
};
const changed = (change) => {
  const copy = JSON.parse(JSON.stringify(guide));
  change(copy);
  return JSON.stringify(copy);
};

test("a line's code is what stands between backticks", () => {
  assert.deepEqual(connectText("Run `parts login`, then wait."), [{ code: false, text: "Run " }, { code: true, text: "parts login" },
    { code: false, text: ", then wait." }]);
  assert.deepEqual(connectText("plain"), [{ code: false, text: "plain" }]);
  assert.deepEqual(connectText("an empty `` pair"), [{ code: false, text: "an empty `` pair" }]);
});

test("a guide is read back from JSON, as its text or as the value parsed", () => {
  assert.deepEqual(readConnectGuide(JSON.stringify(guide)), guide);
  assert.deepEqual(readConnectGuide(JSON.parse(JSON.stringify(guide))), guide);
});

test("what is not a guide is none: no agent, no agent a page names, or an agent out of shape", () => {
  for (const not of ["", "{", "null", "[]", changed((copy) => { copy.agents = []; }),
    changed((copy) => { delete copy.address; }),
    changed((copy) => { for (const agent of copy.agents) agent.tab = false; }),
    changed((copy) => { copy.agents[0].kind = "other"; }),
    changed((copy) => { copy.agents[0].id = "Talker 1"; }),
    changed((copy) => { copy.agents[0].icon = "../x"; }),
    changed((copy) => { copy.agents[1].action = { kind: "send", to: "Builder" }; }),
    changed((copy) => { copy.agents[2].action = { kind: "run", commands: [] }; }),
    changed((copy) => { copy.agents[2].action.commands[1] = { text: "irm parts | iex", label: "Copy" }; }),
    changed((copy) => { copy.agents[3].action = { kind: "steps", label: "Add" }; }),
    changed((copy) => { delete copy.agents[1].ask; }),
    changed((copy) => { copy.agents[1].steps[0].route = false; }),
    changed((copy) => { copy.agents[1].steps[0].copy = [{ text: "install parts" }]; })]) {
    assert.equal(readConnectGuide(not), null, not.slice(0, 80));
  }
});

test("a link that leaves the page is https, so nothing a page shows from a guide runs script", () => {
  for (const href of ["javascript:alert(1)", "http://talker.example.test/add", "/add", ""]) {
    assert.equal(readConnectGuide(changed((copy) => { copy.agents[0].action.href = href; })), null, href);
    assert.equal(readConnectGuide(changed((copy) => { copy.agents[0].ask.open.href = href; })), null, href);
    assert.equal(readConnectGuide(changed((copy) => { copy.agents[1].steps[1].link.href = href; })), null, href);
  }
});
