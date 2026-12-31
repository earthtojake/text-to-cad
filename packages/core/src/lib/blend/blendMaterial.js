// A .blend material as glTF can say it: the values and the packed images of its Principled shader. A shader built of
// anything else (procedural textures, mixed shaders) is drawn with the values its sockets hold.

const imageMime = (bytes, at) => {
  if (bytes[at] === 0x89 && bytes[at + 1] === 0x50) return "image/png";
  if (bytes[at] === 0xff && bytes[at + 1] === 0xd8) return "image/jpeg";
  if (bytes[at] === 0x52 && bytes[at + 8] === 0x57) return "image/webp";
  return "";
};

function packedImage(image) {
  const packed = image?.list("packedfiles", "ImagePackedFile")[0]?.ref("packedfile", "PackedFile") || image?.ref("packedfile", "PackedFile");
  const block = packed?.block("data");
  if (!block) return null;
  const { bytes } = image.file;
  const mime = imageMime(bytes, block.at);
  return mime ? { key: block.at, mime, bytes: bytes.subarray(block.at, block.at + Math.min(packed.get("size"), block.length)) } : null;
}

function shaderGraph(material) {
  const tree = material.ref("nodetree", "bNodeTree");
  if (!tree) return null;
  const nodes = tree.list("nodes", "bNode");
  const into = new Map();
  for (const link of tree.list("links", "bNodeLink")) {
    const socket = link.ref("tosock", "bNodeSocket"), from = link.ref("fromnode", "bNode");
    if (socket && from) into.set(socket.at, from);
  }
  return { nodes, into };
}

// The first node of a kind upstream of `start`.
function upstream(graph, start, accepts, seen = new Set()) {
  if (!start || seen.has(start.at)) return null;
  seen.add(start.at);
  if (accepts(start)) return start;
  for (const socket of start.list("inputs", "bNodeSocket")) {
    const found = upstream(graph, graph.into.get(socket.at), accepts, seen);
    if (found) return found;
  }
  return null;
}

const isKind = kind => node => node.text("idname") === kind;

/**
 * @returns {{ name: string, color: number[], metallic: number, roughness: number, alpha: number, emission: number[],
 *   transmission: number, ior: number, doubleSided: boolean, colorImage: object | null, normalImage: object | null, missingImage: boolean }}
 */
export function readBlendMaterial(material) {
  const own = name => material.get(name);
  const read = {
    name: material.get("id").text("name").slice(2),
    color: [own("r") ?? 0.8, own("g") ?? 0.8, own("b") ?? 0.8], metallic: own("metallic") ?? 0, roughness: own("roughness") ?? 0.5,
    alpha: 1, emission: [0, 0, 0], transmission: 0, ior: 1.5, doubleSided: true, colorImage: null, normalImage: null, missingImage: false
  };
  const graph = own("use_nodes") === 0 && !(material.file.version >= 500) ? null : shaderGraph(material);
  if (!graph) return read;
  const output = graph.nodes.find(isKind("ShaderNodeOutputMaterial"));
  const shader = upstream(graph, output, isKind("ShaderNodeBsdfPrincipled")) || upstream(graph, output, node => /^ShaderNode(Bsdf|Emission)/.test(node.text("idname")));
  if (!shader) return read;
  const sockets = new Map(shader.list("inputs", "bNodeSocket").map(socket => [socket.text("identifier") || socket.text("name"), socket]));
  const socket = (...names) => names.map(name => sockets.get(name)).find(Boolean);
  const value = (...names) => socket(...names)?.ref("default_value")?.get("value");
  const imageInto = (target) => {
    const node = target && upstream(graph, graph.into.get(target.at), isKind("ShaderNodeTexImage"));
    const image = node?.ref("id", "Image");
    if (!image) return null;
    const packed = packedImage(image);
    if (!packed) read.missingImage = true;
    return packed;
  };
  const emitter = shader.text("idname") === "ShaderNodeEmission";
  const color = value("Base Color", "Color");
  if (color) read.color = color.slice(0, 3);
  read.metallic = value("Metallic") ?? read.metallic;
  read.roughness = value("Roughness") ?? read.roughness;
  read.alpha = value("Alpha") ?? 1;
  read.transmission = value("Transmission Weight", "Transmission") ?? 0;
  read.ior = value("IOR") ?? 1.5;
  const glow = (value("Emission Strength", "Strength") ?? (emitter || sockets.has("Emission") ? 1 : 0));
  const glowColor = emitter ? color : value("Emission Color", "Emission");
  if (glowColor) read.emission = glowColor.slice(0, 3).map(channel => channel * glow);
  read.colorImage = imageInto(socket("Base Color", "Color"));
  read.normalImage = imageInto(socket("Normal"));
  return read;
}
