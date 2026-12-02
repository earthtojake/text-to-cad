import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';

import { zoomRuntimeToBounds } from './runtimeCamera.js';

/**
 * The picture fills the view and an open panel stands over its left edge (`lib/panelClearance.js`). Zoom to fit:
 * (a) it frames the model in the room there is, right of an open panel — its centre on that room's centre, every corner
 * of its box inside it, at the size a canvas of the room's own size would draw it; (b) opening or closing the panel
 * never moves the model, though it changes the room; (c) a fit after it frames the model in the room there is then.
 */

const VIEW = { width: 1400, height: 900 };
const PANEL = 232;

/** A view's frame as the fit reads it, its open docked panel at the left (or none), round a canvas of `view`. */
function canvasIn(panel, view = VIEW) {
  const rect = (left, top, width, height) => ({ left, top, width, height, right: left + width, bottom: top + height });
  const aside = { getBoundingClientRect: () => rect(0, 0, PANEL, view.height) };
  const frame = { querySelector: selector => (selector.includes('aside') && panel.open ? aside : null) };
  return {
    clientWidth: view.width, clientHeight: view.height,
    closest: selector => (selector === '[data-slot=cad-file-view]' && panel.framed !== false ? frame : null),
    getBoundingClientRect: () => rect(0, 0, view.width, view.height)
  };
}

/** A runtime as the viewer's (`useViewerRuntime.js`): its cameras, synced to the canvas with the fit's view offset. */
function runtimeIn(canvas, view = VIEW) {
  const perspectiveCamera = new THREE.PerspectiveCamera(48, view.width / view.height, 0.1, 50000);
  const orthographicCamera = new THREE.OrthographicCamera(-120, 120, 120, -120, 0.1, 50000);
  for (const camera of [perspectiveCamera, orthographicCamera]) { camera.up.set(0, 0, 1); camera.position.set(180, -180, 120); }
  const syncCameraViewport = (camera, width, height) => {
    camera.aspect = width / height;
    const shift = Number(camera.userData.cadViewShiftX) || 0;
    if (shift) camera.setViewOffset(width, height, -shift, 0, width, height);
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

// A long part, so the room's width binds the fit and a wider room shows it larger.
const BOUNDS = { min: [-80, -10, 0], max: [80, 10, 10] };
const CENTRE = [0, 0, 5];
const corners = () => [0, 1, 2, 3, 4, 5, 6, 7].map(i => [0, 1, 2].map(axis => ((i >> axis) & 1 ? BOUNDS.max : BOUNDS.min)[axis]));
const span = (points, axis) => Math.max(...points.map(point => point[axis])) - Math.min(...points.map(point => point[axis]));
const fit = runtime => assert.equal(zoomRuntimeToBounds(runtime, BOUNDS, 'cad', { animate: false }), true);

test('Zoom to fit frames the model in the room an open panel leaves; toggling the panel moves nothing; the next fit takes the room there is then', () => {
  const panel = { open: true };
  const runtime = runtimeIn(canvasIn(panel));
  // (a) The panel open: the model on the centre of the room right of it, inside it, the room's own size.
  fit(runtime);
  const [cx, cy] = onScreen(runtime, CENTRE);
  assert.ok(Math.abs(cx - (PANEL + (VIEW.width - PANEL) / 2)) < 1 && Math.abs(cy - VIEW.height / 2) < 1, `centred right of the panel: ${[cx, cy]}`);
  const narrow = corners().map(corner => onScreen(runtime, corner));
  for (const [x, y] of narrow) assert.ok(x > PANEL && x < VIEW.width && y > 0 && y < VIEW.height, `a corner in the room: ${[x, y]}`);
  const room = { width: VIEW.width - PANEL, height: VIEW.height };
  const alone = runtimeIn(canvasIn({ open: false, framed: false }, room), room);
  fit(alone);
  const own = corners().map(corner => onScreen(alone, corner, room));
  // (Within the perspective's own difference, the room seen off the camera's axis.)
  for (const axis of [0, 1]) assert.ok(Math.abs(span(narrow, axis) / span(own, axis) - 1) < 0.02, `the room's own framing, axis ${axis}`);
  // (b) The panel shut (no resize: the canvas keeps its size): the model where it was.
  panel.open = false;
  runtime.syncCameraViewport(runtime.camera, VIEW.width, VIEW.height);
  assert.deepEqual(onScreen(runtime, CENTRE).map(Math.round), [cx, cy].map(Math.round), 'shutting the panel moves nothing');
  // (c) Fit again: framed in the larger room, the whole view: centred on it, and larger.
  fit(runtime);
  const [x, y] = onScreen(runtime, CENTRE);
  assert.ok(Math.abs(x - VIEW.width / 2) < 1 && Math.abs(y - VIEW.height / 2) < 1, `centred on the whole view: ${[x, y]}`);
  const wide = corners().map(corner => onScreen(runtime, corner));
  assert.ok(span(wide, 0) > span(narrow, 0) * 1.05 || span(wide, 1) > span(narrow, 1) * 1.05, 'framed to the larger room');
  // And opened again: nothing moves until the next fit, which takes the narrower room again.
  panel.open = true;
  runtime.syncCameraViewport(runtime.camera, VIEW.width, VIEW.height);
  assert.deepEqual(onScreen(runtime, CENTRE).map(Math.round), [x, y].map(Math.round), 'opening the panel moves nothing');
  fit(runtime);
  assert.deepEqual(onScreen(runtime, CENTRE).map(Math.round), [cx, cy].map(Math.round), 'the next fit frames right of it again');
});
