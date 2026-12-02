import { memo, useContext, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { axisColors } from "@cad/core/lib/viewportTheme.js";
import { TooltipHint } from "@cad/ui/primitives/tooltip";
import { useViewerMobile } from "../../../file-viewer/responsive.js";
import { ViewerHostContext } from "../../../host/context.js";
import { useI18n } from "../../../i18n/react.js";
import { useControlUsage } from "../../../usage/controls.js";
import {
  GIZMO_BALLS, GIZMO_CENTER, GIZMO_DISC_RADIUS, GIZMO_HOME_RADIUS, ballAt, ballTarget, flipTarget, gizmoBalls
} from "./navigationGizmo.js";

/**
 * The axis balls: the default way a 3D view's corner turns the camera (the other is the view cube,
 * `ViewPlaneControl.js`; the person picks one in Display, `NAVIGATION_GIZMOS`). It is the viewer's first orientation
 * sphere, drawn as it was: a shell with two faint orbit ellipses; a ball for each of the six axis ends on a stem from the
 * centre, its colour mixed from the axis's back shade to its own as it turns toward the eye, larger and its stem bolder
 * nearer, drawn back to front; and the centre ball, the default view (Home). Every ball says its axis (a positive end
 * its letter, a negative end "−X", smaller), black or white as reads on it. Flip (the view from the other side) sits on
 * the shell's rim at its upper right.
 *
 * A click on a ball looks down its axis at the model, as a cube's face does; on the axis already looked down, from the
 * other side. A drag anywhere on the shell orbits, as a drag across the cube does. Every ball and button is a button with
 * its view's name (`viewCube.view.*`), in the Tab order Home, Flip, X, Y, Z, -X, -Y, -Z. On a touch screen the shell is
 * larger, Home and Flip take a 44px press, and a tap within 22px of a ball's centre picks the nearest ball.
 */

// The views each ball turns to, in the view's language (`viewCube.view.*`).
const BALL_SIDES = Object.freeze({ x: "right", xNeg: "left", y: "back", yNeg: "front", z: "top", zNeg: "bottom" });
// The box the sphere is drawn in (the 0–100 view box): the first sphere's 6.71875rem on a desktop, larger on a phone.
const DESKTOP_SIZE_PX = 107.5;
const PHONE_SIZE_PX = 128;
// Flip sits on the shell's rim at its upper right (1:30), centred on it: a 19px circle (26px on a phone) in the scale's
// 24px (36px) button.
const RIM_OFFSET = GIZMO_DISC_RADIUS * Math.SQRT1_2;
// How far from a ball's centre a press still picks it: a finger's 22px (a 44px circle), a pointer's few.
const TOUCH_REACH_PX = 22;
const POINTER_REACH_PX = 3;
// A press that moves this far is a drag that orbits, not a click.
const DRAG_SLOP_PX = 3;
const DRAG_SLOP_TOUCH_PX = 6;
// What the first sphere mixed each axis's back shade toward, and the edge's dark end; its centre ball's yellow.
const NIGHT = [10, 16, 28];
const HOME_FILL = [252, 215, 74];
const HOME_RIM = [255, 235, 153];

const percent = value => `${value}%`;
const clamp = (value, min, max) => Math.min(Math.max(value, min), max);
const rgb = hex => [1, 3, 5].map(index => parseInt(hex.slice(index, index + 2), 16));
const mix = (from, to, amount) => from.map((value, index) => value + (to[index] - value) * clamp(amount, 0, 1));
const css = (value, alpha = 1) => `rgba(${value.map(channel => Math.round(clamp(channel, 0, 255))).join(", ")}, ${clamp(alpha, 0, 1)})`;
// Black or white, whichever reads on the ball (the first sphere's rule).
function labelColor(value) {
  const linear = value.map(channel => { const c = channel / 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; });
  return linear[0] * 0.2126 + linear[1] * 0.7152 + linear[2] * 0.0722 > 0.179 ? "#000000" : "#ffffff";
}

// Flip's U-turn (up the left, over the top, down the right to an arrowhead), on lucide's 24-unit grid at its stroke.
function FlipGlyph({ className }) {
  return <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M7 20V10a5 5 0 0 1 10 0v6" />
    <path d="m13 13 4 4 4-4" />
  </svg>;
}

function AxisGizmo({
  orientation: orientationStore,
  // The corner's inset from the view's right edge (a host's `--cad-viewport-corner-right`, else `offsetRight`), and how
  // much further in the gizmo's box stands.
  offsetRight,
  inset = 0,
  offsetTop,
  // On a phone, under the strip that spans the view's top.
  phoneOffsetTop = offsetTop,
  scheme = "light",
  // The view preset on screen (`useViewportCamera`'s), ringed as the first sphere ringed it.
  activeViewPlaneFace = "",
  activateViewPlaneFace,
  turnViewTo,
  orbitViewCube,
  goHome
}) {
  const orientation = useSyncExternalStore(orientationStore.subscribe, orientationStore.getSnapshot, orientationStore.getSnapshot);
  const usage = useControlUsage();
  const { t } = useI18n();
  const mobile = useViewerMobile();
  // Less motion, the host's (`environment.reducedMotion`) beside the system's (`motion-reduce:`): a ball lights at once.
  const still = useContext(ViewerHostContext)?.environment?.reducedMotion === true;
  const eased = classes => (still ? "" : classes);
  const [hoveredId, setHoveredId] = useState("");
  const [dragging, setDragging] = useState(false);
  const draggedRef = useRef(false);
  const pointerTypeRef = useRef("mouse");
  const dragCleanupRef = useRef(null);
  const rootRef = useRef(null);
  useEffect(() => () => dragCleanupRef.current?.(), []);

  const colors = axisColors(scheme);
  const balls = gizmoBalls(orientation);
  const size = mobile ? PHONE_SIZE_PX : DESKTOP_SIZE_PX;
  const unitsPerPx = 100 / size;

  const turnTo = id => {
    usage.used("view_cube");
    activateViewPlaneFace?.(ballTarget(id, orientationStore.getSnapshot()));
  };
  const flip = () => {
    usage.used("view_cube");
    const target = flipTarget(orientationStore.getSnapshot());
    if (target.id) activateViewPlaneFace?.(target.id);
    else turnViewTo?.(target.direction);
  };
  const home = () => {
    usage.used("view_home");
    goHome?.();
  };

  const startDrag = event => {
    pointerTypeRef.current = event.pointerType || "mouse";
    if (event.button !== 0 || typeof orbitViewCube !== "function") return;
    dragCleanupRef.current?.();
    draggedRef.current = false;
    const slop = event.pointerType === "mouse" ? DRAG_SLOP_PX : DRAG_SLOP_TOUCH_PX;
    const startX = event.clientX, startY = event.clientY;
    let lastX = startX, lastY = startY;
    const move = moveEvent => {
      if (!draggedRef.current && Math.hypot(moveEvent.clientX - startX, moveEvent.clientY - startY) < slop) return;
      const starts = !draggedRef.current;
      if (starts) {
        draggedRef.current = true;
        setDragging(true);
        setHoveredId("");
        usage.used("view_cube_drag");
      }
      orbitViewCube(moveEvent.clientX - lastX, moveEvent.clientY - lastY, starts);
      lastX = moveEvent.clientX;
      lastY = moveEvent.clientY;
    };
    const end = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", end);
      window.removeEventListener("pointercancel", end);
      setDragging(false);
      dragCleanupRef.current = null;
      // The drag flag stays through the click that ends it; the next press clears it.
    };
    dragCleanupRef.current = end;
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end);
    window.addEventListener("pointercancel", end);
  };
  // A click that ends a drag does nothing; one from the keyboard (no pointer: `detail` 0) always acts.
  const clicked = event => event.detail === 0 || !draggedRef.current;
  // A press on the disc between the balls: the ball within reach of it, nearest first.
  const pickOnDisc = event => {
    if (event.target instanceof Element && event.target.closest("button")) return;
    if (!clicked(event) || !rootRef.current) return;
    const rect = rootRef.current.getBoundingClientRect();
    const x = (event.clientX - rect.left) * unitsPerPx, y = (event.clientY - rect.top) * unitsPerPx;
    const reach = (pointerTypeRef.current === "mouse" ? POINTER_REACH_PX : TOUCH_REACH_PX) * unitsPerPx;
    const id = ballAt(balls, x, y, reach);
    if (id) turnTo(id);
  };
  const hoverProps = id => ({
    onPointerEnter: event => { if (event.pointerType === "mouse" && !dragCleanupRef.current) setHoveredId(id); },
    onPointerLeave: () => setHoveredId(current => (current === id ? "" : current)),
    onFocus: event => { if (event.currentTarget.matches(":focus-visible")) setHoveredId(id); },
    onBlur: () => setHoveredId(current => (current === id ? "" : current))
  });
  const order = Object.fromEntries(balls.map((ball, index) => [ball.id, index]));
  const buttonPx = mobile ? 36 : 24;
  // A button of the scale's size, centred on (`x`, `y`) in the view box.
  const centred = (x, y, zIndex, px = buttonPx) => ({ left: percent(x), top: percent(y), width: px, height: px, zIndex, transform: "translate(-50%, -50%)" });
  const ballButtonClass = "pointer-events-auto absolute cursor-pointer rounded-full focus-visible:outline-none";
  // The first sphere's shades: each axis's own colour in front, its back shade (mixed toward night) behind.
  const nodes = balls.map(ball => {
    const front = rgb(colors[ball.axis]), back = mix(front, NIGHT, 0.55);
    const fill = mix(back, front, ball.depth);
    return { ...ball, fill, edge: mix(NIGHT, front, ball.depth * 0.82 + 0.08), label: labelColor(fill) };
  });
  const renderStem = node => (
    <line key={`${node.id}-stem`} x1={GIZMO_CENTER} y1={GIZMO_CENTER} x2={node.x} y2={node.y} stroke={css(node.fill, 0.32 + node.depth * 0.48)}
      strokeWidth={1.6 + node.depth * 0.8} strokeLinecap="round" pointerEvents="none" data-gizmo-stem={node.id} />
  );
  const renderNode = node => {
    const hovered = hoveredId === node.id, active = activeViewPlaneFace === node.id;
    const letter = node.axis.toUpperCase();
    return (
      <g key={node.id} data-gizmo-ball={node.id} data-depth={node.depth.toFixed(3)} pointerEvents="none">
        <circle cx={node.x} cy={node.y} r={node.r + 4.4} className={eased("transition-opacity duration-150 motion-reduce:transition-none")}
          opacity={hovered ? 1 : 0} fill={css(node.fill)} fillOpacity="0.12" stroke="var(--sidebar-foreground)" strokeOpacity="0.72" strokeWidth="1.1"
          {...(hovered ? { "data-gizmo-hover": "" } : {})} />
        <circle cx={node.x} cy={node.y} r={node.r + (active ? 2.1 : 0)} fill="none" stroke={active ? "var(--sidebar-foreground)" : "transparent"}
          strokeWidth={active ? 1.6 : 0} />
        <g className={eased("transition-transform duration-150 ease-out motion-reduce:transition-none")}
          style={{ transform: hovered ? "scale(1.1)" : "scale(1)", transformBox: "fill-box", transformOrigin: "center" }}>
          <circle cx={node.x} cy={node.y} r={node.r} fill={css(node.fill)} stroke={active ? "var(--sidebar-foreground)" : css(node.edge)} strokeWidth={active ? 1.35 : 1} />
          <text x={node.x} y={node.y} textAnchor="middle" dominantBaseline="central" fontSize={node.positive ? 9 : 6.5} fontWeight="400"
            letterSpacing={node.positive ? 0 : -0.3} fill={node.label} aria-hidden="true">{node.positive ? letter : `\u2212${letter}`}</text>
        </g>
      </g>
    );
  };
  const homeHovered = hoveredId === "home";
  const back = nodes.filter(node => node.z < 0), front = nodes.filter(node => node.z >= 0);
  const flipX = GIZMO_CENTER + RIM_OFFSET, flipY = GIZMO_CENTER - RIM_OFFSET;
  const flipButton = <button type="button" aria-label={t("viewCube.flip")} data-gizmo-flip=""
    className={"group/gizmo pointer-events-auto absolute flex cursor-pointer items-center justify-center rounded-full focus-visible:outline-none "
      + (mobile ? "before:absolute before:-inset-[4px] before:content-['']" : "")}
    style={centred(flipX, flipY, 10)} onClick={event => { event.stopPropagation(); if (clicked(event)) flip(); }}>
    {/* On the rim, in the shell's own surface and edge. */}
    <span aria-hidden="true" data-gizmo-button-face=""
      className={"flex items-center justify-center rounded-full border border-sidebar-border bg-sidebar text-sidebar-foreground/75 "
        + "group-hover/gizmo:text-sidebar-foreground group-hover/gizmo:bg-[color-mix(in_oklch,var(--sidebar)_88%,var(--sidebar-foreground))] "
        + "group-focus-visible/gizmo:ring-2 group-focus-visible/gizmo:ring-ring " + eased("transition-colors duration-150 motion-reduce:transition-none ")
        + (mobile ? "size-[26px]" : "size-[19px]")}>
      <FlipGlyph className={mobile ? "size-4" : "size-3"} />
    </span>
  </button>;

  return (
    <div className="pointer-events-none absolute z-30" data-nav-gizmo="axes"
      style={{ right: `calc(var(--cad-viewport-corner-right, ${offsetRight}px) + ${inset}px)`, top: mobile ? phoneOffsetTop : offsetTop }}>
      <div ref={rootRef} role="group" aria-label={t("display.navigation.axes")}
        className="pointer-events-none relative touch-none select-none text-sidebar-foreground" style={{ width: size, height: size }}
        onPointerDown={event => { event.stopPropagation(); startDrag(event); }}
        onClick={event => { event.stopPropagation(); pickOnDisc(event); }}
        onDoubleClick={event => event.stopPropagation()}
        onContextMenu={event => event.stopPropagation()}>
        <svg className="absolute inset-0 h-full w-full overflow-visible" viewBox="0 0 100 100" aria-hidden="true">
          {/* The shell: the sidebar's surface with its edge, and two faint orbits round it. */}
          <circle cx={GIZMO_CENTER} cy={GIZMO_CENTER} r={GIZMO_DISC_RADIUS} fill="var(--sidebar)" stroke="var(--sidebar-border)" strokeWidth="0.75" data-gizmo-disc="" />
          <ellipse cx={GIZMO_CENTER} cy={GIZMO_CENTER} rx="30" ry="11.8" fill="none" stroke="color-mix(in oklch, var(--sidebar-foreground) 12%, transparent)" strokeWidth="0.8" />
          <ellipse cx={GIZMO_CENTER} cy={GIZMO_CENTER} rx="14" ry="30" fill="none" stroke="color-mix(in oklch, var(--sidebar-foreground) 12%, transparent)" strokeWidth="0.8" />
          {back.map(renderStem)}
          {back.map(renderNode)}
          {/* The centre ball: the default view, Home. */}
          <g pointerEvents="none" data-gizmo-centre="">
            <circle cx={GIZMO_CENTER} cy={GIZMO_CENTER} r="11.4" className={eased("transition-opacity duration-150 motion-reduce:transition-none")}
              opacity={homeHovered ? 1 : 0} fill={css(HOME_FILL, 0.16)} stroke="var(--sidebar-foreground)" strokeOpacity="0.72" strokeWidth="1.1" />
            <circle cx={GIZMO_CENTER} cy={GIZMO_CENTER} r={GIZMO_HOME_RADIUS} className={eased("transition-transform duration-150 ease-out motion-reduce:transition-none")}
              style={{ transform: homeHovered ? "scale(1.1)" : "scale(1)", transformBox: "fill-box", transformOrigin: "center" }}
              fill={css(HOME_FILL, 0.95)} stroke={css(HOME_RIM, 0.72)} strokeWidth="1.05" />
          </g>
          {front.map(renderStem)}
          {front.map(renderNode)}
        </svg>
        {/* The shell takes the drags and the presses between the balls; nothing outside it does. */}
        <div className={`pointer-events-auto absolute rounded-full ${dragging ? "cursor-grabbing" : "cursor-grab"}`} data-gizmo-disc-hit=""
          style={{ left: percent(GIZMO_CENTER - GIZMO_DISC_RADIUS), top: percent(GIZMO_CENTER - GIZMO_DISC_RADIUS),
            width: percent(2 * GIZMO_DISC_RADIUS), height: percent(2 * GIZMO_DISC_RADIUS) }} />
        {/* Home, the centre ball's button; under the balls in front of the centre, over those behind it. */}
        <button type="button" aria-label={t("viewCube.home")} data-gizmo-home="" className={ballButtonClass + " focus-visible:ring-2 focus-visible:ring-ring"}
          style={centred(GIZMO_CENTER, GIZMO_CENTER, 1 + back.length)}
          onClick={event => { event.stopPropagation(); if (clicked(event)) home(); }} {...hoverProps("home")} />
        {mobile ? flipButton : <TooltipHint content={t("viewCube.flip")} side="top">{flipButton}</TooltipHint>}
        {/* The balls' buttons, over their drawing, in a fixed Tab order; the one in front takes a press where two meet. */}
        {GIZMO_BALLS.map(({ id }) => nodes.find(node => node.id === id)).map(node => (
          <button key={node.id} type="button" aria-label={t(`viewCube.view.${BALL_SIDES[node.id]}`)} data-gizmo-ball-button={node.id}
            className={ballButtonClass + " focus-visible:ring-2 focus-visible:ring-ring"}
            style={centred(node.x, node.y, 1 + order[node.id] + (node.z >= 0 ? 1 : 0))}
            onClick={event => { event.stopPropagation(); if (clicked(event)) turnTo(node.id); }}
            {...hoverProps(node.id)} />
        ))}
      </div>
    </div>
  );
}

// Its props change with the camera and the theme, never with the model's pose: a viewer that re-renders per animation
// frame must not redraw it.
export default memo(AxisGizmo);
