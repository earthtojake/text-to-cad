// The front pages as the service serves them (site.mjs): the docs site's components rendered as a deploy renders
// them, what they say and link, their stylesheet, and the service's pages held to the docs site's colours and links.
// Run by `npm --prefix apps/hosted test`, after the Worker's tests.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";

import { DOCS, GLOBALS, INSTALL_GUIDE, load, MCP_URL, PALETTE, PALETTE_MODULE, paletteModule, renderSite, systemDark, themed }
  from "./site.mjs";

const site = await renderSite();
const guide = readFileSync(INSTALL_GUIDE, "utf8");
const apps = [...guide.slice(guide.indexOf("## Install by hand"), guide.indexOf("\n## ", guide.indexOf("## Install by hand") + 1))
  .matchAll(/^### (.+)$/gm)].map(([, name]) => name);
const text = (html) => html.replace(/<[^>]+>/g, " ").replace(/&#x27;|&#39;/g, "'").replace(/&amp;/g, "&").replace(/\s+/g, " ");

test("each page begins with its stylesheet's link, named by its content, and carries no script", () => {
  assert.match(site.name, /^cad-fun\.[0-9a-f]{16}\.css$/);
  for (const page of [site.landing, site.install]) {
    assert.ok(page.startsWith(`<link rel="stylesheet" href="/site/${site.name}">\n`));
    assert.doesNotMatch(page, /<script|\son[a-z]+=|javascript:/i);
    // Every picture is the service's own file.
    for (const [, href] of page.matchAll(/<image href="([^"]+)"/g)) assert.match(href, /^\/agents\/[a-z0-9-]+\.svg$/);
    for (const [, href] of page.matchAll(/(?:src|srcSet)="([^"]+)"/g)) assert.match(href, /^\/brand\/cadfun-[a-z-]+\.svg$/);
  }
});

test("the landing page is the homepage's hero and Features, cad.fun's, then the install guide", () => {
  const html = site.landing;
  assert.ok(html.includes('<h1 class="sr-only">cad.fun: CAD your agent builds, in your browser.</h1>'));
  // The logo's art, building itself once unless the reader prefers less motion, light or dark as the system is,
  // drawn at whole screen pixels to each of its own.
  assert.ok(html.includes('<source media="(prefers-color-scheme: dark) and (prefers-reduced-motion: reduce)" '
    + 'srcSet="/brand/cadfun-hero-dark.svg"/>'));
  assert.match(html, /<img src="\/brand\/cadfun-hero-light-animated\.svg" width="152" height="41" alt="cad\.fun" class="[^"]*\[image-rendering:pixelated\]/);
  assert.match(html, /<a href="\/signin\?next=%2Fhome"[^>]*>Get started<\/a>/);
  assert.match(html, /<a href="#install"[^>]*>Connect your agent<\/a>/);
  assert.ok(html.includes("WORKS WITH THESE AGENTS"));
  // The features a model on cad.fun has, each linking its page of the documentation.
  const features = [...html.matchAll(/<a href="(https:\/\/www\.texttocad\.dev\/docs\/[^"]+)"[^>]*>([^<]+)<svg/g)]
    .map(([, href, name]) => [name, href]);
  assert.deepEqual(features, [["Parts and assemblies", "https://www.texttocad.dev/docs/cad"],
    ["Manufacturing checks", "https://www.texttocad.dev/docs/cad#manufacturing-checks"]]);
  for (const absent of ["Community", "Contributing", "Shop", "100% open source", "hero-wordmark", "<canvas"]) {
    assert.ok(!html.includes(absent), absent);
  }
  assert.ok(html.includes('<section id="install" aria-labelledby="install-title"'));
});

test("the install guide gives every app docs/install.md names its route, and the chatbots the MCP server", () => {
  assert.ok(apps.length >= 10, apps.join(", "));
  for (const page of [site.landing, site.install]) {
    const words = text(page);
    for (const name of apps) assert.ok(words.includes(` ${name} `), name);
    // The listing where the app has one, and every command the guide gives an app to install it.
    assert.ok(page.includes('href="https://chatgpt.com/plugins/'), "the Codex plugin directory");
    for (const [, command] of guide.matchAll(/^```(?:bash|text)\n([\s\S]*?)\n```$/gm)) {
      if (/^(claude|codex|gemini|grok|agy|devin|droid|copilot|muse|pi|qwen|git|\/plugins|mkdir)\b/.test(command)
          && !/update|upgrade|remove|uninstall|pull/.test(command)) {
        assert.ok(page.includes(command.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")), command);
      }
    }
    assert.ok(words.includes("uv tool install cad"));
    assert.ok(words.includes("curl -fsSL https://texttocad.dev/install.sh | sh"));
    assert.ok(words.includes("cad login"));
    for (const bot of ["claude.ai", "ChatGPT"]) assert.ok(words.includes(` ${bot} `), bot);
    assert.ok(page.includes(`<code class="flex gap-3 text-foreground"><span class="select-all whitespace-pre">${MCP_URL}</span>`));
    // The kinds and the apps are radio buttons, the coding agents' and the whole one-line install chosen first.
    for (const id of ["cf-kind-coding", "cf-coding-all", "cf-chat-claude"]) {
      assert.match(page, new RegExp(`<input type="radio" id="${id}"[^>]* checked=""`), id);
    }
  }
  assert.ok(site.install.includes('<h1 id="install-title"'));
});

test("its stylesheet draws every choice the guide offers, and the dark theme by the system's", () => {
  const ids = [...site.install.matchAll(/<input type="radio" id="(cf-[a-z-]+)"/g)].map(([, id]) => id);
  assert.ok(ids.length > 10);
  for (const id of ids) {
    assert.ok(site.css.includes(`:has(#${id}:checked)`), id);
  }
  // The palette's dark colours, and the docs site's own dark rules, by the system's theme; no rule waits on a class.
  assert.match(site.css, /@media \(prefers-color-scheme:dark\)\{:root\{--background:#282b33;/);
  assert.match(site.css, /@media \(prefers-color-scheme:dark\)\{:root\{color-scheme:dark\}\}/);
  assert.doesNotMatch(site.css, /:is\(\.dark \*\)|(^|[}])\.dark\{/);
});

test("a change to the docs site's styles the render does not know fails it, naming what", () => {
  const globals = readFileSync(GLOBALS, "utf8");
  assert.throws(() => themed(globals.replace("@custom-variant dark", "@custom-variant darker"), "/x"), /custom-variant dark/);
  assert.throws(() => themed(globals.replace('@import "tailwindcss";', ""), "/x"), /tailwindcss/);
  assert.throws(() => themed(globals.replace("styles/palette.css\";", "styles/colours.css\";"), "/x"), /palette\.css/);
  assert.throws(() => themed(globals.replace("\n.dark {", "\n.night {"), "/x", ""), /\.dark/);
  assert.throws(() => systemDark("a\n.dark {\n  --x: 1;\n"), /does not end/);
});

test("the docs site and the service's pages wear the one palette, and link the same GitHub and Discord", () => {
  const palette = readFileSync(PALETTE, "utf8");
  // The docs site keeps no colour of its own: it imports the palette, and declares none of its colours.
  const globals = readFileSync(GLOBALS, "utf8");
  assert.ok(globals.includes('@import "../../../../packages/ui/src/styles/palette.css";'));
  const names = [...palette.matchAll(/^\s*(--[a-z-]+):/gm)].map(([, name]) => name);
  assert.ok(names.includes("--background") && names.includes("--brand"));
  for (const name of new Set(names)) assert.ok(!globals.includes(`${name}:`), `globals.css declares ${name}`);
  // The service's pages carry the palette as the build writes it out, every colour of it, light and dark.
  assert.equal(readFileSync(PALETTE_MODULE, "utf8"), paletteModule(), "src/pages/palette.ts is behind the palette: run build.mjs");
  const { LIGHT, DARK } = load(PALETTE_MODULE);
  for (const [declared, selector] of [[LIGHT, ":root, .light {"], [DARK, "\n.dark {"]]) {
    const at = palette.indexOf(selector);
    const block = palette.slice(at, palette.indexOf("\n}\n", at));
    for (const [, name, value] of block.matchAll(/(--[a-z-]+):\s*([^;]+);/g)) assert.ok(declared.includes(`${name}:${value};`) || declared.endsWith(`${name}:${value}`), name);
  }
  const shell = readFileSync(join(import.meta.dirname, "src", "pages", "page.ts"), "utf8");
  assert.ok(shell.includes('import { DARK, LIGHT } from "./palette";'));
  assert.doesNotMatch(shell.slice(shell.indexOf("const STYLE")), /#[0-9a-f]{3,6}\b|oklch\(/i, "the shell's style names no colour of its own");
  const github = load(join(DOCS, "src", "lib", "github.ts"));
  assert.ok(shell.includes(`export const GITHUB_URL = "${github.GITHUB_REPO_URL}";`));
  assert.ok(shell.includes(`export const DISCORD_URL = "${github.normalizeDiscordUrl("")}";`));
});
