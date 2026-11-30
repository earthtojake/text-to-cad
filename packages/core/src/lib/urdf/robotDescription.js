// A robot description resolved in the page, on every host: a URDF, or an SRDF with the URDF it plans for, and the
// files they name, read from the files the page holds (an engine's listing of the robot's files, a share's, files in
// hand: `client/robotDocument.js`) into the payload the page plays and draws: the articulation
// (`common/articulation.js`), the visuals and the facts as written. It is the engine's former viewer payload ported
// (over `cad.engine.urdf_source` and `cad.engine.robot_model`, which still read a description for the command line's
// stills and inspection), the same reads in the same order of operations, and it refuses what the engine refuses (its
// validators' findings, `urdfValidation.js` and `srdfValidation.js`, and what the page cannot draw), in the engine's
// words where they name nothing only the engine has. The robot fixtures hold it to the engine's record
// (`__fixtures__/descriptions/expected.json`, `robotDescription.test.js`).
//
// A file of the set is named by its path in it (`meshReference.js`); a refusal names a file by that path, as the
// engine names one by its path from where it runs. A visual's mesh is `{ format, path }` for a link mesh file
// (its path in the set, where the engine gives the file's path on its computer) or `{ format: 'glb', object }` for
// a primitive, the sha256 of the GLB `primitiveMesh.js` makes for it (byte for byte the engine's); the host names
// each by its URL (`locateRobotPayload`).

import { folderOf, leftOutClause, meshFile, packageFile, posixName, posixSuffix, referenceScheme, splitUrl, displayFolder } from './meshReference.js';
import { primitiveGlb } from './primitiveMesh.js';
import { byCodePoint, formatFindings, validateUrdfText } from './urdfValidation.js';
import { groupLinkNames, pairedUrdfRobot, parseSrdfText, validateSrdfAgainstUrdf } from './srdfValidation.js';
import {
  attr, childrenNamed, degrees, firstNamed, localName, parseXml, pyFloat, pyG, pyHypot, pyMod, pyRepr, pyRound, pySplit,
  radians, rootStartTag, round12, stripped,
} from './pyForms.js';

export const ROBOT_PAYLOAD_SCHEMA_VERSION = 2;
const ARTICULATION_SCHEMA_VERSION = 2;
/** The robot descriptions, by suffix. */
export const ROBOT_SUFFIXES = Object.freeze(['.urdf', '.srdf']);
/** The mesh files the page decodes, by suffix: what a link mesh may be. */
export const DRAWABLE_MESH_FORMATS = Object.freeze({ '.stl': 'stl', '.3mf': '3mf', '.glb': 'glb' });
const DRAWABLE_SHAPES = ['box', 'cylinder', 'sphere'];
const DECODED_TO_METRES = { glb: 0.001, stl: 1, '3mf': 1 };
const MOVING = ['revolute', 'continuous', 'prismatic'];
const ANGULAR = ['revolute', 'continuous'];
const TCAD_NAMESPACE = 'https://text-to-cad.dev/urdf';
const FOUR_BAR_LENGTHS = ['input_length', 'ground_length', 'output_length', 'coupler_length'];
const FOUR_BAR_ZEROS = ['input_zero', 'output_zero'];
const INERTIA = ['ixx', 'ixy', 'ixz', 'iyy', 'iyz', 'izz'];

export const FOUR_BAR_CURVE_TOLERANCE_DEG = 0.01;
const FOUR_BAR_INITIAL_INTERVALS = 64;
const FOUR_BAR_MAX_KEYS = 2049;
const FOUR_BAR_INTERSECTION_TOLERANCE = 1e-12;
const FOUR_BAR_AXIS_ALIGNMENT_TOLERANCE = 1e-9;
const FOUR_BAR_GEOMETRY_ABSOLUTE_TOLERANCE_M = 1e-9;
const FOUR_BAR_GEOMETRY_RELATIVE_TOLERANCE = 1e-8;
const FOUR_BAR_JOINT_LIMIT_TOLERANCE_DEG = 1e-6;
const FOUR_BAR_ZERO_POSE_TOLERANCE_RAD = 1e-7;

/** A description this cannot resolve, and what to change (the engine's `RobotReadError`). */
export class RobotReadError extends Error {
  constructor(message) {
    super(message);
    this.name = 'RobotReadError';
  }
}

// ---- matrices (row-major 4x4 arrays) -------------------------------------------------------------------------

const IDENTITY = Object.freeze([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]);

function multiply(a, b) {
  const out = [];
  for (let i = 0; i < 4; i += 1) {
    const row = [];
    for (let j = 0; j < 4; j += 1) {
      let sum = 0;
      for (let k = 0; k < 4; k += 1) sum += a[i][k] * b[k][j];
      row.push(sum);
    }
    out.push(row);
  }
  return out;
}
const translation = (x, y, z) => [[1, 0, 0, x], [0, 1, 0, y], [0, 0, 1, z], [0, 0, 0, 1]];
function rpy(roll, pitch, yaw) {
  const sr = Math.sin(roll), cr = Math.cos(roll), sp = Math.sin(pitch), cp = Math.cos(pitch), sy = Math.sin(yaw), cy = Math.cos(yaw);
  return [
    [cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr, 0],
    [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr, 0],
    [-sp, cp * sr, cp * cr, 0],
    [0, 0, 0, 1],
  ];
}
const pose = (xyz, angles) => multiply(translation(...xyz), rpy(...angles));
const rotate = (m, v) => [0, 1, 2].map(i => m[i][0] * v[0] + m[i][1] * v[1] + m[i][2] * v[2]);
function unit(v) {
  const length = pyHypot(v[0], v[1], v[2]);
  if (!Number.isFinite(length) || length < 1e-12) return null;
  return [v[0] / length, v[1] / length, v[2] / length];
}
const scale = (x, y, z) => [[x, 0, 0, 0], [0, y, 0, 0], [0, 0, z, 0], [0, 0, 0, 1]];
const flat = m => m.flatMap(row => row.map(round12));

// ---- the files the page holds ---------------------------------------------------------------------------------

/**
 * The files a description is read from: `files`, its paths to their bytes (a Map or a record of ArrayBuffers,
 * typed arrays or Blobs), or `read(path)`, the bytes of a path or null where the set holds no such file (and
 * `list()`, its paths, where it can say them, or `names`, every path it holds, so that a file is known to be there
 * without reading it); `packages`, a ROS package's folder in the set by its name. Where a host says which files a
 * description names (an engine's listing of a robot's files, a share's manifest), `references` is the path of the
 * file each reference by an absolute path names (as written), and `leftOut` each file it leaves out, by its path,
 * with why (`reason`) and that in words (`said`). Every file is read once.
 */
