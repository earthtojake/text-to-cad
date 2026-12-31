// A .blend file as a GLB, in memory: what a render of its scene would show, as far as a file says it without Blender
// running. A .blend holds the base of everything and not what Blender makes of it, so a modifier, a geometry-nodes
// setup, a curve and a text are not in the file as triangles; `left` says which of them this file has.
import { Euler, Matrix4, Quaternion, Vector3 } from "three";
import { readBlendFile } from "./blendFile.js";
import { readBlendMaterial } from "./blendMaterial.js";
import { readBlendMesh } from "./blendMesh.js";

const OBJECT = { empty: 0, mesh: 1 };
// What else holds a shape: curve, surface, text, metaball, curves, point cloud, volume, grease pencil.
const SHAPED = new Set([2, 3, 4, 5, 26, 27, 28, 29, 30]);
const HIDE_RENDER = 1 << 2;
const LAYER_EXCLUDED = 1 << 4;
const INSTANCES_COLLECTION = 1 << 8;
const EULER_ORDER = [null, "ZYX", "YZX", "ZXY", "XZY", "YXZ", "XYZ"];
const MAX_INSTANCE_DEPTH = 8;

const nameOf = datablock => datablock.get("id").text("name").slice(2);

// Where an object stands against its parent, as its own transform fields say it.
function localMatrix(object) {
  const triple = (name, fallback) => object.get(name) || [fallback, fallback, fallback];
  const mode = object.get("rotmode") ?? 1;
  const turn = (euler, quat, axis, angle) => {
    if (mode === 0) { const [w, x, y, z] = quat; return new Quaternion(x, y, z, w).normalize(); }
    if (mode < 0) return new Quaternion().setFromAxisAngle(new Vector3(...axis).normalize(), angle);
    // Blender names an order by what turns first, three.js by what is multiplied first.
    return new Quaternion().setFromEuler(new Euler(...euler, EULER_ORDER[mode] || "ZYX"));
  };
  const rotation = turn(triple("drot", 0), object.get("dquat") || [1, 0, 0, 0], object.get("drotAxis") || [0, 1, 0], object.get("drotAngle") || 0)
    .multiply(turn(triple("rot", 0), object.get("quat") || [1, 0, 0, 0], object.get("rotAxis") || [0, 1, 0], object.get("rotAngle") || 0));
  const position = new Vector3(...triple("loc", 0)).add(new Vector3(...triple("dloc", 0)));
  const scale = new Vector3(...triple("size", 1)).multiply(new Vector3(...triple("dscale", 1)));
  const matrix = new Matrix4().compose(position, rotation, scale);
  return object.address("parent") ? new Matrix4().fromArray(object.get("parentinv")).multiply(matrix) : matrix;
}

// Every object of a collection and of those in it that a render draws.
function renderedObjects(collection, into = new Map(), seen = new Set()) {
  if (!collection || seen.has(collection.at) || collection.get("flag") & HIDE_RENDER) return into;
  seen.add(collection.at);
  for (const entry of collection.list("gobject", "CollectionObject")) {
    const object = entry.ref("ob", "Object");
    if (object) into.set(object.at, object);
  }
  for (const child of collection.list("children", "CollectionChild")) renderedObjects(child.ref("collection", "Collection"), into, seen);
  return into;
}

// The scene's objects through its view layer, which can leave a collection out.
function sceneObjects(scene) {
  const into = new Map();
  const visit = (layer) => {
    const collection = layer.ref("collection", "Collection");
    if (!collection || layer.get("flag") & LAYER_EXCLUDED || collection.get("flag") & HIDE_RENDER) return;
    for (const entry of collection.list("gobject", "CollectionObject")) {
      const object = entry.ref("ob", "Object");
      if (object) into.set(object.at, object);
    }
    for (const child of layer.list("layer_collections", "LayerCollection")) visit(child);
  };
  const layers = scene.list("view_layers", "ViewLayer")[0]?.list("layer_collections", "LayerCollection") || [];
  layers.forEach(visit);
  return into.size ? into : renderedObjects(scene.ref("master_collection", "Collection"));
}

