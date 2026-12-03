// The local-files host: ONE document opened from a set of files, with no engine -- a kernel file, a mesh file (a GLB
// with the files it names beside it) or a robot description resolved in the page -- as the viewer's CAD service over
// that one document, and the document itself: its files, each with its size and version, and their bytes.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { JSDOM } from 'jsdom';
import { openLocalDocument, LOCAL_DOCUMENT_KINDS } from './localFiles.js';
import { ENGINE_ENVIRONMENT, fakeCore, fixtureDxf, fixtureXbf } from '../lib/xbf/__fixtures__/served.js';
import { loadDrawingDocument } from '../lib/drawing2d/drawingDocument.js';
import { xbfDigest } from '../lib/xbf/xbfDocument.js';
import { provideXbfLookEnvironment } from '../lib/xbf/xbfLook.js';
import { resolveRobotDocument } from '../lib/urdf/loadRobot.js';

provideXbfLookEnvironment(async () => ENGINE_ENVIRONMENT);
const { DOMParser } = new JSDOM().window;
const encode = text => new TextEncoder().encode(text);
const FIXTURES = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'lib', 'urdf', '__fixtures__', 'descriptions');
const EXPECTED = JSON.parse(fs.readFileSync(path.join(FIXTURES, 'expected.json'), 'utf8'));

/** A GLB whose one buffer is a file beside it, at `uri`. */
function glbNaming(uri, length) {
  let json = JSON.stringify({ asset: { version: '2.0' }, buffers: [{ uri, byteLength: length }] });
  json += ' '.repeat((4 - (json.length % 4)) % 4);
  const bytes = new Uint8Array(20 + json.length);
  const view = new DataView(bytes.buffer);
  view.setUint32(0, 0x46546C67, true); view.setUint32(4, 2, true); view.setUint32(8, bytes.byteLength, true);
  view.setUint32(12, json.length, true); view.setUint32(16, 0x4E4F534A, true);
  bytes.set(encode(json), 20);
  return bytes;
}

test('a kernel file opens as one document, read by the view core, its version its digest', async () => {
  const bytes = fixtureXbf({ version: 'v1', prototypes: [], instances: [], parameters: [] });
  const core = fakeCore({ partOf: () => null });
  const client = await openLocalDocument({ path: 'parts/plate.xbf', files: { 'parts/plate.xbf': bytes }, viewCore: () => core });
  const digest = await xbfDigest(bytes);
  const { document } = client;
  assert.deepEqual([document.kind, document.name, document.file, document.version, document.files],
    ['xbf', 'plate.xbf', 'parts/plate.xbf', digest, [{ name: 'parts/plate.xbf', size: bytes.byteLength, version: digest }]]);
  assert.deepEqual([...await document.read('parts/plate.xbf')], [...bytes]);
  await assert.rejects(document.read('parts/other.xbf'), error => error.status === 404);
  // Its documents are that one document, by any name the page has for it; never another, and it never changes.
  for (const ref of ['/plate.xbf', document.id, 'parts/plate.xbf']) assert.equal(await client.documents.open(ref), document);
  await assert.rejects(client.documents.open('/other.xbf'), error => error.status === 404 && error.code === 'cad-file-missing');
  assert.deepEqual([document.watch, document.build, document.parameters], [undefined, undefined, undefined]);
  assert.equal(client.viewCore(), core, 'read by the core given');
  // Its exports are the page's own, written by that core from its file, under its stem.
  assert.deepEqual([...document.exports.formats], ['step', 'stl', 'threemf', 'glb', 'xbf', 'original']);
  const job = await document.exports.create({ requestId: 'r', source: { doc: document.id, revision: document.version }, format: 'stl' });
  assert.equal(job.filename, 'export.stl');
  assert.deepEqual(core.opened.map(({ stem }) => stem), ['plate']);
  client.dispose();
  assert.deepEqual([...LOCAL_DOCUMENT_KINDS], ['step', 'xbf', 'dxf', 'stl', 'glb', '3mf', 'urdf', 'srdf', 'kicad_pcb', 'kicad_sch']);
});

