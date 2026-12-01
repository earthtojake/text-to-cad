/**
 * A board's faces' pictures, as its Preview stands them on its slab (`boardStage.js`): each face is the 2D drawer's own
 * picture of that side (`plot2d`'s `drawPlot`, with the Display given, in the view's theme), drawn on a raster laid
 * over the sheet (the outline's box). So a face shows exactly what the 2D view shows for that side:
 * one drawer, two views.
 *
 * The budget: a face's picture is at most `FACE_PIXELS` and the GPU's largest texture on a side. Every draw goes
 * through ONE scratch canvas, which the stage uploads into its face's texture at once, so the page holds one canvas
 * (two for a board drawn as it is made: its mask and silkscreen are laid on from a second) however many faces and
 * redraws there are: overwritten in place, never kept by revision or by Display.
 *
 * Importing this module has no environmental effects.
 */
import { drawPlot } from "../plot2d/plot.js";
import { boardDisplayAsMade, boardDrawView } from "../plot2d/boardDisplay.js";

/** The most pixels a face's picture takes: about 15 px a millimetre across a 312 mm board. */
export const FACE_PIXELS = 8_000_000;

/**
 * The raster for a sheet within a budget: as many pixels a millimetre as `maxPixels` allows, and no
 * side longer than `maxSize` (the GPU's `MAX_TEXTURE_SIZE`).
 * @returns {{ width: number, height: number, scale: number }}  `scale`: pixels a millimetre.
 */
export function faceRaster(sheet, { maxPixels = FACE_PIXELS, maxSize = 16384 } = {}) {
  const w = Math.max(sheet.width, 1e-6), h = Math.max(sheet.height, 1e-6);
  const scale = Math.min(Math.sqrt(maxPixels / (w * h)), maxSize / w, maxSize / h);
  return { width: Math.max(1, Math.floor(w * scale)), height: Math.max(1, Math.floor(h * scale)), scale };
}

/**
 * The transform a face is drawn under (drawing2d's: model space, y up, to raster pixels): the sheet filling the
 * raster. The same for both sides: from the back, `drawPlot` mirrors about the sheet's centre line.
 */
export function faceTransform(sheet, scale) {
  return { scale, offsetX: -(sheet.x || 0) * scale, offsetY: -(sheet.y || 0) * scale };
}

/**
 * A sheet point's place on a face's raster, as texture coordinates (v up, three's):
 * from the back the picture is mirrored left to right, so the point seen from below lands on what is
 * drawn under it.
 */
export function faceUv([x, y], sheet, side) {
  const u = (x - (sheet.x || 0)) / sheet.width;
  return [side === "bottom" ? 1 - u : u, 1 - (y - (sheet.y || 0)) / sheet.height];
}

/** What a face draws: the Display, from that face's side. */
export const faceView = (display, sheet, side) => boardDrawView({ ...display, side }, sheet);

/**
 * The scratch canvases and what is drawn on them, over the sheet.
 * @param {{ layout: object, sheet: object, createCanvas?: () => HTMLCanvasElement, maxSize?: number, maxPixels?: number }} options
 *   `maxPixels`: a face's budget (`FACE_PIXELS`; a quarter of it where WebGL runs in software).
 */
export function createFaceRasters({ layout, sheet, createCanvas = () => document.createElement("canvas"), maxSize = 16384, maxPixels = FACE_PIXELS }) {
  const base = faceRaster(sheet, { maxPixels, maxSize });
  // The made board's mask and silkscreen are drawn here first and laid on the picture (`drawPlot`'s `finish`).
  let pictureCanvas = null, layerCanvas = null;
  const canvasOf = (current, size) => {
    const canvas = current || createCanvas();
    if (canvas.width !== size.width) canvas.width = size.width;
    if (canvas.height !== size.height) canvas.height = size.height;
    return canvas;
  };
  return {
    base,
    /**
     * A face's picture, drawn on the picture's scratch canvas: hand it to the face's texture at once. It is
     * drawn as the 2D view draws the board at `lineScale` pixels a millimetre (the screen's, as Preview
     * shows the whole board): its hairlines a pixel there and its labels at that level of detail, in the
     * raster's finer pixels. Drawn at the raster's own scale, a hairline would be a quarter of a pixel on
     * screen, and the picture paler than the 2D view's. With `finish` (the colours the board is made in,
     * `plot2d/stackup.js`) and a display that shows the whole board (`boardDisplayAsMade`), the side is
     * drawn as it is made: substrate, copper finish, mask and silkscreen, as KiCad's 3D viewer draws a
     * board in its stack-up's colours; else in the layers' colours, as the 2D view draws it.
     */
    drawFace(side, { display, theme, lineScale = base.scale, finish = null }) {
      pictureCanvas = canvasOf(pictureCanvas, base);
      const ctx = pictureCanvas.getContext("2d");
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, base.width, base.height);
      const nominal = Math.min(base.scale, Math.max(lineScale || 0, base.scale / 8));
      const made = finish && boardDisplayAsMade(display) ? finish : null;
      drawPlot(ctx, layout, { transform: faceTransform(sheet, nominal), pixelRatio: base.scale / nominal, view: faceView(display, sheet, side), detail: nominal,
        backdrop: "board", theme, finish: made, createCanvas: made ? () => (layerCanvas = canvasOf(layerCanvas, base)) : null });
      return pictureCanvas;
    },
    /** The pixels the scratch canvases hold now. */
    pixels: () => [pictureCanvas, layerCanvas].reduce((sum, canvas) => sum + (canvas ? canvas.width * canvas.height : 0), 0),
    dispose() {
      for (const canvas of [pictureCanvas, layerCanvas]) if (canvas) { canvas.width = 0; canvas.height = 0; }
      pictureCanvas = layerCanvas = null;
    }
  };
}
