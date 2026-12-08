import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { readFile, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { chromium } from 'playwright';
import { PNG } from 'pngjs';
import { harnessBundle } from '../harness/bundle.mjs';
import { pressInPreview } from '../harness/preview.mjs';

// A field as the engine answers one (`GET /api/v1/documents/gsl/<id>/field`), written by hand so the
// test needs no gsl: a ball about the origin whose radius is a slider, its march the ray's own
// intersection with it. The shape is omega's (`gsl eval`'s shader): a library with no entry point,
// one std140 block for time and the sliders, each with the byte it sits at.
const LIBRARY = `
struct gsl_Host { float time; float r; };
layout(std140) uniform gsl_Host_block_0Fragment { gsl_Host gsl_host; };
struct gsl_shape { float distance_; uint shapeIndex; };
struct gsl_hit { bool hit; float t; uint shapeIndex; vec3 gradient; };
gsl_shape gsl_field(vec3 p) { return gsl_shape(length(p) - gsl_host.r, 1u); }
gsl_hit gsl_march(vec3 origin, vec3 direction, float tEntry, float tExit, float pixelScale, float ortho, float stepScale, vec4 detail) {
  float b = dot(origin, direction);
  float d = b * b - (dot(origin, origin) - gsl_host.r * gsl_host.r);
  if (d < 0.0) { return gsl_hit(false, tExit, 0u, vec3(0.0)); }
  float t = -b - sqrt(d);
  if (t < max(tEntry, 0.0) || t > tExit) { return gsl_hit(false, tExit, 0u, vec3(0.0)); }
  return gsl_hit(true, t, 1u, normalize(origin + direction * t));
}
`;
const field = (overrides = {}) => ({
  schema: 1, key: 'k1', target: 'glsl-es300', code: LIBRARY, entry: { field: 'gsl_field', march: 'gsl_march' },
  uniformBlock: 'gsl_Host_block_0Fragment', blockBytes: 16,
  uniforms: [{ name: 'time', type: 'f32', offset: 0, value: [0] }],
  sliders: [{ name: 'r', uniform: 'r', type: 'f32', offset: 4, value: 6, min: 2, max: 18 }],
  textures: [], bodies: [{ name: 'ball', index: 1 }], region: [-20, -20, -20, 20, 20, 20], ...overrides
});

// What gsl itself writes of a ball whose radius is a slider (`__fixtures__/ball.gsl`), as the route answers it: its
// library marches the field, so this is the page drawing real gsl output (the Python suite holds it current).
const GSL_BALL = JSON.parse(await readFile(new URL('./__fixtures__/ball.gsl.field.json', import.meta.url), 'utf8'));
// And of a ball whose radius follows the model's clock (`__fixtures__/pulse.gsl`): 6 + 4 sin(time).
const GSL_PULSE = JSON.parse(await readFile(new URL('./__fixtures__/pulse.gsl.field.json', import.meta.url), 'utf8'));
// And of a ball and a cube it returns as two bodies, `left` (radius 6, at x = -9) and `right` (half-size 6, a count, at 9)
// (`__fixtures__/pair.gsl`): its union asks gsl's hook which bodies are shown.
const GSL_PAIR = JSON.parse(await readFile(new URL('./__fixtures__/pair.gsl.field.json', import.meta.url), 'utf8'));
// And of two that wear their own look (`__fixtures__/tinted.gsl`): `warm`, a ball whose colour is [r / 8, 0.25, 0.1]
// (r from 2 to 8, at 6) in a material of its own, and `cool`, a teal cube with none.
const GSL_TINTED = JSON.parse(await readFile(new URL('./__fixtures__/tinted.gsl.field.json', import.meta.url), 'utf8'));

// What the routes answer now, and what was asked of them: each request.
let served = { status: 200, body: field() };
// A texture's answer waits for this, where it is set: the scene waits for its textures, the panel does not.
let textureGate = null;
const HARNESS_SIZE = '<style>#root > div { width: 800px !important; height: 500px !important; }</style>';
let server, browser;
const requests = [];
before(async () => {
  const { bundle } = await harnessBundle();
  const css = await readFile(new URL('../../../dist/styles.css', import.meta.url));
  server = createServer((request, response) => {
    const url = new URL(request.url, 'http://test');
    requests.push(`${request.method} ${url.pathname.replace(/^\/(?:one|two)\b/, '')}`);
    const json = (status, body) => { response.statusCode = status; response.setHeader('Content-Type', 'application/json'); response.end(JSON.stringify(body)); };
    if (url.pathname === '/harness.js') { response.setHeader('Content-Type', 'text/javascript'); response.end(bundle); }
    else if (url.pathname === '/styles.css') { response.setHeader('Content-Type', 'text/css'); response.end(css); }
    else if (url.pathname.endsWith('/api/v1/documents') && request.method === 'POST') json(201, { id: 'ball', kind: 'gsl', api: '/api/v1/documents/gsl/ball' });
    else if (url.pathname.endsWith('/api/v1/documents/gsl/ball/field')) json(served.status, served.body);
    else if (url.pathname.includes('/api/v1/documents/gsl/ball/field/textures/')) {
      // One half-float texel, the one texture a test's field names.
      Promise.resolve(textureGate).then(() => { response.setHeader('Content-Type', 'application/octet-stream'); response.end(Buffer.alloc(2)); });
    }
    // A Quick Edit's files, answered inline: what Copy hands the clipboard waits for them.
    else if (url.pathname.endsWith('/api/v1/local/prompt-files') && request.method === 'POST') json(200, { ok: true, inline: '{}' });
    else if (url.pathname.endsWith('/api/v1/documents') && request.method === 'GET') {
      const entry = { kind: 'gsl', file: '/models/ball.gsl', url: '/ball.gsl', hash: `ball-${served.body.key || 'none'}`, bytes: 80 };
      json(200, { documents: [{ entry, revision: entry.hash }] });
    } else if (url.pathname.endsWith('/api/v1/server')) json(200, { backend: 'cadgen' });
    else { response.setHeader('Content-Type', 'text/html'); response.end(`<!doctype html><html><head><title>Host title</title><link rel="stylesheet" href="/styles.css">${HARNESS_SIZE}</head><body><div id="root"></div><script type="module" src="/harness.js"></script></body></html>`); }
  });
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve); });
  browser = await chromium.launch({ headless: true, args: (process.platform === 'darwin' && process.env.CAD_TEST_SWIFTSHADER !== '1')
    ? ['--use-angle=metal'] : ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
});
after(async () => {
  await browser?.close();
  if (server) await new Promise(resolve => server.close(resolve));
});