export function robotFileSet({ files, read, list, names = null, packages = null, references = null, leftOut = null,
  DOMParser = globalThis.DOMParser } = {}) {
  const held = files instanceof Map ? files : files ? new Map(Object.entries(files)) : null;
  if (!held && typeof read !== 'function') throw new TypeError('A robot description is read from its files: a map of paths to bytes, or a read(path) of them.');
  const listed = names ? new Set(names) : null;
  const reads = new Map();
  const bytes = path => {
    if (!reads.has(path)) {
      reads.set(path, (async () => {
        const value = held ? held.get(path) : await read(path);
        if (value === undefined || value === null) return null;
        if (typeof Blob !== 'undefined' && value instanceof Blob) return new Uint8Array(await value.arrayBuffer());
        if (value instanceof ArrayBuffer) return new Uint8Array(value.slice(0));
        if (ArrayBuffer.isView(value)) return new Uint8Array(value.buffer, value.byteOffset, value.byteLength).slice();
        throw new TypeError(`The file ${path} is no bytes.`);
      })());
    }
    return reads.get(path);
  };
  const decoder = new TextDecoder('utf-8', { fatal: true });
  return {
    packages,
    references: references && typeof references === 'object' ? new Map(Object.entries(references)) : null,
    leftOut: Array.isArray(leftOut) ? new Map(leftOut.filter(each => typeof each?.name === 'string').map(each => [each.name, each])) : null,
    DOMParser,
    bytes,
    async exists(path) {
      if (listed) return listed.has(path);
      return held && !reads.has(path) ? held.has(path) : (await bytes(path)) !== null;
    },
    /** The file's text (UTF-8), null where there is no file; a file that is no UTF-8 is refused, as the engine's
     * validator refuses it (`unreadable_file`). */
    async text(path) {
      const found = await bytes(path);
      if (found === null) return null;
      try {
        return decoder.decode(found);
      } catch (error) {
        throw new RobotReadError(formatFindings([{ severity: 'error', code: 'unreadable_file', path: '/', hint: null,
          message: `${path} could not be read: ${error.message}` }]));
      }
    },
    list: () => (held ? [...held.keys()] : listed ? [...listed] : typeof list === 'function' ? [...list()] : null),
  };
}

// ---- reading a description (the engine's `urdf_source`, in the payload's dialect) ---------------------------------

function optionalNumbers(raw, count) {
  const values = pySplit(raw).map(pyFloat);
  return values.length === count && values.every(value => value !== null && Number.isFinite(value)) ? values : null;
}

function optionalNumber(element, name) {
  const raw = element ? element.attrib.get(name) : undefined;
  if (raw === undefined || !String(raw).trim()) return null;
  const value = pyFloat(raw);
  return value !== null && Number.isFinite(value) ? value : null;
}

/** `numbers` in the payload's dialect: `count` finite numbers (`fallback` when nothing is written), else refused
 * (`lenient`: null, as the dialect reads a colour). */
function numbers(raw, count, where, { fallback = null, lenient = false } = {}) {
  const found = optionalNumbers(raw, count);
  if (found === null && !pySplit(raw).length && fallback !== null) return [...fallback];
  if (found === null && !lenient) throw new RobotReadError(`${where} must be ${count} numbers, not ${pyRepr(stripped(raw))}`);
  return found;
}

function origin(element, where) {
  if (!element) return IDENTITY;
  return pose(numbers(attr(element, 'xyz'), 3, `${where} origin xyz`, { fallback: [0, 0, 0] }),
    numbers(attr(element, 'rpy'), 3, `${where} origin rpy`, { fallback: [0, 0, 0] }));
}

const originFacts = element => ({ xyz: optionalNumbers(element ? attr(element, 'xyz') : undefined, 3) ?? [0, 0, 0],
  rpy: optionalNumbers(element ? attr(element, 'rpy') : undefined, 3) ?? [0, 0, 0] });

function geometryFacts(geometry) {
  const mesh = firstNamed(geometry, 'mesh');
  if (mesh) return { type: 'mesh', filename: stripped(attr(mesh, 'filename')), scale: optionalNumbers(attr(mesh, 'scale'), 3) };
  for (const shape of ['box', 'cylinder', 'sphere']) {
    const element = firstNamed(geometry, shape);
    if (!element) continue;
    const facts = { type: shape, filename: '' };
    if (shape === 'box') facts.size = optionalNumbers(attr(element, 'size'), 3);
    else {
      facts.radius = optionalNumber(element, 'radius');
      if (shape === 'cylinder') facts.length = optionalNumber(element, 'length');
    }
    return facts;
  }
  return { type: 'unknown', filename: '' };
}

const shapeFacts = element => ({ name: stripped(attr(element, 'name')), ...geometryFacts(firstNamed(element, 'geometry')),
  origin: originFacts(firstNamed(element, 'origin')) });

async function shapeOf(files, geometry, base, where) {
  const mesh = firstNamed(geometry, 'mesh');
  if (mesh) {
    const filename = stripped(attr(mesh, 'filename'));
    const meshScale = numbers(attr(mesh, 'scale'), 3, `${where} mesh scale`, { fallback: [1, 1, 1] });
    return [['file', filename ? await meshFile(files, filename, base, where) : null, meshScale], filename];
  }
  const box = firstNamed(geometry, 'box');
  if (box) return [['box', { size: numbers(attr(box, 'size'), 3, `${where} box size`) }], ''];
  const cylinder = firstNamed(geometry, 'cylinder');
  if (cylinder) {
    const dimensions = {};
    for (const key of ['radius', 'length']) {
      const value = optionalNumber(cylinder, key);
      if (value !== null) dimensions[key] = value;
    }
    return [['cylinder', dimensions], ''];
  }
  const sphere = firstNamed(geometry, 'sphere');
  if (sphere) {
    const radius = optionalNumber(sphere, 'radius');
    return [['sphere', radius === null ? {} : { radius }], ''];
  }
  return [['unknown'], ''];
}

/** `#rrggbb` of a colour's numbers, each clamped to 0..1, half rounding up. */
const hexColor = rgb => `#${rgb.slice(0, 3).map(channel => Math.floor(Math.max(0, Math.min(1, channel)) * 255 + 0.5).toString(16).padStart(2, '0')).join('')}`;

function fourBarOf(joint) {
  const elements = joint.children.filter(child => localName(child.tag) === 'four_bar');
  if (!elements.length) return null;
  const tagged = elements.filter(element => element.tag === `{${TCAD_NAMESPACE}}four_bar`);
  const element = (tagged.length ? tagged : elements)[0];
  const found = { joint: stripped(attr(joint, 'name')), driver: stripped(attr(element, 'driver')),
    namespace: element.tag.startsWith('{') ? element.tag.slice(1).split('}')[0] : '' };
  for (const key of [...FOUR_BAR_LENGTHS, ...FOUR_BAR_ZEROS]) {
    const raw = attr(element, key);
    const value = raw === undefined ? null : pyFloat(raw);
    found[key] = value === null || !Number.isFinite(value) ? 0 : value;
  }
  return found;
}

