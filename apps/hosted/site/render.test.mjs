// The front pages as the service serves them (render.mjs): the docs site's components rendered as a deploy renders
// them, what they say and link, their stylesheet, and the service's pages held to the docs site's colours and links.
// Run by `npm --prefix apps/hosted test`.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";

import { readConnectGuide } from "../../../packages/core/src/connect/index.js";
import { DOCS, GLOBALS, GUIDE, INSTALL_GUIDE, load, loginCommand, mcpUrl, PALETTE, PALETTE_MODULE, paletteModule, renderSite,
  systemDark, themed } from "./render.mjs";

const site = await renderSite();
const MCP_URL = mcpUrl();
const LOGIN = loginCommand();
const { CHAT_ASK, claudeConnectorLink, connectGuide } = load(GUIDE);
const shown = JSON.parse(site.connect);
const { agents } = shown;
const guide = readFileSync(INSTALL_GUIDE, "utf8");
const apps = [...guide.slice(guide.indexOf("## Install by hand"), guide.indexOf("\n## ", guide.indexOf("## Install by hand") + 1))
  .matchAll(/^### (.+)$/gm)].map(([, name]) => name);
const text = (html) => html.replace(/<[^>]+>/g, " ").replace(/&#x27;|&#39;/g, "'").replace(/&amp;/g, "&").replace(/\s+/g, " ");

test("each page begins with its stylesheet's link and its script's, each named by its content, and carries no script of its own", () => {
  assert.match(site.name, /^cad-fun\.[0-9a-f]{16}\.css$/);
  assert.match(site.scriptName, /^cad-fun\.[0-9a-f]{16}\.js$/);
  const head = `<link rel="stylesheet" href="/site/${site.name}">\n<script src="/site/${site.scriptName}" defer></script>\n`;
  for (const page of [site.landing, site.install]) {
    assert.ok(page.startsWith(head));
    const body = page.slice(head.length);
    assert.doesNotMatch(body, /<script|<style|\son[a-z]+=|javascript:/i);
    // Every picture is the service's own file.
    for (const [, href] of body.matchAll(/<image href="([^"]+)"/g)) assert.match(href, /^\/agents\/[a-z0-9-]+\.svg$/);
    for (const [, href] of body.matchAll(/(?:src|srcSet)="([^"]+)"/g)) assert.match(href, /^\/brand\/cadfun-[a-z-]+\.svg$/);
  }
  // The script is one file that asks for no other: every module it names it carries.
  assert.doesNotMatch(site.script, /\bimport\s*[("']/);
  for (const [, name] of site.script.matchAll(/\brequire\("([^"]+)"\)/g)) {
    assert.ok(site.script.includes(`${JSON.stringify(name)}(require,module,exports)`), name);
  }
});

test("the landing page's first screen is the logo, one line and the agents as tabs, each with its one action", () => {
  const html = site.landing;
  assert.ok(html.includes('<h1 class="sr-only">cad.fun: design physical products with AI.</h1>'));
  // The logo is the drawing itself, which the script moves, and the still one for a reader who prefers less motion.
  const art = readFileSync(join(import.meta.dirname, "brand", "cadfun-word-animated.svg"), "utf8").trim();
  assert.ok(html.includes(`<div class="h-full motion-reduce:hidden *:block *:h-full *:w-auto *:overflow-visible">${art}</div>`
    + '<img src="/brand/cadfun-word.svg" width="763" height="180" alt="" loading="lazy" class="hidden h-full w-auto motion-reduce:block"/>'));
  assert.match(art, /^<svg [^>]*data-depth="0\.84 -0\.84" data-built="[\d.]+" data-sway="[\d. ]+">/);
  assert.ok(text(html).includes(" Design physical products with AI "));
  // The named apps are the row, the first chosen; every other is under Other. Each has its panel and its steps.
  const radios = [...html.matchAll(/<input type="radio" id="cf-agent-([a-z-]+)"([^>]*)>/g)];
  assert.deepEqual(radios.map(([, id]) => id), agents.map(({ id }) => id));
  assert.deepEqual(radios.filter(([, , rest]) => rest.includes(' checked=""')).map(([, id]) => id), [agents[0].id]);
  assert.deepEqual(radios.filter(([, , rest]) => rest.includes(' data-more=""')).map(([, id]) => id),
    agents.filter(({ tab }) => !tab).map(({ id }) => id));
  assert.deepEqual(agents.filter(({ tab }) => tab).map(({ name }) => name), ["Claude", "Claude Code", "ChatGPT", "Codex", "Cursor"]);
  for (const agent of agents) {
    assert.ok(html.includes(`<div data-panel="${agent.id}"`), agent.id);
    assert.ok(html.includes(`<div popover="auto" id="cf-how-${agent.id}" role="dialog"`), agent.id);
    // Its steps are a link that works with no script: the install guide, at the app.
    assert.ok(html.includes(`<a href="/install#${agent.id}" data-popup="cf-how-${agent.id}"`), agent.id);
  }
  // A chat app's action adds the MCP server; a coding agent's is a prompt to copy and send.
  assert.ok(html.includes(`<a href="${claudeConnectorLink(MCP_URL).replace(/&/g, "&amp;")}"`));
  assert.ok(text(html).includes(" Copy and send this to Claude Code "));
  assert.match(html, /<button type="button" hidden="" data-copy=""/);
  assert.ok(html.includes(`<span data-copy-text="" class="whitespace-pre select-all">${MCP_URL}</span>`));
});

test("under the first screen are the homepage's Features, every one, and no install guide", () => {
  const html = site.landing;
  const features = [...html.matchAll(/<a href="(https:\/\/www\.texttocad\.dev\/docs\/[^"]+)"[^>]*>([^<]+)<svg/g)]
    .map(([, href, name]) => [name, href]);
  assert.deepEqual(features, load(join(DOCS, "src", "lib", "content.ts")).features
    .map(({ name, page }) => [name, `https://www.texttocad.dev${page}`]));
  assert.ok(features.length >= 8);
  assert.match(html, /<ul [^>]*data-features=""/);
  for (const absent of ["Community", "Contributing", "Shop", "100% open source", "hero-wordmark", "<canvas", 'id="install"',
    "WORKS WITH THESE AGENTS"]) {
    assert.ok(!html.includes(absent), absent);
  }
});

test("the install guide gives every app docs/install.md names its route, and the chatbots the MCP server", () => {
  assert.ok(apps.length >= 10, apps.join(", "));
  const page = site.install;
  const words = text(page);
  assert.ok(page.includes('<h1 class="text-3xl font-semibold tracking-tight text-foreground">Connect your agent</h1>'));
  for (const name of apps) assert.ok(words.includes(` ${name} `), name);
  // A part for every app of the guide, at the address the landing page's steps link.
  assert.deepEqual([...page.matchAll(/<section id="([a-z-]+)"/g)].map(([, id]) => id), agents.map(({ id }) => id));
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
  assert.ok(words.includes(LOGIN));
  for (const bot of ["Claude", "ChatGPT", "Another chat app"]) assert.ok(words.includes(` ${bot} `), bot);
  assert.ok(page.includes(`<span data-copy-text="" class="whitespace-pre select-all">${MCP_URL}</span>`));
});

test("the guide the pages show is the one the viewer is given: the apps, each with its action, steps and first prompt", () => {
  assert.equal(shown.address, MCP_URL);
  assert.deepEqual(readConnectGuide(site.connect), shown);
  for (const agent of agents) {
    assert.ok(["open", "steps", "send"].includes(agent.action.kind), agent.id);
    assert.ok(agent.steps.length >= 2 && agent.ask.text, agent.id);
  }
  // A coding agent takes the plugin and signs the computer in; a chat app adds the MCP server.
  for (const agent of agents.filter(({ kind }) => kind === "coding")) assert.ok(JSON.stringify(agent.steps).includes(LOGIN), agent.id);
  for (const agent of agents.filter(({ kind }) => kind === "chat")) assert.ok(JSON.stringify(agent.steps).includes(MCP_URL), agent.id);
});

// The guide's making (apps/docs/src/cad-fun/connect-guide.ts), on routes of its own.
const MCP = "https://mcp.example.test/mcp";
const code = (language, lines) => ({ kind: "code", language, code: lines });
const routes = {
  cad: "uv tool install cad",
  everywhere: { sh: "curl -fsSL https://example.test/install.sh | sh", powershell: "irm https://example.test/install.ps1 | iex" },
  apps: [
    { name: "Claude Code", id: "claude-code", blocks: [code("bash", "claude plugin marketplace add x\nclaude plugin install y")] },
    { name: "Codex", id: "codex", blocks: [
      { kind: "heading", text: "Codex app" },
      { kind: "paragraph", content: [{ kind: "text", text: "It is in the " }, { kind: "link", text: "directory", href: "https://directory.example.test/plugin" }] },
      { kind: "list", items: [] },
      code("bash", "codex plugin add y"),
    ] },
    { name: "Cursor", id: "cursor", blocks: [code("bash", "git clone z")] },
    { name: "Typed", id: "typed", blocks: [{ kind: "paragraph", content: [{ kind: "text", text: "Type this:" }] }, code("text", "/plugins install z")] },
    { name: "Other agents", id: "other-agents", blocks: [{ kind: "table", head: [], rows: [] }, code("bash", "cp -R skills ~/.x")] },
  ],
};
const made = connectGuide({ mcpUrl: MCP, login: "cad login https://example.test", routes });
const one = (id) => made.agents.find((candidate) => candidate.id === id);

test("the guide names its row's apps first, in the row's order, then the others and the chat app of no name", () => {
  assert.deepEqual(made.agents.map(({ id, tab }) => [id, tab]), [["claude", true], ["claude-code", true], ["chatgpt", true],
    ["codex", true], ["cursor", true], ["typed", false], ["other-agents", false], ["mcp", false]]);
  assert.throws(() => connectGuide({ mcpUrl: MCP, routes: { ...routes, apps: routes.apps.slice(0, 2) } }), /names no cursor/);
  assert.deepEqual(readConnectGuide(JSON.stringify(made)), made);
});

test("a chat app adds the MCP server: Claude by its add-a-connector screen, the others by the address", () => {
  const claude = one("claude");
  assert.equal(claude.action.kind, "open");
  assert.equal(claude.action.href, claudeConnectorLink(MCP));
  assert.equal(claude.action.href, "https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=cad.fun"
    + "&connectorUrl=https%3A%2F%2Fmcp.example.test%2Fmcp");
  assert.equal(claude.ask.text, CHAT_ASK);
  assert.equal(claude.ask.open.href, `https://claude.ai/new?q=${encodeURIComponent(CHAT_ASK)}`);
  assert.equal(one("chatgpt").ask.open.href, `https://chatgpt.com/?q=${encodeURIComponent(CHAT_ASK)}`);
  for (const id of ["claude", "chatgpt", "mcp"]) {
    assert.equal(one(id).kind, "chat");
    assert.ok(one(id).steps.some((step) => step.copy?.some((copy) => copy.text === MCP)), id);
  }
  assert.equal(one("chatgpt").action.kind, "steps");
  assert.equal(one("mcp").ask.open, undefined);
});

test("a coding agent takes the plugin by a prompt of its own commands, cad and the sign-in", () => {
  const claude = one("claude-code");
  assert.equal(claude.action.kind, "send");
  assert.equal(claude.action.to, "Claude Code");
  for (const said of ["claude plugin marketplace add x", "claude plugin install y", "`uv tool install cad`",
    "`cad login https://example.test`", "restart Claude Code"]) assert.ok(claude.action.text.includes(said), said);
  // Its first model's prompt asks for the model, and carries the set-up for an agent that has none.
  assert.match(claude.ask.text, /^Design a phone stand/);
  assert.ok(claude.ask.text.includes("`cad push`") && claude.ask.text.includes("claude plugin install y"));
  assert.deepEqual(claude.steps.map((step) => [step.title, step.route ?? false]), [["Install the plugin", true], ["Install cad", false],
    ["Sign in to cad.fun", false], ["Ask for a model", false]]);
  assert.equal(one("cursor").action.text.includes("run `git clone z`"), true);
});

test("an app that lists the plugin leads to its directory, its commands beside it", () => {
  const codex = one("codex");
  assert.deepEqual(codex.action, { kind: "open", label: "Add text-to-cad to Codex", short: "Add to Codex", href: "https://directory.example.test/plugin" });
  assert.equal(codex.steps[0].link.href, "https://directory.example.test/plugin");
  assert.equal(codex.steps[1].copy[0].text, "codex plugin add y");
  assert.deepEqual(codex.steps.map((step) => step.route ?? false), [true, true, false, false]);
  assert.ok(codex.steps[2].copy[0].text.includes("`cad login https://example.test`"));
});

test("an app whose command is typed inside it shows the command, and an agent of skills alone the one-line install", () => {
  const typed = one("typed");
  assert.equal(typed.action.kind, "steps");
  assert.deepEqual(typed.steps[0].copy.map((copy) => copy.text), ["/plugins install z"]);
  assert.ok(typed.ask.text.includes("I add the plugin to Typed myself"));
  const other = one("other-agents");
  assert.equal(other.action.to, "your agent");
  assert.ok(other.action.text.includes(routes.everywhere.sh) && other.action.text.includes(routes.everywhere.powershell));
  assert.ok(!other.action.text.includes("cp -R") && !other.action.text.includes("uv tool install cad"));
  assert.throws(() => connectGuide({ mcpUrl: MCP, routes: { ...routes, apps: [...routes.apps, { name: "None", id: "none", blocks: [] }] } }), /None no command/);
});

test("its stylesheet draws every choice the tabs offer, and the dark theme by the system's", () => {
  for (const { id } of agents) {
    assert.ok(site.css.includes(`:has(#cf-agent-${id}:checked)`), id);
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

test("the pages name the service at the origin they are rendered for: its MCP server, and the sign-in command", async () => {
  assert.equal(MCP_URL, "https://cad.fun/mcp");
  assert.equal(LOGIN, "cad login");
  const origin = "https://stage.example.com";
  const other = await renderSite({ origin });
  assert.equal(JSON.parse(other.connect).address, `${origin}/mcp`);
  assert.ok(other.install.includes(`cad login ${origin}`));
  assert.ok(!other.landing.includes("https://cad.fun/mcp") && !other.connect.includes("https://cad.fun/mcp"));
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
  assert.equal(readFileSync(PALETTE_MODULE, "utf8"), paletteModule(), "pages/palette.ts is behind the palette: run render.mjs --palette");
  const { LIGHT, DARK } = load(PALETTE_MODULE);
  for (const [declared, selector] of [[LIGHT, ":root, .light {"], [DARK, "\n.dark {"]]) {
    const at = palette.indexOf(selector);
    const block = palette.slice(at, palette.indexOf("\n}\n", at));
    for (const [, name, value] of block.matchAll(/(--[a-z-]+):\s*([^;]+);/g)) assert.ok(declared.includes(`${name}:${value};`) || declared.endsWith(`${name}:${value}`), name);
  }
  const shell = readFileSync(join(import.meta.dirname, "pages", "page.ts"), "utf8");
  assert.ok(shell.includes('import { DARK, LIGHT } from "./palette";'));
  assert.doesNotMatch(shell.slice(shell.indexOf("const STYLE")), /#[0-9a-f]{3,6}\b|oklch\(/i, "the shell's style names no colour of its own");
  const github = load(join(DOCS, "src", "lib", "github.ts"));
  assert.ok(shell.includes(`export const GITHUB_URL = "${github.GITHUB_REPO_URL}";`));
  assert.ok(shell.includes(`export const DISCORD_URL = "${github.normalizeDiscordUrl("")}";`));
});
