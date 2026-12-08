// A KiCad board or schematic plotted in the page from its document's files, whatever holds them: files in hand or a
// share's (`filesDocument` below: the project's files found as the reader finds them, `kicadProjectFiles`, read on
// demand with their versions given), and an engine's (`createEngineDocuments`: its listing and each file's bytes at their version, through the
// page's one memory of files). The payload is the reader's own (`plotFiles.js`), held to its goldens by the parity
// fixtures; what these hold is which files each backend hands it, that a file read before at its version is not read
// again, and that no backend is asked for a plot.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync, readdirSync } from 'node:fs';
import test from 'node:test';
import { createEngineDocuments, DOCUMENT_MOVED } from '../../client/engineDocuments.js';
import { KICAD_KINDS, plotKicadDocument, sameKicadFiles } from './kicadDocument.js';
import { plotKicadFiles } from './plotFiles.js';
import { kicadProjectFiles } from './projectFiles.js';
import { assertPayloadEqual } from './harness/payloadEqual.js';

const FIXTURES = new URL('./harness/fixtures/', import.meta.url);
/** A fixture folder's files, by name, as bytes. */
const folder = name => new Map(readdirSync(new URL(`${name}/`, FIXTURES)).filter(file => /\.kicad_/.test(file))
  .map(file => [file, new Uint8Array(readFileSync(new URL(`${name}/${file}`, FIXTURES)))]));
const expected = path => new URL(path, FIXTURES);
const encode = text => new TextEncoder().encode(text);
const sha = bytes => createHash('sha256').update(bytes).digest('hex');

/**
 * A document of files a backend holds (`files`, or a `read(path)` of them and, where it can say them, their paths:
 * `list`), as a share's or files in hand are given: its own file first, then, of a KiCad document, the project's files
 * the reader plots, found as it finds them (`kicadProjectFiles`); each file at its version (given in `versions`, else
 * its bytes' digest), read from the set once.
 */
async function filesDocument({ path, files, read, list = null, kind, id = 'in-hand', versions = null }) {
  const held = files instanceof Map ? files : files ? new Map(Object.entries(files)) : null;
  const reads = new Map();
  const take = (file) => {
    if (!reads.has(file)) reads.set(file, Promise.resolve(held ? held.get(file) ?? null : read(file)));
    return reads.get(file);
  };
  const found = kind || path.split('.').pop();
  const project = KICAD_KINDS.includes(found)
    ? await kicadProjectFiles({ path, kind: found, read: take, list: held ? () => held.keys() : list }) : new Map();
  const names = [path, ...[...project.keys()].filter(file => file !== path)];
  const listed = await Promise.all(names.map(async (name) => {
    const known = versions?.get(name);
    if (known) return { name, size: known.bytes, version: known.sha256 };
    const bytes = await take(name);
    return { name, size: bytes.byteLength, version: sha(bytes) };
  }));
  return { id, kind: found, name: path.split('/').pop(), version: sha(encode(listed.map(file => `${file.name}:${file.version}`).join('\n'))),
    files: listed, read: async (name) => {
      const bytes = listed.some(file => file.name === name) ? await take(name) : null;
      if (!bytes) throw Object.assign(new Error(`No file is at ${name}.`), { status: 404, code: 'cad-file-missing' });
      return bytes;
    } };
}

/** The page's reader, run here (Node runs no page Worker), counting what it was handed. */
function inPlace() {
  const asked = [];
  return { asked, plot: async (request) => { asked.push(request); return plotKicadFiles(request); } };
}

/**
 * An engine's document routes for `listed` (`[name, bytes, version]`, the document's own first), the read's version
 * `version()`: every request it answered, in order.
 */
