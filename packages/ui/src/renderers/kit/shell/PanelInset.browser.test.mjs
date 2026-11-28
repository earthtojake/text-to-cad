import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { readFileSync } from 'node:fs';
import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { createServer } from 'node:http';
import { ENGINE_LOOK } from '@cad/core/lib/xbf/look.generated.js';
import { fixtureXbf } from '@cad/core/lib/xbf/__fixtures__/served.js';
import { harnessBundle } from '../../harness/bundle.mjs';
import { chromium } from 'playwright';

// The view's panel's one horizontal line (`--panel-inset`, `styles/globals.css`): in a real layout, every tab of a STEP
// assembly with Parameters, Position and its Motion, a board, a DXF and a GLB, every piece of content's left edge (a
// text's first glyph, an icon, a control's box, a slider's track) stands on the inset, or a tree level's step past it,
// and every right-hand value, switch and slider ends the inset from the panel's right; the navbar's first glyph, the
// logo's drawn mark, stands on the same column (the panel's toggle comes after it).
const require = createRequire(import.meta.url);
const XBF = join(dirname(require.resolve('@cad/core/lib/xbf/xbfDocument.js')), '__fixtures__');
const GLB = join(dirname(require.resolve('@cad/core/lib/render/glbMeshData.js')), 'fixtures');
const HINGE = JSON.parse(readFileSync(join(XBF, 'hinge', 'structure.json'), 'utf8'));
// The hinge (a base, an arm on a revolute elbow), given two parameters and a motion, as an engine model declares them.
HINGE.parameters = [
  { name: 'arm_length', value: 40, kind: 'float', min: 20, max: 80, step: 1, unit: 'mm', writable: true },
  { name: 'holes', value: 2, kind: 'int', min: 1, max: 6, step: 1, writable: true },
];
HINGE.kinematics.motions = { swing: { ease: 'cubic', keys: [{ t: 0, configuration: 'flat' }, { t: 1, configuration: 'raised' }] } };
const LOOK = JSON.stringify(ENGINE_LOOK);
const ENVIRONMENT = Buffer.concat([Buffer.from('#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 1 +X 1\n'), Buffer.from([255, 255, 255, 128])]);
const BOARD = readFileSync(new URL('../../board/__fixtures__/board.plot.json', import.meta.url));
const DRAWING = readFileSync(new URL('../../dxf/__fixtures__/layered.drawing.json', import.meta.url));
const MESH = readFileSync(join(GLB, 'pair.slide.glb'));
const FILES = { 'hinge.step': 'step', 'blinky.kicad_pcb': 'kicad_pcb', 'layered.dxf': 'dxf', 'pair.glb': 'glb' };
// `late.step`, the hinge again, its structure held until the test lets it go: a file whose tabs arrive after its title.
let releaseLate;
const lateStructure = new Promise(resolve => { releaseLate = resolve; });
const INSET = 16;
// A drawing's answer held back while a test looks at the panel as the file loads (`held`, released by the test).
let held = null;

