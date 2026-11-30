import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import test from 'node:test';
import { openViewBundle, viewBundleMemorySource, viewBundleSegment } from './bundle.js';
import { ENGINE_ENVIRONMENT, fakeCore, fixtureDxf, fixtureXbf } from '../lib/xbf/__fixtures__/served.js';
import { earlierDrawing, loadDrawingDocument } from '../lib/drawing2d/drawingDocument.js';
import { provideXbfLookEnvironment } from '../lib/xbf/xbfLook.js';
import { loadXbfDocument, xbfStem } from '../lib/xbf/xbfDocument.js';

// View bundles made here, file by file, as the layout writes one (the engine's documentation, "View bundle"): a mesh
// file's, a KiCad board's and schematic's, and an earlier release's robot's (a robot's share is its files now, which
// `robotDocument.test.js` reads). A kernel document (a model, an .xbf, a STEP) and a DXF have none: the page reads the
// file itself by the view core.
const ID = '1024a2f2-2b65-5151-8299-282973f2a9fc';
// The page's look, its environment image as the page's host provides it: no bundle holds it.
provideXbfLookEnvironment(async () => ENGINE_ENVIRONMENT);
const encode = value => new TextEncoder().encode(typeof value === 'string' ? value : JSON.stringify(value));
function manifestOf(files, document) {
  const listed = Object.fromEntries(Object.entries(files).map(([path, bytes]) => [path, {
    bytes: bytes.byteLength, sha256: createHash('sha256').update(bytes).digest('hex'),
    type: path.endsWith('.json') ? 'application/json' : 'application/octet-stream' }]));
  return encode({ format: 'view-bundle/1', document, made: { tool: 'cad', release: '0.11.17' }, files: listed });
}
const STL = new Uint8Array([115, 111, 108, 105, 100]);
const STL_FILES = { 'source.stl': STL };
const STL_BUNDLE = { ...STL_FILES, 'manifest.json': manifestOf(STL_FILES, { id: ID, kind: 'stl', name: 'pair.stl', version: 'abc' }) };

/** The same files through a source that says what it was asked for, by path, as a share's does its packs. */
function countedSource(files) {
  const asked = [];
  const held = viewBundleMemorySource(files);
  return { source: { read: (path, options) => { asked.push({ path }); return held.read(path, options); } }, asked };
}

test('a key is spelled as one path segment as the layout spells it', () => {
  assert.equal(viewBundleSegment('step-0a1b-0:1:2'), 'step-0a1b-0~3A1~3A2');
  assert.equal(viewBundleSegment('0.25-28.5'), '0.25-28.5');
  assert.equal(viewBundleSegment('pé'), 'p~C3~A9');
  for (const name of ['', '.', '..']) assert.throws(() => viewBundleSegment(name), /names no file/);
});

test("a mesh file's bytes and an earlier release's robot's meshes are read through the service, from either source", async () => {
  const stl = new Uint8Array([115, 111, 108, 105, 100]);
  const glb = new Uint8Array([103, 108, 84, 70]);
  const robotFiles = { 'structure.json': encode({ schemaVersion: 2, kind: 'urdf', name: 'arm', visuals: [{ id: 'v0', mesh: { format: 'glb', url: 'parts/d6d2.glb' } }] }),
    'parts/d6d2.glb': glb };
  const bundles = {
    stl: { files: { 'source.stl': stl }, document: { id: ID, kind: 'stl', name: 'pair.stl', version: 'abc' } },
    urdf: { files: robotFiles, document: { id: ID, kind: 'urdf', name: 'arm.urdf', version: 'def' } },
  };
  for (const [name, { files, document }] of Object.entries(bundles)) {
    const all = { ...files, 'manifest.json': manifestOf(files, document) };
    for (const source of [countedSource(all).source, viewBundleMemorySource(all)]) {
      const client = await openViewBundle(source);
      const entry = await client.resolveEntry(`/${document.name}`);
      if (name === 'stl') {
        // The catalog's row names its bytes by their path in the bundle, which the service's resources read.
        assert.equal(entry.url, 'source.stl');
        assert.deepEqual(new Uint8Array(await client.resources.readBytes(entry.url)), stl);
        assert.equal(await client.resources.byteLength(entry.url), stl.byteLength);
        // A worker is handed its own copy of the bytes: what it detaches is never the next read's.
        const ticket = await client.resources.workerTicket(entry.url);
        assert.equal(ticket.kind, 'bytes');
        structuredClone(ticket.bytes, { transfer: [ticket.bytes] });
        assert.deepEqual(new Uint8Array(await client.resources.readBytes(entry.url)), stl);
      } else {
        const robot = await client.robot(entry.file);
        assert.deepEqual(new Uint8Array(await client.resources.readBytes(robot.visuals[0].mesh.url)), glb);
        // A file a mesh names beside it is the bundle's own, never another host's.
        assert.equal(client.resources.resolveDependency('parts/d6d2.glb', 'skin.png'), 'parts/skin.png');
        assert.throws(() => client.resources.resolveDependency('parts/d6d2.glb', 'https://elsewhere.test/x.bin'), /only a file beside it/);
      }
      await assert.rejects(client.resources.readBytes('parts/unlisted.glb'), error => error.status === 404);
      client.dispose();
    }
  }
});

