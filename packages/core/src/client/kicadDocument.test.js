// A KiCad board or schematic drawn in the page from its project's files, on every host: files held in the page
// (`openLocalDocument`), a view bundle's `files/` (a share's), and an engine's routes (`createCadClient`: the project's
// listing, each file, the version wait). The payload is the reader's own (`lib/kicad`), held to the engine's by the
// parity fixtures; what these hold is which files each host hands it, and that no host is asked for a plot.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync, readdirSync } from 'node:fs';
import test from 'node:test';
import { createCadClient } from './client.js';
import { openViewBundle, viewBundleMemorySource } from './bundle.js';
import { openLocalDocument } from './localFiles.js';
import { plotKicadFiles } from '../lib/kicad/plotFiles.js';
import { assertPayloadEqual } from '../lib/kicad/harness/payloadEqual.js';

const FIXTURES = new URL('../lib/kicad/harness/fixtures/', import.meta.url);
/** A fixture folder's files, by name, as bytes. */
const folder = name => new Map(readdirSync(new URL(`${name}/`, FIXTURES)).filter(file => /\.kicad_/.test(file))
  .map(file => [file, new Uint8Array(readFileSync(new URL(`${name}/${file}`, FIXTURES)))]));
const expected = path => new URL(path, FIXTURES);
const encode = text => new TextEncoder().encode(text);
const sha = bytes => createHash('sha256').update(bytes).digest('hex');

/** The page's reader, run here (Node runs no page Worker), counting what it was handed. */
function inPlace() {
  const asked = [];
  return { asked, plot: async (request) => { asked.push(request); return plotKicadFiles(request); } };
}

test('a board in hand is plotted from the board and the .kicad_pro beside it, and nothing else, with no 3D', async () => {
  const files = new Map([...folder('parts')].map(([name, bytes]) => [`boards/${name}`, bytes]));
  files.set('boards/notes.kicad_pcb.bak', encode('not read'));
  files.set('boards/other.kicad_pro', encode('{}'));
  const reader = inPlace();
  const client = await openLocalDocument({ path: 'boards/parts.kicad_pcb', files, kicadPlotter: reader });
  assert.equal(client.file, '/parts.kicad_pcb');
  assertPayloadEqual(await client.plotPayload(client.file), expected('parts/parts.plot.json'));
  const kicad = await client.kicadDocument(client.file);
  const read = await kicad.read();
  assert.deepEqual([read.path, [...read.files.keys()].sort()], ['boards/parts.kicad_pcb', ['boards/parts.kicad_pcb', 'boards/parts.kicad_pro']]);
  assert.equal(kicad.next, undefined, 'files in hand do not change');
  assert.equal(client.boardModels, undefined, 'no 3D models table: a board in hand is drawn in 2D');
  assert.equal(reader.asked[0].kind, 'kicad_pcb');
  client.dispose();
});

test('a schematic in hand finds its root as the reader does, and every sheet of its hierarchy, from any sheet', async () => {
  const files = folder('divider');
  files.set('stray.kicad_sch', files.get('load.kicad_sch'));
  for (const given of [{ files }, { read: async path => files.get(path) ?? null, list: () => files.keys() },
    { read: async path => files.get(path) ?? null }]) {
    const client = await openLocalDocument({ path: 'divider.kicad_sch', ...given, kicadPlotter: inPlace() });
    assertPayloadEqual(await client.plotPayload(client.file), expected('divider/divider.plot.json'));
    assert.deepEqual([...(await (await client.kicadDocument(client.file)).read()).files.keys()].sort(),
      ['divider.kicad_pro', 'divider.kicad_sch', 'load.kicad_sch'], 'never the sheet no sheet draws');
    client.dispose();
  }
  // Opened at the sheet it draws, the hierarchy is the root's, and a sheet is drawn alone without the index.
  const client = await openLocalDocument({ path: 'load.kicad_sch', files, kicadPlotter: inPlace() });
  assertPayloadEqual(await client.plotPayload(client.file, { sheet: '/Load/', index: false }), expected('divider/divider.load.plot.json'));
  client.dispose();
});