// `init`: a script of the test's own, run in the page before the viewer's.
async function open(t, init = null) {
  const page = await browser.newPage({ viewport: { width: 800, height: 500 }, deviceScaleFactor: 1 });
  t.after(() => page.close());
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', message => { if (message.type() === 'error' && /shader|WebGL|GLSL/i.test(message.text())) errors.push(message.text()); });
  await page.addInitScript(() => {
    window.Worker = undefined;
    window.__cadPromptDestination = 'clipboard';
    for (const name of ['localStorage', 'sessionStorage']) {
      Object.defineProperty(window, name, { get() { throw new Error(`Renderer accessed ${name}`); } });
    }
  });
  if (init) await page.addInitScript(init);
  requests.length = 0;
  await page.goto(`http://127.0.0.1:${server.address().port}/?file=ball.gsl`);
  return { page, errors, pane: page.getByTestId('one') };
}
const ready = pane => pane.locator('[aria-busy="false"] > div > canvas').first().waitFor();
// The viewport's own pixels, without any chrome over them: what a host capture returns.
async function capture(page) {
  const encoded = await page.evaluate(async () => {
    const blob = await window.cadHarness.a.controller.capture();
    const data = new Uint8Array(await blob.arrayBuffer());
    let binary = ''; for (const byte of data) binary += String.fromCharCode(byte);
    return btoa(binary);
  });
  return PNG.sync.read(Buffer.from(encoded, 'base64'));
}
// How much of the picture the field covers: the pixels that are not the stage's own colour, which a
// corner of the view shows (the stage draws no grid or ground under a field's first look).
function covered(image) {
  const stage = image.data.subarray(0, 3);
  let drawn = 0;
  for (let index = 0; index < image.data.length; index += 4) {
    if (Math.abs(image.data[index] - stage[0]) + Math.abs(image.data[index + 1] - stage[1]) + Math.abs(image.data[index + 2] - stage[2]) > 24) drawn += 1;
  }
  return drawn / (image.width * image.height);
}
// Where the field is drawn: the box of the pixels that are not the stage's colour, as `covered` counts them. The view
// frames the field in what its chrome leaves, so it is not at the picture's middle, and its size follows the view.
function drawnBox(image) {
  const stage = image.data.subarray(0, 3);
  let minX = image.width, maxX = -1, minY = image.height, maxY = -1;
  for (let y = 0; y < image.height; y += 1) {
    for (let x = 0; x < image.width; x += 1) {
      const at = (y * image.width + x) * 4;
      if (Math.abs(image.data[at] - stage[0]) + Math.abs(image.data[at + 1] - stage[1]) + Math.abs(image.data[at + 2] - stage[2]) > 24) {
        minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y);
      }
    }
  }
  return { x: (minX + maxX) / 2, y: (minY + maxY) / 2, radius: (maxY - minY) / 2 };
}
// A condition the page reaches in its own time, asked again on each animation frame of the test's own (never a fixed sleep).
async function waitFor(condition, what, timeoutMs = 15000) {
  const until = Date.now() + timeoutMs;
  for (;;) {
    if (await condition()) return;
    if (Date.now() > until) throw new Error(`timed out waiting: ${what}`);
    await new Promise(resolve => setImmediate(resolve));
  }
}
const pixel = (image, x, y) => { const at = (Math.round(y) * image.width + Math.round(x)) * 4; return [...image.data.subarray(at, at + 3)]; };

test('a GSL model is drawn as its field, marched in the view, at the middle of the stage', async (t) => {
  served = { status: 200, body: field() };
  const { page, errors, pane } = await open(t);
  await ready(pane);
  const image = await capture(page);
  const share = covered(image);
  assert.ok(share > 0.004 && share < 0.5, `the ball covers a part of the view: ${share}`);
  // The ball is about the origin, which the view frames at its middle; a corner is the stage alone.
  const middle = pixel(image, image.width / 2, image.height / 2);
  const corner = pixel(image, 12, 12);
  assert.ok(middle.some((value, channel) => Math.abs(value - corner[channel]) > 12), `the middle of the view is the ball, not the stage: ${middle} against ${corner}`);
  // It is shaded by the field's gradient: lit from above, so its top is brighter than its underside.
  const ball = drawnBox(image);
  const top = pixel(image, ball.x, ball.y - ball.radius * 0.5), under = pixel(image, ball.x, ball.y + ball.radius * 0.7);
  assert.ok(top[0] > under[0] + 8, `the top is lit and the underside is not: ${top} against ${under}`);
  assert.deepEqual(errors, []);
  // Select in hand, then Draw, Measure and Clip.
  assert.deepEqual(await pane.getByRole('group', { name: 'Interaction tools' }).getByRole('button')
    .evaluateAll(buttons => buttons.filter(button => button.hasAttribute('aria-pressed') && !button.closest('[data-view-controls]')).map(button => `${button.getAttribute('aria-label')}:${button.getAttribute('aria-pressed')}`)),
  ['Select:true', 'Draw:false', 'Measure:false', 'Clip:false']);
  assert.equal(requests.filter(request => request.endsWith('/field')).length, 1, 'the field is read once');
});

test('the view frames the model\'s own bounds, not the whole box its scene marches', async (t) => {
  const radiusIn = async body => {
    served = { status: 200, body };
    const { page, errors, pane } = await open(t);
    await ready(pane);
    await page.waitForFunction(() => window.__cadCamera?.()?.settling === false);
    const radius = drawnBox(await capture(page)).radius;
    assert.deepEqual(errors, []);
    await page.close();
    return radius;
  };
  // The ball (radius 6) in a box of 40: framed by the box, then by the ball's own 12.
  const inBox = await radiusIn(field());
  const inBounds = await radiusIn(field({ bounds: [-6, -6, -6, 6, 6, 6] }));
  assert.ok(inBounds > inBox * 2, `framed by its bounds the ball fills the view: ${inBounds} against ${inBox}`);
});

