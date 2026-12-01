import assert from "node:assert/strict";
import test from "node:test";
import * as THREE from "three";

import { createPartOcclusionGhostMaterial, PART_SELECTED_HIGHLIGHT_BLEND, PART_HOVER_HIGHLIGHT_BLEND, partHighlightSurfaceColor } from "./partHighlight.js";
import { createSceneHighlight } from "./sceneHighlight.js";
import { SCENE_COLORS } from "../viewportTheme.js";

test("a selection's ghost is an even blend, drawn once per pixel, not a dither", () => {
  const ghost = createPartOcclusionGhostMaterial(THREE);
  // A dither's pattern read as grain on the hidden surface (it was a discard in onBeforeCompile).
  assert.equal(ghost.onBeforeCompile.toString(), new THREE.MeshBasicMaterial().onBeforeCompile.toString());
  assert.deepEqual([ghost.transparent, ghost.depthFunc, ghost.depthWrite], [true, THREE.GreaterDepth, false]);
  assert.deepEqual(
    [ghost.stencilWrite, ghost.stencilFunc, ghost.stencilZPass, ghost.stencilFail, ghost.stencilZFail],
    [true, THREE.NotEqualStencilFunc, THREE.ReplaceStencilOp, THREE.KeepStencilOp, THREE.KeepStencilOp]
  );
  assert.ok(ghost.stencilRef > 251, "past the stencil values an annotation's strokes use");
});

test("selection is more saturated than hover, including behind other parts, and clears without changing the base", () => {
  const base = new THREE.Color("#88cadd");
  const material = new THREE.MeshStandardMaterial({ color: base, transparent: true, opacity: 0.4 });
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(), material);
  const record = { mesh };
  const ink = createSceneHighlight(THREE, { apply() {} });
  const selected = new THREE.Color(SCENE_COLORS.selected);
  const hovered = new THREE.Color(SCENE_COLORS.hover);
  ink.apply(null, { hovered: [record] });
  assert.ok(material.color.equals(partHighlightSurfaceColor(THREE, base, hovered, PART_HOVER_HIGHLIGHT_BLEND)));
  assert.equal(record.ghostRecord, undefined);
  ink.apply(null, { selected: [record], hovered: [record] });
  assert.ok(material.color.equals(partHighlightSurfaceColor(THREE, base, selected, PART_SELECTED_HIGHLIGHT_BLEND)));
  assert.ok(PART_SELECTED_HIGHLIGHT_BLEND > PART_HOVER_HIGHLIGHT_BLEND);
  assert.equal(material.opacity, 1);
  assert.ok(record.ghostRecord.ghostMaterial.color.equals(selected));
  assert.equal(record.ghostRecord.ghostMaterial.opacity, 0.78);
  ink.apply(null, {});
  assert.ok(material.color.equals(base));
  assert.equal(material.opacity, 0.4);
  assert.equal(record.ghostRecord.ghostMesh.visible, false);
  ink.dispose();
  material.dispose();
  mesh.geometry.dispose();
});