test('a board that is no UTF-8 text is refused as the engine refused it, and the reader\'s refusal is its own', async () => {
  const bytes = new Uint8Array([...encode('(kicad_pcb (version 20240108) (gr_text "'), 0xff, ...encode('"))')]);
  const client = await openLocalDocument({ path: 'bad.kicad_pcb', files: { 'bad.kicad_pcb': bytes }, kicadPlotter: inPlace() });
  await assert.rejects(client.plotPayload(client.file), { name: 'PlotError', message: 'bad.kicad_pcb is not a readable KiCad board: it is not UTF-8 text' });
  const broken = await openLocalDocument({ path: 'b.kicad_pcb', files: { 'b.kicad_pcb': encode('(kicad_pcb') }, kicadPlotter: inPlace() });
  await assert.rejects(broken.plotPayload(broken.file), { name: 'PlotError', message: /^b\.kicad_pcb is not a readable KiCad board/ });
  // A project file that is not UTF-8 is no project's settings, as the engine's reader caught it: the board still plots.
  const files = folder('parts');
  files.set('parts.kicad_pro', new Uint8Array([0xff, 0xfe]));
  const plotted = await openLocalDocument({ path: 'parts.kicad_pcb', files, kicadPlotter: inPlace() });
  assert.equal((await plotted.plotPayload(plotted.file)).kind, 'board');
  client.dispose(); broken.dispose(); plotted.dispose();
});

test("a share's view holds the project's files, which the page plots, and no plot", async () => {
  const project = folder('divider');
  const files = Object.fromEntries([...project].map(([name, bytes]) => [`files/proj/${name}`, bytes]));
  const listed = Object.fromEntries(Object.entries(files).map(([path, bytes]) => [path, { bytes: bytes.byteLength, sha256: sha(bytes), type: 'text/plain' }]));
  const document = { id: '5b1a2f2c-2b65-5151-8299-282973f2a9fc', kind: 'kicad_sch', name: 'load.kicad_sch', version: 'v1', file: 'files/proj/load.kicad_sch' };
  const asked = [];
  const held = viewBundleMemorySource({ ...files, 'manifest.json': encode(JSON.stringify({ format: 'view-bundle/1', document, files: listed })) });
  const client = await openViewBundle({ read: (path, options) => { asked.push(path); return held.read(path, options); } });
  const kicad = await client.kicadDocument(client.file);
  assert.equal(kicad.next, undefined);
  // The bundle's reader is the page's; a stand-in shows what it is handed.
  const reader = inPlace();
  const { payload, version } = await (await import('./kicadDocument.js')).kicadDocument({ ...kicad, plotter: reader }).plot({ sheet: '/Load/', index: false });
  assertPayloadEqual(payload, expected('divider/divider.load.plot.json'));
  assert.equal(version, 'v1');
  assert.deepEqual([reader.asked[0].path, reader.asked[0].files.map(([path]) => path).sort()],
    ['proj/load.kicad_sch', ['proj/divider.kicad_pro', 'proj/divider.kicad_sch', 'proj/load.kicad_sch']]);
  // Read once, the manifest first, then the project's files: no plot.json, no sheets/.
  await kicad.plot({ sheet: '/', index: false }).catch(() => {});
  assert.deepEqual(asked, ['manifest.json', ...Object.keys(files).sort()]);
  client.dispose();
});

