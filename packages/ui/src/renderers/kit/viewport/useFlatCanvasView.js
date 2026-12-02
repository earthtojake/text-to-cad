/**
 * A flat picture on a canvas, and the three things a person does to it: drag or a trackpad's
 * two-finger scroll to pan, a mouse's wheel or a pinch to zoom about the pointer, double-click to fit — and, for the tool in hand, a tap (a press
 * that lets go without dragging) and the pointer resting over the picture (`onTap`, `onHover`), in
 * the pane's CSS pixels. A drag that has gone further than a tap may is a pan, unless the press is
 * Select's box (`kit/tools/select/flatBoxSelect.js`, which switches `controls` off for its press, as a
 * 3D view's Box select switches OrbitControls off): then the middle button pans, as KiCad's does
 * (`middlePan`), and the view's other drags are the 3D views' (`orbitPan`, three's OrbitControls as
 * `useViewerRuntime.js` sets them): the right button's drag pans (a Mac trackpad's two-finger click
 * and drag) and a primary drag with Ctrl, Cmd or Shift held pans, the browser's menu kept off the
 * picture; a press of either that does not travel is no tap. A mouse's
 * wheel zooms, as a pinch and a wheel with Cmd or Ctrl do; a trackpad's two-finger scroll pans, as
 * Figma's does (`wheelGesture.js`). Every flat view (a 2D drawing, a
 * board) is this one hook under its own paint.
 *
 * A tap reaches the tool at once, but for one that would take something out of the selection
 * (`takesAway`), which waits the double-click window and which the double-click drops before it fits, as
 * a 3D view's pick does (`kit/tools/select/usePointerPick.js`): a double-click never shows the selection
 * going and coming back.
 *
 * The renderer brings the picture: `content` (a new one frames itself, unless this file's view is
 * already the person's), the `bounds` the fit frames (`@cad/core`'s plane maths,
 * `lib/drawing2d/transform.js`: model space, y up) and `paint(ctx, frame)`, which draws one whole
 * frame — the surface around the picture included — at the frame's view. A frame is
 * `{ width, height, pixelRatio, transform, element, colorScheme }`: the pane in CSS pixels, the
 * backing store's ratio, the view (null until there is a picture to frame), the pane's element
 * (whose tokens say the theme) and the host's scheme.
 *
 * The view the person moves is handed back to keep with its pane (`onViewMoved`, `flatView.js`'s
 * record), and the view a file was left at (`restored`) is placed on every pane the picture is laid
 * out in, by what it shows, until the person moves it: so on the pane it was framed in it is the
 * stored transform exactly, however the pane changed meanwhile (the panel docking beside the canvas
 * once the file has loaded).
 *
 * The view lives in a REF, not in React state. A pan is a stream of pointer moves and a zoom is
 * a stream of wheel ticks; re-rendering a component tree per event would make both stutter and
 * would tell React about a number only the canvas cares about. The component re-renders when
 * something it actually shows changes — whether a drag is in progress, so the cursor can say so —
 * and never per frame.
 *
 * Painting is on demand: one `requestAnimationFrame` is scheduled when something changed, and an
 * idle picture draws nothing at all. A resize is the exception: resizing the canvas wipes it, so
 * the pane's observer paints at once.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  carryTransform,
  clampScale,
  fitTransform,
  panTransform,
  sameTransform,
  zoomLimits,
  zoomTransform
} from "@cad/core/lib/drawing2d/transform.js";
import { flatViewRecord, readFlatView } from "./flatView.js";
import { IDLE_PIXEL_RATIO_CAP, getPixelRatioCap } from "./pixelRatio.js";
import { createWheelGesture } from "./wheelGesture.js";
import { doubleClickFits } from "./dom.js";
import { DOUBLE_CLICK_WAIT_MS, DOUBLE_TAP_MS } from "./touchGestures.js";
import { capturePointer, releasePointer } from "../../../lib/pointerCapture.js";
import { readPanelClearance } from "../../../lib/panelClearance.js";

/** Wheel notches to zoom factor. A notch is ~100 px of delta on most mice. */
const WHEEL_ZOOM_SPEED = 0.0015;
/** A trackpad pinch arrives as a ctrl-wheel with much smaller deltas. */
const PINCH_WHEEL_ZOOM_SPEED = 0.01;
/** How far a press may travel and still be a tap rather than the start of a pan, in CSS pixels. */
export const TAP_SLOP_PX = 4;
/** How much closer than the fit framing a thing may bring the view. */
export const FRAME_ZOOM_CAP = 24;
const wheelZoomFactor = (pixels, pinch) => Math.exp(-pixels * (pinch ? PINCH_WHEEL_ZOOM_SPEED : WHEEL_ZOOM_SPEED));

