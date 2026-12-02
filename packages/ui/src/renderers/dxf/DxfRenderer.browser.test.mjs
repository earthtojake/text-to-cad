import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { readFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { harnessBundle } from '../harness/bundle.mjs';
import { chromium } from 'playwright';
import { PNG } from 'pngjs';
import { APP_THEME_COLORS } from '@cad/core/lib/appTheme.js';

// The drawing under test is a COMMITTED payload: exactly what
// a DXF document's `drawing` answered for `__fixtures__/sample.dxf`, so this test
// needs neither Python nor ezdxf and cannot drift from the route by accident.
// `__fixtures__/README.md` says how to regenerate the pair.
const SAMPLE = JSON.parse(await readFile(new URL('./__fixtures__/sample.drawing.json', import.meta.url), 'utf8'));

// The fixture's own measurements, so an assertion can say WHICH edge it is reading.
const MODEL = { width: 100, height: 60 };
const DRAWINGS = { 'sample.dxf': SAMPLE };

// The harness renders its panes at a fixed CSS size; the spec draws them smaller, so a software
// GL (CI's SwiftShader) paints and a screenshot reads fewer pixels. A resize writes the variables.
const HARNESS_SIZE = '<style>#root > div { width: var(--harness-width, 800px) !important; height: var(--harness-height, 500px) !important; }</style>';

// One harness bundle, one server and one browser for the file; every test opens its own page.
let server, browser;
before(async () => {
  const { bundle } = await harnessBundle();
  const css = await readFile(new URL('../../../dist/styles.css', import.meta.url));
  const files = ['sample.dxf'];
  server = createServer((request, response) => {
    const url = new URL(request.url, 'http://test');
    const root = url.pathname.split('/')[1];
    if (url.pathname.endsWith('/api/v1/documents') && request.method === 'POST') {
      // A file opened by its path: its document's reads are under its kind, by an id (here its name).
      let body = '';
      request.on('data', chunk => { body += chunk; });
      request.on('end', () => {
        const file = String(JSON.parse(body || '{}').path || '').split('/').pop();
        response.statusCode = 201;
        response.setHeader('Content-Type', 'application/json');
        response.end(JSON.stringify({ id: file, kind: file.split('.').pop(), api: `/api/v1/documents/${file.split('.').pop()}/${file}` }));
      });
      return;
    }
    if (url.pathname === '/harness.js') { response.setHeader('Content-Type', 'text/javascript'); response.end(bundle); }
    else if (url.pathname === '/styles.css') { response.setHeader('Content-Type', 'text/css'); response.end(css); }
    else if (url.pathname.endsWith('/drawing')) {
      // Asked for under the document's id, which names the fixture.
      const drawing = DRAWINGS[url.pathname.split('/').at(-2)];
      response.setHeader('Content-Type', 'application/json');
      response.end(JSON.stringify(drawing));
    } else if (url.pathname.endsWith('/api/v1/documents') && request.method === 'GET') {
      response.setHeader('Content-Type', 'application/json');
      response.end(JSON.stringify({ documents: (files.map(file => (
        { kind: 'dxf', file: `/models/${file}`, url: `/${file}`, hash: `${root}-${file}`, bytes: 4096 }))).map(entry => ({ entry, revision: entry.hash })) }));
    } else if (url.pathname.endsWith('/api/v1/server')) {
      response.setHeader('Content-Type', 'application/json'); response.end(JSON.stringify({ backend: 'cadgen' }));
    } else { response.setHeader('Content-Type', 'text/html'); response.end(`<!doctype html><html><head><title>Host title</title><link rel="stylesheet" href="/styles.css">${HARNESS_SIZE}</head><body><div id="root"></div><script type="module" src="/harness.js"></script></body></html>`); }
  });
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve); });
  browser = await chromium.launch({ headless: true });
});
after(async () => {
  await browser?.close();
  if (server) await new Promise(resolve => server.close(resolve));
});

