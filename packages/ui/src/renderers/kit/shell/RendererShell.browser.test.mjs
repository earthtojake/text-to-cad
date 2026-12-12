import assert from 'node:assert/strict';
import { pressInPreview } from '../../harness/preview.mjs';
import { after, before, test } from 'node:test';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { createServer } from 'node:http';
import { harnessBundle } from '../../harness/bundle.mjs';
import { documentRoutes } from '../../harness/documents.mjs';
import { chromium } from 'playwright';
import { PNG } from 'pngjs';
import { fixtureDxf } from '@cad/core/lib/xbf/__fixtures__/served.js';
import * as THREE from 'three';
import { fitRoom, interactiveCameraFrameForBounds } from '../../../../dist/renderers/kit/camera/viewportCameraFit.js';
import { DEFAULT_VIEW_DIRECTION, WORLD_UP } from '../../../../dist/renderers/kit/camera/viewportCameraKit.js';
import { CAD_DEFAULT_VERTICAL_FOV_DEGREES } from '../../../../dist/renderers/kit/camera/cameraLens.js';
import { AXIS_GIZMO_PLACEMENT } from '../../../../dist/renderers/kit/camera/AxisGizmo.js';

// A software WebGL renderer (SwiftShader, llvmpipe: Linux CI) caps the pixel ratio at 1, idle and
// moving (`useViewerRuntime.js`), so the hardware-only ratio checks read the policy that applies.
const softwareWebGl = page => page.evaluate(() => {
  const gl = document.createElement('canvas').getContext('webgl');
  const info = gl?.getExtension('WEBGL_debug_renderer_info');
  const name = String(info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : gl?.getParameter(gl.RENDERER) || '');
  return /swiftshader|llvmpipe|softpipe|software rasterizer|lavapipe/i.test(name);
});

// The harness renders its panes at a fixed CSS size; the spec draws them smaller, so a software
// GL (CI's SwiftShader) has fewer pixels to fill and a screenshot fewer to read.
const HARNESS_SIZE = '<style>#root > div { width: 960px !important; height: 500px !important; }</style>';

// One harness bundle and one browser for the file; every test serves its own files and opens its
// own page. (A browser's first WebGL page pays for compiling the viewer's shaders; later pages
// reuse them.)
let bundle, compiledCss, browser;
before(async () => {
  ({ bundle } = await harnessBundle());
  compiledCss = await readFile(new URL('../../../../dist/styles.css', import.meta.url));
  browser = await chromium.launch({ headless: true, args: (process.platform === 'darwin' && process.env.CAD_TEST_SWIFTSHADER !== '1')
    ? ['--use-angle=metal'] : ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
});
after(async () => {
  await browser?.close();
});

/**
 * A server for one test: the harness page, and `route(url, root, response)` for the workspace
 * behind it (it answers `true` for what it served), and `upgrade` for its page's event socket (a document's routes'
 * own). A harness-only renderer's files are its own, so an empty catalog serves it, and the fonts it asks for are not
 * found.
 */
/** A mesh file the engine holds as its document (`/api/documents`, its bytes by name), at `/models/<name>`. */
const meshDocument = (name, bytes) => documentRoutes([{ path: `/models/${name}`, id: name, version: () => 'v1', size: () => bytes.length, bytes: () => bytes }]);

async function serve(t, route = () => false, upgrade = (_request, socket) => socket.destroy()) {
  const server = createServer((request, response) => {
    const url = new URL(request.url, 'http://test');
    const root = url.pathname.split('/')[1];
    if (url.pathname === '/harness.js') { response.setHeader('Content-Type', 'text/javascript'); response.end(bundle); }
    else if (url.pathname === '/styles.css') { response.setHeader('Content-Type', 'text/css'); response.end(compiledCss); }
    else if (route(url, root, response, request)) return;
    else if (/\.(woff2|ttf)$/.test(url.pathname)) { response.statusCode = 404; response.end(); }
    else { response.setHeader('Content-Type', 'text/html'); response.end(`<!doctype html><html><head><title>Host title</title><link rel="stylesheet" href="/styles.css">${HARNESS_SIZE}</head><body><div id="root"></div><script type="module" src="/harness.js"></script></body></html>`); }
  });
  // An upgraded socket is the server's no longer (`closeAllConnections` passes it by) but still one of its connections.
  const sockets = new Set();
  server.on('upgrade', (request, socket, head) => {
    sockets.add(socket);
    socket.on('close', () => sockets.delete(socket));
    upgrade(request, socket, head);
  });
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve); });
  // Closed with its connections, the page's event socket among them: a test's after-hooks run in the order they were
  // added, so this runs before the page's close, and a request the page still has open (a held or long one, or the
  // socket) kept `close` waiting for ever: the spec stalled between tests, idle.
  t.after(() => new Promise(resolve => {
    server.close(resolve);
    server.closeAllConnections();
    for (const socket of sockets) socket.destroy();
  }));
  return `http://127.0.0.1:${server.address().port}`;
}

async function newPage(t, { deviceScaleFactor = 1, timeout = 15000 } = {}) {
  const page = await browser.newPage({ viewport: { width: 960, height: 500 }, deviceScaleFactor });
  t.after(() => page.close());
  page.setDefaultTimeout(timeout);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  return { page, errors };
}
// Two frames on: what a change asked for has been drawn.
const settle = page => page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));

// The shell end to end, in a real browser, under the smallest renderer that mounts it: a
// one-triangle mesh file. Everything asserted here is the shell's (kit/shell), so it holds
// for every renderer built on it. Inline fixture bytes are served in memory with a private
// temporary harness.
const mesh = 'solid triangle\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 20 0 0\nvertex 0 20 0\nendloop\nendfacet\nendsolid triangle\n';

// A phone's scale (`globals.css`, `docs/design-system.md`, "Two scales"): the primitives read the tokens, so at the phone
// breakpoint every control is 36px and every text 2px over the desktop's, from the navbar to the strip (15/20), a menu
// and the panel's tabs (14/20);
// the navbar's left controls 8px apart inside the row's inset, its ⋯ last at its right, each taking 44px to press; a
// finger's tap leaves no fill or ring behind.
test('a phone\'s scale: the primitives read the tokens (36px controls, each text 2px up), and a tap leaves no fill or ring', async (t) => {
  const origin = await serve(t);
  const context = await browser.newContext({ viewport: { width: 390, height: 700 }, hasTouch: true });
  t.after(() => context.close());
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  await page.goto(`${origin}/?file=panel.harness&home=1`);
  await page.addStyleTag({ content: '#root > div { width: 390px !important; height: 700px !important; }' });
  const pane = page.getByTestId('one');
  await pane.locator('[data-viewer-navbar] [data-testid="file-actions"]').waitFor();
  const SELECTORS = ['[data-navbar-logo]', '[data-navbar-panel="left"]', '[data-file-name]', '[data-testid="file-actions"]'];
  const row = () => pane.locator('[data-viewer-navbar]').evaluate((bar, selectors) => {
    const top = bar.getBoundingClientRect();
    const boxes = selectors.map(selector => bar.querySelector(selector).getBoundingClientRect());
    const more = bar.querySelector('[data-testid="file-actions"]');
    return { left: Math.round(boxes[0].left - top.left), heights: boxes.map(box => Math.round(box.height)), widths: [0, 1, 3].map(at => Math.round(boxes[at].width)),
      gaps: boxes.slice(1, 3).map((box, at) => Math.round(box.left - boxes[at].right)), centred: boxes.every(box => Math.abs(box.top + box.height / 2 - (top.top + top.height / 2)) < 1),
      last: more === bar.lastElementChild.querySelectorAll('button, a')[bar.lastElementChild.querySelectorAll('button, a').length - 1],
      presses: [0, 1, 3].map(at => { const area = getComputedStyle(bar.querySelector(selectors[at]), '::after'); return `${area.width} ${area.height}`; }) };
  }, SELECTORS);
  await page.waitForFunction(() => document.querySelector('[data-testid="one"] [data-viewer-navbar]').getBoundingClientRect().height === 48);
  // The logo first on the row's 8px, the toggle right after it and the name, 8px apart; the ⋯ the row's last control.
  // The name is text, no control: its line's height, centred on the row with the controls either side of it. Each
  // button takes 44px square to press.
  assert.deepEqual(await row(), { left: 8, heights: [36, 36, 20, 36], widths: [36, 36, 36], gaps: [8, 8], centred: true, last: true,
    presses: ['44px 44px', '44px 44px', '44px 44px'] }, 'the row, regular');
  // What each primitive draws at, read off the page: [height, font size / line height].
  const drawn = selector => page.locator(selector).first().evaluate(element => {
    const style = getComputedStyle(element);
    // Its laid-out height (an opening menu's zoom does not count).
    return [element.offsetHeight, `${style.fontSize}/${style.lineHeight}`];
  });
  assert.deepEqual(await drawn('[data-testid="one"] [aria-label="Interaction tools"] button'), [36, '15px/20px'], 'a strip tile');
  await pane.locator('[data-viewer-navbar] [data-testid="file-actions"]').tap();
  assert.deepEqual(await drawn('[role=menu] [role=menuitem]'), [36, '14px/20px'], 'a menu item');
  await page.keyboard.press('Escape');
  await page.locator('[role=menu]').waitFor({ state: 'detached' });
  await pane.locator('[data-navbar-panel="left"]').tap();
  await page.locator('[data-panel-sheet] [role=tab]').first().waitFor();
  assert.deepEqual(await drawn('[data-panel-sheet] [role=tab]'), [36, '14px/20px'], 'a panel tab');
  await pane.locator('[data-navbar-panel="left"]').tap();
  await page.locator('[data-panel-sheet]').waitFor({ state: 'detached' });
  const marks = selector => pane.locator(`[data-viewer-navbar] ${selector}`).evaluate(element => {
    const style = getComputedStyle(element);
    return { fill: style.backgroundColor, ring: element.matches(':focus-visible') };
  });
  for (const selector of ['[data-navbar-logo]', '[data-testid="file-actions"]']) {
    await pane.locator(`[data-viewer-navbar] ${selector}`).tap();
    // The ⋯ opens its menu, which a tap elsewhere shuts; the logo, Home, opens none.
    if (selector !== '[data-navbar-logo]') {
      await page.waitForFunction(selector => document.querySelector(`[data-testid="one"] [data-viewer-navbar] ${selector}`).getAttribute('data-state') === 'open', selector);
      await page.touchscreen.tap(200, 500);
      await page.waitForFunction(selector => document.querySelector(`[data-testid="one"] [data-viewer-navbar] ${selector}`).getAttribute('data-state') === 'closed', selector);
    }
    // Its colour transition (`transition-colors`) run out: what is left is what stays.
    await page.waitForFunction(selector => document.querySelector(`[data-testid="one"] [data-viewer-navbar] ${selector}`).getAnimations()
      .every(animation => animation.playState === 'finished'), selector);
    assert.deepEqual(await marks(selector), { fill: 'rgba(0, 0, 0, 0)', ring: false }, `${selector}: no fill or ring after a tap`);
  }
});

// THE two scales (`docs/design-system.md`, "Two scales"; `lib/scale.js`): on a phone and on a desktop, every interactive control
// on every surface a person reaches (the view and its display column, the column's Style menu, the panel's tabs, Preview's
// Settings, Quick Edit, an open menu) is one of its scale's sizes, and every text one of its scale's text sizes: nothing sized outside the
// tokens. A walk of the page, in phone emulation and at a desktop's width.
const SCALE_CONTROLS = 'button, [role=tab], [role=menuitem], [role=menuitemradio], [role=menuitemcheckbox], input, textarea, [role=switch], [role=slider], [role=checkbox], [data-tree-row], [contenteditable]';
for (const phone of [true, false]) {
  test(`${phone ? 'a phone' : 'a desktop'}: every control and every text on the walk is its scale's`, async (t) => {
    const { PHONE_SCALE, DESKTOP_SCALE } = await import('../../../../dist/lib/scale.js');
    const scale = phone ? PHONE_SCALE : DESKTOP_SCALE;
    const origin = await serve(t);
    const context = await browser.newContext(phone ? { viewport: { width: 390, height: 760 }, hasTouch: true } : { viewport: { width: 1280, height: 800 } });
    t.after(() => context.close());
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    await page.addInitScript(() => { window.Worker = undefined; window.__cadPromptDestination = 'clipboard'; });
    await page.goto(`${origin}/?file=panel.harness&home=1`);
    const [width, height] = phone ? [390, 760] : [1280, 800];
    await page.addStyleTag({ content: `#root > div { width: ${width}px !important; height: ${height}px !important; }` });
    const pane = page.getByTestId('one');
    await pane.locator('[data-viewer-navbar] [data-testid="file-actions"]').waitFor();
    const press = locator => phone ? locator.tap() : locator.click();
    const found = { heights: new Map(), texts: new Map() };
    const walk = async where => {
      // Sizes read at rest: a control's own transition (a button's `transition-all`) may still be easing into the scale.
      await page.evaluate(() => Promise.all(document.getAnimations().filter(animation => animation instanceof CSSTransition).map(animation => animation.finished.catch(() => {}))));
      const read = await page.evaluate(selector => [...document.querySelectorAll(selector)].filter(element => {
        const box = element.getBoundingClientRect(), style = getComputedStyle(element);
        return box.width > 1 && box.height > 1 && style.visibility !== 'hidden' && !element.closest('[hidden], [inert], [aria-hidden=true]');
      }).map(element => ({ name: (element.getAttribute('aria-label') || element.textContent || element.tagName).trim().slice(0, 24), height: element.offsetHeight || Math.round(element.getBoundingClientRect().height),
        text: parseFloat(getComputedStyle(element).fontSize), shown: Boolean((element.textContent || '').trim()) })), SCALE_CONTROLS);
      for (const { name, height, text, shown } of read) {
        if (!found.heights.has(height)) found.heights.set(height, `${where}: ${name}`);
        if (shown && !found.texts.has(text)) found.texts.set(text, `${where}: ${name}`);
      }
    };
    await walk('the view');
    await press(pane.locator('[data-view-column] [data-view-column-item="display"]'));
    await page.locator('[data-view-column-menu]').waitFor();
    await walk('the Style menu');
    await page.keyboard.press('Escape');
    await page.locator('[data-view-column-menu]').waitFor({ state: 'detached' });
    if (phone) { await press(pane.locator('[data-navbar-panel="left"]')); await page.locator('[data-panel-sheet]').waitFor(); }
    for (const tab of await page.locator(phone ? '[data-panel-sheet] [role=tab]' : '[data-testid="one"] aside[data-flat-panel] [role=tab]').all()) {
      await press(tab);
      await walk(`the panel's ${(await tab.textContent()).trim()}`);
    }
    if (phone) { await press(pane.locator('[data-navbar-panel="left"]')); await page.locator('[data-panel-sheet]').waitFor({ state: 'detached' }); }
    await press(pane.locator('[data-viewer-navbar] [data-testid="file-actions"]'));
    await page.locator('[role=menu]').waitFor();
    await walk('a menu');
    await page.keyboard.press('Escape');
    await page.locator('[role=menu]').waitFor({ state: 'detached' });
    // Quick Edit's bar, at rest (its one row) and with an attachment.
    await pane.locator('[data-quick-edit-box]').waitFor();
    await walk('Quick Edit at rest');
    await pane.locator('[data-cad-canvas]').first().click({ button: 'right', position: { x: phone ? 120 : 600, y: 200 } });
    await page.getByRole('menuitem', { name: 'Note the press', exact: true }).click();
    await pane.locator('[data-quick-edit-box] [data-quick-edit-context]').waitFor();
    await walk('Quick Edit with an attachment');
    // Preview: a desktop's navbar button, a phone's ⋯ row.
    if (phone) {
      await press(pane.locator('[data-viewer-navbar] [data-testid="file-actions"]'));
      await press(page.locator('[role=menu] [data-more-row="preview"]'));
    } else await press(pane.locator('[data-view-preview]'));
    await pane.locator('[data-preview-bar]').waitFor();
    // Preview's cover holds over its bar until its first frame is drawn (slow on a software GPU): a press waits for it.
    // The cover lifted and faded out (it fades over the bar as it goes).
  await pane.locator('[data-preview-cover]').waitFor({ state: 'detached' });
  await page.waitForFunction(() => [...document.querySelectorAll('[data-testid="one"] [data-scheme][aria-hidden="true"].z-40')]
    .every(cover => getComputedStyle(cover).opacity === '0'));
    const view = await pane.locator('[data-cad-canvas] canvas').first().boundingBox();
    if (phone) await page.touchscreen.tap(view.x + view.width / 2, view.y + view.height / 2); else await page.mouse.move(view.x + view.width / 2, view.y + view.height / 2);
    await pane.locator('[data-preview-bar][data-state="visible"]').waitFor();
    const settings = await pane.locator('[data-preview-settings]').boundingBox();
    if (phone) await page.touchscreen.tap(settings.x + settings.width / 2, settings.y + settings.height / 2); else await page.mouse.click(settings.x + settings.width / 2, settings.y + settings.height / 2);
    await page.locator('[data-settings-card-slide="in"] [data-preview-settings-panel]').waitFor();
    await walk('Preview\'s Settings');
    // The scale's sizes: its tokens, a chip's 20px tile, and a note's field (2rem at least: the control on a phone).
    const heights = new Set([scale.control, scale.iconButton, scale.row, scale.rowSm, scale.glyph, scale.glyphSm, scale.switchH, scale.thumb, scale.check, scale.chip, Math.max(32, scale.control)]);
    const off = [...found.heights].filter(([value]) => !heights.has(value));
    assert.deepEqual(off, [], `controls off the ${phone ? 'phone' : 'desktop'} scale (height, first seen): ${JSON.stringify(off)}`);
    const texts = [...found.texts].filter(([value]) => !scale.text.includes(value));
    assert.deepEqual(texts, [], `text off the ${phone ? 'phone' : 'desktop'} scale (size, first seen): ${JSON.stringify(texts)}`);
    if (phone) assert.deepEqual([...found.heights.keys()].filter(value => value > 20 && value !== scale.chip).sort(), [scale.control], 'every control on a phone the one control height');
  });
}

