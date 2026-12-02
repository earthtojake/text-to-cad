import { useLayoutEffect, useState } from "react";

// The corner's control on a phone, its box square: the axis balls (`AxisGizmo.jsx`) or the view cube, at their size
// where there is room, shrunk to the least that still reads and takes a finger (the balls are picked by the nearest
// within a finger's reach) where there is less, and hidden only where even that does not fit.
export const PHONE_CORNER_SIZES = Object.freeze({ axes: Object.freeze({ most: 120, least: 88 }), cube: Object.freeze({ most: 96, least: 72 }) });
// Its gap from what stands above it (the strip and the row under it) and below it (Quick Edit).
const GAP_PX = 8;
// Where it stands with nothing measured yet: under a phone's 48px strip, 8px down.
const UNDER_STRIP_PX = 8 + 48 + GAP_PX;

const unmeasured = sizes => ({ shown: true, top: `${UNDER_STRIP_PX}px`, size: sizes.most });

/**
 * Where a phone's corner control stands, how big, and whether it shows at all: under the strip and whatever row hangs
 * under it (a tool's row, the update status: the frame's `[data-cad-top-controls]`), at the view's right, its box as
 * large as fits above Quick Edit's bar (`[data-quick-edit-row]`'s content) with a gap, between `least` and `most`
 * (`PHONE_CORNER_SIZES`), and none where not even `least` fits. It follows them as they change (a tool taken up, chips
 * added to Quick Edit, the view resized). Off a phone it says nothing: the corner stands where the layout puts it.
 *
 * @param {{ current: HTMLElement | null }} hostRef  The viewport's own element.
 * @param {boolean} active  A phone, with a control to place.
 * @param {"axes" | "cube"} gizmo  Which control.
 * @returns {{ shown: boolean, top: string, size: number }}
 */
export function usePhoneCorner(hostRef, active, gizmo) {
  const sizes = PHONE_CORNER_SIZES[gizmo] || PHONE_CORNER_SIZES.axes;
  const [corner, setCorner] = useState(() => unmeasured(sizes));
  useLayoutEffect(() => {
    const host = hostRef.current;
    if (!active || !host || typeof ResizeObserver !== "function") { setCorner(unmeasured(sizes)); return undefined; }
    const frame = host.closest('[data-slot="cad-file-view"]') || host.parentElement;
    const measure = () => {
      const view = host.getBoundingClientRect();
      if (!(view.width > 0 && view.height > 0)) return;
      const controls = frame?.querySelector("[data-cad-top-controls]")?.getBoundingClientRect();
      const bars = [...(frame?.querySelectorAll("[data-quick-edit-row] > *") || [])].map(element => element.getBoundingClientRect()).filter(box => box.height > 0);
      const top = Math.max(UNDER_STRIP_PX, controls && controls.height > 0 ? Math.ceil(controls.bottom - view.top + GAP_PX) : 0);
      const floor = bars.length ? Math.min(...bars.map(box => box.top)) - view.top - GAP_PX : view.height - GAP_PX;
      // As large as the room under the strip, and never wider than a third of the view.
      const room = Math.floor(Math.min(floor - top, view.width / 3));
      const next = { shown: room >= sizes.least, top: `${top}px`, size: Math.max(sizes.least, Math.min(sizes.most, room)) };
      setCorner(current => (current.shown === next.shown && current.top === next.top && current.size === next.size ? current : next));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(host);
    const watched = () => [frame?.querySelector("[data-cad-top-controls]"), ...(frame?.querySelectorAll("[data-quick-edit-row] > *") || [])].filter(Boolean);
    for (const element of watched()) observer.observe(element);
    // A row or a bar that comes and goes: what is watched is looked for again as the strip's layer changes.
    const mutations = typeof MutationObserver === "function" ? new MutationObserver(() => { for (const element of watched()) observer.observe(element); measure(); }) : null;
    const layer = frame?.querySelector("[data-view-top-layer]");
    if (layer && mutations) mutations.observe(layer, { childList: true, subtree: true });
    return () => { observer.disconnect(); mutations?.disconnect(); };
  }, [hostRef, active, sizes]);
  return corner;
}
