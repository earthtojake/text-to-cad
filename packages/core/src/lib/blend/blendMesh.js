// A .blend mesh's triangles. Blender has kept a mesh three ways, and each is read by what the file holds, not by its
// version: named attributes (5.0 on), named layers (3.5 to 4.5), and structs of vertices, loops and polygons (2.63 on).
import { ShapeUtils, Vector2 } from "three";

const LAYER = { vert: 0, poly: 25, loop: 26, loopUv: 16, bool: 50, int32: 11, float2: 49, float3: 48, byte: 45 };
const DOMAIN = { vertex: 0, edge: 1, face: 2, corner: 3 };
const ATTRIBUTE_ARRAY = [Uint8Array, Int8Array, Int16Array, Int32Array, Int32Array, Float32Array, Float32Array, Float32Array];
const ATTRIBUTE_WIDTH = [1, 1, 2, 1, 2, 1, 2, 3];
const FACE_SMOOTH = 1;
const EDGE_SHARP = 1 << 9;

// A block's numbers, copied: a block starts on any byte, and a typed array can't.
function numbers(file, block, Type, count) {
  const bytes = count * Type.BYTES_PER_ELEMENT;
  if (!block || block.length < bytes) return null;
  return new Type(file.bytes.slice(block.at, block.at + bytes).buffer);
}

// One attribute by name and domain, from whichever store this file has.
function attribute(mesh, name, domain, width, count) {
  const { file } = mesh;
  const stored = mesh.get("attribute_storage");
  for (const entry of stored?.array("dna_attributes", stored.get("dna_attributes_num")) || []) {
    if (entry.get("domain") !== domain || entry.text("name") !== name) continue;
    const type = entry.get("data_type");
    if (ATTRIBUTE_WIDTH[type] !== width) continue;
    const held = entry.ref("data", entry.get("storage_type") === 1 ? "AttributeSingle" : "AttributeArray");
    if (!held) continue;
    // One value for the whole domain is written once.
    const single = entry.get("storage_type") === 1 || held.get("is_single") === 1;
    const values = numbers(file, held.block("data"), ATTRIBUTE_ARRAY[type], single ? width : count * width);
    if (!values || !single) return values;
    return Float64Array.from({ length: count * width }, (_, index) => values[index % width]);
  }
  const layers = mesh.get(["vdata", "edata", "pdata", "ldata"][domain]);
  for (const layer of layers?.array("layers", layers.get("totlayer")) || []) {
    if (layer.text("name") !== name) continue;
    const Type = { [LAYER.bool]: Uint8Array, [LAYER.int32]: Int32Array, [LAYER.float2]: Float32Array, [LAYER.float3]: Float32Array }[layer.get("type")];
    if (Type) return numbers(file, layer.block("data"), Type, count * width);
  }
  return null;
}

// The structs of a layer kept as them (`MVert`, `MLoop`...), as one typed array of a field.
function structLayer(mesh, layersField, layerType, pointerField, structName, count, read) {
  const { file } = mesh;
  const layers = mesh.get(layersField);
  const layer = (layers?.array("layers", layers.get("totlayer")) || []).find(entry => entry.get("type") === layerType);
  const block = layer?.block("data") || mesh.block(pointerField);
  const layout = file.byName.get(structName);
  if (!block || !layout || block.length < layout.size * count) return false;
  const offset = name => layout.fields.get(name)?.offset ?? -1;
  for (let index = 0; index < count; index += 1) read(block.at + index * layout.size, index, offset, file.view);
  return true;
}

function positionsOf(mesh, count) {
  const named = attribute(mesh, "position", DOMAIN.vertex, 3, count);
  if (named) return named;
  const out = new Float32Array(count * 3);
  const found = structLayer(mesh, "vdata", LAYER.vert, "mvert", "MVert", count, (at, index, offset, view) => {
    for (let axis = 0; axis < 3; axis += 1) out[index * 3 + axis] = view.getFloat32(at + offset("co") + axis * 4, true);
  });
  return found ? out : null;
}

function cornersOf(mesh, count) {
  const verts = attribute(mesh, ".corner_vert", DOMAIN.corner, 1, count);
  if (verts) return { verts, edges: attribute(mesh, ".corner_edge", DOMAIN.corner, 1, count) };
  const out = { verts: new Int32Array(count), edges: new Int32Array(count) };
  const found = structLayer(mesh, "ldata", LAYER.loop, "mloop", "MLoop", count, (at, index, offset, view) => {
    out.verts[index] = view.getInt32(at + offset("v"), true);
    out.edges[index] = view.getInt32(at + offset("e"), true);
  });
  return found ? out : null;
}