// The logo is the way home, so it stands in one place on every page (`docs/viewer-ux.md`, "The navbar"): first in the
// row, its drawn mark on the page's 16px line, over the home (its sidebar's toggle after it), over a document with a
// panel (the panel's toggle after it) and over a page with no toggle (a file no renderer opens) alike.
test('the logo stands in one place on every page: over the home, over a document with a panel, and over a page with no toggle', async (t) => {
  const origin = await serve(t);
  const { page } = await newPage(t);
  const pane = page.getByTestId('one');
  const lead = () => pane.locator('[data-viewer-navbar] nav').evaluate(nav => {
    const mark = nav.querySelector('[data-navbar-logo] img').getBoundingClientRect(), bar = nav.closest('[data-viewer-navbar]').getBoundingClientRect();
    const toggle = nav.querySelector('[data-navbar-panel="left"]');
    return { mark: mark.left + 2 - bar.left, first: nav.firstElementChild.hasAttribute('data-navbar-logo'),
      toggle: toggle ? toggle.getBoundingClientRect().left - bar.left : null };
  });
  const seen = {};
  const pages = [['home', 'home', () => pane.locator('[data-viewer-navbar] [data-navbar-home] input')], ['panel', 'panel.harness', () => pane.locator('[data-viewer-navbar] [data-navbar-panel="left"]')],
    ['none', 'nothing.unopenable', () => pane.getByText('Could not open that file')]];
  for (const [name, address, ready] of pages) {
    await page.goto(`${origin}/?file=${address}&home=1`);
    await ready().first().waitFor();
    await settle(page);
    seen[name] = await lead();
    // The keyboard goes as the eye does: from the logo to the toggle.
    if (name === 'panel') {
      await pane.locator('[data-viewer-navbar] [data-navbar-logo]').focus();
      await page.keyboard.press('Tab');
      assert.equal(await page.evaluate(() => document.activeElement?.getAttribute('data-navbar-panel')), 'left', 'Tab from the logo is the toggle');
    }
  }
  assert.deepEqual(seen, { home: { mark: 16, first: true, toggle: 40 }, panel: { mark: 16, first: true, toggle: 40 }, none: { mark: 16, first: true, toggle: null } });
});

// Every popup trigger a finger reaches on a phone (`docs/design-system.md`, "Dropdowns": ONE touch rule, the trigger's): on the
// view (the navbar, the strip, the display column), in the sidebar sheet and in Preview's Settings, a tap opens its
// popup and a second tap on the same trigger shuts it.
test('a phone: every popup trigger opens on one tap and shuts on a second tap on it', async (t) => {
  const origin = await serve(t);
  const context = await browser.newContext({ viewport: { width: 390, height: 760 }, hasTouch: true });
  t.after(() => context.close());
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  await page.addInitScript(() => { window.Worker = undefined; });
  await page.goto(`${origin}/?file=panel.harness&home=1`);
  await page.addStyleTag({ content: '#root > div { width: 390px !important; height: 760px !important; }' });
  const pane = page.getByTestId('one');
  await pane.locator('[data-viewer-navbar] [data-testid="file-actions"]').waitFor();
  const tried = [];
  // Each visible popup trigger inside `scope`, tapped where it stands: open, then shut by a second tap on it.
  const sweep = async (where, scope, { some = true } = {}) => {
    // Where the card or the sheet has come to rest: its slide done.
    await page.waitForFunction(scope => [...document.querySelectorAll(scope)].every(element => element.getAnimations({ subtree: true }).every(animation => animation.playState !== 'running')), scope);
    const triggers = await page.locator(`${scope} [aria-haspopup=menu]:visible`).all();
    if (some) assert.ok(triggers.length > 0, `${where}: a trigger to try`);
    for (const trigger of triggers) {
      const name = `${where}: ${await trigger.getAttribute('aria-label') ?? (await trigger.textContent()).trim()}`;
      if (await trigger.isDisabled()) continue;
      await trigger.scrollIntoViewIfNeeded();
      const box = await trigger.boundingBox();
      const tap = () => page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2);
      await tap();
      await page.waitForFunction(element => element.getAttribute('aria-expanded') === 'true' && document.querySelector('[role=menu]'), await trigger.elementHandle()).catch(() => {});
      assert.equal(await trigger.getAttribute('aria-expanded'), 'true', `${name}: open after one tap`);
      await tap();
      await page.waitForFunction(element => element.getAttribute('aria-expanded') === 'false' && !document.querySelector('[role=menu]'), await trigger.elementHandle()).catch(() => {});
      assert.equal(await trigger.getAttribute('aria-expanded'), 'false', `${name}: shut by a second tap on it`);
      tried.push(name);
    }
  };
  await sweep('the view', '[data-testid="one"] :is([data-viewer-navbar], [data-cad-tool-groups], [data-view-column])');
  await pane.locator('[data-navbar-panel="left"]').tap();
  await page.locator('[data-panel-sheet]').waitFor();
  // Each of the sheet's tabs, and what each holds.
  for (const tab of await page.locator('[data-panel-sheet] [role=tab]').all()) {
    await tab.tap();
    await sweep(`the sheet's ${(await tab.textContent()).trim()}`, '[data-panel-sheet]', { some: false });
  }
  await pane.locator('[data-navbar-panel="left"]').tap();
  await page.locator('[data-panel-sheet]').waitFor({ state: 'detached' });
  // Preview, a phone's ⋯'s first row.
  await pane.locator('[data-viewer-navbar] [data-testid="file-actions"]').tap();
  await page.locator('[role=menu] [data-more-row="preview"]').tap();
  // Preview's cover holds over its bar until its first frame is drawn (slow on a software GPU): a tap waits for it.
  // The cover lifted and faded out (it fades over the bar as it goes).
  await pane.locator('[data-preview-cover]').waitFor({ state: 'detached' });
  await page.waitForFunction(() => [...document.querySelectorAll('[data-testid="one"] [data-scheme][aria-hidden="true"].z-40')]
    .every(cover => getComputedStyle(cover).opacity === '0'));
  // Its bar, brought up by a tap on the picture if it has gone, then its Settings.
  const view = await pane.locator('[data-cad-canvas] canvas').first().boundingBox();
  await page.touchscreen.tap(view.x + view.width / 2, view.y + view.height / 2);
  await pane.locator('[data-preview-bar][data-state="visible"]').waitFor();
  const settings = await pane.locator('[data-preview-settings]').boundingBox();
  await page.touchscreen.tap(settings.x + settings.width / 2, settings.y + settings.height / 2);
  await page.locator('[data-settings-card-slide="in"] [data-preview-settings-panel]').waitFor();
  await sweep('Preview\'s Settings', '[data-settings-card-slide="in"]');
  const expected = ['the view: More', 'the view: Style: Solid',
    ...['Colour source', 'Quality', 'Placement', 'Finish'].map(label => `Preview's Settings: ${label}`)];
  for (const name of expected) assert.ok(tried.includes(name), `missing ${name} among the triggers tried: ${JSON.stringify(tried)}`);
});

// A finger on a phone (`viewport/touchGestures.js`, the navbar's menus, Preview's idle chrome): each navbar menu a tap
// opens stays open as the tapped button takes focus (iOS gives it focus at the tap's click, after the menu opened on
// its pointerdown); a held press on the picture opens the viewport's menu at the finger, and a drag opens none; a
// double tap is a double-click (empty space: Zoom to fit), and the pinch before it is none; in Preview a tap brings the hidden bar back, and the
// finger's lift does not take it away.
test('a finger on a phone: the navbar\'s menus stay open, a held press opens the view\'s menu, a double tap fits, a tap shows Preview\'s bar', async (t) => {
  const origin = await serve(t);
  const context = await browser.newContext({ viewport: { width: 390, height: 700 }, hasTouch: true });
  t.after(() => context.close());
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.addInitScript(() => { window.Worker = undefined; });
  await page.goto(`${origin}/?file=panel.harness&home=1`);
  await page.addStyleTag({ content: '#root > div { width: 390px !important; height: 700px !important; }' });
  const pane = page.getByTestId('one');
  await pane.locator('[data-viewer-navbar] [data-testid="file-actions"]').waitFor();
  for (const [selector, name] of [['[data-testid="file-actions"]', '⋯']]) {
    const trigger = pane.locator(`[data-viewer-navbar] ${selector}`);
    await trigger.tap();
    await page.locator('[role=menu]').first().waitFor();
    // What iOS does next: the tapped button takes focus, at the tap's click.
    await trigger.evaluate(element => element.focus());
    await settle(page);
    assert.equal(await trigger.getAttribute('data-state'), 'open', `${name}: still open once its button has focus`);
    await page.keyboard.press('Escape');
    await page.locator('[role=menu]').waitFor({ state: 'detached' });
  }
  const canvas = pane.locator('[data-cad-canvas] canvas').first();
  await canvas.waitFor();
  const box = await canvas.boundingBox();
  const cdp = await context.newCDPSession(page);
  const touch = (type, points) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: points.map(([x, y]) => ({ x, y })) });
  const menu = page.getByRole('menuitem', { name: 'Note the press', exact: true });
  // A drag: moved past the slop before the long press's time, it is the camera's and opens nothing, however long held.
  const [x0, y0] = [box.x + 60, box.y + 120];
  await touch('touchStart', [[x0, y0]]);
  await touch('touchMove', [[x0 + 40, y0 + 10]]);
  const moved = await page.evaluate(() => performance.now());
  // Past the long press's time (500ms) and more, measured on the page's own clock.
  await page.waitForFunction(at => performance.now() - at > 800, moved);
  assert.equal(await menu.count(), 0, 'a drag opens no menu');
  await touch('touchEnd', []);
  // A held press: the menu at the finger, open while the finger is still down.
  await touch('touchStart', [[x0, y0]]);
  await menu.waitFor();
  const anchor = await page.locator('[role=menu]').boundingBox();
  assert.ok(Math.abs(anchor.x - x0) <= 12 && anchor.y >= y0 - 1, `the menu at the finger: ${JSON.stringify({ anchor, x0, y0 })}`);
  await touch('touchEnd', []);
  await settle(page);
  assert.equal(await menu.count(), 1, 'still open as the finger lifts');
  await page.keyboard.press('Escape');
  await page.locator('[role=menu]').waitFor({ state: 'detached' });
  // A double tap on empty space fits, as a double-click does: a camera moved away comes back to where it opened.
  const atRest = () => page.waitForFunction(() => new Promise(resolve => {
    let still = 0, last = null;
    const step = () => { const c = window.__cadCamera(); const now = JSON.stringify([c.position, c.target, c.zoom]); still = now === last ? still + 1 : 0; last = now; if (still >= 5) resolve(true); else requestAnimationFrame(step); };
    requestAnimationFrame(step);
  }));
  await atRest();
  const pose = () => page.evaluate(() => { const c = window.__cadCamera(); return [...c.position, ...c.target, c.zoom]; });
  const opened = await pose();
  await page.evaluate(() => window.__cadDoubleClicks = 0);
  await canvas.evaluate(element => element.addEventListener('dblclick', () => { window.__cadDoubleClicks += 1; }));
  // Moved away: a two-finger pinch out, zooming in.
  const [mx, my] = [box.x + box.width / 2, box.y + box.height / 2];
  await touch('touchStart', [[mx - 20, my], [mx + 20, my]]);
  for (const step of [20, 40, 60, 80]) await touch('touchMove', [[mx - 20 - step, my], [mx + 20 + step, my]]);
  await touch('touchEnd', []);
  await atRest();
  const turned = await pose();
  assert.ok(turned.some((value, index) => Math.abs(value - opened[index]) > 1e-3), 'the view moved');
  // Empty space under the strip: the picture's bottom is Quick Edit's bar on a phone.
  const [cx, cy] = [box.x + 20, box.y + 140];
  await page.touchscreen.tap(cx, cy);
  await page.touchscreen.tap(cx, cy);
  await page.waitForFunction(() => window.__cadDoubleClicks >= 1);
  await atRest();
  assert.equal(await page.evaluate(() => window.__cadDoubleClicks), 1, 'one double-click');
  const fitted = await pose();
  // Fitted again: the zoom the view opened at (from the direction it is looked at now, as Zoom to fit does).
  assert.ok(Math.abs(turned[6] - opened[6]) > 1e-3 && Math.abs(fitted[6] - opened[6]) < 1e-3, `the double tap fitted the view again: ${JSON.stringify({ opened, turned, fitted })}`);
  // Preview: its bar goes when idle; a tap brings it back, and the lift of that finger leaves it up.
  // Preview, a phone's ⋯'s first row.
  await pane.locator('[data-viewer-navbar] [data-testid="file-actions"]').tap();
  await page.locator('[role=menu] [data-more-row="preview"]').tap();
  const bar = pane.locator('[data-preview-bar]');
  await bar.waitFor();
  await page.waitForFunction(() => document.querySelector('[data-testid="one"] [data-preview-bar]')?.getAttribute('data-state') === 'hidden');
  const view = await pane.locator('[data-cad-canvas] canvas').first().boundingBox();
  await page.touchscreen.tap(view.x + view.width / 2, view.y + view.height / 2);
  await page.waitForFunction(() => document.querySelector('[data-testid="one"] [data-preview-bar]').getAttribute('data-state') === 'visible');
  await settle(page);
  await settle(page);
  assert.equal(await bar.getAttribute('data-state'), 'visible', 'up after the finger lifts');
  await page.waitForFunction(() => document.querySelector('[data-testid="one"] [data-preview-bar]').getAttribute('data-state') === 'hidden');
  assert.deepEqual(errors, []);
});

test('the display column stays at mid-right through phone resizes and Draw, and both phone dragger styles stay hidden', async (t) => {
  const origin = await serve(t);
  const { page, errors } = await newPage(t);
  await page.goto(`${origin}/?file=panel.harness`);
  const pane = page.getByTestId('one');
  const column = pane.locator('[data-view-column]');
  await column.waitFor();
  for (const navigation of ['axes', 'cube']) {
    await page.evaluate(value => window.__cadNavigation(value), navigation);
    for (const [width, height] of [[599, 500], [375, 667], [320, 568], [320, 220]]) {
      await page.locator('#root > div').evaluate((element, [w, h]) => {
        element.style.setProperty('width', `${w}px`, 'important');
        element.style.setProperty('height', `${h}px`, 'important');
      }, [width, height]);
      await pane.locator('[data-cad-tool-groups][data-mobile]').waitFor();
      for (const draw of [false, true]) {
        await pane.locator('[data-slot="cad-file-view"]').focus();
        await page.keyboard.press(draw ? 'p' : 'Escape');
        await pane.locator('[data-annotation-controls]').waitFor({ state: draw ? 'visible' : 'hidden' });
        await settle(page);
        assert.equal(await pane.locator('[data-nav-gizmo], [data-view-cube]').count(), 0);
        const bounds = await column.boundingBox();
        const stage = await pane.locator('[data-cad-canvas]').boundingBox();
        assert.equal(stage.x + stage.width - bounds.x - bounds.width, 8);
        assert.ok(Math.abs(bounds.y + bounds.height / 2 - stage.y - stage.height / 2) <= 0.5);
        if (width === 320 && height === 568 && draw) {
          const palette = pane.locator('[data-annotation-controls]');
          await palette.evaluate(element => { element.scrollLeft = element.scrollWidth; });
          const clear = palette.getByRole('button', { name: 'Clear annotations' });
          assert.ok(await clear.evaluate(button => {
            const box = button.getBoundingClientRect();
            const visible = button.closest('[data-annotation-controls]').getBoundingClientRect();
            return box.left >= visible.left && box.right <= visible.right;
          }), 'Clear can be reached after scrolling');
          await palette.getByRole('button', { name: 'Stroke width' }).click();
          await page.getByRole('menu', { name: 'Stroke width' }).waitFor();
          await page.keyboard.press('Escape');
        }
        if (height === 220 && draw) {
          const order = await pane.evaluate(element => {
            const tools = element.querySelector('[data-annotation-controls]');
            const column = element.querySelector('[data-view-column]');
            for (const button of column.querySelectorAll('button')) {
              const box = button.getBoundingClientRect();
              for (let x = box.left + 2; x < box.right; x += 3) {
                for (let y = box.top + 2; y < box.bottom; y += 3) {
                  const stack = document.elementsFromPoint(x, y);
                  if (stack.some(node => button.contains(node)) && stack.some(node => tools.contains(node))) {
                    return tools.contains(stack[0]);
                  }
                }
              }
            }
            return false;
          });
          assert.ok(order, 'Draw stays above the column where their controls overlap');
        }
      }
    }
  }
  assert.deepEqual(errors, []);
});

