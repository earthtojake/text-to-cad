import assert from "node:assert/strict";
import test from "node:test";
import { createFieldQuality, FIELD_FRAME_BUDGET_MS, FIELD_QUALITY_LEVELS } from "./fieldQuality.js";

// A clock the test moves: each frame is drawn `ms` after the last.
function clocked(options = {}) {
  let time = 0;
  const quality = createFieldQuality({ now: () => time, ...options });
  return { quality, frame: (moving, ms = 16) => { time += ms; return quality.frame(moving); } };
}
const steps = FIELD_QUALITY_LEVELS.map(level => level.stepScale);

test("a still field is drawn whole, and owes no frame", () => {
  const { quality, frame } = clocked();
  assert.deepEqual(frame(false), { stepScale: 1, refine: false, draftChanged: false });
  assert.equal(quality.pixelRatioCap(false), null);
});

test("a moving field is a draft, refined a level a frame once it is still, to the whole picture", () => {
  const { quality, frame } = clocked();
  assert.deepEqual(frame(true), { stepScale: steps[2], refine: true, draftChanged: false });
  assert.equal(quality.pixelRatioCap(true), FIELD_QUALITY_LEVELS[2].pixelRatio);
  assert.deepEqual(frame(false), { stepScale: 1, refine: false, draftChanged: false });
  // From a cheaper draft, one level a still frame.
  const cheap = clocked({ draft: 0 });
  cheap.frame(true);
  assert.deepEqual([1, 2, 3].map(() => cheap.frame(false)).map(({ stepScale, refine }) => [stepScale, refine]),
    [[steps[1], true], [steps[2], true], [steps[3], false]]);
});

test("frames over the budget take the draft down a level at a time, never for one slow frame, and fast ones bring it back", () => {
  const { quality, frame } = clocked();
  frame(true);
  frame(true, FIELD_FRAME_BUDGET_MS + 30);
  assert.equal(quality.draft, 2, "one slow frame moves nothing");
  const lowered = frame(true, FIELD_FRAME_BUDGET_MS + 30);
  assert.deepEqual([quality.draft, lowered.draftChanged, lowered.stepScale], [1, true, steps[1]]);
  frame(true, 120); frame(true, 120);
  assert.equal(quality.draft, 0);
  frame(true, 120); frame(true, 120);
  assert.equal(quality.draft, 0, "never below the cheapest");
  assert.equal(quality.pixelRatioCap(true), FIELD_QUALITY_LEVELS[0].pixelRatio);
  // Eight frames well under a third of the budget: a level up.
  for (let index = 0; index < 7; index += 1) frame(true, 10);
  assert.equal(quality.draft, 0);
  assert.equal(frame(true, 10).draftChanged, true);
  assert.equal(quality.draft, 1);
  // Frames at the budget hold it.
  for (let index = 0; index < 20; index += 1) frame(true, FIELD_FRAME_BUDGET_MS * 0.6);
  assert.equal(quality.draft, 1);
});

test("a gap between moving frames that is the view waiting, and a refining frame, say nothing of a draft's cost", () => {
  const { quality, frame } = clocked();
  frame(true);
  // Wheel ticks a third of a second apart: each frame is cheap, the wait is not its cost.
  for (let index = 0; index < 6; index += 1) frame(true, 333);
  assert.equal(quality.draft, 2);
  // The whole picture refined slowly, then moving again: the slow still frames are not counted.
  frame(false, 200); frame(false, 200);
  frame(true, 30); frame(true, 30);
  assert.equal(quality.draft, 2);
});