/**
 * @param {object} options
 * @param {unknown} options.content  The picture, or null while it loads.
 * @param {readonly [number, number, number, number]|null} options.bounds  What the fit frames.
 * @param {{ scale: number, offsetX: number, offsetY: number, width?: number, height?: number }|null} options.restored
 *   The view this file was left at, when it was left anywhere but the fit: `flatView.js`'s record, the
 *   transform and the pane it was framed in (a record without its pane is taken as it is).
 * @param {"light"|"dark"} options.colorScheme
 * @param {(view: { scale: number, offsetX: number, offsetY: number, width: number, height: number }|null) => void} options.onViewMoved
 *   Called after the person moves the view, with the view to remember (`flatView.js`'s record: the
 *   transform and its pane); with null when it is the fit again.
 * @param {(ctx: CanvasRenderingContext2D, frame: { width: number, height: number, pixelRatio: number,
 *   transform: object|null, element: Element|null, colorScheme: "light"|"dark" }) => void} options.paint  One whole frame.
 * @param {(point: { x: number, y: number }, event: PointerEvent) => void} [options.onTap]
 * @param {(point: { x: number, y: number }, event: PointerEvent) => string | null} [options.takesAway]  What a tap would take
 *   out of the selection, by a key the renderer names it with (null: nothing). Such a tap waits the double-click window
 *   (`DOUBLE_CLICK_WAIT_MS`, a finger's `DOUBLE_TAP_MS`) before `onTap` hears it, and a double-click drops it. A second
 *   tap taking the same key is that double-click's second click, and waits in its place; a tap on anything else lets
 *   the waiting one act first. A lone one acts once the window has passed, if it would still take the same thing: a
 *   tool put down, or a view moved off what it was made on, drops it.
 * @param {(point: { x: number, y: number } | null, event: PointerEvent | null) => void} [options.onHover]
 *   A pointer resting over the canvas with nothing pressed (null: it left).
 * @param {(point: { x: number, y: number }, event: MouseEvent) => boolean | void} [options.onDoubleTap]  Asked first what a
 *   double-click is (a schematic's sheet symbol entered, answering true); else, under Select, it fits (`doubleClickFits`).
 * @param {boolean} [options.middlePan]  A press of the middle button pans.
 * @param {boolean} [options.orbitPan]  The 3D views' pans: a right-button drag, and a primary drag with Ctrl, Cmd or Shift.
 * @param {(bounds: readonly number[], width: number, height: number) => object} [options.fitBox]
 *   The fit: drawing2d's by default (a 16px gutter); a board's leaves more (`plot2d`'s `fitBoardBounds`).
 * @param {boolean} [options.clearStrip]  The fit keeps clear of the view's tool strip over its top and Quick Edit over its
 *   bottom, as a drawing's does (`lib/fitClearance.js`); a view that does not frames on the whole pane.
 * @param {boolean} [options.suspended]  The view is covered by another that took the whole page (Preview), the frame's
 *   chrome put away with it: the canvas keeps its size, its view and its fit as they were, whatever the pane and the
 *   strip do meanwhile, so it is uncovered exactly as it was left; a pane that really changed size is taken up after.
 */
