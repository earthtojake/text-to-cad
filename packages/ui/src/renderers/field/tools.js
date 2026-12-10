import { createToolModes } from "../kit/tools/toolModes.js";

// A field's tools: Select, which picks the bodies the model returns (`model.gsl#gear1`, what Quick Edit names); Draw
// (over the `pencil` and `shapes` modes), its ink on the marched surface; Measure, two points on that surface, in the
// model's millimetres; and Clip, whose controls open beside the mid-right display column
// (`kit/tools/model-effects/ModelTools.jsx`). A point on the field, and the body there, is where the pointer's ray
// meets it, marched on the GPU (`fieldScene.js`'s `pick`).
export const FIELD_TOOL = Object.freeze({ SELECT: "select", PENCIL: "pencil", SHAPES: "shapes", MEASURE: "measure" });

export const FIELD_TOOL_MODES = createToolModes({
  defaultMode: FIELD_TOOL.SELECT,
  modes: Object.fromEntries(Object.values(FIELD_TOOL).map(mode => [mode, {}]))
});

/** What a host command a field cannot carry out is told. */
export const FIELD_DECLINED_LIVE_COMMANDS = Object.freeze({
  select: "A GSL model's bodies are picked by a person in the viewport under Select, and Quick Edit names them by the names the model returns (model.gsl#gear1); a command cannot select one. Control the camera and display settings instead."
});