function engine(id, kind, listed, version = () => 'v1') {
  const asked = [];
  const fetch = async (url) => {
    const { pathname, searchParams } = new URL(url);
    asked.push(`${pathname}${searchParams.size ? `?${searchParams}` : ''}`);
    if (pathname === '/api/documents') {
      return Response.json({ id, kind, name: listed()[0][0].split('/').pop(), version: version(),
        files: listed().map(([name, bytes, at]) => ({ name, size: bytes.byteLength, version: at })), exports: [] });
    }
    if (pathname === `/api/documents/${id}/file`) {
      const found = listed().find(([name]) => name === searchParams.get('name'));
      return found ? new Response(found[1], { headers: { 'x-cad-version': found[2] } }) : Response.json({ error: 'no such file' }, { status: 404 });
    }
    return Response.json({ error: 'not here' }, { status: 404 });
  };
  return { asked, documents: createEngineDocuments({ origin: 'http://one.test', fetch }) };
}

test('a board in hand is plotted from the board and the .kicad_pro beside it, and nothing else', async () => {
  const files = new Map([...folder('parts')].map(([name, bytes]) => [`boards/${name}`, bytes]));
  files.set('boards/notes.kicad_pcb.bak', encode('not read'));
  files.set('boards/other.kicad_pro', encode('{}'));
  const document = await filesDocument({ path: 'boards/parts.kicad_pcb', files });
  assert.deepEqual(document.files.map(file => file.name), ['boards/parts.kicad_pcb', 'boards/parts.kicad_pro']);
  const reader = inPlace();
  assertPayloadEqual(await plotKicadDocument(document, { plotter: reader }), expected('parts/parts.plot.json'));
  assert.deepEqual([reader.asked[0].kind, reader.asked[0].path, reader.asked[0].files.map(([name]) => name), reader.asked[0].sheet, reader.asked[0].index],
    ['kicad_pcb', 'boards/parts.kicad_pcb', ['boards/parts.kicad_pcb', 'boards/parts.kicad_pro'], null, true]);
  assert.equal(document.watch, undefined, 'files in hand do not change');
});

test('a schematic in hand finds its root as the reader does, and every sheet of its hierarchy, from any sheet', async () => {
  const files = folder('divider');
  files.set('stray.kicad_sch', files.get('load.kicad_sch'));
  for (const given of [{ files }, { read: async path => files.get(path) ?? null, list: () => files.keys() },
    { read: async path => files.get(path) ?? null }]) {
    const document = await filesDocument({ path: 'divider.kicad_sch', ...given });
    assertPayloadEqual(await plotKicadDocument(document, { plotter: inPlace() }), expected('divider/divider.plot.json'));
    assert.deepEqual(document.files.map(file => file.name).sort(), ['divider.kicad_pro', 'divider.kicad_sch', 'load.kicad_sch'],
      'never the sheet no sheet draws');
  }
  // Opened at the sheet it draws, the hierarchy is the root's, and a sheet is drawn alone without the index.
  const document = await filesDocument({ path: 'load.kicad_sch', files });
  assert.equal(document.files[0].name, 'load.kicad_sch', 'its own file first');
  assertPayloadEqual(await plotKicadDocument(document, { plotter: inPlace(), sheet: '/Load/', index: false }), expected('divider/divider.load.plot.json'));
});