async function open(t, file) {
  const page = await browser.newPage({ viewport: { width: 800, height: 500 }, deviceScaleFactor: 1 });
  t.after(() => page.close());
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  // A clipboard host, like web: these tests drive and measure the drawing itself.
  await page.addInitScript(() => { window.Worker = undefined; window.__cadPromptDestination = 'clipboard'; });
  await page.goto(`http://127.0.0.1:${server.address().port}/?file=${file}`);
  return { page, errors, pane: page.getByTestId('one') };
}

const canvasOf = pane => pane.locator('[data-drawing-surface] canvas').first();
const settle = page => page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
const drawn = async (pane) => {
  await canvasOf(pane).waitFor();
  await pane.locator('[aria-busy="false"]').first().waitFor();
  await settle(pane.page());
};
/**
 * The frame ON SCREEN, not a re-render: what the person is actually looking at — once it has
 * come to rest (two screenshots alike) and, given the frame from before a change, once it
 * shows that change. Never the one frame that happened to follow the change.
 */
async function frame(pane, before = null) {
  let last = null;
  for (let attempt = 0; attempt < 60; attempt += 1) {
    await settle(pane.page());
    // The drawing alone: the tools that float over it (the strip, Quick Edit, the corner's zoom) are not its picture,
    // and neither is the hover tip, which shows by the pointer once it has rested a moment over an entity
    // (`HOVER_TIP_DELAY_MS`): a frame slow to come to rest after a wheel over the drawing caught it, its box
    // read as ink below the pointer. Quick Edit's bar is always there; its buttons ease every property (`transition-all`),
    // visibility too, so they are hidden with no transition, or a shot catches them still showing. The docked panel
    // floats over the drawing's left edge: not its picture either.
    const shot = await canvasOf(pane).screenshot({ style: '[data-cad-tool-groups], [data-viewport-top-right], [data-zoom-pill], [data-flat-panel-pill], [data-inspector-pill], [data-hover-tip], [data-quick-edit], aside[data-flat-panel] { visibility: hidden !important; } [data-quick-edit] * { transition: none !important; }' });
    if (last?.equals(shot) && !before?.shot.equals(shot)) return Object.assign(PNG.sync.read(shot), { shot });
    last = shot;
  }
  throw new Error(before ? 'the drawing never came to rest showing the change' : 'the drawing never came to rest');
}
const pixel = (image, x, y) => {
  const offset = (Math.round(y) * image.width + Math.round(x)) * 4;
  return [image.data[offset], image.data[offset + 1], image.data[offset + 2]];
};
const near = (left, right, tolerance = 12) =>
  Math.abs(left[0] - right[0]) + Math.abs(left[1] - right[1]) + Math.abs(left[2] - right[2]) <= tolerance;
/** The box around everything that is not the pane's own background. */
function inkBox(image) {
  const backdrop = pixel(image, 0, 0);
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity, painted = 0;
  for (let y = 0; y < image.height; y += 1) {
    for (let x = 0; x < image.width; x += 1) {
      if (near(pixel(image, x, y), backdrop)) continue;
      painted += 1;
      if (x < minX) minX = x;
      if (x > maxX) maxX = x;
      if (y < minY) minY = y;
      if (y > maxY) maxY = y;
    }
  }
  assert.ok(painted > 0, 'nothing was drawn on this canvas');
  return { minX, minY, maxX, maxY, width: maxX - minX, height: maxY - minY, painted,
    centreX: (minX + maxX) / 2, centreY: (minY + maxY) / 2, backdrop };
}
/** Contiguous runs of ink down one column: how thick the strokes crossing it are. */
function columnRuns(image, x) {
  const backdrop = pixel(image, 0, 0);
  const runs = [];
  let start = -1;
  for (let y = 0; y < image.height; y += 1) {
    const ink = !near(pixel(image, x, y), backdrop);
    if (ink && start < 0) start = y;
    if (!ink && start >= 0) { runs.push(y - start); start = -1; }
  }
  if (start >= 0) runs.push(image.height - start);
  return runs;
}
const countWhere = (image, predicate) => {
  let count = 0;
  for (let offset = 0; offset < image.data.length; offset += 4) {
    if (predicate(image.data[offset], image.data[offset + 1], image.data[offset + 2])) count += 1;
  }
  return count;
};
const reddish = (r, g, b) => r - g > 60 && r - b > 60;
/**
 * The extreme luminance of the default pen's ink. Every other pen in the fixture has a hue, and
 * so does its antialiased skirt; a neutral pixel off the backdrop is default-pen line-work. The
 * extreme is where a hairline covers its pixel most (a corner of the outline, where two meet),
 * wherever the fit puts the outline between pixels.
 */
