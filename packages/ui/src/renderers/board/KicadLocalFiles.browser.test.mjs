import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { readFileSync } from 'node:fs';
import { readFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';
import { chromium } from 'playwright';
import { PNG } from 'pngjs';
import { harnessBundle } from '../harness/bundle.mjs';

// A KiCad board and a schematic over the local-files host (`@cad/core`'s `openLocalDocument`), in a real browser: their
// project's files held in the page, plotted there by the page's own reader in its real Worker (`lib/kicad/
// plotWorker.js`, served beside the harness as a host's build serves it), with no engine behind it. This server answers
// nothing of a CAD API: it hands the page the files (`/local/files.json` and each file), as a person's drop would, and
// the reader's Worker. A board the reader refuses says so; a reader that never answers is stopped at its deadline (a
// stand-in that spins, the harness's `reader=spin`). Nothing asks for a plot, nor for anything of an engine.

const FIXTURES = new URL('../../../../core/src/lib/kicad/harness/fixtures/', import.meta.url);
const FILES = { 'parts/parts.kicad_pcb': null, 'parts/parts.kicad_pro': null, 'divider/divider.kicad_sch': null,
  'divider/divider.kicad_pro': null, 'divider/load.kicad_sch': null, 'broken/broken.kicad_pcb': '(kicad_pcb (version 2024',
  'bytes/bytes.kicad_pcb': Buffer.from([0x28, 0x6b, 0xff, 0x29]) };
const HARNESS_SIZE = '<style>#root > div { width: 800px !important; height: 500px !important; }</style>';

let server, browser;
const requests = [];
before(async () => {
  const { bundle } = await harnessBundle();
  const css = await readFile(new URL('../../../dist/styles.css', import.meta.url));
  // The reader's Worker as a host's build makes it: one module, at the URL the page starts it from (beside the harness).
  const worker = (await build({ entryPoints: [fileURLToPath(new URL('../../../../core/dist/lib/kicad/plotWorker.js', import.meta.url))],
    bundle: true, format: 'esm', platform: 'browser', write: false })).outputFiles[0].contents;
  server = createServer((request, response) => {
    const url = new URL(request.url, 'http://test');
    requests.push(url.pathname);
    const local = decodeURIComponent(url.pathname.slice('/local/'.length));
    if (url.pathname === '/harness.js') { response.setHeader('Content-Type', 'text/javascript'); response.end(bundle); }
    else if (url.pathname === '/plotWorker.js') { response.setHeader('Content-Type', 'text/javascript'); response.end(worker); }
    else if (url.pathname === '/styles.css') { response.setHeader('Content-Type', 'text/css'); response.end(css); }
    else if (url.pathname === '/local/files.json') { response.setHeader('Content-Type', 'application/json'); response.end(JSON.stringify(Object.keys(FILES))); }
    else if (url.pathname.startsWith('/local/') && Object.hasOwn(FILES, local)) response.end(FILES[local] ?? readFileSync(new URL(local, FIXTURES)));
    else if (url.pathname === '/two/api/v1/documents') {
      // The harness's second pane is an engine's client, which reads its empty catalog once: the pane under test is the first.
      response.setHeader('Content-Type', 'application/json'); response.end(JSON.stringify({ documents: [] }));
    } else if (url.pathname.startsWith('/one/') || url.pathname.startsWith('/two/') || url.pathname.startsWith('/api/')) { response.statusCode = 404; response.end(); }
    else if (/\.(woff2|ttf|json)$/.test(url.pathname)) { response.statusCode = 404; response.end(); }
    else {
      response.setHeader('Content-Type', 'text/html');
      response.end(`<!doctype html><html><head><title>Host</title><link rel="stylesheet" href="/styles.css">${HARNESS_SIZE}</head><body><div id="root"></div><script type="module" src="/harness.js"></script></body></html>`);
    }
  });
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve); });
  browser = await chromium.launch({ headless: true });
});
after(async () => {
  await browser?.close();
  if (server) await new Promise(resolve => server.close(resolve));
});

