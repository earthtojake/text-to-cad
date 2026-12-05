import { createToolModes } from "../kit/tools/toolModes.js";

// A mesh file's tools. Select picks its parts -- what Quick Edit names: a GLB's nodes (`model.glb#n12`, the file's
// `nodes[12]`), a 3MF's objects (`model.3mf#o2.1`, its build's second item, that item's first component), an STL's
// bodies (`model.stl#b2`, `stlBodies.js`) -- then Draw (over the `pencil` and `shapes` modes); a GLB and a 3MF have
// Measure too (approximate: glTF's metres, the unit a 3MF declares), and an STL, in no unit, none. Explode (a GLB of
// several rigid nodes that draw) and Clip are tools of the strip as Draw is, each its row under the strip
// (`kit/tools/model-effects/ModelTools.jsx`). A GLB's clips play in the panel's Animation tab (`AnimationSection.jsx`),
// and in Preview on its playbar.
export const MESH_TOOL = Object.freeze({ SELECT: "select", PENCIL: "pencil", SHAPES: "shapes", MEASURE: "measure" });

/** A GLB's and a 3MF's tools: Select, in hand as it opens, Draw and Measure. */
export const MEASURED_TOOL_MODES = createToolModes({
  defaultMode: MESH_TOOL.SELECT,
  modes: { [MESH_TOOL.SELECT]: {}, [MESH_TOOL.PENCIL]: {}, [MESH_TOOL.SHAPES]: {}, [MESH_TOOL.MEASURE]: {} }
});
/** An STL's: Select, in hand as it opens, and Draw. */
export const STL_TOOL_MODES = createToolModes({
  defaultMode: MESH_TOOL.SELECT,
  modes: { [MESH_TOOL.SELECT]: {}, [MESH_TOOL.PENCIL]: {}, [MESH_TOOL.SHAPES]: {} }
});

/** What a host command a mesh file cannot carry out is told, by its kind. Its parts are picked by a person. */
export const MESH_DECLINED_LIVE_COMMANDS = Object.freeze({
  select: "A mesh file's objects and bodies are picked by a person in the viewport under Select, and Quick Edit names them (model.3mf#o2.1, model.stl#b2); a command cannot select one. Control the camera and display settings instead."
});
export const GLB_DECLINED_LIVE_COMMANDS = Object.freeze({
  select: "A GLB's nodes are picked by a person in the viewport under Select, and Quick Edit names them (model.glb#n12, the file's nodes[12]); a command cannot select one. Control the camera and display settings instead."
});