export function useFlatCanvasView({ content, bounds, restored = null, colorScheme = "light", onViewMoved, paint: paintFrame,
  onTap = null, takesAway = null, onHover = null, onDoubleTap = null, middlePan = false, orbitPan = false, fitBox = fitTransform,
  clearStrip = false, suspended = false }) {
  const containerRef = useRef(null);
  const canvasRef = useRef(null);
  const contextRef = useRef(null);
  const sizeRef = useRef({ width: 0, height: 0 });
  const transformRef = useRef(null);
  const fitScaleRef = useRef(0);
  // The person has framed this picture themselves: a resize must not take it back,
  // and it is worth remembering. A restored view is already theirs.
  const movedRef = useRef(Boolean(restored));
  // The view the file was left at, until the person moves it (or fits): every pane the picture is laid
  // out in places it from this record, never from the pixels of the pane before.
  const restoredRef = useRef(readFlatView(restored));
  const boundsRef = useRef(bounds);
  boundsRef.current = bounds;
  const fitBoxRef = useRef(fitBox);
  fitBoxRef.current = fitBox;
  const clearStripRef = useRef(clearStrip);
  clearStripRef.current = clearStrip;
  const suspendedRef = useRef(suspended);
  suspendedRef.current = suspended;
  // The strip's room as last read while the view was its own: what a fit keeps clear of while it is suspended.
  const stripRef = useRef(0);
  // What an open panel covered of the pane, as last read while the view was its own.
  const panelRef = useRef(0);
  const schemeRef = useRef(colorScheme);
  schemeRef.current = colorScheme;
  const onViewMovedRef = useRef(onViewMoved);
  onViewMovedRef.current = onViewMoved;
  const paintFrameRef = useRef(paintFrame);
  paintFrameRef.current = paintFrame;
  const tapRef = useRef(onTap);
  tapRef.current = onTap;
  const takesAwayRef = useRef(takesAway);
  takesAwayRef.current = takesAway;
  const hoverRef = useRef(onHover);
  hoverRef.current = onHover;
  // The pan, as a 3D view's OrbitControls are to its Box select: `enabled` false while a press is
  // Select's box (`flatBoxSelect.js`), whose drag then moves nothing. A pinch is the view's whatever it says.
  const controls = useRef({ enabled: true }).current;
  const doubleTapRef = useRef(onDoubleTap);
  doubleTapRef.current = onDoubleTap;
  const middlePanRef = useRef(middlePan);
  middlePanRef.current = middlePan;
  const orbitPanRef = useRef(orbitPan);
  orbitPanRef.current = orbitPan;
  const [dragging, setDragging] = useState(false);
  const frameRef = useRef(0);

  // Who hears that the view moved: the corner's zoom pill (`ZoomControl.jsx`), told as each frame paints.
  const viewListeners = useRef(new Set());
  const paint = useCallback(() => {
    frameRef.current = 0;
    for (const listener of viewListeners.current) listener();
    const canvas = canvasRef.current;
    const { width, height } = sizeRef.current;
    if (!canvas || width <= 0 || height <= 0) return;
    const ctx = contextRef.current || (contextRef.current = canvas.getContext("2d"));
    if (!ctx) return;
    const pixelRatio = getPixelRatioCap(IDLE_PIXEL_RATIO_CAP);
    paintFrameRef.current?.(ctx, {
      width, height, pixelRatio, transform: transformRef.current, element: containerRef.current, colorScheme: schemeRef.current
    });
  }, []);

  const requestPaint = useCallback(() => {
    if (frameRef.current) return;
    frameRef.current = requestAnimationFrame(paint);
  }, [paint]);

  /** Paint in the caller's task, in place of any frame already asked for. */
  const paintNow = useCallback(() => {
    if (frameRef.current) cancelAnimationFrame(frameRef.current);
    paint();
  }, [paint]);

  /** The fit of the picture on a pane of `width` × `height`, clear of the view's strip where it keeps clear of it. */
  const fitOn = useCallback((width, height) => {
    const frame = clearStripRef.current ? containerRef.current?.closest?.("[data-slot=cad-file-view]") : null;
    // Suspended, the strip is put away and measures nothing: the room it had stands.
    const read = frame && !suspendedRef.current ? Number.parseFloat(getComputedStyle(frame).getPropertyValue("--cad-tools-bottom")) : NaN;
    const strip = !frame ? 0 : suspendedRef.current ? stripRef.current : Number.isFinite(read) ? read : 0;
    stripRef.current = strip;
    // And in what an open panel leaves of the pane (`lib/panelClearance.js`), read as the fit runs: opening or closing
    // the panel later moves nothing, and the next fit frames in what is there then. Suspended, what it covered stands.
    const left = suspendedRef.current ? panelRef.current : readPanelClearance(containerRef.current);
    panelRef.current = left;
    const fitted = fitBoxRef.current(boundsRef.current, width - left, height, { top: strip });
    return fitted ? { ...fitted, offsetX: fitted.offsetX + left } : fitted;
  }, []);

  /**
   * The fit of the picture on a pane of `width` × `height`: across the whole pane, and down between the strip and Quick
   * Edit, centred there, whether or not the panel is open. Read as the fit runs: what comes and goes over the picture
   * later moves nothing, and the next fit frames in what is there then.
   */
  const fitOn = useCallback((width, height) => {
    const { top, bottom } = readClearance();
    const fitted = fitBoxRef.current(boundsRef.current, width, Math.max(1, height - top - bottom));
    return fitted ? { ...fitted, offsetY: fitted.offsetY + top } : fitted;
  }, [readClearance]);

  /**
   * A stored view (`flatView.js`'s record) on the pane as it is now: on a pane of the size it was framed in,
   * its transform exactly; on another, carried there by what it shows (`carryTransform`). One stored
   * without its pane is taken as it is.
   */
  const placed = useCallback((view, fitted) => {
    const { width, height } = sizeRef.current;
    if (!view.width || !view.height) return { scale: view.scale, offsetX: view.offsetX, offsetY: view.offsetY };
    const from = { width: view.width, height: view.height, fitScale: fitOn(view.width, view.height).scale };
    return carryTransform(view, from, { width, height, fitScale: fitted.scale });
  }, [fitOn]);

  /** Recompute the fitted scale for the current pane, and adopt it unless the view is the person's. */
  const refit = useCallback((force) => {
    const { width, height } = sizeRef.current;
    if (!boundsRef.current || width <= 0 || height <= 0) return;
    const fitted = fitOn(width, height);
    fitScaleRef.current = fitted.scale;
    if (force || !movedRef.current || (!restoredRef.current && !transformRef.current)) {
      // The fit: asked for, or the view is nobody's, or the picture the person framed went (an empty
      // revision) and another came.
      movedRef.current = false;
      restoredRef.current = null;
      transformRef.current = fitted;
      onViewMovedRef.current?.(null);
    } else if (restoredRef.current) {
      // The view the file was left at, untouched since: placed on the pane it has now, from its record
      // (which already says it, so nothing is written).
      transformRef.current = placed(restoredRef.current, fitted);
    }
    requestPaint();
  }, [requestPaint, fitOn, placed]);

  /** Record a view the person chose, with the pane it is framed in. */
  const moveTo = useCallback((next) => {
    if (!next || sameTransform(transformRef.current, next)) return;
    transformRef.current = next;
    movedRef.current = true;
    restoredRef.current = null;
    onViewMovedRef.current?.(flatViewRecord(next, sizeRef.current));
    requestPaint();
  }, [requestPaint]);

  /** Show a view handed back (a sheet's, the window a 3D view leaves): a record with its pane is placed on this one. */
  const setView = useCallback((view) => {
    const read = readFlatView(view);
    const { width, height } = sizeRef.current;
    if (!read) return;
    moveTo(boundsRef.current && width > 0 && height > 0 ? placed(read, fitOn(width, height))
      : { scale: read.scale, offsetX: read.offsetX, offsetY: read.offsetY });
  }, [moveTo, placed, fitOn]);

  const fit = useCallback(() => refit(true), [refit]);

  /**
   * Frame a box of the picture (model space, y up), centred, with the fit's margin; never closer
   * than `FRAME_ZOOM_CAP` times the fit, so a pad or a short track is framed in what is round it.
   */
  const frame = useCallback((box) => {
    const { width, height } = sizeRef.current;
    if (!box || !fitScaleRef.current || width <= 0 || height <= 0) return;
    const [minX, minY, maxX, maxY] = box;
    // In what an open panel leaves of the pane, as a fit is.
    const left = readPanelClearance(containerRef.current), room = width - left;
    const fitted = fitTransform([minX, minY, maxX, maxY], room, height);
    const scale = clampScale(Math.min(fitted.scale, fitScaleRef.current * FRAME_ZOOM_CAP), zoomLimits(fitScaleRef.current));
    const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2;
    moveTo({ scale, offsetX: left + room / 2 - cx * scale, offsetY: height / 2 + cy * scale });
  }, [moveTo]);

  const zoomBy = useCallback((factor, anchor) => {
    const transform = transformRef.current;
    if (!transform || !fitScaleRef.current) return;
    const { width, height } = sizeRef.current;
    const point = anchor || { x: width / 2, y: height / 2 };
    moveTo(zoomTransform(transform, point, factor, zoomLimits(fitScaleRef.current)));
  }, [moveTo]);

  // ---- the pane's size -------------------------------------------------------
  const measureRef = useRef(null);
  useEffect(() => {
    const container = containerRef.current;
    const canvas = canvasRef.current;
    if (!container || !canvas || typeof ResizeObserver === "undefined") return undefined;
    const measure = () => {
      // Suspended, the pane's size is another view's doing (the page's chrome gone with it): nothing follows it.
      if (suspendedRef.current) return;
      const rect = container.getBoundingClientRect();
      const width = Math.max(0, Math.round(rect.width));
      const height = Math.max(0, Math.round(rect.height));
      const previous = sizeRef.current;
      if (width === previous.width && height === previous.height) return;
      // The view the person moved, and the pane and fit it was framed on, read BEFORE the size changes:
      // it is carried across the resize by what it shows rather than by its pixels (see below). A view
      // still the one the file was left at is placed from its record instead, by the refit.
      const held = !restoredRef.current && transformRef.current && previous.width > 0 && previous.height > 0 && fitScaleRef.current > 0
        ? { transform: transformRef.current, from: { width: previous.width, height: previous.height, fitScale: fitScaleRef.current } }
        : null;
      sizeRef.current = { width, height };
      const pixelRatio = getPixelRatioCap(IDLE_PIXEL_RATIO_CAP);
      canvas.width = Math.max(1, Math.round(width * pixelRatio));
      canvas.height = Math.max(1, Math.round(height * pixelRatio));
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      // A canvas resize wipes its backing store AND its context state, so the
      // cached context has to be re-read along with the picture.
      contextRef.current = canvas.getContext("2d");
      refit(false);
      // A view still the fit has just refitted to the room it has now, and the view the file was left
      // at, untouched, has been placed on it from its record. A view the person framed is not taken
      // back by a resize — but it must not keep an absolute pixel scale either, or a pane that narrows
      // simply crops the picture where it stands. So it keeps what it MEANT: the same zoom relative to
      // the fit, still centred on what it was centred on (`carryTransform`). That is how the 3D
      // viewports behave when their pane changes size.
      if (held && movedRef.current && fitScaleRef.current > 0) {
        moveTo(carryTransform(held.transform, held.from, { width, height, fitScale: fitScaleRef.current }));
      }
      // Resizing the canvas above wiped it. The observer runs after layout and before
      // paint, but after this frame's animation callbacks, so a frame asked for now would
      // only be painted in the NEXT frame and the pane would show empty for one. Paint the
      // picture at its new size here, so the frame the pane changed in already shows it.
      paintNow();
    };
    measure();
    measureRef.current = measure;
    const observer = new ResizeObserver(measure);
    observer.observe(container);
    return () => { observer.disconnect(); measureRef.current = null; };
  }, [moveTo, paintNow, refit]);
  // Uncovered: the pane is the view's again once the page's chrome is back (the observer says nothing of a size it
  // reached while suspended), so it is measured two frames on; the same size as it was left at changes nothing.
  const wasSuspended = useRef(suspended);
  useEffect(() => {
    if (suspended || !wasSuspended.current) { wasSuspended.current = suspended; return undefined; }
    wasSuspended.current = false;
    let second = 0;
    const first = requestAnimationFrame(() => { second = requestAnimationFrame(() => measureRef.current?.()); });
    return () => { cancelAnimationFrame(first); cancelAnimationFrame(second); };
  }, [suspended]);

  // A new picture frames itself, unless this file's view is already the person's.
  useEffect(() => {
    transformRef.current = boundsRef.current ? transformRef.current : null;
    refit(false);
  }, [content, refit]);

  // The theme moved: same view, different ink.
  //
  // The host's `colorScheme` is one trigger, but not the only one — whatever
  // swaps the tokens does it by writing the class or the style on `<html>`, and
  // that write is not a React render here. So watch the element the tokens are
  // declared on, exactly as the 3D viewers' backdrop does.
  useEffect(() => {
    requestPaint();
    if (typeof document === "undefined" || typeof MutationObserver === "undefined") return undefined;
    const observer = new MutationObserver(requestPaint);
    observer.observe(document.documentElement, { attributeFilter: ["class", "style"] });
    return () => observer.disconnect();
  }, [colorScheme, requestPaint]);

  // The handle is cleared with the frame it names: React's development StrictMode runs this
  // cleanup and then the effects again on the SAME refs, and a stale non-zero handle would
  // make `requestPaint` believe a frame is still pending and never paint again.
  useEffect(() => () => {
    if (frameRef.current) cancelAnimationFrame(frameRef.current);
    frameRef.current = 0;
  }, []);

  // ---- pointer and wheel -----------------------------------------------------
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;
    /** @type {Map<number, {x: number, y: number}>} */
    const pointers = new Map();
    const local = (event) => {
      const rect = canvas.getBoundingClientRect();
      return { x: event.clientX - rect.left, y: event.clientY - rect.top };
    };
    const pinchState = { distance: 0, centre: { x: 0, y: 0 } };
    const measurePinch = () => {
      const [first, second] = [...pointers.values()];
      pinchState.distance = Math.hypot(first.x - second.x, first.y - second.y);
      pinchState.centre = { x: (first.x + second.x) / 2, y: (first.y + second.y) / 2 };
    };

    // The press that may still be a tap: where it went down, until it travels or a second finger lands.
    // `pan`: a middle press, a pan from the start.
    let press = null;
    // A tap that would take something out of the selection, waiting the double-click window: `{ point, event, key, timer }`.
    let held = null;
    const dropHeld = () => { if (held) window.clearTimeout(held.timer); held = null; };
    // It is a point, not what was under it: it acts only if it still takes the same thing, so a tool put down or a view
    // moved meanwhile never turns it into a tap on something else.
    const commitHeld = () => {
      const waiting = held;
      dropHeld();
      if (waiting && takesAwayRef.current?.(waiting.point, waiting.event) === waiting.key) tapRef.current?.(waiting.point, waiting.event);
    };
    const tap = (point, event) => {
      const key = takesAwayRef.current?.(point, event) || null;
      // A second tap on what is waiting is a double-click's second click: the first is dropped, and this one waits in
      // its place for the double-click that drops it. A tap on anything else lets the waiting one act first.
      if (held) { if (key && key === held.key) dropHeld(); else commitHeld(); }
      if (key) {
        held = { point, event, key, timer: window.setTimeout(commitHeld, event.pointerType === "touch" ? DOUBLE_TAP_MS : DOUBLE_CLICK_WAIT_MS) };
        return;
      }
      tapRef.current?.(point, event);
    };
    const onPointerDown = (event) => {
      // Primary press only: a secondary or middle press belongs to whatever the
      // host puts on them, not to panning — but a view whose tool takes its drags pans with the middle.
      const mouse = event.pointerType === "mouse";
      const middle = mouse && event.button === 1 && middlePanRef.current;
      // The 3D views' pans: the right button's drag (a primary drag with a modifier is a pan as any
      // primary drag is: Select's box leaves it to the view).
      const secondary = mouse && event.button === 2 && orbitPanRef.current;
      if (mouse && event.button !== 0 && !middle && !secondary) return;
      capturePointer(canvas, event.pointerId);
      const point = local(event);
      pointers.set(event.pointerId, point);
      press = pointers.size === 1
        ? { id: event.pointerId, start: point, moved: middle, tapless: secondary } : null;
      if (pointers.size === 2) measurePinch();
      if (pointers.size === 1) setDragging(true);
      hoverRef.current?.(null, null);
      event.preventDefault();
    };
    const onPointerMove = (event) => {
      const previous = pointers.get(event.pointerId);
      if (!previous) {
        // Nothing pressed: the pointer resting over the picture, for the tool in hand.
        if (!pointers.size && event.pointerType !== "touch") hoverRef.current?.(local(event), event);
        return;
      }
      const point = local(event);
      pointers.set(event.pointerId, point);
      const transform = transformRef.current;
      if (!transform) return;
      if (pointers.size === 1) {
        let from = previous;
        if (press && !press.moved) {
          if (Math.hypot(point.x - press.start.x, point.y - press.start.y) <= TAP_SLOP_PX) return;
          press.moved = true;
          from = press.start;
        }
        // Select's box has this press: the view stays where it is.
        if (!controls.enabled) return;
        moveTo(panTransform(transform, point.x - from.x, point.y - from.y));
      } else if (pointers.size === 2 && fitScaleRef.current) {
        const before = { ...pinchState };
        measurePinch();
        if (before.distance > 0 && pinchState.distance > 0) {
          const zoomed = zoomTransform(transform, before.centre, pinchState.distance / before.distance,
            zoomLimits(fitScaleRef.current));
          moveTo(panTransform(zoomed, pinchState.centre.x - before.centre.x, pinchState.centre.y - before.centre.y));
        }
      }
    };
    const onPointerUp = (event) => {
      const at = pointers.get(event.pointerId);
      if (!pointers.delete(event.pointerId)) return;
      releasePointer(canvas, event.pointerId);
      if (pointers.size === 2) measurePinch();
      if (pointers.size === 0) setDragging(false);
      const tapped = press && press.id === event.pointerId && !press.moved && !press.tapless && event.type === "pointerup";
      press = null;
      if (tapped && at) tap(at, event);
    };
    const onPointerLeave = () => { if (!pointers.size) hoverRef.current?.(null, null); };
    // The right button is a pan: the browser's own menu stays off the picture, as OrbitControls keeps it off a 3D view.
    const onContextMenu = (event) => { if (orbitPanRef.current) event.preventDefault(); };
    // A mouse's wheel and a pinch zoom about the pointer; a trackpad's two-finger scroll pans (`wheelGesture.js`).
    const readWheel = createWheelGesture();
    const onWheel = (event) => {
      const transform = transformRef.current;
      if (!transform) return;
      // The page must not scroll under a picture being moved, so this listener
      // is registered non-passive and always consumes the event.
      event.preventDefault();
      const gesture = readWheel(event);
      if (gesture.pan) moveTo(panTransform(transform, gesture.pan.x, gesture.pan.y));
      else zoomBy(wheelZoomFactor(gesture.zoom, gesture.pinch), local(event));
    };
    // The double-click (a finger's double tap says it too, `touchGestures.js`): the tap waiting for it is dropped first.
    const onDoubleClick = (event) => {
      event.preventDefault();
      dropHeld();
      if (doubleTapRef.current?.(local(event), event) === true) return;
      // A fit is Select's double-click, as in every view: under Draw or Measure it is theirs.
      if (doubleClickFits(canvas)) fit();
    };

    canvas.addEventListener("pointerdown", onPointerDown);
    canvas.addEventListener("pointermove", onPointerMove);
    canvas.addEventListener("pointerup", onPointerUp);
    canvas.addEventListener("pointercancel", onPointerUp);
    canvas.addEventListener("pointerleave", onPointerLeave);
    canvas.addEventListener("wheel", onWheel, { passive: false });
    canvas.addEventListener("dblclick", onDoubleClick);
    canvas.addEventListener("contextmenu", onContextMenu);
    return () => {
      canvas.removeEventListener("contextmenu", onContextMenu);
      canvas.removeEventListener("pointerdown", onPointerDown);
      canvas.removeEventListener("pointermove", onPointerMove);
      canvas.removeEventListener("pointerup", onPointerUp);
      canvas.removeEventListener("pointercancel", onPointerUp);
      canvas.removeEventListener("pointerleave", onPointerLeave);
      canvas.removeEventListener("wheel", onWheel);
      canvas.removeEventListener("dblclick", onDoubleClick);
      // A tap still waiting goes with the canvas it was made on.
      dropHeld();
    };
  }, [fit, moveTo, zoomBy]);

  /** The framed picture as a PNG, the surface included: it is painted into the canvas. */
  const encode = useCallback((noun) => new Promise((resolve, reject) => {
    const canvas = canvasRef.current;
    if (!canvas) { reject(new Error(`This ${noun} is not on screen yet.`)); return; }
    canvas.toBlob((blob) => {
      if (blob) resolve(blob);
      else reject(new Error(`The browser could not encode this ${noun} as a PNG.`));
    }, "image/png");
  }), []);

  /**
   * The view's zoom for the corner's pill (`kit/shell/ZoomControl.jsx`): 100% the fit — the picture
   * whole, as it opens and as F frames it, so 100% fits — and the zoom steps about the pane's middle.
   */
  const zoom = useMemo(() => ({
    read: () => (transformRef.current && fitScaleRef.current ? (transformRef.current.scale / fitScaleRef.current) * 100 : 100),
    subscribe: (listener) => { viewListeners.current.add(listener); return () => viewListeners.current.delete(listener); },
    zoomBy: factor => zoomBy(factor),
    zoomTo100: fit,
    fit
  }), [zoomBy, fit]);

  return { containerRef, canvasRef, controls, dragging, fit, frame, zoomBy, zoom, setView, encode, transformRef, sizeRef, schemeRef, requestPaint, paintNow };
}
