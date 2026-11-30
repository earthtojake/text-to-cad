// A robot resolved in the page from its files, on every host: an engine's routes (`createCadClient`: the robot's
// listing, each file by its name, the version wait), a view bundle's `files/` (a share's; files in hand are
// `localFiles.test.js`'s), and an earlier release's share, which holds the robot its server resolved. The payload is
// the page's resolver's (`lib/urdf`), held to the engine's former payloads by its recorded fixtures; what these hold
// is which files each host hands it, what each mesh is named by, and that no host is asked for a robot.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { JSDOM } from 'jsdom';
import { createCadClient } from './client.js';
import { openViewBundle, viewBundleMemorySource } from './bundle.js';
import { robotDocument } from './robotDocument.js';
import { robotResources, ROBOT_PRIMITIVE } from '../lib/urdf/loadRobot.js';

globalThis.DOMParser ??= new JSDOM().window.DOMParser;
const FIXTURES = new URL('../lib/urdf/__fixtures__/descriptions/', import.meta.url);
const EXPECTED = JSON.parse(readFileSync(new URL('expected.json', FIXTURES), 'utf8'));
const encode = text => new TextEncoder().encode(text);
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const fixture = name => new Uint8Array(readFileSync(new URL(name, FIXTURES)));
const KINDS_MESHES = ['meshes/turret.stl', 'meshes/arm.glb', 'meshes/odd name.3mf'];

/** An engine over `files()` (each `[name, bytes, version]`), answering a robot's routes as `viewer/robot_files.py` does. */
function engine({ kind, document, files, extra = () => ({}), version = () => 'v1' }) {
  const asked = [];
  const api = `/api/v1/documents/${kind}/d1`;
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (url, options = {}) => {
    const { pathname, searchParams } = new URL(url);
    asked.push(`${options.method || 'GET'} ${pathname}${searchParams.size ? `?${searchParams}` : ''}`);
    if (options.method === 'POST') return Response.json({ id: 'd1', kind, api }, { status: 201 });
    if (pathname === `${api}/project`) {
      return Response.json({ version: version(), document, files: files().map(([name, bytes, stamp]) => ({ name, version: stamp, bytes: bytes.byteLength })),
        urdf: null, packages: {}, references: {}, unsent: [], ...extra() });
    }
    if (pathname === `${api}/source`) {
      const found = files().find(([name]) => name === searchParams.get('name'));
      return found ? new Response(found[1], { headers: { 'x-cad-version': found[2] } }) : Response.json({ error: 'no file' }, { status: 404 });
    }
    if (pathname === '/api/v1/documents/d1/version') return Response.json({ version: version(), building: null, failed: null, progress: null, parameters: null });
    return Response.json({ error: 'no route' }, { status: 404 });
  } });
  return { client, asked, api };
}

test('an engine lists the robot, sends each description, names each mesh by its URL and version, and is asked for no robot', async () => {
  let urdf = fixture('kinds.urdf');
  let stamp = '1-1';
  const files = () => [['robot/kinds.srdf', fixture('kinds.srdf'), '1-1'], ['robot/kinds.urdf', urdf, stamp],
    ...KINDS_MESHES.map(mesh => [`robot/${mesh}`, encode(mesh), '1-1'])];
  const { client, asked, api } = engine({ kind: 'srdf', document: 'robot/kinds.srdf', files, extra: () => ({ urdf: 'robot/kinds.urdf' }),
    version: () => `v-${stamp}` });
  const source = await client.robotDocument('/work/robot/kinds.srdf');
  assert.equal(source.kind, 'srdf');
  const first = await source.resolve();
  const want = EXPECTED['kinds.srdf'].payload;
  assert.deepEqual(first.robot.articulation, want.articulation);
  assert.equal(first.version, 'v-1-1');
  for (const [index, visual] of first.robot.visuals.entries()) {
    const mesh = want.visuals[index].mesh;
    assert.deepEqual(visual.mesh, mesh.object ? { format: 'glb', url: `${ROBOT_PRIMITIVE}${mesh.object}` }
      : { format: mesh.format, url: `${api}/source?name=${encodeURIComponent(`robot/${mesh.path}`)}&version=1-1` });
    if (mesh.object) assert.equal(sha(first.primitives.get(mesh.object)), mesh.object, 'a primitive is the GLB its digest names');
  }
  // The descriptions are read; a mesh file is not, until its view draws it.
  assert.deepEqual(asked, ['POST /api/v1/documents', `GET ${api}/project`, `GET ${api}/source?name=robot%2Fkinds.srdf`,
    `GET ${api}/source?name=robot%2Fkinds.urdf`]);
  // The URDF changes: the listing says so, only it is read again, and the version wait answers the new version.
  stamp = '2-1';
  urdf = encode(new TextDecoder().decode(urdf).replace('<robot name="kinds"', '<robot name="kinds" '));
  asked.length = 0;
  const again = await source.resolve();
  assert.equal(again.version, 'v-2-1');
  assert.deepEqual(asked, [`GET ${api}/project`, `GET ${api}/source?name=robot%2Fkinds.urdf`]);
  assert.equal((await source.next('v-1-1', { wait: 0 })).version, 'v-2-1');
  assert.equal(asked.some(line => /\/(structure|parts)\b/.test(line)), false, 'no robot is asked of the engine');
  client.dispose();
});