test('an engine lists the project, sends each file, and a file at the version read before is not read again', async () => {
  const board = folder('parts');
  let project = board.get('parts.kicad_pro');
  let stamp = 1;
  const asked = [];
  const api = '/api/v1/documents/kicad_pcb/d1';
  const files = () => [{ name: 'parts.kicad_pcb', version: '1-1', bytes: board.get('parts.kicad_pcb').byteLength },
    { name: 'parts.kicad_pro', version: `${stamp}-2`, bytes: project.byteLength }];
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (url, options = {}) => {
    const { pathname, searchParams } = new URL(url);
    asked.push(`${options.method || 'GET'} ${pathname}${searchParams.size ? `?${searchParams}` : ''}`);
    if (options.method === 'POST') return Response.json({ id: 'd1', kind: 'kicad_pcb', api }, { status: 201 });
    if (pathname === `${api}/project`) return Response.json({ version: `v${stamp}`, document: 'parts.kicad_pcb', files: files() });
    if (pathname === `${api}/source`) {
      const name = searchParams.get('name');
      const entry = files().find(each => each.name === name);
      return new Response(name === 'parts.kicad_pro' ? project : board.get(name), { headers: { 'x-cad-version': entry.version } });
    }
    if (pathname === '/api/v1/documents/d1/version') return Response.json({ version: `v${stamp}`, building: null, failed: null, progress: null, parameters: null });
    return new Response('{}', { status: 404 });
  } });
  const reader = inPlace();
  const kicad = await client.kicadDocument('/boards/parts.kicad_pcb');
  const plot = (await import('./kicadDocument.js')).kicadDocument({ ...kicad, plotter: reader });
  const first = await plot.plot();
  assertPayloadEqual(first.payload, expected('parts/parts.plot.json'));
  assert.equal(first.version, 'v1');
  // The project file changes: its listing says so, and only it is read again.
  stamp = 2;
  project = encode('{}');
  const again = await plot.plot();
  assert.equal(again.version, 'v2');
  assert.equal(new TextDecoder().decode(reader.asked[1].files.find(([path]) => path === 'parts.kicad_pro')[1]), '{}');
  assert.equal((await kicad.next('v1', { wait: 0 })).version, 'v2');
  assert.deepEqual(asked, ['POST /api/v1/documents', `GET ${api}/project`, `GET ${api}/source?name=parts.kicad_pcb`,
    `GET ${api}/source?name=parts.kicad_pro`, `GET ${api}/project`, `GET ${api}/source?name=parts.kicad_pro`,
    'GET /api/v1/documents/d1/version?after=v1&wait=0']);
  assert.equal(asked.some(line => /\/plot\b/.test(line)), false, 'no plot is asked of the engine');
  client.dispose();
});