test("a board that is no UTF-8 text is refused as the reader refuses it; a payload the page does not draw, and a document that is no KiCad one, too", async () => {
  const bytes = new Uint8Array([...encode('(kicad_pcb (version 20240108) (gr_text "'), 0xff, ...encode('"))')]);
  const bad = await filesDocument({ path: 'bad.kicad_pcb', files: { 'bad.kicad_pcb': bytes } });
  await assert.rejects(plotKicadDocument(bad, { plotter: inPlace() }), { name: 'PlotError', message: 'bad.kicad_pcb is not a readable KiCad board: it is not UTF-8 text' });
  const broken = await filesDocument({ path: 'b.kicad_pcb', files: { 'b.kicad_pcb': encode('(kicad_pcb') } });
  await assert.rejects(plotKicadDocument(broken, { plotter: inPlace() }), { name: 'PlotError', message: /^b\.kicad_pcb is not a readable KiCad board/ });
  // A project file that is not UTF-8 is no project's settings: the board still plots.
  const files = folder('parts');
  files.set('parts.kicad_pro', new Uint8Array([0xff, 0xfe]));
  const plotted = await filesDocument({ path: 'parts.kicad_pcb', files });
  assert.equal((await plotKicadDocument(plotted, { plotter: inPlace() })).kind, 'board');
  await assert.rejects(plotKicadDocument(plotted, { plotter: { plot: async () => ({ schemaVersion: 99 }) } }),
    { name: 'PlotError', message: /parts\.kicad_pcb cannot be drawn in this page: the KiCad reader answered a payload of schema 99/ });
  const drawing = await filesDocument({ path: 'a.dxf', files: { 'a.dxf': encode('0\nEOF\n') } });
  await assert.rejects(plotKicadDocument(drawing, { plotter: inPlace() }), { name: 'PlotError', message: 'a.dxf is no KiCad board or schematic' });
});

test("a share's files are read as the reader asks for them, with their versions as given: the project's files it plots, no other", async () => {
  const project = folder('divider');
  const files = new Map([...project].map(([name, bytes]) => [`proj/${name}`, bytes]));
  files.set('proj/lib.pretty/r.kicad_mod', encode('(footprint "R")'));
  const versions = new Map([...files].map(([path, bytes]) => [path, { bytes: bytes.byteLength, sha256: sha(bytes) }]));
  const asked = [];
  const document = await filesDocument({ path: 'proj/load.kicad_sch', kind: 'kicad_sch', id: '5b1a2f2c-2b65-5151-8299-282973f2a9fc',
    read: async (path) => { asked.push(path); return files.get(path) ?? null; }, list: () => files.keys(), versions });
  assert.equal(document.id, '5b1a2f2c-2b65-5151-8299-282973f2a9fc');
  assert.deepEqual(document.files.map(file => [file.name, file.version]),
    ['proj/load.kicad_sch', 'proj/divider.kicad_pro', 'proj/divider.kicad_sch'].map(path => [path, versions.get(path).sha256]));
  const reader = inPlace();
  assertPayloadEqual(await plotKicadDocument(document, { plotter: reader, sheet: '/Load/', index: false }), expected('divider/divider.load.plot.json'));
  assert.deepEqual([reader.asked[0].path, reader.asked[0].files.map(([path]) => path).sort()],
    ['proj/load.kicad_sch', ['proj/divider.kicad_pro', 'proj/divider.kicad_sch', 'proj/load.kicad_sch']]);
  // Each file read once, and never one the plot does not read.
  await plotKicadDocument(document, { plotter: reader, sheet: '/', index: false });
  assert.deepEqual([...asked].sort(), ['proj/divider.kicad_pro', 'proj/divider.kicad_sch', 'proj/load.kicad_sch']);
});

test("an engine's document lists the project; a new version re-reads only the file whose own version moved, and nothing asks for a plot", async () => {
  const board = folder('parts');
  let project = board.get('parts.kicad_pro');
  let stamp = 1;
  const { asked, documents } = engine('d1', 'kicad_pcb', () => [['parts.kicad_pcb', board.get('parts.kicad_pcb'), '1-1'],
    ['parts.kicad_pro', project, `${stamp}-2`]], () => `v${stamp}`);
  const reader = inPlace();
  const first = await documents.open('/boards/parts.kicad_pcb');
  assertPayloadEqual(await plotKicadDocument(first, { plotter: reader }), expected('parts/parts.plot.json'));
  // The project file changes: the document's next read lists it at its new version, and only it is read again.
  stamp = 2;
  project = encode('{}');
  const second = await documents.open('/boards/parts.kicad_pcb');
  assert.equal(second.version, 'v2');
  await plotKicadDocument(second, { plotter: reader });
  assert.equal(new TextDecoder().decode(reader.asked[1].files.find(([path]) => path === 'parts.kicad_pro')[1]), '{}');
  // What was plotted of one document is another's plot only where no file moved between them.
  assert.equal(sameKicadFiles(first, second), false);
  assert.equal(sameKicadFiles(second, await documents.open('/boards/parts.kicad_pcb')), true);
  assert.equal(sameKicadFiles(second, null), false);
  assert.deepEqual(asked, ['/api/documents?path=%2Fboards%2Fparts.kicad_pcb', '/api/documents/d1/file?name=parts.kicad_pcb',
    '/api/documents/d1/file?name=parts.kicad_pro', '/api/documents?path=%2Fboards%2Fparts.kicad_pcb', '/api/documents/d1/file?name=parts.kicad_pro',
    '/api/documents?path=%2Fboards%2Fparts.kicad_pcb']);
});