// The view's panel, opened from its pill, on its Model tab: the bodies, a row each.
async function openModel(pane) {
  await pane.locator('[data-navbar-panel="left"]').first().waitFor();
  if (await pane.locator('[data-navbar-panel="left"][aria-expanded="false"]').count()) await pane.getByRole('button', { name: 'Show panel', exact: true }).click();
  const tab = pane.locator('[data-flat-panel]').getByRole('tab', { name: 'Model' });
  if (await tab.count()) await tab.click();
}

test('the bodies gsl\'s model returns are its Model tab\'s rows: picked on the model or the row, hidden and isolated in the field', async (t) => {
  served = { status: 200, body: GSL_PAIR };
  const { page, errors, pane } = await open(t);
  await ready(pane);
  await page.waitForFunction(() => window.__cadCamera?.()?.settling === false);
  await openModel(pane);
  assert.deepEqual(await pane.locator('[data-scene-node]').evaluateAll(rows => rows.map(row => row.getAttribute('data-scene-node'))), ['left', 'right']);
  const project = projector(await camera(page), await canvasBox(pane));
  const [left, right] = [[-9, 0, 0], [9, 0, 0]].map(point => project.at(point));
  const box = await canvasBox(pane);
  const at = (image, [x, y]) => pixel(image, x - box.x, y - box.y);
  const stage = image => pixel(image, 12, 12);
  const drawnAt = (image, point) => at(image, point).some((value, channel) => Math.abs(value - stage(image)[channel]) > 24);
  const both = await capture(page);
  assert.ok(drawnAt(both, left) && drawnAt(both, right), 'both balls are drawn');
  // A press on the right ball picks it: its row lights, Quick Edit names it, and it is drawn in the selection's blue.
  await page.mouse.click(...right);
  await pane.locator('[data-scene-node="right"] button[aria-pressed="true"]').waitFor();
  await waitFor(async () => { const image = await capture(page); const [r, , b] = at(image, right); return b > r + 20; }, 'the right ball is lit');
  assert.equal(await pane.locator('[data-quick-edit-ref]').filter({ hasText: 'right' }).count() > 0, true);
  // Its row's eye leaves the left ball out of the field: the right one stays.
  await pane.locator('[data-scene-node="left"]').hover();
  await pane.getByRole('button', { name: 'Hide left', exact: true }).click();
  await waitFor(async () => { const image = await capture(page); return !drawnAt(image, left) && drawnAt(image, right); }, 'the left ball is hidden');
  await pane.getByRole('button', { name: 'Reveal left', exact: true }).click();
  await waitFor(async () => drawnAt(await capture(page), left), 'the left ball is back');
  // Isolate the left: the right goes; its X lets go.
  await pane.locator('[data-scene-node="left"]').hover();
  await pane.getByRole('button', { name: 'Isolate left', exact: true }).click();
  await waitFor(async () => { const image = await capture(page); return drawnAt(image, left) && !drawnAt(image, right); }, 'the left ball alone');
  assert.deepEqual(errors, []);
});

// The view's panel, opened from its pill (the 800px view starts it collapsed), on its Params tab.
async function openParameters(pane) {
  await pane.locator('[data-navbar-panel="left"]').first().waitFor();
  if (await pane.locator('[data-navbar-panel="left"][aria-expanded="false"]').count()) await pane.getByRole('button', { name: 'Show panel', exact: true }).click();
  const tab = pane.locator('[data-flat-panel]').getByRole('tab', { name: /^Params(, changed)?$/ });
  if (await tab.count()) await tab.click();
  return pane.locator('[data-parameter="r"]').getByRole('slider');
}

test('the panel is there from the first frame, and the Params tab as soon as the field is read, before its scene is built', async (t) => {
  // The field's scene waits for its one texture, which the test holds back.
  let release;
  textureGate = new Promise(resolve => { release = resolve; });
  t.after(() => { release(); textureGate = null; });
  served = { status: 200, body: field({ textures: [{ name: 'grain', uniform: 'uGrain', size: [1, 1, 1], format: 'r16float', filter: 'nearest', file: 'grain.bin' }] }) };
  const { page, errors, pane } = await open(t);
  // The panel and its Model tab while nothing is drawn; then the slider, read from the field, before the scene is up.
  await pane.locator('[data-navbar-panel="left"]').first().waitFor();
  const slider = await openParameters(pane);
  await slider.waitFor();
  assert.equal(await slider.getAttribute('aria-valuenow'), '6');
  assert.equal(await pane.locator('[aria-busy="false"] > div > canvas').count(), 0, 'the field is not drawn yet');
  assert.ok(requests.some(request => request.endsWith('/field/textures/grain')), 'the scene waits for its texture');
  // A value set now is the one the field is drawn at once its scene is up.
  await slider.focus();
  await slider.press('End');
  release();
  await ready(pane);
  await waitFor(async () => drawnBox(await capture(page)).radius > 0, 'the field is drawn');
  // Drawn at the far end (18): Reset draws it at the file's 6, a third of it.
  const drafted = drawnBox(await capture(page)).radius;
  await pane.locator('[data-parameters-reset]').click();
  await waitFor(async () => drawnBox(await capture(page)).radius < drafted * 0.5, 'the field was drawn at the value set before it was up');
  const tabs = pane.locator('[data-flat-panel]').getByRole('tab');
  for (const name of ['Model', 'Params']) assert.equal(await pane.locator('[data-flat-panel]').getByRole('tab', { name, exact: true }).count(), 1, name);
  assert.ok(await tabs.count() >= 2);
  assert.deepEqual(errors, []);
});