// ONE FRAME (`kit/shell/ViewFrame.jsx`), over a 3D view (the harness) and a flat one (a drawing with
// layers): the strip stands on the centre of the WHOLE view however the left panel is opened and shut; the panel stands
// over the picture, which keeps the whole view, open or shut; and on a phone the strip is centred with no panel.
const LAYERED = JSON.parse(await readFile(new URL('../../dxf/__fixtures__/layered.drawing.json', import.meta.url), 'utf8'));
const layered = documentRoutes([{ path: '/models/layered.dxf', id: 'layered.dxf', version: () => 'v1', bytes: () => Buffer.from(fixtureDxf(LAYERED)) }]);
const drawingRoute = (url, root, response, request) => {
  return layered.answer(request, response, url);
};
// A 3D view's display column is its Style and Projection; a flat view, with no setting of its own (its Background the
// viewer's Settings'), has none.
for (const [what, file, route, groups] of [['a 3D view', 'panel.harness', undefined, ['display', 'projection']],
  ['a flat view', 'layered.dxf', drawingRoute, []]]) {
  test(`${what}: the strip stays at the view's centre as the panel opens and shuts, the picture keeps the whole view under the panel, and a phone's panel is a sheet, its display column the desktop's where it has one`, async (t) => {
    const origin = await serve(t, route);
    const { page, errors } = await newPage(t);
    await page.addInitScript(() => { window.Worker = undefined; });
    await page.goto(`${origin}/?file=${file}`);
    const pane = page.getByTestId('one');
    const strip = pane.getByRole('group', { name: 'Interaction tools' });
    await strip.waitFor();
    // The strip's centre against the view's, the canvas's box against the stage's, the panel's width.
    const measure = () => page.evaluate(() => {
      const pane = document.querySelector('[data-testid="one"]');
      const box = element => element?.getBoundingClientRect() ?? null;
      const view = box(pane.querySelector('[data-slot="cad-file-view"]')), stage = box(pane.querySelector('[data-cad-canvas]'));
      const tools = box(pane.querySelector('[aria-label="Interaction tools"]'));
      const canvas = [...pane.querySelectorAll('[data-cad-canvas] canvas')].map(box).sort((a, b) => b.width * b.height - a.width * a.height)[0];
      const panel = pane.querySelector('aside[data-flat-panel]');
      // The open panel covers the stage's left edge: the view's area clear of it.
      const over = [...pane.querySelectorAll('aside[data-flat-panel]')].filter(aside => !aside.hidden && getComputedStyle(aside).position === 'absolute').map(box);
      const left = Math.max(stage.left, ...over.filter(aside => aside.left <= stage.left + 1).map(aside => aside.right));
      const right = Math.min(stage.right, ...over.filter(aside => aside.right >= stage.right - 1).map(aside => aside.left));
      return { view: view.left + view.width / 2, area: (left + right) / 2, strip: tools.left + tools.width / 2, stage: stage.left + stage.width / 2, stageWidth: stage.width,
        canvas: canvas.left + canvas.width / 2, canvasWidth: canvas.width, panel: panel && !panel.hidden ? box(panel).width : 0,
        over: Boolean(panel && !panel.hidden && getComputedStyle(panel).position === 'absolute') };
    });
    // At 960px the left panel starts open (640px of the view clear beside its 240px), over the picture; shut from the
    // navbar's toggle, and opened again from it.
    await page.waitForFunction(() => !document.querySelector('[data-testid="one"] aside[data-flat-panel]')?.hidden);
    await settle(page);
    const open = await measure();
    // Every tab's name whole, Search beside the tabs, none over another or past the panel, at the panel's narrowest
    // (Home on its grip): that is what the head needs.
    const head = () => page.evaluate(() => {
      const aside = document.querySelector('[data-testid="one"] aside[data-flat-panel]');
      const row = aside.querySelector('[data-flat-panel-head]');
      const shown = [...row.children].filter(child => !child.hidden).map(child => child.getBoundingClientRect());
      return { width: aside.getBoundingClientRect().width,
        whole: [...row.querySelectorAll('[role=tab], [data-flat-panel-tab-name]')].every(element => element.scrollWidth <= element.clientWidth + 0.5),
        apart: shown.every((box, at) => at === 0 || shown[at - 1].right <= box.left + 0.5),
        inside: shown.at(-1).right <= aside.getBoundingClientRect().right - 8 + 0.5 };
    });
    await pane.getByRole('separator', { name: 'Resize panel', exact: true }).focus();
    await page.keyboard.press('Home');
    await settle(page);
    const narrowest = await head();
    assert.deepEqual([narrowest.whole, narrowest.apart, narrowest.inside], [true, true, true], `at its narrowest, the head's row whole: ${JSON.stringify(narrowest)}`);
    await pane.getByRole('button', { name: 'Hide panel', exact: true }).click();
    await settle(page);
    const shut = await measure();
    assert.equal(await pane.locator('[data-flat-panel-pill]').count(), 0, 'a collapsed panel leaves nothing over the model');
    await pane.getByRole('button', { name: 'Show panel', exact: true }).click();
    await page.waitForFunction(() => !document.querySelector('[data-testid="one"] aside[data-flat-panel]').hidden);
    await settle(page);
    const reopened = await measure();
    for (const [state, at] of [['open', open], ['shut', shut], ['opened again', reopened]]) {
      assert.ok(Math.abs(at.strip - at.view) <= 1, `${state}, the strip is at the view's centre: ${at.strip} of ${at.view}`);
      assert.ok(Math.abs(at.canvas - at.view) <= 1 && Math.abs(at.stage - at.view) <= 1, `${state}, the picture and the stage are the whole view, centred on it: ${JSON.stringify(at)}`);
    }
    assert.ok(open.over && reopened.over && shut.panel === 0, 'the panel stands over the picture');
    assert.ok(Math.abs(reopened.stageWidth - shut.stageWidth) <= 1 && Math.abs(reopened.canvasWidth - shut.canvasWidth) <= 1, 'the panel takes nothing from the picture');
    // A phone: navigation at the right and the strip centred in the view.
    await page.locator('#root > div').evaluate(element => element.style.setProperty('width', '390px', 'important'));
    await page.waitForFunction(() => document.querySelector('[data-testid="one"] [data-cad-tool-groups]')?.hasAttribute('data-mobile'));
    await settle(page);
    const phone = await measure();
    assert.ok(Math.abs(phone.strip - phone.view) <= 1, `on a phone the strip is at the view's centre: ${phone.strip} of ${phone.view}`);
    assert.equal(await pane.locator('[data-flat-panel]').count(), 0, 'the phone uses a sheet');
    if (groups.length) assert.equal(await pane.locator('[data-nav-gizmo], [data-view-cube]').count(), 0);
    else await pane.locator('[data-zoom-pill]').waitFor();
    // Its panel is a sheet from the left under the navbar, over the model with no scrim and no slide, opened by the
    // navbar's toggle; a tap outside shuts it, at once, and focus goes back to the toggle.
    await pane.locator('[data-navbar-panel="left"]').click();
    const sheet = page.locator('[data-panel-sheet]');
    await sheet.waitFor();
    // It slides in (the peek's slide, `PANEL_SHEET_LEFT_CLASS`): read where it rests once its slide has played.
    const slide = await page.evaluate(() => getComputedStyle(document.querySelector('[data-panel-sheet]')).animationDuration);
    await page.evaluate(() => Promise.all(document.querySelector('[data-panel-sheet]').getAnimations().map(animation => animation.finished.catch(() => {}))));
    const placed = await page.evaluate(() => {
      const box = document.querySelector('[data-panel-sheet]').getBoundingClientRect();
      const overlay = document.querySelector('[data-slot="sheet-overlay"]');
      const style = getComputedStyle(document.querySelector('[data-panel-sheet]'));
      return { left: Math.round(box.left), top: Math.round(box.top), navbar: Math.round(document.querySelector('[data-testid="one"] [data-viewer-navbar]').getBoundingClientRect().bottom),
        scrim: overlay ? getComputedStyle(overlay).backgroundColor : null, focused: document.activeElement?.closest('[data-panel-sheet]') !== null };
    });
    assert.deepEqual({ ...placed, slide }, { left: 0, top: placed.navbar, navbar: placed.navbar, scrim: 'rgba(0, 0, 0, 0)', focused: true, slide: '0.1s' },
      `slid in to the left edge in 100ms, its top the navbar's bottom, nothing dimmed, focus in it: ${JSON.stringify(placed)}`);
    assert.equal(await sheet.locator('[data-flat-panel]').getAttribute('data-flat-panel'), 'page');
    await page.mouse.click(380, 300);
    await sheet.waitFor({ state: 'detached' });
    assert.equal(await page.evaluate(() => document.activeElement?.getAttribute('data-navbar-panel')), 'left', 'focus back on the toggle');
    // The navbar's toggle, in sight above it, shuts it too.
    await pane.locator('[data-navbar-panel="left"]').click();
    await sheet.waitFor();
    await pane.locator('[data-navbar-panel="left"]').click();
    await sheet.waitFor({ state: 'detached' });
    // The display column: the desktop's groups (no bottom sheet), and none where the view has none.
    assert.deepEqual(await pane.locator('[data-view-column] [data-view-column-item]').evaluateAll(nodes => nodes.map(node => node.getAttribute('data-view-column-item'))), groups);
    assert.equal(await pane.locator('[data-display-settings], [data-display-settings-card]').count(), 0, 'no Display button or card');
    if (groups.length) {
      // Style's menu, the desktop's dropdown: no bottom sheet.
      await pane.locator('[data-view-column-item="display"]').click();
      await page.locator('[data-view-column-menu]').waitFor();
      assert.equal(await page.locator('[data-slot=drawer-content]').count(), 0, 'no bottom sheet');
      await page.keyboard.press('Escape');
      await page.locator('[data-view-column-menu]').waitFor({ state: 'detached' });
    }
    assert.deepEqual(errors, []);
  });
}

// THE type scale (`docs/design-system.md`, "The type scale"), as a page computes it: a panel row and a menu item at
// 12/16, a tooltip at 11/16, the navbar at 13/20. And the strip's proportions: a 40px bar of 28px tiles 5px in, its
// corners 10px, theirs 4px; the panel's head a 32px row of the same tiles, its rule on the strip's bottom line; the
// panels' toggles the navbar's 28px tiles.
test('the type scale and the strip\'s proportions, as drawn: the panel, a menu, a tooltip and the navbar; the strip, the panel\'s head and the navbar\'s toggles', async (t) => {
  const origin = await serve(t);
  const { page, errors } = await newPage(t);
  await page.setViewportSize({ width: 1100, height: 600 });
  await page.addInitScript(() => { window.Worker = undefined; });
  await page.goto(`${origin}/?file=panel.harness`);
  await page.addStyleTag({ content: '#root > div { width: 1100px !important; height: 600px !important; }' });
  const pane = page.getByTestId('one');
  const strip = pane.getByRole('group', { name: 'Interaction tools' });
  await strip.waitFor();
  const type = locator => locator.evaluate(element => { const style = getComputedStyle(element); return [style.fontSize, style.lineHeight]; });
  const box = locator => locator.evaluate(element => { const { top, bottom, height, width } = element.getBoundingClientRect(); const style = getComputedStyle(element);
    return { top: Math.round(top), bottom: Math.round(bottom), height: Math.round(height), width: Math.round(width), radius: style.borderTopLeftRadius, padding: style.paddingTop }; });
  const bar = await box(strip), tile = await box(strip.getByRole('button', { name: 'Keep', exact: true }));
  assert.deepEqual([bar.height, bar.radius, bar.padding, tile.height, tile.width, tile.radius], [40, '10px', '5px', 28, 28, '4px'], `the strip: ${JSON.stringify([bar, tile])}`);
  // The panels' toggles are the navbar's: 28px tiles on its 40px row, nothing of a collapsed panel over the model.
  const navbar = await box(pane.locator('[data-viewer-navbar]')), toggle = await box(pane.locator('[data-navbar-panel="left"]'));
  assert.deepEqual([navbar.height, toggle.height, toggle.width], [40, 28, 28], `the navbar's toggle: ${JSON.stringify([navbar, toggle])}`);
  if (await pane.locator('[data-navbar-panel="left"][aria-expanded="false"]').count()) await pane.locator('[data-navbar-panel="left"]').click();
  const head = pane.locator('[data-flat-panel-head]');
  await head.waitFor();
  const row = await head.evaluate(element => { const style = getComputedStyle(element); return Math.round(element.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom)); });
  const pill = await box(head.getByRole('tab').first());
  assert.deepEqual([row, pill.height, (await box(head)).bottom], [32, 28, bar.bottom + 1], 'the head: a 32px row of 28px pills, its rule just under the strip');
  // The type, where it is drawn.
  assert.deepEqual(await type(pane.locator('aside[data-flat-panel] li').first()), ['12px', '16px'], 'a panel row');
  assert.deepEqual(await type(pane.locator('[data-viewer-navbar] [data-file-name]').first()), ['13px', '20px'], 'the navbar');
  await pane.getByRole('button', { name: 'Keep', exact: true }).hover();
  assert.deepEqual(await type(page.locator('[data-slot="tooltip-content"]').first()), ['11px', '16px'], 'a tooltip');
  await page.mouse.move(0, 0);
  await pane.locator('[data-cad-canvas]').click({ button: 'right', position: { x: 500, y: 300 } });
  assert.deepEqual(await type(page.getByRole('menuitem', { name: 'Note the press', exact: true })), ['12px', '16px'], 'a menu item');
  await page.keyboard.press('Escape');
  assert.deepEqual(errors, []);
});

// In the dark (the harness's app), a toolbar button under the pointer is seen: its fill, lighter or darker as its surface
// is (the display column's is the light viewport's), never the base Button's ghost hover, which matched the surface — the
// strip, the panel's head, and the display column's bare buttons, over the dark canvas and over a light viewport.
test('a toolbar button under the pointer is seen on its surface in the dark, over a light viewport: the strip, the panel head and the display column', async (t) => {
  const origin = await serve(t);
  const { page, errors } = await newPage(t);
  await page.setViewportSize({ width: 1100, height: 600 });
  await page.addInitScript(() => { window.Worker = undefined; });
  await page.goto(`${origin}/?file=panel.harness&background=light`);
  const pane = page.getByTestId('one');
  await pane.getByRole('group', { name: 'Interaction tools' }).waitFor();
  assert.equal(await pane.evaluate(element => Boolean(element.closest('.dark'))), true, 'the dark app');
  // The pixels of a control's middle, as drawn: their mean, at rest and under the pointer.
  const mean = async locator => {
    const box = await locator.boundingBox();
    const shot = await page.screenshot({ clip: { x: box.x + 2, y: box.y + 2, width: 4, height: 4 } });
    const { PNG } = await import('pngjs');
    const png = PNG.sync.read(shot);
    let sum = 0;
    for (let at = 0; at < png.data.length; at += 4) sum += (png.data[at] + png.data[at + 1] + png.data[at + 2]) / 3;
    return sum / (png.data.length / 4);
  };
  const seen = async (name, locator, target = locator) => {
    await page.mouse.move(0, 0);
    await page.waitForTimeout(250);
    const rest = await mean(target);
    await locator.hover();
    await page.waitForTimeout(250);
    const hovered = await mean(target);
    assert.ok(Math.abs(hovered - rest) >= 6, `${name}: the hover fill is seen (${rest.toFixed(1)} -> ${hovered.toFixed(1)})`);
  };
  await seen('a strip tool', pane.getByRole('button', { name: 'Keep', exact: true }));
  // A tool with a menu (this harness's has none; `FloatingToolBar.test.tsx` holds its classes) is the strip's fill round both.
  if (await pane.locator('[data-navbar-panel="left"][aria-expanded="false"]').count()) await pane.locator('[data-navbar-panel="left"]').click();
  await seen('the panel head', pane.locator('[data-flat-panel-head]').getByRole('tab', { selected: false }).first());
  // A bare button of the column: its middle read (its glyph aside), the faint fill under the pointer seen.
  const style = pane.locator('[data-view-column-item="projection"]');
  await seen('the display column', style);
  assert.deepEqual(errors, []);
});

// Preview's chrome over the model is drawn in the backdrop's ink, not the app's: in the dark app over a light backdrop
// (the viewport's Background light, so Preview's own backdrop its light blue-grey), its bar has no surface (no fill,
// blur or rule: the picture runs under it to the view's top edge), and its name and its buttons read dark on the
// backdrop, as the navbar's do on the navbar. The navbar of the tools view keeps its opaque surface.
test('Preview\'s bar is transparent and takes the backdrop\'s ink: dark text on a light backdrop in the dark app, at 4.5:1 or more; the navbar opaque', async (t) => {
  const origin = await serve(t);
  const { page, errors } = await newPage(t);
  await page.goto(`${origin}/?file=panel.harness&background=light`);
  const pane = page.getByTestId('one');
  await pane.getByRole('group', { name: 'Interaction tools' }).waitFor();
  assert.equal(await pane.evaluate(element => Boolean(element.closest('.dark'))), true, 'the dark app');
  const surface = element => { const style = getComputedStyle(element);
    return { fill: style.backgroundColor, blur: style.backdropFilter, rule: [style.borderBottomWidth, style.borderBottomColor] }; };
  const navbar = await page.locator('[data-viewer-navbar]').first().evaluate(surface);
  assert.ok(/^rgb\(/.test(navbar.fill) && navbar.rule[0] === '1px' && !/, 0\)$/.test(navbar.rule[1]), `the tools view's navbar is opaque, with its rule: ${JSON.stringify(navbar)}`);
  await pane.getByRole('button', { name: 'Preview', exact: true }).click();
  const bar = pane.locator('[data-preview-bar]');
  await bar.waitFor();
  assert.equal(await page.locator('[data-viewer-navbar]').count(), 0, 'the navbar is hidden in Preview');
  const drawn = await bar.evaluate(surface);
  assert.deepEqual([drawn.fill, drawn.blur, /, 0\)$|transparent/.test(drawn.rule[1])], ['rgba(0, 0, 0, 0)', 'none', true], `Preview's bar has no surface: ${JSON.stringify(drawn)}`);
  // The picture runs under it: Preview's view starts at the view's top edge, not under the bar.
  const [view, top] = await Promise.all([pane.locator('[data-preview-view]').first().boundingBox(), bar.boundingBox()]);
  assert.ok(view.y <= top.y + 0.5, `the picture runs under the bar: ${JSON.stringify({ view, top })}`);
  // The cover lifted and faded out (it fades over the bar as it goes).
  await pane.locator('[data-preview-cover]').waitFor({ state: 'detached' });
  await page.waitForFunction(() => [...document.querySelectorAll('[data-testid="one"] [data-scheme][aria-hidden="true"].z-40')]
    .every(cover => getComputedStyle(cover).opacity === '0'));
  // The bar up (the pointer over the view) and faded in.
  const box = await bar.boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + 120);
  await page.waitForFunction(() => getComputedStyle(document.querySelector('[data-testid="one"] [data-preview-bar]')).opacity === '1');
  // The ground the bar's ink stands on, as drawn: the backdrop itself, read between its name and its controls.
  const shot = PNG.sync.read(await page.screenshot({ clip: { x: box.x + box.width / 2 - 8, y: box.y + box.height / 2 - 4, width: 16, height: 8 } }));
  const ground = [0, 1, 2].map(channel => {
    let sum = 0;
    for (let at = channel; at < shot.data.length; at += 4) sum += shot.data[at];
    return sum / (shot.data.length / 4);
  });
  const read = await bar.evaluate((element, ground) => {
    const rgb = value => value.match(/[\d.]+/g).slice(0, 3).map(Number);
    const lum = ([r, g, b]) => [r, g, b].map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; })
      .reduce((sum, v, at) => sum + v * [0.2126, 0.7152, 0.0722][at], 0);
    const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
    const name = element.querySelector('[data-preview-name]'), button = element.querySelector('[data-preview-controls] button');
    return { scheme: element.getAttribute('data-scheme'), ground, name: ratio(rgb(getComputedStyle(name).color), ground), button: ratio(rgb(getComputedStyle(button).color), ground) };
  }, ground);
  assert.equal(read.scheme, 'light');
  assert.ok(read.name >= 4.5 && read.button >= 4.5, `the bar reads on the backdrop: ${JSON.stringify(read)}`);
  assert.deepEqual(errors, []);
});