function treeRoot(file, links, joints) {
  const childrenOf = new Set();
  for (const joint of joints) {
    if (childrenOf.has(joint.child)) throw new RobotReadError(`${file}: link ${pyRepr(joint.child)} has more than one parent joint`);
    childrenOf.add(joint.child);
  }
  const roots = links.filter(link => !childrenOf.has(link));
  if (roots.length !== 1) throw new RobotReadError(`${file}: the links must form one tree; its roots are ${roots.join(', ') || 'none'}`);
  const reached = new Set(), pending = [roots[0]], byParent = new Map();
  for (const joint of joints) {
    if (!byParent.has(joint.parent)) byParent.set(joint.parent, []);
    byParent.get(joint.parent).push(joint.child);
  }
  while (pending.length) {
    const link = pending.pop();
    if (reached.has(link)) throw new RobotReadError(`${file}: the joints make a cycle at ${pyRepr(link)}`);
    reached.add(link);
    pending.push(...(byParent.get(link) || []));
  }
  if (reached.size !== links.length) {
    throw new RobotReadError(`${file}: links ${links.filter(link => !reached.has(link)).sort(byCodePoint).join(', ')} hang from no joint of the tree`);
  }
  return roots[0];
}

/** `read_urdf`: the URDF at `path` (its text `text`) read into its articulation at rest. */
async function readUrdf(files, path, text) {
  const file = path, base = folderOf(path);
  const root = parseXml(text, files.DOMParser);
  if (root instanceof Error) throw new RobotReadError(`${file} could not be read: ${root.message}`);
  if (localName(root.tag) !== 'robot') throw new RobotReadError(`${file}: a URDF's root element is <robot>`);
  const named = new Map();
  for (const material of childrenNamed(root, 'material')) {
    const name = stripped(attr(material, 'name'));
    const colour = firstNamed(material, 'color');
    if (name && colour && attr(colour, 'rgba')) {
      const rgba = numbers(attr(colour, 'rgba'), 4, `${file} material`, { lenient: true });
      if (rgba) named.set(name, rgba);
    }
  }
  const links = new Map(), visuals = new Map(), collisions = new Map(), inertials = new Map();
  for (const link of childrenNamed(root, 'link')) {
    const linkName = stripped(attr(link, 'name'));
    if (!linkName || links.has(linkName)) throw new RobotReadError(`${file}: every link has a name of its own (${pyRepr(linkName)})`);
    links.set(linkName, IDENTITY);
    visuals.set(linkName, []);
    let index = 0;
    for (const element of childrenNamed(link, 'visual')) {
      index += 1;
      const where = `${file} link ${pyRepr(linkName)} visual ${index}`;
      const [shape, reference] = await shapeOf(files, firstNamed(element, 'geometry'), base, where);
      const material = firstNamed(element, 'material');
      let materialName = '', rgba = null;
      if (material) {
        materialName = stripped(attr(material, 'name'));
        const inline = firstNamed(material, 'color');
        if (inline && attr(inline, 'rgba')) rgba = numbers(attr(inline, 'rgba'), 4, `${where} material`, { lenient: true });
        if (rgba === null) rgba = named.get(materialName) ?? null;
      }
      const color = rgba !== null ? hexColor(rgba) : '';
      const facts = { ...shapeFacts(element), color, materialName };
      if (shape[0] === 'file' && shape[1] !== null) facts.path = shape[1];
      visuals.get(linkName).push({ id: `${linkName}:v${index}`, link: linkName, local: origin(firstNamed(element, 'origin'), where), shape, color,
        reference, facts });
    }
    collisions.set(linkName, childrenNamed(link, 'collision').map(shapeFacts));
    const inertial = firstNamed(link, 'inertial');
    if (inertial) {
      const inertiaElement = firstNamed(inertial, 'inertia');
      const inertia = Object.fromEntries(INERTIA.map(key => [key, optionalNumber(inertiaElement, key)]));
      inertials.set(linkName, { mass: optionalNumber(firstNamed(inertial, 'mass'), 'value'), origin: originFacts(firstNamed(inertial, 'origin')),
        inertia: Object.values(inertia).every(value => value !== null) ? inertia : null });
    }
  }
  const joints = [], origins = [];
  for (const element of childrenNamed(root, 'joint')) {
    const name = stripped(attr(element, 'name'));
    const where = `${file} joint ${pyRepr(name)}`;
    const kind = stripped(attr(element, 'type')).toLowerCase();
    if (![...MOVING, 'fixed'].includes(kind)) {
      throw new RobotReadError(`${file} joint ${pyRepr(name)} is a ${kind || 'typeless'} joint; a robot's joints are fixed, revolute, continuous and prismatic`);
    }
    const [parent, child] = ['parent', 'child'].map(tag => stripped(attr(firstNamed(element, tag), 'link')));
    if (!links.has(parent) || !links.has(child)) {
      throw new RobotReadError(`${file} joint ${pyRepr(name)} joins links the robot does not have (${pyRepr(parent)}, ${pyRepr(child)})`);
    }
    const joint = { name, type: kind, parent, child, frame: IDENTITY, axis: null, lower: null, upper: null, mimic: null, fourBar: null, facts: null };
    const placed = origin(firstNamed(element, 'origin'), where);
    const axisElement = firstNamed(element, 'axis');
    let axis = null;
    if (kind !== 'fixed') {
      axis = numbers(axisElement ? attr(axisElement, 'xyz') : undefined, 3, `${where} axis`, { fallback: [1, 0, 0] });
      if (axis === null || unit(axis) === null) throw new RobotReadError(`${file} joint ${pyRepr(name)} axis must be nonzero`);
    }
    const limit = firstNamed(element, 'limit');
    if (kind === 'revolute' || kind === 'prismatic') {
      if (!limit) throw new RobotReadError(`${file} joint ${pyRepr(name)}: a ${kind} joint declares a <limit>`);
      [joint.lower, joint.upper] = ['lower', 'upper'].map(key => numbers(attr(limit, key), 1, `${where} limit ${key}`)[0]);
    }
    const mimic = firstNamed(element, 'mimic');
    if (mimic) {
      const multiplier = optionalNumber(mimic, 'multiplier'), offset = optionalNumber(mimic, 'offset');
      joint.mimic = [stripped(attr(mimic, 'joint')), multiplier ?? 1, offset ?? 0];
    }
    joint.fourBar = fourBarOf(element);
    const limits = Object.fromEntries(['lower', 'upper', 'effort', 'velocity'].map(key => [key, optionalNumber(limit, key)]).filter(([, value]) => value !== null));
    joint.facts = { name, type: kind, parent, child, axis: kind === 'fixed' ? null : [...(axis || [])],
      origin: originFacts(firstNamed(element, 'origin')), limit: limit ? limits : null };
    joints.push(joint);
    origins.push([placed, axis]);
  }
  const rootLink = treeRoot(file, [...links.keys()], joints);
  const byParent = new Map();
  joints.forEach((joint, index) => {
    if (!byParent.has(joint.parent)) byParent.set(joint.parent, []);
    byParent.get(joint.parent).push(index);
  });
  const pending = [rootLink];
  while (pending.length) {
    const parentName = pending.shift();
    for (const index of byParent.get(parentName) || []) {
      const joint = joints[index];
      const [placed, axis] = origins[index];
      joint.frame = multiply(links.get(parentName), placed);
      joint.axis = axis === null ? null : unit(rotate(joint.frame, axis));
      links.set(joint.child, joint.frame);
      pending.push(joint.child);
    }
  }
  return { root: rootLink, links, visuals, joints, poses: new Map(), inertials, name: stripped(attr(root, 'name')), home: new Map(), collisions };
}