// Quick Edit's text as Copy hands it to the clipboard (the harness keeps what it was given).
async function copiedPrompt(page, pane) {
  const before = await page.evaluate(() => window.cadHarness.promptMessages.length);
  // Pressed as a person presses it, with no pointer resting on it (the last press's tooltip would cover the next).
  await pane.locator('[data-quick-edit-action="copy"]:not([disabled])').evaluate(button => button.click());
  await page.waitForFunction(count => window.cadHarness.promptMessages.length > count, before);
  return page.evaluate(() => window.cadHarness.promptMessages.at(-1));
}

test('a ranged name is a slider of the Params tab: it moves the field at once, Reset puts it back, there is no Save, and Quick Edit names the drafts', async (t) => {
  served = { status: 200, body: field() };
  const { page, errors, pane } = await open(t);
  await ready(pane);
  const radius = async () => drawnBox(await capture(page)).radius;
  const at = await radius();
  const slider = await openParameters(pane);
  assert.equal(await slider.getAttribute('aria-valuenow'), '6');
  // The foot is Reset alone: a .gsl file is changed by the agent.
  assert.deepEqual([await pane.locator('[data-parameters-reset]').count(), await pane.locator('[data-parameters-save]').count()], [1, 0]);
  // To its far end: the ball is drawn at the new radius with no request, the field's uniform written.
  const asked = requests.length;
  await slider.focus();
  await slider.press('End');
  await page.waitForFunction(() => document.querySelector('[data-parameter="r"] [role="slider"]')?.getAttribute('aria-valuenow') === '18');
  await waitFor(async () => (await radius()) > at * 2, 'the ball grows to the slider\'s radius');
  assert.deepEqual(requests.slice(asked), [], 'a slider moved asks nothing of the server');
  // Every Quick Edit message sent while it differs names the draft and the file's value.
  const line = 'Set in the viewer\'s Params tab, not in ball.gsl: r = 18.0 (was 6.0); write them into the file if the message asks for them';
  assert.ok((await copiedPrompt(page, pane)).includes(line), 'the first message names the draft');
  assert.ok((await copiedPrompt(page, pane)).includes(line), 'and the next, while it differs');
  // Reset: the file's value, on the control and in the picture, and nothing for the agent.
  await pane.locator('[data-parameters-reset]').click();
  await page.waitForFunction(() => document.querySelector('[data-parameter="r"] [role="slider"]')?.getAttribute('aria-valuenow') === '6');
  await waitFor(async () => Math.abs((await radius()) - at) <= 2, 'the ball is back at the file\'s radius');
  assert.ok(!(await copiedPrompt(page, pane)).includes('Params tab'), 'no draft, no line');
  assert.ok(!requests.some(request => request.endsWith('/parameters')), 'nothing is ever written');
  assert.deepEqual(errors, []);
});

test('a slider the file writes as whole numbers (a count) shows no decimal, steps by 1, and is named to the agent as a whole number', async (t) => {
  served = { status: 200, body: field({ sliders: [{ name: 'r', uniform: 'r', type: 'f32', offset: 4, value: 6, min: 2, max: 18, integer: true }] }) };
  const { page, errors, pane } = await open(t);
  await ready(pane);
  const slider = await openParameters(pane);
  const text = pane.locator('[data-parameter="r"]').getByRole('textbox');
  assert.equal(await text.inputValue(), '6');
  await slider.focus();
  await slider.press('ArrowRight');
  await page.waitForFunction(() => document.querySelector('[data-parameter="r"] [role="slider"]')?.getAttribute('aria-valuenow') === '7');
  assert.equal(await text.inputValue(), '7');
  assert.ok((await copiedPrompt(page, pane)).includes('r = 7 (was 6)'));
  // A slider of the same range the file writes with points (no `integer`) is a float: its value shows its decimal.
  await page.close();
  served = { status: 200, body: field() };
  const float = await open(t);
  await ready(float.pane);
  await openParameters(float.pane);
  assert.equal(await float.pane.locator('[data-parameter="r"]').getByRole('textbox').inputValue(), '6.0');
  assert.deepEqual([...errors, ...float.errors], []);
});

test('gsl\'s own field of a ball is drawn by its march, and its slider (2 to 15, at 8) moves it', async (t) => {
  served = { status: 200, body: GSL_BALL };
  const { page, errors, pane } = await open(t);
  await ready(pane);
  const radius = async () => drawnBox(await capture(page)).radius;
  const image = await capture(page);
  const share = covered(image);
  assert.ok(share > 0.004 && share < 0.5, `the ball covers a part of the view: ${share}`);
  const at = await radius();
  const slider = await openParameters(pane);
  assert.deepEqual(await slider.evaluate(node => ['aria-valuemin', 'aria-valuemax', 'aria-valuenow'].map(name => node.getAttribute(name))), ['2', '15', '8']);
  await slider.focus();
  await slider.press('Home');
  await waitFor(async () => (await radius()) < at * 0.4, 'the ball shrinks to a radius of 2');
  assert.deepEqual(errors, []);
});

// The view's own camera (`ShellViewport`'s seam), and where a point of the model is on the page: the view is orthographic.
const camera = page => page.evaluate(() => window.__cadCamera());
function projector(view, box) {
  const sub = (a, b) => a.map((value, index) => value - b[index]);
  const norm = vector => { const length = Math.hypot(...vector); return vector.map(value => value / length); };
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const dot = (a, b) => a.reduce((sum, value, index) => sum + value * b[index], 0);
  const forward = norm(sub(view.target, view.position));
  const right = norm(cross(forward, view.up));
  const up = cross(right, forward);
  const halfWidth = view.halfHeight * (box.width / box.height);
  return {
    forward, right, up,
    at: point => {
      const offset = sub(point, view.target);
      return [box.x + (dot(offset, right) / halfWidth * 0.5 + 0.5) * box.width, box.y + view.viewShift + (0.5 - dot(offset, up) / view.halfHeight * 0.5) * box.height];
    }
  };
}
// The point of a ball of `radius` about the origin that the view shows `across` along its right and `high` along its up.
const onBall = ({ forward, right, up }, radius, across, high) => {
  const depth = Math.sqrt(radius * radius - across * across - high * high);
  return [0, 1, 2].map(axis => right[axis] * across + up[axis] * high - forward[axis] * depth);
};
const settle = page => page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
const canvasBox = pane => pane.locator('[aria-busy="false"] > div > canvas').first().boundingBox();

