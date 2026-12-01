import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';

import { zoomRuntimeToBounds } from './runtimeCamera.js';

/**
 * The picture fills the window: the frosted navbar floats over its top and an open panel over its left edge
 * (`lib/viewClearance.js`). A fit frames the model in what they leave — its centre on that room's centre, every corner
 * of its box inside it — by the cameras' view offset, so opening or closing the panel later moves nothing: the camera
 * keeps what it was fitted with.
 */

const VIEW = { width: 1400, height: 900 };
const NAVBAR = 40;
const PANEL = 232;

/** A view's frame, as the fit reads it: its stage under the navbar, and an open docked panel at the left (or none). */
function frameWith({ panel }) {
  const rect = (left, top, width, height) => ({ left, top, width, height, right: left + width, bottom: top + height });
  const stage = { getBoundingClientRect: () => rect(0, NAVBAR, VIEW.width, VIEW.height - NAVBAR) };
  const aside = { getBoundingClientRect: () => rect(0, NAVBAR, PANEL, VIEW.height - NAVBAR) };
  const frame = {
    querySelector: selector => (selector.includes('aside') ? (panel.open ? aside : null) : selector.includes('data-cad-canvas') ? stage : null)
  };
  // The canvas runs up under the navbar: the whole window.
  return {
    clientWidth: VIEW.width, clientHeight: VIEW.height,
    closest: selector => (selector === '[data-slot=cad-file-view]' ? frame : null),
    getBoundingClientRect: () => rect(0, 0, VIEW.width, VIEW.height)
  };
}

/** A runtime as the viewer's (`useViewerRuntime.js`): its two cameras, synced to the canvas with the fit's view offset. */
function runtimeIn(canvas) {
  const perspectiveCamera = new THREE.PerspectiveCamera(48, VIEW.width / VIEW.height, 0.1, 50000);
  const orthographicCamera = new THREE.OrthographicCamera(-120, 120, 120, -120, 0.1, 50000);
  for (const camera of [perspectiveCamera, orthographicCamera]) { camera.up.set(0, 0, 1); camera.position.set(180, -180, 120); }
  const syncCameraViewport = (camera, width, height) => {
    camera.aspect = width / height;
    const { x = 0, y = 0 } = camera.userData.cadViewShift ?? {};
    if (x || y) camera.setViewOffset(width, height, -x, -y, width, height);
    else camera.clearViewOffset();
    camera.updateProjectionMatrix();
  };
  syncCameraViewport(perspectiveCamera, VIEW.width, VIEW.height);
  return {
    THREE, camera: perspectiveCamera, perspectiveCamera, orthographicCamera, syncCameraViewport,
    renderer: { domElement: canvas },
    controls: { target: new THREE.Vector3(), update() {}, dispatchEvent() {} }
  };
}

/** Where a world point is drawn, in the canvas's CSS pixels. */
function onScreen(runtime, point) {
  runtime.camera.updateMatrixWorld();
  const ndc = new THREE.Vector3(...point).project(runtime.camera);
  return [(ndc.x + 1) / 2 * VIEW.width, (1 - ndc.y) / 2 * VIEW.height];
}

const BOUNDS = { min: [-40, -25, 0], max: [40, 25, 30] };
const corners = () => [0, 1, 2, 3, 4, 5, 6, 7].map(i => [0, 1, 2].map(axis => ((i >> axis) & 1 ? BOUNDS.max : BOUNDS.min)[axis]));

test('a fit frames the model in what the navbar and an open panel leave of the picture, and the panel toggled later moves nothing', () => {
  const panel = { open: true };
  const runtime = runtimeIn(frameWith({ panel }));
  assert.equal(zoomRuntimeToBounds(runtime, BOUNDS, 'cad', { animate: false }), true);
  // The model's centre on the centre of the room right of the panel and under the navbar.
  const [cx, cy] = onScreen(runtime, [0, 0, 15]);
  assert.ok(Math.abs(cx - (PANEL + (VIEW.width - PANEL) / 2)) < 1, `centred right of the panel: ${cx}`);
  assert.ok(Math.abs(cy - (NAVBAR + (VIEW.height - NAVBAR) / 2)) < 1, `centred under the navbar: ${cy}`);
  // Every corner of its box inside that room.
  for (const corner of corners()) {
    const [x, y] = onScreen(runtime, corner);
    assert.ok(x > PANEL && x < VIEW.width && y > NAVBAR && y < VIEW.height, `a corner in the room: ${[x, y]}`);
  }
  // The panel shut (a resize of nothing: the canvas keeps its size) moves nothing.
  panel.open = false;
  runtime.syncCameraViewport(runtime.camera, VIEW.width, VIEW.height);
  assert.deepEqual(onScreen(runtime, [0, 0, 15]).map(Math.round), [cx, cy].map(Math.round));
  // A fit with it shut frames in the whole picture under the navbar.
  zoomRuntimeToBounds(runtime, BOUNDS, 'cad', { animate: false });
  const [x, y] = onScreen(runtime, [0, 0, 15]);
  assert.ok(Math.abs(x - VIEW.width / 2) < 1 && Math.abs(y - (NAVBAR + (VIEW.height - NAVBAR) / 2)) < 1, `centred on the view: ${[x, y]}`);
});