test('a shell renderer restores isolated view state on a remount', async (t) => {
  const requests = [];
  const part = meshDocument('part.stl', Buffer.from(mesh));
  const origin = await serve(t, (url, root, response, request) => {
    requests.push(`${url.pathname}${url.search}`);
    return part.answer(request, response, url);
  }, part.upgrade);
  // A Retina page: the drawing buffer is device pixels, and a quality switch resizes it.
  const { page, errors } = await newPage(t, { deviceScaleFactor: 2, timeout: 10000 });
  await page.addInitScript(() => {
    window.Worker = undefined;
    // A Retina quality switch resizes the drawing buffer. Every such clear
    // must be followed by its replacement draw in the SAME task, even while
    // shader preparation is asynchronous. Canvas identity alone cannot catch it.
    // A view of the GPU device is handed its frame (`transferFromImageBitmap`) at the end of the
    // frame's task: that is its redraw.
    const draws = new WeakMap();
    const drew = canvas => draws.set(canvas, (draws.get(canvas) || 0) + 1);
    window.cadBufferClears = [];
    for (const name of ['drawElements', 'drawArrays', 'drawElementsInstanced', 'drawArraysInstanced']) {
      const original = WebGL2RenderingContext.prototype[name];
      WebGL2RenderingContext.prototype[name] = function (...args) {
        drew(this.canvas);
        return original.apply(this, args);
      };
    }
    const transfer = ImageBitmapRenderingContext.prototype.transferFromImageBitmap;
    ImageBitmapRenderingContext.prototype.transferFromImageBitmap = function (...args) {
      drew(this.canvas);
      return transfer.apply(this, args);
    };
    for (const name of ['width', 'height']) {
      const property = Object.getOwnPropertyDescriptor(HTMLCanvasElement.prototype, name);
      Object.defineProperty(HTMLCanvasElement.prototype, name, { ...property, set(value) {
        property.set.call(this, value);
        if (this !== window.cadHarnessView?.canvas) return;
        const before = draws.get(this) || 0;
        queueMicrotask(() => queueMicrotask(() => window.cadBufferClears.push({ name, redrawn: (draws.get(this) || 0) > before })));
      } });
    }

    for (const name of ['localStorage', 'sessionStorage']) {
      Object.defineProperty(window, name, { get() { throw new Error(`Renderer accessed ${name}`); } });
    }
  });
  // The person's Show grid is the host's, off (Settings keeps it), so a spec turns it on as Settings would.
  await page.goto(`${origin}/?grid=off`);
  const first = page.getByTestId('one');
  // A view's settings are its display column's. A pane narrower than a phone's breakpoint (each of two side by side)
  // has a phone's strip and the axis balls above its display column.
  const viewButton = pane => pane.locator('[data-view-column] [data-view-column-item="display"]');
  const cameraZoom = id => page.evaluate(pane => window.cadHarness[pane].controller?.readState().camera?.zoom ?? null, id);
  await viewButton(first).waitFor().catch(async (error) => { throw new Error(`${error.message}; page errors: ${errors.join('; ')}; body: ${await page.locator("body").innerText()}; requests: ${requests.join(", ")}`); });
  await page.waitForFunction(() => Object.keys(window.cadHarness.state.renderers || {}).length > 0);
  assert.ok(requests.includes('/one/api/documents?path=%2Fmodels%2Fpart.stl'), 'the file was read by its absolute path');

  // The camera is moved through the live controller: there is no zoom control in the viewer to press.
  // A view refuses commands until it has drawn its file (`liveBinding.ts`), which a software GL
  // takes longer to do than the stored record above takes to be written: wait for it, as for pane b.
  await page.waitForFunction(() => window.cadHarness.a.controller?.readState().loading === false);
  await page.evaluate(async () => {
    const controller = window.cadHarness.a.controller;
    await controller.setCamera({ ...controller.readState().camera, zoom: 1.1 });
  });
  await page.waitForFunction(() => Math.abs((window.cadHarness.a.controller.readState().camera?.zoom ?? 0) - 1.1) < 1e-6);

  // ISOLATED: a sibling renderer over the same file opens at its own framing, and the first
  // pane keeps the camera it was given.
  await page.evaluate(() => window.cadHarness.second(true));
  await viewButton(page.getByTestId('two')).waitFor();
  assert.equal(await page.getByTestId('two').locator('[data-view-cube], [data-zoom-pill]').count(), 0, 'and no cube or zoom');
  await page.waitForFunction(() => window.cadHarness.b.controller?.readState().loading === false);
  assert.equal(await cameraZoom('b'), 1, 'a sibling renderer opens at its own framing');
  assert.ok(requests.includes('/two/api/documents?path=%2Fmodels%2Fpart.stl'), 'the second pane opened the document through its own backend');
  assert.ok(Math.abs(await cameraZoom('a') - 1.1) < 1e-6, 'the first pane kept the camera it was given');
  // A second pane changes the first viewport's dimensions. Let its resize
  // observer and camera event publish before taking the saved snapshot.
  await settle(page);

  // The file goes with its Style menu open (the first pane is phone-wide now too): the column the 3D view's, the STL's
  // one mode in Style's list; Show grid turned on in Settings, the menu left open.
  await page.setViewportSize({ width: 800, height: 812 });
  assert.deepEqual(await first.locator('[data-view-column] [data-view-column-item]').evaluateAll(nodes => nodes.map(node => node.getAttribute('data-view-column-item'))),
    ['display', 'projection', 'clip'], 'the column: Style, Projection, then Clip');
  await viewButton(first).click();
  const menu = page.locator('[data-view-column-menu]');
  await menu.locator('[data-display-mode-option]').first().waitFor();
  assert.deepEqual(await menu.locator('[data-display-mode-option]').allInnerTexts(), ['Solid'], 'an STL of one mesh: Solid alone');
  assert.equal(await first.locator('[data-viewer-navbar] [data-navbar-panel]').count(), 1, 'an STL has its panel (its Model tab, its one body), so its toggle');
  await page.evaluate(() => window.__cadShowGrid(true));
  await page.waitForFunction(() => window.cadHarness.a.controller.readState().display.grid === true);
  assert.equal(await menu.count(), 1, 'the grid switched leaves the menu open');
  await page.evaluate(() => window.cadHarness.mounted(false));
  await menu.waitFor({ state: 'detached' }).catch(async (error) => {
    throw new Error(`${error.message}; page errors: ${errors.join('; ')}`);
  });
  await first.locator('[data-slot="cad-file-view"]').waitFor({ state: 'detached' });
  // Unmount persists the display settings and the camera, under the file and the renderer.
  const before = await page.evaluate(() => window.cadHarness.state);
  assert.deepEqual(Object.keys(before.renderers), [JSON.stringify(['/models/part.stl', 'mesh'])], 'one record per file, keyed [absolute path, renderer id]');
  for (const saved of Object.values(before.renderers)) {
    assert.ok(Math.abs(saved.camera.zoom - 1.1) < 1e-6, `the camera is persisted: ${JSON.stringify(saved.camera)}`);
    assert.deepEqual([saved.display.mode, saved.display.grid], ['solid', true], 'and the display: its mode and the Grid switch');
  }
  await page.evaluate(() => window.cadHarness.mounted(true));
  // Whether Style's menu is open is transient, not file state.
  await viewButton(first).waitFor();
  assert.equal(await page.locator('[data-view-column-menu]').count(), 0, 'the remounted file opens with its menu shut');
  assert.equal(await viewButton(first).getAttribute('aria-expanded'), 'false');
  // The pane remounts before the viewport adopts the mesh and publishes its restored
  // camera. Wait for the actual presented frame, not an arbitrary settling delay.
  await page.waitForFunction(() => {
    const pane = document.querySelector('[data-testid="one"]');
    return pane?.querySelector('[aria-busy="false"] canvas') &&
      !pane.querySelector('[data-viewer-transition], [data-viewer-loading]');
  });
  // The remount opens at the camera it was left at, not a fresh fit, and the record is unchanged.
  await page.waitForFunction(() => Math.abs((window.cadHarness.a.controller.readState().camera?.zoom ?? 0) - 1.1) < 1e-6);
  const after = await page.evaluate(() => window.cadHarness.state);
  assert.deepEqual(structuredClone(after.renderers), structuredClone(before.renderers));
  assert.equal(requests.filter((path) => path === '/one/api/documents/part.stl/file?name=part.stl').length, 1,
    'reopening a file reuses its decoded mesh: its bytes are not read again');

  // The live canvas at Retina: a drag drops the drawing buffer to the interaction pixel ratio
  // and its end restores it. Every buffer that clears is drawn again in the same task.
  const canvas = first.locator('[aria-busy] > div > canvas').first();
  await canvas.evaluate(node => { window.cadHarnessView = { canvas: node }; });
  const box = await canvas.boundingBox();
  const idleWidth = await canvas.evaluate(node => node.width);
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + 60, box.y + box.height / 2 + 20, { steps: 4 });
  await page.mouse.up();
  // Back at the idle ratio, whatever the drag did to it.
  await page.waitForFunction(width => document.querySelector('[data-testid="one"] [aria-busy] > div > canvas').width === width, idleWidth);
  await settle(page);
  const clears = await page.evaluate(() => window.cadBufferClears);
  // A software renderer never changes its pixel ratio, so there is no Retina resize to exercise.
  if (!(await softwareWebGl(page))) assert.ok(clears.length > 0, 'exercise actual Retina buffer resizes');
  assert.ok(clears.every(clear => clear.redrawn), 'no cleared framebuffer is left waiting for a later draw');
  assert.deepEqual(errors, []);
});

test('every view draws through the one GPU device: a view that goes leaves it and no listener on the page, and a lost device is recovered for the view on screen', async (t) => {
  const part = meshDocument('part.stl', Buffer.from(mesh));
  const origin = await serve(t, (url, root, response, request) => {
    if (part.answer(request, response, url)) return true;
    return false;
  }, part.upgrade);
  const { page, errors } = await newPage(t);
  await page.addInitScript(() => {
    window.Worker = undefined;
    // Every WebGL context the page makes, on a canvas or off one, and the keydown listeners on the
    // window and the document, counted as the DOM keeps them (one per listener and capture flag).
    const contexts = [];
    for (const Canvas of [HTMLCanvasElement, OffscreenCanvas]) {
      const getContext = Canvas.prototype.getContext;
      Canvas.prototype.getContext = function (type, ...rest) {
        const context = getContext.call(this, type, ...rest);
        if (context && /webgl/.test(type) && !contexts.includes(context)) contexts.push(context);
        return context;
      };
    }
    window.cadContexts = contexts;
    window.cadContextsLost = () => contexts.map(context => context.isContextLost());
    const keydown = new Set(), ids = new WeakMap();
    let next = 0;
    const key = (target, listener, options) => {
      if (!ids.has(listener)) ids.set(listener, next += 1);
      return `${target === window ? 'window' : 'document'}:${ids.get(listener)}:${typeof options === 'boolean' ? options : options?.capture === true}`;
    };
    const { addEventListener, removeEventListener } = EventTarget.prototype;
    EventTarget.prototype.addEventListener = function (type, listener, options) {
      if (type === 'keydown' && listener && (this === window || this === document)) keydown.add(key(this, listener, options));
      return addEventListener.call(this, type, listener, options);
    };
    EventTarget.prototype.removeEventListener = function (type, listener, options) {
      if (type === 'keydown' && listener && (this === window || this === document)) keydown.delete(key(this, listener, options));
      return removeEventListener.call(this, type, listener, options);
    };
    window.cadKeydownListeners = () => keydown.size;
  });
  await page.goto(`${origin}/`);
  const shown = () => page.waitForFunction(() => window.cadHarness?.a?.controller?.readState().loading === false
    && !!document.querySelector('[data-testid="one"] [aria-busy="false"] canvas'));
  const gone = () => page.waitForFunction(() => !document.querySelector('[data-testid="one"] canvas'));
  const state = () => page.evaluate(() => ({ contexts: window.cadContextsLost(), views: window.__cadGpuDevice?.().views ?? null,
    keydown: window.cadKeydownListeners() }));
  await shown();
  const keydown = await page.evaluate(() => window.cadKeydownListeners());
  assert.deepEqual(await state(), { contexts: [false], views: 1, keydown }, 'one context, the device\'s, and one view of it');

  // A file switch, or a library card pictured: the view goes and another comes. The next view draws
  // through the same device (its buffers and programs kept), and the page keeps no listener of the
  // controls that went.
  for (let remount = 1; remount <= 3; remount += 1) {
    await page.evaluate(() => window.cadHarness.mounted(false));
    await gone();
    await page.evaluate(() => window.cadHarness.mounted(true));
    await shown();
    assert.deepEqual(await state(), { contexts: [false], views: 1, keydown }, `after remount ${remount}`);
  }

  // The device's context lost and restored: the view on screen draws again, in the same device, and
  // is a viewer: the camera orbits under a drag.
  await page.evaluate(() => new Promise(resolve => {
    const extension = window.cadContexts[0].getExtension('WEBGL_lose_context');
    window.cadContexts[0].canvas.addEventListener('webglcontextlost', () => setTimeout(() => { extension.restoreContext(); resolve(); }), { once: true });
    extension.loseContext();
  }));
  await page.waitForFunction(() => !window.cadContexts[0].isContextLost());
  await shown();
  assert.deepEqual(await state(), { contexts: [false], views: 1, keydown });
  const before = await page.evaluate(() => window.__cadCamera().position);
  const box = await page.getByTestId('one').locator('[aria-busy="false"] > div > canvas').first().boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + 80, box.y + box.height / 2 + 20, { steps: 4 });
  await page.mouse.up();
  await page.waitForFunction(start => window.__cadCamera().position.some((value, index) => Math.abs(value - start[index]) > 1e-3), before);

  // The last view goes: the device holds none, and no test seam keeps a runtime on the window.
  await page.evaluate(() => window.cadHarness.mounted(false));
  await gone();
  await page.waitForFunction(() => window.__cadGpuDevice?.().views === 0);
  assert.deepEqual(await page.evaluate(() => [typeof window.__cadCamera, typeof window.__cadStage]), ['undefined', 'undefined']);
  assert.deepEqual(errors, []);
});

// WebKit can lose a context again as it restores it (its GPU process short of memory, or restarting), and three's own
// restore listener throws on it, uncaught: it reads the context's precision, which a lost context answers null. That is
// no restoration: the view stays lost, nothing throws, and it draws again once the context is restored for good.
test('a context lost again as it is restored throws nothing, and the view draws once it is restored for good', async (t) => {
  const part = meshDocument('part.stl', Buffer.from(mesh));
  const origin = await serve(t, (url, root, response, request) => part.answer(request, response, url), part.upgrade);
  const { page, errors } = await newPage(t);
  await page.addInitScript(() => {
    window.Worker = undefined;
    const contexts = [];
    window.cadContexts = contexts;
    for (const Canvas of [HTMLCanvasElement, OffscreenCanvas]) {
      const getContext = Canvas.prototype.getContext;
      Canvas.prototype.getContext = function (type, ...rest) {
        const context = getContext.call(this, type, ...rest);
        if (context && /webgl/.test(type) && !contexts.includes(context)) contexts.push(context);
        return context;
      };
    }
    // Once asked (`cadLoseOnRestore`), the context is lost again as it is restored: by a listener ahead of every
    // other on its canvas, three's included.
    const { addEventListener } = EventTarget.prototype;
    const hooked = new WeakSet();
    EventTarget.prototype.addEventListener = function (type, ...rest) {
      if (type === 'webglcontextrestored' && !hooked.has(this)) {
        hooked.add(this);
        addEventListener.call(this, type, () => {
          if (!window.cadLoseOnRestore) return;
          window.cadLoseOnRestore = false;
          window.cadLoseExtension.loseContext();
        });
      }
      return addEventListener.call(this, type, ...rest);
    };
  });
  await page.goto(`${origin}/`);
  const lost = page.getByTestId('one').getByText('WebGL context was lost. Restoring the viewer...');
  const shown = () => page.waitForFunction(() => window.cadHarness?.a?.controller?.readState().loading === false
    && !!document.querySelector('[data-testid="one"] [aria-busy="false"] canvas'));
  await shown();
  assert.equal(await page.evaluate(() => window.cadContexts.length), 1);

  // Lost, then lost again as it is restored: the view says it is lost, and nothing throws.
  await page.evaluate(() => new Promise(resolve => {
    const context = window.cadContexts[0];
    // A lost context hands out no extension: the one taken now restores it later.
    const extension = window.cadLoseExtension = context.getExtension('WEBGL_lose_context');
    window.cadLoseOnRestore = true;
    let losses = 0;
    context.canvas.addEventListener('webglcontextlost', () => {
      losses += 1;
      if (losses === 1) setTimeout(() => extension.restoreContext());
      else setTimeout(resolve, 100);
    });
    extension.loseContext();
  }));
  await lost.waitFor();
  assert.deepEqual(errors, []);

  // Restored for good: the same context draws the view again.
  await page.evaluate(() => window.cadLoseExtension.restoreContext());
  await lost.waitFor({ state: 'detached' });
  await shown();
  assert.equal(await page.evaluate(() => window.cadContexts.length), 1, 'no context is made for a restoration');
  assert.deepEqual(errors, []);
});