test("a package's folder and an absolute reference are the engine's, and a file it sends none of is there", async () => {
  const description = '<robot name="r"><link name="a"><visual><geometry><mesh filename="package://arm/meshes/a.stl"/></geometry></visual>'
    + '<visual><geometry><mesh filename="/opt/robot/b.stl"/></geometry></visual></link></robot>';
  const files = () => [['desc/r.urdf', encode(description), '1-1'], ['vendor/arm-1.2/meshes/a.stl', encode('a'), '1-1'], ['opt/b.stl', encode('b'), '1-1']];
  const found = engine({ kind: 'urdf', document: 'desc/r.urdf', files,
    extra: () => ({ packages: { arm: 'vendor/arm-1.2' }, references: { '/opt/robot/b.stl': 'opt/b.stl' } }) });
  const { robot } = await (await found.client.robotDocument('/w/desc/r.urdf')).resolve();
  assert.deepEqual(robot.visuals.map(visual => decodeURIComponent(new URL(visual.mesh.url, 'http://x').searchParams.get('name'))),
    ['vendor/arm-1.2/meshes/a.stl', 'opt/b.stl']);
  found.client.dispose();
  // A file the engine reads none of (an .obj): there, so the resolver says it cannot draw it rather than that it is missing.
  const obj = '<robot name="r"><link name="a"><visual><geometry><mesh filename="part.obj"/></geometry></visual></link></robot>';
  const unsent = engine({ kind: 'urdf', document: 'r.urdf', files: () => [['r.urdf', encode(obj), '1-1']], extra: () => ({ unsent: ['part.obj'] }) });
  await assert.rejects((await unsent.client.robotDocument('/w/r.urdf')).resolve(), /names 'part.obj', a .obj the viewer cannot draw/);
  unsent.client.dispose();
});

