// How much of the GPU a field's frame may take: a marched field costs the steps of every pixel's ray,
// so a large view of a detailed model can take far longer than a frame. While the view moves (the
// camera, a slider, the model's clock) the field is drawn as a DRAFT: fewer pixels (the view's pixel
// ratio capped) and fewer steps a ray (`stepScale`, which scales the march's step budget), at a level
// that follows how long the frames take; once it is still, each next frame refines it one level, up
// to the whole picture. Pure: the caller says what moved and the clock is injected, so the policy is
// tested by numbers alone (`fieldQuality.test.js`).

/**
 * The levels, cheapest first: the share of the march's steps, and the cap on the view's pixel ratio
 * while the camera moves (none at the last, the whole picture).
 */
export const FIELD_QUALITY_LEVELS = Object.freeze([
  Object.freeze({ stepScale: 0.35, pixelRatio: 0.5 }),
  Object.freeze({ stepScale: 0.5, pixelRatio: 0.75 }),
  Object.freeze({ stepScale: 0.75, pixelRatio: 1 }),
  Object.freeze({ stepScale: 1, pixelRatio: null })
]);
const FULL = FIELD_QUALITY_LEVELS.length - 1;
/** The longest a moving frame should take (ms): about 24 frames a second. */
export const FIELD_FRAME_BUDGET_MS = 42;
// Between two moving frames, a gap longer than this is the view waiting, not a frame's cost.
const IDLE_GAP_MS = 250;
// A draft goes down a level after this many frames over the budget in a row, and up one after this many
// under a third of it: one slow frame (a shader compiled, a tab switched) moves nothing.
const SLOW_FRAMES = 2;
const FAST_FRAMES = 8;

/**
 * @param {{ now: () => number, budgetMs?: number, draft?: number }} options
 *   `now`: the clock, in ms; `draft`: the level a moving view starts at.
 */
export function createFieldQuality({ now, budgetMs = FIELD_FRAME_BUDGET_MS, draft: start = 2 } = {}) {
  let draft = Math.min(Math.max(start, 0), FULL);
  let level = FULL;
  let last = null;
  let lastMoving = false;
  let slow = 0;
  let fast = 0;
  return {
    /** The level a moving view is drawn at now. */
    get draft() { return draft; },
    /** The level of the last frame. */
    get level() { return level; },
    /**
     * A frame of the field is about to be drawn on screen: `moving` when anything it shows changed since
     * the last. Answers the step share to draw it with, and whether another frame is owed to refine it.
     * @param {boolean} moving
     * @returns {{ stepScale: number, refine: boolean, draftChanged: boolean }}
     */
    frame(moving) {
      const at = now();
      const gap = last === null ? Infinity : at - last;
      last = at;
      let draftChanged = false;
      // Only a moving frame that follows a moving frame says what a draft costs.
      if (moving && lastMoving && gap < IDLE_GAP_MS) {
        if (gap > budgetMs) { slow += 1; fast = 0; } else if (gap < budgetMs / 3) { fast += 1; slow = 0; } else { slow = 0; fast = 0; }
        if (slow >= SLOW_FRAMES && draft > 0) { draft -= 1; slow = 0; draftChanged = true; }
        if (fast >= FAST_FRAMES && draft < FULL) { draft += 1; fast = 0; draftChanged = true; }
      } else if (moving) { slow = 0; fast = 0; }
      lastMoving = moving;
      level = moving ? draft : Math.min(FULL, level + 1);
      return { stepScale: FIELD_QUALITY_LEVELS[level].stepScale, refine: level < FULL, draftChanged };
    },
    /** The cap on the view's pixel ratio: the draft's while the camera moves, none while it rests. */
    pixelRatioCap(interacting) {
      return interacting ? FIELD_QUALITY_LEVELS[draft].pixelRatio : null;
    }
  };
}
