import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { cloudflareTest, readD1Migrations } from "@cloudflare/vitest-plugin";
import { defineConfig } from "vitest/config";

// The local send_email binding writes each mail's text to a file of Miniflare's temporary folder
// (<tmp>/miniflare-<run>/email/email-text/<message id>.txt), and its HTML to one beside it (email-html/<message
// id>.html). The tests read their mail there through TEST_MAILBOX: `GET ?to=<address>` answers the text of the newest
// mail of this run that names the address (`&part=html`: its HTML), awaiting it for 5 seconds at most, or 404. Each
// test mails an address of its own.
const STARTED = Date.now();

function mails(part: "text" | "html"): string[] {
  const found: string[] = [];
  for (const run of fs.readdirSync(os.tmpdir())) {
    if (!run.startsWith("miniflare-")) continue;
    const folder = path.join(os.tmpdir(), run, "email", `email-${part}`);
    let names: string[];
    try {
      names = fs.readdirSync(folder);
    } catch {
      continue;
    }
    for (const name of names) found.push(path.join(folder, name));
  }
  return found;
}

function newest(to: string, part: "text" | "html"): string | null {
  let best: { at: number; text: string } | null = null;
  for (const file of mails(part)) {
    try {
      const at = fs.statSync(file).mtimeMs;
      if (at < STARTED) continue;
      const text = fs.readFileSync(file, "utf8");
      if (text.includes(to) && (!best || at > best.at)) best = { at, text };
    } catch {
      continue;
    }
  }
  return best?.text ?? null;
}

async function mailbox(request: Request): Promise<Response> {
  const asked = new URL(request.url).searchParams;
  const to = asked.get("to");
  if (!to) return new Response("name an address: ?to=", { status: 400 });
  const part = asked.get("part") === "html" ? "html" : "text";
  const until = Date.now() + 5000;
  for (;;) {
    const text = newest(to, part);
    if (text !== null) return new Response(text);
    if (Date.now() > until) return new Response("no mail", { status: 404 });
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
}

// What the deploy asks of the service it deployed (.github/workflows/deploy-hosted.yml, "Check the deployed service":
// each a line `check "<label>" "<status> <redirect>" "<url>" [<method>]`), handed to the tests, which ask the same
// of the Worker (test/site.test.ts): a route that changes its answer changes the deploy's check with it.
function deployChecks(): { label: string; expected: string; url: string; method: string }[] {
  const workflow = fs.readFileSync(path.join(import.meta.dirname, "../../.github/workflows/deploy-hosted.yml"), "utf8");
  return [...workflow.matchAll(/^ +check "([^"]+)" "([^"]*)" "([^"]+)"(?: ([A-Z]+))? \|\| status=1$/gm)]
    .map(([, label, expected, url, method = "GET"]) => ({ label, expected, url, method }));
}

// The tests run in workerd, every binding of wrangler.jsonc local and in memory: no account, no network, no
// container. The Worker's module is test/main.ts, which adds the stub machine that BUILDER names here in place of
// the container. The migrations are handed to the tests, which apply them (test/setup.ts). GitHub's and Google's
// clients are placeholders: their endpoints are answered by the tests' own fetch; the export key is the tests' own.
export default defineConfig(async () => {
  const migrations = await readD1Migrations(path.join(import.meta.dirname, "migrations"));
  return {
    plugins: [
      cloudflareTest({
        wrangler: { configPath: "./wrangler.jsonc" },
        main: "./test/main.ts",
        remoteBindings: false,
        miniflare: {
          durableObjects: { BUILDER: "StubBuilder" },
          bindings: {
            TEST_MIGRATIONS: migrations,
            TEST_DEPLOY_CHECKS: deployChecks(),
            GITHUB_CLIENT_ID: "test-github-client",
            GITHUB_CLIENT_SECRET: "test-github-secret",
            GOOGLE_CLIENT_ID: "test-google-client",
            GOOGLE_CLIENT_SECRET: "test-google-secret",
            EXPORT_KEY: "test-export-key",
          },
          serviceBindings: { TEST_MAILBOX: mailbox },
        },
      }),
    ],
    test: {
      include: ["test/**/*.test.ts"],
      setupFiles: ["./test/setup.ts"],
    },
  };
});
