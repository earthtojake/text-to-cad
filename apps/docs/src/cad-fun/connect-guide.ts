import type { ConnectAgent, ConnectCommand, ConnectCopy, ConnectGuide, ConnectStep } from "@cad/core/connect";

import type { AppRoute, Block, InstallRoutes } from "@/cad-fun/install-routes";

/**
 * The guide to connecting an agent, the one the site's pages and the service's home are drawn from
 * (`@cad/core/connect` is its shape): every agent app, and for each its one action, the steps behind it and the first
 * thing to ask it. A coding agent gets the text-to-cad plugin (from the app's own plugin directory where it lists it,
 * else by its commands; any other agent by the one command that installs it everywhere) and signs in with
 * `cad login`; a chat app adds the service's MCP server, cad.fun, as a connector. `connectGuide` makes it from the facts its
 * caller read: the MCP server's address, the sign-in command, and the plugin's install routes, app by app
 * (`parseInstallRoutes`). Pure: it reads no file.
 */

/** The service's name, as an app's connector is named. */
export const SERVICE = "cad.fun";

// The apps a page names in its row, in order; every other app is under Other.
const NAMED = ["claude", "claude-code", "chatgpt", "codex", "cursor"];
// What a page calls the route of the agents the install guide names no command for: the one command, for any agent.
const ANY = "Any agent";
// An app's picture among the service's (`/agents/<icon>.svg`); an app with none shows its initials.
const ICONS: Record<string, string> = {
  claude: "claude-code", "claude-code": "claude-code", chatgpt: "codex", codex: "codex", cursor: "cursor",
  "gemini-cli": "gemini", "grok-build": "grok", antigravity: "antigravity", "factory-droid": "droid",
  "github-copilot-cli": "copilot",
};

/** Claude's add-a-custom-connector screen, filled in with the service's name and its MCP server's address. */
export function claudeConnectorLink(mcpUrl: string) {
  return `https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=${encodeURIComponent(SERVICE)}`
    + `&connectorUrl=${encodeURIComponent(mcpUrl)}`;
}
/** A new chat in Claude with `prompt` in its field, to read and send. */
export const claudeChatLink = (prompt: string) => `https://claude.ai/new?q=${encodeURIComponent(prompt)}`;
/** A new chat in ChatGPT with `prompt` in its field. */
export const chatgptChatLink = (prompt: string) => `https://chatgpt.com/?q=${encodeURIComponent(prompt)}`;
/** Where ChatGPT takes a custom MCP server. */
export const CHATGPT_PLUGINS = "https://chatgpt.com/plugins";

// The first model: small, printable, and every step one the tools do (build, the manufacturing check, the view).
const MODEL = "a phone stand: one 3D-printable piece that holds a phone at 65 degrees, with a slot for a charging cable";
/** What to ask a chat app that has the connector. */
export const CHAT_ASK = `Design ${MODEL}. Build it on ${SERVICE}, check that it can be printed, and show it to me.`;

const indented = (commands: string[]) => commands.flatMap((command) => command.split("\n")).map((line) => `   ${line}`).join("\n");
const signIn = (login: string) => `Sign in to ${SERVICE}: run \`${login}\`. It says a page and a code: give me both, and when I `
  + `say I have allowed it, run \`${login}\` again to finish.`;

/** The prompt that has a coding agent set itself up: the plugin by its commands, cad (`cad` null where the plugin's
 * command installs it), and the sign-in. */
function setupPrompt({ name, plugin, cad, login }: { name: string; plugin: string; cad: string | null; login: string }) {
  const steps = [plugin,
    ...(cad ? [`Install cad, the command the plugin's skills run on: run \`${cad}\` (skip this if \`cad --version\` answers).`] : []),
    signIn(login)];
  return [
    `Set up text-to-cad and ${SERVICE}, so you can design parts for me and put them in my ${SERVICE} account.`,
    ...steps.map((step, at) => `${at + 1}. ${step}`),
    `Then tell me to restart ${name}, so it loads the plugin.`,
  ].join("\n");
}
/** The prompt that signs a coding agent in, for an app whose plugin a person adds by hand. */
const signInPrompt = ({ cad, login }: { cad: string; login: string }) => `Install cad if \`cad --version\` does not answer (run \`${cad}\`). Then `
  + `${signIn(login).replace(/^Sign in/, "sign in")}`;
/** The prompt that asks a coding agent for the first model, and has it set itself up first where it has not. */
function askPrompt({ name, setup, login }: { name: string; setup: string | null; login: string }) {
  return [
    `Design ${MODEL}. Check that it can be printed, then run \`cad push\` on its file so it is in my ${SERVICE} account.`,
    `If \`cad push\` asks you to sign in, run \`${login}\`: it says a page and a code. Give me both, and when I say I have `
      + `allowed it, run it again.`,
    "",
    setup ? `If you do not have text-to-cad's skills yet, do this first, then have me restart ${name} and send you this again:`
      : `If you do not have text-to-cad's skills yet, tell me: I add the plugin to ${name} myself.`,
    ...(setup ? [setup.split("\n").slice(1, -1).join("\n")] : []),
  ].join("\n");
}