// The GLB being written: its JSON, and the chunks of its binary part.
function glbWriter() {
  const json = { asset: { version: "2.0", generator: "cad .blend reader" }, scene: 0, scenes: [{ nodes: [] }], nodes: [], meshes: [],
    materials: [], accessors: [], bufferViews: [], buffers: [], images: [], textures: [] };
  const extensions = new Set();
  const chunks = [];
  let length = 0;
  const view = (bytes, target) => {
    chunks.push({ at: length, bytes });
    json.bufferViews.push({ buffer: 0, byteOffset: length, byteLength: bytes.byteLength, ...(target ? { target } : {}) });
    length += (bytes.byteLength + 3) & ~3;
    return json.bufferViews.length - 1;
  };
  return {
    json, extensions, view,
    accessor(array, type, width, { index = false, bounds = false } = {}) {
      const entry = { bufferView: view(new Uint8Array(array.buffer, array.byteOffset, array.byteLength), index ? 34963 : 34962),
        componentType: index ? 5125 : 5126, count: array.length / width, type };
      if (bounds) {
        entry.min = new Array(width).fill(Infinity);
        entry.max = new Array(width).fill(-Infinity);
        for (let at = 0; at < array.length; at += 1) {
          entry.min[at % width] = Math.min(entry.min[at % width], array[at]);
          entry.max[at % width] = Math.max(entry.max[at % width], array[at]);
        }
      }
      json.accessors.push(entry);
      return json.accessors.length - 1;
    },
    finish() {
      if (extensions.size) json.extensionsUsed = [...extensions];
      json.buffers.push({ byteLength: length });
      for (const key of ["meshes", "materials", "accessors", "bufferViews", "images", "textures", "nodes"]) if (!json[key].length) delete json[key];
      if (!length) delete json.buffers;
      const text = new TextEncoder().encode(JSON.stringify(json));
      const textLength = (text.length + 3) & ~3;
      const total = 12 + 8 + textLength + (length ? 8 + length : 0);
      const out = new Uint8Array(total), header = new DataView(out.buffer);
      [0x46546c67, 2, total, textLength, 0x4e4f534a].forEach((value, index) => header.setUint32(index * 4, value, true));
      out.fill(0x20, 20, 20 + textLength);
      out.set(text, 20);
      if (length) {
        header.setUint32(20 + textLength, length, true);
        header.setUint32(24 + textLength, 0x004e4942, true);
        for (const chunk of chunks) out.set(chunk.bytes, 28 + textLength + chunk.at);
      }
      return out.buffer;
    }
  };
}

function materialWriter(writer, left) {
  const written = new Map(), images = new Map();
  const texture = (image) => {
    if (!images.has(image.key)) {
      writer.json.images.push({ bufferView: writer.view(image.bytes), mimeType: image.mime });
      writer.json.textures.push({ source: writer.json.images.length - 1 });
      images.set(image.key, writer.json.textures.length - 1);
    }
    return { index: images.get(image.key) };
  };
  return (material) => {
    if (!material) return null;
    if (written.has(material.at)) return written.get(material.at);
    const read = readBlendMaterial(material);
    if (read.missingImage) left.images += 1;
    const alpha = Math.min(Math.max(read.alpha, 0), 1);
    const entry = { name: read.name, doubleSided: read.doubleSided, pbrMetallicRoughness: {
      baseColorFactor: read.colorImage ? [1, 1, 1, alpha] : [...read.color.map(channel => Math.min(Math.max(channel, 0), 1)), alpha],
      metallicFactor: Math.min(Math.max(read.metallic, 0), 1), roughnessFactor: Math.min(Math.max(read.roughness, 0), 1) } };
    if (read.colorImage) entry.pbrMetallicRoughness.baseColorTexture = texture(read.colorImage);
    if (read.normalImage) entry.normalTexture = texture(read.normalImage);
    if (alpha < 1) entry.alphaMode = "BLEND";
    const extend = (name, value) => { (entry.extensions ||= {})[name] = value; writer.extensions.add(name); };
    const glow = Math.max(...read.emission);
    if (glow > 0) {
      entry.emissiveFactor = read.emission.map(channel => Math.max(channel, 0) / Math.max(glow, 1));
      if (glow > 1) extend("KHR_materials_emissive_strength", { emissiveStrength: glow });
    }
    if (read.transmission > 0) extend("KHR_materials_transmission", { transmissionFactor: Math.min(read.transmission, 1) });
    if (Math.abs(read.ior - 1.5) > 1e-3 && read.ior >= 1) extend("KHR_materials_ior", { ior: read.ior });
    writer.json.materials.push(entry);
    const result = { index: writer.json.materials.length - 1, textured: Boolean(read.colorImage || read.normalImage) };
    written.set(material.at, result);
    return result;
  };
}

/**
 * The GLB of a .blend file's scene, and what of the scene it could not hold:
 * `modifiers`, the objects drawn without theirs; `shapes`, those of a kind that is no mesh in the file (curves, text);
 * `linked`, those whose mesh is in another .blend; `images`, the materials whose image is not packed in the file.
 *
 * @param {ArrayBuffer | Uint8Array} buffer
 * @returns {Promise<{ glb: ArrayBuffer, left: { modifiers: string[], shapes: string[], linked: string[], images: number } }>}
 */