test('Measure takes two points where the pointer\'s ray meets gsl\'s ball, in its millimetres', async (t) => {
  served = { status: 200, body: GSL_BALL };
  const { page, errors, pane } = await open(t);
  await ready(pane);
  await page.waitForFunction(() => window.__cadCamera?.()?.settling === false);
  const view = await camera(page);
  assert.equal(view.projection, 'orthographic');
  const project = projector(view, await canvasBox(pane));
  await pane.getByRole('button', { name: 'Measure', exact: true }).click();
  // Two points on the ball (radius 8) 4 mm either side of its middle as the view shows it: 8 mm apart.
  for (const across of [-4, 4]) { await page.mouse.click(...project.at(onBall(project, 8, across, 0))); await settle(page); }
  const measured = pane.locator('[data-measurements] [data-quick-edit-ref] > button:first-child');
  await measured.waitFor();
  assert.deepEqual(await measured.evaluateAll(buttons => buttons.map(button => button.getAttribute('aria-label'))), ['Measurement 1: ≈ 8.0 mm (approximate)']);
  // Off the ball the pointer meets nothing: a press there takes no point.
  await page.mouse.click(...project.at([0, 0, 0].map((_, axis) => project.right[axis] * 14)));
  await settle(page);
  assert.equal(await measured.count(), 1);
  assert.deepEqual(errors, []);
});

// The ink on screen, the chrome and the drawing's own preview hidden: how many pixels are the pen's red at full strength.
// Ink the model hides is drawn faint (`ANNOTATION_HIDDEN_OPACITY`), and over the grey ball is no such red.
const INK_HIDDEN = '[data-cad-tool-groups], [data-nav-gizmo], [aria-label="View cube"], [data-slot=popover-content], [data-cad-annotation-overlay] canvas { visibility: hidden !important; }';
async function redInk(pane) {
  const image = PNG.sync.read(await pane.locator('[aria-busy="false"] > div > canvas').first().screenshot({ style: INK_HIDDEN }));
  let red = 0;
  for (let at = 0; at < image.data.length; at += 4) {
    const [r, g, b] = [image.data[at], image.data[at + 1], image.data[at + 2]];
    if (r > 200 && g < 100 && b > 50 && b < 150) red += 1;
  }
  return red;
}

test('Draw puts its ink on gsl\'s ball, on the surface the pointer\'s ray meets, in front of it', async (t) => {
  served = { status: 200, body: GSL_BALL };
  const { page, errors, pane } = await open(t);
  await ready(pane);
  await page.waitForFunction(() => window.__cadCamera?.()?.settling === false);
  const project = projector(await camera(page), await canvasBox(pane));
  assert.equal(await redInk(pane), 0, 'no ink before drawing');
  await pane.getByRole('button', { name: 'Draw', exact: true }).click();
  await pane.locator('[data-cad-annotation-overlay]').waitFor();
  // A pen stroke across the ball's face, well inside its outline. Laid on the plane through the ball's middle it
  // would be inside the ball, drawn faint through it; on the surface it is the pen's red.
  const from = project.at(onBall(project, 8, -5, 2)), to = project.at(onBall(project, 8, 5, -2));
  await page.mouse.move(...from); await page.mouse.down(); await page.mouse.move(...to, { steps: 12 }); await page.mouse.up();
  await pane.locator('[data-quick-edit-ref="annotation"]').waitFor();
  await waitFor(async () => (await redInk(pane)) > 100, 'the stroke is drawn in front of the ball, at full strength');
  assert.deepEqual(errors, []);
});

test('Clip cuts gsl\'s ball by one plane, and the field caps its own cut', async (t) => {
  served = { status: 200, body: GSL_BALL };
  const { page, errors, pane } = await open(t);
  await ready(pane);
  const whole = covered(await capture(page));
  await page.evaluate(next => window.cadHarness.a.controller.setDisplaySettings(next), { clip: { enabled: true, axis: 'z' } });
  await page.waitForFunction(() => window.__cadStage().cut === 1);
  // The upper half is gone: what is left is less of the view, and the cut through the solid is drawn, not a hole.
  await waitFor(async () => covered(await capture(page)) < whole * 0.85, 'the ball is cut');
  const cut = await capture(page);
  const box = drawnBox(cut);
  assert.ok(covered(cut) > whole * 0.3, `the lower half and its cap are drawn: ${covered(cut)} of ${whole}`);
  assert.notDeepEqual(pixel(cut, box.x, box.y), pixel(cut, 12, 12), 'the middle of what is left is the cap, not the stage');
  // The cap takes Clip's Part colours as a stencilled cap does, the setting the menu shows: on, its body's colour (the
  // neutral grey of a body with none); off, the one section colour, orange.
  await pane.getByRole('button', { name: 'Clip', exact: true }).click();
  await pane.locator('[data-clip-axis]').click();
  const shown = await page.locator('[data-clip-part-colors]').getAttribute('aria-checked');
  await page.keyboard.press('Escape');
  const orange = image => { const [red, , blue] = pixel(image, box.x, box.y); return red > blue + 60; };
  assert.equal(orange(cut), shown === 'false', `the cap is drawn as the menu says (${shown}): ${pixel(cut, box.x, box.y)}`);
  for (const partColors of [false, true]) {
    await page.evaluate(next => window.cadHarness.a.controller.setDisplaySettings(next), { clip: { enabled: true, axis: 'z', partColors } });
    await waitFor(async () => orange(await capture(page)) === !partColors, `Part colours ${partColors ? 'on' : 'off'}`);
  }
  assert.deepEqual(errors, []);
});