const codes = (blocks: Block[], language: string) => blocks.flatMap((block) => (
  block.kind === "code" && block.language === language ? [block.code] : []));
function linked(blocks: Block[]) {
  for (const part of blocks.flatMap((block) => (block.kind === "paragraph" ? block.content : []))) {
    // An app's listing is another site's page: a link to the guide's own heading is not one.
    if (part.kind === "link" && part.href.startsWith("https://")) return part.href;
  }
  return null;
}

type Facts = { cad: string; login: string; everywhere: InstallRoutes["everywhere"] };

/** A coding agent, from its route in the install guide. */
function codingAgent(route: AppRoute, { cad, login, everywhere }: Facts): ConnectAgent {
  const { id, name } = route;
  const listing = linked(route.blocks);
  const shell = codes(route.blocks, "bash");
  const typed = codes(route.blocks, "text");
  const skillsAlone = route.blocks.some((block) => block.kind === "table");
  const account: ConnectStep = { title: `Sign in to ${SERVICE}`, text: `It shows a code and opens a page of ${SERVICE}, where you sign in and allow the code. Your account is made the first time you sign in.`,
    copy: [{ text: login, label: "Copy the sign-in command", prompt: "$" }] };
  const tool: ConnectStep = { title: "Install cad", text: "The plugin's skills and `cad login` run on it.",
    copy: [{ text: cad, label: "Copy the command that installs cad", prompt: "$" }] };
  const ask: ConnectStep = { title: "Ask for a model", text: `${skillsAlone ? "Your agent" : name} builds it on your computer. `
    + `\`cad push FILE\` puts it in your account on ${SERVICE}, where it opens in your browser.` };
  const base = { id, name, kind: "coding" as const, icon: ICONS[id] ?? null, tab: NAMED.includes(id) };
  const who = skillsAlone ? "your agent" : name;

  if (skillsAlone) {
    // An agent that takes the skills alone: the one command that installs them in every app it finds.
    const setup = setupPrompt({ name: who, cad: null, login,
      plugin: `Install text-to-cad's skills: run \`${everywhere.sh}\` (on Windows, in PowerShell: \`${everywhere.powershell}\`). `
        + "It installs cad, and the plugin or its skills in every agent app it finds." });
    // Its action is the command itself, as each system takes it: a person's to run, in a terminal.
    const commands: ConnectCommand[] = [
      { system: "macOS / Linux", text: everywhere.sh, label: "Copy the install command", prompt: "$" },
      { system: "Windows", text: everywhere.powershell, label: "Copy the install command for PowerShell", prompt: ">" },
    ];
    return { ...base, name: ANY, title: "Install text-to-cad in any agent", action: { kind: "run", commands },
      ask: { to: who, text: askPrompt({ name: who, setup, login }) },
      steps: [
        { title: "Install text-to-cad", text: "One command installs cad and the plugin, or its skills, in every agent app on your computer.",
          copy: commands.map(({ text, label, prompt }) => ({ text, label, prompt })) },
        account, ask,
      ] };
  }
  if (shell.length) {
    const lines = shell.flatMap((command) => command.split("\n"));
    const setup = setupPrompt({ name, cad, login, plugin: lines.length === 1
      ? `Install the text-to-cad plugin for ${name}: run \`${lines[0]}\`.`
      : `Install the text-to-cad plugin for ${name}. Run:\n${indented(shell)}` });
    const byHand: ConnectStep = { title: listing ? "Or install it from text-to-cad's repository" : "Install the plugin", route: true,
      ...(listing ? {} : { text: `In a terminal, then restart ${name}:` }),
      copy: [{ text: shell.join("\n"), label: `Copy the commands that install the plugin in ${name}`, prompt: "$" }] };
    if (!listing) {
      return { ...base, title: `Set up ${SERVICE} in ${name}`, action: { kind: "send", to: name, text: setup },
        ask: { to: name, text: askPrompt({ name, setup, login }) }, steps: [byHand, tool, account, ask] };
    }
    // The app lists the plugin: its directory first, the commands beside it.
    return { ...base, title: `Add text-to-cad to ${name}`,
      action: { kind: "open", label: `Add text-to-cad to ${name}`, short: `Add to ${name}`, href: listing },
      ask: { to: name, text: askPrompt({ name, setup, login }) },
      steps: [
        { title: "Add the plugin", route: true, text: `text-to-cad is in ${name}'s plugin directory: find it there and add it.`,
          link: { label: `Open ${name}'s plugin directory`, href: listing } },
        byHand,
        { title: `Sign in to ${SERVICE}`, text: `Send ${name} this:`,
          copy: [{ text: signInPrompt({ cad, login }), label: `Copy the sign-in prompt for ${name}`, lines: true }] },
        ask,
      ] };
  }
  if (!typed.length) throw new Error(`The install guide gives ${name} no command a page can show.`);
  // The app's own command, typed inside it: a person's to enter.
  return { ...base, title: `Add text-to-cad to ${name}`,
    action: { kind: "steps", label: `Add text-to-cad to ${name}`, short: `Add to ${name}` },
    ask: { to: name, text: askPrompt({ name, setup: null, login }) },
    steps: [
      { title: "Add the plugin", route: true, text: `Type this inside ${name}:`,
        copy: [{ text: typed.join("\n"), label: `Copy the command that installs the plugin in ${name}` }] },
      { title: `Sign in to ${SERVICE}`, text: `Send ${name} this:`,
        copy: [{ text: signInPrompt({ cad, login }), label: `Copy the sign-in prompt for ${name}`, lines: true }] },
      ask,
    ] };
}

