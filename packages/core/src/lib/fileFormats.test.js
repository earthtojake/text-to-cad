import assert from "node:assert/strict";
import test from "node:test";

import {
  documentKind,
  fileExtensionFromPath,
  isMeshRenderFormat,
  renderFormatFromPath,
  RENDER_FORMAT
} from "./fileFormats.js";

test("a KiCad board is a plot: a CAD file with its own asset, not a mesh", () => {
  for (const path of ["boards/blinky.kicad_pcb", "BLINKY.KICAD_PCB", "https://example.test/w/blinky.kicad_pcb?download=1#top"]) {
    assert.equal(renderFormatFromPath(path), RENDER_FORMAT.KICAD_PCB, path);
  }
  assert.equal(isMeshRenderFormat(RENDER_FORMAT.KICAD_PCB), false);
  // The project beside a board is not drawn; its schematic is a plot of its own, every sheet a page.
  for (const path of ["blinky.kicad_pro", "config.yml"]) {
    assert.equal(renderFormatFromPath(path), "", path);
  }
  assert.equal(renderFormatFromPath("blinky.kicad_sch"), RENDER_FORMAT.KICAD_SCH);
});

test("the mesh format predicate stays narrow", () => {
  assert.equal(isMeshRenderFormat(RENDER_FORMAT.STL), true);
  assert.equal(isMeshRenderFormat(RENDER_FORMAT.THREE_MF), true);
  assert.equal(isMeshRenderFormat(RENDER_FORMAT.GLB), true);
  assert.equal(isMeshRenderFormat(RENDER_FORMAT.STEP), false);
  assert.equal(isMeshRenderFormat(RENDER_FORMAT.URDF), false);
});

test("file extension parsing handles URLs, queries, and supported render formats", () => {
  assert.equal(fileExtensionFromPath("/assets/bracket.step.glb?v=1"), ".glb");
  assert.equal(fileExtensionFromPath("fixtures/plate.dxf#top"), ".dxf");
  assert.equal(fileExtensionFromPath("https://example.test/robot.srdf?download=1"), ".srdf");
  assert.equal(renderFormatFromPath("/assets/bracket.stp"), RENDER_FORMAT.STEP);
  assert.equal(renderFormatFromPath("/assets/bracket.gltf"), RENDER_FORMAT.GLB);
  assert.equal(renderFormatFromPath("/assets/unknown"), "");
});

test("a model's document is one kind, xbf, held or its .xbf, and model, the kind an earlier server says, names it", () => {
  assert.equal(RENDER_FORMAT.XBF, "xbf");
  assert.deepEqual(["xbf", "XBF", "model", "step", "3mf"].map(documentKind), ["xbf", "xbf", "xbf", "step", "3mf"]);
  // A model's file is the engine's to serve: no client reads it by its extension.
  assert.equal(renderFormatFromPath("/models/arm.xbf"), "");
});
