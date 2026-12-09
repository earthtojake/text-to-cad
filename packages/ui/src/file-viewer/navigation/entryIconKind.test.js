import assert from 'node:assert/strict';
import test from 'node:test';
import { ENTRY_ICON_KIND, entryIconKind as kindOf } from './entryIconKind.js';
import { typeIconsOf } from './typeIcons.js';

// The icons the CAD views say (`renderers/<view>/view.js`), as a viewer reads them from its registrations.
const iconOf = typeIconsOf([
  { types: ['xbf', 'step'], icon: 'step' },
  { types: ['stl', 'threemf', 'glb'], icon: 'stl-mesh', icons: { threemf: '3mf-mesh', glb: 'glb-mesh' } },
  { types: ['dxf'], icon: 'dxf' },
  { types: ['urdf', 'srdf'], icon: 'robot' },
  { types: ['kicad_pcb'], icon: 'kicad_pcb' },
  { types: ['kicad_sch'], icon: 'kicad_pcb' },
  { types: ['gsl'], icon: 'field' },
  { id: 'plain' },
]);
const entryIconKind = (entry, options = {}) => kindOf(entry, { ...options, iconOf });

test("a STEP part and a STEP assembly share one file icon", () => {
  const part = entryIconKind({ file: "a.step", kind: "part" }, { sourceFormat: "step" });
  const assembly = entryIconKind({ file: "b.step", kind: "assembly" }, { sourceFormat: "step" });
  assert.equal(part, assembly);
  assert.equal(part, ENTRY_ICON_KIND.STEP);
});

test("entryIconKind gives STEP, STL, 3MF, and GLB distinct file explorer icons", () => {
  const stepIcon = entryIconKind({
    file: "parts/bracket.step",
    kind: "part",
    source: { format: "step", path: "parts/bracket.step" }
  }, { sourceFormat: "step" });
  const stlIcon = entryIconKind({
    file: "meshes/bracket.stl",
    kind: "stl",
    source: { format: "stl", path: "meshes/bracket.stl" }
  }, { sourceFormat: "stl" });
  const threeMfIcon = entryIconKind({
    file: "prints/bracket.3mf",
    kind: "3mf",
    source: { format: "3mf", path: "prints/bracket.3mf" }
  }, { sourceFormat: "3mf" });
  const glbIcon = entryIconKind({
    file: "exports/bracket.glb",
    kind: "glb",
    source: { format: "glb", path: "exports/bracket.glb" }
  }, { sourceFormat: "glb" });

  assert.equal(stepIcon, ENTRY_ICON_KIND.STEP);
  assert.equal(stlIcon, ENTRY_ICON_KIND.STL_MESH);
  assert.equal(threeMfIcon, ENTRY_ICON_KIND.THREE_MF_MESH);
  assert.equal(glbIcon, ENTRY_ICON_KIND.GLB_MESH);
  assert.equal(new Set([stepIcon, stlIcon, threeMfIcon, glbIcon]).size, 4);
});

test("a KiCad board has an icon of its own, whatever the source format says", () => {
  const board = entryIconKind({ file: "boards/blinky.kicad_pcb", kind: "kicad_pcb" }, { sourceFormat: "step" });
  assert.equal(board, ENTRY_ICON_KIND.KICAD_PCB);
  assert.equal(new Set([board, ENTRY_ICON_KIND.DXF, ENTRY_ICON_KIND.STEP]).size, 3);
});

test("a type's icon is its view's: a robot description's, a GSL model's own, and an extension's word names its type", () => {
  assert.equal(entryIconKind({ file: "arm.srdf", kind: "srdf" }), ENTRY_ICON_KIND.ROBOT);
  assert.equal(entryIconKind({ file: "arm.urdf", kind: "urdf" }, { sourceFormat: "urdf" }), ENTRY_ICON_KIND.ROBOT);
  assert.equal(entryIconKind({ file: "ball.gsl", kind: "gsl" }), ENTRY_ICON_KIND.FIELD);
  assert.equal(entryIconKind({ file: "divider.kicad_sch", kind: "kicad_sch" }), ENTRY_ICON_KIND.KICAD_PCB);
  assert.equal(entryIconKind({ file: "plate.dxf", kind: "dxf" }, { sourceFormat: "step" }), ENTRY_ICON_KIND.DXF);
  assert.equal(entryIconKind({ file: "part.xbf", kind: "xbf" }), ENTRY_ICON_KIND.STEP, "a STEP opens as an engine document");
  assert.equal(entryIconKind({ file: "part.stp", kind: "stp" }), ENTRY_ICON_KIND.STEP);
  assert.equal(entryIconKind({ file: "scene.gltf", kind: "gltf" }), ENTRY_ICON_KIND.GLB_MESH);
  assert.equal(entryIconKind({ file: "part.stl", kind: "  STL  " }), ENTRY_ICON_KIND.STL_MESH);
  // A format of no type falls back to the document's icon instead of throwing.
  assert.equal(entryIconKind({ file: "x", kind: "totally-unknown" }), ENTRY_ICON_KIND.STEP);
  assert.equal(entryIconKind({ file: "x", kind: "" }), ENTRY_ICON_KIND.STEP);
  assert.equal(entryIconKind({ file: "part.stl", kind: "stl" }, { status: { loading: true } }), ENTRY_ICON_KIND.LOADING);
});

test("a list outside a viewer has no type's icon, and draws the document's", () => {
  assert.equal(kindOf({ file: "part.stl", kind: "stl" }), ENTRY_ICON_KIND.STEP);
  assert.equal(kindOf({ file: "part.stl", kind: "stl" }, { status: { loading: true } }), ENTRY_ICON_KIND.LOADING);
  assert.deepEqual([iconOf("threemf"), iconOf("stl"), iconOf("nothing"), typeIconsOf(null)("stl")], ["3mf-mesh", "stl-mesh", null, null]);
});
