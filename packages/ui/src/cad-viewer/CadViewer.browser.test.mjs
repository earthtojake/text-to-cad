import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createServer } from 'node:http';
import { build } from 'esbuild';
import { chromium } from 'playwright';
import { acceptEventSocket } from '../renderers/harness/eventSocket.mjs';

// The viewer a host composes (`CadViewer`, `harness/index.tsx`) over the engine's API as this server answers it: a
// project of one folder of STL files, each a document a page opens by its path or its id, what a page records of it (the
// time it was opened, which the home's default order, Last activity, reads), and the one socket of events that says
// when a file goes or comes back and when the home changed.
const ROOT = '/work/proj';
const PROJECT = { id: 'p1', name: 'proj', root: ROOT, created: 1, opened: 1, missing: false };
// A tetrahedron, binary STL: four triangles.
function stl(size) {
  const corners = [[[0, 0, 0], [size, 0, 0], [0, size, 0]], [[0, 0, 0], [0, size, 0], [0, 0, size]], [[0, 0, 0], [0, 0, size], [size, 0, 0]], [[size, 0, 0], [0, 0, size], [0, size, 0]]];
  const bytes = Buffer.alloc(84 + corners.length * 50);
  bytes.writeUInt32LE(corners.length, 80);
  corners.forEach((triangle, index) => triangle.flat().forEach((value, at) => bytes.writeFloatLE(value, 84 + index * 50 + 12 + at * 4)));
  return bytes;
}

let server, browser, temporary, bundle, css;
// When the folder was last read, and each open the page recorded, as steps of one count of what the server did, in the
// order it did them (two in the same millisecond still in order): a record the folder was read after is a step before it.
let steps = 0;
let folderRead = 0;
// The folder's files, by name: when each was last opened (null: never) and last changed, in seconds.
let files;
// The home's revision, a step at each open the page records; and the page's sockets of events, each with what it names
// and what it was last told of each.
let revision = 1;
const streams = new Set();
const fresh = () => {
  files = new Map(['alpha', 'bravo', 'charlie', 'delta'].map((name, index) => [`${name}.stl`, { opened: null, updated: 1000 - index * 10, bytes: stl(10 + index) }]));
};
const pathOf = name => `${ROOT}/${name}`;
const IDS = ['alpha', 'bravo', 'charlie', 'delta'].map((name, index) => [`${name}.stl`, `00000000-0000-5000-8000-00000000000${index + 1}`]);
const idOf = name => IDS.find(([each]) => each === name)[1];
const nameOf = id => IDS.find(([, each]) => each === id)?.[0] ?? null;
const PLACE = `project/${PROJECT.id}`;
// A row of the home, as the engine lists one (`GET /api/home`).
const row = name => {
  const file = files.get(name);
  return { id: idOf(name), kind: 'stl', name, path: pathOf(name), project: { id: PROJECT.id, path: name }, folder: false, gone: false,
    version: `f-${name}`, size: file.bytes.length, updated: file.updated, opened: file.opened, starred: false, picture: null, parts: null };
};
const named = path => [...files.keys()].find(name => pathOf(name) === path) ?? null;
// A file's document as the engine reads it (`GET /api/documents`): its one file, by its name, and where it is.
const documentRead = name => ({ id: idOf(name), kind: 'stl', name, version: `v-${name}`, files: [{ name, size: files.get(name).bytes.length, version: `f-${name}` }],
  exports: [], local: { path: pathOf(name), project: { id: PROJECT.id, name: PROJECT.name, root: ROOT, folder: '' } } });
// What a socket is told now: each document it names, by its version or as gone, and the home's places by their
// revision, in one batch where any is news to it.
let cursors = 0;
function tell(stream) {
  const events = [];
  const say = (event, key, data) => {
    const said = JSON.stringify(data);
    if (stream.told.get(key) === said) return;
    stream.told.set(key, said);
    events.push({ event, data });
  };
  for (const id of stream.documents) {
    const name = nameOf(id);
    say('document', `document:${id}`, name && files.has(name) ? { id, version: `v-${name}`, files: documentRead(name).files, gone: false } : { id, gone: true });
  }
  for (const place of stream.places) say('home', `home:${place}`, { place, revision: `r${revision}` });
  if (events.length) stream.socket.send({ events, cursor: `c${++cursors}` });
}
let telling = null;

