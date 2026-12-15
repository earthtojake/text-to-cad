import assert from "node:assert/strict";
import test from "node:test";
import * as THREE from "three";

import { createBoardStage, outlineRings } from "./boardStage.js";

// A 40 x 30 mm board with a cut-out.
const BOARD = { outline: [[[0, 0], [40, 0], [40, 30], [0, 30], [0, 0]], [[20, 2], [24, 2], [24, 6], [20, 6], [20, 2]]] };
const LAYOUT = { sheets: [{ x: 0, y: 0, width: 40, height: 30, layers: [] }] };

test("the outline's largest ring is the board and the rings inside it its cut-outs", () => {
  const rings = outlineRings(BOARD.outline, LAYOUT.sheets[0]);
  assert.equal(rings.outer.length, 4);
  assert.equal(rings.holes.length, 1);
});

test("the stage is the board under the host's lights: both faces drawn at once, through one scratch canvas, as lit sRGB surfaces, the slab casting", () => {
  const made = [];
  const context = new Proxy({}, { get: (_target, key) => (key === "canvas" ? undefined : key === "measureText" ? () => ({ width: 1 }) : () => {}) });
  const createCanvas = () => { const canvas = { width: 0, height: 0, getContext: () => context }; made.push(canvas); return canvas; };
  const uploads = [];
  const renderer = { capabilities: { maxTextureSize: 4096 }, initTexture: texture => uploads.push(texture.image) };
  const stage = createBoardStage(THREE, { layout: LAYOUT, outline: BOARD.outline, thickness: 1.6, theme: "dark", createCanvas });
  assert.deepEqual(stage.bounds, { min: [0, -30, -1.6], max: [40, 0, 0] });
  stage.setLook({ display: { mode: "board", side: "top", poured: true, others: "shown" }, theme: "dark" });
  assert.deepEqual([uploads.length, stage.presentable()], [0, false], "nothing is drawn before there is a renderer");
  stage.setRenderer(renderer);
  assert.deepEqual([uploads.length, stage.presentable()], [2, true]);
  const [slab, ...faces] = stage.object3D.children;
  assert.deepEqual([slab.castShadow, faces.length], [true, 2], "the slab and its two faces, nothing else");
  assert.ok(faces.every(face => face.visible && face.material.isMeshStandardMaterial && face.material.map.colorSpace === THREE.SRGBColorSpace
    && !face.material.transparent));
  // A change of side alone is no redraw; a change of the Display redraws both faces.
  stage.setLook({ display: { mode: "board", side: "bottom", poured: true, others: "shown" }, theme: "dark" });
  assert.equal(uploads.length, 2);
  stage.setLook({ display: { mode: "copper", side: "bottom", poured: true, others: "shown" }, theme: "dark" });
  assert.equal(uploads.length, 4);
  assert.equal(made.length, 1, "one scratch canvas for every face drawn");
  stage.dispose();
  assert.ok(made.every(canvas => canvas.width === 0), "disposing frees the canvas");
});

test("a board whose stack-up names its colours is made in them in Board mode, its edge the substrate's; other modes draw its layers", () => {
  const made = [];
  // Each canvas's context knows its canvas: the made board's layers are drawn on a scratch canvas of its size.
  const contextOf = canvas => new Proxy({}, { get: (_target, key) => (key === "canvas" ? canvas : key === "measureText" ? () => ({ width: 1 }) : () => {}) });
  const createCanvas = () => { const canvas = { width: 0, height: 0 }; canvas.getContext = () => contextOf(canvas); made.push(canvas); return canvas; };
  const renderer = { capabilities: { maxTextureSize: 4096 }, initTexture: () => {} };
  const stackup = { layers: [{ name: "F.Mask", color: "Black" }, { name: "F.SilkS", color: "White" }, { name: "dielectric 1", color: "FR4 natural" }], finish: "ENIG" };
  const layout = { ...LAYOUT, extent: [0, 0, 40, 30], board: { ...BOARD, stackup } };
  const stage = createBoardStage(THREE, { layout, outline: BOARD.outline, theme: "light", createCanvas });
  const slab = stage.object3D.children[0];
  stage.setRenderer(renderer);
  stage.setLook({ display: { mode: "board", side: "top", poured: true, others: "shown" }, theme: "light" });
  assert.equal(slab.material.color.getHexString(), new THREE.Color("rgb(109, 116, 75)").getHexString());
  assert.equal(made.length, 2, "the picture's canvas and the one its mask and silkscreen are laid on from");
  stage.setLook({ display: { mode: "copper", side: "top", poured: true, others: "shown" }, theme: "light" });
  assert.equal(slab.material.color.getHexString(), new THREE.Color(0xb9a66a).getHexString(), "Copper mode: the editor's look, FR4's tan edge");
  stage.dispose();
  // Without a stack-up, Board mode keeps the editor's look.
  const plain = createBoardStage(THREE, { layout: LAYOUT, outline: BOARD.outline, theme: "light", createCanvas });
  plain.setLook({ display: { mode: "board", side: "top", poured: true, others: "shown" }, theme: "light" });
  assert.equal(plain.object3D.children[0].material.color.getHexString(), new THREE.Color(0xb9a66a).getHexString());
  plain.dispose();
});
