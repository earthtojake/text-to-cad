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
import { documentRoutes } from '../harness/documents.mjs';

// A KiCad board and a schematic plotted in a real browser by the page's own reader in its real Worker
// (`lib/kicad/plotWorker.js`, served beside the harness as a host's build serves it), over the files the engine's
// document routes list for each (`harness/documents.mjs`: the document's own file first, then its project's), as a
// viewer serves them. The server plots nothing: no plot is asked of it. A board the reader refuses says so; a reader
// that never answers is stopped at its deadline (a stand-in that spins, the harness's `reader=spin`).

const FIXTURES = new URL('../../../../core/src/lib/kicad/harness/fixtures/', import.meta.url);
const BYTES = { 'broken/broken.kicad_pcb': Buffer.from('(kicad_pcb (version 2024'),
  'bytes/bytes.kicad_pcb': Buffer.from([0x28, 0x6b, 0xff, 0x29]) };
const bytesOf = name => BYTES[name] ?? readFileSync(new URL(name, FIXTURES));
// Each document by its id, at its path below `/models`: its own file, then the rest of its project's.
const PROJECTS = { parts: ['parts/parts.kicad_pcb', 'parts/parts.kicad_pro'],
  load: ['divider/load.kicad_sch', 'divider/divider.kicad_sch', 'divider/divider.kicad_pro'],
  broken: ['broken/broken.kicad_pcb'], bytes: ['bytes/bytes.kicad_pcb'] };
const HARNESS_SIZE = '<style>#root > div { width: 800px !important; height: 500px !important; }</style>';

let server, browser, routes;
const requests = [];
before(async () => {
  const { bundle } = await harnessBundle();
  const css = await readFile(new URL('../../../dist/styles.css', import.meta.url));
  // The reader's Worker as a host's build makes it: one module, at the URL the page starts it from (beside the harness).
  const worker = (await build({ entryPoints: [fileURLToPath(new URL('../../../../core/dist/lib/kicad/plotWorker.js', import.meta.url))],
    bundle: true, format: 'esm', platform: 'browser', write: false })).outputFiles[0].contents;
  routes = documentRoutes(Object.entries(PROJECTS).map(([id, [own, ...rest]]) => ({ path: `/models/${own}`, id,
    files: () => [own, ...rest].map(name => ({ name: name.split('/').pop(), version: 'v1', size: bytesOf(name).byteLength, bytes: () => bytesOf(name) })) })));
  server = createServer((request, response) => {
    const url = new URL(request.url, 'http://test');
    requests.push(`${url.pathname}${url.search}`);
    if (routes.answer(request, response, url)) return;
    if (url.pathname === '/harness.js') { response.setHeader('Content-Type', 'text/javascript'); response.end(bundle); }
    else if (url.pathname === '/plotWorker.js') { response.setHeader('Content-Type', 'text/javascript'); response.end(worker); }
    else if (url.pathname === '/styles.css') { response.setHeader('Content-Type', 'text/css'); response.end(css); }
    else if (/\.(woff2|ttf|json)$/.test(url.pathname) || url.pathname.includes('/fixtures/')) { response.statusCode = 404; response.end(); }
    else {
      response.setHeader('Content-Type', 'text/html');
      response.end(`<!doctype html><html><head><title>Host</title><link rel="stylesheet" href="/styles.css">${HARNESS_SIZE}</head><body><div id="root"></div><script type="module" src="/harness.js"></script></body></html>`);
    }
  });
  server.on('upgrade', routes.upgrade);
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve); });
  browser = await chromium.launch({ headless: true });
});
after(async () => {
  await browser?.close();
  routes?.close();
  if (server) await new Promise(resolve => server.close(resolve));
});

async function opened(t, file, reader = 'page', more = '') {
  const context = await browser.newContext({ viewport: { width: 800, height: 500 }, deviceScaleFactor: 1 });
  t.after(() => context.close());
  const page = await context.newPage();
  page.setDefaultTimeout(30000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(`http://127.0.0.1:${server.address().port}/?file=${encodeURIComponent(file)}&reader=${reader}${more}`, { waitUntil: 'commit' });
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

// What the page asked of the server beyond its document's read and files: a plot, or a fixture's payload in the reader's place.
const plotted = () => requests.filter(path => /\/plot\b|\/fixtures\//.test(path));
const readFiles = () => requests.filter(path => path.includes('/file?name=')).map(path => decodeURIComponent(path.split('name=')[1]));

test('a board is plotted in the page by the reader in its Worker, its project file beside it, and drawn', async (t) => {
  requests.length = 0;
  const { pane, errors } = await opened(t, 'parts/parts.kicad_pcb');
  await pane.locator('[data-board-surface] [aria-busy="false"][data-board-settled="true"]').first().waitFor();
  assert.ok(await colours(pane, '[data-board-surface] canvas') > 2, 'the board is drawn');
  // Its parts are the reader's index: the Parts tab lists them.
  await (await panel(pane)).getByRole('tab', { name: 'Parts', exact: true }).waitFor();
  assert.ok(requests.includes('/plotWorker.js'), 'the reader ran in its Worker');
  assert.deepEqual(readFiles().sort(), ['parts.kicad_pcb', 'parts.kicad_pro'], 'the board and its project file, as the routes list them');
  assert.deepEqual(plotted(), [], 'no plot asked of the server');
  assert.deepEqual(errors, []);
});

test('a schematic is plotted in the page a sheet at a time from its hierarchy, opened at any sheet', async (t) => {
  requests.length = 0;
  const { pane, errors } = await opened(t, 'divider/load.kicad_sch');
  await pane.locator('[data-schematic-sheet="/"]').waitFor();
  await pane.locator('[data-schematic-surface] [aria-busy="false"][data-board-settled="true"]').first().waitFor();
  assert.ok(await colours(pane, '[data-schematic-surface] canvas') > 2, 'the root sheet is drawn');
  await (await panel(pane)).getByRole('tab', { name: 'Hierarchy', exact: true }).click();
  await pane.locator('[data-schematic-sheet-row="/Load/"] button').first().click();
  await pane.locator('[data-schematic-sheet="/Load/"]').waitFor();
  await pane.locator('[data-schematic-surface] [aria-busy="false"][data-board-settled="true"]').first().waitFor();
  assert.deepEqual(plotted(), []);
  assert.deepEqual(errors, []);
});

test("a board the reader refuses says the reader's own words, as a refusal of the file's", async (t) => {
  for (const [file, said] of [['broken/broken.kicad_pcb', /broken\.kicad_pcb is not a readable KiCad board/],
    ['bytes/bytes.kicad_pcb', /bytes\.kicad_pcb is not a readable KiCad board: it is not UTF-8 text/]]) {
    const { pane, errors } = await opened(t, file);
    const alert = pane.getByRole('alert').first();
    await alert.waitFor();
    assert.match(await alert.textContent(), said);
    assert.deepEqual(errors, []);
  }
  assert.deepEqual(plotted(), []);
});

test('a reader that never answers is stopped at its deadline, and the page says so', async (t) => {
  const { page, pane } = await opened(t, 'parts/parts.kicad_pcb', 'spin', '&deadline=1500');
  const started = Date.now();
  const alert = pane.getByRole('alert').first();
  await alert.waitFor();
  assert.ok(Date.now() - started >= 1000, 'stopped at its deadline, not before');
  const text = await alert.textContent();
  assert.match(text, /Reading the KiCad files stopped/);
  assert.match(text, /stopped reading “\/models\/parts\/parts\.kicad_pcb” after 2 s/);
  // The page lives on: it still answers.
  assert.equal(await page.evaluate(() => 1 + 1), 2);
});
