// The guide to connecting an agent, as the site's build makes it for the viewer's home (render.mjs) and as the site
// draws it (apps/docs/src/cad-fun/: the homepage's tabs and /install, rendered here with React as the site's build
// renders them), and the service's pages held to the site's colours, links and logo.
// Run by `npm --prefix apps/hosted test`.

import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { test } from "node:test";

import { readConnectGuide } from "../../../packages/core/src/connect/index.js";
import { BRAND, BRAND_FILES, DOCS, FRAME_MODULE, frameModule, GUIDE, ICON_FILES, INSTALL_GUIDE, load, loginCommand, mcpUrl,
  PALETTE, PALETTE_MODULE, paletteModule, renderSite } from "./render.mjs";

const site = renderSite();
const MCP_URL = mcpUrl();
const LOGIN = loginCommand();
const loaded = new Map();
const { CHAT_ASK, claudeConnectorLink, connectGuide } = load(GUIDE, loaded);
const shown = JSON.parse(site.connect);
const { agents } = shown;
const guide = readFileSync(INSTALL_GUIDE, "utf8");
const apps = [...guide.slice(guide.indexOf("## Install by hand"), guide.indexOf("\n## ", guide.indexOf("## Install by hand") + 1))
  .matchAll(/^### (.+)$/gm)].map(([, name]) => name);
const text = (html) => html.replace(/<style>[^<]*<\/style>/g, " ").replace(/<[^>]+>/g, " ").replace(/&#x27;|&#39;/g, "'").replace(/&amp;/g, "&").replace(/\s+/g, " ");

// The site's own drawing of the guide: its components, rendered to HTML as the site's build renders them.
const docsRequire = createRequire(join(DOCS, "package.json"));
const { createElement } = docsRequire("react");
const { renderToStaticMarkup } = docsRequire("react-dom/server");
const { parseInstallRoutes } = load(join(DOCS, "src", "cad-fun", "install-routes.ts"), loaded);
const { ConnectTabs, chosenRules } = load(join(DOCS, "src", "cad-fun", "connect.tsx"), loaded);
const { ConnectGuidePage } = load(join(DOCS, "src", "cad-fun", "install-guide.tsx"), loaded);
const tabs = renderToStaticMarkup(createElement(ConnectTabs, { guide: shown }));
const install = renderToStaticMarkup(createElement(ConnectGuidePage, { guide: shown, routes: parseInstallRoutes(guide) }));

test("the site's tabs are the guide's apps, each with its one action, and work with no script", () => {
  const html = tabs;
  assert.doesNotMatch(html, /<script|\son[a-z]+=|javascript:/i);
  for (const [, href] of html.matchAll(/<image href="([^"]+)"/g)) assert.match(href, /^\/agents\/[a-z0-9-]+\.svg$/);
  // The named apps are the row, the first chosen; every other is under Other. Each has its panel and its steps.
  const radios = [...html.matchAll(/<input type="radio" id="cf-agent-([a-z-]+)"([^>]*)>/g)];
  assert.deepEqual(radios.map(([, id]) => id), agents.map(({ id }) => id));
  assert.deepEqual(radios.filter(([, , rest]) => rest.includes(' checked=""')).map(([, id]) => id), [agents[0].id]);
  assert.deepEqual(radios.filter(([, , rest]) => rest.includes(' data-more=""')).map(([, id]) => id),
    agents.filter(({ tab }) => !tab).map(({ id }) => id));
  assert.deepEqual(agents.filter(({ tab }) => tab).map(({ name }) => name), ["Claude", "Claude Code", "ChatGPT", "Codex", "Cursor"]);
  const rules = chosenRules(shown);
  assert.ok(html.includes(`<style>${rules}</style>`));
  for (const agent of agents) {
    assert.ok(html.includes(`<div data-panel="${agent.id}"`), agent.id);
    assert.ok(html.includes(`<div popover="auto" id="cf-how-${agent.id}" role="dialog"`), agent.id);
    // Its steps are a link that works with no script: the connect guide, at the app.
    assert.ok(html.includes(`<a href="/install#${agent.id}" data-popup="cf-how-${agent.id}"`), agent.id);
    // What is chosen is shown by a rule that names the app's own button.
    assert.ok(rules.includes(`[data-connect]:has(#cf-agent-${agent.id}:checked) [data-panel="${agent.id}"]{visibility:visible}`), agent.id);
  }
  // A chat app's action adds the MCP server; a coding agent's is a prompt to copy and send.
  assert.ok(html.includes(`<a href="${claudeConnectorLink(MCP_URL).replace(/&/g, "&amp;")}"`));
  assert.ok(text(html).includes(" Copy and send this to Claude Code "));
  assert.match(html, /<button type="button" hidden="" data-copy=""/);
  assert.ok(html.includes(`<span data-copy-text="" class="whitespace-pre select-all">${MCP_URL}</span>`));
});

test("any agent's action is the one-line install, as each system takes it, the first shown until another is chosen", () => {
  const any = agents.find(({ action }) => action.kind === "run");
  assert.deepEqual([any.id, any.name, agents.filter(({ tab }) => !tab)[0].id], ["other-agents", "Any agent", "other-agents"]);
  assert.deepEqual(any.action.commands.map(({ system, text: command, prompt }) => [system, command, prompt]), [
    ["macOS / Linux", "curl -fsSL https://texttocad.dev/install.sh | sh", "$"],
    ["Windows", "irm https://www.texttocad.dev/install.ps1 | iex", ">"]]);
  // The commands are the install guide's own first two, never a copy kept in a component.
  for (const { text: command } of any.action.commands) assert.ok(guide.includes(`\n${command}\n`), command);
  const panel = tabs.slice(tabs.indexOf('<div data-panel="other-agents"'), tabs.indexOf('<div data-panel="', tabs.indexOf('<div data-panel="other-agents"') + 1));
  const systems = [...panel.matchAll(/<input type="radio" id="(cf-os-panel-other-agents-\d)"([^>]*)>/g)];
  assert.deepEqual(systems.map(([, id, rest]) => [id, rest.includes(' checked=""')]),
    [["cf-os-panel-other-agents-0", true], ["cf-os-panel-other-agents-1", false]]);
  for (const [, id] of systems) {
    assert.ok(panel.includes(`data-run-command="${id}"`), id);
    assert.ok(chosenRules(shown).includes(`[data-run]:has(#${id}:checked) [data-run-command="${id}"]{visibility:inherit}`), id);
  }
  assert.ok(text(panel).includes(" macOS / Linux ") && text(panel).includes(" Windows ") && text(panel).includes(" How to connect? "));
});

test("the connect guide gives every app docs/install.md names its route, and the chatbots the MCP server", () => {
  assert.ok(apps.length >= 10, apps.join(", "));
  const page = install;
  const words = text(page);
  assert.ok(page.includes('<h1 class="text-3xl font-semibold tracking-tight text-foreground">Connect your agent</h1>'));
  for (const name of apps.filter((name) => name !== "Other agents")) assert.ok(words.includes(` ${name} `), name);
  assert.ok(words.includes(" Any agent "));
  // A part for every app of the guide, at the address the homepage's steps link.
  assert.deepEqual([...page.matchAll(/<section id="([a-z-]+)"/g)].map(([, id]) => id), agents.map(({ id }) => id));
  // Its links to the repository's install guide are the site's own page of it.
  assert.ok(page.includes('<a href="/docs/install"'));
  assert.doesNotMatch(page, /https:\/\/www\.texttocad\.dev\/docs/);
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
    assert.ok(["open", "steps", "send", "run"].includes(agent.action.kind), agent.id);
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
    ["codex", true], ["cursor", true], ["other-agents", false], ["typed", false], ["mcp", false]]);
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
  assert.equal(other.name, "Any agent");
  assert.deepEqual(other.action, { kind: "run", commands: [
    { system: "macOS / Linux", text: routes.everywhere.sh, label: "Copy the install command", prompt: "$" },
    { system: "Windows", text: routes.everywhere.powershell, label: "Copy the install command for PowerShell", prompt: ">" }] });
  // Its first prompt carries the command for an agent to run, and no other app's route.
  assert.ok(other.ask.text.includes(routes.everywhere.sh) && other.ask.text.includes(routes.everywhere.powershell));
  assert.ok(!other.ask.text.includes("cp -R") && !other.ask.text.includes("uv tool install cad"));
  assert.throws(() => connectGuide({ mcpUrl: MCP, routes: { ...routes, apps: [...routes.apps, { name: "None", id: "none", blocks: [] }] } }), /None no command/);
});

test("the site and the service's pages wear the one palette and the one logo, and link the same GitHub and Discord", () => {
  const palette = readFileSync(PALETTE, "utf8");
  // The site keeps no colour of its own: it imports the palette, and declares none of its colours.
  const globals = readFileSync(join(DOCS, "src", "app", "globals.css"), "utf8");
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
  // The logo and the icons the service's pages name are the site's own files, which the build copies beside them.
  for (const name of BRAND_FILES) assert.ok(existsSync(join(BRAND, name)), name);
  for (const name of ICON_FILES) assert.ok(existsSync(join(DOCS, "public", name)), name);
  const worn = load(join(import.meta.dirname, "pages", "frame.ts")).frame();
  const pages = ["page.ts", "logo.ts"].map((name) => readFileSync(join(import.meta.dirname, "pages", name), "utf8")).join("")
    + Object.values(worn.headers).join("") + worn.icons;
  const named = [...pages.matchAll(/(?:src|href)="\/(brand\/[a-z-]+\.svg|favicon\.[a-z]+)"/g)].map(([, name]) => name);
  assert.ok(named.length >= 5);
  for (const name of named) assert.ok([...BRAND_FILES.map((file) => `brand/${file}`), ...ICON_FILES].includes(name), name);
});

test("the pages the function writes itself wear the site's frame: its one stylesheet, named by its hash, its header and its footer", () => {
  // The service carries the frame as the build writes it out, and nothing else of a look.
  assert.equal(readFileSync(FRAME_MODULE, "utf8"), frameModule(), "cad_fun/auth/frame.py is behind the frame: run render.mjs --frame");
  const loaded = new Map();
  const made = load(join(import.meta.dirname, "pages", "frame.ts"), loaded).frame();
  const frame = load(join(import.meta.dirname, "pages", "page.ts"), loaded);
  // Its stylesheet is the site's own pages', whole and first, then what these pages add: in the palette's colours.
  assert.ok(made.style.startsWith(`${frame.STYLE}\n.site-stage{`));
  const source = readFileSync(join(import.meta.dirname, "pages", "frame.ts"), "utf8");
  const added = source.slice(source.indexOf("const STYLE = `"), source.indexOf("`;", source.indexOf("const STYLE = `")));
  assert.ok(added.includes(".site-card{") && added.includes(".panel.danger{"));
  assert.doesNotMatch(added, /#[0-9a-f]{3,6}\b|oklch\(/i, "the frame's style names no colour of its own");
  assert.doesNotMatch(made.style, /<\/style|url\(|@import|@font-face/i, "the style reaches for nothing");
  // A button's focus ring is written after each kind of button, so no kind's own edge or shadow puts it out.
  const ring = made.style.indexOf(".site-text :is(button,a.btn):focus-visible{");
  for (const kind of ["primary", "danger"]) {
    assert.ok(ring > made.style.lastIndexOf(`.site-text :is(button,a.btn).${kind}`), kind);
  }
  // What names it in a page's policy is its SHA-256, as a browser takes it.
  const hash = createHash("sha256").update(made.style).digest("base64");
  assert.ok(readFileSync(FRAME_MODULE, "utf8").includes(`STYLE_SOURCE = "'sha256-${hash}'"`));
  // The header is the site's for each reader, the footer the site's; no part runs a script or carries a style.
  assert.deepEqual(Object.keys(made.headers), ["visitor", "member", "plain"]);
  for (const [kind, text] of Object.entries(made.headers)) {
    assert.equal(text, frame.header(kind).text, kind);
    assert.ok(text.includes('<a class="site-home" href="/" aria-label="text-to-cad home"><img class="site-mark" src="/brand/logo-c.svg"'), kind);
  }
  assert.ok(made.headers.visitor.includes(">Sign in</a>") && made.headers.member.includes('href="/home">Dashboard</a>'));
  assert.ok(!made.headers.plain.includes("Sign in") && !made.headers.plain.includes("Dashboard"));
  assert.equal(made.footer, frame.SITE_FOOTER.text);
  for (const part of [...Object.values(made.headers), made.footer, made.icons, made.github, made.google]) {
    assert.doesNotMatch(part, /<script|\son[a-z]+=|style=|<link[^>]+stylesheet/i);
  }
  // The pages carry no style of their own (the frame's, written once into each, is the only one), and every class
  // they name is one the stylesheet draws.
  const service = join(import.meta.dirname, "..", "service", "cad_fun");
  const written = ["auth/basics.py", "auth/pages.py", "auth/routes.py", "page.py"].map((name) => {
    const python = readFileSync(join(service, name), "utf8");
    const [before, after, more] = python.split("<style>{frame.STYLE}</style>");
    assert.ok(name === "auth/basics.py" ? after !== undefined && more === undefined : after === undefined, name);
    assert.doesNotMatch(before + (after ?? ""), /<style|style=|Canvas|GrayText/, name);
    return python;
  }).join("");
  const classes = new Set([...written.matchAll(/class=\\?"([a-z -]+)\\?"/g)].flatMap(([, names]) => names.split(" ")));
  for (const name of ["primary", "btn", "ways", "stack", "acts", "who", "rows", "make", "sure", "notice", "lead", "site-card"]) {
    assert.ok(classes.has(name), name);
  }
  for (const name of [...classes, "panel", "danger", "warn", "link"]) {
    assert.match(made.style, new RegExp(`\\.${name}(?![a-z-])`), `the stylesheet draws .${name}`);
  }
});

test("the guide names the service at the origin it is made for: its MCP server, and the sign-in command", () => {
  assert.equal(MCP_URL, "https://cad.fun/mcp");
  assert.equal(LOGIN, "cad login");
  const origin = "https://stage.example.com";
  const other = renderSite({ origin }).connect;
  assert.equal(JSON.parse(other).address, `${origin}/mcp`);
  assert.ok(other.includes(`cad login ${origin}`));
  assert.ok(!other.includes("https://cad.fun/mcp"));
  // The site's own pages make the same guide from the same origin (its build's NEXT_PUBLIC_SITE_URL).
  const guide = readFileSync(join(DOCS, "src", "cad-fun", "site-guide.ts"), "utf8");
  assert.ok(guide.includes("export const MCP_URL = `${siteConfig.origin}/mcp`;"));
  assert.ok(guide.includes('siteConfig.origin === DEFAULT_SITE_ORIGIN ? "cad login" : `cad login ${siteConfig.origin}`'));
  assert.ok(readFileSync(join(DOCS, "src", "lib", "site.ts"), "utf8").includes('export const DEFAULT_SITE_ORIGIN = "https://cad.fun";'));
});
