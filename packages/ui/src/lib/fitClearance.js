// The one place anything reads what covers the view's picture: a fit. The picture fills the view, and the chrome stands
// over it (`renderers/kit/shell/ViewFrame.jsx`): the tool strip (and the tool's row under it) over its top, Quick
// Edit's bar over its bottom. A fit (the first framing, F, Zoom to fit, Zoom to selection, Home) frames the model on
// the whole view across and between them down, centred there, the same whether the panel is open or not. Their reach
// is the frame's own measures (`--cad-tools-bottom`: the strip's column and an inset under it;
// `--cad-quick-edit-reserve`: the bar's top and an inset over it), so the margin is the same above and below.
// Read as a fit runs and never after: what comes and goes over the picture later (the panel, a tool's row) moves
// nothing, and the next fit frames in what is there then. Preview (its own view) and a picture outside a view's frame
// are covered by nothing.
// Importing this module has no environmental effects.

/** At most this share of the picture's height is ever taken as covered, so a short window still frames. */
const MOST_COVERED = 0.5;

const NONE = Object.freeze({ top: 0, bottom: 0 });

const cssPx = (style, name) => {
  const value = Number.parseFloat(style.getPropertyValue(name));
  return Number.isFinite(value) && value > 0 ? value : 0;
};

/**
 * What covers an element's picture, in CSS pixels from its edges: the strip at its `top` and Quick Edit at its `bottom`.
 * @param {Element | null | undefined} element  The canvas, or the box a flat picture is drawn in.
 * @returns {{ top: number, bottom: number }}
 */
export function readFitClearance(element) {
  if (!element?.closest || element.closest("[data-preview-view]") || typeof getComputedStyle !== "function") return NONE;
  const frame = element.closest("[data-slot=cad-file-view]");
  if (!frame) return NONE;
  const box = element.getBoundingClientRect();
  if (!(box.height > 0)) return NONE;
  const style = getComputedStyle(frame), outer = frame.getBoundingClientRect();
  const strip = cssPx(style, "--cad-tools-bottom"), quickEdit = cssPx(style, "--cad-quick-edit-reserve");
  let top = strip ? Math.max(0, outer.top + strip - box.top) : 0;
  let bottom = quickEdit ? Math.max(0, box.bottom - (outer.bottom - quickEdit)) : 0;
  const most = box.height * MOST_COVERED;
  if (top + bottom > most) { const scale = most / (top + bottom); top *= scale; bottom *= scale; }
  return { top, bottom };
}