export async function blendToGlb(buffer) {
  const file = await readBlendFile(buffer);
  const left = { modifiers: [], shapes: [], linked: [], images: 0 };
  const writer = glbWriter();
  const { json } = writer;
  const writeMaterial = materialWriter(writer, left);
  const global = file.all("GLOB")[0] || null;
  const scene = global?.ref("curscene", "Scene") || file.all("SC")[0];
  if (!scene) throw new Error("This .blend file has no scene");

  const geometry = new Map(), meshes = new Map();
  const meshNode = (object) => {
    const mesh = object.ref("data", "Mesh");
    if (!mesh) { left.linked.push(nameOf(object)); return null; }
    const count = Math.max(object.get("totcol") || 0, mesh.get("totcol") || 0);
    const own = object.refs("mat", count, "Material"), shared = mesh.refs("mat", count, "Material");
    const bits = object.block("matbits");
    const materials = Array.from({ length: count }, (_, slot) => writeMaterial(
      (bits && slot < bits.length && file.bytes[bits.at + slot] ? own[slot] : shared[slot]) || null));
    const key = `${mesh.at}:${materials.map(material => material?.index ?? "-").join(",")}`;
    if (meshes.has(key)) return meshes.get(key);
    const textured = materials.some(material => material?.textured);
    const shapeKey = `${mesh.at}:${textured}`;
    if (!geometry.has(shapeKey)) {
      const read = readBlendMesh(mesh, { uvs: textured });
      geometry.set(shapeKey, read && { attributes: {
        POSITION: writer.accessor(read.positions, "VEC3", 3, { bounds: true }), NORMAL: writer.accessor(read.normals, "VEC3", 3),
        ...(read.uvs ? { TEXCOORD_0: writer.accessor(read.uvs, "VEC2", 2) } : {}) },
        slots: [...read.slots].map(([slot, indices]) => ({ slot, indices: writer.accessor(Uint32Array.from(indices), "SCALAR", 1, { index: true }) })) });
    }
    const shape = geometry.get(shapeKey);
    if (!shape) { meshes.set(key, null); return null; }
    json.meshes.push({ name: nameOf(mesh), primitives: shape.slots.map(({ slot, indices }) => {
      // A slot past the last wears the last, as Blender draws it.
      const material = materials[Math.min(slot, count - 1)];
      return { attributes: shape.attributes, indices, ...(material ? { material: material.index } : {}) };
    }) });
    meshes.set(key, json.meshes.length - 1);
    return json.meshes.length - 1;
  };

  // The glTF nodes of a set of objects, as their parents have them; an object that draws nothing, and has nothing
  // under it that does, is left out.
  const writeTree = (objects, depth) => {
    const members = new Map(objects);
    for (const object of objects.values()) {
      for (let parent = object.ref("parent", "Object"); parent && !members.has(parent.at); parent = parent.ref("parent", "Object")) members.set(parent.at, parent);
    }
    const children = new Map();
    for (const object of members.values()) {
      const parent = object.ref("parent", "Object")?.at ?? null;
      if (!children.has(parent)) children.set(parent, []);
      children.get(parent).push(object);
    }
    const order = new Intl.Collator("en", { numeric: true });
    const write = (object, seen) => {
      if (seen.has(object.at)) return null;
      const node = { name: nameOf(object), matrix: localMatrix(object) };
      if (objects.has(object.at) && !((object.get("restrictflag") ?? object.get("visibility_flag") ?? 0) & HIDE_RENDER)) {
        const type = object.get("type");
        if (type === OBJECT.mesh) {
          const mesh = meshNode(object);
          if (mesh !== null) {
            node.mesh = mesh;
            if (object.list("modifiers").some(modifier => (modifier.get("modifier")?.get("mode") ?? modifier.get("mode") ?? 0) & 2)) left.modifiers.push(node.name);
          }
        } else if (SHAPED.has(type)) left.shapes.push(node.name);
        else if (type === OBJECT.empty && object.get("transflag") & INSTANCES_COLLECTION && depth < MAX_INSTANCE_DEPTH) {
          const collection = object.ref("dup_group", "Collection");
          const placed = collection ? writeTree(renderedObjects(collection), depth + 1) : [];
          if (placed.length) {
            const [x, y, z] = collection.get("dupli_ofs") || [0, 0, 0];
            json.nodes.push({ name: nameOf(collection), translation: [-x, -y, -z], children: placed });
            node.children = [json.nodes.length - 1];
          }
        }
      }
      const path = new Set(seen).add(object.at);
      const under = (children.get(object.at) || []).map(child => write(child, path)).filter(index => index !== null);
      if (under.length) node.children = [...(node.children || []), ...under];
      if (node.mesh === undefined && !node.children) return null;
      json.nodes.push(node);
      return json.nodes.length - 1;
    };
    return (children.get(null) || []).sort((a, b) => order.compare(nameOf(a), nameOf(b))).map(object => write(object, new Set())).filter(index => index !== null);
  };
  const roots = writeTree(sceneObjects(scene), 0);

  // Blender stands Z up in the scene's own unit; glTF stands Y up in metres.
  const unit = scene.get("unit");
  const metres = unit?.get("system") ? unit.get("scale_length") || 1 : 1;
  const upright = new Matrix4().makeRotationX(-Math.PI / 2).multiply(new Matrix4().makeScale(metres, metres, metres));
  for (const index of roots) json.nodes[index].matrix = upright.clone().multiply(json.nodes[index].matrix);
  for (const node of json.nodes) if (node.matrix) node.matrix = node.matrix.toArray();
  json.scenes[0] = { name: nameOf(scene), nodes: roots };
  return { glb: writer.finish(), left };
}
