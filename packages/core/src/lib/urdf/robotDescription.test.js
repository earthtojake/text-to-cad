// The page's robot resolver keeps to the record of the engine's: every description of `__fixtures__/descriptions` resolves
// here to the payload the engine's robot payload resolved it to when the engine still resolved robots for the page
// (`expected.json`, recorded then; the page is the one resolver now, and the record is its contract), or is refused in
// the same sentence. A payload is compared whole: the same keys in the same order, the same strings, arrays and digests,
// and every number within ONE unit of its twelfth decimal or 1e-9 of itself, whichever is larger. The payload rounds
// every number it derives to twelve decimals, so a sine or an arctangent that V8 and the platform's C library round
// one bit apart can at most move that last decimal; everything else (the parse, the rounding, `math.hypot`) is ported
// to the bit. A primitive's mesh is the same GLB to the byte, so it is named by the same sha256. A change of what the
// resolver answers changes the record with it, in the same change, saying why.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { JSDOM } from 'jsdom';
import { locateRobotPayload, resolveRobotDescription, robotFileSet, RobotReadError } from './robotDescription.js';
import { pyFloat, pyFloatRepr, pyG, pyHypot, pyMod, pyRepr, pyRound, pySplit, pyStrip, round12, rootStartTag } from './pyForms.js';
import { primitiveGlb } from './primitiveMesh.js';

const HERE = path.join(path.dirname(fileURLToPath(import.meta.url)), '__fixtures__', 'descriptions');
const CASES = JSON.parse(fs.readFileSync(path.join(HERE, 'cases.json'), 'utf8'));
const EXPECTED = JSON.parse(fs.readFileSync(path.join(HERE, 'expected.json'), 'utf8'));
const { DOMParser } = new JSDOM().window;

/** The fixture folder as the page holds it: every file by its path in it, and the placeholder meshes. */
function fixtureFiles() {
  const files = new Map();
  for (const name of fs.readdirSync(HERE, { recursive: true })) {
    const full = path.join(HERE, name);
    if (fs.statSync(full).isFile() && /\.(urdf|srdf|xml)$/.test(name)) files.set(name.split(path.sep).join('/'), fs.readFileSync(full));
  }
  for (const mesh of CASES.meshes) files.set(mesh, new Uint8Array(0));
  return files;
}

/** Where `found` differs from `want` past the bar, as `where: found / want` lines. */
function differences(found, want, where = '$', out = []) {
  if (typeof want === 'number' && typeof found === 'number') {
    if (Math.abs(found - want) > Math.max(1e-12, 1e-9 * Math.max(Math.abs(found), Math.abs(want)))) out.push(`${where}: ${found} / ${want}`);
  } else if (want && typeof want === 'object') {
    if (!found || typeof found !== 'object' || Array.isArray(found) !== Array.isArray(want)) out.push(`${where}: ${JSON.stringify(found)} / ${JSON.stringify(want)}`);
    else if (Object.keys(found).join('\u0000') !== Object.keys(want).join('\u0000')) {
      out.push(`${where}: keys ${Object.keys(found).join(',')} / ${Object.keys(want).join(',')}`);
    } else for (const key of Object.keys(want)) differences(found[key], want[key], `${where}.${key}`, out);
  } else if (found !== want) out.push(`${where}: ${JSON.stringify(found)} / ${JSON.stringify(want)}`);
  return out;
}

test('every fixture description resolves to the payload the engine resolves it to, or is refused in its words', async () => {
  assert.deepEqual(Object.keys(EXPECTED), CASES.cases, 'expected.json records every case of cases.json, in its order');
  const files = robotFileSet({ files: fixtureFiles(), DOMParser });
  for (const name of CASES.cases) {
    const want = EXPECTED[name];
    let resolved;
    try {
      resolved = await resolveRobotDescription(files, name);
    } catch (error) {
      if (!(error instanceof RobotReadError)) throw error;
      assert.equal(error.message, want.refused, `${name} is refused as the engine refuses it`);
      continue;
    }
    assert.ok(want.payload, `${name} is refused by the engine: ${want.refused}`);
    assert.deepEqual(differences(resolved.payload, want.payload), [], `${name}: the page's payload is the engine's`);
    for (const visual of resolved.payload.visuals) {
      if (visual.mesh.object) assert.ok(resolved.primitives.has(visual.mesh.object), `${name}: ${visual.id}'s primitive is made`);
    }
  }
});

