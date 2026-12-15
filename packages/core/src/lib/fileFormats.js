import { DOCUMENT_TYPE_REGISTRY } from "./documentTypes.generated.js";

// The document types, from the library's registry (`cad.registry`, generated into
// `documentTypes.generated.js`): each type's format is its `wire` spelling, the one the server's
// API names it by (the id, but `3mf` for `threemf`). An alias (`aliases`: `model`, the word for writing an `.xbf`,
// which an earlier server said for a model it held) names the type it is (`documentKind`).
const TYPES = Object.freeze(Object.fromEntries(
  DOCUMENT_TYPE_REGISTRY.documentTypes.map((type) => [type.id, type])
));
const KIND_ALIASES = Object.freeze(Object.fromEntries(
  Object.entries(DOCUMENT_TYPE_REGISTRY.aliases || {}).map(([alias, id]) => [alias, TYPES[id].wire])
));

export const RENDER_FORMAT = Object.freeze({
  STEP: TYPES.step.wire,
  STL: TYPES.stl.wire,
  THREE_MF: TYPES.threemf.wire,
  GLB: TYPES.glb.wire,
  DXF: TYPES.dxf.wire,
  URDF: TYPES.urdf.wire,
  SRDF: TYPES.srdf.wire,
  // The engine's own document, a model's (`cad._engine`), held by the engine or its `.xbf` opened from disk:
  // served by the engine, drawn by its own renderer.
  XBF: TYPES.xbf.wire,
  KICAD_PCB: TYPES.kicad_pcb.wire,
  // A KiCad schematic, drawn from its files as a board is, a sheet at a time (`packages/ui/src/renderers/schematic`).
  KICAD_SCH: TYPES.kicad_sch.wire
});

export const MESH_RENDER_FORMATS = Object.freeze(
  DOCUMENT_TYPE_REGISTRY.documentTypes.filter((type) => type.view === "mesh").map((type) => type.wire)
);

// A file's format by its extension: every type's extensions but an xbf's, which the
// engine serves as a document and no client reads by its extension; and `.gltf`, read as a GLB.
const FORMAT_BY_EXTENSION = Object.freeze(Object.fromEntries([
  ...DOCUMENT_TYPE_REGISTRY.documentTypes
    .filter((type) => !type.held)
    .flatMap((type) => type.extensions.map((extension) => [extension.slice(1), type.wire])),
  ["gltf", TYPES.glb.wire]
]));

// A type's id by each name it goes by: its id, the API's spelling of it (`3mf`), an alias (`model`), and an extension
// without its dot (`stp`; `gltf`, read as a GLB).
const TYPE_BY_NAME = Object.freeze(Object.fromEntries([
  ...DOCUMENT_TYPE_REGISTRY.documentTypes.flatMap((type) => [
    ...type.extensions.map((extension) => [extension.slice(1), type.id]), [type.wire, type.id], [type.id, type.id]
  ]),
  ...Object.entries(DOCUMENT_TYPE_REGISTRY.aliases || {}),
  ["gltf", TYPES.glb.id]
]));
const TYPE_BY_EXTENSION = Object.freeze(Object.fromEntries(
  DOCUMENT_TYPE_REGISTRY.documentTypes.flatMap((type) => type.extensions.map((extension) => [extension, type.id]))
));

/** The id of the document type `value` names (a kind, a format, an alias, an extension with or without its dot); "" for none. */
export function documentTypeId(value) {
  return TYPE_BY_NAME[String(value || "").trim().toLowerCase().replace(/^\./, "")] || "";
}

/**
 * The id of the document type a file's name says it is, by the type's own extensions alone (`cad.registry`): the end
 * of the name as it is written, a `#` or a `?` in it part of the name. "" for a name of no type.
 */
export function documentTypeIdOfName(name) {
  const text = String(name || "");
  const dot = text.lastIndexOf(".");
  return dot < 0 ? "" : TYPE_BY_EXTENSION[text.slice(dot).toLowerCase()] || "";
}

/** The view the registry gives the type `value` names (`document`, `mesh`, `drawing`, `robot`, `plot`, `field`); "" for none. */
export function documentTypeView(value) {
  return TYPES[documentTypeId(value)]?.view || "";
}

export function normalizeFormat(value) {
  return String(value || "").trim().toLowerCase();
}

// A document's kind as it is: an alias (`model`, which an earlier server or page may say) the kind it names
// (`xbf`), any other as given.
export function documentKind(value) {
  const normalized = normalizeFormat(value);
  return KIND_ALIASES[normalized] || normalized;
}

export function isMeshRenderFormat(format) {
  return MESH_RENDER_FORMATS.includes(normalizeFormat(format));
}

export function fileExtensionFromPath(value, { baseUrl = "" } = {}) {
  const rawValue = String(value || "").trim();
  if (!rawValue) {
    return "";
  }

  let pathname = rawValue;
  try {
    pathname = new URL(rawValue, baseUrl || "http://localhost/").pathname;
  } catch {
    pathname = rawValue.split("?")[0].split("#")[0];
  }

  const normalizedPath = pathname.toLowerCase();
  const slashIndex = normalizedPath.lastIndexOf("/");
  const dotIndex = normalizedPath.lastIndexOf(".");
  return dotIndex > slashIndex ? normalizedPath.slice(dotIndex) : "";
}

export function renderFormatFromExtension(extension) {
  return FORMAT_BY_EXTENSION[normalizeFormat(extension).replace(/^\./, "")] || "";
}

export function renderFormatFromPath(value, options = {}) {
  return renderFormatFromExtension(fileExtensionFromPath(value, options));
}
