// A URDF's conformance check as the engine's validator makes it (`cad.urdf._source.validate_urdf_xml`), which the
// robot payload runs first and refuses on any error of: the same findings, in the same order and words, over the
// files the page holds (`meshReference.js`). Its warnings are kept only as far as a refusal ever says them (an
// SRDF's paired URDF that is no tree says the SRDF's); a validator run with no `--packages`, as the payload's is,
// leaves a `package://` mesh to the payload.

import { classifyReference, folderOf, joinPath, leftOutClause } from './meshReference.js';
import { attr, find, findAll, parseXml, pyFloat, pyRepr, pySplit, stripped } from './pyForms.js';

const SUPPORTED_JOINT_TYPES = new Set(['fixed', 'continuous', 'revolute', 'prismatic']);
const SUPPORTED_GEOMETRY_TAGS = ['box', 'cylinder', 'mesh', 'sphere'];
const TCAD_URDF_NAMESPACE = 'https://text-to-cad.dev/urdf';
const FOUR_BAR_TAG = `{${TCAD_URDF_NAMESPACE}}four_bar`;
const FOUR_BAR_LENGTHS = ['input_length', 'ground_length', 'output_length', 'coupler_length'];
const FOUR_BAR_ZEROS = ['input_zero', 'output_zero'];
const FOUR_BAR_JOINT_TYPES = new Set(['revolute', 'continuous']);
const INERTIA_KEYS = ['ixx', 'ixy', 'ixz', 'iyy', 'iyz', 'izz'];

/** What a validator found: errors, warnings and infos, each `{ severity, code, message, path, hint }`. */
export class Findings {
  constructor() { this.errors = []; this.warnings = []; this.infos = []; }

  add(severity, code, message, { path = null, hint = null } = {}) {
    const finding = { severity, code, message, path, hint };
    (severity === 'error' ? this.errors : severity === 'warning' ? this.warnings : this.infos).push(finding);
    return finding;
  }
}

/** `format_findings`: one line a finding, `error: code at path: message Hint: hint`. */
export function formatFindings(findings) {
  return findings.map(({ severity, code, message, path, hint }) => `${severity}: ${code}${path ? ` at ${path}` : ''}: ${message}${hint ? ` Hint: ${hint}` : ''}`).join('\n');
}

/** `duplicate_values`: values appearing more than once, sorted. */
export function duplicateValues(values) {
  const seen = new Set(), duplicates = new Set();
  for (const value of values) (seen.has(value) ? duplicates : seen).add(value);
  return [...duplicates].sort(byCodePoint);
}

/** Python's string order: by code point. */
export function byCodePoint(a, b) {
  const left = [...a], right = [...b];
  for (let index = 0; index < Math.min(left.length, right.length); index += 1) {
    const difference = left[index].codePointAt(0) - right[index].codePointAt(0);
    if (difference) return difference;
  }
  return left.length - right.length;
}

// ---- attribute helpers --------------------------------------------------------------------------------------

function floatAttr(element, name, result, display, { label, path }) {
  if (!element.attrib.has(name)) {
    result.add('error', 'missing_attribute', `${display} ${label} requires ${pyRepr(name)}`, { path });
    return null;
  }
  const parsed = pyFloat(element.attrib.get(name));
  if (parsed === null) {
    result.add('error', 'invalid_number', `${display} ${label} is invalid`, { path });
    return null;
  }
  if (!Number.isFinite(parsed)) {
    result.add('error', 'nonfinite_number', `${display} ${label} must be finite`, { path });
    return null;
  }
  return parsed;
}

function positiveFloatAttr(element, name, result, display, options) {
  const value = floatAttr(element, name, result, display, options);
  if (value === null) return null;
  if (value <= 0) {
    result.add('error', 'nonpositive_dimension', `${display} ${options.label} must be positive`, { path: options.path });
    return null;
  }
  return value;
}