// A KiCad board's bundle as an earlier release's writer laid one out, which a share of it may still be for its last
// days: its plot alone, a share showing a board in 2D; and a schematic's, each sheet a page and the hierarchy's index
// once. (A share made now holds the project's files, which the page plots: `kicadDocument.test.js`.)
const BOARD = '5b1a2f2c-2b65-5151-8299-282973f2a9fc';
const BOARD_DOCUMENT = { id: BOARD, kind: 'kicad_pcb', name: 'blinky.kicad_pcb', version: 'b1' };
const PLOT = { schemaVersion: 2, kind: 'board', sheets: [{ id: 'board', layers: [] }], board: { parts: [] }, pours: { refilled: true } };
const BOARD_FILES = { 'plot.json': encode(PLOT) };
const BOARD_BUNDLE = { ...BOARD_FILES, 'manifest.json': manifestOf(BOARD_FILES, BOARD_DOCUMENT) };
const INDEX = { root: 'divider.kicad_sch', sheets: [{ path: '/', name: '/' }, { path: '/Load/', name: 'Load' }], parts: [], nets: [] };
const PAGES = Object.fromEntries(['/', '/Load/'].map(sheet => [sheet,
  { schemaVersion: 2, kind: 'schematic', generator: 'eeschema', sheets: [{ path: sheet, layers: [] }], warnings: [] }]));
const SCHEMATIC_FILES = { 'schematic.json': encode(INDEX),
  ...Object.fromEntries(Object.entries(PAGES).map(([sheet, page]) => [`sheets/${viewBundleSegment(sheet)}.json`, encode(page)])) };
const SCHEMATIC_BUNDLE = { ...SCHEMATIC_FILES,
  'manifest.json': manifestOf(SCHEMATIC_FILES, { id: BOARD, kind: 'kicad_sch', name: 'divider.kicad_sch', version: 's1' }) };

test("a board's plot is its bundle's, and the board has no 3D: no models table, no model read by its id", async () => {
  // A bundle that holds a models table and a STEP's bundle beside the plot is read the same: nothing of them is read.
  const more = { ...BOARD_FILES, 'models.json': encode({ models: { '${KIPRJMOD}/models/led.step': { file: 'led.step', document: ID } } }),
    [`documents/${viewBundleSegment(ID)}/source.step`]: encode('ISO-10303-21;') };
  for (const files of [BOARD_BUNDLE, { ...more, 'manifest.json': manifestOf(more, BOARD_DOCUMENT) }]) {
    for (const { source, asked } of [countedSource(files), { source: viewBundleMemorySource(files), asked: null }]) {
      const client = await openViewBundle(source);
      assert.equal(client.file, '/blinky.kicad_pcb');
      assert.equal((await client.resolveEntry('/blinky.kicad_pcb')).kind, 'kicad_pcb');
      assert.deepEqual(await client.plotPayload(client.file), PLOT);
      // No models table, so the board's view offers no 3D, and no STEP is a document of the bundle.
      assert.equal(client.boardModels, undefined);
      assert.equal(client.engineDocument, undefined, 'and no kernel document: a view bundle holds none');
      if (asked) assert.deepEqual(asked.map(({ path }) => path), ['manifest.json', 'plot.json']);
      client.dispose();
    }
  }
});