function facesOf(mesh, count, cornerCount) {
  const material = attribute(mesh, "material_index", DOMAIN.face, 1, count);
  const sharp = attribute(mesh, "sharp_face", DOMAIN.face, 1, count);
  const offsets = numbers(mesh.file, mesh.block("poly_offset_indices"), Int32Array, count + 1);
  if (offsets) return { offsets, material, sharp };
  const out = { offsets: new Int32Array(count + 1), material: new Int32Array(count), sharp: new Uint8Array(count) };
  const found = structLayer(mesh, "pdata", LAYER.poly, "mpoly", "MPoly", count, (at, index, offset, view) => {
    out.offsets[index] = view.getInt32(at + offset("loopstart"), true);
    if (offset("mat_nr") >= 0) out.material[index] = view.getInt16(at + offset("mat_nr"), true);
    if (offset("flag") >= 0) out.sharp[index] = view.getUint8(at + offset("flag")) & FACE_SMOOTH ? 0 : 1;
  });
  out.offsets[count] = cornerCount;
  return found ? { ...out, material: material || out.material, sharp: sharp || out.sharp } : null;
}

function sharpEdgesOf(mesh, count) {
  const named = attribute(mesh, "sharp_edge", DOMAIN.edge, 1, count);
  if (named) return named;
  const out = new Uint8Array(count);
  structLayer(mesh, "edata", 3, "medge", "MEdge", count, (at, index, offset, view) => {
    if (offset("flag") >= 0) out[index] = view.getInt16(at + offset("flag"), true) & EDGE_SHARP ? 1 : 0;
  });
  return out;
}

function uvsOf(mesh, count) {
  const wanted = mesh.text("default_uv_map_attribute");
  const stored = mesh.get("attribute_storage");
  const names = (stored?.array("dna_attributes", stored.get("dna_attributes_num")) || [])
    .filter(entry => entry.get("domain") === DOMAIN.corner && entry.get("data_type") === 6).map(entry => entry.text("name"));
  const layers = mesh.get("ldata");
  for (const layer of layers?.array("layers", layers.get("totlayer")) || []) if (layer.get("type") === LAYER.float2) names.push(layer.text("name"));
  const name = names.includes(wanted) ? wanted : names[0];
  if (name !== undefined) return attribute(mesh, name, DOMAIN.corner, 2, count);
  const out = new Float32Array(count * 2);
  const found = structLayer(mesh, "ldata", LAYER.loopUv, "mloopuv", "MLoopUV", count, (at, index, offset, view) => {
    out[index * 2] = view.getFloat32(at + offset("uv"), true);
    out[index * 2 + 1] = view.getFloat32(at + offset("uv") + 4, true);
  });
  return found ? out : null;
}

// Newell's normal of one face, its length twice the face's area.
function faceNormal(positions, verts, from, to) {
  let x = 0, y = 0, z = 0;
  for (let corner = from; corner < to; corner += 1) {
    const a = verts[corner] * 3, b = verts[corner + 1 < to ? corner + 1 : from] * 3;
    x += (positions[a + 1] - positions[b + 1]) * (positions[a + 2] + positions[b + 2]);
    y += (positions[a + 2] - positions[b + 2]) * (positions[a] + positions[b]);
    z += (positions[a] - positions[b]) * (positions[a + 1] + positions[b + 1]);
  }
  const length = Math.hypot(x, y, z) || 1;
  return [x / length, y / length, z / length];
}

// The corners that share one normal: round a vertex, across every edge that is neither sharp nor beside a flat face.
function cornerFans({ verts, edges }, faces, sharpEdge, edgeCount) {
  const fan = Int32Array.from(verts, (_, corner) => corner);
  if (!edges) return fan;
  const find = (corner) => {
    while (fan[corner] !== corner) { fan[corner] = fan[fan[corner]]; corner = fan[corner]; }
    return corner;
  };
  const join = (a, b) => { const left = find(a), right = find(b); if (left !== right) fan[Math.max(left, right)] = Math.min(left, right); };
  const first = new Int32Array(edgeCount).fill(-1), firstNext = new Int32Array(edgeCount);
  for (let face = 0; face + 1 < faces.offsets.length; face += 1) {
    if (faces.sharp?.[face]) continue;
    const from = faces.offsets[face], to = faces.offsets[face + 1];
    for (let corner = from; corner < to; corner += 1) {
      const edge = edges[corner], next = corner + 1 < to ? corner + 1 : from;
      if (!(edge >= 0 && edge < edgeCount) || sharpEdge[edge]) continue;
      if (first[edge] < 0) { first[edge] = corner; firstNext[edge] = next; continue; }
      const other = first[edge], otherNext = firstNext[edge];
      const same = verts[other] === verts[corner];
      join(corner, same ? other : otherNext);
      join(next, same ? otherNext : other);
    }
  }
  for (let corner = 0; corner < fan.length; corner += 1) fan[corner] = find(corner);
  return fan;
}

function triangulate(positions, verts, from, to, normal, emit) {
  if (to - from === 3) { emit(from, from + 1, from + 2); return; }
  const drop = [0, 1, 2].reduce((best, axis) => (Math.abs(normal[axis]) > Math.abs(normal[best]) ? axis : best), 0);
  // Seen against the normal's own direction, so a face winds the same way flat as it does in space.
  const [u, v] = [[1, 2], [2, 0], [0, 1]][drop];
  const flip = normal[drop] < 0 ? -1 : 1;
  const contour = [];
  for (let corner = from; corner < to; corner += 1) contour.push(new Vector2(positions[verts[corner] * 3 + u] * flip, positions[verts[corner] * 3 + v]));
  for (const [a, b, c] of ShapeUtils.triangulateShape(contour, [])) emit(from + a, from + b, from + c);
}