function neutralExtreme(image, pick) {
  const backdrop = pixel(image, 0, 0);
  let best = null;
  for (let offset = 0; offset < image.data.length; offset += 4) {
    const value = [image.data[offset], image.data[offset + 1], image.data[offset + 2]];
    if (Math.max(...value) - Math.min(...value) > 6 || near(value, backdrop)) continue;
    const luminance = value[0] + value[1] + value[2];
    if (best === null || pick(luminance, best.luminance)) best = { value, luminance };
  }
  assert.ok(best, 'no default-pen ink on this canvas');
  return best.value;
}
const darkestInk = image => neutralExtreme(image, (next, best) => next < best);
const lightestInk = image => neutralExtreme(image, (next, best) => next > best);
const wheelAt = (page, box, point, deltaY) => page.mouse.move(box.x + point.x, box.y + point.y)
  .then(() => page.mouse.wheel(0, deltaY));
/** The wheel delta this renderer reads as `factor`: it zooms by exp(-deltaY * 0.0015). */
const deltaForFactor = factor => -Math.log(factor) / 0.0015;

// The room the view measures for its tool strip at the pane's top, which a fit keeps clear of.
// Both margins of a fit: every flat view's, 6% of the room's shorter side and at least 16px (`fitBoardBounds`).
const margins = (width, height) => 2 * Math.max(16, 0.06 * Math.min(width, height));
const stripRoom = page => page.evaluate(() => Number.parseFloat(getComputedStyle(document.querySelector('[data-slot="cad-file-view"]')).getPropertyValue('--cad-tools-bottom')) || 0);
// What an open docked panel (over the pane's left edge) covers of the pane, which a fit frames clear of
// (`lib/panelClearance.js`).
const covered = page => page.evaluate(() => {
  const canvas = document.querySelector('[data-testid="one"] [data-drawing-surface] canvas');
  const panel = canvas.closest('[data-slot=cad-file-view]').querySelector(':scope > aside[data-panel-overlay="docked"][data-open]:not([hidden])');
  return panel ? panel.getBoundingClientRect().right - canvas.getBoundingClientRect().left : 0;
});