test("the fixtures reach every joint, a mimic chain, a four-bar, every primitive, each mesh format, packages and an SRDF's poses", () => {
  const payloads = Object.values(EXPECTED).filter(found => found.payload).map(found => found.payload);
  const joints = payloads.flatMap(payload => payload.joints);
  assert.deepEqual([...new Set(joints.map(joint => joint.type))].sort(), ['continuous', 'fixed', 'prismatic', 'revolute']);
  assert.ok(joints.some(joint => joint.mimic) && joints.some(joint => joint.fourBar));
  const meshes = payloads.flatMap(payload => payload.visuals.map(visual => visual.mesh));
  assert.deepEqual([...new Set(meshes.map(mesh => mesh.format))].sort(), ['3mf', 'glb', 'stl']);
  const shapes = payloads.flatMap(payload => payload.links.flatMap(link => link.visuals.map(visual => visual.type)));
  assert.deepEqual([...new Set(shapes)].sort(), ['box', 'cylinder', 'mesh', 'sphere']);
  assert.ok(meshes.some(mesh => mesh.path?.startsWith('ros/arm_pkg/meshes/')) && meshes.some(mesh => mesh.path?.startsWith('ros/tooling/')), 'package:// by folder and by package.xml');
  const srdf = EXPECTED['kinds.srdf'].payload;
  assert.deepEqual(Object.keys(srdf.articulation.poses), ['arm/home', 'rail/out', 'everything/Home']);
  assert.ok(Object.values(EXPECTED['wiper.urdf'].payload.articulation.joints).some(joint => joint.turn?.curve?.period === 360));
});

test("a primitive's GLB is the engine's to the byte, so it is named by the engine's digest", async () => {
  const { payload, primitives } = await resolveRobotDescription(robotFileSet({ files: fixtureFiles(), DOMParser }), 'kinds.urdf');
  const objects = payload.visuals.filter(visual => visual.mesh.object).map(visual => visual.mesh.object);
  assert.deepEqual(objects, EXPECTED['kinds.urdf'].payload.visuals.filter(visual => visual.mesh.object).map(visual => visual.mesh.object));
  assert.equal(objects.length, 6, 'a box, cylinders and spheres');
  for (const object of objects) {
    const digest = [...new Uint8Array(await crypto.subtle.digest('SHA-256', primitives.get(object)))].map(byte => byte.toString(16).padStart(2, '0')).join('');
    assert.equal(digest, object);
  }
  assert.throws(() => primitiveGlb('cone', {}), /not a primitive shape/);
});

test("Python's forms: float(), round(x, 12) to even, % and round() of a float, %g, repr of a float, hypot to the bit", () => {
  assert.deepEqual(['1_000', ' 2.5 ', '.5', '5.', '-1e-3', 'inf', '-Infinity', '0x10', '', '1,5', '1__0'].map(pyFloat),
    [1000, 2.5, 0.5, 5, -0.001, Infinity, -Infinity, null, null, null, null]);
  assert.ok(Number.isNaN(pyFloat('nan')));
  // As CPython reads them: any script's decimal digits, its white space and not JavaScript's (U+0085 is, U+FEFF and,
  // to float(), U+001C are not), each case CPython's answer.
  assert.deepEqual(['\u0661.\u0665', '\u00851.5', '\ufeff1', '\uff11\uff12', '1\u00a0', '\x1c1', '\u0661e\u0662', '1\ud800'].map(pyFloat),
    [1.5, 1.5, null, 12, 1, null, 100, null]);
  assert.deepEqual(['1\ufeff2', '1\u00852', '1\x1c2', ' \u3000 '].map(pySplit), [['1\ufeff2'], ['1', '2'], ['1', '2'], []]);
  assert.deepEqual(['\u0085a\ufeff', '\x1fa\u2029'].map(pyStrip), ['a\ufeff', 'a']);
  assert.equal(pyRepr('a\ufeff\u0085\u2028\u{e0001}'), "'a\\ufeff\\x85\\u2028\\U000e0001'");
  assert.equal(round12(1 / 8192), 0.000122070312, 'a tie at the twelfth decimal goes to even');
  assert.equal(round12(3 / 8192), 0.000366210938);
  assert.equal(round12(0.1 + 0.2), 0.3);
  assert.ok(Object.is(round12(-1e-14), 0), 'negative zero is zero');
  assert.deepEqual([pyRound(2.5), pyRound(3.5), pyRound(-2.5), pyRound(-0.4)], [2, 4, -2, 0]);
  assert.deepEqual([pyMod(-1, 3), pyMod(1, -3), pyMod(5.5, 2)], [2, -2, 1.5]);
  assert.deepEqual([0.25, 1e-5, 123456789, 0.2154070, -57.29577951308232, 360].map(pyG), ['0.25', '1e-05', '1.23457e+08', '0.215407', '-57.2958', '360']);
  assert.deepEqual([1, -0, 0.05000000074505806, 5e-5, 1e16, 123.456].map(pyFloatRepr), ['1.0', '-0.0', '0.05000000074505806', '5e-05', '1e+16', '123.456']);
  // Vectors V8's Math.hypot rounds one place from CPython's (read with Python 3.14).
  assert.equal(pyHypot(-70.2226554836252, -32.17071328878902, -93.17824467698962), 121.03041525900143);
  assert.equal(pyHypot(3, -4), 5);
  assert.equal(pyHypot(0, 0, 0), 0);
  assert.deepEqual(rootStartTag('<?xml version="1.0"?><!-- c --><robot name=" arm &amp; co "><link'), { tag: 'robot', name: ' arm & co ' });
  assert.equal(rootStartTag('<x:robot xmlns:x="u" name="a"/>').tag, '{u}robot');
});