/** `read_srdf`'s group states over the URDF's articulation: each control's value in degrees or metres, the
 * `home` states the opening. */
function readGroupStates(articulation, srdfPath, root) {
  const byName = new Map(articulation.joints.map(joint => [joint.name, joint]));
  for (const state of childrenNamed(root, 'group_state')) {
    const stateName = stripped(attr(state, 'name'));
    const key = `${stripped(attr(state, 'group'))}/${stateName}`;
    const values = new Map();
    for (const element of childrenNamed(state, 'joint')) {
      const jointName = stripped(attr(element, 'name'));
      const joint = byName.get(jointName);
      if (!joint || !MOVING.includes(joint.type) || joint.mimic !== null) continue;
      const value = numbers(attr(element, 'value'), 1, `${srdfPath} group state ${pyRepr(key)} joint ${pyRepr(jointName)}`)[0];
      values.set(jointName, ANGULAR.includes(joint.type) ? degrees(value) : value);
    }
    articulation.poses.set(key, values);
    if (stateName.toLowerCase() === 'home') for (const [name, value] of values) articulation.home.set(name, value);
  }
}

// ---- the page's view of it (the engine's former viewer payload) -------------------------------------------------

function meshScale(format, written = [1, 1, 1]) {
  const factor = DECODED_TO_METRES[format];
  return scale(...(written || [1, 1, 1]).map(value => factor * value));
}

function drawableFormat(reference, where) {
  const suffix = posixSuffix(splitUrl(reference).path || reference);
  if (!Object.hasOwn(DRAWABLE_MESH_FORMATS, suffix)) {
    const formats = Object.keys(DRAWABLE_MESH_FORMATS).sort().join(', ');
    throw new RobotReadError(`${where} names ${pyRepr(reference)}, a ${suffix || 'file with no extension'} the viewer cannot draw: `
      + `export the link as one of ${formats} and name that file`);
  }
  return DRAWABLE_MESH_FORMATS[suffix];
}

async function meshOfFile(files, visual, where, base) {
  const { reference } = visual;
  const path = visual.shape[1];
  const format = drawableFormat(reference, where);
  if (referenceScheme(reference) === 'package') {
    if (path === null) throw new RobotReadError((await packageFile(files, reference, base, where)).refused);
  } else if (path === null) {
    throw new RobotReadError(`${where} names ${pyRepr(reference)}, which is not a local file: the viewer draws the meshes beside `
      + 'the description; copy the file next to it and name it by a relative path');
  }
  if (!await files.exists(path)) {
    const left = leftOutClause(files, path);
    throw new RobotReadError(left ? `${where} names ${pyRepr(reference)}, ${left}` : `${where} names ${pyRepr(reference)}, and no file is at ${path}`);
  }
  return { format, path };
}

function fourBarFacts(fourBar) {
  if (!fourBar) return null;
  return { driver: fourBar.driver, inputLength: fourBar.input_length, groundLength: fourBar.ground_length, outputLength: fourBar.output_length,
    couplerLength: fourBar.coupler_length, inputZero: fourBar.input_zero, outputZero: fourBar.output_zero };
}

async function described(files, articulation, display, base) {
  const description = { kind: 'urdf', name: articulation.name, display, links: [], joints: [], root: articulation.root, poses: new Map(),
    home: new Map(), srdf: null };
  const undrawable = [];
  for (const [name, placement] of articulation.links) {
    const link = { name, placement, visuals: [], collisions: [], inertial: null };
    let index = 0;
    for (const visual of articulation.visuals.get(name) || []) {
      index += 1;
      const where = `${display} link ${pyRepr(name)} visual ${index}`;
      const { shape } = visual;
      let mesh, local, label;
      try {
        if (shape[0] === 'file') {
          mesh = await meshOfFile(files, visual, where, base);
          local = multiply(visual.local, meshScale(mesh.format, shape[2]));
          label = posixName(visual.reference) || 'mesh';
        } else if (DRAWABLE_SHAPES.includes(shape[0])) {
          mesh = { format: 'glb', primitive: { shape: shape[0], dimensions: { ...shape[1] } } };
          local = multiply(visual.local, meshScale('glb'));
          label = shape[0];
        } else {
          throw new RobotReadError(`${where} uses geometry the viewer cannot draw; give it a mesh, box, cylinder or sphere`);
        }
      } catch (error) {
        if (!(error instanceof RobotReadError)) throw error;
        undrawable.push(error.message);
        continue;
      }
      link.visuals.push({ id: visual.id, label: visual.facts.name || label, local, color: visual.color, mesh, facts: visual.facts });
    }
    link.collisions = articulation.collisions.get(name) || [];
    link.inertial = articulation.inertials.get(name) ?? null;
    description.links.push(link);
  }
  if (undrawable.length) throw new RobotReadError(undrawable.join('; '));
  for (const linked of articulation.joints) {
    const joint = { name: linked.name, type: linked.type, parent: linked.parent, child: linked.child, frame: linked.frame, axis: linked.axis,
      lower: linked.lower, upper: linked.upper, mimic: linked.mimic, fourBar: linked.fourBar?.namespace === TCAD_NAMESPACE ? linked.fourBar : null };
    joint.facts = { ...linked.facts,
      mimic: joint.mimic ? { joint: joint.mimic[0], multiplier: joint.mimic[1], offset: joint.mimic[2] } : null,
      fourBar: fourBarFacts(joint.fourBar) };
    description.joints.push(joint);
  }
  return description;
}

// ---- the four-bar linkage -------------------------------------------------------------------------------------