function vectorAttr(element, name, count, result, display, { label, path }) {
  if (!element.attrib.has(name)) {
    result.add('error', 'missing_attribute', `${display} ${label} requires ${pyRepr(name)}`, { path });
    return null;
  }
  const parts = pySplit(element.attrib.get(name));
  if (parts.length !== count) {
    result.add('error', 'wrong_vector_size', `${display} ${label} must have ${count} values`, { path });
    return null;
  }
  const values = parts.map(pyFloat);
  if (values.some(value => value === null)) {
    result.add('error', 'invalid_number', `${display} ${label} is invalid`, { path });
    return null;
  }
  if (!values.every(Number.isFinite)) {
    result.add('error', 'nonfinite_number', `${display} ${label} values must be finite`, { path });
    return null;
  }
  return values;
}

function positiveVectorAttr(element, name, count, result, display, options) {
  const values = vectorAttr(element, name, count, result, display, options);
  if (values === null) return null;
  if (values.some(value => value <= 0)) {
    result.add('error', 'nonpositive_dimension', `${display} ${options.label} values must be positive`, { path: options.path });
    return null;
  }
  return values;
}

function validateOrigin(origin, result, display, { label, path }) {
  if (!origin) return;
  if (origin.attrib.has('xyz')) vectorAttr(origin, 'xyz', 3, result, display, { label: `${label} xyz`, path });
  if (origin.attrib.has('rpy')) vectorAttr(origin, 'rpy', 3, result, display, { label: `${label} rpy`, path });
}

function reportDuplicates(values, result, display, { label, code }) {
  const duplicates = duplicateValues(values);
  if (duplicates.length) {
    result.add('error', code, `${display} ${label} names contain duplicates ${duplicates.map(pyRepr).join(', ')}`, { path: '/robot' });
  }
}

// ---- inertials ----------------------------------------------------------------------------------------------

/** `symmetric_inertia_eigenvalues`: the closed-form eigenvalues of a symmetric 3x3 inertia tensor. */
export function symmetricInertiaEigenvalues(values) {
  const { ixx, iyy, izz, ixy, ixz, iyz } = values;
  const p1 = ixy * ixy + ixz * ixz + iyz * iyz;
  if (p1 === 0) return [ixx, iyy, izz];
  const q = (ixx + iyy + izz) / 3;
  const p2 = (ixx - q) * (ixx - q) + (iyy - q) * (iyy - q) + (izz - q) * (izz - q) + 2 * p1;
  const p = Math.sqrt(p2 / 6);
  if (p === 0) return [q, q, q];
  const bxx = (ixx - q) / p, byy = (iyy - q) / p, bzz = (izz - q) / p;
  const bxy = ixy / p, bxz = ixz / p, byz = iyz / p;
  const det = bxx * (byy * bzz - byz * byz) - bxy * (bxy * bzz - byz * bxz) + bxz * (bxy * byz - byy * bxz);
  const r = Math.max(-1, Math.min(1, det / 2));
  const phi = Math.acos(r) / 3;
  const eig1 = q + 2 * p * Math.cos(phi);
  const eig3 = q + 2 * p * Math.cos(phi + (2 * Math.PI / 3));
  return [eig1, 3 * q - eig1 - eig3, eig3];
}

function validateLinkInertials(link, result, display, linkPath) {
  const name = stripped(attr(link, 'name'));
  const inertials = findAll(link, 'inertial');
  if (inertials.length > 1) {
    result.add('error', 'duplicate_inertial', `${display} link ${pyRepr(name)} defines multiple <inertial> blocks`, { path: `${linkPath}/inertial` });
  }
  if (!inertials.length) return;
  const inertial = inertials[0];
  const inertialPath = `${linkPath}/inertial`;
  validateOrigin(find(inertial, 'origin'), result, display, { label: `link ${pyRepr(name)} inertial origin`, path: `${inertialPath}/origin` });
  const mass = find(inertial, 'mass');
  if (!mass) {
    result.add('error', 'missing_mass', `${display} link ${pyRepr(name)} inertial requires <mass>`, { path: inertialPath });
  } else {
    const parsed = floatAttr(mass, 'value', result, display, { label: `link ${pyRepr(name)} inertial mass`, path: inertialPath });
    if (parsed !== null && parsed <= 0) {
      result.add('error', 'nonpositive_mass', `${display} link ${pyRepr(name)} inertial mass must be positive`, { path: inertialPath });
    }
  }
  const inertia = find(inertial, 'inertia');
  if (!inertia) {
    result.add('error', 'missing_inertia', `${display} link ${pyRepr(name)} inertial requires <inertia>`, { path: inertialPath });
    return;
  }
  const values = {};
  for (const key of INERTIA_KEYS) {
    const parsed = floatAttr(inertia, key, result, display, { label: `link ${pyRepr(name)} inertia ${key}`, path: `${inertialPath}/inertia` });
    if (parsed === null) return;
    values[key] = parsed;
  }
  const path = `${inertialPath}/inertia`;
  if (values.ixx <= 0 || values.iyy <= 0 || values.izz <= 0) {
    result.add('error', 'nonpositive_inertia_diagonal', `${display} link ${pyRepr(name)} inertia diagonal values must be positive`, { path });
    return;
  }
  const eigenvalues = symmetricInertiaEigenvalues(values);
  const tolerance = Math.max(...Object.values(values).map(Math.abs)) * 1e-6 + 1e-12;
  if (eigenvalues.some(value => value < -tolerance)) {
    result.add('error', 'inertia_not_psd', `${display} link ${pyRepr(name)} inertia tensor is not positive semidefinite`,
      { path, hint: 'Check the off-diagonal terms; the tensor may be expressed in the wrong frame.' });
  }
  // The triangle inequality and the magnitude against a primitive's are warnings, which refuse nothing.
}

