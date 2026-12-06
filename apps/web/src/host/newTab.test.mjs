import assert from "node:assert/strict";
import test from "node:test";

import { createNewTabOpener } from "./newTab.js";

const ID = "6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab";
// A page that records what it opens: each tab its address, its features and what became of it.
function page() {
  const tabs = [];
  return { tabs, location: { href: "http://cad.local/?view=pinned&token=1.mac" },
    open(address, name, features) {
      const tab = { address, name, features, opener: "page", closed: false, close() { tab.closed = true; }, location: { replace(next) { tab.address = next; } } };
      tabs.push(tab);
      return features === "noopener" ? null : tab;
    } };
}
const hrefOf = target => "home" in target ? `/?project=${target.home.project}&token=1.mac` : /^[0-9a-f-]{36}$/.test(target.document) ? `/p/${target.document}?token=1.mac` : null;

test("a target with an address opens at it in a new tab, cut off from this page; one with none opens nothing", async () => {
  const browser = page();
  const open = createNewTabOpener({ hrefOf, page: browser });
  open({ document: ID });
  open({ home: { view: "project", project: "p1" } });
  open({ document: "/no/address.step" });
  assert.deepEqual(browser.tabs.map(tab => [tab.address, tab.name, tab.features]), [
    [`http://cad.local/p/${ID}?token=1.mac`, "_blank", "noopener"], ["http://cad.local/?project=p1&token=1.mac", "_blank", "noopener"]]);
});