// A wide, flat box: the shape whose fit is decided by its WIDTH against the viewport's
// aspect, so a fit taken under the wrong lens or the wrong canvas shows up immediately.
// (A tall or cubic model is fitted by its height and hides the difference entirely.)
const WIDE_CORNERS = [[0, 0, 0], [140, 0, 0], [140, 80, 0], [0, 80, 0], [0, 0, 2], [140, 0, 2], [140, 80, 2], [0, 80, 2]];
const WIDE_TRIANGLES = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [2, 3, 7], [2, 7, 6], [1, 2, 6], [1, 6, 5], [3, 0, 4], [3, 4, 7]];
const widePlate = `solid plate\n${WIDE_TRIANGLES.map(triangle =>
  `facet normal 0 0 0\nouter loop\n${triangle.map(index => `vertex ${WIDE_CORNERS[index].join(' ')}`).join('\n')}\nendloop\nendfacet`
).join('\n')}\nendsolid plate\n`;

test('a file opens framed at 100% of its own ruler: the open fit is the fit, whatever lens it was taken under', async (t) => {
  const plate = meshDocument('plate.stl', Buffer.from(widePlate));
  const origin = await serve(t, (url, root, response, request) => {
    if (plate.answer(request, response, url)) return true;
    return false;
  }, plate.upgrade);
  const { page, errors } = await newPage(t);
  await page.addInitScript(() => { window.Worker = undefined; });
  await page.goto(`${origin}/?file=plate.stl`);
  const pane = page.getByTestId('one');
  await pane.locator('[aria-busy="false"] > div > canvas').first().waitFor();
  await page.waitForFunction(() => window.cadHarness.a.controller?.readState().loading === false);
  await settle(page);

  const opened = await page.evaluate(() => {
    const camera = window.__cadCamera();
    const canvas = document.querySelector('[data-testid="one"] [aria-busy] > div > canvas');
    const frame = canvas.closest('[data-slot=cad-file-view]');
    // The room a fit frames in: the whole picture across, the panel open or not, and down what the strip and Quick Edit
    // leave of it, as the frame measures them (`lib/fitClearance.js`).
    const box = canvas.getBoundingClientRect(), outer = frame.getBoundingClientRect(), style = getComputedStyle(frame);
    const strip = Number.parseFloat(style.getPropertyValue('--cad-tools-bottom')) || 0, quick = Number.parseFloat(style.getPropertyValue('--cad-quick-edit-reserve')) || 0;
    const top = strip ? Math.max(0, outer.top + strip - box.top) : 0, bottom = quick ? Math.max(0, box.bottom - (outer.bottom - quick)) : 0;
    return { projection: camera.projection, halfHeight: camera.halfHeight, zoomPercent: camera.zoomPercent, viewShift: camera.viewShift,
      bounds: camera.originalBounds, aspect: box.width / box.height, room: [top + bottom, box.height], shift: (top - bottom) / 2 };
  });
  assert.equal(opened.projection, 'orthographic');
  // The panel is open over the picture's left edge, and the fit takes no account of it (below): a fit is the same open or
  // shut, centred on the whole view across.
  assert.equal(await pane.locator('[data-cad-surface]').getAttribute('data-sidebar'), 'open');
  // 100% means "framed as the file opens". It is a ruler the viewport computes independently
  // of the fit, so the two agreeing is the whole claim: a fit taken under the opening
  // PERSPECTIVE lens and then converted to orthographic used to land near 89% of it.
  assert.equal(Math.round(opened.zoomPercent), 100, `opened at ${opened.zoomPercent}% of its own ruler`);
  // And it is the half-height the fit mathematics gives for this box at the picture's whole aspect, in the room the strip
  // and Quick Edit leave of its height; the picture moved down into the middle of that room.
  assert.ok(Math.abs(opened.viewShift - opened.shift) <= 0.5, `moved into the room's middle: ${opened.viewShift} vs ${opened.shift}`);
  const expected = interactiveCameraFrameForBounds(THREE, {
    camera: Object.assign(new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 1000), { fov: CAD_DEFAULT_VERTICAL_FOV_DEGREES }),
    controls: { target: new THREE.Vector3() }, bounds: opened.bounds, frameAspect: opened.aspect,
    minRadius: 0, viewDirection: DEFAULT_VIEW_DIRECTION, viewUp: WORLD_UP, room: fitRoom(...opened.room),
  }).halfHeight;
  assert.ok(Math.abs(opened.halfHeight - expected) / expected < 0.01,
    `framed at the fit for this aspect: ${opened.halfHeight} vs ${expected}`);

  // Zoom to fit frames the model again; cube faces keep the current zoom and target.
  const canvas = pane.locator('[aria-busy] > div > canvas').first();
  // The share of the drawn frame that is the model: read the middle/upper canvas region,
  // clear of the bottom prompt action and the viewport controls at the right edge, with the strip
  // (the view's controls, over the top centre) and the panel (over the picture's left edge) hidden: the canvas's own
  // pixels.
  const inkFraction = async () => {
    const png = PNG.sync.read(await canvas.screenshot({ style: '[data-cad-tool-groups], aside[data-flat-panel] { visibility: hidden !important; }' }));
    const background = [png.data[0], png.data[1], png.data[2]];
    const columns = Math.floor(png.width * 0.8);
    const rows = Math.floor(png.height * 0.8);
    let drawn = 0;
    for (let y = 0; y < rows; y += 1) for (let x = 0; x < columns; x += 1) {
      const offset = (y * png.width + x) * 4;
      const delta = Math.abs(png.data[offset] - background[0]) + Math.abs(png.data[offset + 1] - background[1])
        + Math.abs(png.data[offset + 2] - background[2]);
      if (delta > 32) drawn += 1;
    }
    return drawn / (columns * rows);
  };
  const settleInk = async (reached, what) => {
    for (let attempt = 0; attempt < 60; attempt += 1) {
      const ink = await inkFraction();
      if (reached(ink)) return ink;
      await settle(page);
    }
    throw new Error(`the drawn frame never ${what}`);
  };
  assert.ok(await settleInk(ink => ink > 0.05, 'showed the plate') > 0.05);
  // Zoomed right in and dragged far off it: the model is no longer on screen.
  await page.evaluate(async () => {
    const controller = window.cadHarness.a.controller;
    const camera = controller.readState().camera;
    await controller.setCamera({ ...camera, target: [camera.target[0] + 4000, camera.target[1] + 4000, camera.target[2]],
      position: [camera.position[0] + 4000, camera.position[1] + 4000, camera.position[2]], zoom: 9 });
  });
  const lost = await settleInk(ink => ink < 0.01, 'emptied when the camera was driven off the model');

  const beforeSnap = await page.evaluate(() => window.__cadCamera());
  await pane.getByRole('button', { name: 'Jump to top view', exact: true }).click();
  await page.waitForFunction(() => { const c = window.__cadCamera(); return Math.hypot(c.position[0] - c.target[0], c.position[1] - c.target[1]) / Math.abs(c.position[2] - c.target[2]) < 0.001; });
  const snapped = await page.evaluate(() => window.__cadCamera());
  snapped.target.forEach((value, index) => assert.ok(Math.abs(value - beforeSnap.target[index]) < 1e-8));
  assert.equal(snapped.zoom, beforeSnap.zoom);
  // Home is the axis balls', no other on the picture: the camera's way back is also Zoom to fit (the view's menu and F).
  assert.equal(await pane.locator('[data-view-home]').count(), 0, 'no other Home on the picture');
  await page.evaluate(() => window.cadHarness.a.controller.resetCamera());
  const recovered = await settleInk(ink => ink > 0.05, 'Zoom to Fit frames the plate after panning away');
  assert.ok(recovered > lost * 5);
  const fitted = await page.evaluate(() => window.__cadCamera());
  assert.ok(Math.hypot(fitted.position[0] - fitted.target[0], fitted.position[1] - fitted.target[1]) / Math.abs(fitted.position[2] - fitted.target[2]) < 0.001,
    'Zoom to fit retains the top-view orientation');
  assert.deepEqual(errors, []);
});

