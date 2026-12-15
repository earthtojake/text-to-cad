import { documentTypeId, normalizeFormat } from "@cad/core/lib/fileFormats.js";

// What a list of files draws for a file. A file's is its type's, which the view that draws the type says (its
// registration's `icon`, read through `typeIconsOf`): no table here names a format, so a new type's icon comes with
// its view.
export const ENTRY_ICON_KIND = Object.freeze({
  LOADING: "loading",
  DXF: "dxf",
  KICAD_PCB: "kicad_pcb",
  ROBOT: "robot",
  FIELD: "field",
  STEP: "step",
  STL_MESH: "stl-mesh",
  THREE_MF_MESH: "3mf-mesh",
  GLB_MESH: "glb-mesh"
});

// An entry names its format twice — the catalog's `kind` and the resolved source format —
// and they can disagree (an `.srdf` entry whose source format resolves to the robot family,
// a `.gltf` that normalizes to GLB). The old cascade tested BOTH at every rung, so the
// rung's position silently decided which won. Keep that resolution order, but state it once
// as data instead of re-deriving it from eight format comparisons.
const ICON_KIND_PRECEDENCE = [
  ENTRY_ICON_KIND.DXF,
  ENTRY_ICON_KIND.KICAD_PCB,
  ENTRY_ICON_KIND.ROBOT,
  ENTRY_ICON_KIND.FIELD,
  ENTRY_ICON_KIND.STL_MESH,
  ENTRY_ICON_KIND.THREE_MF_MESH,
  ENTRY_ICON_KIND.GLB_MESH,
  // STEP family: one icon for the format. Part vs assembly is structure, not file type,
  // and the tree already shows it. Also the fallback for anything unrecognised.
  ENTRY_ICON_KIND.STEP
];

/**
 * @param {{ kind?: string } | null | undefined} entry
 * @param {{ sourceFormat?: string, status?: { loading?: boolean } | null, iconOf?: ((type: string) => string | null) | null }} [options]
 *   `iconOf`: each type's icon by its id, the views' (`typeIconsOf`); without it every file draws the document's.
 */
export function entryIconKind(entry, {
  sourceFormat = "",
  status = {},
  iconOf = null
} = {}) {
  // The icon of the type a format names (a kind, an alias of one, an extension's word: `stp`, `gltf`), its view's; a
  // format of no type gets the document's.
  const iconOfFormat = (format) => iconOf?.(documentTypeId(format)) || ENTRY_ICON_KIND.STEP;
  const safeStatus = status || {};
  if (safeStatus.loading) {
    return ENTRY_ICON_KIND.LOADING;
  }

  const normalizedKind = normalizeFormat(entry?.kind);
  const candidates = new Set([
    iconOfFormat(normalizeFormat(sourceFormat || entry?.kind)),
    iconOfFormat(normalizedKind)
  ]);

  return ICON_KIND_PRECEDENCE.find((iconKind) => candidates.has(iconKind)) || ENTRY_ICON_KIND.STEP;
}