let server, browser;
before(async () => {
  const { bundle, css: harnessCss } = await harnessBundle();
  const css = await readFile(new URL('../../../../dist/styles.css', import.meta.url));
  const send = (response, type, body) => { response.setHeader('Content-Type', type); response.end(body); };
  const json = (response, body) => send(response, 'application/json', typeof body === 'string' || Buffer.isBuffer(body) ? body : JSON.stringify(body));
  server = createServer((request, response) => {
    const url = new URL(request.url, 'http://test');
    const path = url.pathname, name = path.split('/').pop();
    if (path === '/harness.js') return send(response, 'text/javascript', bundle);
    if (path === '/styles.css') return send(response, 'text/css', css);
    if (path === '/harness.css') return send(response, 'text/css', harnessCss);
    const at = path.indexOf('/api/v1/');
    if (at < 0) {
      if (name === 'pair.glb') return send(response, 'model/gltf-binary', MESH);
      const part = /^\/fixtures\/([0-9a-f]+)\.xbm$/.exec(path);
      if (part) return send(response, 'application/octet-stream', readFileSync(join(XBF, 'hinge', `${part[1]}.xbm`)));
      if (/\.(woff2|ttf)$/.test(path)) { response.statusCode = 404; return response.end(); }
      return send(response, 'text/html', '<!doctype html><html><head><link rel="stylesheet" href="/styles.css"><link rel="stylesheet" href="/harness.css"><style>body { margin: 0 } #root > div { width: 100vw !important; height: 100vh !important }</style></head><body><div id="root"></div><script type="module" src="/harness.js"></script></body></html>');
    }
    const rest = path.slice(at);
    if (rest === '/api/v1/documents' && request.method === 'GET') {
      const answer = () => json(response, { documents: Object.entries({ ...FILES, 'late.step': 'step' }).map(([file, kind]) => {
        const entry = { kind, file: `/models/${file}`, url: `/${file}`, hash: `h-${file}`, bytes: 4096 };
        return { entry, revision: entry.hash };
      }) });
      return answer();
    }
    if (rest === '/api/v1/documents' && request.method === 'POST') {
      let body = '';
      request.on('data', chunk => { body += chunk; });
      request.on('end', () => {
        const file = String(JSON.parse(body || '{}').path || '').split('/').pop();
        const kind = FILES[file] || 'step';
        response.statusCode = 201;
        json(response, { id: file, kind, api: `/api/v1/documents/${kind}/${file}` });
      });
      return;
    }
    if (rest === '/api/v1/server') return json(response, { backend: 'cadgen' });
    if (rest === '/api/v1/look') return json(response, LOOK);
    if (rest === '/api/v1/look/environment') return send(response, 'application/octet-stream', ENVIRONMENT);
    // Its version, with what the engine knows live of its parameters: each can be written back.
    if (rest.endsWith('/version')) {
      return json(response, { version: HINGE.version, patch: null,
        parameters: HINGE.parameters.map(({ name }) => ({ name, writable: true, reason: null, source: null })) });
    }
    // Its .xbf: a stand-in the harness's stand-in core reads (`harness/index.tsx`), its parts under `/fixtures/`.
    const source = () => { response.setHeader('ETag', `"${HINGE.version}"`); send(response, 'application/octet-stream', Buffer.from(fixtureXbf(HINGE))); };
    if (rest.endsWith('/source') && rest.includes('/late.step/')) { lateStructure.then(source); return; }
    if (rest.endsWith('/source')) return source();
    if (rest.endsWith('/plot')) return json(response, BOARD);
    if (rest.endsWith('/drawing')) return Promise.resolve(held).then(() => json(response, DRAWING));
    response.statusCode = 404;
    json(response, { error: 'not found' });
  });
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve); });
  browser = await chromium.launch({ headless: true, args: (process.platform === 'darwin' && process.env.CAD_TEST_SWIFTSHADER !== '1')
    ? ['--use-angle=metal'] : ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
});
after(async () => {
  await browser?.close();
  if (server) await new Promise(resolve => server.close(resolve));
});

// Every visible piece of the panel's content, measured where it is drawn: a text node's glyphs (a range round its
// trimmed text), an icon, a control (a field, a switch, a slider's track) and a box round a choice (a select's or a
// dropdown's trigger, a checkbox: its glyphs are inside it, so not measured). Each is `{ left, right, kind, text, depth,
// line, where, path }`, x from the panel's left; `depth` a tree row's level, `line` the row it is on (its top, rounded).
// A slider's thumb, which stands where its value puts it, is not measured.
function measurePanel() {
  const panel = document.querySelector('[data-testid="one"] [data-flat-panel]');
  const box = panel.getBoundingClientRect();
  const items = [];
  const shown = element => {
    for (let node = element; node && node !== panel; node = node.parentElement) {
      const style = getComputedStyle(node);
      if (style.visibility === 'hidden' || style.display === 'none' || node.hidden || node.getAttribute('aria-hidden') === 'true' && style.visibility !== 'visible' && node.closest('[data-tab-ruler], [data-more-ruler]')) return false;
      if (node.classList.contains('invisible') || node.classList.contains('sr-only')) return false;
    }
    const rect = element.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0 && rect.bottom > box.top && rect.top < box.bottom;
  };
  const depthOf = element => {
    const row = element.closest('[data-tree-row]');
    return row ? row.querySelectorAll(':scope > [data-tree-guide]').length : 0;
  };
  const push = (element, rect, kind, text = '') => items.push({ left: rect.left - box.left, right: rect.right - box.left, kind, text: text.slice(0, 40),
    depth: depthOf(element), line: Math.round(rect.top - box.top), mid: (rect.top + rect.bottom) / 2 - box.top, where: element.closest('[data-flat-panel-head]') ? 'head' : 'body',
    path: [element.closest('[data-tree-row]') ? 'row' : '', element.closest('[data-flat-panel-tab]') ? 'tab' : ''].filter(Boolean).join(','),
    // Inside a button or a box: what its box holds, the box's edge the one on the line (a tab's name, Save's word, a
    // dropdown's choice).
    held: Boolean(element.closest('button, [aria-haspopup]')) });
  const walker = document.createTreeWalker(panel, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const text = node.textContent;
    if (!text.trim() || !shown(node.parentElement)) continue;
    if (node.parentElement.closest('input, textarea, [data-panel-grip]')) continue;
    const start = text.length - text.trimStart().length, end = text.trimEnd().length;
    const range = document.createRange();
    range.setStart(node, start);
    range.setEnd(node, end);
    // What a clipping box round it (a name that truncates) leaves of it: glyphs cut off are not drawn.
    let clip = Infinity;
    for (let box = node.parentElement; box && box !== panel; box = box.parentElement) {
      if (getComputedStyle(box).overflowX !== 'visible') clip = Math.min(clip, box.getBoundingClientRect().right);
    }
    const rects = [...range.getClientRects()].filter(rect => rect.width > 0 && rect.left < clip - 0.5);
    if (!rects.length) continue;
    const left = Math.min(...rects.map(rect => rect.left)), right = Math.min(clip, Math.max(...rects.map(rect => rect.right)));
    push(node.parentElement, { left, right, top: rects[0].top, bottom: Math.max(...rects.map(rect => rect.bottom)) }, 'text', text.trim());
  }
  const BOX = '[data-flat-panel-body] :is([data-value-dropdown], [aria-haspopup=menu], [data-slot=checkbox])';
  // The search's field is no box (no border, fill or ring): its magnifier and its X are what stand on the insets.
  for (const element of panel.querySelectorAll(`svg, input:not([type=hidden]):not([type=range]):not([data-flat-panel-search] input), [role=switch], [data-slider-field-track], ${BOX}`)) {
    if (element.closest('svg') !== element && element.tagName.toLowerCase() !== 'svg' && element.closest('svg')) continue;
    if (element.tagName.toLowerCase() === 'svg' && element.parentElement.closest('svg')) continue;
    if (!shown(element)) continue;
    if (element.matches('svg') && element.parentElement.closest(BOX)) continue;
    const kind = element.matches('svg') ? 'icon' : element.matches('[data-slider-field-track]') ? 'track' : element.matches('[role=switch]') ? 'switch'
      : element.matches(BOX) ? 'box' : 'control';
    push(element, element.getBoundingClientRect(), kind, element.getAttribute('aria-label') || '');
  }
  return { width: box.width, clientWidth: panel.clientWidth, items };
}