test('a DXF opens with no engine as a kernel file does: its own file, drawn by the view core in the page', async () => {
  const drawing = { schemaVersion: 4, units: null, bounds: null, layers: [], entities: [], fonts: [], primitives: [], skipped: { IMAGE: 1 } };
  const bytes = fixtureDxf(drawing);
  const core = fakeCore({ partOf: () => null });
  const client = await openLocalDocument({ path: 'sheets/Plan.DXF', files: { 'sheets/Plan.DXF': bytes }, viewCore: () => core });
  const document = await client.documents.open('/Plan.DXF');
  assert.deepEqual([document.kind, document.version, document.files[0].size, document.watch, document.exports],
    ['dxf', await xbfDigest(bytes), bytes.byteLength, undefined, undefined]);
  assert.deepEqual((await loadDrawingDocument(document, { core: client.viewCore(), cache: null })).payload, drawing);
  client.dispose();
});

test('a mesh file opens with its bytes as its source, a GLB with the files it names beside it', async () => {
  const stl = encode('solid x\nendsolid x\n');
  const client = await openLocalDocument({ path: 'meshes/plate.STL', read: async file => (file === 'meshes/plate.STL' ? stl : null) });
  const document = await client.documents.open('/plate.STL');
  assert.deepEqual([document.kind, document.files], ['stl', [{ name: 'meshes/plate.STL', size: stl.byteLength, version: await xbfDigest(stl) }]]);
  assert.deepEqual(await document.read('meshes/plate.STL'), stl);
  // Its exports: the other two mesh kinds, converted from its file by the page's core, read under its whole name.
  assert.deepEqual([...client.document.exports.formats], ['threemf', 'glb']);
  client.dispose();

  const buffer = Uint8Array.of(1, 2, 3, 4);
  const glb = glbNaming('data/body%20buffer.bin', buffer.byteLength);
  const files = new Map([['robot/hand.glb', glb], ['robot/data/body buffer.bin', buffer]]);
  const opened = await openLocalDocument({ path: 'robot/hand.glb', files });
  assert.equal((await opened.documents.open('/hand.glb')).kind, 'glb');
  assert.deepEqual(opened.document.files.map(file => file.name), ['robot/hand.glb', 'robot/data/body buffer.bin']);
  assert.deepEqual(await opened.document.read('robot/data/body buffer.bin'), buffer, "the GLB's buffer, one of its document's files");
  opened.dispose();
  await assert.rejects(openLocalDocument({ path: 'robot/hand.glb', files: { 'robot/hand.glb': glb } }), /names data\/body%20buffer.bin, and no file is at robot\/data\/body buffer.bin/);
  await assert.rejects(openLocalDocument({ path: 'robot/absent.glb', files }), /No file is at robot\/absent.glb/);
});

test("a robot description is the files it is drawn from, resolved in the page: its structure the engine's, every mesh it names read from them", async () => {
  const files = new Map();
  for (const name of ['kinds.urdf', 'kinds.srdf']) files.set(name, fs.readFileSync(path.join(FIXTURES, name)));
  const meshes = { 'meshes/turret.stl': encode('stl'), 'meshes/arm.glb': glbNaming('arm.bin', 2), 'meshes/arm.bin': Uint8Array.of(7, 8),
    'meshes/odd name.3mf': encode('3mf') };
  for (const [name, bytes] of Object.entries(meshes)) files.set(name, bytes);
  files.set('notes.txt', encode('not the robot'));
  const client = await openLocalDocument({ path: 'kinds.srdf', files, DOMParser });
  assert.equal((await client.documents.open('/kinds.srdf')).kind, 'srdf');
  // Its files are the robot's alone, its own first: the descriptions, its meshes and the files beside a GLB.
  assert.equal(client.document.file, 'kinds.srdf');
  assert.deepEqual(client.document.files.map(file => file.name),
    ['kinds.srdf', 'kinds.urdf', 'meshes/arm.bin', 'meshes/arm.glb', 'meshes/odd name.3mf', 'meshes/turret.stl']);
  assert.equal(client.document.watch, undefined, 'files in hand do not change');
  const { robot, primitives } = await resolveRobotDocument(client.document, { DOMParser });
  const want = EXPECTED['kinds.srdf'].payload;
  assert.deepEqual(robot.articulation.poses, want.articulation.poses);
  assert.deepEqual(robot.visuals.map(visual => visual.id), want.visuals.map(visual => visual.id));
  // Each mesh is named by its file's name among the document's files, a primitive by the digest of the GLB the page made.
  for (const [index, visual] of robot.visuals.entries()) {
    const mesh = want.visuals[index].mesh;
    assert.deepEqual(visual.mesh, mesh.object ? { format: 'glb', url: `robot-primitive:${mesh.object}` } : { format: mesh.format, url: mesh.path });
    if (mesh.object) assert.equal(await xbfDigest(primitives.get(mesh.object)), mesh.object, 'a primitive is the GLB its digest names');
    else assert.deepEqual(await client.document.read(visual.mesh.url), meshes[mesh.path]);
  }
  client.dispose();

  // An SRDF read through read(path) names its URDF, as files that cannot be listed cannot say it.
  const read = async file => files.get(file) ?? null;
  await assert.rejects(openLocalDocument({ path: 'kinds.srdf', read, DOMParser }), /cannot be listed/);
  const named = await openLocalDocument({ path: 'kinds.srdf', read, urdf: 'kinds.urdf', DOMParser });
  assert.equal(named.document.facts.urdf, 'kinds.urdf');
  assert.deepEqual((await resolveRobotDocument(named.document, { DOMParser })).robot.articulation, robot.articulation);
  named.dispose();
  // What the engine refuses, the page refuses, in its words: files that are listed open as they are, and its view says
  // why; files that cannot be listed are refused as they open.
  files.delete('meshes/turret.stl');
  const refusal = /error: missing_mesh_file at \/robot\/link\[@name='turret'\]\/visual\/geometry\/mesh: kinds.urdf references missing mesh file: 'meshes\/turret.stl'/;
  const listed = await openLocalDocument({ path: 'kinds.urdf', files, DOMParser });
  assert.ok(listed.document.files.some(file => file.name === 'notes.txt'), 'every file listed');
  await assert.rejects(resolveRobotDocument(listed.document, { DOMParser }), refusal);
  listed.dispose();
  await assert.rejects(openLocalDocument({ path: 'kinds.urdf', read, DOMParser }), refusal);
});