// ---- geometry -------------------------------------------------------------------------------------------------

function validateGeometryElement(geometry, result, display, { label, path }) {
  const children = geometry.children;
  const supported = SUPPORTED_GEOMETRY_TAGS.join(', ');
  if (children.length !== 1) {
    result.add('error', 'invalid_geometry_count', `${display} ${label} must define exactly one geometry element: ${supported}`, { path });
    return null;
  }
  const child = children[0];
  if (!SUPPORTED_GEOMETRY_TAGS.includes(child.tag)) {
    result.add('error', 'unsupported_geometry', `${display} ${label} must use one of: ${supported}`, { path });
    return null;
  }
  if (child.tag === 'box') positiveVectorAttr(child, 'size', 3, result, display, { label: `${label} box size`, path: `${path}/box` });
  else if (child.tag === 'cylinder') {
    positiveFloatAttr(child, 'radius', result, display, { label: `${label} cylinder radius`, path: `${path}/cylinder` });
    positiveFloatAttr(child, 'length', result, display, { label: `${label} cylinder length`, path: `${path}/cylinder` });
  } else if (child.tag === 'sphere') positiveFloatAttr(child, 'radius', result, display, { label: `${label} sphere radius`, path: `${path}/sphere` });
  return child;
}

async function validateMeshReference(mesh, { result, display, source, files, path }) {
  const filename = stripped(attr(mesh, 'filename'));
  if (!filename) {
    result.add('error', 'missing_mesh_filename', `${display} mesh filename is required`, { path });
    return;
  }
  const reference = classifyReference(filename);
  if (typeof reference === 'string') {
    result.add('error', 'invalid_mesh_uri', `${display} ${reference}`, { path });
    return;
  }
  if (mesh.attrib.has('scale')) {
    const values = vectorAttr(mesh, 'scale', 3, result, display, { label: `mesh ${pyRepr(filename)} scale`, path });
    if (values && values.some(value => value === 0)) {
      result.add('error', 'zero_mesh_scale', `${display} mesh ${pyRepr(filename)} scale values must be nonzero`, { path });
    }
  }
  // An uncommon extension, and a reference the validator resolves to no file (a package's, a remote one), are warnings.
  if (reference.kind === 'package' || reference.kind === 'remote') return;
  // A reference by an absolute path names the file its host says it names (`files.references`), where it says one.
  const found = files.references?.get(filename)
    ?? (reference.kind === 'relative' ? joinPath(folderOf(source), reference.path) : reference.path);
  if (!await files.exists(found)) {
    // A file its host leaves out (a share's files, which a robot's page reads) is said as the host says it.
    const left = leftOutClause(files, found);
    if (left) result.add('error', 'left_out_mesh_file', `${display} references mesh file ${pyRepr(filename)}, ${left}`, { path });
    else result.add('error', 'missing_mesh_file', `${display} references missing mesh file: ${pyRepr(filename)}`, { path });
  }
}