const open = async (t, file, viewport = { width: 1280, height: 800 }) => {
  const page = await browser.newPage({ viewport, deviceScaleFactor: 1 });
  t.after(() => page.close().catch(() => {}));
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.addInitScript(() => { window.Worker = undefined; window.__cadPromptDestination = 'clipboard'; });
  await page.goto(`http://127.0.0.1:${server.address().port}/?file=${file}`);
  const pane = page.getByTestId('one');
  await pane.locator('[data-navbar-panel="left"]').first().waitFor();
  if (await pane.locator('[data-navbar-panel="left"][aria-expanded="false"]').count()) await pane.locator('[data-navbar-panel="left"]').first().click();
  await pane.locator('[data-flat-panel]').waitFor();
  return { page, pane, errors };
};

/** Every tab's id, shown or in the row's ⋯; a single tab's panel answers one with no id. */
async function tabIds(pane) {
  return pane.locator('[data-flat-panel] [data-flat-panel-section], [data-flat-panel] [role=tabpanel]').evaluateAll(nodes =>
    [...new Set(nodes.map(node => node.getAttribute('data-flat-panel-section') || node.id.replace(/^flat-panel-body-/, '')).filter(Boolean))]);
}
async function chooseTab(page, pane, id) {
  // The row's fit settles after a choice (a tab from ⋯ takes the last shown one's place): read it once it has.
  await settle(page);
  const tab = pane.locator(`[data-flat-panel] [data-flat-panel-tab="${id}"]`);
  if (await tab.count()) { await tab.click(); return; }
  const more = pane.locator('[data-flat-panel] [data-flat-panel-more]');
  if (await more.count()) {
    // A menu still closing from the last choice takes no press: open it once it has gone.
    await page.locator('[data-flat-panel-more-menu]').waitFor({ state: 'detached' });
    await more.click();
    await page.locator(`[data-flat-panel-more-tab="${id}"]`).click();
  }
}
const settle = page => page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));

