import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { readFileSync } from 'node:fs';
import { readFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { harnessBundle } from '../harness/bundle.mjs';
import { chromium } from 'playwright';
import { PNG } from 'pngjs';

// The robot renderer over the local-files host (`@cad/core`'s `openLocalDocument`): a robot description and the
// mesh it names, held in the page, resolved there with no engine behind it, drawn and posed. This server answers
// nothing of a CAD API; it hands the page the files (`/local/files.json` and each file), as a person's drop would.

const FIXTURES = new URL('./__fixtures__/', import.meta.url);
const FILES = ['arm.urdf', 'arm.srdf', 'meshes/head.glb'];
const HARNESS_SIZE = '<style>#root > div { width: 800px !important; height: 500px !important; }</style>';

let server, browser;
const requests = [];
before(async () => {
  const { bundle } = await harnessBundle();
  const css = await readFile(new URL('../../../dist/styles.css', import.meta.url));
  server = createServer((request, response) => {
    const url = new URL(request.url, 'http://test');
    requests.push(url.pathname);
    if (url.pathname === '/harness.js') { response.setHeader('Content-Type', 'text/javascript'); response.end(bundle); }
    else if (url.pathname === '/styles.css') { response.setHeader('Content-Type', 'text/css'); response.end(css); }
    else if (url.pathname === '/local/files.json') { response.setHeader('Content-Type', 'application/json'); response.end(JSON.stringify(FILES)); }
    else if (url.pathname.startsWith('/local/') && FILES.includes(decodeURIComponent(url.pathname.slice('/local/'.length)))) {
      response.end(readFileSync(new URL(decodeURIComponent(url.pathname.slice('/local/'.length)), FIXTURES)));
    } else if (url.pathname === '/two/api/v1/documents') {
      // The harness's second pane is an engine's client, which reads its empty catalog once: the pane under test is the first.
      response.setHeader('Content-Type', 'application/json'); response.end(JSON.stringify({ documents: [] }));
    } else if (url.pathname.startsWith('/one/') || url.pathname.startsWith('/two/') || url.pathname.startsWith('/api/')) { response.statusCode = 404; response.end(); }
    else if (/\.(woff2|ttf|stl|glb|json)$/.test(url.pathname)) { response.statusCode = 404; response.end(); }
    else {
      response.setHeader('Content-Type', 'text/html');
      response.end(`<!doctype html><html><head><title>Host</title><link rel="stylesheet" href="/styles.css">${HARNESS_SIZE}</head><body><div id="root"></div><script type="module" src="/harness.js"></script></body></html>`);
    }
  });
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve); });
  browser = await chromium.launch({ headless: true, args: (process.platform === 'darwin' && process.env.CAD_TEST_SWIFTSHADER !== '1') ? ['--use-angle=metal'] : ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
});
after(async () => {
  await browser?.close();
  if (server) await new Promise(resolve => server.close(resolve));
});

test('a robot description held in the page is resolved there, drawn with its link mesh and posed by its joints, with no engine', async (t) => {
  const context = await browser.newContext({ viewport: { width: 800, height: 500 }, deviceScaleFactor: 1 });
  t.after(() => context.close());
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.addInitScript(() => { window.Worker = undefined; });
  await page.goto(`http://127.0.0.1:${server.address().port}/?local=arm.srdf`, { waitUntil: 'commit' });
  const pane = page.getByTestId('one');
  await pane.locator('[aria-busy="false"] canvas').first().waitFor();
  await page.waitForFunction(() => window.cadHarness?.a.controller?.readState().loading === false && window.__robotLinks?.().length > 0);
  const links = async () => Object.fromEntries((await page.evaluate(() => window.__robotLinks())).map(({ link, matrixWorld }) => [link, matrixWorld]));
  const rest = await links();
  assert.deepEqual(Object.keys(rest).sort(), ['base', 'base_footprint', 'camera', 'carriage', 'finger_left', 'finger_right', 'head', 'upper_arm']);
  // It drew: the viewport's pixels are not one colour.
  const base64 = await page.evaluate(async () => {
    const data = new Uint8Array(await (await window.cadHarness.a.controller.capture()).arrayBuffer());
    let binary = ''; for (const byte of data) binary += String.fromCharCode(byte);
    return btoa(binary);
  });
  const picture = PNG.sync.read(Buffer.from(base64, 'base64'));
  const colours = new Set();
  for (let at = 0; at < picture.data.length && colours.size < 8; at += 4 * 97) colours.add(picture.data.readUInt32BE(at));
  assert.ok(colours.size > 4, 'the robot is drawn');

  // The SRDF's home is the opening (shoulder -0.5 rad); typing the shoulder's value turns its link about +Y.
  await pane.locator('[data-navbar-panel="left"]').first().waitFor();
  const pill = pane.locator('[data-navbar-panel="left"][aria-expanded="false"]');
  if (await pill.count()) await pill.click();
  const tab = pane.locator('[data-flat-panel]').getByRole('tab', { name: /^Joints(, changed)?$/ });
  await tab.click();
  const field = page.getByLabel('shoulder value in deg', { exact: true });
  assert.ok(Math.abs(Number(await field.inputValue()) - (-0.5 * 180 / Math.PI)) < 0.05, 'the home state opens');
  await field.fill('30');
  await field.press('Enter');
  await page.waitForFunction(() => {
    const arm = window.__robotLinks().find(({ link }) => link === 'upper_arm');
    return Math.abs(arm.matrixWorld[0] - Math.cos(Math.PI / 6)) < 1e-6;
  });
  const posed = await links();
  // Row-major: about +Y by 30 degrees, at the shoulder (0.2 m above the base, in the page's millimetres).
  assert.ok(Math.abs(posed.upper_arm[2] - Math.sin(Math.PI / 6)) < 1e-6, JSON.stringify(posed.upper_arm));
  assert.deepEqual(posed.base, rest.base, 'the base stays');
  assert.deepEqual(posed.head, rest.head, 'a link the shoulder does not carry stays');
  assert.deepEqual(errors, []);
  assert.ok(!requests.some(path => path.startsWith('/api/') || path.startsWith('/one/')), `no engine is asked: ${requests.join(' ')}`);
});
