import { selectionColorsFor } from "../viewportTheme.js";
import { syncMaterialClipPlanes } from "./clipPlane.js";
import {
  PART_HOVER_EMISSIVE_INTENSITY, PART_HOVER_HIGHLIGHT_BLEND, PART_SELECTED_EMISSIVE_INTENSITY,
  PART_SELECTED_HIGHLIGHT_BLEND, partHighlightPaint, syncPartOcclusionGhost
} from "./partHighlight.js";

const HIGHLIGHT_RENDER_ORDER = 23;

/**
 * The selection and hover ink over a family's scene whose surfaces a look dresses
 * (`surfaceLook.js`): a robot's links, a GLB's nodes, a 3MF's objects. A pick wears the colour a
 * selected STEP part does, drawn over its neighbours and, where something hides it, as a ghost
 * through what hides it; what the pointer rests on is lit fainter, and never ghosted. A highlight
 * puts back what it changed of a material before the look is applied again: the look restores
 * every base it owns, and a material it does not own (an unlit one a GLB authored) is the file's.
 *
 * @param {typeof import("three")} THREE
 * @param {{ apply(look: object | null): void }} look
 * @param {{ outlined?: boolean }} [options] `outlined`: the view outlines a selection (a B-rep's
 *   edges); one that does not (a mesh file's) pulls it toward a deeper blue to make up for it.
 * @returns {{ apply(look: object | null, ink: { hovered?: { mesh: object }[], selected?: { mesh: object }[] },
 *   clipPlanes?: object[]): void, dispose(): void }}
 *   `apply`: the look, then the ink over it. Records are the scene's own, one per mesh; a record
 *   keeps its ghost (`ghostRecord`) from one selection to the next.
 */
export function createSceneHighlight(THREE, look, { outlined = false } = {}) {
  // In the brand of the look's viewport scheme (`look.scheme`), set as each look is applied.
  const hoverColor = new THREE.Color();
  const selectedColor = new THREE.Color();
  const wear = (scheme) => {
    const colors = selectionColorsFor(scheme);
    hoverColor.set(colors.hover);
    selectedColor.set(outlined ? colors.fill : colors.meshFill);
  };
  wear("light");
  const highlighted = new Map();
  const ghosted = new Set();
  function paint(record, selected) {
    const material = record.mesh.material;
    if (!material?.color || highlighted.has(record)) return;
    highlighted.set(record, { material, color: material.color.clone(), emissive: material.emissive?.clone() ?? null,
      emissiveIntensity: material.emissiveIntensity, transparent: material.transparent, opacity: material.opacity,
      vertexColors: material.vertexColors });
    // Unlit authored materials are not dressed by surfaceLook. Keep their
    // normal base hue too, before the temporary highlight changes it.
    record.mesh.userData.cadBaseColor = material.color.clone();
    if (selected) partHighlightPaint(THREE, record.mesh, material, selectedColor, PART_SELECTED_HIGHLIGHT_BLEND, PART_SELECTED_EMISSIVE_INTENSITY);
    else partHighlightPaint(THREE, record.mesh, material, hoverColor, PART_HOVER_HIGHLIGHT_BLEND, PART_HOVER_EMISSIVE_INTENSITY);
    record.mesh.renderOrder = HIGHLIGHT_RENDER_ORDER;
  }
  return {
    apply(lookSettings, { hovered = [], selected = [] } = {}, clipPlanes = []) {
      for (const [record, was] of highlighted) {
        record.mesh.renderOrder = 0;
        syncPartOcclusionGhost(THREE, record.ghostRecord, { visible: false });
        const { material } = was;
        material.color.copy(was.color);
        if (was.emissive) { material.emissive.copy(was.emissive); material.emissiveIntensity = was.emissiveIntensity; }
        if (material.transparent !== was.transparent) { material.transparent = was.transparent; material.needsUpdate = true; }
        if (material.vertexColors !== was.vertexColors) { material.vertexColors = was.vertexColors; material.needsUpdate = true; }
        material.opacity = was.opacity;
      }
      highlighted.clear();
      look.apply(lookSettings);
      wear(lookSettings?.scheme);
      const picked = new Set(selected);
      // Selection outranks hover: hovering what is already picked must not weaken it.
      for (const record of hovered) if (!picked.has(record)) paint(record, false);
      for (const record of selected) {
        paint(record, true);
        // Only a SELECTED part shows through what hides it.
        record.ghostRecord ||= { mesh: record.mesh, geometry: record.mesh.geometry, partId: record.mesh.userData.partId, baseColor: selectedColor };
        syncPartOcclusionGhost(THREE, record.ghostRecord, { visible: true, color: selectedColor });
        syncMaterialClipPlanes(record.ghostRecord.ghostMaterial, clipPlanes);
        ghosted.add(record);
      }
    },
    dispose() {
      for (const record of ghosted) {
        record.ghostRecord?.ghostMesh?.removeFromParent();
        record.ghostRecord?.ghostMaterial?.dispose();
        record.ghostRecord = null;
      }
      ghosted.clear();
      highlighted.clear();
    }
  };
}