// What the inset asks of one tab's measures (`--panel-inset`, 16px; a tree level 10px more): nothing left of its level's
// line or past the right inset (the panel's `clientWidth`, inside its 1px rule, less 16px); each line's first piece, in
// the panel's left half, on its level's line — a row's glyph slot, or its name 16px after an empty slot — but a box,
// which stands in its row's control column, and a right-aligned line; and every right-hand piece ends on the right inset: a switch, a slider's
// track, a box, and the last piece of a line in the right half (a row's last action, a value's unit, the head's last
// icon), but a word a button or a box holds, whose box stands on the line.
const LEVEL = 10, NAME = 16;
function offInset({ clientWidth, items }) {
  const right = clientWidth - INSET, near = (value, line) => Math.abs(value - line) <= 0.5;
  const off = [];
  for (const item of items) {
    const level = INSET + LEVEL * item.depth;
    if (item.left < level - 0.5 || item.right > right + 0.5) off.push(['outside the insets', item]);
    if (['switch', 'track', 'box'].includes(item.kind) && !near(item.right, right)) off.push(['not ending on the right inset', item]);
  }
  // A line is what stands centred on one row: a field and its unit, a name and its count. By their middles, not their
  // tops: a text's box and a field's box differ in height with the font, and their tops by a pixel or two.
  const lines = [];
  for (const item of items.filter(item => item.kind !== 'box').sort((a, b) => a.mid - b.mid)) {
    const line = lines.find(group => group.where === item.where && Math.abs(group.mid - item.mid) <= 4);
    if (line) line.items.push(item); else lines.push({ where: item.where, mid: item.mid, items: [item] });
  }
  for (const { items: line } of lines) {
    // A row's words (its name, its count) run on from its glyph: only its actions end on the right inset.
    const last = line.filter(item => !item.held && !(item.kind === 'text' && item.path.includes('row'))).reduce((a, b) => (b.right > a.right ? b : a), { right: -Infinity });
    if (last.left > clientWidth / 2 && !near(last.right, right)) off.push(['a line not ending on the right inset', last]);
    // A line of one text ending on the right inset is right-aligned (Parameters' status over Reset and Save).
    const first = line.reduce((a, b) => (b.left < a.left ? b : a));
    const level = INSET + LEVEL * first.depth, aligned = line.length === 1 && first.kind === 'text' && near(first.right, right);
    // A word a button holds that starts within 8px of the middle (Parameters' Reset, in the 216px panel) is an action of the row's
    // right-hand group, not where a line starts: its box is held to the insets above.
    const action = first.held && first.kind === 'text' && first.left > clientWidth / 2 - 8;
    if (first.left < clientWidth / 2 && !aligned && !action && !near(first.left, level) && !near(first.left, level + NAME)) off.push(['a line not starting on the inset', first]);
  }
  return off;
}

async function report(page, pane, label) {
  const ids = await tabIds(pane);
  const all = [];
  for (const id of ids.length ? ids : [null]) {
    if (id) await chooseTab(page, pane, id);
    await settle(page);
    const { width, clientWidth, items } = await page.evaluate(measurePanel);
    all.push({ tab: id, width, clientWidth, items });
  }
  // The search open, over the first tab it covers: its magnifier on the inset, its X's glyph ending on the right one.
  if (await pane.locator('[data-flat-panel-search-open]').count()) {
    await pane.locator('[data-flat-panel-search-open]').click();
    await pane.locator('[data-flat-panel-search] input').fill('a');
    await settle(page);
    const { width, clientWidth, items } = await page.evaluate(measurePanel);
    all.push({ tab: 'search', width, clientWidth, items });
    await page.keyboard.press('Escape');
    await pane.locator('[data-flat-panel-search]').waitFor({ state: 'detached' });
  }
  if (process.env.PANEL_INSET_DUMP) console.log(JSON.stringify({ label, all }, null, 1));
  return all;
}

