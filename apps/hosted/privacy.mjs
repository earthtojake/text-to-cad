// The project's privacy policy as the service serves it at /privacy: the docs site's own page
// (apps/docs/src/app/privacy-policy/page.tsx), and the components it is written with, rendered to plain HTML as a
// deploy builds the Worker's assets (build.mjs), so the service never keeps a copy of its text.
//
// The page's JSX is compiled by TypeScript, each element made into HTML here: the elements prose is written with
// alone, every attribute dropped but a link's address (a path of the site made the site's address), every text
// escaped. An import the page or a component makes that is not the site's own source, nor `next/link` (a link), nor
// a type, fails the render: a page written otherwise is a page this has to be taught first.

import { existsSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import ts from "typescript";

const here = dirname(fileURLToPath(import.meta.url));
/** The docs site's source, which its `@/` imports name. */
export const DOCS_SOURCE = resolve(here, "..", "docs", "src");
/** The policy's page. */
export const POLICY_PAGE = join(DOCS_SOURCE, "app", "privacy-policy", "page.tsx");
/** The site the page's own paths are on. */
export const SITE = "https://www.texttocad.dev";

const ELEMENTS = new Set(["main", "section", "div", "span", "h1", "h2", "h3", "h4", "p", "ul", "ol", "li", "strong",
  "em", "b", "i", "code", "pre", "blockquote", "small", "br", "a", "table", "thead", "tbody", "tr", "th", "td"]);
const VOID = new Set(["br"]);
const FRAGMENT = Symbol("fragment");

class Markup {
  constructor(html) {
    this.html = html;
  }
}

function escape(text) {
  return String(text).replace(/[&<>"']/g, (char) => `&#${char.charCodeAt(0)};`);
}

function written(child) {
  if (child instanceof Markup) return child.html;
  if (Array.isArray(child)) return child.map(written).join("");
  if (child === null || child === undefined || typeof child === "boolean") return "";
  if (typeof child === "string" || typeof child === "number") return escape(child);
  throw new Error(`The privacy policy renders ${typeof child} as text: only text and elements are.`);
}

/** A link's address as the service serves it: the site's own paths on the site, any https or mail address as it is. */
function address(href) {
  if (typeof href !== "string") throw new Error("A link of the privacy policy has no address.");
  if (/^\/(?!\/)/.test(href)) return `${SITE}${href}`;
  if (/^(https:\/\/|mailto:|#)/.test(href)) return href;
  throw new Error(`A link of the privacy policy goes to ${href}: only https, mail and the site's own paths are served.`);
}

/** The JSX factory the page is compiled to call. */
function h(type, props, ...children) {
  if (typeof type === "function") return type({ ...props, children: children.length > 1 ? children : children[0] });
  if (type === FRAGMENT) return new Markup(written(children));
  if (!ELEMENTS.has(type)) throw new Error(`The privacy policy writes <${type}>, which its render does not serve.`);
  const attributes = type === "a" ? ` href="${escape(address(props?.href))}"` : "";
  if (VOID.has(type)) return new Markup(`<${type}${attributes}>`);
  return new Markup(`<${type}${attributes}>${written(children)}</${type}>`);
}

/** `next/link`: a link. */
function Link({ href, children }) {
  return h("a", { href }, children);
}

/** The module `file` names, compiled, with its imports resolved as the site's build resolves them. */
function load(file, loaded = new Map()) {
  if (loaded.has(file)) return loaded.get(file);
  const source = readFileSync(file, "utf8");
  const { outputText } = ts.transpileModule(source, {
    fileName: file,
    compilerOptions: {
      jsx: ts.JsxEmit.React,
      jsxFactory: "h",
      jsxFragmentFactory: "Fragment",
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      esModuleInterop: true,
      verbatimModuleSyntax: false,
    },
  });
  const module = { exports: {} };
  loaded.set(file, module.exports);
  const require = (name) => {
    if (name === "next/link") return { __esModule: true, default: Link };
    const base = name.startsWith("@/") ? join(DOCS_SOURCE, name.slice(2))
      : name.startsWith(".") ? resolve(dirname(file), name) : null;
    if (base === null) throw new Error(`The privacy policy imports ${name} (from ${file}), which its render cannot.`);
    const found = ["", ".tsx", ".ts", "/index.tsx", "/index.ts"].map((suffix) => base + suffix)
      .find((candidate) => existsSync(candidate) && !candidate.endsWith("/"));
    if (!found) throw new Error(`The privacy policy imports ${name} (from ${file}), which is not there.`);
    return load(found, loaded);
  };
  new Function("require", "module", "exports", "h", "Fragment", outputText)(require, module, module.exports, h, FRAGMENT);
  loaded.set(file, module.exports);
  return module.exports;
}

/** The policy's page rendered: its title and its HTML (the page's `main`, with no head). */
export function renderPrivacy(page = POLICY_PAGE) {
  const module = load(page);
  if (typeof module.default !== "function") throw new Error(`${page} exports no page.`);
  const html = written(module.default({}));
  const title = /<h1>([\s\S]*?)<\/h1>/.exec(html);
  if (!title) throw new Error(`${page} renders no title.`);
  return { title: title[1], html };
}