test('a drawing opens fitted and centred, in the viewport’s ink, and flips with the viewport’s Background', async (t) => {
  const { page, pane, errors } = await open(t, 'sample.dxf');
  await drawn(pane);

  // This harness's app opens dark. The viewport's Background Light (the default in the apps): the drawing on the light
  // canvas in dark ink, whatever the app's theme; the switch to Dark then repaints it the other way.
  await page.evaluate(() => window.__cadViewportBackground('light'));
  await page.waitForFunction(() => document.querySelector('[data-viewport-scheme="light"]'));

  const light = await frame(pane);
  const box = inkBox(light);
  const strip = await stripRoom(page);
  const left = await covered(page);
  // Fitted: the drawing's own aspect, centred in what the docked Layers panel leaves of the pane, below its tool strip,
  // filling it but for its margin.
  assert.ok(strip > 0, `the strip's room is measured: ${strip}`);
  const [roomWidth, roomHeight] = [light.width - left, light.height];
  assert.ok(Math.abs(box.centreX - (left + roomWidth / 2)) <= 2, `centred across, right of the panel: ${box.centreX} of ${light.width} (${left} covered)`);
  assert.ok(Math.abs(box.centreY - (strip + (roomHeight - strip) / 2)) <= 2, `centred down, under the strip: ${box.centreY} of ${light.height}`);
  const aspect = box.width / box.height;
  assert.ok(Math.abs(aspect - MODEL.width / MODEL.height) < 0.05, `the drawing's own aspect: ${aspect}`);
  // Fitted on its binding axis: the ink reaches the margin there and no further.
  // (The margin is the fit's, on the room's width and the pane's height, `useFlatCanvasView.js`'s `fitOn`.)
  const margin = margins(roomWidth, light.height);
  const tall = Math.abs(box.height - (roomHeight - strip - margin)) <= 3, wide = Math.abs(box.width - (roomWidth - margin)) <= 3;
  assert.ok((tall || wide) && box.height <= roomHeight - strip - margin + 3 && box.width <= roomWidth - margin + 3,
    `fitted to the margin: ${box.width} × ${box.height} in ${roomWidth} × ${roomHeight}`);

  // Default pen: the theme's foreground, on the canvas. The outline is
  // default-pen line-work.
  const canvas = [1, 3, 5].map(at => Number.parseInt(APP_THEME_COLORS.light.canvas.slice(at, at + 2), 16));
  assert.ok(near(box.backdrop, canvas, 12), `light canvas: ${box.backdrop}`);
  const edgeLight = darkestInk(light);
  assert.ok(edgeLight[0] < 110 && edgeLight[1] < 110 && edgeLight[2] < 110, `dark ink on light: ${edgeLight}`);

  // The red circle is red — its own pen, not the theme's.
  assert.ok(countWhere(light, reddish) > 200, `a red circle is drawn: ${countWhere(light, reddish)} px`);

  // One payload serves both: the Background's switch repaints, it does not refetch.
  await page.evaluate(() => window.__cadViewportBackground('dark'));
  const dark = await frame(pane, light);
  const darkBox = inkBox(dark);
  assert.ok(darkBox.backdrop[0] < 110, `dark background: ${darkBox.backdrop}`);
  const edgeDark = lightestInk(dark);
  assert.ok(edgeDark[0] > 200 && edgeDark[1] > 200 && edgeDark[2] > 200, `light ink on dark: ${edgeDark}`);
  assert.ok(countWhere(dark, reddish) > 200, 'and the red circle is still red');
  // The view did not move while the ink changed.
  assert.ok(Math.abs(darkBox.minX - box.minX) <= 1 && Math.abs(darkBox.maxY - box.maxY) <= 1, 'the theme is not a camera move');
  assert.deepEqual(errors, []);
});

test('a solid hatch’s island is a hole, not a filled square', async (t) => {
  const { pane, errors } = await open(t, 'sample.dxf');
  await drawn(pane);
  const image = await frame(pane);
  const box = inkBox(image);
  // Model -> screen, from the fitted ink box: the drawing's bounds ARE that box.
  const at = (x, y) => ({
    x: box.minX + (x / MODEL.width) * box.width,
    y: box.maxY - (y / MODEL.height) * box.height
  });
  // The hatch is (58,28)-(92,52) with an island at (68,34)-(82,46), in blue.
  const ring = at(62, 30);
  const hole = at(75, 40);
  const ringColor = pixel(image, ring.x, ring.y);
  assert.ok(ringColor[2] - ringColor[0] > 80, `the hatch is filled blue: ${ringColor}`);
  assert.ok(near(pixel(image, hole.x, hole.y), box.backdrop), `its island is unfilled: ${pixel(image, hole.x, hole.y)}`);
  assert.deepEqual(errors, []);
});