for (const file of Object.keys(FILES)) {
  test(`${file}: the panel's content stands on the inset`, async t => {
    const { page, pane, errors } = await open(t, file);
    for (const { tab, clientWidth, items } of await report(page, pane, file)) {
      assert.ok(items.length > 0, `${file}, ${tab}: something measured`);
      assert.equal(clientWidth, 215, `${file}, ${tab}: the 216px panel, inside its 1px rule`);
      assert.deepEqual(offInset({ clientWidth, items }), [], `${file}, ${tab}: every piece on the inset`);
    }
    // Opening the search (its icon, or /) and closing it move nothing under the head: the body's top, the open tab's
    // first row and the scroll stay at their pixel, in a single title's row (the drawing) and the tabs' (the model, its
    // last tab open: not one the search covers).
    if (file === 'hinge.step' || file === 'layered.dxf') {
      const still = () => page.evaluate(() => {
        const panel = document.querySelector('[data-testid="one"] [data-flat-panel]'), body = panel.querySelector('[data-flat-panel-body]');
        const shown = body.querySelector(':scope > [data-flat-panel-section]:not([hidden])');
        const first = shown?.querySelector('[data-tree-row], [data-slider-field], [data-panel-row], li, button') ?? shown;
        const box = element => { const rect = element.getBoundingClientRect(); return [rect.left, rect.top, rect.width, rect.height]; };
        return { body: body.getBoundingClientRect().top, first: first ? box(first) : null, scroll: panel.querySelector('[data-flat-panel-scroller]').scrollTop };
      });
      const before = await still();
      await pane.locator('[data-flat-panel-search-open]').click();
      await pane.locator('[data-flat-panel-search] input').waitFor();
      assert.deepEqual(await still(), before, `${file}: the search's icon moves nothing`);
      await page.keyboard.press('Escape');
      await pane.locator('[data-flat-panel-search]').waitFor({ state: 'detached' });
      assert.deepEqual(await still(), before, `${file}: closing it moves nothing`);
      await pane.locator('[data-cad-surface]').focus();
      await page.keyboard.press('/');
      await pane.locator('[data-flat-panel-search] input').waitFor();
      assert.deepEqual(await still(), before, `${file}: / moves nothing`);
      await page.keyboard.press('Escape');
      await pane.locator('[data-flat-panel-search]').waitFor({ state: 'detached' });
    }
    // The collapsed panel peeking over the view (a mouse resting on its toggle) is the same panel, on the same lines.
    if (file === 'hinge.step') {
      // The surface's gaps to the view's frame (left, top, bottom): pinned it touches the edges; peeked it is a card
      // standing in from them, its content where the pinned panel's is.
      const gaps = () => page.evaluate(() => {
        const pane = document.querySelector('[data-testid="one"]'), frame = pane.querySelector('[data-cad-surface]').getBoundingClientRect();
        const surface = (pane.querySelector('[data-panel-peek-card]') ?? pane.querySelector('aside[data-flat-panel]')).getBoundingClientRect();
        return [surface.left - frame.left, surface.top - frame.top, frame.bottom - surface.bottom].map(value => Math.round(value * 2) / 2);
      });
      const pinned = await page.evaluate(measurePanel);
      assert.deepEqual(await gaps(), [0, 0, 0], 'pinned, the panel touches the frame\'s edges');
      // Closed by a click, the pointer still on the toggle: it peeks only once the pointer comes to rest on it again.
      await pane.locator('[data-navbar-panel="left"]').click();
      await page.mouse.move(900, 600);
      await pane.locator('[data-navbar-panel="left"]').hover();
      await pane.locator('aside[data-panel-peek]').waitFor();
      // Measured where it comes to rest: once its slide in is over.
      await page.waitForFunction(() => document.querySelector('[data-testid="one"] aside[data-panel-peek]').getAnimations().every(animation => animation.playState === 'finished'));
      await settle(page);
      const peeked = await page.evaluate(measurePanel);
      assert.deepEqual([peeked.clientWidth, offInset(peeked)], [215, []], 'the peeked panel on the inset: its 216px default less the 1px border');
      assert.ok((await gaps()).every(gap => gap >= 2), `peeked, a card clear of the frame's edges: ${await gaps()}`);
      // The same tab's content, where the pinned panel drew it.
      const at = ({ items }) => items.filter(item => item.where === 'body' || item.path === 'tab').map(item => [item.text, item.kind, Math.round(item.left * 2) / 2, item.line]);
      assert.deepEqual(at(peeked), at(pinned), 'nothing in the peeked panel moves');
    }
    assert.deepEqual(errors, []);
  });
}

