#!/usr/bin/env -S npx tsx
// One real run against one vendor's website, through the whole stack, with
// the cache switched off. It sets that vendor's consent switch for this run
// only, so running it is the consent.
//
//   npx tsx scripts/live.ts <vendor> quote <file> [--material M] [--qty N] [--process P]
//   npx tsx scripts/live.ts <vendor> search <query> [--limit N]
//
// Add --save to write the page HTML it read to test/fixtures/browser/, and
// --video <dir> to record the browser as a .webm there.
// FAB_BROWSER_HEADLESS=1 hides the window. A vendor whose terms restrict
// automation is offered only with FAB_ENABLE_RESTRICTED_BROWSER=1.
import { parseArgs } from "node:util";
import { enabledBrowserAdapters, withBrowser } from "../src/browser/adapter.js";
import type { Cache } from "../src/browser/cache.js";
import { createBrowserRuntime } from "../src/browser/runtime.js";
import { browserAdapters as everyBrowserAdapter } from "../src/browser/vendors/index.js";
import { createFab } from "../src/core.js";
import { PROCESSES } from "../src/vendor.js";
import { vendors } from "../src/vendors/index.js";

const { positionals, values } = parseArgs({
  allowPositionals: true,
  options: {
    material: { type: "string" },
    qty: { type: "string", default: "1" },
    process: { type: "string" },
    limit: { type: "string", default: "5" },
    save: { type: "boolean", default: false },
    video: { type: "string" },
  },
});
const browserAdapters = enabledBrowserAdapters(everyBrowserAdapter, process.env);
const [vendorId, action, target] = positionals;
const adapter = browserAdapters.find((candidate) => candidate.id === vendorId);
if (!adapter || !target || (action !== "quote" && action !== "search")) {
  console.error(`Usage: npx tsx scripts/live.ts <vendor> quote <file> | search <query>\nBrowser vendors: ${browserAdapters.map((a) => a.id).join(", ") || "none"}`);
  process.exit(2);
}

const env = {
  ...process.env,
  [adapter.consentEnv]: "1",
  ...(values.save && { FAB_BROWSER_SAVE_HTML: new URL("../test/fixtures/browser", import.meta.url).pathname }),
  ...(values.video && { FAB_BROWSER_RECORD_VIDEO: values.video }),
};
const noCache: Cache = { get: async () => undefined, set: async () => undefined };
const fab = createFab({ vendors: withBrowser(vendors, browserAdapters, createBrowserRuntime(env), noCache), env });

const process_ = PROCESSES.find((name) => name === values.process);
const outcome =
  action === "quote"
    ? await fab.getQuotes({
        file: target,
        quantity: Number(values.qty),
        vendors: [adapter.id],
        ...(values.material !== undefined && { material: values.material }),
        ...(process_ !== undefined && { process: process_ }),
      })
    : await fab.searchParts({ query: target, limit: Number(values.limit), vendors: [adapter.id] });
console.log(JSON.stringify(outcome, null, 2));
