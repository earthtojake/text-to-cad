// The one place anything reads where the view's panel covers its picture: a fit. The picture fills the view, an open
// panel standing over its left edge (`renderers/kit/shell/ViewFrame.jsx`), so a fit (the first framing, F, Zoom to fit,
// Zoom to selection, a cube face) frames the model in what the panel leaves of it. Read as a fit runs and never after:
// the camera keeps what it was fitted with, so opening or closing the panel later moves nothing, and the next fit frames
// in what is there then. A peek and a phone's sheet (passing), Preview (its own view) and a picture outside a view's
// frame are covered by nothing.
// Importing this module has no environmental effects.

/** At most this share of the picture is ever taken as covered, so a very wide panel in a narrow window still frames. */
const MOST_COVERED = 0.5;

/**
 * How much of an element's left an open docked panel covers, in CSS pixels.
 * @param {Element | null | undefined} element  The canvas, or the box a flat picture is drawn in.
 */
export function readPanelClearance(element) {
  if (!element?.closest || element.closest("[data-preview-view]")) return 0;
  const panel = element.closest("[data-slot=cad-file-view]")
    ?.querySelector(':scope > aside[data-panel-overlay="docked"][data-open]:not([hidden]):not([data-panel-peek])');
  if (!panel) return 0;
  const box = element.getBoundingClientRect();
  if (!(box.width > 0)) return 0;
  return Math.max(0, Math.min(panel.getBoundingClientRect().right - box.left, box.width * MOST_COVERED));
}