test('a model that reads its clock plays in the panel\'s Motion tab, its field drawn at the time it runs to; a still one has no tab', async (t) => {
  served = { status: 200, body: GSL_BALL };
  const still = await open(t);
  await ready(still.pane);
  await openParameters(still.pane);
  assert.equal(await still.pane.locator('[data-animation-section]').count(), 0, 'a still model has no Motion tab');
  assert.deepEqual(still.errors, []);
  await still.page.close();

  served = { status: 200, body: GSL_PULSE };
  const { page, errors, pane } = await open(t);
  await ready(pane);
  const radius = async () => drawnBox(await capture(page)).radius;
  const rest = await radius();
  await pane.locator('[data-navbar-panel="left"]').first().waitFor();
  const shut = pane.locator('[data-navbar-panel="left"][aria-expanded="false"]');
  if (await shut.count()) await shut.click();
  // Its tabs: Model (its one body) and Motion (the kit's Animation tab, named for a GSL model's clock).
  const tabs = pane.locator('[data-flat-panel]').getByRole('tab');
  await waitFor(async () => (await tabs.count()) === 2, 'the panel has its two tabs');
  for (const name of ['Model', 'Motion']) assert.equal(await pane.locator('[data-flat-panel]').getByRole('tab', { name, exact: true }).count(), 1, name);
  await pane.locator('[data-flat-panel]').getByRole('tab', { name: 'Motion' }).click();
  const section = pane.locator('[data-animation-section]');
  await section.waitFor();
  assert.equal(await section.locator('[role="slider"][aria-label="Animation time"]').getAttribute('aria-valuemax'), '60');
  // Played, the ball swells as its time runs (6 at 0, 10 a quarter turn on); paused, it stays where it is.
  await section.getByRole('button', { name: 'Play animation', exact: true }).click();
  await waitFor(async () => (await radius()) > rest * 1.2, 'the ball swells with the model\'s time');
  await section.getByRole('button', { name: 'Pause animation', exact: true }).click();
  await section.getByRole('button', { name: 'Play animation', exact: true }).waitFor();
  // Let go (the tab's Reset), it is drawn at time 0 again.
  await pane.locator('[data-animation-reset]').click();
  await waitFor(async () => Math.abs((await radius()) - rest) <= 2, 'the ball is back at its radius at time 0');
  assert.deepEqual(errors, []);
});

// Preview: in by the navbar's Preview, out by Exit preview in Preview's bar, each once its cover is gone.
// Display: the navbar's (`kit/shell/DisplaySettings.jsx`), its card's Style the modes the field offers, an option each.
async function displayModes(pane) {
  const page = pane.page();
  await pane.locator('[data-navbar-view-controls] [data-display-settings]').click();
  const card = page.locator('[data-display-settings-card]');
  await card.waitFor();
  await card.locator('[data-settings-select="display"]').click();
  const options = page.getByRole('menu').locator('[data-display-mode-option]');
  await options.first().waitFor();
  const modes = await options.evaluateAll(items => items.map(item => item.getAttribute('data-display-mode-option')));
  await page.keyboard.press('Escape');
  await page.getByRole('menu').waitFor({ state: 'detached' });
  const rows = { modes, grid: await card.getByRole('switch', { name: 'Show grid', exact: true }).count() === 1,
    reset: await card.getByRole('button', { name: /^Reset/ }).count() > 0 };
  await card.getByRole('button', { name: 'Close display settings', exact: true }).click();
  await card.waitFor({ state: 'detached' });
  return rows;
}
// The pixels one picture draws in the edges' ink (`#253443`, the viewer's) where another draws something lighter: the
// edges one mode draws over the same surfaces as another. (The ink is near the dark stage's own colour, so it is told
// by the difference.)
const inkedOver = (image, under) => {
  let count = 0;
  for (let at = 0; at < image.data.length; at += 4) {
    const ink = Math.abs(image.data[at] - 37) + Math.abs(image.data[at + 1] - 52) + Math.abs(image.data[at + 2] - 67) < 45;
    if (ink && under.data[at] + under.data[at + 1] + under.data[at + 2] - (image.data[at] + image.data[at + 1] + image.data[at + 2]) > 60) count += 1;
  }
  return count;
};
const same = (a, b) => a.data.every((value, at) => Math.abs(value - b.data[at]) < 3);
const setMode = (page, mode) => page.evaluate(next => window.cadHarness.a.controller.setDisplaySettings(next), { mode });
// The view in a mode, once it is drawn and still.
async function drawnIn(page, mode, before) {
  await setMode(page, mode);
  if (before) await waitFor(async () => !same(await capture(page), before), `${mode} is drawn`);
  let last = await capture(page);
  await waitFor(async () => { const now = await capture(page); const still = same(now, last); last = now; return still; }, `${mode} is still`);
  if (process.env.FIELD_SHOTS) await writeFile(`${process.env.FIELD_SHOTS}/${mode}.png`, PNG.sync.write(last));
  return last;
}

test('Display offers the looks a field draws: Solid with the edges its march finds, Shaded without, X-ray seen through, Parts for its bodies', async (t) => {
  served = { status: 200, body: GSL_PAIR };
  const { page, errors, pane } = await open(t);
  await ready(pane);
  // Hidden line and Wireframe are drawn of lines a field has not: they are not offered.
  assert.deepEqual(await displayModes(pane), { modes: ['solid', 'shaded', 'parts', 'xray'], grid: true, reset: true });
  // Solid: each body's outline and folds in the ink; Shaded the same surfaces without it.
  const solid = await drawnIn(page, 'solid');
  const shaded = await drawnIn(page, 'shaded', solid);
  assert.ok(Math.abs(covered(shaded) - covered(solid)) < 0.01, `the same surfaces: ${covered(shaded)} and ${covered(solid)}`);
  assert.ok(inkedOver(solid, shaded) > 200, `Solid draws the edges: ${inkedOver(solid, shaded)} pixels`);
  assert.ok(inkedOver(shaded, solid) < 20, `Shaded draws none: ${inkedOver(shaded, solid)} pixels`);
  // X-ray: the first surface seen through, the stage through the bodies: they stand apart from it by far less.
  const xray = await drawnIn(page, 'xray', shaded);
  const apart = image => { let sum = 0; for (let at = 0; at < image.data.length; at += 4) for (let c = 0; c < 3; c += 1) sum += Math.abs(image.data[at + c] - image.data[c]); return sum; };
  assert.ok(apart(xray) < apart(shaded) * 0.6, `X-ray is seen through: ${apart(xray)} against ${apart(shaded)}`);
  // Parts: a colour a body, with the edges.
  const parts = await drawnIn(page, 'parts', xray);
  assert.ok(inkedOver(parts, shaded) > 200, `Parts draws the edges: ${inkedOver(parts, shaded)} pixels`);
  assert.deepEqual(errors, []);
});