async function validateLinkGeometry(link, { elementName, result, display, linkPath, source, files }) {
  const name = stripped(attr(link, 'name'));
  for (const owner of findAll(link, elementName)) {
    const ownerPath = `${linkPath}/${elementName}`;
    validateOrigin(find(owner, 'origin'), result, display, { label: `link ${pyRepr(name)} ${elementName} origin`, path: `${ownerPath}/origin` });
    const geometries = findAll(owner, 'geometry');
    if (geometries.length > 1) {
      result.add('error', 'duplicate_geometry', `${display} link ${pyRepr(name)} ${elementName} must contain exactly one <geometry>`,
        { path: ownerPath, hint: `Put each geometry in a separate <${elementName}> element.` });
    }
    const geometry = geometries[0] ?? null;
    if (!geometry) {
      result.add('error', 'missing_geometry', `${display} link ${pyRepr(name)} ${elementName} requires <geometry>`, { path: ownerPath });
      continue;
    }
    const child = validateGeometryElement(geometry, result, display, { label: `link ${pyRepr(name)} ${elementName} geometry`, path: `${ownerPath}/geometry` });
    if (!child || child.tag !== 'mesh') continue;
    await validateMeshReference(child, { result, display, source, files, path: `${ownerPath}/geometry/mesh` });
  }
}

// ---- joints ---------------------------------------------------------------------------------------------------

function validateJointAxis(joint, type, result, display, jointPath) {
  const name = attr(joint, 'name') ?? '';
  const axisElement = find(joint, 'axis');
  if (!axisElement) return;
  const axis = vectorAttr(axisElement, 'xyz', 3, result, display, { label: `joint ${pyRepr(name)} axis`, path: `${jointPath}/axis` });
  if (axis && type !== 'fixed' && axis.every(value => value === 0)) {
    result.add('error', 'zero_joint_axis', `${display} joint ${pyRepr(name)} axis must be nonzero`, { path: `${jointPath}/axis` });
  }
}

function validateEffortVelocity(limit, type, name, result, display, limitPath) {
  for (const key of ['effort', 'velocity']) {
    if (!limit.attrib.has(key)) continue;
    const value = floatAttr(limit, key, result, display, { label: `${type} joint ${pyRepr(name)} ${key} limit`, path: limitPath });
    if (value !== null && value < 0) {
      result.add('error', `negative_${key}`, `${display} ${type} joint ${pyRepr(name)} ${key} limit must be non-negative`, { path: limitPath });
    }
  }
}

function validateJointLimits(joint, type, result, display, jointPath) {
  const name = attr(joint, 'name') ?? '';
  const limit = find(joint, 'limit');
  const limitPath = `${jointPath}/limit`;
  if (type === 'fixed') return [0, 0];
  if (type === 'continuous') {
    if (limit) validateEffortVelocity(limit, type, name, result, display, limitPath);
    return [null, null];
  }
  if (type !== 'revolute' && type !== 'prismatic') return [null, null];
  if (!limit) {
    result.add('error', 'missing_joint_limit', `${display} ${type} joint ${pyRepr(name)} requires <limit>`, { path: jointPath });
    return [null, null];
  }
  if (!limit.attrib.has('lower') || !limit.attrib.has('upper')) {
    result.add('error', 'missing_limit_bounds', `${display} ${type} joint ${pyRepr(name)} requires lower and upper limits`, { path: limitPath });
    return [null, null];
  }
  const lower = pyFloat(limit.attrib.get('lower')), upper = pyFloat(limit.attrib.get('upper'));
  if (lower === null || upper === null) {
    result.add('error', 'invalid_limit_bounds', `${display} ${type} joint ${pyRepr(name)} has invalid limits`, { path: limitPath });
    return [null, null];
  }
  if (!Number.isFinite(lower) || !Number.isFinite(upper)) {
    result.add('error', 'nonfinite_limit_bounds', `${display} ${type} joint ${pyRepr(name)} limits must be finite`, { path: limitPath });
    return [null, null];
  }
  if (lower > upper) {
    result.add('error', 'reversed_limit_bounds', `${display} ${type} joint ${pyRepr(name)} lower limit exceeds upper limit`, { path: limitPath });
    return [null, null];
  }
  validateEffortVelocity(limit, type, name, result, display, limitPath);
  return [lower, upper];
}

