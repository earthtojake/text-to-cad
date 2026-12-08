import { createToolModes } from "../kit/tools/toolModes.js";

// A field's tools: Select, the view's plain navigation, which picks nothing (a field has no faces or parts a press
// could name, and a Quick Edit names the whole file); Draw (over the `pencil` and `shapes` modes), its ink on the
// marched surface; Measure, two points on that surface, in the model's millimetres; and Clip, a tool of the strip as
// Draw is, its row under the strip (`kit/tools/model-effects/ModelTools.jsx`). A point on the field is where the
// pointer's ray meets it, marched on the GPU (`fieldScene.js`'s `pick`).
export const FIELD_TOOL = Object.freeze({ SELECT: "select", PENCIL: "pencil", SHAPES: "shapes", MEASURE: "measure" });

export const FIELD_TOOL_MODES = createToolModes({
  defaultMode: FIELD_TOOL.SELECT,
  modes: Object.fromEntries(Object.values(FIELD_TOOL).map(mode => [mode, {}]))
});

/** What a host command a field cannot carry out is told. */
export const FIELD_DECLINED_LIVE_COMMANDS = Object.freeze({
  select: "A GSL model is a field with no references a command can select: it is named as the whole file. Control the camera and display settings instead."
});