test("a package's folder may be named outright, as cad inspect --packages names one", async () => {
  const urdf = '<robot name="r"><link name="a"><visual><geometry><mesh filename="package://arm/meshes/a.stl"/></geometry></visual></link></robot>';
  const files = new Map([['desc/r.urdf', new TextEncoder().encode(urdf)], ['vendor/arm-1.2/meshes/a.stl', new Uint8Array(0)]]);
  await assert.rejects(resolveRobotDescription(robotFileSet({ files, DOMParser }), 'desc/r.urdf'), /no folder named 'arm'.* holds desc, so its package cannot be found/);
  const { payload } = await resolveRobotDescription(robotFileSet({ files, DOMParser, packages: { arm: 'vendor/arm-1.2' } }), 'desc/r.urdf');
  assert.deepEqual(payload.visuals[0].mesh, { format: 'stl', path: 'vendor/arm-1.2/meshes/a.stl' });
  assert.equal(payload.links[0].visuals[0].path, 'vendor/arm-1.2/meshes/a.stl');
  const located = locateRobotPayload(payload, { fileUrl: file => `files/${file}`, objectUrl: digest => `parts/${digest}.glb` });
  assert.deepEqual(located.visuals[0].mesh, { format: 'stl', url: 'files/vendor/arm-1.2/meshes/a.stl' });
  assert.equal(payload.visuals[0].mesh.path, 'vendor/arm-1.2/meshes/a.stl', 'locating copies');
});

test("files read by a read() of them: each once, an SRDF's URDF named where they cannot be listed, the refusals the page's own", async () => {
  const all = fixtureFiles();
  const reads = new Map();
  const read = async (file) => { reads.set(file, (reads.get(file) || 0) + 1); return all.get(file) ?? null; };
  const resolved = await resolveRobotDescription(robotFileSet({ read, DOMParser }), 'kinds.srdf', { urdf: 'kinds.urdf' });
  assert.deepEqual(differences(resolved.payload, EXPECTED['kinds.srdf'].payload), []);
  assert.ok([...reads.values()].every(count => count === 1), 'every file read once');
  await assert.rejects(resolveRobotDescription(robotFileSet({ read, DOMParser }), 'kinds.srdf'), /cannot be listed.*name it \(urdf\)/);
  await assert.rejects(resolveRobotDescription(robotFileSet({ read, DOMParser }), 'absent.urdf'), /no file is at absent.urdf/);
  await assert.rejects(resolveRobotDescription(robotFileSet({ read, DOMParser }), 'kinds.sdf'), /kinds.sdf is not a robot description: one of .urdf, .srdf/);
  const broken = robotFileSet({ files: { 'x.urdf': new TextEncoder().encode('<robot><link') }, DOMParser });
  await assert.rejects(resolveRobotDescription(broken, 'x.urdf'), /^RobotReadError: error: invalid_xml at \/: x.urdf could not be parsed as URDF XML: /);
  const latin = robotFileSet({ files: { 'x.urdf': Uint8Array.of(0x3c, 0xe9, 0x3e) }, DOMParser });
  await assert.rejects(resolveRobotDescription(latin, 'x.urdf'), /error: unreadable_file at \/: x.urdf could not be read/);
  assert.throws(() => robotFileSet({}), /map of paths to bytes, or a read\(path\)/);
});
