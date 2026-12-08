/**
 * The service's legal documents are written in a small part of Markdown (`terms.ts`, `privacy.ts`), rendered here to
 * the HTML of its pages:
 *
 * - `## Heading {#id}` and `### Heading {#id}`: a heading with its anchor (every heading names one);
 * - `- item` and `1. item`: a list, a deeper one indented by two spaces under its item;
 * - `| a | b |` lines, the second `| --- | --- |`: a table, its first line the head;
 * - any other run of lines: a paragraph.
 *
 * Inline, `**strong**`, `` `code` `` and `[text](address)`, the address a path of the service, an anchor, https or
 * mailto. Every text is escaped; anything else is written as the text it is.
 */

import { escape, Html } from "../pages/page";

/** `text` with its inline marks made HTML, everything else escaped. */
export function inline(text: string): string {
  const parts: string[] = [];
  const marks = /\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\(([^)\s]+)\)/g;
  let at = 0;
  for (const found of text.matchAll(marks)) {
    parts.push(escape(text.slice(at, found.index)));
    const [whole, strong, code, label, href] = found;
    if (strong !== undefined) parts.push(`<strong>${inline(strong)}</strong>`);
    else if (code !== undefined) parts.push(`<code>${escape(code)}</code>`);
    else {
      if (!/^(\/(?![/\\])|#|https:\/\/|mailto:)/.test(href)) throw new Error(`A legal document links to ${href}.`);
      parts.push(`<a href="${escape(href)}">${inline(label)}</a>`);
    }
    at = found.index + whole.length;
  }
  parts.push(escape(text.slice(at)));
  return parts.join("");
}

interface Item {
  text: string;
  children: string[];
}

/** The list whose lines are `lines`, items at `indent` and deeper ones below them. */
function list(lines: string[], indent = 0): string {
  const ordered = /^\d+\. /.test(lines[0].slice(indent));
  const items: Item[] = [];
  for (const line of lines) {
    const own = line.slice(indent);
    if (!line.startsWith(" ".repeat(indent + 1)) && /^(- |\d+\. )/.test(own)) {
      items.push({ text: own.replace(/^(- |\d+\. )/, ""), children: [] });
    } else if (items.length && /^\s+(- |\d+\. )/.test(line)) {
      items[items.length - 1].children.push(line);
    } else if (items.length) {
      items[items.length - 1].text += ` ${line.trim()}`;
    } else {
      throw new Error(`A legal document's list starts with ${JSON.stringify(line)}.`);
    }
  }
  const tag = ordered ? "ol" : "ul";
  const body = items.map((item) => `<li>${inline(item.text)}${item.children.length
    ? list(item.children, item.children[0].length - item.children[0].trimStart().length) : ""}</li>`).join("");
  return `<${tag}>${body}</${tag}>`;
}

function cells(line: string): string[] {
  return line.trim().replace(/^\||\|$/g, "").split("|").map((cell) => cell.trim());
}

function table(lines: string[]): string {
  const [head, , ...rows] = lines;
  const row = (line: string, tag: string) => `<tr>${cells(line).map((cell) => `<${tag}>${inline(cell)}</${tag}>`).join("")}</tr>`;
  return `<table><thead>${row(head, "th")}</thead><tbody>${rows.map((line) => row(line, "td")).join("")}</tbody></table>`;
}

/** `markdown` as HTML. */
export function render(markdown: string): Html {
  const blocks = markdown.trim().split(/\n\s*\n/);
  return new Html(blocks.map((block) => {
    const lines = block.split("\n").filter((line) => line.trim() !== "");
    const heading = /^(#{2,3}) (.+?) \{#([a-z0-9-]+)\}$/.exec(lines[0]);
    if (heading && lines.length === 1) {
      const level = heading[1].length;
      return `<h${level} id="${heading[3]}">${inline(heading[2])}</h${level}>`;
    }
    if (lines[0].startsWith("#")) throw new Error(`A legal document's heading has no anchor: ${lines[0]}`);
    if (/^(- |\d+\. )/.test(lines[0])) return list(lines);
    if (lines[0].startsWith("|")) return table(lines);
    return `<p>${inline(lines.map((line) => line.trim()).join(" "))}</p>`;
  }).join("\n"));
}

/** The anchors of `markdown`'s headings, in order. */
export function anchors(markdown: string): string[] {
  return [...markdown.matchAll(/^#{2,3} .+? \{#([a-z0-9-]+)\}$/gm)].map((found) => found[1]);
}
