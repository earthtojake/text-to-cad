/**
 * A board's frame in 3D: where the sheet a board's plot is laid out on (`plot2d`, page millimetres, x right, y down)
 * stands in the world its Preview draws (`boardStage.js`).
 *
 * The world is z-up, as every 3D view's (`cad-z-up-v1`): x is the sheet's x, y the sheet's y negated (so the world's
 * x, y are exactly drawing2d's model space, the 2D view's plan seen from the top), and z comes out of the front face.
 * The front face is the plane z = 0, the back face z = -thickness.
 *
 * Importing this module has no environmental effects.
 */

/** A board's thickness until its file says it: KiCad's default stack-up, 1.6 mm. */
export const BOARD_THICKNESS_MM = 1.6;

/** The plane a side's face lies in. */
export const faceZ = (side, thickness = BOARD_THICKNESS_MM) => (side === "bottom" ? -thickness : 0);