function validateJointDynamics(joint, result, display, jointPath) {
  const dynamics = find(joint, 'dynamics');
  if (!dynamics) return;
  const name = attr(joint, 'name') ?? '';
  for (const key of ['damping', 'friction']) {
    if (!dynamics.attrib.has(key)) continue;
    const value = floatAttr(dynamics, key, result, display, { label: `joint ${pyRepr(name)} dynamics ${key}`, path: `${jointPath}/dynamics` });
    if (value !== null && value < 0) {
      result.add('error', `negative_${key}`, `${display} joint ${pyRepr(name)} dynamics ${key} must be non-negative`, { path: `${jointPath}/dynamics` });
    }
  }
}

function validateMimic(joint, result, display, jointPath, name) {
  const mimic = find(joint, 'mimic');
  if (!mimic) return null;
  const mimicPath = `${jointPath}/mimic`;
  let target = stripped(attr(mimic, 'joint'));
  if (!target) {
    result.add('error', 'missing_mimic_joint', `${display} joint ${pyRepr(name)} mimic requires a 'joint' attribute`, { path: mimicPath });
    target = null;
  } else if (target === name) {
    result.add('error', 'self_mimic', `${display} joint ${pyRepr(name)} cannot mimic itself`, { path: mimicPath });
    target = null;
  }
  for (const key of ['multiplier', 'offset']) {
    if (mimic.attrib.has(key)) floatAttr(mimic, key, result, display, { label: `joint ${pyRepr(name)} mimic ${key}`, path: mimicPath });
  }
  return target;
}

function validateFourBar(joint, result, display, jointPath, name, type) {
  const elements = findAll(joint, FOUR_BAR_TAG);
  if (!elements.length) return null;
  const path = `${jointPath}/tcad:four_bar`;
  const label = `joint ${pyRepr(name)} tcad:four_bar`;
  if (elements.length > 1) result.add('error', 'multiple_four_bar', `${display} ${label} is declared more than once`, { path });
  if (find(joint, 'mimic')) result.add('error', 'mimic_and_four_bar', `${display} joint ${pyRepr(name)} cannot declare both mimic and tcad:four_bar`, { path });
  if (type && !FOUR_BAR_JOINT_TYPES.has(type)) {
    result.add('error', 'four_bar_joint_type', `${display} ${label} needs a revolute or continuous joint, not ${pyRepr(type)}`, { path });
  }
  const element = elements[0];
  for (const key of FOUR_BAR_LENGTHS) positiveFloatAttr(element, key, result, display, { label: `${label} ${key}`, path });
  for (const key of FOUR_BAR_ZEROS) floatAttr(element, key, result, display, { label: `${label} ${key}`, path });
  const driver = stripped(attr(element, 'driver'));
  if (!driver) {
    result.add('error', 'missing_four_bar_driver', `${display} ${label} requires a 'driver' joint`, { path });
    return null;
  }
  if (driver === name) {
    result.add('error', 'self_four_bar_driver', `${display} ${label} cannot drive itself`, { path });
    return null;
  }
  return driver;
}

function validateFourBarDrivers(driversByJoint, joints, result, display) {
  const byName = new Map(joints.map(joint => [joint.name, joint]));
  const valid = new Map();
  for (const [jointName, driverName] of driversByJoint) {
    const path = `/robot/joint[@name='${jointName}']/tcad:four_bar`;
    const driver = byName.get(driverName);
    if (!driver) {
      result.add('error', 'missing_four_bar_driver', `${display} joint ${pyRepr(jointName)} tcad:four_bar driver ${pyRepr(driverName)} is not a joint`, { path });
      continue;
    }
    if (!FOUR_BAR_JOINT_TYPES.has(driver.type)) {
      result.add('error', 'four_bar_driver_type',
        `${display} joint ${pyRepr(jointName)} tcad:four_bar driver ${pyRepr(driverName)} must be revolute or continuous, not ${pyRepr(driver.type)}`, { path });
      continue;
    }
    const dependent = byName.get(jointName);
    if (dependent.parent && driver.parent && dependent.parent !== driver.parent) {
      result.add('error', 'four_bar_ground_link', `${display} joint ${pyRepr(jointName)} and its tcad:four_bar driver ${pyRepr(driverName)} must share one ground link`
        + ` (parents ${pyRepr(dependent.parent)} and ${pyRepr(driver.parent)})`, { path });
      continue;
    }
    valid.set(jointName, driverName);
  }
  return valid;
}

