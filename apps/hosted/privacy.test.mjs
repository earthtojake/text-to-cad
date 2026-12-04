// The privacy policy as the service serves it (privacy.mjs): the docs site's page itself, rendered as a deploy
// renders it, and what the render refuses. Run by `npm --prefix apps/hosted test`, after the Worker's tests.

import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

import { POLICY_PAGE, renderPrivacy, SITE } from "./privacy.mjs";

/** `body` as a page of its own beside the policy's components, rendered; the folder deleted after. */
function rendered(body, imports = 'import { LegalPage, LegalSection } from "@/components/legal-page";') {
  const folder = mkdtempSync(join(tmpdir(), "privacy-"));
  try {
    const page = join(folder, "page.tsx");
    writeFileSync(page, `${imports}\nexport default function Page() {\n  return (${body});\n}\n`);
    return renderPrivacy(page);
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
}

test("the docs site's policy renders whole: its title, each section, no script, every link https", () => {
  const source = readFileSync(POLICY_PAGE, "utf8");
  const { title, html } = renderPrivacy();
  assert.equal(title, /<LegalPage title="([^"]+)"/.exec(source)[1]);
  assert.match(html, /^<main><a href="https:\/\/www\.texttocad\.dev\/">/);
  assert.equal(html.match(/<section>/g).length, source.match(/<LegalSection\b/g).length);
  for (const [, heading] of source.matchAll(/<LegalSection title="([^"]+)"/g)) {
    assert.ok(html.includes(`<h2>${heading.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)}</h2>`), heading);
  }
  const updated = /updated="([^"]+)"/.exec(source)[1];
  assert.ok(html.includes(`Last updated ${updated}`));
  assert.doesNotMatch(html, /<script|<style|<img|<iframe|\son\w+=|class=/i);
  for (const [, href] of html.matchAll(/href="([^"]*)"/g)) assert.match(href, /^(https:\/\/|mailto:|#)/);
});

test("the page's text is escaped, its entities written as characters, its own paths made the site's", () => {
  const { html } = rendered(`<LegalPage title="T" updated="today"><LegalSection title="A &amp; B">
    <p>It&rsquo;s <code>{"<b>"}</code> <a href="/terms-of-service">terms</a> <a href="https://example.com/x">x</a></p>
  </LegalSection></LegalPage>`);
  assert.ok(html.includes("<h2>A &#38; B</h2>"));
  assert.ok(html.includes("<p>It’s <code>&#60;b&#62;</code> "));
  assert.ok(html.includes(`<a href="${SITE}/terms-of-service">terms</a>`));
  assert.ok(html.includes('<a href="https://example.com/x">x</a>'));
});

test("a page written with what the render does not serve fails it, naming what", () => {
  assert.throws(() => rendered('<LegalPage title="T" updated="u"><img src="x.png" /></LegalPage>'), /<img>/);
  assert.throws(() => rendered('<LegalPage title="T" updated="u"><a href="javascript:alert(1)">x</a></LegalPage>'),
    /javascript:alert/);
  assert.throws(() => rendered("<Thing />", 'import { Thing } from "some-package";'), /some-package/);
  assert.throws(() => rendered("<Thing />", 'import { Thing } from "@/components/not-there";'), /not there/);
  assert.throws(() => rendered("<main><p>no title</p></main>", ""), /no title/);
});