test('strokes stay hairlines when the drawing is zoomed in eight times', async (t) => {
  const { page, pane, errors } = await open(t, 'sample.dxf');
  await drawn(pane);
  const fittedShot = await frame(pane);
  const fitted = inkBox(fittedShot);
  const canvas = await canvasOf(pane).boundingBox();
  // A column 90% of the way across crosses the bottom outline and nothing else
  // once the drawing is blown up, so its one run IS that stroke's thickness.
  const column = Math.round(fitted.minX + fitted.width * 0.9);
  const bottomAtFit = columnRuns(fittedShot, column).at(-1);

  // Zoom about a point ON that bottom edge, so the edge stays under the column.
  await wheelAt(page, canvas, { x: column, y: fitted.maxY }, deltaForFactor(8));
  // The pointer leaves, so Select lights nothing under it: the strokes are measured unlit.
  await page.mouse.move(0, 0);
  const zoomed = await frame(pane, fittedShot);
  const bottomAtZoom = columnRuns(zoomed, column).at(-1);

  assert.ok(bottomAtFit <= 4, `a hairline at 100%: ${bottomAtFit} px`);
  assert.ok(bottomAtZoom <= 4, `still a hairline at 800%: ${bottomAtZoom} px`);
  assert.ok(Math.abs(bottomAtZoom - bottomAtFit) <= 1.5,
    `model-space lineweights are not displayed: ${bottomAtFit} -> ${bottomAtZoom} px`);
  // And the drawing really is eight times bigger: at 800% that bottom edge is the
  // only thing left on the pane, running its whole width and still a hairline tall.
  const overrun = inkBox(zoomed);
  assert.ok(overrun.minX <= 1 && overrun.maxX >= zoomed.width - 2,
    `the bottom edge now spans the pane: ${JSON.stringify(overrun)}`);
  assert.ok(overrun.height <= 3, `and it is still a hairline: ${overrun.height} px tall`);
  assert.deepEqual(errors, []);
});

test('the wheel zooms about the pointer, a middle drag pans (a plain one is Select\'s box), and a double-click fits again', async (t) => {
  const { page, pane, errors } = await open(t, 'sample.dxf');
  await drawn(pane);
  const fittedShot = await frame(pane);
  const fitted = inkBox(fittedShot);
  const canvas = await canvasOf(pane).boundingBox();

  // The point under the pointer does not move: put it on the drawing's bottom-left
  // corner. Zooming OUT, so the whole drawing stays on the canvas and the ink box
  // measures the drawing rather than the pane's edges.
  const anchor = { x: fitted.minX, y: fitted.maxY };
  await wheelAt(page, canvas, anchor, deltaForFactor(0.5));
  const zoomedShot = await frame(pane, fittedShot);
  const zoomed = inkBox(zoomedShot);
  assert.ok(Math.abs(zoomed.minX - anchor.x) <= 2 && Math.abs(zoomed.maxY - anchor.y) <= 2,
    `the corner under the pointer stayed put: (${zoomed.minX}, ${zoomed.maxY}) vs (${anchor.x}, ${anchor.y})`);
  assert.ok(Math.abs(zoomed.height / fitted.height - 0.5) < 0.03, `and it halved: ${zoomed.height / fitted.height}`);

  // A middle drag moves the picture by exactly the pointer's travel (a plain one draws Select's box).
  // Up and to the right, so the whole drawing stays on the canvas and the ink box measures it rather
  // than the pane's edges.
  await page.mouse.move(canvas.x + canvas.width / 2, canvas.y + canvas.height / 2);
  await page.mouse.down({ button: 'middle' });
  await page.mouse.move(canvas.x + canvas.width / 2 + 140, canvas.y + canvas.height / 2 - 45, { steps: 8 });
  await page.mouse.up({ button: 'middle' });
  const pannedShot = await frame(pane, zoomedShot);
  const panned = inkBox(pannedShot);
  assert.ok(Math.abs((panned.minX - zoomed.minX) - 140) <= 2, `panned right 140: ${panned.minX - zoomed.minX}`);
  assert.ok(Math.abs((panned.maxY - zoomed.maxY) + 45) <= 2, `panned up 45: ${panned.maxY - zoomed.maxY}`);
  assert.ok(Math.abs(panned.height - zoomed.height) <= 2, 'panning is not zooming');

  // A double-click frames the whole drawing again.
  await page.mouse.dblclick(canvas.x + canvas.width / 2, canvas.y + canvas.height / 2);
  const refitted = inkBox(await frame(pane, pannedShot));
  assert.ok(Math.abs(refitted.height - fitted.height) <= 2 && Math.abs(refitted.centreX - fitted.centreX) <= 2,
    `back to the fit: ${JSON.stringify(refitted)} vs ${JSON.stringify(fitted)}`);
  assert.deepEqual(errors, []);
});