function validateMimicGraph(targets, typesByName, result, display) {
  for (const [jointName, target] of targets) {
    const path = `/robot/joint[@name='${jointName}']/mimic`;
    if (!typesByName.has(target)) {
      result.add('error', 'missing_mimic_target', `${display} joint ${pyRepr(jointName)} mimics missing joint ${pyRepr(target)}`, { path });
      continue;
    }
    if (typesByName.get(target) === 'fixed') {
      result.add('error', 'mimic_of_fixed_joint', `${display} joint ${pyRepr(jointName)} mimics fixed joint ${pyRepr(target)}`, { path });
    }
  }
  for (const start of targets.keys()) {
    const seen = new Set([start]);
    let current = targets.get(start);
    while (current !== undefined) {
      if (seen.has(current)) {
        result.add('error', 'mimic_cycle', `${display} mimic joints form a cycle involving ${pyRepr(start)}`, { path: `/robot/joint[@name='${start}']/mimic` });
        break;
      }
      seen.add(current);
      current = targets.get(current);
    }
  }
}

/**
 * `validate_urdf_xml`: the URDF `text` (the set's `source`, named `display` in a finding) checked, as
 * `{ source: { robotName, rootLink, links, joints } | null, result }`, `source` null where there is any error.
 * @param {string} text
 * @param {{ source: string, display: string, files: { exists(path: string): Promise<boolean>, DOMParser?: any } }} options
 */
