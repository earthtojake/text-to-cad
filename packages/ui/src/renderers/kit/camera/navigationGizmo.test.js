import assert from 'node:assert/strict';
import test from 'node:test';

import {
  DEFAULT_NAVIGATION_GIZMO, NAVIGATION_GIZMOS, ballAt, ballTarget, eyeDirection, flipTarget, gizmoBalls,
  normalizeNavigationGizmo, oppositeViewId, presetLookedFrom
} from './navigationGizmo.js';

// The camera's orientation as the cube's store holds it: each world axis in camera space (x right, y up, z to the eye).
const TOP = { x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1] };
const FRONT = { x: [1, 0, 0], y: [0, 0, -1], z: [0, 1, 0] };
// An orientation whose eye looks from `direction`.
function lookingFrom(direction) {
  const length = Math.hypot(...direction);
  const back = direction.map(value => value / length);
  const right = [-back[1], back[0], 0].map(value => value / Math.hypot(back[0], back[1]));
  const up = [back[1] * right[2] - back[2] * right[1], back[2] * right[0] - back[0] * right[2], back[0] * right[1] - back[1] * right[0]];
  // World axis i in camera space: its components along the camera's right, up and back.
  return Object.fromEntries(['x', 'y', 'z'].map((axis, i) => [axis, [right[i], up[i], back[i]]]));
}
// A view between the presets, from the right, front and above; and the opening view, the true isometric (`iso+-+`).
const ISO = lookingFrom([2.1, -1.65, 1.08]);
const OPENING = lookingFrom([1, -1, 1]);
const near = (a, b) => a.every((value, i) => Math.abs(value - b[i]) < 1e-9);

test('the axis balls are the default, and anything but the two gizmos reads as them', () => {
  assert.deepEqual(NAVIGATION_GIZMOS, ['axes', 'cube']);
  assert.equal(DEFAULT_NAVIGATION_GIZMO, 'axes');
  for (const value of [undefined, null, '', 'ball', 'Cube', 3]) assert.equal(normalizeNavigationGizmo(value), 'axes');
  assert.equal(normalizeNavigationGizmo('cube'), 'cube');
});

test('the balls turn with the camera, drawn back to front, the ones turned away dimmer', () => {
  const top = gizmoBalls(TOP);
  // Looking down Z: Z's ball at the centre in front, -Z's behind it, X to the right and Y up the screen.
  assert.deepEqual(top.map(ball => ball.id).slice(-1), ['z']);
  assert.equal(top[0].id, 'zNeg');
  const at = id => top.find(ball => ball.id === id);
  assert.deepEqual([at('z').x, at('z').y, at('z').depth], [50, 50, 1]);
  // Nearer balls are larger: Z facing the eye, X across the screen, -Z turned away.
  assert.ok(at('z').r > at('x').r && at('x').r > at('zNeg').r);
  assert.ok(at('x').x > 50 && Math.abs(at('x').y - 50) < 1e-9, 'X to the right');
  assert.ok(at('y').y < 50 && Math.abs(at('y').x - 50) < 1e-9, 'Y up the screen');
  const iso = gizmoBalls(ISO);
  for (let i = 1; i < iso.length; i += 1) assert.ok(iso[i].z >= iso[i - 1].z, 'drawn back to front');
  const byId = Object.fromEntries(iso.map(ball => [ball.id, ball]));
  // From the right, front and above: X, -Y and Z face the eye; their opposites are dimmer.
  for (const [front, back] of [['x', 'xNeg'], ['yNeg', 'y'], ['z', 'zNeg']]) assert.ok(byId[front].depth > 0.5 && byId[back].depth < 0.5, front);
  // A ball sits on its axis's line out of the centre, the opposite ball mirrored through it.
  assert.ok(Math.abs(byId.x.x - 50 + (byId.xNeg.x - 50)) < 1e-9 && Math.abs(byId.x.y - 50 + (byId.xNeg.y - 50)) < 1e-9);
});

test('a ball looks down its axis, and the axis already looked down from the other side', () => {
  assert.deepEqual(eyeDirection(TOP), [0, 0, 1]);
  assert.equal(presetLookedFrom(TOP), 'z');
  assert.equal(presetLookedFrom(FRONT), 'yNeg');
  assert.equal(presetLookedFrom(ISO), '', 'a view between the presets');
  assert.equal(presetLookedFrom(OPENING), 'iso+-+', 'the opening view is the cube\'s home corner');
  assert.equal(ballTarget('x', ISO), 'x');
  assert.equal(ballTarget('zNeg', ISO), 'zNeg');
  assert.equal(ballTarget('z', TOP), 'zNeg', 'Z again, from below');
  assert.equal(ballTarget('zNeg', TOP), 'zNeg');
  assert.equal(ballTarget('yNeg', FRONT), 'y', 'the front again shows the back');
  assert.equal(ballTarget('x', FRONT), 'x');
});

test('Flip turns the view to the opposite side: a preset to its opposite, any other view its eye reversed', () => {
  assert.equal(oppositeViewId('x'), 'xNeg');
  assert.equal(oppositeViewId('zNeg'), 'z');
  assert.equal(oppositeViewId('iso+-+'), 'iso-+-');
  assert.equal(oppositeViewId('edge+0-'), 'edge-0+');
  assert.equal(oppositeViewId('nothing'), '');
  assert.deepEqual(flipTarget(TOP), { id: 'zNeg' });
  assert.deepEqual(flipTarget(FRONT), { id: 'y' });
  assert.deepEqual(flipTarget(OPENING), { id: 'iso-+-' }, 'Flip from the opening view');
  const { direction } = flipTarget(ISO);
  const eye = eyeDirection(ISO);
  assert.ok(near(direction, eye.map(value => -value)), `reversed: ${direction}`);
});

test('a press picks the ball under it, the one in front where two meet, or the nearest within reach', () => {
  const top = gizmoBalls(TOP);
  // Z in front of -Z at the centre.
  assert.equal(ballAt(top, 50, 50), 'z');
  const x = top.find(ball => ball.id === 'x');
  assert.equal(ballAt(top, x.x + x.r - 0.5, x.y), 'x');
  // Just off the ball: a pointer misses it, a finger's reach takes it.
  assert.equal(ballAt(top, x.x + x.r + 4, x.y), '');
  assert.equal(ballAt(top, x.x + x.r + 4, x.y, 17), 'x');
  // Between two balls, the nearer.
  const y = top.find(ball => ball.id === 'y');
  assert.equal(ballAt(top, (x.x + y.x) / 2 + 3, (x.y + y.y) / 2 + 3, 30), 'x');
  assert.equal(ballAt(top, 95, 95, 5), '');
});