// While a file loads, a structure tab with no row shows placeholder rows on the rows' own lines: each glyph block on the
// inset, each name's bar where a name starts (16px after the glyph's line), none past the right inset; the first under
// the head's one block where the first real row then stands.
test('a loading tab\'s placeholder rows stand on the inset, where the page\'s own stand-in drew them before the view was up', async t => {
  let release;
  held = new Promise(resolve => { release = resolve; });
  t.after(() => { release(); held = null; });
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1 });
  t.after(() => page.close().catch(() => {}));
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  // The page's own phase held too (the harness's stat, `window.__cadHoldStat`), until the test lets it go.
  await page.addInitScript(() => { window.Worker = undefined; window.__cadHoldStat = new Promise(resolve => { window.__cadReleaseStat = resolve; }); });
  await page.goto(`http://127.0.0.1:${server.address().port}/?file=layered.dxf`);
  const pane = page.getByTestId('one');
  // The panel's box, its head's height and its first placeholder row's top, from the page's left and top.
  const place = selector => page.evaluate(selector => {
    const aside = document.querySelector(`[data-testid="one"] ${selector}`), box = aside.getBoundingClientRect();
    const head = aside.querySelector('[data-panel-head]').getBoundingClientRect(), row = aside.querySelector('[data-tree-row-placeholder]').getBoundingClientRect();
    return [box.left, box.width, head.height, row.top];
  }, selector);
  // The page's phase (the file not looked up yet): its stand-in; then the view's, the drawing still on its way.
  await pane.locator('aside[data-panel-loading] [data-tree-row-placeholder]').first().waitFor();
  const before = await place('aside[data-panel-loading]');
  const stand = await page.evaluate(() => {
    const rect = document.querySelector('[data-testid="one"] aside[data-panel-loading] [data-panel-loading-title]').getBoundingClientRect();
    return [Math.round(rect.left * 2) / 2, Math.round((rect.top + rect.height / 2) * 2) / 2];
  });
  await page.evaluate(() => window.__cadReleaseStat());
  await pane.locator('[data-flat-panel] [data-tree-row-placeholder]').first().waitFor();
  assert.deepEqual(await place('[data-flat-panel]'), before, 'nothing moves as the view takes over from the page\'s stand-in');
  // The stand-in's bar stands where the view's lone title's name then does: on the inset, centred on the head's row.
  const textAt = selector => page.evaluate(selector => {
    const rect = document.querySelector(`[data-testid="one"] ${selector}`).getBoundingClientRect();
    return [Math.round(rect.left * 2) / 2, Math.round((rect.top + rect.height / 2) * 2) / 2];
  }, selector);
  assert.deepEqual(await textAt('[data-flat-panel-heading] > span'), stand, 'the stand-in\'s title bar where the title\'s name stands');
  const placed = await page.evaluate(() => {
    const panel = document.querySelector('[data-testid="one"] [data-flat-panel]'), left = panel.getBoundingClientRect().left;
    const edges = selector => [...panel.querySelectorAll(selector)].map(node => node.getBoundingClientRect()).map(rect => [rect.left - left, rect.right - left]);
    return { clientWidth: panel.clientWidth, glyphs: edges('[data-tree-row-placeholder-glyph]'), names: edges('[data-tree-row-placeholder-name]'),
      top: panel.querySelector('[data-tree-row-placeholder]').getBoundingClientRect().top - panel.getBoundingClientRect().top };
  });
  assert.equal(placed.glyphs.length, 6, 'six placeholder rows');
  const right = placed.clientWidth - INSET;
  assert.deepEqual(placed.glyphs.filter(([left, end]) => Math.abs(left - INSET) > 0.5 || end > right), [], 'every glyph block on the inset');
  assert.deepEqual(placed.names.filter(([left, end]) => Math.abs(left - INSET - 16) > 0.5 || end > right + 0.5), [], 'every name bar where a name starts');
  release();
  await pane.locator('[data-flat-panel] [data-layer-row]').first().waitFor();
  assert.equal(await pane.locator('[data-flat-panel] [data-tree-row-placeholder]').count(), 0, 'gone as the layers arrive');
  const rowTop = await page.evaluate(() => {
    const panel = document.querySelector('[data-testid="one"] [data-flat-panel]');
    return panel.querySelector('[data-flat-panel-body] [data-tree-row]').getBoundingClientRect().top - panel.getBoundingClientRect().top;
  });
  assert.equal(placed.top, rowTop, 'the first placeholder row where the first row then stands');
  assert.deepEqual(errors, []);
});

// The peek from the page's first frame: collapsed (an 840px window: under 640px + the 216px panel), a mouse resting on
// the navbar's toggle while the page itself is still looking the file up peeks the stand-in, the view's peek's card;
// when the view arrives with the card up, the view's panel takes the card over where it stands: never gone, no slide.
test('the collapsed panel peeks from the page\'s first frame, and the view takes the card over where it stands', async t => {
  let release;
  held = new Promise(resolve => { release = resolve; });
  t.after(() => { release(); held = null; });
  const page = await browser.newPage({ viewport: { width: 840, height: 700 }, deviceScaleFactor: 1 });
  t.after(() => page.close().catch(() => {}));
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.addInitScript(() => { window.Worker = undefined; window.__cadHoldStat = new Promise(resolve => { window.__cadReleaseStat = resolve; }); });
  await page.goto(`http://127.0.0.1:${server.address().port}/?file=layered.dxf`);
  await page.addStyleTag({ content: '#root > div { width: 840px !important; height: 700px !important; }' });
  const pane = page.getByTestId('one');
  const toggle = pane.locator('[data-navbar-panel="left"]');
  await toggle.waitFor();
  assert.equal(await toggle.getAttribute('aria-expanded'), 'false', 'collapsed in the page\'s phase');
  const box = await toggle.boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  const standIn = pane.locator('aside[data-panel-peek][data-panel-loading]');
  await standIn.waitFor();
  await page.waitForFunction(() => document.querySelector('[data-testid="one"] aside[data-panel-peek]').getAnimations().every(animation => animation.playState === 'finished'));
  const rect = () => page.evaluate(() => {
    const card = document.querySelector('[data-testid="one"] [data-panel-peek-card]').getBoundingClientRect();
    return [card.left, card.top, card.width, card.height];
  });
  const before = await rect();
  // Watch for a frame with no card, and for a slide, as the view takes over.
  await page.evaluate(() => {
    window.__peekGaps = 0; window.__peekSlides = 0;
    const root = document.querySelector('[data-testid="one"]');
    new MutationObserver(() => {
      const aside = root.querySelector('aside[data-panel-peek]');
      if (!aside) window.__peekGaps += 1;
      else if (aside.getAnimations().some(animation => animation.playState === 'running')) window.__peekSlides += 1;
    }).observe(root, { subtree: true, childList: true, attributes: true });
  });
  await page.evaluate(() => window.__cadReleaseStat());
  await pane.locator('aside[data-flat-panel][data-panel-peek]').waitFor();
  assert.equal(await standIn.count(), 0, 'the stand-in gone, the view\'s panel in its place');
  assert.deepEqual(await rect(), before, 'the card where it stood');
  assert.deepEqual(await page.evaluate(() => [window.__peekGaps, window.__peekSlides]), [0, 0], 'never gone, never sliding again');
  release();
  assert.deepEqual(errors, []);
});

