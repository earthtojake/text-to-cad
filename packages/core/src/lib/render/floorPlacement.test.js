import assert from "node:assert/strict";
import { test } from "node:test";
import * as THREE from "three";

import { addFloor } from "../../common/renderOptions.js";

// Same shape renderMeshScene passes; only minFloorSize is read here.
const SCALE_SETTINGS = {
  cad: { minBoundsSpan: 1, minModelRadius: 1, minFloorSize: 100, minCameraDistance: 10, minCameraFar: 1000 }
};

function floorObjectsFor(bounds, floor = {}) {
  const scene = new THREE.Scene();
  addFloor(
    scene,
    bounds,
    { floor: { mode: floor.enabled ? "stage" : "none", ...floor } },
    "cad",
    SCALE_SETTINGS,
    { grid: { enabled: true } }
  );
  const grid = scene.children.find((child) => child.userData.cadGrid);
  const plane = scene.children.find((child) => child.isMesh && !child.userData.cadGrid);
  assert.ok(grid, "the grid should have been added");
  return { grid, plane };
}

const grounded = { min: [-2400, -1000, -0.55], max: [2300, 1000, 1150] };
const liftedOffFloor = { min: [-100, -100, 200], max: [100, 100, 400] };
const belowFloor = { min: [-100, -100, -350], max: [100, 100, 400] };

test("a grounded model rests on the floor", () => {
  // tyres at z ~= 0 -> floor within a hair of 0
  const { plane } = floorObjectsFor(grounded, { enabled: true });
  assert.ok(plane, "stage floor should have been added");
  assert.ok(Math.abs(plane.position.z) < 1.0, "grounded model should sit on z=0");
});

test("a model authored above z=0 genuinely floats", () => {
  // The regression: gluing the floor to bounds.min[2] would put it at 200 and
  // make this look grounded, hiding a real authoring mistake.
  const { plane } = floorObjectsFor(liftedOffFloor, { enabled: true });
  assert.ok(plane.position.z > -1.0, "floor must stay at world z=0, not follow up to 200");
  assert.ok(Math.abs(plane.position.z) < 1.0);
});

test("the grid lies under the model: on world z=0, or at the model's lowest point below it", () => {
  // A ground plane the model stands on, never one crossing it: geometry authored below z=0 takes the
  // grid down with it; a model above z=0 floats over the grid at z=0, as it does over the floor.
  const gridOnly = floorObjectsFor(belowFloor);
  assert.equal(gridOnly.plane, undefined);
  assert.equal(gridOnly.grid.position.z, -350, "the grid drops to the model's lowest point");
  assert.equal(floorObjectsFor(liftedOffFloor).grid.position.z, 0, "a lifted model floats over the grid at z=0");
  assert.equal(floorObjectsFor(grounded).grid.position.z, -0.55);
});

test("an enabled stage floor follows below-zero geometry down so nothing clips", () => {
  assert.ok(
    floorObjectsFor(belowFloor, { enabled: true }).plane.position.z <= -350,
    "stage floor should follow the model downward"
  );
});

test("followModel:false pins an enabled floor to world z=0 regardless", () => {
  assert.ok(Math.abs(floorObjectsFor(belowFloor, { enabled: true, followModel: false }).plane.position.z) < 1.0);
});