export async function validateUrdfText(text, { source, display, files }) {
  const result = new Findings();
  const root = parseXml(text, files.DOMParser);
  if (root instanceof Error) {
    result.add('error', 'invalid_xml', `${display} could not be parsed as URDF XML: ${root.message}`, { path: '/' });
    return { source: null, result };
  }
  if (root.tag !== 'robot') {
    result.add('error', 'invalid_root', `${display} root element must be <robot>`, { path: '/' });
    return { source: null, result };
  }
  const robotName = stripped(attr(root, 'name'));
  if (!robotName) result.add('error', 'missing_robot_name', `${display} robot name is required`, { path: '/robot' });

  const linkNames = [];
  for (const link of findAll(root, 'link')) {
    const name = stripped(attr(link, 'name'));
    if (!name) {
      result.add('error', 'missing_link_name', `${display} link name is required`, { path: '/robot/link' });
      continue;
    }
    linkNames.push(name);
  }
  if (!linkNames.length) result.add('error', 'no_links', `${display} must define at least one link`, { path: '/robot' });
  reportDuplicates(linkNames, result, display, { label: 'link', code: 'duplicate_link_name' });
  const linkSet = new Set(linkNames);

  for (const link of findAll(root, 'link')) {
    const linkName = stripped(attr(link, 'name'));
    const linkPath = `/robot/link[@name='${linkName}']`;
    validateLinkInertials(link, result, display, linkPath);
    for (const elementName of ['visual', 'collision']) {
      await validateLinkGeometry(link, { elementName, result, display, linkPath, source, files });
    }
  }

  const joints = [];
  const jointNames = [];
  const typesByName = new Map();
  const mimicTargets = new Map();
  const fourBarDrivers = new Map();
  const parentByChild = new Map();
  const children = new Set();
  const jointsByParent = new Map();
  let structuralError = result.errors.length > 0;

  for (const joint of findAll(root, 'joint')) {
    const name = stripped(attr(joint, 'name'));
    const jointPath = name ? `/robot/joint[@name='${name}']` : '/robot/joint';
    if (!name) {
      result.add('error', 'missing_joint_name', `${display} joint name is required`, { path: jointPath });
      structuralError = true;
      continue;
    }
    jointNames.push(name);
    const type = stripped(attr(joint, 'type')).toLowerCase();
    if (!SUPPORTED_JOINT_TYPES.has(type)) {
      result.add('error', 'unsupported_joint_type', `${display} joint ${pyRepr(name)} uses unsupported type ${pyRepr(type)}`, { path: jointPath });
    }
    typesByName.set(name, type);
    validateOrigin(find(joint, 'origin'), result, display, { label: `joint ${pyRepr(name)} origin`, path: `${jointPath}/origin` });
    validateJointAxis(joint, type, result, display, jointPath);
    const parentElement = find(joint, 'parent'), childElement = find(joint, 'child');
    const parent = String(parentElement ? attr(parentElement, 'link') ?? 'None' : '').trim();
    const child = String(childElement ? attr(childElement, 'link') ?? 'None' : '').trim();
    if (!parent || !child) {
      result.add('error', 'missing_joint_parent_child', `${display} joint ${pyRepr(name)} must define parent and child links`, { path: jointPath });
      structuralError = true;
    } else {
      if (!linkSet.has(parent)) {
        result.add('error', 'missing_parent_link', `${display} joint ${pyRepr(name)} references missing parent link ${pyRepr(parent)}`, { path: `${jointPath}/parent` });
        structuralError = true;
      }
      if (!linkSet.has(child)) {
        result.add('error', 'missing_child_link', `${display} joint ${pyRepr(name)} references missing child link ${pyRepr(child)}`, { path: `${jointPath}/child` });
        structuralError = true;
      }
      if (parentByChild.has(child)) {
        result.add('error', 'multiple_parents', `${display} link ${pyRepr(child)} has multiple parents`, { path: jointPath });
        structuralError = true;
      } else if (linkSet.has(child)) {
        parentByChild.set(child, parent);
        children.add(child);
        if (linkSet.has(parent)) {
          if (!jointsByParent.has(parent)) jointsByParent.set(parent, []);
          jointsByParent.get(parent).push(child);
        }
      }
    }
    const [lower, upper] = validateJointLimits(joint, type, result, display, jointPath);
    validateJointDynamics(joint, result, display, jointPath);
    const target = validateMimic(joint, result, display, jointPath, name);
    if (target) mimicTargets.set(name, target);
    const driver = validateFourBar(joint, result, display, jointPath, name, type);
    if (driver) fourBarDrivers.set(name, driver);
    joints.push({ name, type, parent, child, lower, upper, mimic: Boolean(target || driver) });
  }

  reportDuplicates(jointNames, result, display, { label: 'joint', code: 'duplicate_joint_name' });
  const validDrivers = validateFourBarDrivers(fourBarDrivers, joints, result, display);
  validateMimicGraph(new Map([...validDrivers, ...mimicTargets]), typesByName, result, display);

  let rootLink = '';
  const unique = values => new Set(values).size === values.length;
  if (linkNames.length && !structuralError && unique(linkNames) && unique(jointNames)) {
    const candidates = linkNames.filter(name => !children.has(name));
    if (candidates.length !== 1) {
      result.add('error', 'not_a_tree', `${display} must form a single rooted tree; found roots ${pyRepr(candidates)}`, { path: '/robot' });
    } else {
      rootLink = candidates[0];
      const visited = new Set(), visiting = new Set([rootLink]);
      let cycle = false;
      const stack = [[rootLink, (jointsByParent.get(rootLink) || [])[Symbol.iterator]()]];
      while (stack.length && !cycle) {
        const [linkName, left] = stack[stack.length - 1];
        let descended = false;
        for (let step = left.next(); !step.done; step = left.next()) {
          const childLink = step.value;
          if (visited.has(childLink)) continue;
          if (visiting.has(childLink)) { cycle = true; descended = true; break; }
          visiting.add(childLink);
          stack.push([childLink, (jointsByParent.get(childLink) || [])[Symbol.iterator]()]);
          descended = true;
          break;
        }
        if (!descended) {
          stack.pop();
          visiting.delete(linkName);
          visited.add(linkName);
        }
      }
      if (cycle) result.add('error', 'joint_graph_cycle', `${display} joint graph contains a cycle`, { path: '/robot' });
      else if (visited.size !== linkSet.size) {
        const missing = [...linkSet].filter(name => !visited.has(name)).sort(byCodePoint);
        result.add('error', 'disconnected_links', `${display} leaves links disconnected from the root: ${pyRepr(missing)}`, { path: '/robot' });
      }
      if (joints.length !== linkNames.length - 1) {
        result.add('error', 'wrong_joint_count', `${display} must form a tree with exactly links-1 joints`, { path: '/robot' });
      }
    }
  }
  if (result.errors.length) return { source: null, result };
  return { source: { robotName, rootLink, links: linkNames, joints }, result };
}