function wrapAngle(value) {
  const wrapped = pyMod(value + Math.PI, 2 * Math.PI) - Math.PI;
  return wrapped === -Math.PI && value > 0 ? Math.PI : wrapped;
}

function fourBarCandidates(fourBar, driverRad) {
  const outputAngle = fourBar.output_zero + driverRad;
  const pinX = fourBar.ground_length + fourBar.output_length * Math.cos(outputAngle);
  const pinY = fourBar.output_length * Math.sin(outputAngle);
  const distance = pyHypot(pinX, pinY);
  const crank = fourBar.input_length, coupler = fourBar.coupler_length;
  if (distance <= FOUR_BAR_INTERSECTION_TOLERANCE) throw new RobotReadError('the output pin coincides with the input pivot');
  if (distance < Math.abs(crank - coupler) - FOUR_BAR_INTERSECTION_TOLERANCE || distance > crank + coupler + FOUR_BAR_INTERSECTION_TOLERANCE) {
    throw new RobotReadError(`the output pin is ${pyG(distance)} m from the input pivot, outside the ${pyG(Math.abs(crank - coupler))} to ${pyG(crank + coupler)} m `
      + `that input_length ${pyG(crank)} and coupler_length ${pyG(coupler)} reach`);
  }
  const along = (crank * crank - coupler * coupler + distance * distance) / (2 * distance);
  const height = Math.sqrt(Math.max(0, crank * crank - along * along));
  const unitX = pinX / distance, unitY = pinY / distance;
  const baseX = along * unitX, baseY = along * unitY;
  return [Math.atan2(baseY + height * unitX, baseX - height * unitY), Math.atan2(baseY - height * unitX, baseX + height * unitY)];
}

/** `four_bar_input_angle`: the derived joint's value (radians, in (-pi, pi]) at a driver angle, on its branch. */
export function fourBarInputAngle(fourBar, driverRad) {
  const candidates = fourBarCandidates(fourBar, driverRad);
  return wrapAngle(candidates[fourBar.branch === 1 ? 1 : 0] - fourBar.input_zero);
}

function fourBarBranch(fourBar) {
  const [first, second] = fourBarCandidates(fourBar, 0);
  return Math.abs(wrapAngle(first - fourBar.input_zero)) <= Math.abs(wrapAngle(second - fourBar.input_zero)) ? 0 : 1;
}

function fourBarGeometry(joint, driver, where) {
  if (joint.parent !== driver.parent) {
    throw new RobotReadError(`${where} and its driver ${pyRepr(driver.name)} must share one ground link (parents ${pyRepr(joint.parent)} and ${pyRepr(driver.parent)})`);
  }
  if (joint.axis === null || driver.axis === null) throw new RobotReadError(`${where} and its driver ${pyRepr(driver.name)} must both turn about an axis`);
  let alignment = 0;
  for (let i = 0; i < 3; i += 1) alignment += joint.axis[i] * driver.axis[i];
  if (alignment < 1 - FOUR_BAR_AXIS_ALIGNMENT_TOLERANCE) {
    throw new RobotReadError(`${where} and its driver ${pyRepr(driver.name)} must turn about parallel, same-direction axes`);
  }
  const delta = [0, 1, 2].map(i => driver.frame[i][3] - joint.frame[i][3]);
  let axial = 0;
  for (let i = 0; i < 3; i += 1) axial += delta[i] * joint.axis[i];
  const planar = pyHypot(...delta.map((d, i) => d - axial * joint.axis[i]));
  const expected = joint.fourBar.ground_length;
  const tolerance = FOUR_BAR_GEOMETRY_ABSOLUTE_TOLERANCE_M + FOUR_BAR_GEOMETRY_RELATIVE_TOLERANCE * Math.max(Math.abs(planar), Math.abs(expected));
  if (Math.abs(axial) > tolerance) {
    throw new RobotReadError(`${where}: its pivot and the pivot of its driver ${pyRepr(driver.name)} are not coplanar (${pyG(axial)} m apart along the axis); `
      + 'place both joints\' origins in one plane normal to the axis');
  }
  if (Math.abs(planar - expected) > tolerance) {
    throw new RobotReadError(`${where} declares ground_length ${pyG(expected)}, but its pivot and the pivot of its driver ${pyRepr(driver.name)} are ${pyG(planar)} metres apart; `
      + "set ground_length to that distance, or move the joints' origins");
  }
}

function rangeContainsPeriodic(lower, upper, target) {
  const first = Math.ceil((lower - target) / (2 * Math.PI));
  return target + first * 2 * Math.PI <= upper + FOUR_BAR_INTERSECTION_TOLERANCE;
}

function fourBarReachable(fourBar, lowerRad, upperRad, where, driver) {
  const low = fourBar.output_zero + lowerRad, high = fourBar.output_zero + upperRad;
  const ends = [Math.cos(low), Math.cos(high)];
  const cosMin = rangeContainsPeriodic(low, high, Math.PI) ? -1 : Math.min(...ends);
  const cosMax = rangeContainsPeriodic(low, high, 0) ? 1 : Math.max(...ends);
  const base = fourBar.ground_length * fourBar.ground_length + fourBar.output_length * fourBar.output_length;
  const factor = 2 * fourBar.ground_length * fourBar.output_length;
  const nearest = Math.sqrt(Math.max(0, base + factor * cosMin));
  const farthest = Math.sqrt(Math.max(0, base + factor * cosMax));
  const reachMin = Math.abs(fourBar.input_length - fourBar.coupler_length);
  const reachMax = fourBar.input_length + fourBar.coupler_length;
  if (nearest <= FOUR_BAR_INTERSECTION_TOLERANCE || nearest < reachMin - FOUR_BAR_INTERSECTION_TOLERANCE || farthest > reachMax + FOUR_BAR_INTERSECTION_TOLERANCE) {
    throw new RobotReadError(`${where}: the range [${pyG(degrees(lowerRad))}, ${pyG(degrees(upperRad))}] deg of its driver ${pyRepr(driver)} includes angles `
      + 'where the linkage cannot close; narrow the driver\'s limits or correct the lengths');
  }
}

/** `value` plus the turn count that brings it within half a turn of `reference`. */
const near = (value, reference) => value + 2 * Math.PI * pyRound((reference - value) / (2 * Math.PI));

