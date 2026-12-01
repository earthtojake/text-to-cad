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
function frameWith({ panel }, view = VIEW) {
  const rect = (left, top, width, height) => ({ left, top, width, height, right: left + width, bottom: top + height });
  const stage = { getBoundingClientRect: () => rect(0, NAVBAR, VIEW.width, VIEW.height - NAVBAR) };
  const aside = { getBoundingClientRect: () => rect(0, NAVBAR, PANEL, VIEW.height - NAVBAR) };
  const frame = {
    querySelector: selector => (selector.includes('aside') ? (panel.open ? aside : null) : selector.includes('data-cad-canvas') ? stage : null)
  };
  // The canvas runs up under the navbar: the whole window.
  return {
    clientWidth: view.width, clientHeight: view.height,
    closest: selector => (selector === '[data-slot=cad-file-view]' && panel.framed !== false ? frame : null),
    getBoundingClientRect: () => rect(0, 0, view.width, view.height)
  };
}

/** A runtime as the viewer's (`useViewerRuntime.js`): its two cameras, synced to the canvas with the fit's view offset. */
function runtimeIn(canvas, view = VIEW) {
  const perspectiveCamera = new THREE.PerspectiveCamera(48, view.width / view.height, 0.1, 50000);
  const orthographicCamera = new THREE.OrthographicCamera(-120, 120, 120, -120, 0.1, 50000);
  for (const camera of [perspectiveCamera, orthographicCamera]) { camera.up.set(0, 0, 1); camera.position.set(180, -180, 120); }
  const syncCameraViewport = (camera, width, height) => {
    camera.aspect = width / height;
    const { x = 0, y = 0 } = camera.userData.cadViewShift ?? {};
    if (x || y) camera.setViewOffset(width, height, -x, -y, width, height);
    else camera.clearViewOffset();
    camera.updateProjectionMatrix();
  };
  syncCameraViewport(perspectiveCamera, view.width, view.height);
  return {
    THREE, camera: perspectiveCamera, perspectiveCamera, orthographicCamera, syncCameraViewport,
    renderer: { domElement: canvas },
    controls: { target: new THREE.Vector3(), update() {}, dispatchEvent() {} }
  };
}

/** Where a world point is drawn, in the canvas's CSS pixels. */
function onScreen(runtime, point, view = VIEW) {
  runtime.camera.updateMatrixWorld();
  const ndc = new THREE.Vector3(...point).project(runtime.camera);
  return [(ndc.x + 1) / 2 * view.width, (1 - ndc.y) / 2 * view.height];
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
  // Every corner of its box inside that room, and the box filling it on one axis but for the fit's padding: framed for
  // the room, not for the whole canvas the camera spans.
  const drawn = corners().map(corner => onScreen(runtime, corner));
  for (const [x, y] of drawn) assert.ok(x > PANEL && x < VIEW.width && y > NAVBAR && y < VIEW.height, `a corner in the room: ${[x, y]}`);
  // The same size as a canvas of the room's own size with nothing over it would draw it (within the perspective's own
  // difference, seen off its axis): framed for the room, not for the whole canvas the camera spans (4.7% larger).
  const room = { width: VIEW.width - PANEL, height: VIEW.height - NAVBAR };
  const alone = runtimeIn(frameWith({ panel: { open: false, framed: false } }, room), room);
  zoomRuntimeToBounds(alone, BOUNDS, 'cad', { animate: false });
  const span = (points, axis) => Math.max(...points.map(point => point[axis])) - Math.min(...points.map(point => point[axis]));
  const own = corners().map(corner => onScreen(alone, corner, room));
  for (const axis of [0, 1]) {
    assert.ok(Math.abs(span(drawn, axis) / span(own, axis) - 1) < 0.02, `the room's own framing, axis ${axis}: ${span(drawn, axis)} vs ${span(own, axis)}`);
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