/** The chat apps: each adds the MCP server at `mcpUrl` as a connector and signs in there. */
function chatAgents(mcpUrl: string): ConnectAgent[] {
  const address = (label: string): ConnectCopy[] => [{ text: mcpUrl, label }];
  const allowed = (name: string) => `Sign in to ${SERVICE} and allow ${name} to use your account. Your account is made the first time you sign in.`;
  const built = (name: string): ConnectStep => ({ title: "Ask for a model",
    text: `${name} writes it and builds it on ${SERVICE}, then shows it in the chat where it can, or gives you its link.` });
  return [
    { id: "claude", name: "Claude", kind: "chat", icon: ICONS.claude, tab: true, title: `Connect ${SERVICE} to Claude`,
      action: { kind: "open", label: `Add ${SERVICE} to Claude`, short: "Add to Claude", href: claudeConnectorLink(mcpUrl) },
      ask: { to: "Claude", text: CHAT_ASK, open: { label: "Ask Claude to make a model", href: claudeChatLink(CHAT_ASK) } },
      steps: [
        { title: "Open Claude's connectors", text: "On claude.ai or in Claude Desktop: Customize, then Connectors." },
        { title: "Add a custom connector", text: `Name it ${SERVICE} and paste this address:`, copy: address("Copy the connector's address for Claude") },
        { title: "Connect and sign in", text: allowed("Claude") },
        built("Claude"),
      ] },
    { id: "chatgpt", name: "ChatGPT", kind: "chat", icon: ICONS.chatgpt, tab: true, title: `Connect ${SERVICE} to ChatGPT`,
      action: { kind: "steps", label: `Add ${SERVICE} to ChatGPT`, short: "Add to ChatGPT" },
      ask: { to: "ChatGPT", text: CHAT_ASK, open: { label: "Ask ChatGPT to make a model", href: chatgptChatLink(CHAT_ASK) } },
      steps: [
        { title: "Open ChatGPT's plugins", text: "On chatgpt.com, in a browser.", link: { label: "Open chatgpt.com/plugins", href: CHATGPT_PLUGINS } },
        { title: "Add a custom MCP server", text: `Press +, then Add custom MCP server. Name it ${SERVICE} and paste this address as its server URL:`,
          copy: address("Copy the MCP server's address for ChatGPT") },
        { title: "Choose OAuth and sign in", text: `Choose OAuth as its authentication and create it. ${allowed("ChatGPT")}` },
        built("ChatGPT"),
      ] },
    { id: "mcp", name: "Another chat app", kind: "chat", icon: null, tab: false, title: `Connect ${SERVICE} to another app`,
      action: { kind: "steps", label: `Add ${SERVICE} to your app`, short: "Add to your app" },
      ask: { to: "your app", text: CHAT_ASK },
      steps: [
        { title: "Open your app's MCP or connector settings", text: "Any app that takes a remote MCP server with OAuth." },
        { title: `Add ${SERVICE}'s MCP server`, text: "Its address:", copy: address("Copy the MCP server's address") },
        { title: "Connect and sign in", text: allowed("the app") },
        built("Your app"),
      ] },
  ];
}

/**
 * The guide: every agent app, the named ones first in the page's order (`tab`), then the one command for any agent
 * and the others as the install guide lists them, the chat app of no name last. `mcpUrl` is the MCP server's address, `login` the command that signs a
 * computer in to the service (`cad login`, or with the service's address where it is not cad's own), and `routes`
 * the install guide's: `cad`, the command that installs cad; `everywhere`, the one command that installs text-to-cad
 * in every app, for a shell and for PowerShell; and `apps`, each app's name, id and route's blocks.
 */
export function connectGuide({ mcpUrl, login = "cad login", routes }: { mcpUrl: string; login?: string; routes: InstallRoutes }): ConnectGuide {
  const facts: Facts = { cad: routes.cad, login, everywhere: routes.everywhere };
  const [claude, chatgpt, other] = chatAgents(mcpUrl);
  const coding = routes.apps.map((route) => codingAgent(route, facts));
  const agents = [claude, chatgpt, ...coding];
  const named = NAMED.map((id) => {
    const agent = agents.find((candidate) => candidate.id === id);
    if (!agent) throw new Error(`The install guide names no ${id}: a page's row has a tab for it.`);
    return agent;
  });
  // Under Other: the one command for any agent first, then each app as the install guide lists it.
  const rest = agents.filter((agent) => !agent.tab);
  const under = [...rest.filter((agent) => agent.action.kind === "run"), ...rest.filter((agent) => agent.action.kind !== "run")];
  return { service: SERVICE, address: mcpUrl, agents: [...named, ...under, other] };
}