test('a field of one body offers no Parts, and its outline is Solid\'s', async (t) => {
  served = { status: 200, body: GSL_BALL };
  const { page, errors, pane } = await open(t);
  await ready(pane);
  assert.deepEqual((await displayModes(pane)).modes, ['solid', 'shaded', 'xray']);
  const solid = await drawnIn(page, 'solid');
  const shaded = await drawnIn(page, 'shaded', solid);
  assert.ok(inkedOver(solid, shaded) > 100, `Solid draws the outline: ${inkedOver(solid, shaded)} pixels`);
  assert.deepEqual(errors, []);
});

// The pixels of a picture in each body's own colour: `warm`'s red, well over its green and blue, and `cool`'s teal.
function tints(image) {
  let warm = 0, teal = 0;
  for (let at = 0; at < image.data.length; at += 4) {
    const [r, g, b] = image.data.subarray(at, at + 3);
    if (r > g + 60 && r > b + 60) warm += 1;
    if (g > r + 40 && b > r + 40) teal += 1;
  }
  return { warm, teal };
}

test('each body wears the colour its file gives it, asked where the ray meets it: warm\'s red follows its slider, cool is teal', async (t) => {
  served = { status: 200, body: GSL_TINTED };
  const { page, errors, pane } = await open(t);
  await ready(pane);
  const shaded = await drawnIn(page, 'shaded');
  const at = tints(shaded);
  assert.ok(at.warm > 300 && at.teal > 300, `warm is red and cool teal: ${JSON.stringify(at)}`);
  // r at its low end: [0.25, 0.25, 0.1], no red over its green; at its high end red again, as the ball grows.
  const slider = await openParameters(pane);
  await slider.focus();
  await slider.press('Home');
  await waitFor(async () => tints(await capture(page)).warm < 20, 'warm loses its red with r');
  assert.ok(tints(await capture(page)).teal > 300, 'cool keeps its teal');
  await slider.press('End');
  await waitFor(async () => tints(await capture(page)).warm > at.warm, 'warm is red again, the larger');
  // Parts paints every body its fill, as it does a mesh's parts: no colour of the file's.
  const parts = await drawnIn(page, 'parts', shaded);
  assert.deepEqual(tints(parts).teal, 0, 'Parts wears its own fills');
  await drawnIn(page, 'shaded', parts);
  // Preview, in Render's studio, keeps the file's colours too.
  await togglePreview(page, pane, true);
  await page.waitForFunction(() => window.__cadStage()?.studioGround);
  await waitFor(async () => { const now = tints(await capture(page)); return now.warm > 300 && now.teal > 300; }, 'Preview wears the file\'s colours');
  await togglePreview(page, pane, false);
  assert.deepEqual(errors, []);
});

test('Display\'s Detail, and Preview\'s, is how much each ray asks of the march: Full, Balanced, Fast; Reset puts Full back', async (t) => {
  served = { status: 200, body: GSL_TINTED };
  const { page, errors, pane } = await open(t);
  await ready(pane);
  const full = await drawnIn(page, 'shaded');
  await pane.locator('[data-navbar-view-controls] [data-display-settings]').click();
  const card = page.locator('[data-display-settings-card]');
  await card.waitFor();
  await card.locator('[data-settings-select="detail"]').click();
  const options = page.getByRole('menu').locator('[data-display-detail]');
  await options.first().waitFor();
  assert.deepEqual(await options.evaluateAll(items => items.map(item => item.getAttribute('data-display-detail'))), ['full', 'balanced', 'fast']);
  await options.nth(2).click();
  await page.waitForFunction(() => document.querySelector('[data-display-settings]')?.getAttribute('data-view-detail') === 'fast');
  // At the rungs and fewer steps, the same model: both bodies, as large.
  let last = await capture(page);
  await waitFor(async () => { const now = await capture(page); const still = same(now, last); last = now; return still; }, 'Fast is still');
  assert.ok(Math.abs(covered(last) - covered(full)) < 0.01, `Fast draws the same model: ${covered(last)} and ${covered(full)}`);
  await card.getByRole('button', { name: /^Reset/ }).click();
  await page.waitForFunction(() => document.querySelector('[data-display-settings]')?.getAttribute('data-view-detail') === 'full');
  await card.getByRole('button', { name: 'Close display settings', exact: true }).click();
  // Preview's Settings has the same row.
  await togglePreview(page, pane, true);
  await pane.locator('[data-preview-settings]').click();
  await page.locator('[data-preview-settings-panel] [data-settings-select="detail"]').waitFor();
  await togglePreview(page, pane, false);
  assert.deepEqual(errors, []);
});

async function togglePreview(page, pane, enter) {
  const press = pane.getByRole('button', { name: enter ? 'Preview' : 'Exit preview', exact: true });
  if (enter) await press.click(); else await pressInPreview(page, pane, press);
  await pane.getByRole('button', { name: enter ? 'Exit preview' : 'Preview', exact: true }).waitFor();
  await page.waitForFunction(() => !document.querySelector('[data-testid="one"] [data-preview-cover]')
    && document.querySelector('[data-testid="one"] [aria-busy="false"]'));
}

