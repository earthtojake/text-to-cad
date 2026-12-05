/**
 * The plugin's install routes, app by app, read from the repository's install guide (`docs/install.md`,
 * its "Install by hand"), so cad.fun's install guide never keeps a copy of a command. Each app's section
 * gives its route up to its update steps: its listing where it has one (a link to the app's plugin
 * directory, and the steps there), then the commands, each with the sentence that introduces it. The
 * prose about each app (where it shows models, what it shares with another app) is the guide's alone. Shown on
 * cad.fun, the guide's "this repository" is text-to-cad's.
 *
 * Pure: the caller reads the file. A guide whose shape this does not know fails here, naming what.
 */
import type { List, Root, RootContent, Table } from "mdast";
import { toString } from "mdast-util-to-string";
import remarkGfm from "remark-gfm";
import remarkParse from "remark-parse";
import { unified } from "unified";

/** Inline text as the guide writes it: plain, `code`, **strong**, or a link. */
export type Inline =
  | { kind: "text"; text: string }
  | { kind: "code"; text: string }
  | { kind: "strong"; text: string }
  | { kind: "link"; text: string; href: string };

export type Block =
  | { kind: "heading"; text: string }
  | { kind: "paragraph"; content: Inline[] }
  | { kind: "code"; language: string; code: string }
  | { kind: "list"; items: Block[][] }
  | { kind: "table"; head: Inline[][]; rows: Inline[][][] };

export type AppRoute = {
  /** The app's name, its section's heading. */
  name: string;
  /** A short id for the page's controls. */
  id: string;
  blocks: Block[];
};

export type InstallRoutes = {
  /** The command that installs cad by hand, which the plugin's skills and `cad login` run on. */
  cad: string;
  /** The one command that installs text-to-cad in every agent app, the guide's first: for a shell, and for PowerShell. */
  everywhere: { sh: string; powershell: string };
  apps: AppRoute[];
};

/** Where the guide's own links lead: its page on the documentation site. */
export const INSTALL_GUIDE_URL = "https://www.texttocad.dev/docs/install";

const parser = unified().use(remarkParse).use(remarkGfm);

function href(url: string) {
  if (/^https:\/\//.test(url)) return url;
  if (url.startsWith("#")) return `${INSTALL_GUIDE_URL}${url}`;
  throw new Error(`docs/install.md links ${url} in an app's route: only https and its own headings are shown on cad.fun.`);
}

const ours = (text: string) => text.replace(/\bthis repository\b/g, "text-to-cad's repository");

function inline(nodes: RootContent[]): Inline[] {
  return nodes.flatMap((node): Inline[] => {
    if (node.type === "text") return [{ kind: "text", text: ours(node.value) }];
    if (node.type === "inlineCode") return [{ kind: "code", text: node.value }];
    if (node.type === "strong") return [{ kind: "strong", text: toString(node) }];
    if (node.type === "emphasis") return [{ kind: "text", text: toString(node) }];
    if (node.type === "link") return [{ kind: "link", text: toString(node), href: href(node.url) }];
    if (node.type === "break") return [{ kind: "text", text: " " }];
    throw new Error(`docs/install.md writes ${node.type} in an app's route, which cad.fun's guide does not show.`);
  });
}

function table(node: Table): Block {
  const [head, ...rows] = node.children.map((row) => row.children.map((cell) => inline(cell.children)));
  return { kind: "table", head, rows };
}

function list(node: List): Block {
  return {
    kind: "list",
    items: node.children.map((item) => item.children.flatMap((child) => {
      const block = shown(child, true);
      return block ? [block] : [];
    })),
  };
}

// What of an app's section is its route: its sub-headings, its commands, its lists of steps and tables, and
// a paragraph that introduces a command (it ends with a colon) or leads to a listing (it links one). Inside a
// list, every paragraph is a step.
function shown(node: RootContent, step = false): Block | null {
  if (node.type === "heading") return { kind: "heading", text: ours(toString(node)) };
  if (node.type === "code") return { kind: "code", language: node.lang ?? "text", code: node.value };
  if (node.type === "list") return list(node);
  if (node.type === "table") return table(node);
  if (node.type === "paragraph") {
    const text = toString(node).trim();
    if (!step && !text.endsWith(":") && !node.children.some((child) => child.type === "link")) return null;
    return { kind: "paragraph", content: inline(node.children) };
  }
  return null;
}

const id = (name: string) => name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

/** The routes `markdown` (the text of docs/install.md) gives. */
export function parseInstallRoutes(markdown: string): InstallRoutes {
  const root = parser.parse(markdown) as Root;
  // The one-line install, the guide's first commands, before its first section.
  const opening = root.children.slice(0, root.children.findIndex((node) => node.type === "heading" && node.depth === 2));
  const first = (language: string) => {
    const found = opening.find((node) => node.type === "code" && node.lang === language);
    if (!found || found.type !== "code") throw new Error(`docs/install.md opens with no ${language} command that installs text-to-cad.`);
    return found.value;
  };
  const everywhere = { sh: first("bash"), powershell: first("powershell") };
  const start = root.children.findIndex((node) => node.type === "heading" && node.depth === 2 && toString(node) === "Install by hand");
  if (start === -1) throw new Error('docs/install.md has no "Install by hand" section.');
  const end = root.children.findIndex((node, at) => at > start && node.type === "heading" && node.depth <= 2);
  const section = root.children.slice(start + 1, end === -1 ? undefined : end);

  const firstApp = section.findIndex((node) => node.type === "heading" && node.depth === 3);
  const cad = section.slice(0, firstApp).find((node) => node.type === "code");
  if (!cad || cad.type !== "code") throw new Error('docs/install.md\'s "Install by hand" installs cad with no command.');

  const apps: AppRoute[] = [];
  let current: { name: string; nodes: RootContent[]; done: boolean } | null = null;
  const close = () => {
    if (!current) return;
    const blocks = current.nodes.flatMap((node) => shown(node) ?? []);
    if (!blocks.some((block) => block.kind === "code")) throw new Error(`docs/install.md gives ${current.name} no command.`);
    apps.push({ name: current.name, id: id(current.name), blocks });
  };
  for (const node of section.slice(firstApp)) {
    if (node.type === "heading" && node.depth === 3) {
      close();
      current = { name: toString(node), nodes: [], done: false };
      continue;
    }
    if (!current || current.done) continue;
    // An app's route ends where its update steps begin.
    if (node.type === "paragraph" && /^To update\b/.test(toString(node))) {
      current.done = true;
      continue;
    }
    current.nodes.push(node);
  }
  close();
  if (apps.length === 0) throw new Error('docs/install.md\'s "Install by hand" names no app.');
  return { cad: cad.value, everywhere, apps };
}