async function opened(t, local, more = '') {
  const context = await browser.newContext({ viewport: { width: 800, height: 500 }, deviceScaleFactor: 1 });
  t.after(() => context.close());
  const page = await context.newPage();
  page.setDefaultTimeout(30000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(`http://127.0.0.1:${server.address().port}/?local=${encodeURIComponent(local)}${more}`, { waitUntil: 'commit' });
  return { page, pane: page.getByTestId('one'), errors };
}

/** The view's panel, opened from the navbar where the pane is narrow enough to keep it closed. */
async function panel(pane) {
  await pane.locator('[data-navbar-panel="left"]').first().waitFor();
  const closed = pane.locator('[data-navbar-panel="left"][aria-expanded="false"]');
  if (await closed.count()) await closed.first().click();
  return pane.locator('[data-flat-panel]');
}

/** How many colours the canvas under `selector` paints: a drawn picture is not one colour. */
async function colours(pane, selector) {
  const shot = await pane.locator(selector).first().evaluate(canvas => canvas.toDataURL('image/png'));
  const picture = PNG.sync.read(Buffer.from(shot.split(',')[1], 'base64'));
  const found = new Set();
  for (let at = 0; at < picture.data.length && found.size < 8; at += 4 * 97) found.add(picture.data.readUInt32BE(at));
  return found.size;
}

const noEngine = () => requests.filter(path => /\/plot\b/.test(path) || (path.startsWith('/api/') || /^\/one\//.test(path)));

test('a board held in the page is plotted there by the reader in its Worker, its project file beside it, and drawn', async (t) => {
  requests.length = 0;
  const { pane, errors } = await opened(t, 'parts/parts.kicad_pcb');
  await pane.locator('[data-board-surface] [aria-busy="false"][data-board-settled="true"]').first().waitFor();
  assert.ok(await colours(pane, '[data-board-surface] canvas') > 2, 'the board is drawn');
  // Its parts are the reader's index: the Parts tab lists them.
  await (await panel(pane)).getByRole('tab', { name: 'Parts', exact: true }).waitFor();
  assert.ok(requests.includes('/plotWorker.js'), 'the reader ran in its Worker');
  assert.deepEqual(noEngine(), [], 'nothing asked of an engine, and no plot');
  assert.deepEqual(errors, []);
});

test('a schematic held in the page is plotted a sheet at a time from its hierarchy, opened at any sheet', async (t) => {
  requests.length = 0;
  const { pane, errors } = await opened(t, 'divider/load.kicad_sch');
  await pane.locator('[data-schematic-sheet="/"]').waitFor();
  await pane.locator('[data-schematic-surface] [aria-busy="false"][data-board-settled="true"]').first().waitFor();
  assert.ok(await colours(pane, '[data-schematic-surface] canvas') > 2, 'the root sheet is drawn');
  await (await panel(pane)).getByRole('tab', { name: 'Hierarchy', exact: true }).click();
  await pane.locator('[data-schematic-sheet-row="/Load/"] button').first().click();
  await pane.locator('[data-schematic-sheet="/Load/"]').waitFor();
  await pane.locator('[data-schematic-surface] [aria-busy="false"][data-board-settled="true"]').first().waitFor();
  assert.deepEqual(noEngine(), []);
  assert.deepEqual(errors, []);
});

test("a board the reader refuses says the reader's own words, as a refusal of the file's", async (t) => {
  for (const [local, said] of [['broken/broken.kicad_pcb', /broken\.kicad_pcb is not a readable KiCad board/],
    ['bytes/bytes.kicad_pcb', /bytes\.kicad_pcb is not a readable KiCad board: it is not UTF-8 text/]]) {
    const { pane, errors } = await opened(t, local);
    const alert = pane.getByRole('alert').first();
    await alert.waitFor();
    assert.match(await alert.textContent(), said);
    assert.deepEqual(errors, []);
  }
  assert.deepEqual(noEngine(), []);
});

test('a reader that never answers is stopped at its deadline, and the page says so', async (t) => {
  const { page, pane } = await opened(t, 'parts/parts.kicad_pcb', '&reader=spin&deadline=1500');
  const started = Date.now();
  const alert = pane.getByRole('alert').first();
  await alert.waitFor();
  assert.ok(Date.now() - started >= 1000, 'stopped at its deadline, not before');
  const text = await alert.textContent();
  assert.match(text, /Reading the KiCad files stopped/);
  assert.match(text, /stopped reading “\/?parts\.kicad_pcb” after 2 s/);
  // The page lives on: it still answers.
  assert.equal(await page.evaluate(() => 1 + 1), 2);
});
