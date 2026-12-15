import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { readFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { harnessBundle } from '../harness/bundle.mjs';
import { documentRoutes } from '../harness/documents.mjs';
import { pressInPreview } from '../harness/preview.mjs';
import { chromium } from 'playwright';
import { PNG } from 'pngjs';
import { fitPlotTransform, layoutPlot, pageToScreen } from '@cad/core/lib/plot2d/plot.js';
import { boardPalette } from '@cad/core/lib/plot2d/theme.js';

// A board's one load path, in a real browser: its document read by the engine's document routes (`harness/documents.mjs`),
// and the COMMITTED payload (`__fixtures__/README.md`: the test board as the reader draws it from its file), handed to
// the view in the page's reader's place (the harness's `fixtures/kicad/payload`: `harness/index.tsx`), painted from
// its rasters on a real canvas, and a press on a pad's pixels picking it and lighting it. What the
// tab offers and what it hands over are the jsdom suite's (`BoardRenderer.test.tsx`).
const BOARD = JSON.parse(await readFile(new URL('./__fixtures__/board.plot.json', import.meta.url), 'utf8'));
const HARNESS_SIZE = '<style>#root > div { width: var(--harness-width, 800px) !important; height: var(--harness-height, 500px) !important; }</style>';

let server, browser, routes;
before(async () => {
  const { bundle } = await harnessBundle();
  const css = await readFile(new URL('../../../dist/styles.css', import.meta.url));
  routes = documentRoutes([{ path: '/models/blinky.kicad_pcb', id: 'blinky', version: () => 'v1', bytes: () => Buffer.from('(kicad_pcb)') }]);
  server = createServer((request, response) => {
    const url = new URL(request.url, 'http://test');
    const root = url.pathname.split('/')[1];
    if (routes.answer(request, response, url)) return;
    if (url.pathname === '/harness.js') { response.setHeader('Content-Type', 'text/javascript'); response.end(bundle); }
    else if (url.pathname === '/styles.css') { response.setHeader('Content-Type', 'text/css'); response.end(css); }
    else if (url.pathname.endsWith('/payload')) { response.setHeader('Content-Type', 'application/json'); response.end(JSON.stringify(BOARD)); }
    else { response.setHeader('Content-Type', 'text/html'); response.end(`<!doctype html><html><head><link rel="stylesheet" href="/styles.css">${HARNESS_SIZE}</head><body><div id="root"></div><script type="module" src="/harness.js"></script></body></html>`); }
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

const canvasOf = pane => pane.locator('[data-board-surface] canvas').first();
const settle = page => page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
/** The frame the pane painted once it is final and at rest (two reads alike); after `before`, once it changed. */
async function frame(pane, before = null) {
  await pane.locator('[data-board-surface] [aria-busy="false"][data-board-settled="true"]').first().waitFor();
  let last = null;
  for (let attempt = 0; attempt < 60; attempt += 1) {
    await settle(pane.page());
    const shot = Buffer.from((await canvasOf(pane).evaluate(canvas => canvas.toDataURL('image/png'))).split(',')[1], 'base64');
    if (last?.equals(shot) && !before?.shot.equals(shot)) return Object.assign(PNG.sync.read(shot), { shot });
    last = shot;
  }
  throw new Error(before ? 'the board never came to rest showing the change' : 'the board never came to rest');
}
const pixel = (image, x, y) => {
  const offset = (Math.round(y) * image.width + Math.round(x)) * 4;
  return [image.data[offset], image.data[offset + 1], image.data[offset + 2]];
};
const near = (left, right, tolerance = 40) => Math.abs(left[0] - right[0]) + Math.abs(left[1] - right[1]) + Math.abs(left[2] - right[2]) <= tolerance;
const hex = value => [1, 3, 5].map(index => Number.parseInt(value.slice(index, index + 2), 16));
const red = ([r, g, b]) => r > 150 && g < 90 && b < 90;


test('a board opens fitted on its own background, its track in KiCad’s red, and a press on a pad picks it and lights it', async (t) => {
  const page = await browser.newPage({ viewport: { width: 800, height: 500 }, deviceScaleFactor: 1 });
  t.after(() => page.close());
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.addInitScript(() => { window.Worker = undefined; window.__cadPromptDestination = 'clipboard'; });
  await page.goto(`http://127.0.0.1:${server.address().port}/?file=blinky.kicad_pcb`);
  const pane = page.getByTestId('one');
  const fitted = await frame(pane);
  const canvas = await canvasOf(pane).boundingBox();
  // The board's fit: its margin, on the whole canvas across, the panel open or not, and down between the tool strip and
  // Quick Edit the frame measures over its top and bottom (`lib/fitClearance.js`).
  const { top, bottom } = await pane.evaluate(element => {
    const frame = element.querySelector('[data-slot=cad-file-view]'), box = element.querySelector('[data-board-surface] canvas').getBoundingClientRect();
    const outer = frame.getBoundingClientRect(), style = getComputedStyle(frame);
    const strip = Number.parseFloat(style.getPropertyValue('--cad-tools-bottom')) || 0, quick = Number.parseFloat(style.getPropertyValue('--cad-quick-edit-reserve')) || 0;
    return { top: strip ? Math.max(0, outer.top + strip - box.top) : 0, bottom: quick ? Math.max(0, box.bottom - (outer.bottom - quick)) : 0 };
  });
  const room = fitPlotTransform(layoutPlot(BOARD), Math.round(canvas.width), Math.round(canvas.height) - top - bottom);
  const transform = { ...room, offsetY: room.offsetY + top };
  const at = ([x, y]) => pageToScreen(transform, x, y);
  // The board on the app's canvas: the theme's background off the page as on it, the board's area shadowed
  // over it (its 35% grey); the VBUS track (y = 15) red.
  const background = hex(boardPalette('dark').background);
  assert.ok(near(pixel(fitted, 2, 2), background, 12), `the canvas round the board: ${pixel(fitted, 2, 2)}`);
  const [cornerX, cornerY] = at([1, 1]);
  const area = background.map(channel => Math.round(channel + 0.35 * (100 - channel)));
  assert.ok(near(pixel(fitted, cornerX, cornerY), area, 12), `the board's area over it: ${pixel(fitted, cornerX, cornerY)}`);
  const [trackX, trackY] = at([30, 15]);
  assert.ok(red(pixel(fitted, trackX, trackY)), `the track: ${pixel(fitted, trackX, trackY)}`);
  // R1 pad 2 (35.825, 15): drawn as the board draws it, until a press selects it and lights it.
  const highlight = [141, 197, 255];
  const [x, y] = at([35.825, 15]);
  assert.ok(!near(pixel(fitted, x, y), highlight), `the pad as drawn first: ${pixel(fitted, x, y)}`);
  await page.mouse.click(canvas.x + x, canvas.y + y);
  await page.mouse.move(canvas.x + 2, canvas.y + 2);
  await page.waitForFunction(() => window.cadHarness.a.controller?.readState().selection[0]?.target.selectors[0] === '#R1.2');
  const lit = await frame(pane, fitted);
  assert.ok(near(pixel(lit, x, y), highlight), `the pad is lit where it is: ${pixel(lit, x, y)}`);
  assert.deepEqual(errors, []);
});

test('a board\'s zoom stands at the top-right and its Side and Style at the right midpoint, the navbar holding Preview alone', async (t) => {
  const page = await browser.newPage({ viewport: { width: 800, height: 500 }, deviceScaleFactor: 1 });
  t.after(() => page.close());
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.addInitScript(() => { window.Worker = undefined; window.__cadPromptDestination = 'clipboard'; });
  await page.goto(`http://127.0.0.1:${server.address().port}/?file=blinky.kicad_pcb`);
  const pane = page.getByTestId('one');
  await frame(pane);
  const controls = await pane.evaluate(element => [...element.querySelectorAll('[data-view-column] [data-view-column-item]'), ...element.querySelectorAll('[data-zoom-pill]')]
    .map(control => { const { x, y, width, height } = control.getBoundingClientRect(); return { x, y, width, height }; }));
  const pill = controls.at(-1);
  const stage = await pane.locator('[data-cad-canvas]').first().boundingBox();
  const strip = await pane.getByRole('group', { name: 'Interaction tools' }).boundingBox();
  assert.deepEqual(await pane.locator('[data-view-column] [data-view-column-item]').evaluateAll(buttons => buttons.map(button => button.getAttribute('data-view-column-item'))),
    ['side', 'display'], 'Side, then Style');
  assert.deepEqual([pill.height, stage.x + stage.width - pill.x - pill.width, Math.round(pill.y + pill.height / 2 - (strip.y + strip.height / 2))],
    [28, 8, 0], `the zoom: one control 28px tall, 8px in from the right, on the strip's middle line: ${JSON.stringify({ pill, strip })}`);
  assert.deepEqual(await pane.locator('[data-zoom-pill] button').evaluateAll(buttons => buttons.map(button => button.textContent)), ['100%'], 'no − or +');
  assert.deepEqual(controls.slice(0, 2).map(button => [button.height, Math.round(stage.x + stage.width - button.x - button.width)]), [[28, 8], [28, 8]], 'the column on the zoom\'s right edge');
  assert.equal((controls[0].y + controls[1].y + controls[1].height) / 2, stage.y + stage.height / 2, 'the column centred down the view');
  assert.equal(controls[1].y - controls[0].y, 30, 'the buttons are 2px apart');
  assert.deepEqual(await pane.locator('[data-navbar-view-controls] button').evaluateAll(buttons => buttons.map(button => button.getAttribute('aria-label'))), ['Preview'], 'the navbar\'s Preview alone');
  // The percentage opens the zoom's menu to its left, the zoom's commands alone.
  await pane.locator('[data-zoom-pill] [data-zoom-control]').click();
  const zoomMenu = page.getByRole('menu', { name: 'Zoom' });
  assert.equal(await zoomMenu.getAttribute('data-side'), 'left', 'the zoom\'s menu to its left');
  assert.deepEqual(await zoomMenu.getByRole('menuitem').evaluateAll(items => items.map(item => item.firstChild.textContent)),
    ['Zoom in', 'Zoom out', 'Zoom to 100%', 'Zoom to fit', 'Zoom to selection'], 'the zoom\'s commands alone');
  await page.keyboard.press('Escape');
  await zoomMenu.waitFor({ state: 'detached' });
  // Side, pressed, turns the board over and says so.
  const side = pane.locator('[data-view-column] [data-view-column-item="side"]');
  assert.equal(await side.getAttribute('data-view-side'), 'top');
  await side.click();
  await page.waitForFunction(() => document.querySelector('[data-view-column] [data-view-column-item="side"]')?.getAttribute('data-view-side') === 'bottom');
  assert.deepEqual(errors, []);
});

test('Preview draws the board lit in a view of its own: its cover lifts on the studio\'s picture of the board, Orbit turns it, and leaving gives the 2D view back as it was', async (t) => {
  const page = await browser.newPage({ viewport: { width: 800, height: 500 }, deviceScaleFactor: 1 });
  t.after(() => page.close());
  page.setDefaultTimeout(30000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.addInitScript(() => { window.Worker = undefined; window.__cadPromptDestination = 'clipboard'; });
  await page.goto(`http://127.0.0.1:${server.address().port}/?file=blinky.kicad_pcb`);
  const pane = page.getByTestId('one');
  const flat = await frame(pane);
  // Preview is the navbar's, the view's one control there; a press covers the view, and the cover lifts on Preview's own view.
  await pane.locator('[data-navbar-view-controls] [data-view-preview]').click();
  await pane.locator('[data-preview-cover]').waitFor();
  await page.waitForFunction(() => document.querySelector('[data-preview-view] canvas') && !document.querySelector('[data-preview-cover]'));
  // Render's studio, in perspective, round the slab, its floor under the board's back.
  await page.waitForFunction(() => window.__cadStage()?.bounds);
  const { stage, camera } = await page.evaluate(() => ({ stage: window.__cadStage(), camera: window.__cadCamera() }));
  assert.ok(stage.studioGround, `the studio: ${JSON.stringify(stage)}`);
  assert.equal(camera.projection, 'perspective');
  assert.deepEqual([stage.bounds.min[2], stage.bounds.max[2], stage.studioGroundZ], [-1.6, 0, -1.6], `the slab, on the floor: ${JSON.stringify(stage)}`);
  // The view on screen is Preview's (a live capture is of it): the board's face on the slab, its track in KiCad's red, lit.
  const shot = PNG.sync.read(Buffer.from(await page.evaluate(async () => {
    const bytes = new Uint8Array(await (await window.cadHarness.a.controller.capture()).arrayBuffer());
    return btoa(Array.from(bytes, byte => String.fromCharCode(byte)).join(''));
  }), 'base64'));
  let track = 0;
  for (let offset = 0; offset < shot.data.length; offset += 4) if (red([shot.data[offset], shot.data[offset + 1], shot.data[offset + 2]])) track += 1;
  assert.ok(track > 50, `the track on the lit face: ${track} red pixels`);
  // Orbit, from Preview's settings, turns the camera about the board.
  await pressInPreview(page, pane, pane.locator('[data-preview-settings]'));
  await pane.locator('[data-preview-settings-panel]').getByRole('switch', { name: 'Orbit' }).click();
  await page.waitForFunction(from => { const now = window.__cadCamera(); return now?.settling && Math.hypot(now.position[0] - from[0], now.position[1] - from[1]) > 1; }, camera.position);
  // Escape leaves: Preview's view goes, and the 2D view is the picture it was.
  await page.keyboard.press('Escape');
  await pane.locator('[data-preview-view]').waitFor({ state: 'detached' });
  assert.ok((await frame(pane)).shot.equals(flat.shot), 'the 2D view as it was left');
  assert.deepEqual(errors, []);
});

test('the panel draws its tabs and rows in one type, 12/16', async (t) => {
  const page = await browser.newPage({ viewport: { width: 800, height: 500 }, deviceScaleFactor: 1 });
  t.after(() => page.close());
  page.setDefaultTimeout(20000);
  await page.addInitScript(() => { window.Worker = undefined; window.__cadPromptDestination = 'clipboard'; });
  await page.goto(`http://127.0.0.1:${server.address().port}/?file=blinky.kicad_pcb`);
  const pane = page.getByTestId('one');
  await frame(pane);
  const type = await pane.evaluate(element => {
    const of = node => { if (!node) return null; const style = getComputedStyle(node); return `${style.fontSize}/${style.lineHeight}`; };
    const panel = element.querySelector('aside[data-flat-panel]');
    return { row: of(panel.querySelector('[data-tree-row] [data-tree-row-name], [data-tree-row]')), tab: of(panel.querySelector('[data-flat-panel-tab-name]')),
      surface: panel.getAttribute('data-panel-surface'), asides: element.querySelectorAll('aside').length };
  });
  assert.deepEqual(type, { row: '12px/16px', tab: '12px/16px', surface: 'docked', asides: 1 });
});
