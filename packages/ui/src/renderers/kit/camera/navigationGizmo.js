import { VIEW_CUBE_CORNERS, VIEW_CUBE_EDGES, VIEW_PLANE_ACTIVE_DOT_THRESHOLD, VIEW_PLANE_FACES } from "./viewportCameraKit.js";

// The axis balls (`AxisGizmo.jsx`): the geometry and the choices, apart from React, so each is tested on its own.

// The two controls a 3D view's corner can turn the camera with, and the default: the client keeps the person's choice,
// so they are core's (`@cad/core/lib/navigationGizmo.js`).
export { DEFAULT_NAVIGATION_GIZMO, NAVIGATION_GIZMOS, normalizeNavigationGizmo } from "@cad/core/lib/navigationGizmo.js";

// The balls, by the view each turns to (`VIEW_PLANE_FACES`' ids): a positive axis's ball looks down at the model from
// that axis (X: the right view), its ring from the other side. Tab order: X, Y, Z, then -X, -Y, -Z.
export const GIZMO_BALLS = Object.freeze([
  { id: "x", axis: "x", positive: true },
  { id: "y", axis: "y", positive: true },
  { id: "z", axis: "z", positive: true },
  { id: "xNeg", axis: "x", positive: false },
  { id: "yNeg", axis: "y", positive: false },
  { id: "zNeg", axis: "z", positive: false }
].map(ball => Object.freeze({ ...ball, direction: VIEW_PLANE_FACES.find(face => face.id === ball.id).direction })));

// The drawing, in the gizmo's 0-100 view box (one unit a CSS pixel in its 100px box), in the proportions of a CAD
// axis gizmo measured at the pixel: a ball's centre 30 out from the centre; a positive end's ball 21 across
// (`GIZMO_BALL_RADIUS`), a negative end's ring 14 (`GIZMO_RING_RADIUS`), each a touch smaller turned away
// (`GIZMO_DEPTH_SHRINK`); the centre's yellow ball, the opening view's (Home). `GIZMO_EXTENT`: how far the outermost ball
// reaches from the centre; `GIZMO_DISC_RADIUS`: the circle a drag orbits in.
export const GIZMO_CENTER = 50;
export const GIZMO_AXIS_LENGTH = 30;
export const GIZMO_BALL_RADIUS = 10.5;
export const GIZMO_RING_RADIUS = 7.2;
export const GIZMO_DEPTH_SHRINK = 0.12;
export const GIZMO_HOME_RADIUS = 5;
export const GIZMO_EXTENT = GIZMO_AXIS_LENGTH + GIZMO_BALL_RADIUS;
export const GIZMO_DISC_RADIUS = GIZMO_EXTENT + 4;

const ORIENTATION_FALLBACK = Object.freeze({ x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1] });

function normalizeAxis(axis, fallback) {
  if (!Array.isArray(axis) || axis.length !== 3) return [...fallback];
  const [x, y, z] = axis.map(Number);
  const length = Math.hypot(x, y, z);
  if (![x, y, z].every(Number.isFinite) || length < 1e-6) return [...fallback];
  return [x / length, y / length, z / length];
}

/** The camera's orientation as the cube's store holds it (each world axis in camera space), made whole. */
export function normalizeGizmoOrientation(orientation) {
  return {
    x: normalizeAxis(orientation?.x, ORIENTATION_FALLBACK.x),
    y: normalizeAxis(orientation?.y, ORIENTATION_FALLBACK.y),
    z: normalizeAxis(orientation?.z, ORIENTATION_FALLBACK.z)
  };
}

// A world direction in camera space: x right, y up, z toward the eye.
function toView(orientation, [dx, dy, dz]) {
  return [0, 1, 2].map(index => orientation.x[index] * dx + orientation.y[index] * dy + orientation.z[index] * dz);
}

/** The orientation (each world axis in camera space) of a camera looking from `direction` at its target, upright. */
export function orientationLookingFrom(direction) {
  const length = Math.hypot(...direction);
  const back = direction.map(value => value / length);
  const flat = Math.hypot(back[0], back[1]) || 1;
  const right = [-back[1] / flat, back[0] / flat, 0];
  const up = [back[1] * right[2] - back[2] * right[1], back[2] * right[0] - back[0] * right[2], back[0] * right[1] - back[1] * right[0]];
  return Object.fromEntries(["x", "y", "z"].map((axis, index) => [axis, [right[index], up[index], back[index]]]));
}

