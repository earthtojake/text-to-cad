import assert from "node:assert/strict";
import test from "node:test";
import * as THREE from "three";

import { createPartOcclusionGhostMaterial, PART_SELECTED_HIGHLIGHT_BLEND, PART_HOVER_HIGHLIGHT_BLEND, partHighlightSurfaceColor } from "./partHighlight.js";
import { SELECTION_COLORS } from "../viewportTheme.js";
import { createSceneHighlight } from "./sceneHighlight.js";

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

test("selection is lit stronger than hover, including behind other parts, and clears without changing the base", () => {
  const base = new THREE.Color("#88cadd");
  const material = new THREE.MeshStandardMaterial({ color: base, transparent: true, opacity: 0.4 });
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(), material);
  const record = { mesh };
  const ink = createSceneHighlight(THREE, { apply() {} }, { outlined: true });
  const selected = new THREE.Color(SELECTION_COLORS.light.fill);
  const hovered = new THREE.Color(SELECTION_COLORS.light.hover);
  ink.apply(null, { hovered: [record] });
  assert.ok(material.color.equals(partHighlightSurfaceColor(THREE, base, hovered, PART_HOVER_HIGHLIGHT_BLEND)));
  assert.equal(record.ghostRecord, undefined);
  ink.apply(null, { selected: [record], hovered: [record] });
  assert.ok(material.color.equals(partHighlightSurfaceColor(THREE, base, selected, PART_SELECTED_HIGHLIGHT_BLEND)));
  assert.ok(PART_SELECTED_HIGHLIGHT_BLEND > PART_HOVER_HIGHLIGHT_BLEND);
  assert.equal(material.opacity, 1);
  assert.ok(record.ghostRecord.ghostMaterial.color.equals(selected));
  assert.equal(record.ghostRecord.ghostMaterial.opacity, 0.15);
  ink.apply(null, {});
  assert.ok(material.color.equals(base));
  assert.equal(material.opacity, 0.4);
  assert.equal(record.ghostRecord.ghostMesh.visible, false);
  ink.dispose();
  material.dispose();
  mesh.geometry.dispose();
});

test("a mesh coloured per vertex lights as a part coloured by its material does, and is put back", () => {
  const geometry = new THREE.BoxGeometry();
  const teal = new THREE.Color("#2a8f8f");
  geometry.setAttribute("color", new THREE.Float32BufferAttribute(Array.from({ length: geometry.attributes.position.count }, () => teal.toArray()).flat(), 3));
  const painted = new THREE.MeshStandardMaterial({ color: 0xffffff, vertexColors: true });
  const plain = new THREE.MeshStandardMaterial({ color: teal });
  const meshed = { mesh: new THREE.Mesh(geometry, painted) };
  const brep = { mesh: new THREE.Mesh(new THREE.BoxGeometry(), plain) };
  const ink = createSceneHighlight(THREE, { apply() {} });
  for (const state of ["selected", "hovered"]) {
    ink.apply(null, { [state]: [meshed, brep] });
    assert.equal(painted.vertexColors, false);
    assert.ok(Math.abs(painted.color.r - plain.color.r) < 1e-6 && Math.abs(painted.color.g - plain.color.g) < 1e-6 && Math.abs(painted.color.b - plain.color.b) < 1e-6);
    ink.apply(null, {});
    assert.equal(painted.vertexColors, true);
    assert.ok(painted.color.equals(new THREE.Color(0xffffff)));
  }
  ink.dispose();
  for (const mesh of [meshed.mesh, brep.mesh]) { mesh.geometry.dispose(); mesh.material.dispose(); }
});

test("a mesh whose vertex colours are interleaved (a GLB's COLOR_0 with a byte stride) lights too", () => {
  const geometry = new THREE.BoxGeometry();
  const count = geometry.attributes.position.count;
  const teal = new THREE.Color("#2a8f8f");
  // Four floats a vertex, the colour in the first three: three gives it no `version` of its own.
  const buffer = new THREE.InterleavedBuffer(new Float32Array(Array.from({ length: count }, () => [...teal.toArray(), 0]).flat()), 4);
  geometry.setAttribute("color", new THREE.InterleavedBufferAttribute(buffer, 3, 0));
  const painted = new THREE.MeshStandardMaterial({ color: 0xffffff, vertexColors: true });
  const plain = new THREE.MeshStandardMaterial({ color: teal });
  const meshed = { mesh: new THREE.Mesh(geometry, painted) };
  const brep = { mesh: new THREE.Mesh(new THREE.BoxGeometry(), plain) };
  const ink = createSceneHighlight(THREE, { apply() {} });
  const near = (a, b) => Math.abs(a.r - b.r) < 1e-6 && Math.abs(a.g - b.g) < 1e-6 && Math.abs(a.b - b.b) < 1e-6;
  ink.apply(null, { selected: [meshed, brep] });
  assert.ok(near(painted.color, plain.color));
  ink.apply(null, {});
  // New colours in the shared buffer are read again, not the first mean.
  const red = new THREE.Color("#c03030");
  for (let at = 0; at < count; at += 1) buffer.array.set(red.toArray(), at * 4);
  buffer.needsUpdate = true;
  plain.color.copy(red);
  ink.apply(null, { selected: [meshed, brep] });
  assert.ok(near(painted.color, plain.color));
  ink.apply(null, {});
  ink.dispose();
  for (const mesh of [meshed.mesh, brep.mesh]) { mesh.geometry.dispose(); mesh.material.dispose(); }
});

test("a view with no outline pulls a selection toward the deeper blue; hover is the same in both", () => {
  const base = new THREE.Color("#88cadd");
  const lit = (outlined, state) => {
    const material = new THREE.MeshStandardMaterial({ color: base });
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(), material);
    const ink = createSceneHighlight(THREE, { apply() {} }, { outlined });
    ink.apply(null, { [state]: [{ mesh }] });
    const color = material.color.clone();
    ink.dispose(); material.dispose(); mesh.geometry.dispose();
    return color;
  };
  assert.ok(lit(false, "selected").equals(partHighlightSurfaceColor(THREE, base, new THREE.Color(SELECTION_COLORS.light.meshFill), PART_SELECTED_HIGHLIGHT_BLEND)));
  assert.ok(lit(true, "selected").equals(partHighlightSurfaceColor(THREE, base, new THREE.Color(SELECTION_COLORS.light.fill), PART_SELECTED_HIGHLIGHT_BLEND)));
  assert.ok(lit(false, "hovered").equals(lit(true, "hovered")));
});

test("a selection and a hover take the brand of the look's viewport scheme", () => {
  const base = new THREE.Color("#88cadd");
  for (const scheme of ["light", "dark"]) {
    const material = new THREE.MeshStandardMaterial({ color: base });
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(), material);
    const ink = createSceneHighlight(THREE, { apply() {} }, { outlined: true });
    ink.apply({ scheme }, { selected: [{ mesh }] });
    assert.ok(material.color.equals(partHighlightSurfaceColor(THREE, base, new THREE.Color(SELECTION_COLORS[scheme].fill), PART_SELECTED_HIGHLIGHT_BLEND)));
    ink.dispose(); material.dispose(); mesh.geometry.dispose();
  }
});