test("a schematic's plot is read a sheet at a time, the hierarchy's index put back unless it is left out", async () => {
  for (const source of [countedSource(SCHEMATIC_BUNDLE).source, viewBundleMemorySource(SCHEMATIC_BUNDLE)]) {
    const client = await openViewBundle(source);
    assert.equal(client.file, '/divider.kicad_sch');
    // As the schematic's page reads it: the sheet on screen with the index first, each other sheet without it.
    assert.deepEqual(await client.plotPayload(client.file, { sheet: '/Load/' }), { ...PAGES['/Load/'], schematic: INDEX });
    assert.deepEqual(await client.plotPayload(client.file, { sheet: '/', index: false }), PAGES['/']);
    // A sheet the hierarchy has not is refused, as the engine's page refuses it.
    await assert.rejects(client.plotPayload(client.file, { sheet: '/Power/' }), error => error.status === 400 && /no sheet \/Power\//.test(error.message));
    await assert.rejects(client.plotPayload(client.file), /a sheet at a time/);
    client.dispose();
  }
});

test('what is no bundle this viewer reads, or a file not as its manifest says, is refused saying what', async () => {
  await assert.rejects(openViewBundle(viewBundleMemorySource({})), /no view bundle: it has no manifest\.json/);
  await assert.rejects(openViewBundle(viewBundleMemorySource({ 'manifest.json': encode('{') })), /not JSON/);
  await assert.rejects(openViewBundle(viewBundleMemorySource({ 'manifest.json': encode({ format: 'view-bundle/2', document: {}, files: {} }) })),
    /format is "view-bundle\/2"; this viewer reads view-bundle\/1/);
  await assert.rejects(openViewBundle(viewBundleMemorySource({ 'manifest.json': manifestOf({}, { id: ID, kind: 'pdf', name: 'b.pdf', version: '1' }) })),
    /no view bundle of a pdf/);
  // A file whose size is not what the manifest says: a bundle read while it was written over, said as such.
  const client = await openViewBundle(viewBundleMemorySource({ ...STL_BUNDLE, 'source.stl': encode('solid none') }));
  await assert.rejects(client.resources.readBytes('source.stl'), /source\.stl is 10 bytes; its manifest says 5/);
  client.dispose();
});

test("a kernel document is named once, by the engine's rule: its view and its exports read it under the one name", async () => {
  assert.deepEqual(['gear v1.5.step', '/m/two roots.stp', 'C:\\parts\\plate.STEP', 'gear v1.5', '.part', 'plate.', 'x.tar.gz']
    .map(xbfStem), ['gear v1.5', 'two roots', 'plate', 'gear v1', '.part', 'plate.', 'x.tar'], "Python's Path(name).stem");
  // A model's manifest name is its own (the engine wrote it as one): a name with dots keeps them.
  const structure = { version: 'v1', prototypes: [], instances: [] };
  const files = { 'document.xbf': fixtureXbf(structure) };
  // A bare .xbf shared is named by its file's name, a model by its own, a STEP by its file's: each read under the stem.
  for (const [kind, name, file, stem] of [['xbf', 'gear v1.5', 'document.xbf', 'gear v1.5'], ['xbf', 'plate.xbf', 'document.xbf', 'plate'],
    ['xbf', 'gear v1.5.xbf', 'document.xbf', 'gear v1.5'], ['step', 'gear v1.5.step', 'document.step', 'gear v1.5']]) {
    const core = fakeCore({ partOf: () => null });
    const held = kind === 'xbf' ? files : { 'document.step': fixtureXbf(structure) };
    const client = await openViewBundle(viewBundleMemorySource({ ...held, 'manifest.json': manifestOf(held, { id: ID, kind, name, version: 'v1' }) }),
      { viewCore: () => core });
    const served = await client.engineDocument(client.file);
    assert.equal(served.name, stem, `${kind} ${name}: read under its stem`);
    const document = await loadXbfDocument(served, { cache: null });
    globalThis.URL.createObjectURL ??= () => 'blob:test';
    await client.exports.create({ requestId: 'r', epoch: '', source: { doc: ID }, format: 'glb' });
    assert.deepEqual(core.opened.map(each => each.stem), [stem, stem], `${file}: the view and the export under one name`);
    document.release();
    client.dispose();
  }
});

test("a kernel document's bundle is its file alone, read by the view core in the page, with its look and exports the page's own", async () => {
  const structure = { version: 'v1', prototypes: [], instances: [], parameters: [{ name: 'width', value: 4, kind: 'float' }] };
  const file = fixtureXbf(structure);
  const files = { 'document.xbf': file };
  const core = fakeCore({ partOf: () => null });
  let made = 0;
  const { source } = countedSource({ ...files, 'manifest.json': manifestOf(files, { id: ID, kind: 'xbf', name: 'plate', version: 'v1' }) });
  const client = await openViewBundle(source, { viewCore: () => { made += 1; return core; } });
  assert.equal(client.file, ID, 'a model is named by its id');
  const served = await client.engineDocument(ID);
  assert.deepEqual([served.kind, served.next, served.core], ['xbf', undefined, core], 'read once: no next version to wait on');
  const document = await loadXbfDocument(served, { cache: null });
  assert.deepEqual(document.structure.parameters.map(({ writable, reason }) => [writable, reason]), [[false, 'unavailable']], 'read only: no engine');
  assert.ok(document.look.environment.image, "drawn in the page's own look");
  // Its exports are the page's: the four the core writes and the file itself.
  assert.deepEqual([...client.exports.formats], ['step', 'stl', 'threemf', 'glb', 'xbf', 'original']);
  globalThis.URL.createObjectURL ??= () => 'blob:test';
  const job = await client.exports.create({ requestId: 'r', epoch: '', source: { doc: ID }, format: 'step' });
  assert.equal(job.state, 'ready');
  assert.equal(made, 1, 'one core reads the document and writes its exports');
  assert.deepEqual(core.asked.at(-1), ['export', 'step']);
  document.release();
  client.dispose();
  // A STEP's bundle: its own file, read by the same module.
  const step = { 'document.step': new TextEncoder().encode('ISO-10303-21;') };
  const stepClient = await openViewBundle(viewBundleMemorySource({ ...step, 'manifest.json': manifestOf(step, { id: ID, kind: 'step', name: 'pair.step', version: 'v2' }) }),
    { viewCore: () => core });
  const stepServed = await stepClient.engineDocument('/pair.step');
  assert.deepEqual([stepServed.kind, stepServed.core, stepServed.name], ['step', core, 'pair']);
  assert.deepEqual([...(await stepServed.read()).bytes], [...step['document.step']]);
  assert.deepEqual([...stepClient.exports.formats], ['step', 'stl', 'threemf', 'glb']);
  stepClient.dispose();
});

test("a DXF's bundle is its file alone, drawn by the view core in the page: read once, with no exports and no drawing.json", async () => {
  const drawing = { schemaVersion: 4, units: null, bounds: null, layers: [], entities: [], fonts: [], primitives: [], skipped: {} };
  const files = { 'document.dxf': fixtureDxf(drawing) };
  const core = fakeCore({ partOf: () => null });
  const { source, asked } = countedSource({ ...files, 'manifest.json': manifestOf(files, { id: ID, kind: 'dxf', name: 'plate.dxf', version: 'v3' }) });
  const client = await openViewBundle(source, { viewCore: () => core });
  assert.equal(client.file, '/plate.dxf');
  assert.equal(client.exports, undefined, 'a drawing exports nothing: its share offers its files');
  assert.equal(client.drawing, undefined);
  const served = await client.engineDocument('/plate.dxf');
  assert.deepEqual([served.kind, served.next, served.core], ['dxf', undefined, core]);
  const read = await loadDrawingDocument(served, { cache: null });
  assert.deepEqual([read.payload, read.version], [drawing, 'v3']);
  assert.deepEqual(asked.map(({ path }) => path), ['manifest.json', 'document.dxf']);
  await assert.rejects(client.engineDocument('/other.dxf'), { code: 'cad-file-missing' });
  client.dispose();
});

test("a DXF's bundle an earlier release made answers the server's drawing it holds, which the page reads as its own", async () => {
  const drawing = { schemaVersion: 3, units: null, bounds: null, layers: [], entities: [], fonts: [], primitives: [] };
  const files = { 'drawing.json': encode(drawing) };
  const client = await openViewBundle(viewBundleMemorySource({ ...files, 'manifest.json': manifestOf(files, { id: ID, kind: 'dxf', name: 'plate.dxf', version: 'g' }) }));
  assert.equal(client.engineDocument, undefined, 'it holds no file to read');
  const held = await client.drawing('/plate.dxf');
  assert.deepEqual(held, drawing);
  assert.deepEqual(earlierDrawing(held), { ...drawing, schemaVersion: 4, skipped: {} });
  assert.equal(earlierDrawing({ schemaVersion: 4, skipped: { IMAGE: 1 } }).skipped.IMAGE, 1, "this release's drawing as it is");
  client.dispose();
});