// A scene a renderer publishes in pieces, under the harness-only renderer over one triangle
// (`renderers/shell-harness`): the viewport draws what has arrived, and frames it once whole.
test('a scene that arrives in place is framed when whole', async (t) => {
  const origin = await serve(t);
  const { page, errors } = await newPage(t);
  await page.addInitScript(() => { window.Worker = undefined; });
  await page.goto(`${origin}/?file=one.harness`);
  const pane = page.getByTestId('one');
  const canvasElement = pane.locator('[aria-busy="false"] > div > canvas').first();
  await canvasElement.waitFor();
  // The drawn frame: how much of it is the triangle, and whether it runs off the edge.
  const drawn = async () => {
    const png = PNG.sync.read(await canvasElement.screenshot());
    const { width, height, data } = png;
    const background = [data[8 * 4 * width + 32], data[8 * 4 * width + 33], data[8 * 4 * width + 34]];
    let painted = 0, atEdge = 0;
    for (let y = 0; y < height; y += 2) for (let x = 0; x < width; x += 2) {
      const at = (y * width + x) * 4;
      // The triangle is a flat blue-grey; the grid lines and the axes are thin and sampled away by the solid test.
      const solid = Math.abs(data[at] - background[0]) + Math.abs(data[at + 1] - background[1]) + Math.abs(data[at + 2] - background[2]) > 60
        && data[at + 2] > data[at] + 8;
      if (!solid) continue;
      painted += 1;
      if (x < 6 || y < 6 || x > width - 8 || y > height - 8) atEdge += 1;
    }
    return { painted, atEdge };
  };
  const waitForFrame = async (accept, what) => {
    let last;
    for (let attempt = 0; attempt < 80; attempt += 1) {
      last = await drawn();
      if (accept(last)) return last;
      await settle(page);
    }
    assert.fail(`the drawn frame never ${what}: ${JSON.stringify(last)}`);
  };

  // A SCENE THAT ARRIVES IN PLACE. The same scene identity grows fourfold and says it is not
  // whole yet: the viewport adopts what arrived (it is drawn, larger) but does NOT re-frame,
  // so the triangle runs off the canvas. When the scene says it is whole, it is framed again.
  const opened = await waitForFrame(frame => frame.painted > 500 && frame.atEdge === 0, 'showed the framed triangle');
  // The pose: where the camera looks from (its direction), at, and its zoom. How far back an
  // orthographic eye stands is no part of the picture (`kit/camera/orthographicEye.js`).
  const pose = () => page.evaluate(() => { const c = window.__cadCamera(); const d = c.position.map((v, i) => v - c.target[i]); const l = Math.hypot(...d); return [d.map(v => v / l), c.target, c.zoom]; });
  // The opened camera once it is at rest: the same over several frames running.
  await page.waitForFunction(() => new Promise(resolve => {
    let still = 0, last = null;
    const step = () => {
      const c = window.__cadCamera();
      const now = JSON.stringify([c.position, c.target, c.zoom]);
      still = now === last ? still + 1 : 0;
      last = now;
      if (still >= 5) resolve(true); else requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }));
  const openedPose = await pose();
  await pane.locator('[data-harness-arrive="partial"]').click();
  const partial = await waitForFrame(frame => frame.painted > opened.painted * 3 && frame.atEdge > 0,
    'drew the grown scene, unframed, while it was still arriving');
  // Not reframed: the pose is the opened one, to within the float noise of a settled camera
  // (a reframe moves it by the scene's own size, four orders of magnitude more).
  const partialPose = (await pose()).flat();
  openedPose.flat().forEach((value, index) => assert.ok(Math.abs(value - partialPose[index]) < 1e-4,
    `the camera did not move for a partial arrival (${index}: ${value} → ${partialPose[index]})`));
  await pane.locator('[data-harness-arrive="whole"]').click();
  const whole = await waitForFrame(frame => frame.atEdge === 0 && frame.painted > 500 && frame.painted < partial.painted,
    'framed the scene once it was whole');
  assert.ok(Math.abs(whole.painted - opened.painted) < opened.painted * 0.2,
    `the whole scene fills the frame as the first one did: ${JSON.stringify({ opened, whole })}`);
  assert.deepEqual(errors, []);
});

// That second framing is for a camera NOBODY set. A view the person turned with the arrow keys
// while the scene was still arriving is theirs, as a dragged one is, and the whole scene keeps it.
test('a view turned with the arrow keys while a scene arrives is kept when it is whole', async (t) => {
  const origin = await serve(t);
  const { page, errors } = await newPage(t);
  await page.addInitScript(() => { window.Worker = undefined; });
  await page.goto(`${origin}/?file=one.harness`);
  const pane = page.getByTestId('one');
  const canvas = pane.locator('[aria-busy="false"] > div > canvas').first();
  await canvas.waitFor();
  // Where the camera looks from (its direction), at, and its zoom (`kit/camera/orthographicEye.js`).
  const pose = () => page.evaluate(() => { const c = window.__cadCamera(); const d = c.position.map((v, i) => v - c.target[i]); const l = Math.hypot(...d); return [...d.map(v => v / l), ...c.target, c.zoom]; });
  // The camera at rest: the same over several frames running.
  const atRest = () => page.waitForFunction(() => new Promise(resolve => {
    let still = 0, last = null;
    const step = () => {
      const c = window.__cadCamera();
      const now = JSON.stringify([c.position, c.target, c.zoom]);
      still = now === last ? still + 1 : 0;
      last = now;
      if (still >= 5) resolve(true); else requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }));
  await atRest();
  const opened = await pose();
  // Over the viewer, with nothing focused: its arrow keys orbit it. No press, which would be a drag.
  const box = await canvas.boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.keyboard.press('ArrowLeft');
  await atRest();
  const turned = await pose();
  assert.ok(turned.some((value, index) => Math.abs(value - opened[index]) > 1e-3), 'the arrow key turned the view');
  await pane.locator('[data-harness-arrive="whole"]').click();
  await page.waitForFunction(() => window.__cadCamera().originalBounds?.max?.[0] === 80);
  await atRest();
  (await pose()).forEach((value, index) => assert.ok(Math.abs(value - turned[index]) < 1e-6,
    `the whole scene kept the turned view (${index}: ${turned[index]} → ${value})`));
  assert.deepEqual(errors, []);
});

test('a renderer says more about its load than a download: finding the file, edit states, a failed update the model survives, the revision on screen, its own snapshot and its own frame', async (t) => {
  const origin = await serve(t);
  const { page, errors } = await newPage(t);
  await page.addInitScript(() => { window.Worker = undefined; });
  await page.goto(`${origin}/?file=one.harness`);
  const pane = page.getByTestId('one');
  const canvasElement = pane.locator('[aria-busy="false"] > div > canvas').first();
  const canvas = await canvasElement.boundingBox();
  const middle = { x: canvas.x + canvas.width / 2, y: canvas.y + canvas.height / 2 };
  const stage = name => pane.locator(`[data-harness-stage="${name}"]`).click();
  // What the shell draws over the viewport about a load: the overlay that covers a model
  // still opening, and the card for an alert. Nothing is drawn beside the filename any more.
  const overlay = pane.locator('[data-viewer-loading]');
  const card = pane.getByRole('alert');
  // The DRAWN frame, and how much of it is the triangle: its lit blue-grey, counted below the
  // harness's own controls along the top, and outside `hole` (a box in canvas pixels).
  const shot = async () => PNG.sync.read(await canvasElement.screenshot());
  // The frame once it shows what `accept` asks of it: never the one frame after a change.
  const shotWhere = async (accept, what) => {
    let last;
    for (let attempt = 0; attempt < 60; attempt += 1) {
      last = await shot();
      if (accept(last)) return last;
      await settle(page);
    }
    assert.fail(`the drawn frame never ${what}`);
  };
  // The frame at rest: the same picture twice running.
  const stillShot = async () => {
    let last = await canvasElement.screenshot();
    for (let attempt = 0; attempt < 60; attempt += 1) {
      await settle(page);
      const next = await canvasElement.screenshot();
      if (next.equals(last)) return PNG.sync.read(next);
      last = next;
    }
    assert.fail('the drawn frame never came to rest');
  };
  const triangle = ({ width, height, data }, hole = null) => {
    let count = 0;
    for (let y = 48; y < height; y += 2) for (let x = 0; x < width; x += 2) {
      if (hole && x >= hole.x0 && x <= hole.x1 && y >= hole.y0 && y <= hole.y1) continue;
      const at = (y * width + x) * 4;
      if (data[at] + data[at + 1] + data[at + 2] > 250 && data[at + 2] > data[at] + 8) count += 1;
    }
    return count;
  };

  // THE FRAME IS THE RENDERER'S TO WRAP. Its own context reaches the frame — and
  // it is above the frame, so it is there before anything the renderer draws in it.
  assert.equal(await pane.locator('[data-harness-frame-context]').innerText(), 'frame:idle');

  // A LOAD THAT IS ONLY A DOWNLOAD SAYS NOTHING. Nothing of the load's extras is
  // passed, and nothing covers the model or stands over it.
  assert.equal(await overlay.count(), 0, 'a plain load covers nothing');
  assert.equal(await card.count(), 0, 'and raises nothing');

  // THE AXIS BALLS ARE THE TOP-RIGHT CORNER'S (the default; the view cube is the other choice): their 100px box
  // (square: one uniform scale; the balls alone, the yellow centre ball being Home: no disc, no rim buttons) where the cube's
  // stood, its drawn balls 12px off the top and right edges, and the bottom
  // row is Quick Edit's alone: the tool stack stops clear of it. They stand alone in their corner, the display column
  // under them on the chrome's inset; Preview is the navbar's, at its right end; the strip is the tools alone, no rule.
  // The bottom middle is the host's (a composer, on some).
  const frameBox = await canvasElement.boundingBox();
  const cubeBox = await pane.getByRole('group', { name: 'Axis balls', exact: true }).boundingBox();
  const stackBox = await pane.locator('[data-cad-tool-groups]').boundingBox();
  const offTop = cubeBox.y - frameBox.y;
  assert.deepEqual([cubeBox.width, cubeBox.height], [100, 100], 'the axis balls\' box, 100px square');
  assert.ok(Math.abs(offTop - AXIS_GIZMO_PLACEMENT.top) < 0.5, `the axis balls' box stands where its balls draw 12px off the top: ${offTop}px`);
  const offRight = frameBox.x + frameBox.width - cubeBox.x - cubeBox.width;
  assert.ok(Math.abs(offRight - AXIS_GIZMO_PLACEMENT.right) < 0.5, `the axis balls' box stands where its balls draw 12px off the right edge: ${offRight}px`);
  assert.equal(await pane.locator('[data-view-cube]').count(), 0, 'no cube beside them');
  assert.ok(stackBox.y + stackBox.height <= frameBox.y + frameBox.height - 84 + 0.5, 'the tool stack stops clear of Quick Edit\'s row');
  assert.deepEqual(await pane.locator('[data-viewer-navbar] [data-navbar-view-controls] button').evaluateAll(buttons => buttons.map(button => button.getAttribute('aria-label'))),
    ['Preview'], 'Preview alone, the navbar\'s');
  assert.equal(await pane.locator('[data-view-corner] *').count(), 0, 'the corner holds the axis balls alone');
  const columnBox = await pane.locator('[data-view-column]').boundingBox();
  assert.ok(Math.abs(frameBox.x + frameBox.width - columnBox.x - columnBox.width - 8) < 0.5 && columnBox.y > cubeBox.y + 60,
    `the display column on the chrome's inset, under the axis balls: ${JSON.stringify({ frameBox, columnBox })}`);
  assert.equal(await pane.locator('[data-cad-toolbar] [data-strip-rule]').count(), 0, 'no rule on the strip');

  // FINDING: the wait before the file is even located covers the viewport, and says
  // so as such rather than as a phase of reading it.
  await stage('finding');
  await overlay.waitFor();
  assert.match(await overlay.innerText(), /Finding file/);
  assert.equal(await pane.locator('[data-harness-frame-context]').innerText(), 'frame:finding');

  // A NEWER VERSION READ BEHIND THE MODEL ON SCREEN (a rebuild's file): the model it replaces
  // stays on screen until it is ready, and nothing covers it. The corner says the model is catching up.
  const updating = pane.locator('[data-view-update-status]');
  await stage('updating');
  await overlay.waitFor({ state: 'detached' });
  assert.equal(await card.count(), 0);
  await updating.waitFor();
  assert.match(await updating.innerText(), /Updating model/);
  // The strip is the top centre's, and the status sits under it, centred on it.
  const updateBox = await updating.boundingBox();
  const toolsBox = await pane.getByRole('group', { name: 'Interaction tools' }).boundingBox();
  const middleX = box => box.x + box.width / 2;
  assert.ok(Math.abs(middleX(toolsBox) - middleX(frameBox)) < 1, `the tool strip is at the top centre: ${JSON.stringify({ toolsBox, frameBox })}`);
  assert.ok(updateBox.y >= toolsBox.y + toolsBox.height && Math.abs(middleX(updateBox) - middleX(toolsBox)) < 1,
    `model update status sits under the tool strip, centred on it: ${JSON.stringify({ updateBox, toolsBox })}`);

  // THE NEW VERSION DRAWN ENDS IT: the wait is over.
  await stage('idle');
  await updating.waitFor({ state: 'detached' });
  const settled = await stillShot();
  assert.deepEqual([await overlay.count(), await card.count()], [0, 0]);
  const whole = triangle(settled);
  assert.ok(whole > 500, `the triangle is drawn: ${whole} samples of it`);

  // A FAILED UPDATE THE MODEL SURVIVES is an error, and the viewport is where it is said:
  // a card over the model — which is still drawn around it, neither blanked nor covered.
  await stage('failed');
  await card.waitFor();
  const said = await card.innerText();
  assert.match(said, /Harness update failed/);
  assert.match(said, /The existing model remains visible/);
  assert.equal(await overlay.count(), 0, 'it is not a load: nothing covers the model');
  const [canvasBox, cardBox] = [await canvasElement.boundingBox(), await card.boundingBox()];
  const hole = { x0: cardBox.x - canvasBox.x - 4, y0: cardBox.y - canvasBox.y - 4,
    x1: cardBox.x - canvasBox.x + cardBox.width + 4, y1: cardBox.y - canvasBox.y + cardBox.height + 4 };
  const around = triangle(settled, hole);
  assert.ok(around > 200, `there is triangle to see around the card: ${around}`);
  const survived = triangle(await shot(), hole);
  assert.ok(Math.abs(survived - around) <= around * 0.05, `and it is still drawn there: ${survived} of ${around}`);
  // DISMISS puts the card away, since the previous version is there to use: the card goes
  // and the whole model is on screen again.
  await card.getByRole('button', { name: 'Dismiss', exact: true }).click();
  await card.waitFor({ state: 'detached' });
  await shotWhere(frame => Math.abs(triangle(frame) - whole) <= whole * 0.05, 'showed the whole triangle under where the card was');
  // It stays put away while that alert stands; once the alert clears, the same failure
  // raised again (a retry that failed the same way) is shown again.
  await settle(page);
  assert.equal(await card.count(), 0, 'dismissed while the same alert stands');
  await stage('idle');
  await settle(page);
  assert.equal(await card.count(), 0);
  await stage('failed');
  await card.waitFor();
  assert.match(await card.innerText(), /Harness update failed/);
  await stage('idle');
  await card.waitFor({ state: 'detached' });

  // THE REVISION ON SCREEN. Live state reports what is being SHOWN, which a renderer
  // holding a predecessor over a rebuild knows and the shell does not.
  const shown = () => page.evaluate(() => { const s = window.cadHarness.a.controller.readState(); return [s.revision, s.resource.revision]; });
  assert.deepEqual(await shown(), ['harness', 'harness']);
  await pane.locator('[data-harness-shown-revision]').click();
  await page.waitForFunction(() => window.cadHarness.a.controller.readState().revision === 'shown-revision');
  assert.deepEqual(await shown(), ['shown-revision', 'shown-revision'], 'both halves name the revision on screen');

  // THE SNAPSHOT IS THE RENDERER'S TO ASSEMBLE. Its own reference vocabulary goes
  // through its own builder — and the resource it names is the one on screen.
  const before = await page.evaluate(() => window.cadHarness.captures.length);
  await page.evaluate(() => window.cadHarness.capture());
  await page.waitForFunction(count => window.cadHarness.captures.length > count, before);
  assert.deepEqual(await page.evaluate(() => {
    const context = window.cadHarness.captures.at(-1);
    return [context.type, context.references.map(reference => reference.resource.revision)];
  }), ['image/png', ['shown-revision']]);
  await pane.locator('[data-harness-shown-revision]').click();

  // A PRESS ON THE MODEL is the renderer's to hear: it puts down what it was
  // showing about something else before the viewport sees the press at all.
  assert.equal(await pane.locator('[data-harness-put-down]').innerText(), '');
  await page.mouse.click(middle.x, middle.y);
  await page.waitForFunction(() => document.querySelector('[data-harness-put-down]')?.textContent === 'put down @idle');
  // And the frame still takes focus on that same press, as it always did.
  assert.equal(await page.evaluate(() => document.activeElement?.dataset?.slot), 'cad-file-view');

  // Quick Edit is always there: ONE row at rest, the bar at the view's bottom on the strip's centre line, 16px up, a
  // chat's input. A pick brings its attachments' row above the note: the bar grows upward, the note's box where it
  // was. The note grows upward as it is written to four lines, then scrolls, its scrollbar at the bar's inner right
  // edge and the buttons clear of the text and the thumb. Preview puts it away, so it never meets the playbar.
  const quickEdit = pane.getByRole('region', { name: 'Quick Edit', exact: true });
  const noteBox = pane.locator('[data-quick-edit-note-box]');
  await quickEdit.waitFor();
  const rest = await quickEdit.boundingBox(), restNote = await noteBox.boundingBox();
  const stripBox = await pane.getByRole('group', { name: 'Interaction tools' }).boundingBox();
  assert.ok(Math.abs(rest.x + rest.width / 2 - (stripBox.x + stripBox.width / 2)) <= 1 && Math.abs(frameBox.y + frameBox.height - 16 - rest.y - rest.height) <= 1,
    `Quick Edit is the bar on the strip's line, 16px off the bottom: ${JSON.stringify([rest, stripBox, frameBox])}`);
  assert.ok(rest.width <= 560 && rest.height <= 44 && await pane.locator('[data-quick-edit-context]').count() === 0, `nothing picked: one row: ${JSON.stringify(rest)}`);
  await canvasElement.click({ button: 'right', position: { x: 300, y: 200 } });
  await page.getByRole('menuitem', { name: 'Note the press', exact: true }).click();
  await pane.locator('[data-quick-edit-context]').waitFor();
  const picked = await quickEdit.boundingBox(), pickedNote = await noteBox.boundingBox();
  assert.ok(picked.height >= rest.height + 20 && Math.abs(picked.y + picked.height - rest.y - rest.height) <= 0.5
    && ['x', 'y', 'width', 'height'].every(key => Math.abs(pickedNote[key] - restNote[key]) <= 0.5),
    `the attachments' row above, the bar's bottom and the note's box unmoved: ${JSON.stringify({ rest, picked, restNote, pickedNote })}`);
  const stackTop = await pane.locator('[data-cad-tool-groups]').boundingBox();
  assert.ok(stackTop.y + stackTop.height <= picked.y + 0.5, 'the tool stack stops clear of the two-row bar');
  const note = quickEdit.getByRole('textbox', { name: 'Describe your changes', exact: true });
  await note.click();
  await page.keyboard.type('One line.');
  for (const line of ['Two.', 'Three.']) { await page.keyboard.press('Shift+Enter'); await page.keyboard.type(line); }
  const grown = await quickEdit.boundingBox();
  assert.ok(grown.height >= picked.height + 39 && Math.abs(grown.y + grown.height - picked.y - picked.height) <= 1,
    `three lines, grown upward by two: ${picked.height} -> ${grown.height}`);
  assert.equal(await note.evaluate(element => element.innerText.split('\n').filter(Boolean).length), 3, 'real new lines');
  for (const line of ['Four.', 'Five.', 'Six, and a line long enough to wrap the note at the bar\'s width, past its buttons.']) {
    await page.keyboard.press('Shift+Enter'); await page.keyboard.type(line);
  }
  await pane.locator('[data-quick-edit-note-box] [data-slot="scroll-area-scrollbar"]').waitFor();
  const scrolled = await quickEdit.evaluate(bar => {
    const box = bar.getBoundingClientRect(), style = getComputedStyle(bar);
    const inner = box.right - parseFloat(style.borderRightWidth) - parseFloat(style.paddingRight);
    const field = bar.querySelector('[data-quick-edit-note]'), view = bar.querySelector('[data-quick-edit-note-box]').getBoundingClientRect();
    const fieldBox = field.getBoundingClientRect(), textRight = fieldBox.right - parseFloat(getComputedStyle(field).paddingRight);
    const scrollbar = bar.querySelector('[data-quick-edit-note-box] [data-slot="scroll-area-scrollbar"]').getBoundingClientRect();
    const buttons = [...bar.querySelectorAll('[data-quick-edit-action]')].map(button => button.getBoundingClientRect());
    const overlaps = (a, b) => a.left < b.right - 0.5 && a.right > b.left + 0.5 && a.top < b.bottom - 0.5 && a.bottom > b.top + 0.5;
    const text = { left: fieldBox.left, right: textRight, top: view.top, bottom: view.bottom };
    return { noteHeight: Math.round(view.height), scrollbarAtEdge: Math.abs(scrollbar.right - inner) <= 1, textClear: textRight <= scrollbar.left + 0.5,
      buttonsClear: buttons.length > 0 && buttons.every(button => !overlaps(button, text) && !overlaps(button, scrollbar)) };
  });
  assert.deepEqual(scrolled, { noteHeight: 92, scrollbarAtEdge: true, textClear: true, buttonsClear: true },
    'a scrolling note: four lines, its scrollbar at the bar\'s inner right edge, no button over the text or the scrollbar');
  // Preview: the playbar alone at the bottom; Quick Edit put away with the tools, its note kept.
  await pane.getByRole('button', { name: 'Preview', exact: true }).click();
  await pane.locator('[data-preview-bar]').waitFor();
  assert.equal(await quickEdit.isVisible(), false, 'Quick Edit is away in Preview: nothing of it meets the playbar');
  // Preview's bar goes while the pointer rests (`usePreviewIdle`): pressed as a person presses it, the bar brought back
  // first (`harness/preview.mjs`), else the press can land on the view under a bar gone already.
  await pressInPreview(page, pane, pane.getByRole('button', { name: 'Exit preview', exact: true }));
  await quickEdit.waitFor();
  assert.match(await note.innerText(), /^One line\./, 'its note kept');
  assert.deepEqual(errors, []);
});

// Nothing moves with the panel, the model included (`docs/viewer-ux.md`): the alert card, the loading step, the strip and
// Quick Edit are centred on the whole view with the panel open, as wide as it goes, and shut; the card over the panel
// where they meet; and the camera where it was as the panel opens and shuts.
test('an alert the model survives, the loading step, the strip and Quick Edit are centred on the whole view with the panel open and shut, and the model does not move', async (t) => {
  const origin = await serve(t);
  const { page, errors } = await newPage(t);
  await page.addInitScript(() => { window.Worker = undefined; });
  // A view wide enough for the panel to start open (`sidebars.js`).
  await page.setViewportSize({ width: 1200, height: 600 });
  await page.goto(`${origin}/?file=panel.harness`);
  await page.addStyleTag({ content: '#root > div { width: 1100px !important; }' });
  const pane = page.getByTestId('one');
  // The tree is the view's panel's, docked at the view's left.
  const harnessTab = pane.locator('[data-flat-panel]').getByRole('tab', { name: 'Harness tree', exact: true });
  await pane.locator('[data-flat-panel] [role=tab], [data-flat-panel] [data-flat-panel-heading]').first().waitFor();
  if (await harnessTab.count()) await harnessTab.click();
  const tree = pane.locator('aside[data-flat-panel]');
  // A failed update keeps the model, and with it the tools and the panel: the card stands over the view.
  await pane.locator('[data-harness-stage="failed"]').click();
  const card = pane.getByRole('alert');
  await card.waitFor();
  const view = await pane.locator('[data-cad-surface]').boundingBox();
  const centre = view.x + view.width / 2;
  const middle = box => box.x + box.width / 2;
  const camera = () => page.evaluate(() => { const camera = window.__cadCamera(); return camera && [...camera.position, ...(camera.target || []), camera.zoom].map(value => Math.round(value * 1e6) / 1e6); });
  const fitted = await camera();
  // At the panel's own width, made as wide as it goes, and shut: nothing over the view moves, nor the model.
  for (const step of ['open', 'widest', 'shut']) {
    if (step === 'widest') await pane.getByRole('separator', { name: 'Resize panel', exact: true }).press('End');
    if (step === 'shut') await pane.getByRole('button', { name: 'Hide panel', exact: true }).click();
    await settle(page);
    const [panel, over] = [await tree.boundingBox(), await card.boundingBox()];
    const [strip, bar] = [await pane.getByRole('group', { name: 'Interaction tools' }).boundingBox(), await pane.locator('[data-quick-edit-box]').boundingBox()];
    for (const [what, box] of [['the card', over], ['the strip', strip], ['Quick Edit', bar]]) {
      assert.ok(Math.abs(middle(box) - centre) <= 1, `${step}: ${what} on the whole view's centre: ${JSON.stringify({ box, view, panel })}`);
    }
    assert.deepEqual(await camera(), fitted, `${step}: the model where it was`);
    if (step === 'shut') { assert.equal(panel, null, 'shut, no panel'); continue; }
    assert.ok(panel && panel.width > 0 && panel.x + panel.width > view.x, `${step}: the panel is docked open: ${JSON.stringify(panel)}`);
    // Drawn where it stands, over the panel too where they meet.
    const points = [{ x: over.x + over.width / 2, y: over.y + over.height / 2 }, { x: Math.min(over.x + over.width - 2, Math.max(over.x + 2, panel.x + panel.width - 8)), y: over.y + over.height / 2 }];
    for (const point of points) {
      const drawn = await page.evaluate(({ x, y }) => Boolean(document.elementFromPoint(x, y)?.closest('[role="alert"]')), point);
      assert.ok(drawn, `${step}: the card is drawn at ${JSON.stringify(point)}`);
    }
  }
  // The file loading again, the panel docked open: the step stands on the whole view's centre.
  await pane.getByRole('button', { name: 'Show panel', exact: true }).click();
  await pane.locator('[data-harness-stage="finding"]').click();
  const step = pane.locator('[data-loading-step]').first();
  await step.waitFor();
  await settle(page);
  const [panel, loading] = [await tree.boundingBox(), await step.boundingBox()];
  assert.ok(panel && panel.width > 0, `the panel is docked open while the file loads: ${JSON.stringify(panel)}`);
  assert.ok(Math.abs(loading.x + loading.width / 2 - centre) <= 1, `the loading step on the whole view's centre: ${JSON.stringify({ loading, view, panel })}`);
  // Opening, the cover over the picture stands under the open panel, on every frame through to the model: the panel is
  // drawn where it stands, never hidden by the cover (the cover made hit-testable, so the point says what is on top).
  await pane.locator('[data-harness-stage="idle"]').click();
  await settle(page);
  await page.addStyleTag({ content: '.cad-loading-overlay { pointer-events: auto !important; }' });
  const point = { x: panel.x + panel.width / 2, y: panel.y + panel.height * 0.75 };
  await page.evaluate(point => {
    const frames = window.__panelFrames = [];
    const sample = () => {
      if (!window.__panelFrames) return;
      const covered = Boolean(document.querySelector('.cad-loading-overlay'));
      frames.push({ covered, panel: Boolean(document.elementFromPoint(point.x, point.y)?.closest('aside[data-flat-panel]')) });
      requestAnimationFrame(sample);
    };
    requestAnimationFrame(sample);
  }, point);
  // Pressed by event: the cover, hit-testable now, would take a pointer's press.
  await pane.locator('[data-harness-stage="opening"]').dispatchEvent('click');
  await pane.locator('.cad-loading-overlay').waitFor();
  await settle(page);
  await pane.locator('[data-harness-stage="idle"]').dispatchEvent('click');
  await pane.locator('.cad-loading-overlay').waitFor({ state: 'detached' });
  await settle(page);
  const frames = await page.evaluate(() => { const frames = window.__panelFrames; window.__panelFrames = null; return frames; });
  assert.ok(frames.some(frame => frame.covered), 'the cover was up on some frames');
  const hidden = frames.filter(frame => !frame.panel);
  assert.equal(hidden.length, 0, `the panel drawn on every frame (${hidden.length} of ${frames.length} not, the cover up on ${frames.filter(frame => frame.covered).length})`);
  assert.deepEqual(errors, []);
});

// The one panel (`sidebars.js`): it stands over the picture's left edge, the picture keeping the whole view; where open
// it would leave under 640px of the view clear (856px of view, with its 216px) it starts collapsed (never written).
test('the panel stands over the picture, and starts collapsed where under 640px of the view would stay clear, without writing it', async (t) => {
  const origin = await serve(t);
  const page = await browser.newPage({ viewport: { width: 1400, height: 640 } });
  t.after(() => page.close());
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(`${origin}/?file=panel.harness&store=session`);
  const pane = page.getByTestId('one');
  await pane.getByRole('group', { name: 'Interaction tools' }).waitFor();
  const width = async value => {
    await page.locator('#root > div').first().evaluate((element, value) => element.style.setProperty('width', `${value}px`, 'important'), value);
    await settle(page);
    await settle(page);
  };
  const surface = pane.locator('[data-cad-surface]');
  const mode = () => surface.getAttribute('data-sidebar');
  const waitMode = value => page.waitForFunction(value => document.querySelector('[data-testid="one"] [data-cad-surface]')?.getAttribute('data-sidebar') === value, value);
  const kept = () => page.evaluate(() => sessionStorage.getItem('text-to-cad:tab:harness') || '');
  // The strip is centred on the whole view, whatever the panel does, and stands over the panel where they meet: what is
  // drawn at its centre is the strip, not the panel.
  const centredOnArea = () => page.evaluate(() => {
    const pane = document.querySelector('[data-testid="one"]');
    const view = pane.querySelector('[data-cad-surface]').getBoundingClientRect();
    const strip = pane.querySelector('[aria-label="Interaction tools"]').getBoundingClientRect();
    const on = document.elementFromPoint(strip.left + 6, strip.top + strip.height / 2);
    return Math.abs(strip.left + strip.width / 2 - (view.left + view.width / 2)) <= 1 && Boolean(on?.closest('[aria-label="Interaction tools"]'));
  });
  // The open panel stands over the stage's left edge, the stage the whole view; there is one.
  const overStage = () => page.evaluate(() => {
    const pane = document.querySelector('[data-testid="one"]');
    const view = pane.querySelector('[data-cad-surface]').getBoundingClientRect();
    const stage = pane.querySelector('[data-cad-canvas]').getBoundingClientRect();
    const open = [...pane.querySelectorAll('aside[data-panel-surface]:not([hidden])')];
    return Math.abs(stage.width - view.width) <= 1 && open.length === 1
      && open.every(aside => { const box = aside.getBoundingClientRect(); return box.left <= stage.left + 1 && box.right > stage.left + 100; });
  });
  // The panel's drawn width: one number at every view width, never the view's share.
  const drawnWidth = () => pane.locator('aside[data-flat-panel]').evaluate(aside => Math.round(aside.getBoundingClientRect().width));
  await width(1300);
  await waitMode('open');
  assert.ok(await centredOnArea(), 'open: the strip on the view\'s centre line');
  assert.ok(await overStage());
  assert.equal(await drawnWidth(), 216);
  // Down to 856px it still starts open: 640px of the view stay clear beside the 216px panel.
  await width(856);
  await waitMode('open');
  assert.ok(await overStage());
  assert.equal(await drawnWidth(), 216, 'a narrower view never narrows the panel');
  // Below it collapses on its own, unwritten, and wide again it opens on its own: with no choice on the file, it
  // follows the view across the line.
  await width(851);
  await waitMode('closed');
  assert.ok(!/"open":/.test(await kept()), 'what the width does is not kept');
  await width(1300);
  await waitMode('open');
  await width(700);
  await waitMode('closed');
  // Opened by the person in the narrow view: over the picture, and that choice holds (kept), narrower still or wide.
  await pane.locator('[data-navbar-panel="left"][aria-expanded="false"]').click();
  await waitMode('open');
  assert.ok(await overStage(), 'opened in a narrow view, over the picture');
  assert.equal(await drawnWidth(), 216, 'opened in a narrow view, at its one width');
  assert.ok(await centredOnArea(), 'the strip stays on the view\'s centre, over the panel');
  assert.ok(/"open":true/.test(await kept()), 'the choice is kept');
  await page.keyboard.press('Escape');
  assert.equal(await mode(), 'open');
  // Its grip's bounds are fixed whatever the view: 200px and 480px, in a 700px view too; the width is kept.
  const grip = pane.getByRole('separator', { name: 'Resize panel' });
  assert.deepEqual([await grip.getAttribute('aria-valuemin'), await grip.getAttribute('aria-valuemax')], ['200', '480']);
  await grip.press('Home');
  await page.waitForFunction(() => Math.round(document.querySelector('[data-testid="one"] aside[data-flat-panel]').getBoundingClientRect().width) === 200);
  await grip.press('End');
  await page.waitForFunction(() => Math.round(document.querySelector('[data-testid="one"] aside[data-flat-panel]').getBoundingClientRect().width) === 480);
  await width(1300);
  assert.equal(await mode(), 'open');
  // A person's close is kept, and holds as the view widens; reopened, at the width it had.
  await pane.locator('[data-navbar-panel="left"]').click();
  assert.equal(await mode(), 'closed');
  assert.ok(/"open":false/.test(await kept()));
  await width(1400);
  assert.equal(await mode(), 'closed', 'closed by the person, a wide view leaves it closed');
  await pane.locator('[data-navbar-panel="left"]').click();
  await waitMode('open');
  assert.equal(await drawnWidth(), 480, 'reopened at the width it was dragged to');
  await pane.getByRole('separator', { name: 'Resize panel' }).press('Home');
  await grip.press('ArrowRight');
  await page.waitForFunction(() => Math.round(document.querySelector('[data-testid="one"] aside[data-flat-panel]').getBoundingClientRect().width) === 216);
  await pane.locator('[data-navbar-panel="left"]').click();
  assert.equal(await mode(), 'closed');
  // A mouse resting on the toggle peeks it: over the view, the canvas the size it was and the camera where it was;
  // a click then pins it, and still nothing moves: the canvas keeps its size and the camera its place.
  const view = () => page.evaluate(() => {
    const pane = document.querySelector('[data-testid="one"]');
    const stage = pane.querySelector('[data-cad-canvas]').getBoundingClientRect(), canvas = pane.querySelector('canvas').getBoundingClientRect();
    const aside = pane.querySelector('aside[data-flat-panel]'), box = aside.hidden ? null : aside.getBoundingClientRect();
    // The camera to a millionth: a float's last digit may come out of a fresh read alone.
    const camera = window.__cadCamera(), round = value => Math.round(value * 1e6) / 1e6;
    return { stage: [stage.left, stage.width], canvas: [canvas.width, canvas.height],
      camera: camera && [...camera.position, ...(camera.target || []), camera.zoom, camera.aspect].map(round),
      over: Boolean(box && box.right > stage.left + 1 && document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2)?.closest('aside[data-flat-panel]')) };
  });
  await page.mouse.move(700, 400);
  await settle(page);
  const before = await view();
  await pane.locator('[data-navbar-panel="left"]').hover();
  await pane.locator('aside[data-panel-peek]').waitFor();
  await settle(page);
  await settle(page);
  const peeked = await view();
  assert.deepEqual([peeked.stage, peeked.canvas, peeked.camera, peeked.over, await mode()], [before.stage, before.canvas, before.camera, true, 'closed'],
    `a peek moves nothing: ${JSON.stringify({ before, peeked })}`);
  assert.ok(!/"open":true/.test(await kept()), 'a peek is kept nowhere');
  await pane.locator('[data-navbar-panel="left"]').click();
  await waitMode('open');
  await settle(page);
  await settle(page);
  const pinned = await view();
  assert.deepEqual([pinned.stage, pinned.canvas, pinned.camera, pinned.over], [before.stage, before.canvas, before.camera, true],
    `pinned, nothing moves: ${JSON.stringify({ before, pinned })}`);
  assert.ok(/"open":true/.test(await kept()));
  assert.deepEqual(errors, []);
});

// The strip and Quick Edit's bar are centred on the whole view, always: no panel moves or narrows them, and where they
// meet the panel they stand over it, and take the press. The panel's tab scrolls as one.
test('the strip and Quick Edit stay centred on the view at 1440, 867 and 620 with the panel open, over it where they meet; the panel is one scroller', async (t) => {
  const origin = await serve(t);
  const page = await browser.newPage({ viewport: { width: 1500, height: 900 } });
  t.after(() => page.close());
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(`${origin}/?file=panel.harness`);
  const pane = page.getByTestId('one');
  await pane.getByRole('group', { name: 'Interaction tools' }).waitFor();
  await pane.locator('[data-quick-edit-box]').waitFor();
  const read = () => page.evaluate(() => {
    const pane = document.querySelector('[data-testid="one"]');
    const view = pane.querySelector('[data-cad-surface]').getBoundingClientRect();
    const strip = pane.querySelector('[aria-label="Interaction tools"]').getBoundingClientRect();
    const bar = pane.querySelector('[data-quick-edit-box]').getBoundingClientRect();
    const panels = [...pane.querySelectorAll('aside[data-flat-panel]')].filter(aside => !aside.hidden).map(aside => aside.getBoundingClientRect());
    // Where the bar or the strip meets a panel, a press there reaches the bar or the strip.
    const meets = (box, selector) => panels.filter(panel => panel.left < box.right && panel.right > box.left).every(panel => {
      const x = Math.max(box.left, panel.left) + 4, y = box.top + box.height / 2;
      return Boolean(document.elementFromPoint(x, y)?.closest(selector));
    });
    const pinned = panels.length ? Math.max(...panels.map(panel => panel.right)) - view.left : 0;
    return { view: view.left + view.width / 2, left: view.left, width: view.width, pinned, strip: strip.left + strip.width / 2, bar: bar.left + bar.width / 2, barWidth: bar.width,
      panels: panels.length, stripOver: meets(strip, '[aria-label="Interaction tools"]'), barOver: meets(bar, '[data-quick-edit-box]'),
      overlap: panels.some(panel => panel.left < bar.right && panel.right > bar.left) };
  });
  for (const width of [1440, 867, 620]) {
    await page.locator('#root > div').first().evaluate((element, width) => element.style.setProperty('width', `${width}px`, 'important'), width);
    await settle(page); await settle(page);
    // The panel open (a view that would leave the model under 640px starts it collapsed).
    const shut = pane.locator('[data-navbar-panel="left"][aria-expanded="false"]');
    if (await shut.count()) await shut.click();
    await settle(page);
    const at = await read();
    assert.ok(Math.abs(at.strip - at.view) <= 1, `${width}: the strip on the view's centre: ${JSON.stringify(at)}`);
    // Quick Edit on the view's centre too, 560px at most, 16px in from each side: over the panel where they meet.
    assert.ok(Math.abs(at.bar - at.view) <= 1 && Math.abs(at.barWidth - Math.min(560, at.width - 32)) <= 1, `${width}: Quick Edit on the view's centre: ${JSON.stringify(at)}`);
    assert.ok(at.panels > 0 && at.stripOver && at.barOver, `${width}: the strip and Quick Edit over the panel where they meet: ${JSON.stringify(at)}`);
    if (width === 620) assert.ok(at.overlap, 'at 620 the bar meets the panel, and stands over it');
  }
  // The panel: one scroller for its tabs; nothing in a tab scrolls on its own.
  await page.locator('#root > div').first().evaluate(element => element.style.setProperty('width', '1440px', 'important'));
  await page.setViewportSize({ width: 1500, height: 900 });
  await settle(page);
  const scrollers = await pane.locator('aside[data-flat-panel]').evaluate(aside => [...aside.querySelectorAll('*')]
    .filter(element => /(auto|scroll)/.test(getComputedStyle(element).overflowY) && !element.closest('[data-flat-panel-tabs]')).map(element => element.getAttribute('data-slot') || element.tagName));
  assert.deepEqual(scrollers, ['scroll-area-viewport'], `one scroller, the panel's: ${scrollers}`);
  assert.deepEqual(errors, []);
});

// Copy Prompt, Quick Edit's one action where the host takes no message (the web's), is the copy glyph alone, primary:
// 28px on a desktop, 36px on a phone, its name and its tooltip "Copy Prompt". Words beside it took a third of the note's
// row and stood between the text and the note's scrollbar.
test('Copy Prompt is the copy glyph alone, primary, named and hinted "Copy Prompt", at the 560px bar and a phone\'s', async (t) => {
  const origin = await serve(t);
  const page = await browser.newPage({ viewport: { width: 1500, height: 900 } });
  t.after(() => page.close());
  page.setDefaultTimeout(15000);
  await page.addInitScript(() => { window.__cadPromptDestination = 'clipboard'; });
  await page.goto(`${origin}/?file=panel.harness`);
  const pane = page.getByTestId('one');
  await pane.getByRole('group', { name: 'Interaction tools' }).waitFor();
  const bar = pane.locator('[data-quick-edit-box]');
  await bar.waitFor();
  await bar.getByRole('textbox', { name: 'Describe your changes', exact: true }).fill('Round the edge.');
  const read = () => bar.evaluate(element => {
    const buttons = [...element.querySelectorAll('[data-quick-edit-action]')];
    const copy = buttons[0], box = copy.getBoundingClientRect();
    return { actions: buttons.length, bar: Math.round(element.getBoundingClientRect().width), size: [Math.round(box.width), Math.round(box.height)],
      name: copy.getAttribute('aria-label'), variant: copy.dataset.variant, words: copy.textContent.trim(), glyph: Boolean(copy.querySelector('svg')) };
  });
  // 560px on a desktop; a phone's (432px) the window's full width less 8px a side, uncapped.
  for (const [width, barWidth, size] of [[1440, 560, 28], [432, 416, 36]]) {
    await page.locator('#root > div').first().evaluate((element, width) => element.style.setProperty('width', `${width}px`, 'important'), width);
    await settle(page);
    // The button's size eases (the primitive's `transition-all`): read it once it has.
    await bar.evaluate(element => Promise.all(element.getAnimations({ subtree: true }).map(animation => animation.finished)));
    assert.deepEqual(await read(), { actions: 1, bar: barWidth, size: [size, size], name: 'Copy Prompt', variant: 'default', words: '', glyph: true }, `${width}: the glyph alone`);
  }
  await page.locator('#root > div').first().evaluate(element => element.style.setProperty('width', '1440px', 'important'));
  await settle(page);
  await bar.locator('[data-quick-edit-action="copy"]').hover();
  assert.match(await page.getByRole('tooltip').first().innerText(), /^Copy Prompt$/);
});

// The panel is budgeted for three tabs: the widest three a model can have (Model, Params and Motion) and the search's icon
// fit the 216px panel in English, with no fade. A fourth (the qdd actuator's Joints) makes the row scroll sideways, every
// tab in it and none behind a ⋯ (`FlatPanel.jsx`'s `TabStrip`): an edge fades only while there are tabs past it, a
// mouse's wheel, a finger's swipe and the keyboard scroll it, and the open tab is scrolled whole into view with its focus
// ring uncut; at the grip's 200px the same. Measured as drawn: nothing in the row overlapping, cut or past the panel.
test('three tabs and the search fit the 216px panel with no fade; four scroll sideways under a fade by wheel, swipe and keys, at 216px and 200px; a phone\'s sheet draws the same tabs and rows', async (t) => {
  const origin = await serve(t);
  const { page, errors } = await newPage(t);
  await page.goto(`${origin}/?file=panel-qdd-three.harness`);
  const pane = page.getByTestId('one');
  await pane.locator('[data-flat-panel-tab="animation"]').waitFor();
  const head = () => pane.locator('aside[data-flat-panel]').evaluate(aside => {
    const box = aside.getBoundingClientRect(), row = aside.querySelector('[data-flat-panel-head]');
    const strip = row.querySelector('[data-flat-panel-tab-row]');
    const shown = [strip, row.querySelector('[data-flat-panel-search-open]')].filter(Boolean).map(node => node.getBoundingClientRect());
    const tabs = [...row.querySelectorAll('[role=tab]')];
    return { width: Math.round(box.width), tabs: tabs.map(tab => tab.getAttribute('data-flat-panel-tab')),
      names: tabs.map(tab => tab.querySelector('[data-flat-panel-tab-name]').textContent),
      more: Boolean(row.querySelector('[data-flat-panel-more]')), search: Boolean(row.querySelector('[data-flat-panel-search-open]')),
      fades: [strip.hasAttribute('data-fade-start'), strip.hasAttribute('data-fade-end')],
      apart: shown.every((rect, at) => at === 0 || shown[at - 1].right <= rect.left + 0.5),
      inside: shown.every(rect => rect.left >= box.left - 0.5 && rect.right <= box.left + aside.clientWidth + 0.5),
      whole: tabs.every(tab => tab.scrollWidth <= tab.clientWidth + 0.5) };
  });
  assert.deepEqual(await head(), { width: 216, tabs: ['tree', 'parameters', 'animation'], names: ['Model', 'Params', 'Motion'],
    more: false, search: true, fades: [false, false], apart: true, inside: true, whole: true });
  // Four tabs: every one in the row, in order, the row scrolling under its fades.
  await page.goto(`${origin}/?file=panel-qdd.harness`);
  await pane.locator('[data-flat-panel-tab="tree"]').waitFor();
  await page.waitForFunction(() => document.querySelector('[data-testid="one"] [data-flat-panel-tab-row]')?.hasAttribute('data-fade-end'));
  const order = ['tree', 'parameters', 'position', 'animation'];
  // The strip as drawn: its scroll, its fades and its mask, and each tab's place in what it shows.
  const strip = () => pane.locator('[data-flat-panel-tab-row]').evaluate(root => {
    const viewport = root.querySelector('[data-slot="scroll-area-viewport"]'), box = viewport.getBoundingClientRect();
    const tab = id => { const rect = root.querySelector(`[data-flat-panel-tab="${id}"]`).getBoundingClientRect(); return { left: rect.left - box.left, right: rect.right - box.left }; };
    return { scroll: viewport.scrollLeft, room: viewport.scrollWidth - viewport.clientWidth, width: viewport.clientWidth,
      fades: [root.hasAttribute('data-fade-start'), root.hasAttribute('data-fade-end')], mask: getComputedStyle(viewport).maskImage,
      open: root.querySelector('[aria-selected="true"]').getAttribute('data-flat-panel-tab'), focused: document.activeElement?.getAttribute('data-flat-panel-tab') ?? null,
      ring: document.activeElement?.matches?.(':focus-visible') ?? false, tabs: Object.fromEntries(['tree', 'animation'].map(id => [id, tab(id)])) };
  });
  const scrolled = (predicate, arg) => page.waitForFunction(([source, value]) => {
    const viewport = document.querySelector('[data-testid="one"] [data-flat-panel-tab-row] [data-slot="scroll-area-viewport"]');
    return new Function('viewport', 'value', `return (${source})(viewport, value)`)(viewport, value);
  }, [predicate.toString(), arg]);
  const scrolls = async width => {
    const now = await head();
    assert.deepEqual([now.width, now.tabs, now.more, now.search, now.apart, now.inside, now.whole], [width, order, false, true, true, true, true],
      `at ${width}px: ${JSON.stringify(now)}`);
    assert.equal(await page.locator('[data-flat-panel-more], [data-flat-panel-more-menu]').count(), 0, 'no ⋯ and no menu of tabs');
    // At its start, the first tab open: more past the right edge alone, and only that edge fades.
    await pane.locator('[data-flat-panel-tab="tree"]').click();
    await scrolled(viewport => viewport.scrollLeft === 0);
    let at = await strip();
    assert.ok(at.room > 0, `the four tabs overflow at ${width}px: ${JSON.stringify(at)}`);
    assert.deepEqual([at.fades, /linear-gradient/.test(at.mask), /(transparent|rgba\(0, 0, 0, 0\))\)$/.test(at.mask), /^linear-gradient\(to right, rgb\(0, 0, 0\)/.test(at.mask)], [[false, true], true, true, true], JSON.stringify(at));
    // A mouse's wheel (up and down) scrolls it sideways, to its end: then only the left edge fades.
    const rect = await pane.locator('[data-flat-panel-tab-row]').boundingBox();
    await page.mouse.move(rect.x + rect.width / 2, rect.y + rect.height / 2);
    await page.mouse.wheel(0, 30);
    await scrolled(viewport => viewport.scrollLeft > 0);
    assert.deepEqual((await strip()).fades, [true, true], 'part way: both edges fade');
    await page.mouse.wheel(0, 1000);
    await scrolled(viewport => viewport.scrollLeft >= viewport.scrollWidth - viewport.clientWidth - 0.5);
    await page.waitForFunction(() => !document.querySelector('[data-testid="one"] [data-flat-panel-tab-row]').hasAttribute('data-fade-end'));
    at = await strip();
    assert.deepEqual([at.fades, /^linear-gradient\(to right, (transparent|rgba\(0, 0, 0, 0\)),/.test(at.mask)], [[true, false], true], JSON.stringify(at));
    // A finger's swipe to the right scrolls it back to its start: no fade. (The browser's own touch input, step by step.)
    const touch = await page.context().newCDPSession(page);
    await touch.send('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 1 });
    const y = Math.round(rect.y + rect.height / 2);
    await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: Math.round(rect.x + 16), y }] });
    for (let step = 1; step <= 12; step += 1) {
      await touch.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: Math.round(rect.x + 16 + step * 10), y }] });
    }
    await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    await scrolled(viewport => viewport.scrollLeft === 0);
    await touch.send('Emulation.setTouchEmulationEnabled', { enabled: false });
    await page.waitForFunction(() => !document.querySelector('[data-testid="one"] [data-flat-panel-tab-row]').hasAttribute('data-fade-start'));
    assert.deepEqual((await strip()).fades, [false, true], 'swiped back to its start');
    await touch.detach();
    // The keyboard: ← from the first tab opens the last, scrolled whole into view with its focus ring uncut.
    await pane.locator('[data-flat-panel-tab="tree"]').focus();
    await page.keyboard.press('ArrowLeft');
    await page.waitForFunction(() => document.activeElement?.getAttribute('data-flat-panel-tab') === 'animation');
    await scrolled(viewport => viewport.scrollLeft >= viewport.scrollWidth - viewport.clientWidth - 0.5);
    at = await strip();
    assert.deepEqual([at.open, at.focused, at.ring, at.tabs.animation.left >= 2, at.tabs.animation.right + 2 <= at.width + 0.5, at.fades], ['animation', 'animation', true, true, true, [true, false]],
      `the last tab whole and its ring inside the strip: ${JSON.stringify(at)}`);
    // → wraps to the first, the row back at its start, its ring uncut on the left.
    await page.keyboard.press('ArrowRight');
    await page.waitForFunction(() => document.activeElement?.getAttribute('data-flat-panel-tab') === 'tree');
    await scrolled(viewport => viewport.scrollLeft === 0);
    at = await strip();
    assert.deepEqual([at.open, at.ring, at.tabs.tree.left >= 2, at.fades], ['tree', true, true, [false, true]], JSON.stringify(at));
  };
  await scrolls(216);
  // A tab past the right edge, pressed, scrolls whole into view clear of the fade.
  await pane.locator('[data-flat-panel-tab="position"]').click();
  await page.waitForFunction(() => {
    const root = document.querySelector('[data-testid="one"] [data-flat-panel-tab-row]'), viewport = root.querySelector('[data-slot="scroll-area-viewport"]');
    const box = viewport.getBoundingClientRect(), tab = root.querySelector('[data-flat-panel-tab="position"]').getBoundingClientRect();
    return tab.left >= box.left - 0.5 && tab.right <= box.right - (root.hasAttribute('data-fade-end') ? 24 : 0) + 0.5;
  });
  await pane.getByRole('separator', { name: 'Resize panel' }).press('Home');
  await page.waitForFunction(() => Math.round(document.querySelector('[data-testid="one"] aside[data-flat-panel]').getBoundingClientRect().width) === 200);
  await scrolls(200);
  // Wide enough for every tab: no scroll and no fade.
  await pane.getByRole('separator', { name: 'Resize panel' }).press('End');
  await page.waitForFunction(() => {
    const root = document.querySelector('[data-testid="one"] [data-flat-panel-tab-row]');
    return !root.hasAttribute('data-fade-start') && !root.hasAttribute('data-fade-end') && getComputedStyle(root.querySelector('[data-slot="scroll-area-viewport"]')).maskImage === 'none';
  });
  // On a phone the panel is a sheet of the same components: a tree row's gap, glyph slot and actions (their gap, size
  // and inset) and a tab's padding are the desktop's, the row a finger's height (36px, its own) and a tab the phone's
  // control (36px) at its text (14px); the four tabs fit the sheet's head, with no ⋯.
  const geometry = () => page.evaluate(() => {
    const surface = [...document.querySelectorAll('[data-testid="one"] [data-panel-surface], [data-panel-sheet] [data-panel-surface]')].find(node => !node.hidden && node.getBoundingClientRect().width > 0);
    const row = surface.querySelector('[data-tree-row]'), actions = row.querySelector('[data-row-actions]'), [isolate, hide] = actions.querySelectorAll('button');
    const tab = surface.querySelector('[role=tab]');
    const size = node => { const r = node.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; };
    return { row: { gap: getComputedStyle(row).columnGap, glyph: size(row.querySelector('[data-tree-row-glyph]'))[0], actionsGap: getComputedStyle(actions).columnGap,
      between: Math.round(hide.getBoundingClientRect().left - isolate.getBoundingClientRect().right), button: size(isolate), inset: getComputedStyle(actions).paddingRight },
    height: Math.round(row.getBoundingClientRect().height), tab: [Math.round(tab.getBoundingClientRect().height), getComputedStyle(tab).paddingLeft, getComputedStyle(tab).fontSize],
    tabs: surface.querySelectorAll('[data-flat-panel-head] [role=tab]').length, more: Boolean(surface.querySelector('[data-flat-panel-more]')) };
  });
  await pane.locator('[data-flat-panel-tab="tree"]').click();
  const desktop = await geometry();
  await page.setViewportSize({ width: 375, height: 812 });
  await page.locator('#root > div').first().evaluate(element => element.style.setProperty('width', '375px', 'important'));
  await page.waitForFunction(() => document.querySelector('[data-testid="one"] [data-cad-tool-groups]')?.hasAttribute('data-mobile'));
  await pane.locator('[data-navbar-panel="left"]').click();
  await page.locator('[data-panel-sheet] [data-tree-row]').first().waitFor();
  await settle(page);
  const phone = await geometry();
  // The same components and the same rules, at a phone's scale (`docs/design-system.md`, "Two scales"): a tab the control
  // (36px) at 14px text (the desktop's 12px, 2px up as every text is), its padding the desktop's; a row's gaps, glyph and actions the desktop's.
  assert.deepEqual([phone.row, phone.tab], [desktop.row, [36, desktop.tab[1], '14px']], `the phone's rows and tabs are the desktop's at its scale: ${JSON.stringify({ desktop, phone })}`);
  assert.deepEqual([desktop.height, phone.height, desktop.row.between, desktop.tabs, desktop.more, phone.tabs, phone.more], [28, 36, 2, 4, false, 4, false]);
  assert.equal(await page.locator('[data-panel-sheet] [data-flat-panel-head] button:not([role=tab]):not([data-flat-panel-search-open])').count(), 0, 'the sheet\'s head is the tabs and the search alone: no Back');
  assert.deepEqual(errors, []);
});