test("a share holds a robot's files alone, which the page resolves; an earlier release's holds the robot its server resolved", async () => {
  const shared = { 'files/robot/kinds.srdf': fixture('kinds.srdf'), 'files/robot/kinds.urdf': fixture('kinds.urdf'),
    ...Object.fromEntries(KINDS_MESHES.map(mesh => [`files/robot/${mesh}`, encode(mesh)])) };
  const document = { id: '5b1a2f2c-2b65-5151-8299-282973f2a9fc', kind: 'srdf', name: 'kinds.srdf', version: 'v1', file: 'files/robot/kinds.srdf',
    urdf: 'files/robot/kinds.urdf', packages: {}, references: {}, leftOut: [] };
  const manifest = { format: 'view-bundle/1', document, files: Object.fromEntries(Object.entries(shared).map(([path, bytes]) => [path, { bytes: bytes.byteLength, sha256: sha(bytes) }])) };
  const share = await openViewBundle(viewBundleMemorySource({ ...shared, 'manifest.json': encode(JSON.stringify(manifest)) }));
  assert.equal(share.robot, undefined);
  const source = await share.robotDocument(share.file);
  assert.equal(source.next, undefined, 'a share does not change');
  const { robot, primitives, version } = await source.resolve();
  assert.equal(version, 'v1');
  assert.deepEqual(robot.articulation, EXPECTED['kinds.srdf'].payload.articulation);
  const resources = robotResources(share.resources, primitives);
  const odd = robot.visuals.find(visual => visual.mesh.format === '3mf');
  assert.equal(odd.mesh.url, 'files/robot/meshes/odd%20name.3mf');
  assert.equal(new TextDecoder().decode(await resources.readBytes(odd.mesh.url)), 'meshes/odd name.3mf');
  const primitive = robot.visuals.find(visual => visual.mesh.url.startsWith(ROBOT_PRIMITIVE));
  assert.deepEqual(new Uint8Array(await resources.readBytes(primitive.mesh.url)), primitives.get(primitive.mesh.url.slice(ROBOT_PRIMITIVE.length)));
  share.dispose();

  // A mesh a share left out is said as `cad share` said it, by the path its description's reference leads to.
  const description = '<robot name="r"><link name="a"><visual><geometry><mesh filename="../parts/tip.stl"/></geometry></visual></link></robot>';
  const held = { 'files/r.urdf': encode(description) };
  const leftOut = [{ name: '../parts/tip.stl', reason: 'outside', said: 'left out, outside the project' }];
  const leaving = await openViewBundle(viewBundleMemorySource({ ...held, 'manifest.json': encode(JSON.stringify({ format: 'view-bundle/1',
    document: { id: document.id, kind: 'urdf', name: 'r.urdf', version: 'v2', file: 'files/r.urdf', urdf: null, packages: {}, references: {}, leftOut },
    files: { 'files/r.urdf': { bytes: held['files/r.urdf'].byteLength, sha256: sha(held['files/r.urdf']) } } })) }));
  await assert.rejects((await leaving.robotDocument(leaving.file)).resolve(), (error) => {
    assert.match(error.message, /^error: left_out_mesh_file at \/robot\/link\[@name='a'\]\/visual\/geometry\/mesh: r.urdf references mesh file '..\/parts\/tip.stl', left out, outside the project, so the viewer does not read it, as a share of the robot would not hold it$/);
    assert.equal(error.version, 'v2', 'a refusal names the version it is of');
    return true;
  });
  leaving.dispose();

  // An earlier release's share: no file of the robot, its structure (`structure.json`) the page draws as it is.
  // (Goes with `bundle.js`'s reading of it.)
  const structure = encode(JSON.stringify({ schemaVersion: 2, kind: 'urdf', name: 'arm', visuals: [] }));
  const earlier = await openViewBundle(viewBundleMemorySource({ 'structure.json': structure, 'manifest.json': encode(JSON.stringify({
    format: 'view-bundle/1', document: { id: document.id, kind: 'urdf', name: 'arm.urdf', version: 'v0' },
    files: { 'structure.json': { bytes: structure.byteLength, sha256: sha(structure) } } })) }));
  assert.equal(earlier.robotDocument, undefined);
  assert.equal((await earlier.robot(earlier.file)).name, 'arm');
  earlier.dispose();
});

test('a robot document is of a URDF or an SRDF, and a primitive is answered from the page alone', async () => {
  assert.throws(() => robotDocument({ doc: 'd', kind: 'stl', read: async () => ({}) }), /a URDF or an SRDF, not a stl/);
  const asked = [];
  const base = { cacheKey: url => `base:${url}`, readBytes: async (url) => { asked.push(url); return new ArrayBuffer(1); }, resolveDependency: (from, ref) => `${from}/${ref}`,
    workerTicket: async url => ({ kind: 'url', url }), byteLength: async () => 1, readJson: async () => ({}) };
  const resources = robotResources(base, new Map([['ab', Uint8Array.of(1, 2, 3)]]));
  assert.deepEqual(new Uint8Array(await resources.readBytes(`${ROBOT_PRIMITIVE}ab`)), Uint8Array.of(1, 2, 3));
  assert.equal(resources.cacheKey(`${ROBOT_PRIMITIVE}ab`), `${ROBOT_PRIMITIVE}ab`, 'one key for every host: it is named by its bytes');
  assert.deepEqual(new Uint8Array((await resources.workerTicket(`${ROBOT_PRIMITIVE}ab`)).bytes), Uint8Array.of(1, 2, 3));
  await assert.rejects(resources.readBytes(`${ROBOT_PRIMITIVE}cd`), /holds no primitive cd/);
  await resources.readBytes('files/a.stl');
  assert.deepEqual(asked, ['files/a.stl']);
  assert.equal(resources.cacheKey('files/a.stl'), 'base:files/a.stl');
  assert.throws(() => resources.resolveDependency(`${ROBOT_PRIMITIVE}ab`, 'x.bin'), /names no file beside it/);
});