test('the field is lit by the stage as a mesh is, and Preview draws it in Render\'s studio, on its floor, at the values on screen', async (t) => {
  served = { status: 200, body: GSL_BALL };
  const { page, errors, pane } = await open(t);
  await ready(pane);
  assert.deepEqual(await pane.locator('[data-navbar-view-controls]').getByRole('button').evaluateAll(buttons => buttons.map(button => button.getAttribute('aria-label'))),
    ['Display', 'Preview'], 'the navbar\'s: Display, then Preview');
  // A draft on screen goes to Preview with it: the slider at its low end, the ball small.
  const at = drawnBox(await capture(page)).radius;
  const slider = await openParameters(pane);
  await slider.focus();
  await slider.press('Home');
  await waitFor(async () => drawnBox(await capture(page)).radius < at * 0.4, 'the ball shrinks to a radius of 2');
  // The ball as Preview draws it: the light surface over the studio's dark backdrop.
  const lit = image => { let count = 0; for (let at = 0; at < image.data.length; at += 4) if (image.data[at] + image.data[at + 1] + image.data[at + 2] > 450) count += 1; return count; };
  await togglePreview(page, pane, true);
  await page.waitForFunction(() => window.__cadStage()?.studioGround);
  const small = await capture(page);
  assert.ok(lit(small) > 200, `the ball is drawn in Preview, lit: ${lit(small)} pixels`);
  const middle = pixel(small, small.width / 2, small.height / 2);
  assert.ok(middle.every(value => value > 150), `the middle of Preview is the ball: ${middle}`);
  await togglePreview(page, pane, false);
  await page.waitForFunction(() => !window.__cadStage()?.studioGround);
  // At the slider's other end, Preview's ball is the larger: what it draws is the value on screen.
  await slider.press('End');
  await togglePreview(page, pane, true);
  await waitFor(async () => lit(await capture(page)) > lit(small) * 4, 'Preview draws the ball at its new radius');
  await togglePreview(page, pane, false);
  assert.deepEqual(errors, []);
});

test('a model gsl does not compile says why, in gsl\'s words', async (t) => {
  served = { status: 400, body: { error: '3:8: undefined identifier: nothing_named_this', hint: 'fix the model as gsl says' } };
  const { pane } = await open(t);
  await pane.getByText(/nothing_named_this/).first().waitFor();
});

// Every WebGL context the page makes, on a canvas or off one (the GPU device's), and every draw of the field's shader.
function countContexts() {
  const contexts = [];
  window.cadContexts = contexts;
  window.cadFieldDraws = 0;
  for (const Canvas of [HTMLCanvasElement, OffscreenCanvas]) {
    const getContext = Canvas.prototype.getContext;
    Canvas.prototype.getContext = function (type, ...rest) {
      const context = getContext.call(this, type, ...rest);
      if (context && /webgl/.test(type) && !contexts.includes(context)) contexts.push(context);
      return context;
    };
  }
  const proto = WebGL2RenderingContext.prototype;
  const { useProgram, drawArrays } = proto;
  const field = new WeakMap();
  proto.useProgram = function (program) {
    if (program && !field.has(program)) field.set(program, (this.getAttachedShaders(program) || []).some(shader => /gsl_march/.test(this.getShaderSource(shader))));
    this.cadField = Boolean(program && field.get(program));
    return useProgram.call(this, program);
  };
  proto.drawArrays = function (...args) {
    if (this.cadField && !this.isContextLost()) window.cadFieldDraws += 1;
    return drawArrays.apply(this, args);
  };
}
const DEVICE_TITLE = 'This device can’t draw this GSL model';
const frames = page => page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(resolve)))));

// A device whose WebGL context is lost while it runs omega's shader of the field (an iPhone's GPU process gives up on
// it) cannot draw the model: the view says so, once, and stops there. It makes no context again and draws the field no
// more, by itself or when the browser restores the context it lost, throws nothing and tells no one it is restoring;
// Try again reloads the view, once.
test('a context lost while the field is drawn is a model this device cannot draw: said once, no retry, Try again reloads the view', async (t) => {
  served = { status: 200, body: field() };
  const { page, errors, pane } = await open(t, countContexts);
  await ready(pane);
  const made = await page.evaluate(() => window.cadContexts.length);
  assert.ok(await page.evaluate(() => window.cadFieldDraws) > 0, 'the field is drawn');
  const drawn = await page.evaluate(() => {
    window.cadLose = window.cadContexts[0].getExtension('WEBGL_lose_context');
    window.cadLose.loseContext();
    return window.cadFieldDraws;
  });
  const card = pane.getByRole('alert');
  await card.getByText(DEVICE_TITLE).waitFor();
  assert.match(await card.innerText(), /lost the WebGL context while running the model’s shader\.[\s\S]*The model itself is fine: open it in a desktop browser, or use `cad gsl snapshot` or `cad gsl export`\./);
  // The browser restores the context it lost: the view under the card is made again, with no field on it.
  await page.evaluate(() => window.cadLose.restoreContext());
  await page.waitForFunction(() => !window.cadContexts[0].isContextLost());
  await frames(page);
  assert.equal(await page.evaluate(() => window.cadContexts.length), made, 'no context is made again');
  assert.equal(await page.evaluate(() => window.cadFieldDraws), drawn, 'the field is drawn no more');
  assert.equal(await pane.getByText('WebGL context was lost. Restoring the viewer...').count(), 0);
  assert.equal(await card.getByText(DEVICE_TITLE).count(), 1, 'the card stands');
  assert.deepEqual(errors, []);
  // Try again: the view again, the field drawn.
  await card.getByRole('button', { name: 'Try again' }).click();
  await pane.getByText(DEVICE_TITLE).waitFor({ state: 'detached' });
  await page.waitForFunction(count => window.cadFieldDraws > count, drawn);
  assert.deepEqual(errors, []);
});

// A shader this GPU cannot link is drawn around by nothing either: the view says the device cannot draw the model.
test('a field whose shader this GPU cannot compile is a model this device cannot draw, said once', async (t) => {
  served = { status: 200, body: field({ key: 'broken', code: LIBRARY.replace('length(p) - gsl_host.r', 'length(p) - gsl_host.radius') }) };
  const { page, pane, errors } = await open(t, countContexts);
  const card = pane.getByRole('alert');
  await card.getByText(DEVICE_TITLE).waitFor();
  assert.match(await card.innerText(), /couldn’t compile the model’s shader/);
  const drawn = await page.evaluate(() => window.cadFieldDraws);
  await frames(page);
  assert.equal(await page.evaluate(() => window.cadFieldDraws), drawn, 'nothing is drawn with it again');
  // three says what the driver said, as it does of any shader; nothing is thrown.
  assert.ok(errors.every(error => /Shader Error/.test(error)), errors.join('\n'));
});