/**
 * Where each ball stands: its centre in the view box (`x`, `y`), how far toward the eye (`z`, -1 behind to 1 in front),
 * `depth`, 0 for a ball turned straight away to 1 for one facing the eye, and its radius `r`, larger the nearer it is.
 * In drawing order: the farthest first, so a ball in front covers the one behind it.
 */
export function gizmoBalls(orientation) {
  const turned = normalizeGizmoOrientation(orientation);
  return GIZMO_BALLS.map(ball => {
    const [vx, vy, vz] = toView(turned, ball.direction);
    const depth = (vz + 1) / 2;
    return { ...ball, x: GIZMO_CENTER + vx * GIZMO_AXIS_LENGTH, y: GIZMO_CENTER - vy * GIZMO_AXIS_LENGTH, z: vz, depth,
      r: (ball.positive ? GIZMO_BALL_RADIUS : GIZMO_RING_RADIUS) * (1 - GIZMO_DEPTH_SHRINK * (1 - depth)) };
  }).sort((a, b) => a.z - b.z || a.id.localeCompare(b.id));
}

/** The world direction from the model to the eye: the camera's own +Z, read off the orientation. */
export function eyeDirection(orientation) {
  const turned = normalizeGizmoOrientation(orientation);
  return [turned.x[2], turned.y[2], turned.z[2]];
}

const unit = direction => {
  const length = Math.hypot(...direction);
  return direction.map(value => value / length);
};
const PRESETS = [...VIEW_PLANE_FACES, ...VIEW_CUBE_EDGES, ...VIEW_CUBE_CORNERS].map(view => ({ id: view.id, direction: unit(view.direction) }));
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/** The view preset (a face's, an edge's or a corner's id) the camera looks from now, or "" between them. */
export function presetLookedFrom(orientation) {
  const eye = eyeDirection(orientation);
  const found = PRESETS.find(preset => dot(preset.direction, eye) >= VIEW_PLANE_ACTIVE_DOT_THRESHOLD);
  return found ? found.id : "";
}

/** The preset seen from the other side: "x" for "xNeg", "iso-+-" for "iso+-+". */
export function oppositeViewId(id) {
  const preset = PRESETS.find(view => view.id === id);
  if (!preset) return "";
  return PRESETS.find(view => dot(view.direction, preset.direction) <= -VIEW_PLANE_ACTIVE_DOT_THRESHOLD)?.id || "";
}

/**
 * What a ball turns the view to: down its axis, at the model, as a cube's face does; the view already down it, to the
 * other side (a second click on X shows the left view).
 */
export function ballTarget(id, orientation) {
  return presetLookedFrom(orientation) === id ? oppositeViewId(id) : id;
}

/**
 * Flip: the view from the opposite side of the model, at the same distance. From a preset, the opposite preset (`id`),
 * so it lands exactly; from anywhere else, the eye's direction reversed (`direction`), landing upright.
 * @returns {{ id: string } | { direction: number[] }}
 */
export function flipTarget(orientation) {
  const from = presetLookedFrom(orientation);
  const id = from ? oppositeViewId(from) : "";
  return id ? { id } : { direction: eyeDirection(orientation).map(value => (value === 0 ? 0 : -value)) };
}

/**
 * The ball a press at (`x`, `y`) in the view box picks: of the balls under it, the one in front; under none, the
 * nearest whose centre is within `reach` (a finger's), else "". `balls` in drawing order (`gizmoBalls`).
 */
export function ballAt(balls, x, y, reach = 0) {
  let under = null, nearest = null, nearestDistance = Infinity;
  for (const ball of balls) {
    const distance = Math.hypot(ball.x - x, ball.y - y);
    if (distance <= ball.r) under = ball;
    if (distance < nearestDistance) { nearest = ball; nearestDistance = distance; }
  }
  if (under) return under.id;
  return nearest && nearestDistance <= reach ? nearest.id : "";
}