// A file's other tabs arrive after it has loaded (a model's Params, Joints and Motion come with its structure): the head
// is one block for its lone title and for its tabs, so the body's top, where its first row stands, does not move.
// A lone title has no rule under it; the tabs that arrive later bring theirs and its 8px, so the body steps down by
// exactly that (8px and the 1px rule) and its first row still stands 8px into it.
test('a file whose tabs arrive after its title: the head gains the tabs\' rule and nothing else moves', async t => {
  const { page, pane } = await open(t, 'late.step');
  const place = () => page.evaluate(() => {
    const panel = document.querySelector('[data-testid="one"] [data-flat-panel]'), top = panel.getBoundingClientRect().top;
    const row = panel.querySelector('[data-flat-panel-body] [data-tree-row]');
    return { head: panel.querySelector('[data-flat-panel-head]').getBoundingClientRect().height,
      body: panel.querySelector('[data-flat-panel-body]').getBoundingClientRect().top - top, row: row ? row.getBoundingClientRect().top - top : null };
  });
  await pane.locator('[data-flat-panel] [data-flat-panel-heading]').waitFor();
  const loading = await place();
  releaseLate();
  await pane.locator('[data-flat-panel] [role=tab]').first().waitFor();
  await pane.locator('[data-flat-panel] [data-flat-panel-body] [data-tree-row]').first().waitFor();
  const loaded = await place();
  assert.deepEqual([loaded.head, loaded.body], [loading.head + 9, loading.body + 9], `the head and the body's top: ${JSON.stringify({ loading, loaded })}`);
  // The first row stands at the body's top and its 8px.
  assert.equal(loaded.row, loaded.body + 8);
});

