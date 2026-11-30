// The mesh of a robot description's primitive shape (box, cylinder, sphere), made in the page for a description
// opened with no engine behind it: the engine's own mesher (`cad_server._internal.primitive_mesh.primitive_glb`)
// ported step for step -- the same segments at the same tolerance, the same vertices, normals and triangles in the
// same order, the same glTF binary to the byte (its JSON's keys sorted and its numbers written as Python writes
// them) -- so a shape is the same GLB, and the same sha256, whichever host made it. The robot fixtures hold the
// two to each other (`robotDescription.test.js`). It is read back by the page's own GLB loader, as the engine's
// is: positions and normals in glTF's Y-up metres, which the page decodes into millimetres.

import { pyFloatRepr } from './pyForms.js';

export const CHORD = 5e-4;
export const ANGLE = 0.35;
const MIN_SEGMENTS = 8;
const MAX_SEGMENTS = 512;
const FLOAT = 5126, UNSIGNED_INT = 5125, ARRAY_BUFFER = 34962, ELEMENT_ARRAY_BUFFER = 34963, TRIANGLES = 4;
const GLB_MAGIC = 0x46546C67, GLB_VERSION = 2, GLB_JSON_CHUNK = 0x4E4F534A, GLB_BIN_CHUNK = 0x004E4942;

/** The shapes meshed here, by the name URDF gives them. */
export const PRIMITIVE_SHAPES = Object.freeze(['box', 'cylinder', 'sphere']);

/** How many segments a circle of `radius` takes on a shape of bounding `diagonal`. */
export function primitiveSegments(radius, diagonal) {
  const chord = CHORD * diagonal;
  let theta = ANGLE;
  if (chord > 0 && chord < radius) theta = Math.min(theta, 2 * Math.acos(1 - chord / radius));
  return Math.max(MIN_SEGMENTS, Math.min(MAX_SEGMENTS, Math.ceil((2 * Math.PI) / theta)));
}

class Mesh {
  constructor() { this.positions = []; this.normals = []; this.indices = []; }

  vertex(position, normal) {
    this.positions.push(position);
    this.normals.push(normal);
    return this.positions.length - 1;
  }

  ring(segments, radius, latitude, centreZ) {
    const step = (2 * Math.PI) / segments;
    const c = Math.cos(latitude), s = Math.sin(latitude);
    const start = this.positions.length;
    for (let index = 0; index < segments; index += 1) {
      const angle = index * step;
      const direction = [Math.cos(angle) * c, Math.sin(angle) * c, s];
      this.positions.push([direction[0] * radius + 0, direction[1] * radius + 0, direction[2] * radius + centreZ]);
      this.normals.push(direction);
    }
    return start;
  }

  join(upper, lower, segments) {
    for (let index = 0; index < segments; index += 1) {
      const following = (index + 1) % segments;
      const a = upper + index, b = upper + following, c = lower + index, d = lower + following;
      this.indices.push(a, c, d, a, d, b);
    }
  }

  fan(ring, pole, segments, top) {
    for (let index = 0; index < segments; index += 1) {
      const following = (index + 1) % segments;
      if (top) this.indices.push(ring + index, ring + following, pole);
      else this.indices.push(ring + following, ring + index, pole);
    }
  }

  disc(ring, segments, centreZ, top) {
    const normal = [0, 0, top ? 1 : -1];
    const centre = this.vertex([0, 0, centreZ], normal);
    const rim = this.positions.length;
    for (let index = 0; index < segments; index += 1) this.vertex(this.positions[ring + index], normal);
    this.fan(rim, centre, segments, top);
  }
}

function box([sx, sy, sz]) {
  const [hx, hy, hz] = [sx / 2, sy / 2, sz / 2];
  const faces = [
    [[1, 0, 0], [[hx, -hy, -hz], [hx, hy, -hz], [hx, hy, hz], [hx, -hy, hz]]],
    [[-1, 0, 0], [[-hx, hy, -hz], [-hx, -hy, -hz], [-hx, -hy, hz], [-hx, hy, hz]]],
    [[0, 1, 0], [[hx, hy, -hz], [-hx, hy, -hz], [-hx, hy, hz], [hx, hy, hz]]],
    [[0, -1, 0], [[-hx, -hy, -hz], [hx, -hy, -hz], [hx, -hy, hz], [-hx, -hy, hz]]],
    [[0, 0, 1], [[-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz]]],
    [[0, 0, -1], [[-hx, hy, -hz], [hx, hy, -hz], [hx, -hy, -hz], [-hx, -hy, -hz]]],
  ];
  const mesh = new Mesh();
  for (const [normal, corners] of faces) {
    const base = mesh.positions.length;
    for (const corner of corners) mesh.vertex(corner, normal);
    mesh.indices.push(base, base + 1, base + 2, base, base + 2, base + 3);
  }
  return mesh;
}

function cylinder(radius, length) {
  const half = length / 2;
  const diameter = 2 * radius;
  const segments = primitiveSegments(radius, Math.sqrt(2 * (diameter * diameter) + length * length));
  const mesh = new Mesh();
  const top = mesh.ring(segments, radius, 0, half);
  const bottom = mesh.ring(segments, radius, 0, -half);
  mesh.join(top, bottom, segments);
  mesh.disc(top, segments, half, true);
  mesh.disc(bottom, segments, -half, false);
  return mesh;
}