function fourBarCurve(joint, driver, where) {
  const fourBar = joint.fourBar;
  let lower, upper, period;
  if (driver.type === 'continuous' || driver.lower === null || driver.upper === null) [lower, upper, period] = [-Math.PI, Math.PI, 360];
  else [lower, upper, period] = [driver.lower, driver.upper, null];
  if (upper < lower) throw new RobotReadError(`${where}: its driver ${pyRepr(driver.name)} has no operating range (limit lower ${pyG(lower)} > upper ${pyG(upper)})`);
  fourBarReachable(fourBar, lower, upper, where, driver.name);
  const sample = (x) => {
    try {
      return fourBarInputAngle(fourBar, x);
    } catch (error) {
      if (!(error instanceof RobotReadError)) throw error;
      throw new RobotReadError(`${where} cannot close with its driver ${pyRepr(driver.name)} at ${pyG(degrees(x))} deg: ${error.message}; `
        + "narrow the driver's limits or correct the lengths");
    }
  };
  const keys = new Map();
  const grid = [];
  for (let index = 0; index <= FOUR_BAR_INITIAL_INTERVALS; index += 1) grid.push(lower + ((upper - lower) * index) / FOUR_BAR_INITIAL_INTERVALS);
  if (lower < 0 && 0 < upper) grid.push(0);
  for (const x of grid) keys.set(x, sample(x));
  const tolerance = radians(FOUR_BAR_CURVE_TOLERANCE_DEG);
  const refine = (x0, x1, depth) => {
    if (keys.size >= FOUR_BAR_MAX_KEYS || depth === 0) return;
    const y0 = keys.get(x0), y1 = keys.get(x1);
    const xm = (x0 + x1) / 2;
    const ym = sample(xm);
    if (Math.abs(near(ym, y0) - (y0 + near(y1, y0)) / 2) <= tolerance) return;
    keys.set(xm, ym);
    refine(x0, xm, depth - 1);
    refine(xm, x1, depth - 1);
  };
  const sortedKeys = () => [...keys.keys()].sort((a, b) => a - b);
  let ordered = sortedKeys();
  const depth = Math.max(1, Math.ceil(Math.log2(FOUR_BAR_MAX_KEYS / FOUR_BAR_INITIAL_INTERVALS)));
  for (let index = 0; index + 1 < ordered.length; index += 1) refine(ordered[index], ordered[index + 1], depth);
  ordered = sortedKeys();
  const wrapped = ordered.map(x => keys.get(x));
  if (joint.type !== 'continuous' && joint.lower !== null && joint.upper !== null) {
    const lowDeg = degrees(Math.min(...wrapped)), highDeg = degrees(Math.max(...wrapped));
    if (lowDeg < degrees(joint.lower) - FOUR_BAR_JOINT_LIMIT_TOLERANCE_DEG || highDeg > degrees(joint.upper) + FOUR_BAR_JOINT_LIMIT_TOLERANCE_DEG) {
      throw new RobotReadError(`${where} derives ${pyG(lowDeg)} to ${pyG(highDeg)} deg over the range of its driver ${pyRepr(driver.name)}, outside its own limits `
        + `[${pyG(degrees(joint.lower))}, ${pyG(degrees(joint.upper))}] deg; widen them to contain the derived range`);
    }
  }
  const unwrapped = [];
  for (const value of wrapped) unwrapped.push(unwrapped.length ? near(value, unwrapped[unwrapped.length - 1]) : value);
  if (keys.has(0)) unwrapped[ordered.findIndex(x => x === 0)] = 0;
  const curve = { input: ordered.map(degrees), output: unwrapped };
  if (period !== null) curve.period = period;
  return curve;
}

// ---- the articulation -----------------------------------------------------------------------------------------

function treeOrder(joints) {
  const byChild = new Map(joints.map(joint => [joint.child, joint]));
  const ordered = [], placed = new Set();
  const place = (joint, trail) => {
    if (placed.has(joint.name)) return;
    if (trail.includes(joint.name)) throw new RobotReadError(`joint graph contains a cycle at ${pyRepr(joint.name)}`);
    const parent = byChild.get(joint.parent);
    if (parent) place(parent, [...trail, joint.name]);
    placed.add(joint.name);
    ordered.push(joint);
  };
  for (const joint of joints) place(joint, []);
  return ordered;
}