// Zoom to fit is framed in the room there is: right of an open panel, which stands over the drawing's left edge.
// Opening or closing the panel never moves the drawing; the next fit takes the room there is then.
test('a fit frames the drawing right of an open panel, the panel moving nothing, and the next fit takes the room there is then', async (t) => {
  const { page, pane, errors } = await open(t, 'sample.dxf');
  await drawn(pane);
  const canvas = await canvasOf(pane).boundingBox();
  const fitNow = async before => {
    await page.mouse.dblclick(canvas.x + canvas.width * 0.85, canvas.y + canvas.height * 0.85);
    await page.mouse.move(canvas.x + 2, canvas.y + canvas.height - 2);
    return frame(pane, before);
  };
  // The drawing where it was: its left, right and bottom edges.
  const same = (a, b) => Math.abs(a.minX - b.minX) <= 1 && Math.abs(a.maxX - b.maxX) <= 1 && Math.abs(a.maxY - b.maxY) <= 1;
  const toggle = pane.locator('[data-navbar-panel="left"]');
  // Opened (this 800px view starts it collapsed): the drawing stays where it was.
  const shutShot = await frame(pane);
  if (await toggle.getAttribute('aria-expanded') === 'false') await toggle.click();
  await pane.locator('aside[data-flat-panel]:not([hidden])').waitFor();
  const openedShot = await frame(pane);
  assert.ok(same(inkBox(openedShot), inkBox(shutShot)), `opening the panel moves nothing: ${JSON.stringify([inkBox(shutShot), inkBox(openedShot)])}`);
  // A fit: centred in the room right of the panel.
  const left = await covered(page);
  assert.ok(left > 100, `the panel stands over the drawing's left edge: ${left}`);
  const narrowShot = await fitNow(openedShot);
  const narrow = inkBox(narrowShot);
  assert.ok(Math.abs(narrow.centreX - (left + (narrowShot.width - left) / 2)) <= 2, `fitted right of the panel: ${narrow.centreX}`);
  // Shut: nothing moves; a fit then takes the whole pane, centred on it, the drawing larger.
  await toggle.click();
  await pane.locator('aside[data-flat-panel]').first().waitFor({ state: 'hidden' });
  const shut = await frame(pane);
  assert.ok(same(inkBox(shut), narrow), 'shutting the panel moves nothing');
  const wide = inkBox(await fitNow(shut));
  assert.ok(Math.abs(wide.centreX - shut.width / 2) <= 2 && wide.width > narrow.width + 4, `fitted to the whole pane: ${JSON.stringify([narrow, wide])}`);
  assert.deepEqual(errors, []);
});