test('a sheet outside the document\'s folder is drawn from the name each host gives it, and as not there by one that has none', async () => {
  const project = folder('divider');
  const root = encode(new TextDecoder().decode(project.get('divider.kicad_sch')).replace('"Sheetfile" "load.kicad_sch"', '"Sheetfile" "../common/load.kicad_sch"'));
  const sheet = project.get('load.kicad_sch');
  const pageOf = (payload, path) => payload.sheets.find(page => page.path === path);
  const golden = JSON.parse(readFileSync(expected('divider/divider.load.plot.json'), 'utf8')).sheets[0];
  const drawn = (payload) => {
    assert.deepEqual(payload.warnings, []);
    assert.deepEqual(pageOf(payload, '/Load/').layers, golden.layers, 'the outside sheet drawn as it is drawn inside');
  };
  // An engine lists it by its path from the document's folder (`viewer/kicad_project.py`), and sends it by that name.
  const api = '/api/v1/documents/kicad_sch/d1';
  const listed = [['divider.kicad_sch', root], ['../common/load.kicad_sch', sheet], ['divider.kicad_pro', project.get('divider.kicad_pro')]];
  const engine = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, kicadPlotter: inPlace(), fetch: async (url, options = {}) => {
    const { pathname, searchParams } = new URL(url);
    if (options.method === 'POST') return Response.json({ id: 'd1', kind: 'kicad_sch', api }, { status: 201 });
    if (pathname === `${api}/project`) {
      return Response.json({ version: 'v1', document: 'divider.kicad_sch', root: 'divider.kicad_sch',
        files: listed.map(([name, bytes]) => ({ name, version: '1-1', bytes: bytes.byteLength })) });
    }
    const found = listed.find(([name]) => name === searchParams.get('name'));
    return found ? new Response(found[1], { headers: { 'x-cad-version': '1-1' } }) : new Response('{}', { status: 404 });
  } });
  drawn(await engine.plotPayload('/w/proj/divider.kicad_sch', { sheet: null }));
  // A share holds it at its path among the share's files, the root's folder one of them.
  const shared = { 'files/proj/divider.kicad_sch': root, 'files/proj/divider.kicad_pro': project.get('divider.kicad_pro'), 'files/common/load.kicad_sch': sheet };
  const document = { id: '5b1a2f2c-2b65-5151-8299-282973f2a9fc', kind: 'kicad_sch', name: 'divider.kicad_sch', version: 'v1', file: 'files/proj/divider.kicad_sch' };
  const manifest = { format: 'view-bundle/1', document, files: Object.fromEntries(Object.entries(shared).map(([path, bytes]) => [path, { bytes: bytes.byteLength, sha256: sha(bytes), type: 'text/plain' }])) };
  const share = await openViewBundle(viewBundleMemorySource({ ...shared, 'manifest.json': encode(JSON.stringify(manifest)) }));
  const { kicadDocument } = await import('./kicadDocument.js');
  drawn((await kicadDocument({ ...(await share.kicadDocument(share.file)), plotter: inPlace() }).plot()).payload);
  // Files in hand hold no file past their folder: the sheet is not there, the rest is drawn, and no read asks for it.
  const asked = [];
  const held = new Map([['divider.kicad_sch', root], ['divider.kicad_pro', project.get('divider.kicad_pro')]]);
  const local = await openLocalDocument({ path: 'divider.kicad_sch', read: async (path) => { asked.push(path); return held.get(path) ?? null; },
    kicadPlotter: inPlace() });
  const alone = await local.plotPayload(local.file);
  assert.deepEqual(alone.warnings, ['/: the sheet Load names ../common/load.kicad_sch, which is not there']);
  assert.equal(pageOf(alone, '/Load/') !== undefined, true, 'its page is still there, drawn empty');
  assert.equal(asked.some(path => path.includes('..')), false, asked.join(', '));
  engine.dispose(); share.dispose(); local.dispose();
});

test("a file written as it was read has the engine's listing asked again, and a refusal is the engine's own", async () => {
  const board = folder('blinky').get('blinky.kicad_pcb');
  let listings = 0;
  const api = '/api/v1/documents/kicad_pcb/d1';
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (url, options = {}) => {
    const { pathname } = new URL(url);
    if (options.method === 'POST') return Response.json({ id: 'd1', kind: 'kicad_pcb', api }, { status: 201 });
    if (pathname === `${api}/project`) {
      listings += 1;
      return Response.json({ version: `v${listings}`, document: 'blinky.kicad_pcb', files: [{ name: 'blinky.kicad_pcb', version: `${listings}-1`, bytes: board.byteLength }] });
    }
    // The first answer is of bytes written after the listing: another version.
    return new Response(board, { headers: { 'x-cad-version': listings === 1 ? '9-9' : `${listings}-1` } });
  } });
  const kicad = await client.kicadDocument('/b/blinky.kicad_pcb');
  assert.equal((await kicad.read()).version, 'v2');
  assert.equal(listings, 2);
  const gone = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (url, options = {}) => {
    if (options.method === 'POST') return Response.json({ id: 'd1', kind: 'kicad_pcb', api }, { status: 201 });
    return Response.json({ error: 'No file at /b/blinky.kicad_pcb', hint: 'open it from where it is now' }, { status: 404 });
  } });
  await assert.rejects((await gone.kicadDocument('/b/blinky.kicad_pcb')).read(), error => error.failure?.status === 404
    && /No file at/.test(error.failure.detail));
  await assert.rejects(client.kicadDocument(''), /Missing file/);
  client.dispose(); gone.dispose();
});