before(async () => {
  temporary = await mkdtemp(join(tmpdir(), 'text-to-cad-cad-viewer-browser-'));
  await build({ entryPoints: [fileURLToPath(new URL('./harness/index.tsx', import.meta.url))], outfile: join(temporary, 'harness.js'), bundle: true,
    format: 'esm', platform: 'browser', conditions: ['production'], jsx: 'automatic', target: 'es2022',
    loader: { '.webp': 'dataurl', '.avif': 'dataurl', '.woff2': 'dataurl', '.svg': 'dataurl' } });
  bundle = await readFile(join(temporary, 'harness.js'));
  css = Buffer.concat([await readFile(fileURLToPath(new URL('../../dist/styles.css', import.meta.url))),
    await readFile(join(temporary, 'harness.css')).catch(() => Buffer.alloc(0))]);
  // A file deleted or put back by a test is told to every socket naming it, as the engine's watch of the disk tells it.
  telling = setInterval(() => { for (const stream of streams) tell(stream); }, 50);
  server = createServer((request, response) => {
    const url = new URL(request.url, 'http://test');
    const json = (body, status = 200) => { response.statusCode = status; response.setHeader('Content-Type', 'application/json'); response.end(JSON.stringify(body)); };
    const body = () => new Promise(resolve => { let text = ''; request.on('data', chunk => { text += chunk; }); request.on('end', () => resolve(JSON.parse(text || '{}'))); });
    const route = url.pathname;
    if (route === '/harness.js') { response.setHeader('Content-Type', 'text/javascript'); response.end(bundle); return; }
    if (route === '/styles.css') { response.setHeader('Content-Type', 'text/css'); response.end(css); return; }
    if (!route.startsWith('/api/')) {
      response.setHeader('Content-Type', 'text/html');
      response.end('<!doctype html><html><head><link rel="stylesheet" href="/styles.css"><style>body { margin: 0 }</style></head><body><div id="root"></div><script type="module" src="/harness.js"></script></body></html>');
      return;
    }
    // A document's read, by its path or its id, and its file's bytes by its name: a file deleted is not there.
    if (route === '/api/documents') {
      const name = named(url.searchParams.get('path'));
      if (name) json(documentRead(name)); else json({ error: `no CAD file at ${url.searchParams.get('path')}` }, 404);
      return;
    }
    const document = /^\/api\/documents\/([^/]+)(\/file)?$/.exec(route);
    if (document) {
      const name = nameOf(document[1]);
      if (!name || !files.has(name)) { json({ error: `no document ${document[1]} is here`, ...(name ? { path: pathOf(name) } : {}) }, 404); return; }
      if (!document[2]) { json(documentRead(name)); return; }
      if (url.searchParams.get('name') !== name) { json({ error: 'no such file' }, 404); return; }
      response.setHeader('Content-Type', 'application/octet-stream');
      response.setHeader('x-cad-version', `f-${name}`);
      response.end(files.get(name).bytes);
      return;
    }
    // The home: the project's one folder, its files by their last activity; Recents, the files opened.
    if (route === '/api/home' && request.method === 'GET') {
      const place = url.searchParams.get('place');
      const words = (url.searchParams.get('q') || '').trim();
      const read = rows => json({ place, q: words || null, rows, recent: [], projects: [PROJECT], truncated: false, revision: words ? null : `r${revision}` });
      if (place === PLACE) { folderRead = ++steps; read([...files.keys()].filter(name => !words || name.includes(words)).map(row)); return; }
      if (place === 'recents') { read([...files.keys()].filter(name => files.get(name).opened).map(row)); return; }
      read([]);
      return;
    }
    if (route === '/api/home' && request.method === 'POST') {
      void body().then(({ action, id }) => {
        const name = nameOf(id);
        if (!name || !files.has(name)) { json({ error: `no document ${id} is here` }, 404); return; }
        if (action === 'opened') { files.get(name).opened = Date.now() / 1000; files.get(name).recorded = ++steps; revision += 1; }
        json({ row: row(name) });
      });
      return;
    }
    if (route === '/api/server') {
      json({ instance: 'i1', identityToken: 't1', release: '0.0.0', update: null, notices: [], platform: 'linux',
        capabilities: { pick: false, pickAny: false, reveal: false, link: false, activity: false, account: false, projects: true, openIn: true } });
      return;
    }
    json({ error: 'not found' }, 404);
  });
  // The engine's one socket of events: what the page says it watches, told now (an empty batch where it is no news)
  // and at each change.
  server.on('upgrade', (request, socket, head) => {
    const stream = { socket: null, documents: [], places: [], told: new Map() };
    stream.socket = acceptEventSocket(request, socket, head, (message) => {
      if (message?.watch) {
        stream.documents = [...(message.watch.documents ?? [])];
        stream.places = [...(message.watch.places ?? [])];
      }
      const before = cursors;
      tell(stream);
      if (cursors === before) stream.socket.send({ events: [], cursor: `c${cursors}` });
    });
    if (!stream.socket) { socket.destroy(); return; }
    streams.add(stream);
    stream.socket.onClose(() => streams.delete(stream));
  });
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve); });
  browser = await chromium.launch({ headless: true, args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
});
after(async () => {
  clearInterval(telling);
  for (const stream of streams) stream.socket.close();
  await browser?.close();
  if (server) await new Promise(resolve => server.close(resolve));
  if (temporary) await rm(temporary, { recursive: true, force: true });
});