function articulationOf(description) {
  const joints = treeOrder(description.joints);
  const byName = new Map(joints.map(joint => [joint.name, joint]));
  const byChild = new Map(joints.map(joint => [joint.child, joint]));
  const angular = joint => ANGULAR.includes(joint.type);
  const unitOf = joint => (angular(joint) ? 'deg' : 'm');
  const limitsOf = joint => (angular(joint)
    ? [joint.lower === null ? null : degrees(joint.lower), joint.upper === null ? null : degrees(joint.upper)]
    : [joint.lower, joint.upper]);
  const rounded = value => (value === null ? null : round12(value));

  const controls = [];
  for (const joint of joints) {
    if (MOVING.includes(joint.type) && joint.mimic === null && joint.fourBar === null) {
      const [lower, upper] = limitsOf(joint);
      controls.push({ id: joint.name, label: joint.name, unit: unitOf(joint), min: rounded(lower), max: rounded(upper), default: 0 });
    }
  }
  const controlIds = new Set(controls.map(control => control.id));

  // A joint's value in its native unit as an affine form over the controls (a Map, in order), plus a curve.
  const forms = new Map();
  const nativeForm = (joint) => {
    if (forms.has(joint.name)) return forms.get(joint.name);
    let form;
    if (joint.fourBar !== null) {
      const where = `${description.display} joint ${pyRepr(joint.name)} tcad:four_bar`;
      const driver = byName.get(joint.fourBar.driver);
      if (!driver || !angular(driver)) throw new RobotReadError(`${where} driver ${pyRepr(joint.fourBar.driver)} is not a revolute or continuous joint`);
      if (!angular(joint)) throw new RobotReadError(`${where} needs a revolute or continuous joint, not ${pyRepr(joint.type)}`);
      fourBarGeometry(joint, driver, where);
      const fourBar = { ...joint.fourBar };
      const zeroPose = `at the zero pose (its driver ${pyRepr(driver.name)} at 0 deg)`;
      try {
        fourBar.branch = fourBarBranch(fourBar);
      } catch (error) {
        if (!(error instanceof RobotReadError)) throw error;
        throw new RobotReadError(`${where} cannot close ${zeroPose}: ${error.message}; correct the lengths so the linkage closes as written`);
      }
      if (Math.abs(fourBarInputAngle(fourBar, 0)) > FOUR_BAR_ZERO_POSE_TOLERANCE_RAD) {
        const closes = fourBarCandidates(fourBar, 0).map(angle => pyG(degrees(angle))).join(' or ');
        throw new RobotReadError(`${where} zero angles do not describe an assembly branch the lengths close at: ${zeroPose} the coupler closes `
          + `the crank at ${closes} deg from the ground line, not at input_zero ${pyG(degrees(fourBar.input_zero))} deg; `
          + 'set input_zero to the angle of the branch the linkage is assembled on');
      }
      joint.fourBar = fourBar;
      form = [0, new Map(), { driver: rowOf(driver), ...fourBarCurve(joint, driver, where) }];
    } else if (joint.mimic === null) {
      form = [0, new Map([[joint.name, angular(joint) ? Math.PI / 180 : 1]]), null];
    } else {
      const [leaderName, multiplier, offset] = joint.mimic;
      const leader = byName.get(leaderName);
      if (!leader || !MOVING.includes(leader.type)) throw new RobotReadError(`joint ${pyRepr(joint.name)} mimics ${pyRepr(leaderName)}, which is not a moving joint`);
      const [bias, weights, curve] = nativeForm(leader);
      const scaled = curve === null ? null : { ...curve, output: curve.output.map(value => multiplier * value) };
      form = [multiplier * bias + offset, new Map([...weights].map(([key, weight]) => [key, multiplier * weight])), scaled];
      if (scaled !== null && joint.type !== 'continuous' && joint.lower !== null && joint.upper !== null) {
        const low = Math.min(...scaled.output) + form[0], high = Math.max(...scaled.output) + form[0];
        const tolerance = radians(FOUR_BAR_JOINT_LIMIT_TOLERANCE_DEG);
        if (low < joint.lower - tolerance || high > joint.upper + tolerance) {
          throw new RobotReadError(`${description.display} joint ${pyRepr(joint.name)} mimics ${pyRepr(leaderName)}, the crank of a four-bar linkage, and reaches `
            + `${pyG(degrees(low))} to ${pyG(degrees(high))} deg over its driver's range, outside its own limits `
            + `[${pyG(degrees(joint.lower))}, ${pyG(degrees(joint.upper))}] deg; widen them to contain that range`);
        }
      }
    }
    forms.set(joint.name, form);
    return form;
  };

  const rowOf = (joint) => {
    if (joint.mimic === null && joint.fourBar === null) return { bias: 0, terms: [[joint.name, 1]] };
    const [bias, weights, curve] = nativeForm(joint);
    const convert = angular(joint) ? 180 / Math.PI : 1;
    const terms = [];
    for (const [control, weight] of weights) {
      const leader = byName.get(control);
      const same = angular(leader) === angular(joint);
      terms.push([control, same && angular(joint) ? weight * (180 / Math.PI) : weight * convert]);
    }
    const row = { bias: bias * convert, terms };
    if (curve !== null) row.curve = { ...curve, output: curve.output.map(value => value * convert) };
    return row;
  };

  const emitted = (row) => {
    const out = { bias: round12(row.bias), terms: row.terms.map(([control, weight]) => [control, round12(weight)]) };
    if (row.curve) {
      out.curve = { driver: emitted(row.curve.driver), input: row.curve.input.map(round12), output: row.curve.output.map(round12) };
      if (row.curve.period !== undefined && row.curve.period !== null) out.curve.period = round12(row.curve.period);
    }
    return out;
  };

  const outJoints = [], handles = [];
  for (const joint of joints) {
    const entry = { id: joint.name, parent: byChild.has(joint.parent) ? byChild.get(joint.parent).name : null,
      kind: joint.type === 'fixed' ? 'fixed' : joint.type === 'prismatic' ? 'slider' : 'revolute' };
    if (joint.type !== 'fixed') {
      entry.origin = [0, 1, 2].map(i => round12(joint.frame[i][3]));
      entry.axis = (joint.axis || [0, 0, 1]).map(round12);
      const dof = angular(joint) ? 'turn' : 'travel';
      const row = emitted(rowOf(joint));
      entry[dof] = row;
      const [lower, upper] = limitsOf(joint);
      if (row.terms.length && !row.curve) {
        const [control, weight] = row.terms[0];
        handles.push({ id: joint.name, joint: joint.name, dof, control, weight, label: joint.name, unit: unitOf(joint), min: rounded(lower), max: rounded(upper) });
      }
    }
    outJoints.push(entry);
  }

  const opening = Object.fromEntries(controls.map(control => [control.id, 0]));
  for (const [name, value] of description.home) if (controlIds.has(name)) opening[name] = round12(value);
  const poses = {};
  for (const [name, values] of description.poses) {
    poses[name] = Object.fromEntries([...values].filter(([control]) => controlIds.has(control)).map(([control, value]) => [control, round12(value)]));
  }
  return { schemaVersion: ARTICULATION_SCHEMA_VERSION, controls, joints: outJoints,
    carries: Object.fromEntries(joints.map(joint => [joint.name, [joint.child]])), handles, poses, opening };
}

function payloadOf(description) {
  const visuals = [];
  for (const link of description.links) {
    for (const visual of link.visuals) {
      visuals.push({ id: visual.id, link: link.name, label: visual.label, placement: flat(multiply(link.placement, visual.local)), color: visual.color,
        mesh: { ...visual.mesh } });
    }
  }
  return {
    schemaVersion: ROBOT_PAYLOAD_SCHEMA_VERSION,
    kind: description.kind,
    name: description.name,
    root: description.root,
    articulation: articulationOf(description),
    links: description.links.map(link => ({ name: link.name, placement: flat(link.placement), visuals: link.visuals.map(visual => visual.facts),
      collisions: link.collisions, inertial: link.inertial })),
    joints: description.joints.map(joint => joint.facts),
    visuals,
    srdf: description.srdf,
    sdf: null,
  };
}

// ---- URDF and SRDF ----------------------------------------------------------------------------------------------

async function validatedUrdf(files, path) {
  const text = await files.text(path);
  if (text === null) throw new RobotReadError(`no file is at ${path}`);
  const checked = await validateUrdfText(text, { source: path, display: path, files });
  return { text, checked };
}

async function readUrdfDescription(files, path) {
  const { text, checked } = await validatedUrdf(files, path);
  if (checked.result.errors.length || !checked.source) throw new RobotReadError(formatFindings(checked.result.errors));
  return described(files, await readUrdf(files, path, text), path, folderOf(path));
}

/** The root `<robot name>` of a description in the set (its first start tag's), or null. */
async function robotNameOf(files, path, { exact = false } = {}) {
  let text;
  try { text = await files.text(path); } catch { return null; }
  const start = text === null ? null : rootStartTag(text);
  if (!start) return null;
  if (exact) return start.tag === 'robot' ? stripped(start.name) : null;
  return localName(start.tag) === 'robot' ? stripped(start.name) || null : null;
}