// The panel's foot (`file-viewer/PanelFoot.jsx`: the host's links and Settings), where the host has a home: the one the
// home's sidebar ends in, pinned at the panel's bottom under a rule its full width, on the panel's own lines. A tab's
// sticky actions row (Params' Reset and Save) stays in the scroller, flush against it wherever the tab is scrolled.
test('a document\'s panel ends in the panel\'s foot: under a full-width rule, on the inset, a tab\'s own actions flush against it; in the peek and a phone\'s sheet too', async t => {
  const rect = locator => locator.evaluate(node => { const { x, y, right, bottom, width, height } = node.getBoundingClientRect(); return { x, y, right, bottom, width, height }; });
  const tilesOf = foot => foot.locator('a, button').evaluateAll(nodes => nodes.map(node => { const { x, y, right, bottom, width, height } = node.getBoundingClientRect();
    return { name: node.getAttribute('aria-label'), x, y, right, bottom, width, height }; }));
  // A short window, so the Params tab has more than fits and its actions row is stuck at the scroller's bottom.
  const { page, pane, errors } = await open(t, 'hinge.step&home=1&links=1', { width: 1280, height: 220 });
  const panel = pane.locator('[data-flat-panel]');
  const foot = panel.locator('[data-app-foot]');
  await foot.waitFor();
  const side = await rect(panel), at = await rect(foot);
  // Pinned at the panel's bottom, its rule a hairline from the panel's left edge to its own right rule.
  assert.deepEqual([at.x - side.x, at.right - side.x, at.bottom], [0, 231, side.bottom]);
  assert.equal(await foot.evaluate(node => getComputedStyle(node).borderTopWidth), '1px');
  // The links and the cog: the control's 28px, 8px under the rule and over the panel's bottom, the first glyph and the
  // cog's on the panel's two lines (16px in), as in the home's sidebar.
  const tiles = await tilesOf(foot);
  assert.deepEqual(tiles.map(({ name, width, height, y, bottom }) => [name, width, height, y, bottom]),
    ['GitHub', 'Discord', 'Send feedback', 'Settings'].map(name => [name, 28, 28, at.y + 9, side.bottom - 8]));
  const glyphs = await foot.locator('svg').evaluateAll(nodes => nodes.map(node => { const { x, right } = node.getBoundingClientRect(); return { x, right }; }));
  assert.deepEqual([glyphs[0].x - side.x, glyphs.at(-1).right - side.x], [INSET, 231 - INSET]);
  // The navbar's first glyph over the panel, the logo's drawn mark (its artwork 2px inside its image), on the same line;
  // the panel's toggle after it.
  const mark = await rect(pane.locator('[data-viewer-navbar] [data-navbar-logo] img'));
  assert.equal(mark.x + 2 - side.x, INSET);
  assert.ok((await rect(pane.locator('[data-viewer-navbar] [data-navbar-panel="left"]'))).x >= mark.right, 'the toggle after the logo');
  // Params: its Reset and Save stay over the foot, in the scroller, flush against the foot's rule at the top of the
  // scroll, on the way and at its end.
  await chooseTab(page, pane, 'parameters');
  await settle(page);
  const scroller = panel.locator('[data-flat-panel-scroller]');
  const actions = panel.locator('[data-parameters-foot]');
  assert.ok(await scroller.evaluate(node => node.scrollHeight > node.clientHeight + 8), 'the tab has more than fits');
  assert.equal(await actions.evaluate((node, scroller) => scroller.contains(node), await scroller.elementHandle()), true);
  const flush = async () => [Math.round((await rect(actions)).bottom), Math.round((await rect(foot)).y)];
  assert.deepEqual(await flush(), [at.y, at.y], 'flush at the top of the scroll');
  await scroller.evaluate(node => { node.scrollTop = 12; });
  assert.deepEqual(await flush(), [at.y, at.y], 'flush on the way');
  await scroller.evaluate(node => { node.scrollTop = node.scrollHeight; });
  await settle(page);
  assert.deepEqual(await flush(), [at.y, at.y], 'flush at the end, with no jump');
  // The cog's menu opens upward: the settings left of the app's menu, no links.
  await foot.getByRole('button', { name: 'Settings' }).click();
  const menu = page.getByRole('menu', { name: 'Settings' });
  await menu.waitFor();
  assert.deepEqual([await menu.getAttribute('data-side'), await menu.locator('[data-link]:not([data-link="made-by"])').count()], ['top', 0]);
  await page.keyboard.press('Escape');
  await menu.waitFor({ state: 'detached' });
  // Collapsed, the peek has the same foot, inside its card.
  const toggle = pane.locator('[data-navbar-panel="left"]');
  await toggle.click();
  await panel.waitFor({ state: 'hidden' });
  await page.mouse.move(900, 200);
  await toggle.hover();
  await pane.locator('aside[data-flat-panel][data-panel-peek]').waitFor();
  await page.waitForFunction(() => document.querySelector('[data-testid="one"] aside[data-panel-peek]').getAnimations().every(animation => animation.playState === 'finished'));
  const card = await rect(pane.locator('[data-panel-peek-card]'));
  const peeked = await tilesOf(foot);
  assert.deepEqual(peeked.map(({ name }) => name), ['GitHub', 'Discord', 'Send feedback', 'Settings']);
  assert.ok(peeked.every(tile => tile.x >= card.x && tile.right <= card.right && tile.bottom <= card.bottom && tile.y === tiles[0].y), `the foot's tiles in the card, where the pinned panel's stand: ${JSON.stringify(peeked)}`);
  assert.deepEqual(errors, []);
  // A phone's sheet: the foot at its bottom, its tiles a finger's 36px.
  const phone = await open(t, 'hinge.step&home=1&links=1', { width: 390, height: 700 });
  const sheet = phone.page.locator('[data-panel-sheet]');
  const sheetFoot = sheet.locator('[data-app-foot]');
  await sheetFoot.waitFor();
  await phone.page.waitForFunction(() => document.querySelector('[data-panel-sheet]').getAnimations().every(animation => animation.playState === 'finished'));
  const place = await rect(sheet), low = await rect(sheetFoot);
  assert.deepEqual([low.x, Math.round(low.bottom), Math.round(place.bottom)], [0, 700, 700]);
  assert.deepEqual((await tilesOf(sheetFoot)).map(({ name, height, bottom }) => [name, height, Math.round(bottom)]),
    ['GitHub', 'Discord', 'Send feedback', 'Settings'].map(name => [name, 36, 700 - 8]));
  assert.deepEqual(phone.errors, []);
});