function sphere(radius) {
  const segments = primitiveSegments(radius, 2 * radius * Math.sqrt(3));
  const rings = Math.max(2, Math.ceil(segments / 2));
  const mesh = new Mesh();
  const north = mesh.vertex([0, 0, radius], [0, 0, 1]);
  const south = mesh.vertex([0, 0, -radius], [0, 0, -1]);
  const starts = [];
  for (let ring = 1; ring < rings; ring += 1) starts.push(mesh.ring(segments, radius, Math.PI / 2 - (Math.PI * ring) / rings, 0));
  mesh.fan(starts[0], north, segments, true);
  for (let index = 0; index + 1 < starts.length; index += 1) mesh.join(starts[index], starts[index + 1], segments);
  mesh.fan(starts[starts.length - 1], south, segments, false);
  return mesh;
}

function build(shape, dimensions) {
  if (shape === 'box') return box(dimensions.size.map(Number));
  if (shape === 'cylinder') return cylinder(Number(dimensions.radius), Number(dimensions.length));
  if (shape === 'sphere') return sphere(Number(dimensions.radius));
  throw new Error(`not a primitive shape this meshes: '${shape}' (one of ${PRIMITIVE_SHAPES.join(', ')})`);
}

/** (x, y, z) Z-up as glTF's Y-up (x, z, -y), as float32. */
function yUp(rows) {
  const out = new Float32Array(rows.length * 3);
  rows.forEach(([x, y, z], index) => { out[index * 3] = x; out[index * 3 + 1] = z; out[index * 3 + 2] = -y; });
  return out;
}

// JSON as Python's `json.dumps(…, separators=(",", ":"), sort_keys=True)` writes it: a float is a `Float`.
class Float { constructor(value) { this.value = value; } }
function dumps(value) {
  if (value instanceof Float) return pyFloatRepr(value.value);
  if (Array.isArray(value)) return `[${value.map(dumps).join(',')}]`;
  if (value && typeof value === 'object') {
    return `{${Object.keys(value).sort().map(key => `${JSON.stringify(key)}:${dumps(value[key])}`).join(',')}}`;
  }
  return JSON.stringify(value);
}

/** The GLB of one primitive at its metres: `box` (`size`), `cylinder` (`radius`, `length`, along Z), `sphere`
 * (`radius`), centred on its own origin as URDF places them. */
export function primitiveGlb(shape, dimensions) {
  const mesh = build(shape, dimensions);
  const positions = yUp(mesh.positions);
  const normals = yUp(mesh.normals.map(([x, y, z]) => {
    // numpy's `add.reduce` over a row: its first element, then the rest summed.
    const length = Math.sqrt(x * x + (y * y + z * z));
    return [x / length, y / length, z / length];
  }));
  const indices = Uint32Array.from(mesh.indices);
  const count = mesh.positions.length;
  const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
  for (let index = 0; index < count; index += 1) {
    for (let axis = 0; axis < 3; axis += 1) {
      const value = positions[index * 3 + axis];
      if (value < min[axis]) min[axis] = value;
      if (value > max[axis]) max[axis] = value;
    }
  }
  const views = [], chunks = [];
  let size = 0;
  const view = (bytes, target) => {
    const padding = (4 - (size % 4)) % 4;
    if (padding) { chunks.push(new Uint8Array(padding)); size += padding; }
    views.push({ buffer: 0, byteOffset: size, byteLength: bytes.byteLength, target });
    chunks.push(bytes);
    size += bytes.byteLength;
    return views.length - 1;
  };
  const littleEndian = array => new Uint8Array(array.buffer, array.byteOffset, array.byteLength);
  const document = {
    asset: { version: '2.0', generator: 'cadgen' },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ mesh: 0, extras: { cadSourceKind: 'robot', cadUnits: 'm', cadUpAxis: 'y' } }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0, NORMAL: 1 }, indices: 2, mode: TRIANGLES }] }],
    accessors: [
      { bufferView: view(littleEndian(positions), ARRAY_BUFFER), componentType: FLOAT, count, type: 'VEC3',
        min: min.map(value => new Float(value)), max: max.map(value => new Float(value)) },
      { bufferView: view(littleEndian(normals), ARRAY_BUFFER), componentType: FLOAT, count, type: 'VEC3' },
      { bufferView: view(littleEndian(indices), ELEMENT_ARRAY_BUFFER), componentType: UNSIGNED_INT, count: indices.length, type: 'SCALAR' },
    ],
    bufferViews: views,
  };
  const bodyLength = size + ((4 - (size % 4)) % 4);
  document.buffers = [{ byteLength: bodyLength }];
  let json = dumps(document);
  json += ' '.repeat((4 - (json.length % 4)) % 4);
  const encoded = new TextEncoder().encode(json);
  const total = 12 + 8 + encoded.byteLength + 8 + bodyLength;
  const out = new Uint8Array(total);
  const header = new DataView(out.buffer);
  header.setUint32(0, GLB_MAGIC, true); header.setUint32(4, GLB_VERSION, true); header.setUint32(8, total, true);
  header.setUint32(12, encoded.byteLength, true); header.setUint32(16, GLB_JSON_CHUNK, true);
  out.set(encoded, 20);
  const bodyAt = 20 + encoded.byteLength;
  header.setUint32(bodyAt, bodyLength, true); header.setUint32(bodyAt + 4, GLB_BIN_CHUNK, true);
  let at = bodyAt + 8;
  for (const chunk of chunks) { out.set(chunk, at); at += chunk.byteLength; }
  return out;
}