/** `paired_urdf_for_srdf`: the URDF in the SRDF's folder whose robot it plans for, or a refusal naming the search. */
async function pairedUrdf(files, srdfPath) {
  const folder = folderOf(srdfPath);
  const srdfName = posixName(srdfPath);
  const robotName = await robotNameOf(files, srdfPath);
  const rule = 'An SRDF renders the geometry of the same-folder .urdf whose <robot name> '
    + `matches its own, and exactly one may match (check with \`cad inspect ${srdfName}\`).`;
  if (!robotName) throw new RobotReadError(`${srdfName} has no readable <robot name>, so its URDF cannot be found. ${rule}`);
  const paths = files.list();
  if (paths === null) {
    throw new RobotReadError(`${srdfName}: these files cannot be listed, so the URDF it plans for cannot be found beside it; name it (urdf). ${rule}`);
  }
  const candidates = paths.filter(path => folderOf(path) === folder && posixSuffix(path) === '.urdf').sort(byCodePoint);
  const matches = [];
  for (const candidate of candidates) if (await robotNameOf(files, candidate, { exact: true }) === robotName) matches.push(candidate);
  if (matches.length === 1) return matches[0];
  if (matches.length) {
    throw new RobotReadError(`${srdfName} is ambiguous: ${matches.length} .urdf files in ${displayFolder(folder)} declare `
      + `<robot name=${pyRepr(robotName)}> (${matches.map(posixName).join(', ')}). ${rule}`);
  }
  let found = '; it holds no .urdf files';
  if (candidates.length) {
    const named = [];
    for (const candidate of candidates.slice(0, 6)) named.push(`${posixName(candidate)} (robot ${pyRepr((await robotNameOf(files, candidate)) || 'unreadable')})`);
    found = `; it holds ${named.join(', ')}${candidates.length > 6 ? ` and ${candidates.length - 6} more` : ''}`;
  }
  throw new RobotReadError(`${srdfName} has no paired URDF: no .urdf in ${displayFolder(folder)} declares <robot name=${pyRepr(robotName)}>${found}. ${rule}`);
}

async function readSrdfDescription(files, path, urdfPath) {
  const text = await files.text(path);
  if (text === null) throw new RobotReadError(`no file is at ${path}`);
  const { source, result } = parseSrdfText(text, { display: path, DOMParser: files.DOMParser });
  if (result.errors.length || !source) throw new RobotReadError(formatFindings(result.errors));
  const urdf = urdfPath ?? await pairedUrdf(files, path);
  const { text: urdfText, checked } = await validatedUrdf(files, urdf);
  const robot = pairedUrdfRobot(checked, urdf, result);
  if (robot === null) throw new RobotReadError(formatFindings(result.errors.length ? result.errors : result.warnings));
  validateSrdfAgainstUrdf(source, robot, result);
  if (result.errors.length) throw new RobotReadError(formatFindings(result.errors));
  const articulation = await readUrdf(files, urdf, urdfText);
  const root = parseXml(text, files.DOMParser);
  if (localName(root.tag) !== 'robot' || !stripped(attr(root, 'name'))) {
    throw new RobotReadError(`${path} has no <robot name>, so its URDF cannot be found: an SRDF draws the same-folder .urdf whose <robot name> is its own, and exactly one may be`);
  }
  readGroupStates(articulation, path, root);
  const description = await described(files, articulation, urdf, folderOf(urdf));
  description.kind = 'srdf';
  description.poses = articulation.poses;
  description.home = articulation.home;
  const groups = new Map(source.planningGroups.map(group => [group.name, group]));
  const tipLink = (name) => {
    const group = groups.get(name);
    if (!group) return '';
    if (group.linkNames.length) return group.linkNames[group.linkNames.length - 1];
    if (group.chains.length) return group.chains[group.chains.length - 1].tipLink;
    return '';
  };
  const groupsByLink = {};
  for (const group of source.planningGroups) {
    for (const link of [...groupLinkNames(group, robot, groups)].sort(byCodePoint)) (groupsByLink[link] ??= []).push(group.name);
  }
  description.srdf = {
    planningGroups: source.planningGroups.map(group => ({ name: group.name, jointNames: [...group.jointNames], linkNames: [...group.linkNames],
      chains: group.chains.map(chain => ({ baseLink: chain.baseLink, tipLink: chain.tipLink })), subgroups: [...group.subgroups] })),
    endEffectors: source.endEffectors.map(effector => ({ name: effector.name, parentLink: effector.parentLink, group: effector.group,
      parentGroup: effector.parentGroup, link: tipLink(effector.group) || effector.parentLink })),
    groupStates: source.groupStates.map(state => ({ id: `${state.group}/${state.name}`, name: state.name, group: state.group })),
    disabledCollisionPairs: source.disabledPairs.map(pair => ({ link1: pair.link1, link2: pair.link2, reason: pair.reason, source: pair.source })),
    groupsByLink,
  };
  return description;
}

/**
 * The robot description at `path` in `files` (`robotFileSet`) resolved into the engine's payload, with each
 * primitive's GLB made: `{ payload, primitives }`, a primitive's mesh named in the payload by the sha256 of its
 * GLB (`object`) and held in `primitives` by it. `urdf`: an SRDF's URDF, where the set cannot be listed to find it.
 * Refused with a `RobotReadError` saying what to change.
 * @param {ReturnType<typeof robotFileSet>} files
 * @param {string} path
 * @param {{ urdf?: string, digest?: (bytes: Uint8Array) => Promise<string> }} [options]
 */
export async function resolveRobotDescription(files, path, { urdf, digest = sha256 } = {}) {
  const suffix = posixSuffix(path);
  if (!ROBOT_SUFFIXES.includes(suffix)) throw new RobotReadError(`${posixName(path)} is not a robot description: one of ${ROBOT_SUFFIXES.join(', ')}`);
  if (!await files.exists(path)) throw new RobotReadError(`no file is at ${path}`);
  const description = suffix === '.urdf' ? await readUrdfDescription(files, path) : await readSrdfDescription(files, path, urdf);
  const payload = payloadOf(description);
  const primitives = new Map();
  for (const visual of payload.visuals) {
    const primitive = visual.mesh.primitive;
    if (!primitive) continue;
    const bytes = primitiveGlb(primitive.shape, primitive.dimensions);
    const object = await digest(bytes);
    primitives.set(object, bytes);
    visual.mesh = { format: 'glb', object };
  }
  return { payload, primitives };
}

async function sha256(bytes) {
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  return [...hash].map(byte => byte.toString(16).padStart(2, '0')).join('');
}

/** The payload as a host serves it, every visual's mesh named by the URL that host answers
 * for it -- `fileUrl(path)` for a mesh file, `objectUrl(digest)` for a primitive. */
export function locateRobotPayload(payload, { fileUrl, objectUrl }) {
  const located = structuredClone(payload);
  for (const visual of located.visuals || []) {
    const mesh = visual.mesh || {};
    visual.mesh = mesh.object ? { format: mesh.format || 'glb', url: objectUrl(String(mesh.object)) }
      : { format: mesh.format || '', url: fileUrl(String(mesh.path || '')) };
  }
  return located;
}