test("a file written after the engine listed it is refused as moved: its document is opened again, which the view's load does", async () => {
  const board = folder('blinky').get('blinky.kicad_pcb');
  let written = false;
  const { documents } = engine('d1', 'kicad_pcb', () => [['blinky.kicad_pcb', board, written ? '2-1' : '1-1']]);
  const document = await documents.open('/b/blinky.kicad_pcb');
  written = true;
  await assert.rejects(plotKicadDocument(document, { plotter: inPlace() }), { code: DOCUMENT_MOVED });
});

test("a sheet outside the document's folder is drawn from the name each backend gives it, and as not there by one that has none", async () => {
  const project = folder('divider');
  const root = encode(new TextDecoder().decode(project.get('divider.kicad_sch')).replace('"Sheetfile" "load.kicad_sch"', '"Sheetfile" "../common/load.kicad_sch"'));
  const sheet = project.get('load.kicad_sch');
  const pageOf = (payload, path) => payload.sheets.find(page => page.path === path);
  const golden = JSON.parse(readFileSync(expected('divider/divider.load.plot.json'), 'utf8')).sheets[0];
  const drawn = (payload) => {
    assert.deepEqual(payload.warnings, []);
    assert.deepEqual(pageOf(payload, '/Load/').layers, golden.layers, 'the outside sheet drawn as it is drawn inside');
  };
  // An engine lists it by its path from the document's folder, and sends it by that name.
  const { documents } = engine('d1', 'kicad_sch', () => [['divider.kicad_sch', root, '1-1'], ['../common/load.kicad_sch', sheet, '1-1'],
    ['divider.kicad_pro', project.get('divider.kicad_pro'), '1-1']]);
  drawn(await plotKicadDocument(await documents.open('/w/proj/divider.kicad_sch'), { plotter: inPlace() }));
  // A share holds it at its path among the share's files, the root's folder one of them.
  const shared = new Map([['proj/divider.kicad_sch', root], ['proj/divider.kicad_pro', project.get('divider.kicad_pro')], ['common/load.kicad_sch', sheet]]);
  const versions = new Map([...shared].map(([path, bytes]) => [path, { bytes: bytes.byteLength, sha256: sha(bytes) }]));
  const share = await filesDocument({ path: 'proj/divider.kicad_sch', read: async path => shared.get(path) ?? null, list: () => shared.keys(), versions });
  drawn(await plotKicadDocument(share, { plotter: inPlace() }));
  // Files in hand hold no file past their folder: the sheet is not there, the rest is drawn, and no read asks for it.
  const asked = [];
  const held = new Map([['divider.kicad_sch', root], ['divider.kicad_pro', project.get('divider.kicad_pro')]]);
  const local = await filesDocument({ path: 'divider.kicad_sch', read: async (path) => { asked.push(path); return held.get(path) ?? null; } });
  const alone = await plotKicadDocument(local, { plotter: inPlace() });
  assert.deepEqual(alone.warnings, ['/: the sheet Load names ../common/load.kicad_sch, which is not there']);
  assert.equal(pageOf(alone, '/Load/') !== undefined, true, 'its page is still there, drawn empty');
  assert.equal(asked.some(path => path.includes('..')), false, asked.join(', '));
});