// The corner's control and the display column under it (`ShellViewport.jsx`, `DisplayColumn.jsx`), as a page draws them:
// the axis balls and the view cube are one control's two looks, the cube drawn in the balls' box (their top and right
// insets, their height); the column a fixed gap under that box, right-aligned on the chrome's inset (8px), its bare
// buttons 2px apart; Style's menu opens to the button's left, its top on the button's, the chosen row's check at its right.
const inkBox = async (page, clip) => {
  const png = PNG.sync.read(await page.screenshot({ clip }));
  const pixel = (x, y) => { const at = (y * png.width + x) * 4; return [png.data[at], png.data[at + 1], png.data[at + 2]]; };
  let box = null;
  for (let y = 0; y < png.height; y += 1) {
    // Each row against the picture's own tone at its left end (its gradient runs top to bottom).
    const ground = pixel(0, y);
    for (let x = 0; x < png.width; x += 1) {
      const [r, g, b] = pixel(x, y);
      if (Math.abs(r - ground[0]) + Math.abs(g - ground[1]) + Math.abs(b - ground[2]) <= 60) continue;
      box = box ? { left: Math.min(box.left, x), top: Math.min(box.top, y), right: Math.max(box.right, x + 1), bottom: Math.max(box.bottom, y + 1) } : { left: x, top: y, right: x + 1, bottom: y + 1 };
    }
  }
  return box && { top: box.top, right: clip.width - box.right, width: box.right - box.left, height: box.bottom - box.top };
};
test('the corner: the view cube draws in the axis balls\' box, the display column at mid-right on the chrome\'s inset, Style\'s menu to its left, the check at the right', async (t) => {
  const origin = await serve(t);
  const drawn = {};
  for (const navigation of ['axes', 'cube']) {
    const { page, errors } = await newPage(t);
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.addInitScript(() => { window.Worker = undefined; });
    await page.goto(`${origin}/?file=panel.harness&grid=off&navigation=${navigation}`);
    await page.addStyleTag({ content: '#root > div { width: 1280px !important; height: 800px !important; }' });
    const pane = page.getByTestId('one');
    await pane.locator(navigation === 'cube' ? '[data-view-cube]' : '[data-nav-gizmo]').waitFor();
    await pane.locator('[data-view-column]').waitFor();
    await settle(page);
    const stage = await pane.locator('[data-cad-canvas]').boundingBox();
    // The corner's top-right 120 x 84, where the control draws (the column below it), read off the picture.
    const clip = { x: stage.x + stage.width - 120, y: stage.y, width: 120, height: 84 };
    const ink = await inkBox(page, clip);
    const column = await pane.locator('[data-view-column]').boundingBox();
    const buttons = await pane.locator('[data-view-column] button').evaluateAll(nodes => nodes.map(node => { const box = node.getBoundingClientRect(); return [box.top, box.height]; }));
    drawn[navigation] = { ink, column: { middle: column.y + column.height / 2 - stage.y - stage.height / 2, right: stage.x + stage.width - column.x - column.width }, buttons };
    assert.deepEqual(errors, []);
    if (navigation !== 'axes') continue;
    // Style's menu: left of its button, top-aligned, the check at the chosen row's right.
    const style = pane.locator('[data-view-column-item="display"]');
    await style.click();
    const menu = page.locator('[data-view-column-menu]');
    await menu.waitFor();
    await page.waitForFunction(() => !document.getAnimations().some(animation => animation.playState === 'running'));
    const [button, list] = [await style.boundingBox(), await menu.boundingBox()];
    assert.ok(list.x + list.width <= button.x - 4 && Math.abs(list.y - button.y) < 1, `the menu to the button's left, its top on the button's: ${JSON.stringify({ button, list })}`);
    const chosen = menu.locator('[role=menuitemradio][data-state=checked]');
    const [check, row] = [await chosen.locator('svg.lucide-check').boundingBox(), await chosen.boundingBox()];
    assert.ok(check.x > row.x + row.width / 2, `the check at the row's right: ${JSON.stringify({ check, row })}`);
  }
  const { axes, cube } = drawn;
  // The balls' box (about 60 x 66, 12px in from the top and the right), and the cube in it.
  assert.ok(Math.abs(axes.ink.top - 12) <= 1.5 && Math.abs(axes.ink.right - 12) <= 1.5, `the axis balls 12px in: ${JSON.stringify(axes)}`);
  assert.ok(Math.abs(cube.ink.top - axes.ink.top) <= 2 && Math.abs(cube.ink.right - axes.ink.right) <= 2 && Math.abs(cube.ink.height - axes.ink.height) <= 3
    && cube.ink.width <= axes.ink.width + 2, `the cube drawn in the balls' box: ${JSON.stringify({ axes: axes.ink, cube: cube.ink })}`);
  assert.deepEqual(cube.column, axes.column, 'the column is independent of the navigation style');
  assert.deepEqual(axes.column, { middle: 0, right: 8 }, 'centred on the viewport’s right edge');
  assert.deepEqual(axes.buttons.map(([, height]) => height), [28, 28]);
  assert.equal(axes.buttons[1][0] - axes.buttons[0][0], 30, 'the buttons 2px apart');
});