test('what needs an engine is refused by name, and a document is opened by its path among files', async () => {
  await assert.rejects(openLocalDocument({ path: 'board.kicad_pcb', files: {} }), /No file is at board.kicad_pcb/);
  await assert.rejects(openLocalDocument({ files: {} }), /by its path among the files/);
  await assert.rejects(openLocalDocument({ path: 'a.stl' }), /a map of paths to bytes, or a read\(path\)/);
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(openLocalDocument({ path: 'a.stl', files: { 'a.stl': encode('x') }, signal: controller.signal }), error => error.name === 'AbortError');
});

test('a STEP in hand opens from a Blob or a read of its bytes, its kind its suffix\'s; a file of a kind this page does not open is refused', async () => {
  const bytes = encode('ISO-10303-21;\nEND-ISO-10303-21;\n');
  for (const given of [{ files: { 'Bracket.STP': new Blob([bytes]) } }, { read: async path => (path === 'Bracket.STP' ? bytes.buffer.slice(0) : null) }]) {
    const client = await openLocalDocument({ path: 'Bracket.STP', viewCore: () => fakeCore({ partOf: () => null }), ...given });
    const document = await client.documents.open('/Bracket.STP');
    assert.deepEqual([document.kind, document.name, document.files[0].size], ['step', 'Bracket.STP', bytes.byteLength]);
    assert.deepEqual([...await document.read('Bracket.STP')], [...bytes]);
    // Lent: the same bytes to every reader of them.
    assert.equal(await document.read('Bracket.STP'), await document.read('Bracket.STP'));
    assert.deepEqual([...document.exports.formats], ['step', 'stl', 'threemf', 'glb', 'xbf']);
    client.dispose();
  }
  // Its XBF names the release the page was built from as its writer.
  const asked = [];
  const core = { async open(_bytes, { format, stem }) {
    asked.push([format, stem]);
    return { async exportBytes(...args) { asked.push(args); return Uint8Array.of(1); }, release() {} };
  }, dispose() {} };
  const client = await openLocalDocument({ path: 'Bracket.STP', files: { 'Bracket.STP': bytes }, viewCore: () => core, release: '0.11.22' });
  const job = await client.document.exports.create({ requestId: 'r', source: { doc: client.document.id, revision: client.document.version }, format: 'xbf' });
  assert.deepEqual([job.filename, asked], ['export.xbf', [['step', 'Bracket'], ['xbf', '0.11.22']]]);
  client.dispose();
  await assert.rejects(openLocalDocument({ path: 'notes.txt', files: { 'notes.txt': encode('x') } }), /no document this page opens by itself/);
});
