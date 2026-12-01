// The one place anything reads where the view's chrome covers its picture: a fit. The picture fills the window, the
// frosted navbar floating over its top and an open panel over its left edge (`renderers/kit/shell/ViewFrame.jsx`), so a
// fit (the first framing, F, Zoom to fit, Zoom to selection, a cube face) frames the model in what they leave of it.
// Read as a fit runs and never after: the camera keeps what it was fitted with, so opening or closing the panel later
// moves nothing. A peek and a phone's sheet (passing), Preview (no navbar, its own view) and a picture outside a view's
// frame are covered by nothing.
// Importing this module has no environmental effects.

/** At most this share of the picture is ever taken as covered, so a very wide panel in a narrow window still frames. */
const MOST_COVERED = 0.5;

/**
 * How much of an element's left an open docked panel covers, and of its top the navbar, in CSS pixels.
 * @param {Element | null | undefined} element  The canvas, or the box a flat picture is drawn in.
 * @returns {{ left: number, top: number }}
 */
export function readViewClearance(element) {
  const none = { left: 0, top: 0 };
  if (!element?.closest || element.closest("[data-preview-view]")) return none;
  const frame = element.closest("[data-slot=cad-file-view]");
  if (!frame) return none;
  const box = element.getBoundingClientRect();
  if (!(box.width > 0) || !(box.height > 0)) return none;
  const covered = (from, to, size) => Math.max(0, Math.min(to - from, size * MOST_COVERED));
  const panel = frame.querySelector(':scope > aside[data-panel-overlay="docked"][data-open]:not([hidden]):not([data-panel-peek])');
  // The frame's stage starts under the navbar (`VIEW_AREA_STYLE`); the picture's box runs up under it.
  const stage = frame.querySelector(":scope > [data-cad-canvas]");
  return {
    left: panel ? covered(box.left, panel.getBoundingClientRect().right, box.width) : 0,
    top: stage ? covered(box.top, stage.getBoundingClientRect().top, box.height) : 0
  };
}