async function open(t, file) {
  fresh();
  const page = await browser.newPage({ viewport: { width: 1000, height: 640 }, deviceScaleFactor: 1 });
  t.after(() => page.close().catch(() => {}));
  page.setDefaultTimeout(20_000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.addInitScript(() => { window.Worker = undefined; });
  await page.goto(`http://127.0.0.1:${server.address().port}/${file ? `?file=${encodeURIComponent(file)}` : ''}`);
  return { page, errors };
}
// The document on screen, by the navbar's name, once its view is up.
const onScreen = (page, name) => page.waitForFunction(expected => document.querySelector('[data-file-name]')?.textContent?.trim() === expected
  && Boolean(document.querySelector('canvas')), name);
// Until `condition` holds, asked again every 50ms.
async function until(condition) { while (!condition()) await new Promise(resolve => setTimeout(resolve, 50)); }
// The page has recorded `name` opened and, told the home changed, read its folder since, so the folder's order now puts it first, and drawn that.
async function readAgain(page, name) {
  await until(() => files.get(name).recorded && folderRead > files.get(name).recorded);
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
}
// A key pressed in the view, as a person presses it with the pointer over the model: the view has the keyboard.
async function press(page, key) {
  const box = await page.locator('canvas').first().boundingBox();
  await page.mouse.click(box.x + 12, box.y + box.height - 12);
  await page.keyboard.press(key);
}

// A file deleted or moved while it is on screen is gone at once, whatever its kind's renderer watches: as the engine's
// events say it is gone, the page says that file is not there, by its path, with its project's name still
// before it (the way back to its folder) and nothing to report; put back, it opens again by itself.
test('a document deleted while it is on screen says its file is not there, keeps its project, and opens again once it is back', async (t) => {
  const { page, errors } = await open(t, pathOf('bravo.stl'));
  await onScreen(page, 'bravo.stl');
  const kept = files.get('bravo.stl');
  files.delete('bravo.stl');
  const said = page.getByText('File does not exist', { exact: true });
  await said.waitFor({ timeout: 6000 });
  assert.equal(await page.getByText(pathOf('bravo.stl'), { exact: true }).count(), 1, 'the file, by its path');
  assert.equal(await page.locator('[data-navbar-project]').innerText().then(text => text.replace(/\s+/g, ' ').trim()), 'proj /', 'its project still before it');
  assert.equal(await page.locator('[data-file-name]').innerText(), 'bravo.stl');
  assert.equal(await page.getByRole('button', { name: /Report/ }).count(), 0, 'nothing to report: it is not a fault of the viewer');
  files.set('bravo.stl', kept);
  await onScreen(page, 'bravo.stl');
  await said.waitFor({ state: 'detached' });
  assert.deepEqual(errors, []);
});

// `[` and `]` step through the folder in the order its page listed it when the person came to its documents, held while
// they stay among them: opening a document moves it first under Last activity, the default order, so an order taken
// again at each step walked back and forth between two documents and left the one just opened with no previous.
test('[ and ] walk the whole folder once under the default order, which opening a document does not change', async (t) => {
  const { page, errors } = await open(t, pathOf('alpha.stl'));
  // Opened by its address: the folder as it is first read, the document just opened first (Last activity).
  await onScreen(page, 'alpha.stl');
  await readAgain(page, 'alpha.stl');
  for (const name of ['bravo.stl', 'charlie.stl', 'delta.stl']) {
    await press(page, ']');
    await onScreen(page, name);
    await readAgain(page, name);
  }
  assert.deepEqual(await page.evaluate(() => window.cadHarness.shows.slice()), ['bravo.stl', 'charlie.stl', 'delta.stl'].map(idOf));
  // The last: no next. Back with [.
  await press(page, ']');
  await press(page, '[');
  await onScreen(page, 'charlie.stl');
  await readAgain(page, 'charlie.stl');
  await press(page, '[');
  await onScreen(page, 'bravo.stl');
  assert.deepEqual(await page.evaluate(() => window.cadHarness.shows.slice(3)), ['charlie.stl', 'bravo.stl'].map(idOf));

  // From the folder's page: the order it lists, as the person saw it there, whatever the open does to it.
  await page.locator('[data-navbar-project]').getByRole('button').first().click();
  const cards = page.locator('main li a, main li button').filter({ hasText: '.stl' });
  await page.getByRole('heading', { level: 1, name: /proj/ }).waitFor();
  await page.waitForFunction(() => document.querySelectorAll('main li').length >= 4);
  const listed = await page.locator('main li').evaluateAll(items => items.map(item => item.textContent.match(/[a-z]+\.stl/)?.[0]).filter(Boolean));
  assert.equal(listed.length, 4, `the folder's four documents in ${listed}`);
  const third = listed[2];
  await cards.filter({ hasText: third }).first().click();
  await onScreen(page, third);
  await readAgain(page, third);
  await press(page, '[');
  await onScreen(page, listed[1]);
  await press(page, ']');
  await onScreen(page, third);
  await press(page, ']');
  await onScreen(page, listed[3]);
  assert.deepEqual(errors, []);
});