/**
 * A mesh as a renderer takes it: its vertices, each with one normal, and the triangles of each material slot.
 * `uvs` only when asked for: they split every vertex at every face.
 *
 * @returns {{ positions: Float32Array, normals: Float32Array, uvs: Float32Array | null, slots: Map<number, number[]>, triangles: number } | null}
 *   null for a mesh of no faces.
 */
export function readBlendMesh(mesh, { uvs: wantsUvs = false } = {}) {
  const [vertexCount, edgeCount, faceCount, cornerCount] = ["totvert", "totedge", "totpoly", "totloop"].map(name => mesh.get(name) || 0);
  if (!faceCount) {
    if (mesh.get("totface")) throw new Error("This .blend was saved by a Blender older than 2.63: open it in a newer one and save it again");
    return null;
  }
  const points = positionsOf(mesh, vertexCount);
  const corners = cornersOf(mesh, cornerCount);
  const faces = facesOf(mesh, faceCount, cornerCount);
  if (!points || !corners || !faces) throw new Error(`The mesh "${mesh.get("id").text("name").slice(2)}" is stored in a way this viewer can't read`);
  const { verts } = corners;
  for (const vertex of verts) if (!(vertex >= 0 && vertex < vertexCount)) throw new Error("This .blend file is damaged: a mesh names a vertex it doesn't have");
  const fan = cornerFans(corners, faces, sharpEdgesOf(mesh, edgeCount), edgeCount);
  const uvSource = wantsUvs ? uvsOf(mesh, cornerCount) : null;

  const fanNormals = new Float32Array(cornerCount * 3);
  const slots = new Map();
  let triangles = 0;
  for (let face = 0; face < faceCount; face += 1) {
    const from = faces.offsets[face], to = faces.offsets[face + 1];
    if (!(from >= 0 && to <= cornerCount && to - from >= 3)) continue;
    const normal = faceNormal(points, verts, from, to);
    for (let corner = from; corner < to; corner += 1) {
      // Weighted by the angle the face has at the vertex, as Blender weighs it.
      const at = verts[corner] * 3, before = verts[corner > from ? corner - 1 : to - 1] * 3, after = verts[corner + 1 < to ? corner + 1 : from] * 3;
      const ax = points[before] - points[at], ay = points[before + 1] - points[at + 1], az = points[before + 2] - points[at + 2];
      const bx = points[after] - points[at], by = points[after + 1] - points[at + 1], bz = points[after + 2] - points[at + 2];
      const cosine = (ax * bx + ay * by + az * bz) / ((Math.hypot(ax, ay, az) * Math.hypot(bx, by, bz)) || 1);
      const weight = Math.acos(Math.min(Math.max(cosine, -1), 1));
      for (let axis = 0; axis < 3; axis += 1) fanNormals[fan[corner] * 3 + axis] += normal[axis] * weight;
    }
    const slot = Math.max(faces.material?.[face] || 0, 0);
    if (!slots.has(slot)) slots.set(slot, []);
    const indices = slots.get(slot);
    triangulate(points, verts, from, to, normal, (a, b, c) => { indices.push(a, b, c); triangles += 1; });
  }

  // One vertex for each fan; with texture coordinates, one for each corner.
  const vertexOf = new Int32Array(cornerCount).fill(-1);
  const sources = [];
  for (let corner = 0; corner < cornerCount; corner += 1) {
    const key = uvSource ? corner : fan[corner];
    if (vertexOf[key] < 0) { vertexOf[key] = sources.length; sources.push(key); }
    vertexOf[corner] = vertexOf[key];
  }
  const positions = new Float32Array(sources.length * 3), normals = new Float32Array(sources.length * 3);
  const uvs = uvSource && new Float32Array(sources.length * 2);
  sources.forEach((corner, index) => {
    const root = fan[corner] * 3;
    const length = Math.hypot(fanNormals[root], fanNormals[root + 1], fanNormals[root + 2]);
    for (let axis = 0; axis < 3; axis += 1) {
      positions[index * 3 + axis] = points[verts[corner] * 3 + axis];
      normals[index * 3 + axis] = length ? fanNormals[root + axis] / length : Number(axis === 2);
    }
    // Blender's images start at the bottom, glTF's at the top.
    if (uvs) { uvs[index * 2] = uvSource[corner * 2]; uvs[index * 2 + 1] = 1 - uvSource[corner * 2 + 1]; }
  });
  for (const indices of slots.values()) for (let index = 0; index < indices.length; index += 1) indices[index] = vertexOf[indices[index]];
  return { positions, normals, uvs, slots, triangles };
}