test('a pane that is resized re-fits only while the view is still the one it opened with', async (t) => {
  const { page, pane, errors } = await open(t, 'sample.dxf');
  await drawn(pane);
  const shrink = height => page.evaluate(next => {
    document.querySelector('[data-testid="one"]').parentElement.style.setProperty('--harness-height', next);
  }, height);

  // Untouched: the drawing is re-framed for the pane it now has.
  const fittedShot = await frame(pane);
  const fitted = inkBox(fittedShot);
  await shrink('300px');
  const resized = await frame(pane, fittedShot);
  const refitted = inkBox(resized);
  assert.ok(refitted.height < fitted.height * 0.8, `re-fitted smaller: ${fitted.height} -> ${refitted.height}`);
  // The room a fit fills: the pane less what an open panel covers, below the strip, inside the margin.
  const room = async shot => {
    const [left, strip] = [await covered(page), await stripRoom(page)];
    return shot.height - strip - margins(shot.width - left, shot.height);
  };
  assert.ok(Math.abs(refitted.height - await room(resized)) <= 3, `fitted to the new pane: ${refitted.height} in ${resized.height}`);

  // Touched: the person's framing is theirs and a resize does not take it back — but it is
  // kept in the terms it was chosen in, not in pixels. The view holds the same zoom
  // RELATIVE to the fit, still centred on what it was centred on, so a pane that grows
  // shows the same view bigger, as the 3D viewports do. Holding an absolute pixel scale
  // would instead crop the drawing where it stood when the pane narrowed.
  const canvas = await canvasOf(pane).boundingBox();
  await wheelAt(page, canvas, { x: canvas.width / 2, y: canvas.height / 2 }, deltaForFactor(0.5));
  const chosenShot = await frame(pane, resized);
  const chosen = inkBox(chosenShot);
  await shrink('460px');
  const grownShot = await frame(pane, chosenShot);
  const kept = inkBox(grownShot);
  // The share of what a fit fills (under the navbar and the strip, inside the margin) that the drawing covers is the
  // person's zoom, and that is what survives.
  const [before, after] = [chosen.height / await room(chosenShot), kept.height / await room(grownShot)];
  assert.ok(Math.abs(after - before) < 0.02, `half the fit, before and after: ${before} -> ${after}`);
  assert.ok(kept.height > chosen.height * 1.3,
    `a bigger pane shows the same view bigger: ${chosen.height} -> ${kept.height}`);
  assert.ok(after < 0.7, 'and it is still the zoom they chose, not the fit');
  assert.deepEqual(errors, []);
});

test('the view a person chose comes back when the tab is reopened', async (t) => {
  const { page, pane, errors } = await open(t, 'sample.dxf');
  await drawn(pane);
  const canvas = await canvasOf(pane).boundingBox();
  const fittedShot = await frame(pane);
  await wheelAt(page, canvas, { x: canvas.width * 0.35, y: canvas.height * 0.6 }, deltaForFactor(3));
  const chosen = inkBox(await frame(pane, fittedShot));

  const key = JSON.stringify(['/models/sample.dxf', 'dxf']);
  await page.waitForFunction(stateKey => window.cadHarness.state.renderers?.[stateKey]?.camera?.scale > 0, key);
  const record = await page.evaluate(stateKey => window.cadHarness.state.renderers[stateKey], key);
  assert.equal(record.version, 2);
  // Its camera is its transform with the pane it was framed in, in CSS pixels (`kit/viewport/flatView.js`).
  assert.deepEqual(Object.keys(record.camera).sort(), ['height', 'offsetX', 'offsetY', 'scale', 'width'],
    'the drawing\'s transform and its pane are its camera');
  assert.ok(Math.abs(record.camera.width - canvas.width) <= 1 && Math.abs(record.camera.height - canvas.height) <= 1,
    `the pane is the canvas it was framed in: ${record.camera.width}x${record.camera.height} vs ${canvas.width}x${canvas.height}`);
  assert.deepEqual([record.display, record.renderer], [null, {}], 'and a drawing has nothing else');

  await page.evaluate(() => window.cadHarness.mounted(false));
  await canvasOf(pane).waitFor({ state: 'detached' });
  await page.evaluate(() => window.cadHarness.mounted(true));
  await drawn(pane);
  const reopened = inkBox(await frame(pane));
  assert.ok(Math.abs(reopened.minX - chosen.minX) <= 2 && Math.abs(reopened.height - chosen.height) <= 2,
    `reopened where it was left: ${JSON.stringify(reopened)} vs ${JSON.stringify(chosen)}`);
  assert.deepEqual(errors, []);
});
